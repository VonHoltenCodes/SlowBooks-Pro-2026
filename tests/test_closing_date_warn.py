"""A closed period with no password can warn, as QuickBooks does.

QuickBooks, with a closing date and no closing-date password, says the date
is on or before the closing date and asks whether to go on. Settings →
Closing Date → "Without a password": "warn" answers a
change in the closed period with a 403 carrying X-Closing-Date-Override:
confirm; the page asks, and sends the change again with "confirm" in the
override header, recorded as an override. "refuse", the default, is
Slowbooks' refusal.
A password, when set, is asked for either way.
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
    assert "on or before the closing date (2026-06-30)" in r.json()["detail"]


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
