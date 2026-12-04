"""A closed period with no password can warn instead of refusing (#1277).

Settings → Closing Date → "Without a password": "warn" answers a change in
the closed period with a 403 carrying X-Closing-Date-Override: confirm; the
page asks, and sends the change again with "confirm" in the override
header, recorded as a warned save (its own audit source, apart from a
password override). "refuse", the default, keeps the refusal. A password,
when set, is asked for either way, and one stored but unreadable still
counts as a password. An API token can never confirm, and the refusal it
reads says the change was not saved.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _customer(client):
    r = client.post("/api/customers", json={"name": "Cedar & Pine"})
    assert r.status_code in (200, 201), r.text
    return r.json()["id"]


def _invoice(cid, day="2026-03-01"):
    return {
        "customer_id": cid,
        "date": day,
        "lines": [{"description": "Work", "quantity": 1, "rate": 100}],
    }


def _close(client, **more):
    body = {"closing_date": "2026-06-30", "closing_date_no_password": "warn"}
    body.update(more)
    r = client.put("/api/settings", json=body)
    assert r.status_code == 200, r.text


CONFIRM = {"X-Closing-Date-Password": "confirm"}
# a made-up closing-date password, held as test_closing_date_override.py holds its own
OVERRIDE_PW = "close-the-books-26"


def test_refuse_is_the_default(client, seed_accounts):
    r = client.put("/api/settings", json={"closing_date": "2026-06-30"})
    assert r.status_code == 200
    r = client.post("/api/invoices", json=_invoice(_customer(client)), headers=CONFIRM)
    assert r.status_code == 403
    assert "X-Closing-Date-Override" not in r.headers


def test_warn_asks(client, seed_accounts):
    _close(client)
    r = client.post("/api/invoices", json=_invoice(_customer(client)))
    assert r.status_code == 403, r.text
    assert r.headers.get("X-Closing-Date-Override") == "confirm"
    detail = r.json()["detail"]
    assert "on or before the closing date (2026-06-30)" in detail
    # read by an API caller too: plainly a refusal, and who can confirm it
    assert "The change was not saved" in detail
    assert "signed-in person confirms it in SlowBooks Pro" in detail


def test_confirmed_goes_through_and_is_recorded(client, seed_accounts, db_session):
    from app.models.audit import AuditLog

    _close(client)
    cid = _customer(client)
    r = client.post("/api/invoices", json=_invoice(cid), headers=CONFIRM)
    assert r.status_code == 201, r.text
    rows = db_session.query(AuditLog).filter(AuditLog.action == "OVERRIDE").all()
    assert len(rows) == 1
    assert rows[0].new_values["transaction_date"] == "2026-03-01"
    # for that one request only
    assert client.post("/api/invoices", json=_invoice(cid)).status_code == 403


def test_refuse_keeps_the_refusal_even_when_confirmed(client, seed_accounts):
    _close(client, closing_date_no_password="refuse")
    r = client.post("/api/invoices", json=_invoice(_customer(client)), headers=CONFIRM)
    assert r.status_code == 403
    assert "X-Closing-Date-Override" not in r.headers


def test_a_password_set_is_still_asked_for(client, seed_accounts):
    _close(client, closing_date_password=OVERRIDE_PW)
    r = client.post("/api/invoices", json=_invoice(_customer(client)), headers=CONFIRM)
    assert r.status_code == 403
    assert r.headers.get("X-Closing-Date-Override") == "wrong-password"


def test_dates_after_the_closing_date_are_untouched(client, seed_accounts):
    _close(client)
    r = client.post("/api/invoices", json=_invoice(_customer(client), "2026-07-02"))
    assert r.status_code == 201, r.text


def test_only_warn_or_refuse(client, seed_accounts):
    r = client.put("/api/settings", json={"closing_date_no_password": "maybe"})
    assert r.status_code in (400, 422)


def test_settings_offers_the_choice():
    js = (ROOT / "app/static/js/settings.js").read_text(encoding="utf-8")
    assert 'name="closing_date_no_password"' in js
    assert "Warn, then let it be saved" in js and "Refuse the change" in js


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def _probe(scenario):
    out = subprocess.run(
        ["node", str(ROOT / "tests/js/api_request_probe.js"), json.dumps(scenario)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def _warned(client, cid):
    r = client.post("/api/invoices", json=_invoice(cid))
    assert r.status_code == 403
    return {"status": 403, "body": r.json(), "headers": dict(r.headers)}


@needs_node
def test_the_page_asks_and_sends_the_change_again(client, seed_accounts):
    _close(client)
    cid = _customer(client)
    out = _probe(
        {
            "call": ["POST", "/invoices", _invoice(cid)],
            "responses": [_warned(client, cid), {"status": 201, "body": {"id": 9}}],
            "confirms": [True],
        }
    )
    assert out["value"] == {"id": 9}
    assert len(out["confirms"]) == 1 and "Save the change anyway?" in out["confirms"][0]
    assert "X-Closing-Date-Password" not in out["requests"][0]["headers"]
    assert out["requests"][1]["headers"]["X-Closing-Date-Password"] == "confirm"
    assert out["prompts"] == []  # no password dialog


@needs_node
def test_cancel_keeps_the_refusal(client, seed_accounts):
    _close(client)
    cid = _customer(client)
    out = _probe(
        {
            "call": ["POST", "/invoices", _invoice(cid)],
            "responses": [_warned(client, cid)],
            "confirms": [False],
        }
    )
    assert out["error"]["status"] == 403
    assert len(out["requests"]) == 1


# ---------------------------------------------------------------------------
# API tokens: never confirm, never turn the warning on.
# ---------------------------------------------------------------------------


def _bearer(secret):
    from fastapi.testclient import TestClient

    from app.main import app

    agent = TestClient(app)
    agent.headers["Authorization"] = f"Bearer {secret}"
    return agent


def _bookkeeper_token(client):
    r = client.post("/api/tokens", json={"label": "agent", "role": "bookkeeper"})
    assert r.status_code == 201, r.text
    return r.json()["token"]


def test_a_token_sending_the_confirm_value_is_still_refused(
    client, seed_accounts, db_session
):
    from app.models.audit import AuditLog
    from app.models.invoices import Invoice

    _close(client)
    cid = _customer(client)
    agent = _bearer(_bookkeeper_token(client))
    r = agent.post("/api/invoices", json=_invoice(cid), headers=CONFIRM)
    assert r.status_code == 403, r.text
    assert "The change was not saved" in r.json()["detail"]
    db_session.expire_all()
    assert db_session.query(Invoice).count() == 0
    assert db_session.query(AuditLog).filter(AuditLog.action == "OVERRIDE").count() == 0


def test_a_token_cannot_turn_the_warning_on(client, seed_accounts, legacy_admin_token):
    client.put("/api/settings", json={"closing_date": "2026-06-30"})
    for secret in (_bookkeeper_token(client), legacy_admin_token()):
        r = _bearer(secret).put(
            "/api/settings", json={"closing_date_no_password": "warn"}
        )
        assert r.status_code == 403, r.text
    assert client.get("/api/settings").json()["closing_date_no_password"] == "refuse"


def test_the_settings_backstop_refuses_a_token_the_warning(db_session):
    """Should a token ever reach the settings route again (#659 refuses
    every one at the door), the closing-date guard still refuses it."""
    from types import SimpleNamespace

    from fastapi import HTTPException

    from app.routes.settings import _guard_closing_period

    token = SimpleNamespace(state=SimpleNamespace(token_principal=object()))
    with pytest.raises(HTTPException) as refused:
        _guard_closing_period(token, db_session, {"closing_date_no_password": "warn"})
    assert refused.value.status_code == 403
    # tightening back to refuse is not loosening
    _guard_closing_period(token, db_session, {"closing_date_no_password": "refuse"})


# ---------------------------------------------------------------------------
# A stored password that can no longer be read is still a password.
# ---------------------------------------------------------------------------


def _unreadable_password(db_session):
    from app.models.settings import Settings
    from app.services.crypto import CIPHERTEXT_PREFIX

    row = (
        db_session.query(Settings)
        .filter(Settings.key == "closing_date_password")
        .first()
    )
    if row is None:
        row = Settings(key="closing_date_password", value="")
        db_session.add(row)
    # ciphertext no key here decrypts (saved under a key this install lost)
    row.value = CIPHERTEXT_PREFIX + "bm90LWEtdmFsaWQtdG9rZW4="
    db_session.commit()


def test_an_unreadable_password_refuses_and_never_warns(
    client, seed_accounts, db_session
):
    from app.models.invoices import Invoice
    from app.services.closing_date import locked_for_good, password_is_set

    _close(client)
    _unreadable_password(db_session)
    cid = _customer(client)
    for headers in ({}, CONFIRM):
        r = client.post("/api/invoices", json=_invoice(cid), headers=headers)
        assert r.status_code == 403, r.text
        assert r.headers.get("X-Closing-Date-Override") != "confirm"
        assert "not allowed" in r.json()["detail"]
    db_session.expire_all()
    assert db_session.query(Invoice).count() == 0
    # field tickets read it the same way: a password, not a warning
    assert password_is_set(db_session) is True
    assert locked_for_good(db_session) is False


# ---------------------------------------------------------------------------
# The audit trail and Closing Date Exceptions tell a warned save apart.
# ---------------------------------------------------------------------------

PERIOD = "start_date=2020-01-01&end_date=2099-12-31"


def test_a_warned_save_has_its_own_audit_source(client, seed_accounts, db_session):
    from app.models.audit import AuditLog
    from app.services.closing_date import WARNED_SOURCE

    _close(client)
    r = client.post("/api/invoices", json=_invoice(_customer(client)), headers=CONFIRM)
    assert r.status_code == 201, r.text
    [ov] = db_session.query(AuditLog).filter(AuditLog.action == "OVERRIDE").all()
    assert ov.source == WARNED_SOURCE
    invoice_rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "invoices", AuditLog.record_id == r.json()["id"])
        .all()
    )
    assert invoice_rows and {row.source for row in invoice_rows} == {WARNED_SOURCE}


def test_the_exceptions_report_says_how_each_was_made(
    client, seed_accounts, db_session
):
    from app.models.audit import AuditLog
    from app.services.closing_date import OVERRIDE_SOURCE

    cid = _customer(client)
    # an override row as every one before the warning was written
    db_session.add(
        AuditLog(
            table_name="closing_date",
            record_id=0,
            action="OVERRIDE",
            new_values={
                "closing_date": "2026-06-30",
                "transaction_date": "2026-02-01",
            },
            source=OVERRIDE_SOURCE,
            username="admin",
        )
    )
    db_session.commit()
    _close(client)
    r = client.post("/api/invoices", json=_invoice(cid), headers=CONFIRM)
    assert r.status_code == 201, r.text

    data = client.get(f"/api/reports/closing-date-exceptions?{PERIOD}").json()
    assert data["count"] == 2
    old, warned = data["events"]
    assert old["how"] == "password" and old["changes"] == []
    assert warned["how"] == "warning"
    assert any(c["table"] == "invoices" for c in warned["changes"])

    csv = client.get(f"/api/reports/closing-date-exceptions/csv?{PERIOD}").text
    assert "Transaction date,How,Record" in csv
    assert "2026-06-30,2026-02-01,password," in csv
    assert "2026-06-30,2026-03-01,confirmed at the warning," in csv


def test_the_report_page_shows_how():
    js = (ROOT / "app/static/js/reports.js").read_text(encoding="utf-8")
    assert "ev.how === 'warning'" in js


def test_no_quickbooks_words_in_the_setting():
    js = (ROOT / "app/static/js/settings.js").read_text(encoding="utf-8")
    start = js.index("closing-date-no-password-help")
    assert "QuickBooks" not in js[start : start + 600]


def test_the_dialog_leaves_out_the_sentence_meant_for_a_caller_that_cannot_confirm():
    """The page cuts the refusal at the sentence the service writes for API
    callers; the two must agree on where that sentence starts."""
    from pathlib import Path

    from app.services.closing_date import WARN_REFUSAL

    marker = "The change was not saved:"
    assert WARN_REFUSAL.startswith(marker)
    api_js = (
        Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "api.js"
    ).read_text(encoding="utf-8")
    assert f"split(' {marker}')[0]" in api_js
