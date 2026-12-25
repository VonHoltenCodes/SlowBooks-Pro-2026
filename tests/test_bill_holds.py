"""AP bill payment holds (on_hold + hold_reason).

A bill placed on payment hold is visibly flagged on the Bills and Pay Bills
screens and refused with 409 Conflict by POST /api/bill-payments until the
hold is explicitly released. Placing or releasing a hold does not post to the
ledger, so it is allowed even on a bill dated inside a closed period.
"""

from pathlib import Path

import pytest
from fastapi import HTTPException

from app.models.bills import Bill
from app.services.early_pay_discounts import post_vendor_discount
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app/static/js"


def _vendor(client, name="Cedar Creek Supply"):
    r = client.post("/api/vendors", json={"name": name})
    assert r.status_code in (200, 201), r.text
    return r.json()


def _bill(client, seed_accounts, vendor_id, **extra):
    body = {
        "vendor_id": vendor_id,
        "date": "2026-10-01",
        "terms": "Net 30",
        "lines": [
            {
                "account_id": seed_accounts["6900"].id,
                "description": "Jobsite materials",
                "amount": 250,
                "line_order": 0,
            }
        ],
    }
    body.update(extra)
    return client.post("/api/bills", json=body)


def _pay_bill(client, seed_accounts, vendor_id, bill_id, amount=250):
    return client.post(
        "/api/bill-payments",
        json={
            "vendor_id": vendor_id,
            "date": "2026-10-15",
            "amount": amount,
            "method": "check",
            "pay_from_account_id": seed_accounts["1000"].id,
            "allocations": [{"bill_id": bill_id, "amount": amount}],
        },
    )


def test_create_bill_on_hold_and_block_payment_until_released(client, seed_accounts):
    v = _vendor(client)
    r = _bill(
        client,
        seed_accounts,
        v["id"],
        on_hold=True,
        hold_reason="Awaiting revised invoice",
    )
    assert r.status_code == 201, r.text
    bill = r.json()
    assert bill["on_hold"] is True
    assert bill["hold_reason"] == "Awaiting revised invoice"

    # Attempting to pay a held bill is refused with 409 and explains the reason.
    pay = _pay_bill(client, seed_accounts, v["id"], bill["id"])
    assert pay.status_code == 409, pay.text
    assert "payment hold" in pay.json()["detail"].lower()
    assert "Awaiting revised invoice" in pay.json()["detail"]

    # Releasing the hold clears both fields and allows payment.
    rel = client.post(f"/api/bills/{bill['id']}/release-hold")
    assert rel.status_code == 200, rel.text
    assert rel.json()["on_hold"] is False
    assert rel.json()["hold_reason"] is None

    pay_ok = _pay_bill(client, seed_accounts, v["id"], bill["id"])
    assert pay_ok.status_code == 201, pay_ok.text


def test_place_hold_endpoint_and_paid_or_void_guards(client, seed_accounts):
    v = _vendor(client, "Maple Ridge Rentals")
    bill = _bill(client, seed_accounts, v["id"]).json()
    assert bill["on_hold"] is False

    # Place hold via dedicated endpoint.
    held = client.post(
        f"/api/bills/{bill['id']}/hold",
        json={"reason": "  Damaged delivery  "},
    )
    assert held.status_code == 200, held.text
    assert held.json()["on_hold"] is True
    assert held.json()["hold_reason"] == "Damaged delivery"

    # Voiding a bill prevents placing a hold afterward.
    v_resp = client.post(f"/api/bills/{bill['id']}/void")
    assert v_resp.status_code == 200, v_resp.text
    bad_void = client.post(f"/api/bills/{bill['id']}/hold", json={"reason": "Late"})
    assert bad_void.status_code == 400, bad_void.text

    # Paying a second bill prevents placing a hold afterward.
    bill2 = _bill(client, seed_accounts, v["id"], bill_number="MR-2").json()
    paid = _pay_bill(client, seed_accounts, v["id"], bill2["id"])
    assert paid.status_code == 201, paid.text
    bad_paid = client.post(f"/api/bills/{bill2['id']}/hold", json={"reason": "Late"})
    assert bad_paid.status_code == 400, bad_paid.text


def test_put_bill_hold_toggle_allowed_in_closed_period(client, seed_accounts):
    v = _vendor(client, "Pinehurst Electric")
    bill = _bill(client, seed_accounts, v["id"], date="2026-08-15").json()

    # Close the books after the bill's date.
    s = client.put("/api/settings", json={"closing_date": "2026-09-30"})
    assert s.status_code == 200, s.text

    # Hold metadata does not move money, so PUT works across the closing date.
    u = client.put(
        f"/api/bills/{bill['id']}",
        json={"on_hold": True, "hold_reason": "Pending lien waiver"},
    )
    assert u.status_code == 200, u.text
    assert u.json()["on_hold"] is True
    assert u.json()["hold_reason"] == "Pending lien waiver"

    # Clearing on_hold via PUT also clears hold_reason automatically.
    u2 = client.put(f"/api/bills/{bill['id']}", json={"on_hold": False})
    assert u2.status_code == 200, u2.text
    assert u2.json()["on_hold"] is False
    assert u2.json()["hold_reason"] is None


def test_pay_bills_ui_disables_held_rows_and_registers_write_handler():
    bills_js = (JS / "bills.js").read_text(encoding="utf-8")
    app_js = (JS / "app.js").read_text(encoding="utf-8")
    assert "'BillsPage.toggleHold', 'BillsPage.confirmHold'" in app_js
    assert ">On hold</span>" in bills_js
    assert "/release-hold" in bills_js
    assert "AccountQuickAdd.register('bill'" in bills_js
    # the hold buttons are writes, hidden from a read-only sign-in
    assert 'data-write onclick="BillsPage.toggleHold(' in bills_js
    # a disabled row (a held bill) is never sent in a payment, nor filled in
    # when a payment is replaced
    save = bills_js[bills_js.index("async savePay(e) {") :][:1500]
    assert "if (input.disabled) return;" in save
    replace = bills_js[bills_js.index("async replacePayment(id) {") :][:2200]
    assert "if (cb && !cb.disabled) cb.checked = true;" in replace
    assert "if (amt && !amt.disabled)" in replace


def test_hold_ui_uses_the_apps_dialog_and_theme_classes():
    """The reason is asked in the app's own dialog (a labelled field, Cancel
    back to the bill), and the badge, row and notes use theme classes: no
    hand-written colours, no faded text, no browser prompt()."""
    bills_js = (JS / "bills.js").read_text(encoding="utf-8")
    start = bills_js.index("isHeld(b) {")
    hold = bills_js[start : bills_js.index("async afterHold(id, turn) {")]
    assert "prompt(" not in hold and "askText(" not in hold
    assert '<label for="bill-hold-reason">Reason (optional)</label>' in hold
    assert '<input id="bill-hold-reason" name="reason" maxlength="500"' in hold
    assert 'onclick="BillsPage.view(${bill.id})">Cancel</button>' in hold
    assert 'onsubmit="BillsPage.confirmHold(event, ${bill.id})"' in hold
    assert "This bill is on payment hold: ${reason}" in hold
    for colour in ("#dc2626", "#fef2f2", "#fecaca", "#991b1b", "#b91c1c"):
        assert colour not in bills_js
    assert "opacity:0.75" not in bills_js
    assert 'class="badge badge-hold"' in bills_js
    assert ' class="row--held"' in bills_js
    assert bills_js.count('class="card note--caution" role="note"') >= 2
    css = (ROOT / "app/static/css/style.css").read_text(encoding="utf-8")
    dark = (ROOT / "app/static/css/dark.css").read_text(encoding="utf-8")
    assert ".badge-hold " in css and "tbody tr.row--held > td" in css
    assert '[data-theme="dark"] .badge-hold' in dark
    assert '[data-theme="dark"] tbody tr.row--held > td' in dark
    assert ".hold-note { font-size: 11px; color: var(--text-warning); }" in css


def _activity(client, bill_id):
    r = client.get(f"/api/activity?type=bill&id={bill_id}&tz_offset=0")
    assert r.status_code == 200, r.text
    return r.json()["events"]


def test_hold_and_release_show_in_the_bills_activity(client, seed_accounts, db_session):
    from tests.test_document_activity_894 import _age

    v = _vendor(client, "Birch Lane Lumber")
    bill = _bill(
        client, seed_accounts, v["id"], on_hold=True, hold_reason="Short shipment"
    ).json()
    _age(db_session)
    assert client.post(f"/api/bills/{bill['id']}/release-hold").status_code == 200
    _age(db_session)
    r = client.post(f"/api/bills/{bill['id']}/hold", json={"reason": "Wrong price"})
    assert r.status_code == 200, r.text
    _age(db_session)
    r = client.put(f"/api/bills/{bill['id']}", json={"on_hold": False})
    assert r.status_code == 200, r.text
    _age(db_session)
    r = client.put(
        f"/api/bills/{bill['id']}", json={"on_hold": True, "hold_reason": "Disputed"}
    )
    assert r.status_code == 200, r.text

    hold = [e for e in _activity(client, bill["id"]) if e["kind"] == "hold"]
    # newest first, each with who did it and when; the reason as typed
    assert [e["text"] for e in hold] == [
        "Put on hold by Operator: Disputed.",
        "Hold released by Operator.",
        "Put on hold by Operator: Wrong price.",
        "Hold released by Operator.",
        "Put on hold by Operator: Short shipment.",
    ]
    assert all(e["who"] == "Operator" and e["when"] for e in hold)
    # said once, as its own sentence: never also as an edit's raw fields
    for e in _activity(client, bill["id"]):
        assert not any(
            d.startswith(("On hold", "Hold reason")) for d in e["details"]
        ), e


def test_a_held_bill_is_not_settled_by_a_vendor_credit(client, seed_accounts):
    v = _vendor(client, "Aspen Hardware")
    bill = _bill(
        client, seed_accounts, v["id"], on_hold=True, hold_reason="Wrong items"
    ).json()
    vc = client.post(
        "/api/vendor-credits",
        json={
            "vendor_id": v["id"],
            "date": "2026-10-02",
            "lines": [
                {
                    "account_id": seed_accounts["6900"].id,
                    "description": "Returned items",
                    "quantity": 1,
                    "rate": "50.00",
                }
            ],
        },
    )
    assert vc.status_code == 201, vc.text
    vc_id = vc.json()["id"]

    r = client.post(
        f"/api/vendor-credits/{vc_id}/apply",
        json={"bill_id": bill["id"], "amount": "50.00"},
    )
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == (
        f"Bill {bill['bill_number']} is on payment hold: Wrong items. "
        "Release the hold on the bill before paying it."
    )
    # nothing moved
    after = client.get(f"/api/bills/{bill['id']}").json()
    assert float(after["balance_due"]) == 250.0
    assert (
        float(client.get(f"/api/vendor-credits/{vc_id}").json()["balance_remaining"])
        == 50.0
    )

    assert client.post(f"/api/bills/{bill['id']}/release-hold").status_code == 200
    r = client.post(
        f"/api/vendor-credits/{vc_id}/apply",
        json={"bill_id": bill["id"], "amount": "50.00"},
    )
    assert r.status_code == 200, r.text
    assert float(client.get(f"/api/bills/{bill['id']}").json()["balance_due"]) == 200.0


def test_a_held_bill_takes_no_early_payment_discount(client, seed_accounts, db_session):
    """A discount settles a bill as a payment does: with the payment
    (Pay Bills) or later (Take discount), never while the bill is held."""
    from tests.test_payment_terms_664 import TWO_TEN, _account_id, _term
    from tests.test_payment_terms_664 import _bill as _terms_bill
    from tests.test_payment_terms_664 import _vendor as _terms_vendor

    _term(client, **TWO_TEN)
    v = _terms_vendor(client, terms="2% 10 Net 30")
    bill = _terms_bill(client, v["id"], "2% 10 Net 30")
    discount_acct = _account_id(db_session, "4900")

    # part paid first, then held
    pay = client.post(
        "/api/bill-payments",
        json={
            "vendor_id": v["id"],
            "date": "2026-10-12",
            "amount": 490.0,
            "allocations": [{"bill_id": bill["id"], "amount": 490.0}],
        },
    )
    assert pay.status_code == 201, pay.text
    pay = pay.json()
    view = client.get(f"/api/bill-payments/{pay['id']}").json()
    assert view["allocations"][0]["can_take_discount"] is True
    r = client.post(f"/api/bills/{bill['id']}/hold", json={"reason": "Audit"})
    assert r.status_code == 200, r.text

    # the payment's view no longer offers the discount ...
    view = client.get(f"/api/bill-payments/{pay['id']}").json()
    assert view["allocations"][0]["can_take_discount"] is False
    # ... and the late discount is refused, nothing posted
    r = client.post(
        f"/api/bill-payments/{pay['id']}/discount",
        json={
            "bill_id": bill["id"],
            "discount": "10.00",
            "discount_account_id": discount_acct,
        },
    )
    assert r.status_code == 409, r.text
    assert "is on payment hold: Audit." in r.json()["detail"]
    assert float(client.get(f"/api/bills/{bill['id']}").json()["balance_due"]) == 10.0

    # the service refuses it too, whatever path reaches it
    held = db_session.get(Bill, bill["id"])
    with pytest.raises(HTTPException) as exc:
        post_vendor_discount(db_session, None, held, 10, None)
    assert exc.value.status_code == 409


def test_a_voided_held_bill_shows_no_hold_and_release_is_harmless(
    client, seed_accounts
):
    v = _vendor(client, "Willow Creek Paving")
    bill = _bill(
        client, seed_accounts, v["id"], on_hold=True, hold_reason="Late"
    ).json()
    r = client.post(f"/api/bills/{bill['id']}/void")
    assert r.status_code == 200, r.text
    # the void ends the hold: no stale badge on a void bill
    assert r.json()["on_hold"] is False and r.json()["hold_reason"] is None
    got = client.get(f"/api/bills/{bill['id']}").json()
    assert got["on_hold"] is False and got["hold_reason"] is None
    # the void says so itself; no separate "Hold released"
    texts = [e["text"] for e in _activity(client, bill["id"])]
    assert "Voided by Operator." in texts
    assert "Hold released by Operator." not in texts

    # releasing a hold on a void bill, or on a paid one, is harmless
    r = client.post(f"/api/bills/{bill['id']}/release-hold")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "void" and r.json()["on_hold"] is False
    paid = _bill(client, seed_accounts, v["id"], bill_number="WC-2").json()
    assert _pay_bill(client, seed_accounts, v["id"], paid["id"]).status_code == 201
    r = client.post(f"/api/bills/{paid['id']}/release-hold")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "paid" and r.json()["on_hold"] is False
    # and a paid bill can't be put on hold by an edit either
    r = client.put(f"/api/bills/{paid['id']}", json={"on_hold": True})
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == "A paid bill can't be put on hold."


def test_a_reason_is_kept_only_while_the_bill_is_held(client, seed_accounts):
    v = _vendor(client, "Oak Street Glass")
    # a reason sent without the hold is not kept
    bill = _bill(client, seed_accounts, v["id"], hold_reason="Not held").json()
    assert bill["on_hold"] is False and bill["hold_reason"] is None
    r = client.put(f"/api/bills/{bill['id']}", json={"hold_reason": "Still not"})
    assert r.status_code == 200, r.text
    assert r.json()["hold_reason"] is None
    # releasing by an edit that also sends a reason clears it all the same
    client.post(f"/api/bills/{bill['id']}/hold", json={"reason": "Check count"})
    r = client.put(
        f"/api/bills/{bill['id']}", json={"on_hold": False, "hold_reason": "Done"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["on_hold"] is False and r.json()["hold_reason"] is None


def test_every_open_bill_held_leaves_pay_bills_nothing_to_pay(client, seed_accounts):
    """Pay Bills lists held bills, but a payment naming one is refused, so a
    page where every open bill is held pays nothing."""
    v = _vendor(client, "Elm Row Concrete")
    ids = []
    for n in ("ER-1", "ER-2"):
        b = _bill(client, seed_accounts, v["id"], bill_number=n).json()
        assert client.post(f"/api/bills/{b['id']}/hold", json={}).status_code == 200
        ids.append(b["id"])
    listed = client.get("/api/bills?open_only=true").json()
    assert {b["id"] for b in listed if b["on_hold"]} == set(ids)
    r = client.post(
        "/api/bill-payments",
        json={
            "vendor_id": v["id"],
            "date": "2026-10-15",
            "amount": 500,
            "pay_from_account_id": seed_accounts["1000"].id,
            "allocations": [
                {"bill_id": ids[0], "amount": 250},
                {"bill_id": ids[1], "amount": 250},
            ],
        },
    )
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == (
        "Bill ER-1 is on payment hold. Release the hold on the bill before paying it."
    )
    for i in ids:
        assert float(client.get(f"/api/bills/{i}").json()["balance_due"]) == 250.0


# ── the migration ────────────────────────────────────────────────────────

REVISION = "c2a7e4b9d1f3"
BELOW = "b1504a7c3e91"


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _walk(url):
    """Up from the step below, a bill there before it kept and not held;
    down again, the two columns gone and the bill as it was; up again."""
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(url)
    engine = sa.create_engine(url)
    try:
        command.upgrade(cfg, BELOW)  # the step below it
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO vendors (id, name, is_active) VALUES (1, 'V', true)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO bills (id, bill_number, vendor_id, status, date,"
                    " subtotal, tax_rate, tax_amount, total, amount_paid,"
                    " balance_due) VALUES (1, 'B-1', 1, 'UNPAID', '2026-10-01',"
                    " 250, 0, 0, 250, 0, 250)"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        cols = {c["name"] for c in sa.inspect(engine).get_columns("bills")}
        assert {"on_hold", "hold_reason"} <= cols
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT bill_number, on_hold, hold_reason FROM bills")
            ).fetchall() == [("B-1", False, None)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, BELOW)
        cols = {c["name"] for c in sa.inspect(engine).get_columns("bills")}
        assert not {"on_hold", "hold_reason"} & cols
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT bill_number, total FROM bills")
            ).fetchall() == [("B-1", 250)]
        command.upgrade(cfg, REVISION)  # and up again
    finally:
        engine.dispose()


def test_the_migration_is_the_head_on_budgets_by_period():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == BELOW
    assert script.get_heads() == [
        "a7c3e9f1b5d2"
    ]  # foreign-key indexes on the large tables


def test_the_migration_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "holds.db").as_posix())


def test_the_migration_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
