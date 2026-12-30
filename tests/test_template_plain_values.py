"""A template a person can edit is given plain values, and reads nothing else.

An email template and a reminder's wording are text a signed-in person
writes. They were rendered with the invoice, estimate or donor record itself
in reach, and a record's public attributes lead to the database it was read
from. Now each is rendered with a copy of the record's fields
(app/services/template_values.py), and the sandbox reads an attribute or an
item, and calls a method, only on a plain value: a record put in a context
by mistake renders as nothing."""

from datetime import date
from decimal import Decimal

import pytest
from jinja2.exceptions import SecurityError, UndefinedError

from app.models.contacts import Customer
from app.models.estimates import Estimate, EstimateLine
from app.models.invoices import Invoice, InvoiceLine, InvoiceStatus
from app.models.items import Item
from app.services.email_service import (
    estimate_email_context,
    invoice_email_context,
    template_env,
)
from app.services.template_values import PlainValuesSandbox, not_plain
from app.services.terminology import Terms

COMPANY = {"company_name": "Pike Plumbing LLC", "company_type": "business"}


@pytest.fixture
def item(db_session):
    it = Item(name="Copper elbow", item_type="product", rate=Decimal("4"))
    db_session.add(it)
    db_session.commit()
    return it


@pytest.fixture
def invoice(db_session, seed_customer, item):
    seed_customer.email = "client@example.com"
    inv = Invoice(
        invoice_number="PV-1",
        customer_id=seed_customer.id,
        date=date(2026, 9, 1),
        due_date=date(2026, 9, 15),
        subtotal=Decimal("125"),
        total=Decimal("125"),
        balance_due=Decimal("125"),
        status=InvoiceStatus.SENT,
        notes="Thank you.",
    )
    inv.lines.append(
        InvoiceLine(
            item_id=item.id,
            description="Elbows, half inch",
            quantity=Decimal("25"),
            rate=Decimal("5"),
            amount=Decimal("125"),
            line_order=0,
        )
    )
    db_session.add(inv)
    db_session.commit()
    return inv


@pytest.fixture
def estimate(db_session, seed_customer, item):
    est = Estimate(
        estimate_number="PV-E1",
        customer_id=seed_customer.id,
        date=date(2026, 9, 1),
        expiration_date=date(2026, 10, 1),
        subtotal=Decimal("1250"),
        total=Decimal("1250"),
    )
    est.lines.append(
        EstimateLine(
            item_id=item.id,
            description="Repipe",
            quantity=Decimal("1"),
            rate=Decimal("1250"),
            amount=Decimal("1250"),
            line_order=0,
        )
    )
    db_session.add(est)
    db_session.commit()
    return est


def _preview(client, body, subject="S", **which):
    return client.post(
        "/api/email-templates/preview",
        json={"subject_template": subject, "body_template": body, **which},
    )


# ── rule 1: every context is plain values ────────────────────────────────


def test_an_invoice_email_is_given_a_copy_of_the_fields(invoice):
    ctx = invoice_email_context(invoice, COMPANY, pay_url="https://example.com/p")
    assert not_plain(ctx) == []
    inv = ctx["invoice"]
    assert ctx["inv"] is inv
    assert inv["invoice_number"] == "PV-1" and inv["total"] == Decimal("125")
    assert inv["customer"]["name"] == "Test Customer"
    assert inv["customer"]["full_name"] == "Test Customer"
    assert inv["contact"] is None
    assert [ln["description"] for ln in inv["lines"]] == ["Elbows, half inch"]
    assert inv["lines"][0]["item"]["name"] == "Copper elbow"


def test_an_estimate_email_is_given_a_copy_of_the_fields(estimate):
    ctx = estimate_email_context(estimate, COMPANY)
    assert not_plain(ctx) == []
    est = ctx["estimate"]
    assert ctx["est"] is est
    assert est["estimate_number"] == "PV-E1" and est["job"] is None
    assert est["customer"]["name"] == "Test Customer"
    assert est["lines"][0]["item"]["name"] == "Copper elbow"


def test_a_donor_letter_is_given_a_copy_of_the_donor(db_session, monkeypatch):
    from app.services import donor_documents

    donor = Customer(name="Ada Giver", salutation="Dear Ada", is_active=True)
    db_session.add(donor)
    db_session.commit()
    seen = {}

    def keep(db, name, context):
        seen.update(context)
        return "S", "B"

    monkeypatch.setattr(
        "app.services.email_service.render_template_from_db", keep, raising=True
    )
    gift = {
        "amount": Decimal("50"),
        "date": date(2026, 3, 1),
        "number": "G-1",
        "fair_value_amount": None,
        "fair_value_description": None,
        "in_kind_lines": [],
    }
    donor_documents.render_acknowledgment(
        db_session, {**COMPANY, "company_type": "nonprofit"}, donor, gift
    )
    assert not_plain(seen) == []
    assert seen["donor"]["salutation"] == "Dear Ada"


@pytest.mark.parametrize("kind", ["invoice", "estimate", "donation", "statement", ""])
def test_a_test_send_is_given_plain_values(kind):
    from app.routes.email_templates import _test_template_context

    ctx = _test_template_context(kind, dict(COMPANY), Terms("business"))
    assert not_plain(ctx) == []
    assert ctx["invoice"]["customer"]["name"] == "Test Customer"


def test_a_reminder_is_given_plain_values_in_the_same_sandbox():
    from app.services import collections

    assert isinstance(collections._env, PlainValuesSandbox)
    assert not_plain(collections._SAMPLE_CONTEXT) == []


def test_the_check_names_what_is_not_plain(invoice):
    found = not_plain({"a": 1, "docs": [{"n": "x"}, {"doc": invoice}]})
    assert found == ["docs[1].doc: Invoice"]


# ── what a template could read before, it reads now ──────────────────────


def test_a_saved_template_reads_the_fields_it_always_could(client, invoice):
    body = (
        "{{ invoice.invoice_number }}|{{ inv.customer.name }}|"
        "{{ invoice.total | currency }}|{{ invoice.due_date | fdate }}|"
        "{% for ln in invoice.lines %}{{ loop.index }}:{{ ln.description }}"
        " ({{ ln.item.name }}) {{ ln.amount | currency }}{% endfor %}|"
        "{{ invoice.status.value }}|{{ invoice.date.strftime('%Y') }}|"
        "{{ company.get('company_name', 'x') }}|{{ terms('Customer') }}|"
        "{{ 'No. {}'.format(invoice.invoice_number) }}|"
        "{{ '%.2f' | format(invoice.balance_due | float) }}|"
        "{{ invoice.notes.upper() }}"
    )
    r = _preview(client, body, invoice_id=invoice.id)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["html_body"].split("|")[:3] == ["PV-1", "Test Customer", "$125.00"]
    assert "1:Elbows, half inch (Copper elbow) $125.00" in got["html_body"]
    assert got["html_body"].split("|")[5:7] == ["sent", "2026"]
    assert got["html_body"].endswith("|Customer|No. PV-1|125.00|THANK YOU.")
    assert got["resolved_to_nothing"] == []


def test_the_shipped_templates_render_for_a_real_document(client, invoice, estimate):
    from app.routes.email_templates import DEFAULT_TEMPLATES

    for tpl in DEFAULT_TEMPLATES:
        if tpl["name"] not in ("invoice_email", "estimate_email"):
            continue
        which = (
            {"invoice_id": invoice.id}
            if tpl["name"] == "invoice_email"
            else {"estimate_id": estimate.id, "template_name": "estimate_email"}
        )
        r = _preview(client, tpl["body_template"], tpl["subject_template"], **which)
        assert r.status_code == 200, (tpl["name"], r.text)
        number = "PV-1" if tpl["name"] == "invoice_email" else "PV-E1"
        assert number in r.json()["subject"] and number in r.json()["html_body"]


def test_the_built_in_invoice_email_reads_the_copy(invoice):
    from app.services.email_service import render_invoice_email_parts

    subject, body = render_invoice_email_parts(invoice, COMPANY)
    assert subject == "Invoice #PV-1 from Pike Plumbing LLC"
    assert "Dear Test Customer" in body and "125.00" in body


# ── rule 2: nothing is read from, or called on, what is not plain ────────


class _Thing:
    name = "a thing"

    def __getitem__(self, key):
        return "an item"

    def run(self):
        return "it ran"


def test_a_record_in_a_context_reads_as_nothing(invoice):
    env = template_env()
    out = env.from_string(
        "[{{ rec.id }}][{{ rec.invoice_number }}][{{ rec['id'] }}]"
        "[{{ rec.customer }}][{{ rec | attr('id') }}]"
        "[{{ [rec] | map(attribute='invoice_number') | join }}]"
        "[{{ '{0.invoice_number}'.format(rec) }}]"
    ).render(rec=invoice)
    assert out == "[][][][][][][]"


def test_nothing_is_read_from_an_object_that_is_not_a_plain_value():
    env = template_env()
    out = env.from_string("[{{ t.name }}][{{ t['k'] }}][{{ t.run }}]").render(
        t=_Thing()
    )
    assert out == "[][][]"


@pytest.mark.parametrize(
    "text",
    ["{{ t.run() }}", "{{ f() }}", "{{ kind() }}", "{{ t.name.upper() }}"],
)
def test_nothing_is_called_on_one(text):
    env = template_env()
    with pytest.raises((SecurityError, UndefinedError)):
        env.from_string(text).render(t=_Thing(), f=_Thing().run, kind=_Thing)


def test_the_preview_shows_nothing_of_what_a_record_leads_to(client, invoice):
    r = _preview(
        client,
        "[{{ invoice.registry }}][{{ invoice.metadata }}]"
        "[{{ inv.customer.invoices }}][{{ invoice.transaction }}]",
        invoice_id=invoice.id,
    )
    assert r.status_code == 200, r.text
    assert r.json()["html_body"] == "[][][][]"
    assert set(r.json()["resolved_to_nothing"]) >= {"registry", "metadata"}


def test_what_jinja_gives_every_template_still_works():
    env = template_env()
    out = env.from_string(
        "{% macro twice(x) %}{{ x }}{{ x }}{% endmacro %}"
        "{% set ns = namespace(n=0) %}"
        "{% for i in range(3) %}{% set ns.n = ns.n + i %}{{ loop.cycle('a', 'b') }}"
        "{% endfor %}|{{ ns.n }}|{{ twice('x') }}|{{ dict(a=1).get('a') }}|"
        "{{ words | join(',') }}|{{ words[0].title() }}|{{ rows | sum(attribute='n') }}"
    ).render(words=["one", "two"], rows=[{"n": 1}, {"n": 2}])
    assert out == "aba|3|xx|1|one,two|One|3"


# ---------------------------------------------------------------------------
# Roles: the templates are company settings, an administrator's to change
# ---------------------------------------------------------------------------


def _token_client(client, label, role):
    from fastapi.testclient import TestClient

    from app.main import app

    r = client.post("/api/tokens", json={"label": label, "role": role})
    assert r.status_code == 201, r.text
    api = TestClient(app)
    api.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return api


def test_only_an_administrator_changes_previews_or_test_sends_a_template(client):
    assert client.post("/api/email-templates/seed-defaults").status_code == 200
    templates = client.get("/api/email-templates").json()
    one = next(t for t in templates if t["name"] == "invoice_email")
    change = {
        "subject_template": one["subject_template"],
        "body_template": one["body_template"],
    }
    typed = {"subject_template": "Hello", "body_template": "<p>Hello</p>"}
    for role in ("bookkeeper", "accountant", "readonly"):
        api = _token_client(client, f"{role}-bot", role)
        # every role reads them
        assert api.get("/api/email-templates").status_code == 200, role
        assert api.get(f"/api/email-templates/{one['id']}").status_code == 200, role
        for method, path, body in (
            ("PUT", f"/api/email-templates/{one['id']}", change),
            ("POST", "/api/email-templates/preview", typed),
            ("POST", f"/api/email-templates/{one['id']}/send-test", None),
            ("POST", "/api/email-templates/seed-defaults", None),
        ):
            r = api.request(method, path, json=body)
            assert r.status_code == 403, (role, method, path, r.status_code)
    # signed in as the administrator: the change is saved
    assert (
        client.put(f"/api/email-templates/{one['id']}", json=change).status_code == 200
    )


# ---- the 2.34.1 gate's readings --------------------------------------------


def test_the_attr_filter_reads_a_field_of_the_copy(client, invoice):
    r = _preview(
        client,
        "{{ invoice|attr('total')|currency }}|{{ invoice|attr('nothing_here') }}|"
        "{{ invoice|attr('__class__') }}",
        invoice_id=invoice.id,
    )
    assert r.status_code == 200, r.text
    assert r.json()["html_body"] == "$125.00||"
    assert "nothing_here" in r.json()["resolved_to_nothing"]


def test_a_name_counted_or_added_up_is_named_when_it_is_not_there(client, invoice):
    r = _preview(
        client,
        "{{ invoice.customer.invoices|length }}|"
        "{{ invoice.customer.invoices|sum(attribute='balance_due')|currency }}|"
        "{% if invoice.customer.nothing_guarded %}x{% endif %}",
        invoice_id=invoice.id,
    )
    assert r.status_code == 200, r.text
    assert r.json()["html_body"] == "0|$0.00|"
    assert r.json()["resolved_to_nothing"] == ["invoices"]


def test_a_copy_printed_whole_is_nothing(client, invoice):
    r = _preview(
        client,
        "[{{ invoice }}][{{ invoice.customer }}][{{ invoice.lines }}]"
        "[{{ invoice.lines[0].item }}][{{ invoice.invoice_number }}]",
        invoice_id=invoice.id,
    )
    assert r.status_code == 200, r.text
    body = r.json()["html_body"]
    assert body.startswith("[][][") and body.endswith("][][PV-1]")
    for word in ("Test Customer", "125", "Copper", "token", "cost"):
        assert word not in body
