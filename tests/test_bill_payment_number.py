"""A bill payment's check number or reference, changed in place.

"EFT" on a payment made online, or the number of the check actually
written: the number is not in the books (the posting carries none), so
PUT /api/bill-payments/{id}/number changes it with no void and replace,
even in a closed period. A number the paying account already has is asked
about as Pay Bills asks (#481); several payments may share "EFT", which is
not a check number. The payment's view has the field and its Save.
"""

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def vendor_ids(client):
    ids = []
    for name in ("Harbor Supply", "Lakeside Paper"):
        r = client.post("/api/vendors", json={"name": name})
        assert r.status_code in (200, 201), r.text
        ids.append(r.json()["id"])
    return ids


def _pay(client, seed_accounts, vendor_id, number, bill_number):
    bill = client.post(
        "/api/bills",
        json={
            "vendor_id": vendor_id,
            "bill_number": bill_number,
            "date": "2026-09-01",
            "lines": [
                {
                    "description": "Supplies",
                    "amount": "80.00",
                    "account_id": seed_accounts["6000"].id,
                }
            ],
        },
    ).json()
    r = client.post(
        "/api/bill-payments",
        json={
            "vendor_id": vendor_id,
            "date": "2026-09-10",
            "amount": 80.0,
            "method": "check",
            "check_number": number,
            "pay_from_account_id": seed_accounts["1000"].id,
            "allocations": [{"bill_id": bill["id"], "amount": 80.0}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_the_number_changes_in_place_with_no_void(client, seed_accounts, vendor_ids):
    p = _pay(client, seed_accounts, vendor_ids[0], "1043", "A-1")
    r = client.put(f"/api/bill-payments/{p['id']}/number", json={"check_number": "EFT"})
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["id"] == p["id"] and got["check_number"] == "EFT"
    assert got["is_voided"] is False
    again = client.get(f"/api/bill-payments/{p['id']}").json()
    assert again["check_number"] == "EFT"
    # no void and replace: the vendor still has the one payment
    listed = client.get(f"/api/bill-payments?vendor_id={vendor_ids[0]}").json()
    assert [x["id"] for x in listed if not x["is_voided"]] == [p["id"]]
    assert all(not x["is_voided"] for x in listed)
    # blank clears it
    r = client.put(f"/api/bill-payments/{p['id']}/number", json={"check_number": "  "})
    assert r.status_code == 200 and r.json()["check_number"] is None


def test_several_payments_share_one_reference(client, seed_accounts, vendor_ids):
    client.put("/api/settings", json={"warn_duplicate_check_number": "true"})
    a = _pay(client, seed_accounts, vendor_ids[0], "1050", "A-2")
    b = _pay(client, seed_accounts, vendor_ids[1], "1051", "B-1")
    for p in (a, b):
        r = client.put(
            f"/api/bill-payments/{p['id']}/number", json={"check_number": "EFT"}
        )
        assert r.status_code == 200, r.text


def test_a_check_number_already_used_is_asked_about(client, seed_accounts, vendor_ids):
    client.put("/api/settings", json={"warn_duplicate_check_number": "true"})
    a = _pay(client, seed_accounts, vendor_ids[0], "1060", "A-3")
    b = _pay(client, seed_accounts, vendor_ids[1], "1061", "B-2")
    r = client.put(
        f"/api/bill-payments/{b['id']}/number", json={"check_number": "1060"}
    )
    assert r.status_code == 409, r.text
    assert r.json()["detail"]["code"] == "duplicate_check_number"
    r = client.put(
        f"/api/bill-payments/{b['id']}/number?allow_duplicate_check_number=true",
        json={"check_number": "1060"},
    )
    assert r.status_code == 200, r.text
    # its own number again is not a duplicate of itself
    r = client.put(
        f"/api/bill-payments/{a['id']}/number", json={"check_number": "1060"}
    )
    assert r.status_code == 200, r.text


def test_a_void_payment_or_none_at_all_is_refused(client, seed_accounts, vendor_ids):
    p = _pay(client, seed_accounts, vendor_ids[0], "1070", "A-4")
    assert client.post(f"/api/bill-payments/{p['id']}/void").status_code == 200
    r = client.put(f"/api/bill-payments/{p['id']}/number", json={"check_number": "EFT"})
    assert r.status_code == 400
    r = client.put("/api/bill-payments/987654/number", json={"check_number": "EFT"})
    assert r.status_code == 404


def test_the_view_has_the_field_and_its_save():
    js = (ROOT / "app/static/js/bills.js").read_text(encoding="utf-8")
    assert "${BillsPage._numberHtml(p)}" in js
    assert "/bill-payments/${id}/number" in js and "CheckNumberWarn.send" in js
    app = (ROOT / "app/static/js/app.js").read_text(encoding="utf-8")
    assert "'BillsPage.saveNumber'" in app


def _node():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    return node


def test_keep_the_number_sends_the_keep_flag():
    """'Keep the number' sends the payment again with
    ?allow_duplicate_check_number=true and saves: API.put reads the query
    from opts.query, so a bare object as its third argument went unsent, the
    server refused again and the old number stayed."""
    out = subprocess.run(
        [_node(), str(ROOT / "tests/js/bill_payment_keep_number_probe.js")],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    got = json.loads(out.stdout)
    assert got["asked"] == 1
    urls = [r["url"] for r in got["requests"]]
    assert urls == [
        "/api/bill-payments/5/number",
        "/api/bill-payments/5/number?allow_duplicate_check_number=true",
    ]
    assert got["toasts"] == [["Saved: 1060", None]]


def test_no_put_or_post_passes_a_bare_query():
    """Every API.put / API.post call that passes a third argument passes
    options ({ query: ... }, { readOnly: ... }, { version: ... }) or nothing,
    never the query object itself, which _qs would drop."""
    bad = []
    for path in sorted((ROOT / "app/static/js").rglob("*.js")):
        src = path.read_text(encoding="utf-8")
        for m in re.finditer(r"\bAPI\.(?:put|post)\(", src):
            depth, args, cur = 1, [], ""
            for ch in src[m.end() :]:
                if ch in "([{":
                    depth += 1
                if ch in ")]}":
                    depth -= 1
                if depth == 0:
                    args.append(cur)
                    break
                if ch == "," and depth == 1:
                    args.append(cur)
                    cur = ""
                else:
                    cur += ch
            if len(args) < 3:
                continue
            third = args[2].strip()
            if third in ("null", "undefined") or "query" in third:
                continue
            if "readOnly" in third:
                continue
            # the version an edit form was opened at (#1949) is an option too
            if re.fullmatch(r"\{\s*version:\s*[\w.]+\s*\}", third):
                continue
            line = src[: m.start()].count("\n") + 1
            bad.append(f"{path.relative_to(ROOT)}:{line}: {third}")
    assert not bad, "\n".join(bad)
