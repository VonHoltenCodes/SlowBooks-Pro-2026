"""Email template tweaks (#1655).

Templates are seeded on demand so the Settings -> Email page never opens
to an empty list, each row can send a test email rendered with fake data,
and the list explains what the template's Name and Type are for.
"""

from pathlib import Path

from app.models.email_templates import EmailTemplate

ROOT = Path(__file__).resolve().parents[1]


def _sent(monkeypatch):
    sent = []

    def fake_send(db, to_email, subject, html_body, **kw):
        sent.append(
            {
                "to_email": to_email,
                "subject": subject,
                "html_body": html_body,
                **kw,
            }
        )
        return True

    monkeypatch.setattr("app.services.email_service.send_email", fake_send)
    return sent


def _template_id(client, name):
    tpls = client.get("/api/email-templates").json()
    return next(t["id"] for t in tpls if t["name"] == name)


def test_listing_templates_seeds_missing_defaults_automatically(client, db_session):
    db_session.query(EmailTemplate).delete()
    db_session.add(
        EmailTemplate(
            name="invoice_email",
            template_type="invoice",
            subject_template="My custom subject",
            body_template="<p>My custom body</p>",
        )
    )
    db_session.commit()

    r = client.get("/api/email-templates")
    assert r.status_code == 200, r.text
    names = {t["name"] for t in r.json()}
    assert {
        "invoice_email",
        "estimate_email",
        "payment_receipt",
        "past_due_reminder",
        "collection_letter_30",
        "donation_acknowledgment",
    } <= names

    # A saved template is the user's; seeding fills gaps and never rewrites it.
    invoice = (
        db_session.query(EmailTemplate)
        .filter(EmailTemplate.name == "invoice_email")
        .one()
    )
    assert invoice.subject_template == "My custom subject"
    assert invoice.body_template == "<p>My custom body</p>"

    # Opening the page again creates no duplicates.
    count = db_session.query(EmailTemplate).count()
    client.get("/api/email-templates")
    assert db_session.query(EmailTemplate).count() == count


def test_send_test_renders_invoice_template_with_fake_data(
    client, monkeypatch, seed_accounts
):
    sent = _sent(monkeypatch)
    client.put("/api/settings", json={"smtp_from_email": "books@example.com"})
    tpl_id = _template_id(client, "invoice_email")

    r = client.post(f"/api/email-templates/{tpl_id}/send-test")
    assert r.status_code == 200, r.text
    assert r.json() == {"status": "sent"}
    assert len(sent) == 1
    msg = sent[0]
    assert msg["to_email"] == "books@example.com"
    assert "Invoice #1001" in msg["subject"]
    assert "Test Customer" in msg["html_body"]
    assert "1,250.00" in msg["html_body"]
    assert "Pay Online" in msg["html_body"]


def test_send_test_renders_estimate_and_acknowledgment_templates(
    client, monkeypatch, seed_accounts
):
    sent = _sent(monkeypatch)
    client.put("/api/settings", json={"smtp_from_email": "books@example.com"})
    client.put(
        "/api/settings",
        json={"company_type": "nonprofit", "company_name": "Good Works"},
    )
    client.post("/api/nonprofit/setup-accounts")

    est_id = _template_id(client, "estimate_email")
    assert client.post(f"/api/email-templates/{est_id}/send-test").status_code == 200
    assert "Estimate #1001" in sent[-1]["subject"]
    assert "Test Customer" in sent[-1]["html_body"]

    ack_id = _template_id(client, "donation_acknowledgment")
    assert client.post(f"/api/email-templates/{ack_id}/send-test").status_code == 200
    assert "Test Donor" in sent[-1]["html_body"]
    assert "1,250.00" in sent[-1]["html_body"]


def test_send_test_unknown_template_is_404(client):
    assert client.post("/api/email-templates/999999/send-test").status_code == 404


def test_send_test_bad_saved_template_is_400(client, db_session, monkeypatch):
    _sent(monkeypatch)
    tpl_id = _template_id(client, "invoice_email")
    db_session.query(EmailTemplate).filter(EmailTemplate.id == tpl_id).update(
        {"body_template": "{{ 1/0 }}"}
    )
    db_session.commit()
    r = client.post(f"/api/email-templates/{tpl_id}/send-test")
    assert r.status_code == 400


def test_send_test_failed_send_is_502(client, monkeypatch):
    monkeypatch.setattr("app.services.email_service.send_email", lambda *a, **k: False)
    tpl_id = _template_id(client, "invoice_email")
    r = client.post(f"/api/email-templates/{tpl_id}/send-test")
    assert r.status_code == 502


def test_settings_email_templates_ui():
    js = (ROOT / "app/static/js/settings.js").read_text(encoding="utf-8")
    assert "Send Test" in js and "sendTestTemplate" in js
    assert "Seed Default Templates" not in js
    assert "seedTemplates" not in js
    assert "Name" in js and "Type" in js
    assert "fixed" in js.lower() and "identifier" in js.lower()
