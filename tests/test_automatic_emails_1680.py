"""Automatic Emails (#1680): the page's answers, the pause of each kind and
who gets each. Every send is replaced where it is imported, so no mail
server is contacted."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.collections import CustomerStatement, InvoiceReminder
from app.models.contacts import Contact, Customer
from app.models.email_log import EmailLog
from app.models.invoices import Invoice, InvoiceStatus
from app.models.settings import DEFAULT_SETTINGS, Settings
from app.services import collections as runs
from app.services import email_pause
from app.services.settings_service import get_all_settings, set_setting

KINDS = ("reminders", "statements", "letters")


@pytest.fixture
def mail(monkeypatch, db_session):
    """An outbox: every send of the three runs lands in it."""
    calls = []

    def fake_send(**kw):
        calls.append(kw)
        return True

    monkeypatch.setattr("app.services.collections.send_email", fake_send)
    monkeypatch.setattr("app.services.email_service.send_email", fake_send)
    for name in ("generate_invoice_pdf", "generate_statement_pdf"):
        monkeypatch.setattr(f"app.services.collections.{name}", lambda *a, **k: b"%PDF")
    monkeypatch.setattr(
        "app.routes.reports.receivables.generate_collection_letter_pdf",
        lambda *a, **k: b"%PDF",
    )
    set_setting(db_session, "smtp_host", "smtp.test")
    db_session.commit()
    return calls


@pytest.fixture
def rules(db_session):
    runs.seed_default_rules(db_session)


def _customer(db, name="Acme", email="acme@example.com", **kw):
    c = Customer(name=name, email=email, is_active=kw.pop("is_active", True), **kw)
    db.add(c)
    db.commit()
    return c


def _invoice(db, cust, overdue=40, balance=100):
    due = date.today() - timedelta(days=overdue)
    inv = Invoice(
        invoice_number=f"A-{cust.id}-{overdue}",
        customer_id=cust.id,
        status=InvoiceStatus.SENT,
        date=due - timedelta(days=30),
        due_date=due,
        total=Decimal(balance),
        balance_due=Decimal(balance),
    )
    db.add(inv)
    db.commit()
    return inv


def _set(db, **values):
    for key, value in values.items():
        set_setting(db, key, value)
    db.commit()


def _pause(client, kind, paused=True):
    r = client.put(f"/api/automatic-emails/{kind}", json={"paused": paused})
    assert r.status_code == 200, r.text
    return r.json()


def _kind(client, kind):
    kinds = client.get("/api/automatic-emails").json()["kinds"]
    assert [k["kind"] for k in kinds] == list(KINDS)
    return next(k for k in kinds if k["kind"] == kind)


def _who(client, kind):
    r = client.get(f"/api/automatic-emails/{kind}/customers")
    assert r.status_code == 200, r.text
    return {i["customer_name"]: i for i in r.json()["items"]}


def _as(client, role):
    tok = client.post("/api/tokens", json={"label": role, "role": role}).json()["token"]
    api = TestClient(app)
    api.headers["Authorization"] = f"Bearer {tok}"
    return api


def _state(db):
    """Every customer's boxes and every setting but the pauses."""
    db.expire_all()
    boxes = {
        c.id: (c.monthly_statement, c.invoice_reminders_enabled, c.email)
        for c in db.query(Customer)
    }
    pauses = set(email_pause.PAUSE_SETTINGS.values())
    settings = {
        k: v
        for k, v in get_all_settings(db).items()
        if k not in pauses and k != runs.LAST_RUN_KEY
    }
    return boxes, settings


# ---- the pause -------------------------------------------------------------


def test_nothing_is_paused_by_default(client, db_session):
    for key in email_pause.PAUSE_SETTINGS.values():
        assert DEFAULT_SETTINGS[key] == "false"
    assert not any(email_pause.is_paused(db_session, k) for k in KINDS)
    r = client.put("/api/settings", json={"auto_email_pause_letters": "maybe"})
    assert r.status_code == 422


def test_paused_reminders_do_not_run_and_resume_the_same_day(
    client, db_session, rules, mail
):
    _invoice(db_session, _customer(db_session), overdue=8)
    _set(db_session, invoice_reminders_auto="true")
    before = _state(db_session)
    assert _pause(client, "reminders")["state"] == "paused"

    r = client.post("/api/collections/reminders/run-if-due").json()
    assert r == {"ran": False, "reason": "paused"}
    assert client.get("/api/collections/reminders/due").json()["paused"] is True
    r = client.post("/api/collections/reminders/run", json={})
    assert r.status_code == 400 and "are paused" in r.json()["detail"]
    assert mail == [] and db_session.query(InvoiceReminder).count() == 0
    # the day is not used up, so resuming sends today what was due
    assert not get_all_settings(db_session)[runs.LAST_RUN_KEY]
    assert _state(db_session) == before

    assert _pause(client, "reminders", False)["state"] == "on"
    assert _state(db_session) == before
    r = client.post("/api/collections/reminders/run-if-due").json()
    assert r["ran"] is True and r["sent"] == 1
    assert mail[0]["to_email"] == "acme@example.com"
    assert "8 days overdue" in mail[0]["subject"]


def test_remind_now_is_a_persons_own_send_and_is_not_held(
    client, db_session, rules, mail
):
    inv = _invoice(db_session, _customer(db_session), overdue=8)
    _pause(client, "reminders")
    r = client.post(f"/api/collections/invoices/{inv.id}/remind")
    assert r.status_code == 200 and len(mail) == 1


def test_paused_statements_send_nothing_and_resume_unchanged(client, db_session, mail):
    c = _customer(db_session, monthly_statement=True)
    _invoice(db_session, c)
    before = _state(db_session)
    _pause(client, "statements")
    assert client.get("/api/collections/statements/due").json()["paused"] is True
    r = client.post("/api/collections/statements/run", json={"force": True})
    assert r.status_code == 400 and "Monthly statements are paused" in r.text
    assert mail == [] and db_session.query(CustomerStatement).count() == 0
    assert _state(db_session) == before

    _pause(client, "statements", False)
    assert _state(db_session) == before
    r = client.post("/api/collections/statements/run", json={}).json()
    assert (r["sent"], r["failed"], r["skipped"]) == (1, 0, 0)
    assert mail[0]["entity_type"] == "statement"
    assert mail[0]["to_email"] == "acme@example.com"


def test_paused_letters_are_not_emailed_but_still_print(client, db_session, mail):
    _invoice(db_session, _customer(db_session), overdue=35)
    before = _state(db_session)
    _pause(client, "letters")
    url = "/api/reports/collection-letters"
    r = client.post(url, json={"letter_type": "30", "send_email": True})
    assert r.status_code == 400 and "Collection letters are paused" in r.text
    r = client.post(url, json={"letter_type": "30", "send_email": False}).json()
    assert (r["generated"], r["emailed"]) == (1, 0)
    assert mail == [] and _state(db_session) == before

    _pause(client, "letters", False)
    r = client.post(url, json={"letter_type": "30", "send_email": True}).json()
    assert (r["generated"], r["emailed"], r["errors"]) == (1, 1, [])
    assert mail[0]["entity_type"] == "collection"


def test_one_kinds_pause_leaves_the_others(client, db_session, rules, mail):
    c = _customer(db_session, monthly_statement=True)
    _invoice(db_session, c)
    _pause(client, "letters")
    assert client.post("/api/collections/reminders/run", json={}).json()["sent"] == 1
    assert client.post("/api/collections/statements/run", json={}).json()["sent"] == 1


@pytest.mark.parametrize("kind", KINDS)
def test_a_pause_during_a_run_stops_the_rest_of_it(
    client, db_session, rules, mail, monkeypatch, kind
):
    for n in range(3):
        c = _customer(db_session, name=f"C{n}", monthly_statement=True)
        _invoice(db_session, c)

    def send_then_pause(**kw):
        mail.append(kw)
        email_pause.set_paused(kw["db"], kind, True)
        kw["db"].commit()
        return True

    monkeypatch.setattr("app.services.collections.send_email", send_then_pause)
    monkeypatch.setattr("app.services.email_service.send_email", send_then_pause)
    if kind == "letters":
        r = client.post("/api/reports/collection-letters", json={"send_email": True})
        assert r.json()["emailed"] == 1
    else:
        r = client.post(f"/api/collections/{kind}/run", json={})
        got = r.json()
        assert (got["sent"], got["failed"], got["skipped"]) == (1, 0, 2)
    assert len(mail) == 1
    assert "the rest were not sent" in " ".join(r.json()["errors"])


# ---- the page's answer -----------------------------------------------------


def test_reminders_state_reason_counts_and_dates(client, db_session, rules, mail):
    _invoice(db_session, _customer(db_session), overdue=8)
    _invoice(db_session, _customer(db_session, "Opted out"), overdue=8)
    db_session.query(Customer).filter(Customer.name == "Opted out").update(
        {Customer.invoice_reminders_enabled: False}
    )
    db_session.commit()
    k = _kind(client, "reminders")
    assert k["state"] == "off" and "Send reminders automatically is Off" in k["why"]
    assert k["next_due"] is None and k["last_ran"] is None

    _set(db_session, invoice_reminders_auto="true")
    k = _kind(client, "reminders")
    today = date.today()
    assert (k["state"], k["why"], k["by_itself"]) == ("on", None, True)
    assert (k["applies_to"], k["ready"], k["left_out"]) == (2, 1, 1)
    assert k["next_due"] == today.isoformat()
    assert "Once a day" in k["schedule"] and "7 days overdue" in k["schedule"]

    client.post("/api/collections/reminders/run-if-due")
    k = _kind(client, "reminders")
    assert k["last_ran"] == today.isoformat()
    assert k["next_due"] == (today + timedelta(days=1)).isoformat()
    assert (k["ready"], k["left_out"]) == (0, 2)

    k = _pause(client, "reminders")
    assert (k["state"], k["paused"], k["next_due"]) == ("paused", True, None)
    assert "paused here" in k["why"]


def test_the_features_switch_shows_and_is_not_changed(client, db_session, rules, mail):
    _set(db_session, feature_email_reminders="false", invoice_reminders_auto="true")
    k = _kind(client, "reminders")
    assert k["state"] == "off" and k["feature_on"] is False
    assert k["why"] == "Email Reminders is turned off under Features"
    k = _kind(client, "statements")
    assert k["state"] == "off" and "hides the Collections page" in k["why"]
    # letters are sent from Reports, which the switch leaves alone
    assert _kind(client, "letters")["state"] == "on"
    k = _pause(client, "reminders")
    assert k["state"] == "off" and k["paused"] is True and "paused here" in k["why"]
    assert get_all_settings(db_session)["feature_email_reminders"] == "false"


def test_no_email_account_is_said_for_every_kind(client, db_session, rules):
    _set(db_session, invoice_reminders_auto="true")
    for kind in KINDS:
        k = _kind(client, kind)
        assert (k["state"], k["why"]) == ("off", "no email account is set up")


def test_no_rule_on_is_said(client, db_session, mail):
    _set(db_session, invoice_reminders_auto="true")
    k = _kind(client, "reminders")
    assert (k["state"], k["why"]) == ("off", "no reminder rule is on")


def test_statements_and_letters_last_sent_counts_and_no_next_date(
    client, db_session, mail
):
    c = _customer(db_session, monthly_statement=True)
    _customer(db_session, "No box")
    _customer(db_session, "Quiet", monthly_statement=True)
    _invoice(db_session, c)
    k = _kind(client, "statements")
    assert (k["state"], k["last_ran"], k["next_due"]) == ("on", None, None)
    assert k["by_itself"] is False and "Send monthly statements" in k["schedule"]
    assert (k["applies_to"], k["ready"], k["left_out"]) == (2, 1, 1)
    client.post("/api/collections/statements/run", json={})
    assert _kind(client, "statements")["last_ran"] == date.today().isoformat()

    k = _kind(client, "letters")
    assert (k["state"], k["applies_to"], k["ready"]) == ("on", 1, 1)
    assert k["last_ran"] is None and k["next_due"] is None
    noon = datetime.now().replace(hour=12).astimezone(timezone.utc)
    for status, days in (("sent", 5), ("failed", 1)):
        db_session.add(
            EmailLog(
                entity_type="collection",
                entity_id=c.id,
                recipient="acme@example.com",
                status=status,
                sent_at=noon - timedelta(days=days),
            )
        )
    db_session.commit()
    want = (date.today() - timedelta(days=5)).isoformat()
    assert _kind(client, "letters")["last_ran"] == want


def test_the_page_only_reads(client, db_session, rules, mail):
    c = _customer(db_session, monthly_statement=True)
    _invoice(db_session, c)
    # a send that never finished is left for a run to put right
    old = datetime.now(timezone.utc) - timedelta(hours=2)
    db_session.add(
        CustomerStatement(
            customer_id=c.id,
            period=runs.period_of(date.today()),
            status="sending",
            recipient="acme@example.com",
            balance=1,
            sent_at=old,
        )
    )
    db_session.commit()
    before, rows = _state(db_session), db_session.query(Settings).count()
    client.get("/api/automatic-emails")
    for kind in KINDS:
        _who(client, kind)
    db_session.expire_all()
    assert mail == [] and _state(db_session) == before
    assert db_session.query(Settings).count() == rows
    assert db_session.query(CustomerStatement).one().status == "sending"


# ---- who gets it -----------------------------------------------------------


def _contact(db, cust, email, **flags):
    db.add(Contact(customer_id=cust.id, first_name="Pat", email=email, **flags))
    db.commit()


def test_who_gets_reminders_and_why_not(client, db_session, rules, mail):
    ok = _customer(db_session, "Ok")
    _contact(db_session, ok, "desk@example.com", receives_reminders=True)
    by_contact = _customer(db_session, "By contact", email=None)
    _contact(db_session, by_contact, "ap@example.com", receives_reminders=True)
    box_off = _customer(db_session, "Box off", email=None)
    _contact(db_session, box_off, "ap@example.com", receives_statements=True)
    others = [
        ok,
        by_contact,
        box_off,
        _customer(db_session, "No email", email=None),
        _customer(db_session, "Opted out", invoice_reminders_enabled=False),
        _customer(db_session, "Gone", is_active=False),
    ]
    for c in others:
        _invoice(db_session, c, overdue=8)
    _invoice(db_session, _customer(db_session, "Not due"), overdue=-20)
    _invoice(db_session, _customer(db_session, "Just late"), overdue=1)

    who = _who(client, "reminders")
    assert "Not due" not in who
    assert who["Ok"]["will_send"] and who["Ok"]["reason"] is None
    assert (who["Ok"]["to"], who["Ok"]["cc"]) == (
        "acme@example.com",
        ["desk@example.com"],
    )
    assert who["By contact"]["to"] == "ap@example.com"
    reasons = {n: r["reason"] for n, r in who.items() if not r["will_send"]}
    assert reasons.pop("Box off").endswith(
        "Receives box for reminders and collection letters is ticked"
    )
    assert reasons == {
        "No email": "no email address on file",
        "Opted out": "reminders are turned off for this customer",
        "Gone": "customer is inactive",
        "Just late": "the next reminder is not due yet",
    }
    # the page and a run agree on who is written to
    client.post("/api/collections/reminders/run", json={})
    assert len(mail) == sum(r["will_send"] for r in who.values()) == 2
    after = _who(client, "reminders")["Ok"]
    assert after["reason"] == "the next reminder is not due yet"


def test_a_customer_past_every_rule_that_went_says_so(client, db_session, rules, mail):
    _invoice(db_session, _customer(db_session), overdue=40)
    assert _who(client, "reminders")["Acme"]["will_send"]
    client.post("/api/collections/reminders/run", json={})
    row = _who(client, "reminders")["Acme"]
    assert row["reason"] == "every reminder reached so far has gone out"


def test_a_tenant_billed_with_its_property_follows_the_setting(
    client, db_session, rules, mail
):
    prop = _customer(db_session, "Property", email="prop@example.com")
    tenant = _customer(
        db_session,
        "Tenant",
        email=None,
        parent_customer_id=prop.id,
        bill_with_parent=True,
    )
    _invoice(db_session, tenant, overdue=8)
    row = _who(client, "reminders")["Tenant"]
    assert row["to"] == "prop@example.com" and row["will_send"]
    _set(db_session, invoice_reminders_billed_sub_to="tenant")
    assert _who(client, "reminders")["Tenant"]["reason"] == "no email address on file"


def test_who_gets_statements_and_why_not(client, db_session, mail):
    ok = _customer(db_session, "Ok", monthly_statement=True)
    _contact(db_session, ok, "desk@example.com", receives_statements=True)
    box_off = _customer(db_session, "Box off", email=None, monthly_statement=True)
    _contact(db_session, box_off, "ap@example.com", receives_reminders=True)
    none = _customer(db_session, "No email", email=None, monthly_statement=True)
    gone = _customer(db_session, "Gone", monthly_statement=True, is_active=False)
    for c in (ok, box_off, none, gone):
        _invoice(db_session, c)
    _customer(db_session, "Quiet", monthly_statement=True)
    _customer(db_session, "No box")
    _customer(db_session, "Gone, no box", is_active=False)

    who = _who(client, "statements")
    assert who["Ok"]["will_send"] and who["Ok"]["cc"] == ["desk@example.com"]
    reasons = {n: r["reason"] for n, r in who.items() if not r["will_send"]}
    assert reasons.pop("Box off").endswith("Receives box for statements is ticked")
    assert reasons == {
        "No email": "no email address on file",
        "Gone": "customer is inactive",
        "Quiet": "nothing owed and no activity in the last month",
        "No box": "Send a monthly statement is not ticked",
    }
    client.post("/api/collections/statements/run", json={})
    assert [m["to_email"] for m in mail] == ["acme@example.com"]
    row = _who(client, "statements")["Ok"]
    assert row["reason"] == "already sent this month"
    assert row["last_sent"] == date.today().isoformat()


def test_who_gets_letters(client, db_session, mail):
    late = _customer(db_session, "Late", invoice_reminders_enabled=False)
    _invoice(db_session, late, overdue=31)
    _invoice(db_session, late, overdue=95)
    _invoice(db_session, _customer(db_session, "No email", email=None), overdue=31)
    _invoice(db_session, _customer(db_session, "Early"), overdue=29)
    who = _who(client, "letters")
    assert set(who) == {"Late", "No email"}
    assert (who["Late"]["invoices"], who["Late"]["days_overdue"]) == (2, 95)
    assert who["No email"]["reason"] == "no email address on file"
    r = client.post("/api/reports/collection-letters", json={"send_email": True})
    assert r.json()["emailed"] == 1 and len(mail) == 1


def test_an_unknown_kind_is_refused(client):
    assert client.get("/api/automatic-emails/receipts/customers").status_code == 422
    r = client.put("/api/automatic-emails/receipts", json={"paused": True})
    assert r.status_code == 422


# ---- many at once, and the roles -------------------------------------------


def test_the_statement_box_for_many_at_once(client, db_session, mail):
    a = _customer(db_session, "A")
    b = _customer(db_session, "B", monthly_statement=True)
    c = _customer(db_session, "C")
    url = "/api/automatic-emails/statements/customers"
    body = {"customer_ids": [a.id, b.id, a.id], "monthly_statement": True}
    r = client.post(url, json=body)
    assert r.json() == {"changed": 1, "monthly_statement": True}
    db_session.expire_all()
    assert (a.monthly_statement, b.monthly_statement, c.monthly_statement) == (
        True,
        True,
        False,
    )
    # each change is in the audit log, as an edit of the customer is
    logged = db_session.query(AuditLog).filter(
        AuditLog.table_name == "customers",
        AuditLog.record_id == a.id,
        AuditLog.action == "UPDATE",
    )
    assert logged.count() == 1
    # one id that is no customer's changes none of them
    r = client.post(url, json={"customer_ids": [c.id, 999999], **_on()})
    assert r.status_code == 404
    db_session.expire_all()
    assert c.monthly_statement is False
    r = client.post(
        url, json={"customer_ids": [a.id, b.id], "monthly_statement": False}
    )
    assert r.json()["changed"] == 2
    for bad in ([], [0], ["1"], [2**63]):
        r = client.post(url, json={"customer_ids": bad, **_on()})
        assert r.status_code == 422, bad
    assert mail == []


def _on():
    return {"monthly_statement": True}


@pytest.mark.parametrize("role", ["readonly", "accountant"])
def test_a_role_that_only_reads_sees_the_page_and_changes_nothing(
    client, db_session, role
):
    c = _customer(db_session)
    api = _as(client, role)
    assert api.get("/api/automatic-emails").status_code == 200
    assert api.get("/api/automatic-emails/statements/customers").status_code == 200
    r = api.post(
        "/api/automatic-emails/statements/customers",
        json={"customer_ids": [c.id], **_on()},
    )
    assert r.status_code == 403
    r = api.put("/api/automatic-emails/statements", json={"paused": True})
    assert r.status_code == 403
    db_session.expire_all()
    assert c.monthly_statement is False
    assert not email_pause.is_paused(db_session, "statements")


def test_a_bookkeeper_sets_the_boxes_but_the_pause_is_an_administrators(
    client, db_session
):
    c = _customer(db_session)
    api = _as(client, "bookkeeper")
    r = api.post(
        "/api/automatic-emails/statements/customers",
        json={"customer_ids": [c.id], **_on()},
    )
    assert r.json()["changed"] == 1
    r = api.put("/api/automatic-emails/letters", json={"paused": True})
    assert r.status_code == 403
    assert not email_pause.is_paused(db_session, "letters")


def test_the_words_follow_the_company_type_and_names_do_not(client, db_session, mail):
    prop = _customer(db_session, "Customer Invoices Co", email=None)
    _invoice(db_session, prop)
    client.put("/api/settings", json={"company_type": "nonprofit"})
    who = _who(client, "letters")
    assert "Customer Invoices Co" in who
    assert "donor" in _kind(client, "statements")["schedule"]
