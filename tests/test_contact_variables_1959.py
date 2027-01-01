"""#1959: a customer's contacts by name, for customized emails and documents.

`{{ contact_name }}` is the person a document is addressed to and is never
blank; `{{ contact1_name }}` to `{{ contact3_name }}` are the customer's
contacts in the order its page lists them. One function builds them
(contacts.contact_variables), so an email and a printed page agree. The
emails and documents SlowBooks Pro comes with do not use them and read as
they did.
"""

import re
from pathlib import Path

import pytest

from app.models.contacts import Customer
from app.models.estimates import Estimate
from app.models.invoices import Invoice
from app.routes.email_templates import DEFAULT_TEMPLATES, _test_template_context
from app.services import pdf_service
from app.services.contacts import (
    CONTACT_VARIABLES,
    SAMPLE_CONTACT_VARIABLES,
    contact_variables,
)
from app.services.email_service import (
    estimate_email_context,
    invoice_email_context,
    render_estimate_email_parts,
    render_invoice_email_parts,
    render_subject,
    template_env,
)
from app.services.local_templates import ENV_VAR
from app.services.pdf_service import _jinja_env
from app.services.settings_service import get_all_settings
from app.services.template_values import not_plain

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.usefixtures("seed_accounts")

BLANK = {"contact1_name": "", "contact2_name": "", "contact3_name": ""}
SUBJECT = "For {{ contact_name }} at {{ customer_name }}"
BODY = (
    "<p>Dear {{ contact_name }},</p>"
    "<p>1={{ contact1_name }}; 2={{ contact2_name }}; 3={{ contact3_name }}.</p>"
)
LOCAL_PAGE = """<!DOCTYPE html>
<html><head></head><body>
<p id="to">Attention {{ contact_name }}</p>
<p id="all">[{{ contact1_name }}|{{ contact2_name }}|{{ contact3_name }}]</p>
</body></html>
"""


def _customer(client, name="Harbor Supply", **kw):
    body = {"name": name, "email": "office@harbor.test", **kw}
    r = client.post("/api/customers", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _contact(client, customer, **body):
    r = client.post(f"/api/customers/{customer['id']}/contacts", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _three(client, customer):
    """Three contacts; the second receives invoices, the third statements."""
    return [
        _contact(client, customer, first_name="Ana", last_name="First"),
        _contact(
            client,
            customer,
            first_name="Ben",
            last_name="Second",
            email="ben@harbor.test",
            receives_invoices=True,
        ),
        _contact(
            client,
            customer,
            first_name="Cal",
            last_name="Third",
            email="cal@harbor.test",
            receives_statements=True,
        ),
    ]


def _invoice(client, customer, **kw):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": customer["id"],
            "date": "2026-09-01",
            "terms": "Net 30",
            "tax_rate": 0,
            "lines": [{"description": "Site plan review", "quantity": 2, "rate": 150}],
            **kw,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _estimate(client, customer):
    r = client.post(
        "/api/estimates",
        json={
            "customer_id": customer["id"],
            "date": "2026-09-01",
            "lines": [{"description": "Survey", "quantity": 1, "rate": 400}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _row(db, model, row_id):
    db.expire_all()
    return db.query(model).filter(model.id == row_id).one()


def _save_template(client, name, subject=SUBJECT, body=BODY):
    """Put our wording on the saved template of this name, through the
    routes a person's edit goes through."""
    rows = {t["name"]: t for t in client.get("/api/email-templates").json()}
    r = client.put(
        f"/api/email-templates/{rows[name]['id']}",
        json={"subject_template": subject, "body_template": body},
    )
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
def local_dir(tmp_path, monkeypatch):
    folder = tmp_path / "local-templates"
    folder.mkdir()
    monkeypatch.setenv(ENV_VAR, str(folder))
    _jinja_env.cache.clear()
    yield folder
    _jinja_env.cache.clear()


@pytest.fixture
def builtin_only(monkeypatch):
    monkeypatch.delenv(ENV_VAR, raising=False)
    monkeypatch.delenv("SLOWBOOKS_DATA_DIR", raising=False)
    _jinja_env.cache.clear()
    yield
    _jinja_env.cache.clear()


# ---------------------------------------------------------------------------
# the one function
# ---------------------------------------------------------------------------


def test_with_no_contacts_the_name_is_the_customers_and_the_rest_blank(
    client, db_session
):
    cust = _customer(client)
    row = _row(db_session, Customer, cust["id"])
    for document in ("invoice", "estimate", "statement", "reminder", "collection"):
        assert contact_variables(row, document) == {
            "contact_name": "Harbor Supply",
            **BLANK,
        }
    assert tuple(contact_variables(row)) == CONTACT_VARIABLES


def test_the_addressed_contact_follows_the_kind_of_document(client, db_session):
    cust = _customer(client)
    _three(client, cust)
    row = _row(db_session, Customer, cust["id"])
    numbered = {
        "contact1_name": "Ana First",
        "contact2_name": "Ben Second",
        "contact3_name": "Cal Third",
    }
    # the second contact receives invoices, and estimates go where they go
    for document in ("invoice", "estimate"):
        assert contact_variables(row, document) == {
            "contact_name": "Ben Second",
            **numbered,
        }
    assert contact_variables(row, "statement")["contact_name"] == "Cal Third"
    # nobody receives reminders: the first contact
    for document in ("reminder", "collection", None):
        assert contact_variables(row, document) == {
            "contact_name": "Ana First",
            **numbered,
        }
    # the Attn contact picked on the document itself comes first
    assert (
        contact_variables(row, "invoice", addressed_to="Dee Fourth")["contact_name"]
        == "Dee Fourth"
    )


def test_the_numbered_names_follow_the_customers_page(client, db_session):
    """The page lists the primary contact first, then as added; a contact
    made inactive is never written to, and a desk goes by its title."""
    cust = _customer(client)
    made = _three(client, cust)
    _contact(client, cust, title="Accounts Payable")
    r = client.put(
        f"/api/customers/{cust['id']}/contacts/{made[2]['id']}",
        json={"is_primary": True},
    )
    assert r.status_code == 200, r.text
    r = client.delete(f"/api/customers/{cust['id']}/contacts/{made[0]['id']}")
    assert r.status_code == 200, r.text

    listed = client.get(f"/api/customers/{cust['id']}/contacts").json()
    on_page = [c["display_name"] for c in listed if c["is_active"]]
    assert on_page == ["Cal Third", "Ben Second", "Accounts Payable"]

    row = _row(db_session, Customer, cust["id"])
    got = contact_variables(row, "reminder")
    assert [got[k] for k in CONTACT_VARIABLES[1:]] == on_page
    assert got["contact_name"] == "Cal Third"


def test_a_sample_that_is_no_row_and_a_missing_customer_answer(db_session):
    from types import SimpleNamespace

    sample = SimpleNamespace(id=7, name="Sample Customer")
    assert contact_variables(sample, "invoice") == {
        "contact_name": "Sample Customer",
        **BLANK,
    }
    assert contact_variables(None, "invoice", customer_name="Customer") == {
        "contact_name": "Customer",
        **BLANK,
    }


# ---------------------------------------------------------------------------
# emails
# ---------------------------------------------------------------------------


def test_an_invoice_email_names_the_contact_that_receives_invoices(client, db_session):
    cust = _customer(client)
    _three(client, cust)
    inv = _row(db_session, Invoice, _invoice(client, cust)["id"])
    settings = get_all_settings(db_session)
    _save_template(client, "invoice_email")

    subject, body = render_invoice_email_parts(inv, settings, db=db_session)
    assert subject == "For Ben Second at Harbor Supply"
    assert "<p>Dear Ben Second,</p>" in body
    assert "<p>1=Ana First; 2=Ben Second; 3=Cal Third.</p>" in body

    ctx = invoice_email_context(inv, settings)
    assert not_plain(ctx) == []  # template_values, rule 1


def test_an_invoice_email_with_no_contacts_names_the_customer(client, db_session):
    cust = _customer(client)
    inv = _row(db_session, Invoice, _invoice(client, cust)["id"])
    _save_template(client, "invoice_email")

    subject, body = render_invoice_email_parts(
        inv, get_all_settings(db_session), db=db_session
    )
    assert subject == "For Harbor Supply at Harbor Supply"
    assert "<p>Dear Harbor Supply,</p>" in body
    assert "<p>1=; 2=; 3=.</p>" in body


def test_an_estimate_email_gets_the_same_names(client, db_session):
    cust = _customer(client)
    _three(client, cust)
    est = _row(db_session, Estimate, _estimate(client, cust)["id"])
    settings = get_all_settings(db_session)
    _save_template(client, "estimate_email")

    subject, body = render_estimate_email_parts(db_session, est, settings)
    assert subject == "For Ben Second at Harbor Supply"
    assert "<p>1=Ana First; 2=Ben Second; 3=Cal Third.</p>" in body
    assert not_plain(estimate_email_context(est, settings)) == []


def test_the_attn_contact_on_the_invoice_is_who_it_is_addressed_to(client, db_session):
    cust = _customer(client)
    made = _three(client, cust)
    inv = _invoice(client, cust, contact_id=made[2]["id"])
    row = _row(db_session, Invoice, inv["id"])
    assert row.contact_name == "Cal Third"
    ctx = invoice_email_context(row, get_all_settings(db_session))
    assert ctx["contact_name"] == "Cal Third"
    assert ctx["contact2_name"] == "Ben Second"


def test_a_contacts_name_is_escaped_in_the_body_and_not_in_the_subject(
    client, db_session
):
    cust = _customer(client, name="Pike & Sons <Plumbing>")
    _contact(client, cust, first_name="Kit <b>", last_name="O'Dell & Co")
    inv = _row(db_session, Invoice, _invoice(client, cust)["id"])
    _save_template(
        client,
        "invoice_email",
        subject="{{ contact_name }}",
        body="<p>{{ contact_name }} / {{ contact1_name }} / {{ customer_name }}</p>",
    )
    subject, body = render_invoice_email_parts(
        inv, get_all_settings(db_session), db=db_session
    )
    # a subject is a header, as typed; the customer's name is the same
    assert subject == "Kit <b> O'Dell & Co"
    escaped = "Kit &lt;b&gt; O&#39;Dell &amp; Co"
    assert f"<p>{escaped} / {escaped} / Pike &amp; Sons &lt;Plumbing&gt;</p>" in body
    assert "<b>" not in body


def test_the_template_preview_and_save_take_the_new_names(client, db_session):
    cust = _customer(client)
    _three(client, cust)
    inv = _invoice(client, cust)
    saved = _save_template(client, "invoice_email")
    assert saved["body_template"] == BODY

    r = client.post(
        "/api/email-templates/preview",
        json={
            "invoice_id": inv["id"],
            "subject_template": SUBJECT,
            "body_template": BODY,
        },
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["subject"] == "For Ben Second at Harbor Supply"
    assert "Dear Ben Second," in out["html_body"]
    # none of the names is reported as a blank the template cannot use
    assert out["resolved_to_nothing"] == []


def test_the_preview_reports_no_blank_for_a_customer_without_contacts(client):
    cust = _customer(client)
    inv = _invoice(client, cust)
    r = client.post(
        "/api/email-templates/preview",
        json={
            "invoice_id": inv["id"],
            "subject_template": SUBJECT,
            "body_template": BODY,
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["resolved_to_nothing"] == []
    assert "1=; 2=; 3=." in r.json()["html_body"]


def test_send_test_sample_values_hold_every_name(db_session):
    from app.services.terminology import terms_from_db

    terms = terms_from_db(db_session)
    for kind in ("invoice", "estimate", "acknowledgment"):
        ctx = _test_template_context(kind, get_all_settings(db_session), terms)
        assert {k: ctx[k] for k in CONTACT_VARIABLES} == SAMPLE_CONTACT_VARIABLES
        body = template_env().from_string(BODY).render(**ctx)
        assert "Dear Pat Sample," in body


def test_a_donor_acknowledgment_gets_the_names(client, db_session):
    from app.services.donor_documents import ACK_TEMPLATE_NAME, render_acknowledgment

    cust = _customer(client, name="Rowan Giver")
    _contact(client, cust, first_name="Sam", last_name="Giver")
    _save_template(client, ACK_TEMPLATE_NAME)
    gift = {
        "amount": 100,
        "date": None,
        "number": "G-1",
        "fair_value_amount": None,
        "fair_value_description": None,
        "in_kind_lines": [],
    }
    subject, body = render_acknowledgment(
        db_session,
        get_all_settings(db_session),
        _row(db_session, Customer, cust["id"]),
        gift,
    )
    assert subject == "For Sam Giver at Rowan Giver"
    assert "1=Sam Giver; 2=; 3=." in body


# ---------------------------------------------------------------------------
# reminder rules
# ---------------------------------------------------------------------------


def test_a_reminder_rule_may_use_the_names_and_is_written_with_them(client, db_session):
    from app.services import collections as svc

    r = client.post(
        "/api/collections/rules",
        json={
            "days_from_due": 21,
            "subject": "{{ contact_name }}: {{ invoice_number }}",
            "body": "Hello {{ contact_name }} ({{ contact1_name }}, "
            "{{ contact2_name }}, {{ contact3_name }})",
            "enabled": True,
        },
    )
    assert r.status_code == 201, r.text
    # a name the rules do not have is still refused, and the sentence lists
    # the new ones among those that may be used
    r = client.post(
        "/api/collections/rules",
        json={
            "days_from_due": 22,
            "subject": "{{ contact4_name }}",
            "body": "Hello",
            "enabled": True,
        },
    )
    assert r.status_code == 400
    assert "contact4_name" in r.json()["detail"]
    assert "{{ contact3_name }}" in r.json()["detail"]

    cust = _customer(client)
    _three(client, cust)
    _contact(
        client,
        cust,
        first_name="Dot",
        last_name="Fourth",
        email="dot@harbor.test",
        receives_reminders=True,
    )
    inv = _row(db_session, Invoice, _invoice(client, cust)["id"])
    from app.services.terminology import terms_from_db

    ctx = svc._context(
        inv,
        [inv.customer],
        21,
        get_all_settings(db_session),
        terms_from_db(db_session),
        "USD",
    )
    assert ctx["contact_name"] == "Dot Fourth"
    assert ctx["contact1_name"] == "Ana First"
    rule = db_session.query(svc.InvoiceReminderRule).filter_by(days_from_due=21).one()
    subject, body = svc.render_reminder(rule, ctx, 21)
    assert subject.startswith("Dot Fourth: ")
    assert body == "Hello Dot Fourth (Ana First, Ben Second, Cal Third)"


# ---------------------------------------------------------------------------
# printed documents
# ---------------------------------------------------------------------------


def test_a_local_invoice_template_prints_the_names(client, local_dir):
    (local_dir / "invoice_pdf.html").write_text(LOCAL_PAGE, encoding="utf-8")
    cust = _customer(client)
    _three(client, cust)
    inv = _invoice(client, cust)
    r = client.get(f"/api/invoices/{inv['id']}/print-preview")
    assert r.status_code == 200, r.text[:300]
    assert '<p id="to">Attention Ben Second</p>' in r.text
    assert '<p id="all">[Ana First|Ben Second|Cal Third]</p>' in r.text


def test_a_local_invoice_template_with_no_contacts_prints_the_customer(
    client, local_dir
):
    (local_dir / "invoice_pdf.html").write_text(LOCAL_PAGE, encoding="utf-8")
    inv = _invoice(client, _customer(client))
    r = client.get(f"/api/invoices/{inv['id']}/print-preview")
    assert r.status_code == 200, r.text[:300]
    assert '<p id="to">Attention Harbor Supply</p>' in r.text
    assert '<p id="all">[||]</p>' in r.text


def test_a_local_template_escapes_a_contacts_name(client, local_dir):
    (local_dir / "invoice_pdf.html").write_text(LOCAL_PAGE, encoding="utf-8")
    cust = _customer(client)
    _contact(client, cust, first_name="Kit <b>", last_name="Dell & Co")
    inv = _invoice(client, cust)
    r = client.get(f"/api/invoices/{inv['id']}/print-preview")
    assert r.status_code == 200, r.text[:300]
    assert '<p id="to">Attention Kit &lt;b&gt; Dell &amp; Co</p>' in r.text
    assert "<b>" not in r.text


def test_local_estimate_and_statement_templates_print_the_names(client, local_dir):
    for name in ("estimate_pdf.html", "statement_pdf.html"):
        (local_dir / name).write_text(LOCAL_PAGE, encoding="utf-8")
    cust = _customer(client)
    _three(client, cust)
    est = _estimate(client, cust)
    _invoice(client, cust)

    r = client.get(f"/api/estimates/{est['id']}/print-preview")
    assert r.status_code == 200, r.text[:300]
    assert '<p id="to">Attention Ben Second</p>' in r.text

    r = client.get(
        f"/api/reports/customer-statement/{cust['id']}/print?as_of_date=2026-10-01"
    )
    assert r.status_code == 200, r.text[:300]
    # the third contact is the one that receives statements
    assert '<p id="to">Attention Cal Third</p>' in r.text
    assert '<p id="all">[Ana First|Ben Second|Cal Third]</p>' in r.text


# ---------------------------------------------------------------------------
# what SlowBooks Pro comes with does not change
# ---------------------------------------------------------------------------

_USES_A_NAME = re.compile(r"(?<![\w.])contact\d?_name\b")


def test_no_default_email_and_no_built_in_page_uses_the_names():
    """`inv.contact_name` (the Attn line, #1231) is the document's own
    field and was there before; the new names are the bare ones."""
    for tpl in DEFAULT_TEMPLATES:
        for field in ("subject_template", "body_template"):
            assert not _USES_A_NAME.search(tpl[field]), tpl["name"]
    for path in sorted((ROOT / "app" / "templates").rglob("*.html")):
        text = path.read_text(encoding="utf-8")
        assert not _USES_A_NAME.search(text), path.name
    from app.services import collections as svc

    for _days, subject, body in svc.DEFAULT_RULES:
        assert not _USES_A_NAME.search(subject + body)


def test_the_default_emails_read_the_same_with_and_without_the_names(
    client, db_session
):
    cust = _customer(client, name="Pike & Sons")
    _three(client, cust)
    inv = _row(db_session, Invoice, _invoice(client, cust)["id"])
    est = _row(db_session, Estimate, _estimate(client, cust)["id"])
    settings = get_all_settings(db_session)
    contexts = {
        "invoice": invoice_email_context(inv, settings, pay_url="https://pay.test/x"),
        "estimate": estimate_email_context(est, settings),
    }
    env = template_env()
    checked = 0
    for tpl in DEFAULT_TEMPLATES:
        with_names = contexts.get(tpl["template_type"])
        if with_names is None:
            continue
        assert with_names["contact_name"] == "Ben Second"
        without = {k: v for k, v in with_names.items() if k not in CONTACT_VARIABLES}
        for field in ("subject_template", "body_template"):
            if field == "subject_template":
                a = render_subject(env, tpl[field], with_names)
                b = render_subject(env, tpl[field], without)
            else:
                a = env.from_string(tpl[field]).render(**with_names)
                b = env.from_string(tpl[field]).render(**without)
            assert a.encode() == b.encode(), (tpl["name"], field)
            assert "Ben Second" not in a
            checked += 1
    assert checked == 4
    # the built-in body a company with no saved template sends
    page = pdf_service._jinja_env.get_template("invoice_email.html")
    with_names = contexts["invoice"]
    without = {k: v for k, v in with_names.items() if k not in CONTACT_VARIABLES}
    assert page.render(**with_names).encode() == page.render(**without).encode()


def test_the_built_in_pages_are_byte_identical_with_and_without_the_names(
    client, monkeypatch, builtin_only
):
    cust = _customer(client, name="Pike & Sons")
    _three(client, cust)
    inv = _invoice(client, cust)
    est = _estimate(client, cust)
    pages = [
        f"/api/invoices/{inv['id']}/print-preview",
        f"/api/estimates/{est['id']}/print-preview",
        f"/api/reports/customer-statement/{cust['id']}/print?as_of_date=2026-10-01",
    ]

    def fetch():
        out = []
        for url in pages:
            r = client.get(url)
            assert r.status_code == 200, r.text[:300]
            out.append(r.content)
        return out

    asked = []
    real = pdf_service.customer_contact_names

    def counted(*args, **kwargs):
        asked.append(args[1])
        return real(*args, **kwargs)

    monkeypatch.setattr(pdf_service, "customer_contact_names", counted)
    with_names = fetch()
    assert asked == ["invoice", "estimate", "statement"]

    monkeypatch.setattr(pdf_service, "customer_contact_names", lambda *a, **k: {})
    without = fetch()
    assert with_names == without
    for page in with_names:
        assert b"Ben Second" not in page and b"Ana First" not in page


# ---------------------------------------------------------------------------
# where a person reads which names there are
# ---------------------------------------------------------------------------


def test_the_settings_page_and_the_docs_list_the_names():
    js = (ROOT / "app" / "static" / "js" / "settings.js").read_text(encoding="utf-8")
    docs = (ROOT / "docs" / "local-templates.md").read_text(encoding="utf-8")
    features = (ROOT / "docs" / "features.md").read_text(encoding="utf-8")
    for name in CONTACT_VARIABLES:
        assert js.count("{{ %s }}" % name) >= 2, name  # the editor, the rules
        assert f"`{name}`" in docs, name
        assert "{{ %s }}" % name in features, name
