# ============================================================================
# Email Templates — CRUD for customizable email templates
# Phase 10: Quick Wins + Medium Effort Features
# ============================================================================

import re
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._helpers import reject_null_updates
from app.models.email_templates import EmailTemplate
from app.schemas.common import StrictModel
from app.schemas.email_templates import (
    EmailTemplateCreate,
    EmailTemplateUpdate,
    EmailTemplateResponse,
)

from app.services.donor_documents import ACK_BODY, ACK_SUBJECT, ACK_TEMPLATE_NAME
from app.services import stub_emails, stub_password

router = APIRouter(prefix="/api/email-templates", tags=["email-templates"])

DEFAULT_TEMPLATES = [
    {
        "name": "invoice_email",
        "subject_template": "{{ doc_label }} #{{ invoice.invoice_number }} from {{ company.display_name or company.company_name }}",
        "body_template": """<p>Dear {{ customer_name }},</p>
<p>Please find attached {{ doc_label }} #{{ invoice.invoice_number }} for {{ invoice.total | currency }}.</p>
<p>Payment is due by {{ invoice.due_date | fdate }}.</p>
{% if pay_url %}<p><a href="{{ pay_url }}">Pay Online</a></p>{% endif %}
<p>Thank you for your business.</p>
<p>{{ company.display_name or company.company_name }}</p>""",
        "template_type": "invoice",
    },
    # #957: the estimate's Email reads this one, by the fixed name.
    {
        "name": "estimate_email",
        "subject_template": "{{ doc_label }} #{{ estimate.estimate_number }} from {{ company.display_name or company.company_name }}",
        "body_template": """<p>Dear {{ customer_name }},</p>
<p>Please find attached {{ doc_label }} #{{ estimate.estimate_number }} for {{ estimate.total | currency }}.</p>
{% if estimate.expiration_date %}<p>This {{ doc_label | lower }} is good through {{ estimate.expiration_date | fdate }}.</p>{% endif %}
<p>Thank you for the opportunity.</p>
<p>{{ company.display_name or company.company_name }}</p>""",
        "template_type": "estimate",
    },
    {
        "name": "payment_receipt",
        "subject_template": "Payment Receipt from {{ company.display_name or company.company_name }}",
        "body_template": """<p>Dear {{ customer_name }},</p>
<p>We have received your payment of {{ amount | currency }}. Thank you!</p>
<p>{{ company.display_name or company.company_name }}</p>""",
        "template_type": "payment_receipt",
    },
    {
        "name": "past_due_reminder",
        "subject_template": "Reminder: {{ doc_label }} #{{ invoice.invoice_number }} is past due",
        "body_template": """<p>Dear {{ customer_name }},</p>
<p>This is a friendly reminder that {{ doc_label }} #{{ invoice.invoice_number }} for {{ invoice.balance_due | currency }} was due on {{ invoice.due_date | fdate }}.</p>
<p>Please arrange payment at your earliest convenience.</p>
<p>{{ company.display_name or company.company_name }}</p>""",
        "template_type": "past_due",
    },
    {
        "name": "collection_letter_30",
        "subject_template": "Payment Reminder — {{ company.display_name or company.company_name }}",
        "body_template": """<p>Dear {{ customer_name }},</p>
<p>Our records indicate that payment of {{ total_due | currency }} is past due. Please review the enclosed statement and remit payment promptly.</p>
<p>If you have already sent payment, please disregard this notice.</p>
<p>{{ company.display_name or company.company_name }}</p>""",
        "template_type": "collection",
    },
    # Nonprofit: the donor acknowledgment letter (PDF + email). Variables:
    # donor, donor_name, gift (amount, date, number, fair_value_amount,
    # in_kind_lines), irs.text (the IRS Pub. 1771 sentence), company.
    {
        "name": ACK_TEMPLATE_NAME,
        "subject_template": ACK_SUBJECT,
        "body_template": ACK_BODY,
        "template_type": "acknowledgment",
    },
    # Emailed pay stubs (#1950): the email a locked pay stub PDF goes out
    # with. Variables: employee_first_name, employee_name, pay_date,
    # period_start, period_end, password_hint (how the password is formed,
    # in general words), company. It is given no amount, rate, Social
    # Security digit or password, so it cannot print one.
    {
        "name": stub_emails.TEMPLATE_NAME,
        "subject_template": stub_emails.TEMPLATE_SUBJECT,
        "body_template": stub_emails.TEMPLATE_BODY,
        "template_type": stub_emails.TEMPLATE_TYPE,
    },
]


def _seed_missing_defaults(db: Session) -> int:
    """Create any default template that is missing; saved ones are untouched.

    Runs whenever the Settings -> Email page lists the templates (#1655), so
    the list is never empty and a newly added default appears on its own.
    Defaults are seeded in the company's words: a nonprofit's saved, editable
    template should not open with "Invoice #" when every screen says Pledge.
    """
    from app.services.terminology import terms_from_db

    terms = terms_from_db(db)
    created = 0
    for tpl in DEFAULT_TEMPLATES:
        existing = (
            db.query(EmailTemplate).filter(EmailTemplate.name == tpl["name"]).first()
        )
        if not existing:
            worded = dict(tpl)
            for field in ("subject_template", "body_template"):
                worded[field] = _prose_in_company_words(tpl[field], terms)
            db.add(EmailTemplate(**worded))
            created += 1
    if created:
        db.commit()
    return created


@router.get("", response_model=list[EmailTemplateResponse])
def list_templates(db: Session = Depends(get_db)):
    _seed_missing_defaults(db)
    return (
        db.query(EmailTemplate)
        .order_by(EmailTemplate.template_type, EmailTemplate.name)
        .all()
    )


@router.get("/{template_id}", response_model=EmailTemplateResponse)
def get_template(template_id: int, db: Session = Depends(get_db)):
    template = db.query(EmailTemplate).filter(EmailTemplate.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    return template


class _TemplatePreviewRequest(StrictModel):
    # An invoice template previews against `invoice_id`; an estimate template
    # (named `estimate_email` or of type `estimate`, #957) against
    # `estimate_id`, or the most recent estimate when none is picked.
    invoice_id: Optional[int] = None
    estimate_id: Optional[int] = None
    template_name: str = ""
    template_type: str = ""
    subject_template: str = ""
    body_template: str = ""
    # The pay stub email (`pay_stub_email`, #1950) previews against no
    # document: a made-up employee and pay date, and the sentence about the
    # password for the rule named here ("default" or "own").
    password_rule: Optional[str] = None


def _is_pay_stub_preview(data: "_TemplatePreviewRequest") -> bool:
    return (
        data.template_name == stub_emails.TEMPLATE_NAME
        or data.template_type == stub_emails.TEMPLATE_TYPE
    )


# The made-up employee and pay run a pay stub email is previewed and
# test-sent with. No employee's record is read for either.
_SAMPLE_EMPLOYEE = SimpleNamespace(first_name="Test", last_name="Employee")
_SAMPLE_PAY_RUN = SimpleNamespace(
    pay_date=date(2026, 3, 13),
    period_start=date(2026, 3, 1),
    period_end=date(2026, 3, 14),
)


def _pay_stub_preview_context(data: "_TemplatePreviewRequest", company) -> dict:
    """What a real send hands the template (stub_emails.template_context),
    for a made-up employee: the name, the dates, the company and the
    sentence saying how the password is formed under the rule asked for.
    No password is formed and no employee or pay run is read."""
    rule = data.password_rule or stub_password.DEFAULT
    if rule not in stub_password.MODES:
        raise HTTPException(status_code=400, detail=stub_password.MODE_INVALID)
    return stub_emails.template_context(
        _SAMPLE_EMPLOYEE, _SAMPLE_PAY_RUN, company, rule
    )


def _is_estimate_preview(data: "_TemplatePreviewRequest") -> bool:
    return (
        data.template_name == "estimate_email"
        or data.template_type == "estimate"
        or (data.estimate_id is not None and data.invoice_id is None)
    )


def _estimate_preview_context(db: Session, data: "_TemplatePreviewRequest", company):
    from app.models.estimates import Estimate
    from app.services.email_service import estimate_email_context

    q = db.query(Estimate)
    if data.estimate_id is not None:
        est = q.filter(Estimate.id == data.estimate_id).first()
        if not est:
            raise HTTPException(status_code=404, detail="Estimate not found")
    else:
        est = q.order_by(Estimate.date.desc(), Estimate.id.desc()).first()
        if not est:
            raise HTTPException(
                status_code=404,
                detail=(
                    "There is no estimate to preview against yet. Create an "
                    "estimate, then preview this template."
                ),
            )
    return estimate_email_context(est, company)


@router.post("/preview")
def preview_template(
    data: _TemplatePreviewRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """Render candidate template text against a real invoice (or, for the
    `estimate_email` template, a real estimate; for `pay_stub_email`, a
    made-up employee and pay date), without saving.

    #140 gave the send dialog a preview of what it is about to send. This is
    the other half: the operator editing `invoice_email` under Settings can
    see an edit before committing it, rather than saving over a working
    template to find out. Read-only — nothing is written, nothing is mailed.
    """
    from jinja2 import TemplateError

    from app.models.invoices import Invoice
    from app.services.email_service import (
        classify_blanks,
        invoice_email_context,
        recording_template_env,
        render_subject,
    )
    from app.services.payments import invoice_pay_url
    from app.services.settings_service import get_all_settings

    company = get_all_settings(db)
    pay_stub = _is_pay_stub_preview(data)
    if pay_stub:
        ctx = _pay_stub_preview_context(data, company)
    elif _is_estimate_preview(data):
        ctx = _estimate_preview_context(db, data, company)
    else:
        if data.invoice_id is None:
            raise HTTPException(
                status_code=400, detail="Choose an invoice to preview against."
            )
        inv = db.query(Invoice).filter(Invoice.id == data.invoice_id).first()
        if not inv:
            raise HTTPException(status_code=404, detail="Invoice not found")

        pay_url = invoice_pay_url(db, request.base_url, inv)

        ctx = invoice_email_context(inv, company, pay_url=pay_url)
    env, resolved_to_nothing = recording_template_env()
    try:
        subject = render_subject(env, data.subject_template, ctx)
        body = env.from_string(data.body_template).render(**ctx)
    except (TemplateError, Exception) as exc:
        # Everything here renders text the client supplied: a syntax error, a
        # sandbox escape and "{{ 1/0 }}" are all bad input, so all are a 400.
        # The message stays generic because the text came from the client.
        raise HTTPException(
            status_code=400,
            detail=(
                "Template could not be rendered. Check the template "
                "variables and syntax."
            ),
        ) from exc
    # A blank where the author expected content is the one outcome that
    # explains nothing. `{{ config }}`, `{{ request }}` and anything the
    # sandbox refuses all render as empty, so the preview looks like a
    # working template with a hole in it. The body is byte-identical to what
    # would be sent — the preview would not be a preview otherwise — and the
    # names that resolved to nothing are reported beside it.
    # Two kinds of blank, and calling them both "not available" contradicted
    # the editor's own variable list for `pay_url` (@skytech, 2.12.1 gate).
    blanks = list(resolved_to_nothing)
    # The pay stub email is given no pay link, so a blank there is never
    # "not set for this document": every one is a name it does not have.
    kinds = (
        {"unavailable": blanks, "conditional": []}
        if pay_stub
        else classify_blanks(blanks)
    )
    return {
        "subject": subject,
        "html_body": body,
        "resolved_to_nothing": blanks,
        **kinds,
    }


@router.post("", response_model=EmailTemplateResponse, status_code=201)
def create_template(data: EmailTemplateCreate, db: Session = Depends(get_db)):
    existing = db.query(EmailTemplate).filter(EmailTemplate.name == data.name).first()
    if existing:
        raise HTTPException(
            status_code=400, detail="Template with this name already exists"
        )
    template = EmailTemplate(**data.model_dump())
    db.add(template)
    db.commit()
    db.refresh(template)
    return template


@router.put("/{template_id}", response_model=EmailTemplateResponse)
def update_template(
    template_id: int, data: EmailTemplateUpdate, db: Session = Depends(get_db)
):
    template = db.query(EmailTemplate).filter(EmailTemplate.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    for key, val in reject_null_updates(
        EmailTemplate, data.model_dump(exclude_unset=True)
    ).items():
        setattr(template, key, val)
    db.commit()
    db.refresh(template)
    return template


@router.delete("/{template_id}")
def delete_template(template_id: int, db: Session = Depends(get_db)):
    template = db.query(EmailTemplate).filter(EmailTemplate.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    db.delete(template)
    db.commit()
    return {"status": "deleted"}


_JINJA_TAG = re.compile(r"(\{\{.*?\}\}|\{%.*?%\}|\{#.*?#\})", re.S)


def _prose_in_company_words(template_text: str, terms) -> str:
    """Swap the words in the prose and leave every Jinja expression alone —
    `{{ invoice.invoice_number }}` is a variable name, not a sentence, and
    the first cut turned it into `{{ pledge.invoice_number }}`. The same
    holds for `{{ estimate.estimate_number }}` in `estimate_email` (#957):
    its document word comes from `{{ doc_label }}`, never from the prose."""
    parts = _JINJA_TAG.split(template_text)
    return "".join(part if i % 2 else terms.text(part) for i, part in enumerate(parts))


@router.post("/seed-defaults")
def seed_defaults(db: Session = Depends(get_db)):
    """Create default email templates if they don't exist."""
    created = _seed_missing_defaults(db)
    return {"created": created, "total_defaults": len(DEFAULT_TEMPLATES)}


def _test_template_context(template_type: str, company_settings: dict, terms) -> dict:
    """Fake data for a Send Test render (#1655), with every documented name
    present so a template can be seen in an inbox without creating a real
    invoice, estimate or gift first. The company itself is the real one."""
    from app.services.contacts import SAMPLE_CONTACT_VARIABLES
    from app.services.donor_documents import irs_statement
    from app.services.email_service import customer_facing_company

    company = customer_facing_company(company_settings)
    if not (company.get("company_name") or "").strip():
        company["company_name"] = "Example Company"

    fake_customer = dict(
        name="Test Customer",
        customer_name="Test Customer",
        email="customer@example.com",
        salutation="Dear Test Customer",
    )
    fake_donor = dict(
        name="Test Donor",
        customer_name="Test Donor",
        email="donor@example.com",
        salutation="Dear Test Donor",
        donor_type="individual",
    )
    fake_invoice = dict(
        id=0,
        invoice_number="1001",
        date=date(2026, 3, 1),
        due_date=date(2026, 3, 31),
        subtotal=Decimal("1250.00"),
        total=Decimal("1250.00"),
        amount_paid=Decimal("0"),
        balance_due=Decimal("1250.00"),
        terms="Net 30",
        customer=fake_customer,
        customer_name="Test Customer",
        is_sales_receipt=False,
        is_pledge=False,
        status="sent",
        notes="Sample note",
    )
    fake_estimate = dict(
        id=0,
        estimate_number="1001",
        date=date(2026, 3, 1),
        expiration_date=date(2026, 3, 31),
        subtotal=Decimal("1250.00"),
        total=Decimal("1250.00"),
        customer=fake_customer,
        customer_name="Test Customer",
        status="pending",
        notes="Sample note",
    )
    gift = {
        "amount": Decimal("1250.00"),
        "date": date(2026, 3, 1),
        "number": "G-1001",
        "fair_value_amount": None,
        "fair_value_description": None,
        "in_kind_lines": [],
    }
    doc_label = terms("Estimate") if template_type == "estimate" else terms("Invoice")
    return {
        "invoice": fake_invoice,
        "inv": fake_invoice,
        "estimate": fake_estimate,
        "est": fake_estimate,
        "customer": fake_customer,
        "customer_name": "Test Customer",
        # the customer's contacts by name (#1959)
        **SAMPLE_CONTACT_VARIABLES,
        "donor": fake_donor,
        "donor_name": "Test Donor",
        "gift": gift,
        "irs": irs_statement(company, gift["amount"]),
        "company": company,
        "doc_label": doc_label,
        "pay_url": "https://example.com/pay/sample-token",
        "amount": gift["amount"],
        "total_due": gift["amount"],
        "terms": terms,
        # the pay stub email (#1950): the made-up employee its preview uses
        **{
            name: value
            for name, value in stub_emails.template_context(
                _SAMPLE_EMPLOYEE,
                _SAMPLE_PAY_RUN,
                company_settings,
                stub_password.DEFAULT,
            ).items()
            if name != "company"
        },
    }


@router.post("/{template_id}/send-test")
def send_test_template(
    template_id: int, request: Request, db: Session = Depends(get_db)
):
    """Render the saved template with sample data and mail it to the
    configured From address (#1655), so the operator can see the real email
    without creating or touching a document."""
    from jinja2 import TemplateError

    from app.routes._roles import reads_mail_server_words
    from app.services.email_errors import send_failed_detail, sent_answer
    from app.services.email_service import (
        render_subject,
        send_email,
        template_env,
    )
    from app.services.settings_service import get_all_settings
    from app.services.terminology import terms_from_db

    template = db.query(EmailTemplate).filter(EmailTemplate.id == template_id).first()
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")

    settings = get_all_settings(db)
    terms = terms_from_db(db)
    context = _test_template_context(template.template_type, settings, terms)
    env = template_env()
    try:
        subject = render_subject(env, template.subject_template, context)
        body = env.from_string(template.body_template).render(**context)
    except (TemplateError, Exception) as exc:
        raise HTTPException(
            status_code=400,
            detail=(
                "Template could not be rendered. Check the template "
                "variables and syntax."
            ),
        ) from exc

    to_email = (
        settings.get("smtp_from_email") or settings.get("smtp_user") or ""
    ).strip()
    entity_type = "email_template_test"
    sent = send_email(
        db=db,
        to_email=to_email,
        subject=subject,
        html_body=body,
        entity_type=entity_type,
        entity_id=template.id,
    )
    if not sent:
        raise HTTPException(
            status_code=502,
            detail=send_failed_detail(
                db,
                entity_type,
                template.id,
                reads_mail_server_words(request),
            ),
        )
    return sent_answer(db, entity_type, template.id)
