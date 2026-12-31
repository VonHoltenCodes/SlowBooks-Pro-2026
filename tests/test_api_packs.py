"""API packs (#1792): each pack is a list of operations the app really has,
all reached by the token the pack names, and none of them one a pack must
never hold."""

import re
import secrets
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.services.api_packs import (
    NEVER_IN_A_PACK,
    PACKS,
    PERMISSION_WORDS,
    READ_METHODS,
    ROLE_WORDS,
    pack,
)
from tests.test_certified_payroll_1654 import WEEK, _ned, book
from tests.test_incoming_lien_waivers_1569 import _holds_on, _paid_draw
from tests.test_pay_applications import _two_line_job

ROOT = Path(__file__).resolve().parents[1]
METHODS = ("get", "post", "put", "patch", "delete")


@pytest.fixture(scope="module")
def operations():
    spec = app.openapi()
    return {
        (method.upper(), path)
        for path, item in spec["paths"].items()
        for method in item
        if method in METHODS
    }


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _concrete(path):
    """The path with a number for every {name}: no such record, so a call
    that gets past the permission check ends in 404 or 422, never a change."""
    return re.sub(r"\{[^}]+\}", "987654", path)


def _token_client(client, label, role, permissions):
    r = client.post(
        "/api/tokens",
        json={"label": label, "role": role, **{p: True for p in permissions}},
    )
    assert r.status_code == 201, r.text
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {r.json()['token']}"
    return c


def test_the_packs_are_named_once_and_found_by_key():
    keys = [p.key for p in PACKS]
    assert keys == [
        "tax-preparation",
        "tax-preparation-read-only",
        "payroll-servicer",
        "receipt-capture",
        "job-cost-reporting",
        "certified-payroll-filing",
        "estimating-hand-off",
        "progress-billing",
        "field-time",
        "subcontractor-compliance",
        "route-sales",
    ]
    assert len(set(keys)) == len(keys)
    assert pack("tax-preparation") is PACKS[0]
    assert pack("no-such-pack") is None


@pytest.mark.parametrize("p", PACKS, ids=lambda p: p.key)
def test_every_operation_is_one_the_app_has(p, operations):
    missing = [op for op in p.operations() if op not in operations]
    assert not missing, missing


@pytest.mark.parametrize("p", PACKS, ids=lambda p: p.key)
def test_a_pack_lists_an_operation_once_and_every_group_has_some(p):
    ops = p.operations()
    twice = sorted({op for op in ops if ops.count(op) > 1})
    assert not twice, twice
    for g in p.groups:
        assert g.operations, g.title
        assert g.title and g.about.endswith("."), g.title
    assert p.version >= 1
    assert set(p.reads()) | set(p.writes()) == set(ops)
    assert all(m in READ_METHODS for m, _ in p.reads())


@pytest.mark.parametrize("p", PACKS, ids=lambda p: p.key)
def test_no_pack_is_an_administrators_or_holds_what_a_pack_never_may(p):
    assert p.role in ROLE_WORDS and p.role != "admin"
    assert all(name in PERMISSION_WORDS for name in p.permissions)
    assert "allow_backups" not in p.permissions
    assert "allow_imports" not in p.permissions
    for method, path in p.operations():
        concrete = _concrete(path)
        for never in NEVER_IN_A_PACK:
            assert not re.match(never, concrete), (method, path)
        # a pack removes nothing: its writes add, change, process or void
        assert method != "DELETE", (method, path)


def test_the_tax_preparation_pack_writes_journal_entries_and_nothing_else():
    assert set(pack("tax-preparation").writes()) == {
        ("POST", "/api/journal"),
        ("POST", "/api/journal/{entry_id}/void"),
    }


def test_the_tax_preparation_packs_hold_what_a_tax_forms_program_reads():
    """Form 8825 (one class per rental property), and a 1099's vendor and
    what it was paid (#1792)."""
    for key in ("tax-preparation", "tax-preparation-read-only"):
        assert {
            ("GET", "/api/reports/profit-loss-by-class"),
            ("GET", "/api/vendors"),
            ("GET", "/api/vendors/{vendor_id}/payment-history"),
        } <= set(pack(key).reads()), key


def test_the_read_only_tax_pack_is_the_other_ones_reads_and_no_writes():
    full, reads_only = pack("tax-preparation"), pack("tax-preparation-read-only")
    assert reads_only.operations() == full.reads()
    assert reads_only.writes() == ()
    assert (reads_only.role, reads_only.permissions) == (
        "readonly",
        ("allow_tax_forms",),
    )
    # no group's words still speak of a change it no longer holds
    for g in reads_only.groups:
        assert not re.search(r"\b(post|void|writes?)\b", g.about), g.title


def test_the_receipt_capture_pack_writes_vendors_expenses_and_pending_files():
    assert set(pack("receipt-capture").writes()) == {
        ("POST", "/api/vendors"),
        ("POST", "/api/expenses"),
        ("POST", "/api/expenses/{expense_id}/void"),
        ("POST", "/api/expenses/{expense_id}/replace"),
        ("POST", "/api/attachments/pending"),
    }


@pytest.mark.parametrize("p", PACKS, ids=lambda p: p.key)
def test_the_token_the_pack_names_reaches_every_operation(p, client):
    """Called for real with that token: the permission check answers 401 or
    403, and anything else (a 404 for a record that is not there, a 422 for
    a body not sent, a 200) is past it."""
    c = _token_client(client, f"pack {p.key}", p.role, p.permissions)
    refused = []
    for method, path in p.operations():
        r = c.request(method, _concrete(path))
        if r.status_code in (401, 403):
            refused.append((method, path, r.status_code, r.text[:120]))
    assert not refused, refused


@pytest.mark.parametrize("p", PACKS, ids=lambda p: p.key)
def test_the_pack_needs_each_permission_it_names(p, client):
    """Without the permission, the same role is refused some of the pack: the
    pack names the narrowest token, not a wider one than it needs."""
    for i, dropped in enumerate(p.permissions):
        kept = tuple(x for x in p.permissions if x != dropped)
        c = _token_client(client, f"pack {p.key} less {i}", p.role, kept)
        refused = [
            (m, path)
            for m, path in p.operations()
            if m in READ_METHODS and c.request(m, _concrete(path)).status_code == 403
        ]
        assert refused, dropped


def _ok(r):
    assert r.status_code < 300, r.text
    return r.json()


def _pack_client(client, key):
    """A program holding a token limited to the pack."""
    made = _ok(client.post("/api/tokens", json={"label": f"{key} job", "pack": key}))
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {made['token']}"
    return c


def _construction(client):
    _ok(client.put("/api/settings", json={"company_type": "construction"}))
    _ok(client.post("/api/construction/setup"))


def test_a_job_cost_program_reads_a_job_from_budget_to_wip(client, seed_customer):
    """A $10,000 job with $6,000 budgeted and $1,500 billed by a sub, from the
    job list to the work-in-progress schedule: a quarter spent, so a quarter
    of the contract earned."""
    _construction(client)
    code = _ok(client.get("/api/cost-codes"))[0]
    job = _ok(
        client.post(
            "/api/jobs",
            json={
                "name": "Boathouse",
                "customer_id": seed_customer.id,
                "status": "in_progress",
                "contract_amount": 10000,
            },
        )
    )["id"]
    budget = {"cost_code_id": code["id"], "amount": 6000, "revenue_amount": 10000}
    _ok(client.put(f"/api/jobs/{job}/budgets", json={"rows": [budget]}))
    sub = _ok(
        client.post("/api/vendors", json={"name": "Framer", "vendor_type": "sub"})
    )
    line = {
        "description": "Framing",
        "quantity": 1,
        "rate": 1500,
        "job_id": job,
        "cost_code_id": code["id"],
        "cost_type": "subcontract",
    }
    bill = {
        "vendor_id": sub["id"],
        "bill_number": "F-1",
        "date": "2026-03-02",
        "lines": [line],
    }
    _ok(client.post("/api/bills", json=bill))

    c = _pack_client(client, "job-cost-reporting")
    assert [j["id"] for j in _ok(c.get("/api/jobs"))] == [job]
    assert (
        _ok(c.get(f"/api/jobs/{job}/contract"))["contract"]["contract_amount"] == 10000
    )
    (budgeted,) = _ok(c.get(f"/api/jobs/{job}/budgets"))
    assert (budgeted["amount"], budgeted["revenue_amount"]) == ("6000.00", "10000.00")
    detail = c.get(f"/api/jobs/{job}/cost-tree/csv").text.splitlines()
    (total,) = [ln.split(",") for ln in detail if ln.startswith("Total,")]
    assert (total[6], total[8]) == ("6000.00", "1500.00")  # budget, actual
    by_vendor = _ok(
        c.get(
            "/api/reports/job-cost-by-vendor",
            params={"start_date": "2026-01-01", "end_date": "2026-03-31"},
        )
    )
    (paid,) = by_vendor["jobs"][0]["rows"]
    assert (paid["vendor_name"], paid["cost"]) == ("Framer", 1500.0)
    wip = _ok(c.get("/api/reports/wip-schedule", params={"as_of": "2026-03-31"}))
    (row,) = wip["rows"]
    assert (row["cost_to_date"], row["percent_complete"]) == (1500.0, 25.0)
    assert (row["earned_revenue"], row["cost_to_complete"]) == (2500.0, 4500.0)

    refused = c.put(f"/api/jobs/{job}/budgets", json={"rows": []})
    assert refused.status_code == 403
    assert "Job cost reporting pack" in refused.json()["detail"]
    assert len(_ok(client.get(f"/api/jobs/{job}/budgets"))) == 1
    lines = c.get(f"/api/jobs/{job}/unbilled-costs")
    assert lines.status_code == 403
    assert "Job cost reporting pack" in lines.json()["detail"]


def test_a_certified_payroll_program_reads_a_week_and_signs_nothing(client):
    """Test School's week ending 2026-07-11, one processed pay run: found from
    the covered jobs, read as figures and as the CSV a portal takes."""
    b = book(client)
    _ned(client, b)

    c = _pack_client(client, "certified-payroll-filing")
    (job,) = [
        j
        for j in _ok(c.get("/api/union/certified/jobs"))["jobs"]
        if j["job_id"] == b["school"]
    ]
    assert job["determination_name"] == "Test Determination 1"
    week = {"job_id": job["job_id"], "week_ending": WEEK}
    report = _ok(c.get("/api/union/certified/report", params=week))
    laborer, operator = report["lines"]
    assert (laborer["classification"], laborer["rate_st"]) == ("Laborer", 30)
    assert (laborer["gross_project"], operator["gross_project"]) == (750.0, 208.0)
    assert (report["total_st"], report["total_ot"]) == (20, 2)
    text = c.get("/api/union/certified/report/csv", params=week).text
    assert "Laborer" in text and "750.00" in text
    kept = _ok(c.get("/api/union/certified/report", params=week))
    assert (kept["saved"], kept["printed_at"]) == (False, None)

    signed = {**week, "signer_name": "A Portal"}
    refused = c.put("/api/union/certified/report", json=signed)
    assert refused.status_code == 403
    assert "Certified payroll filing pack" in refused.json()["detail"]
    for path in ("/api/payroll", "/api/jobs", f"/api/jobs/{job['job_id']}"):
        assert c.get(path).status_code == 403


def test_an_estimating_program_hands_off_a_bid_it_cannot_accept(client):
    """A new owner and job, a bid priced at cost with its takeoff sheet, and
    the acceptance left to a person."""
    _construction(client)

    c = _pack_client(client, "estimating-hand-off")
    code = _ok(c.get("/api/cost-codes"))[0]["id"]
    owner = _ok(c.post("/api/customers", json={"name": "Harbor Trust"}))["id"]
    job = _ok(c.post("/api/jobs", json={"name": "Boathouse", "customer_id": owner}))
    sheet = _ok(
        c.post(
            "/api/attachments/pending",
            files={"file": ("takeoff.csv", b"item,qty\nstuds,40\n", "text/csv")},
        )
    )
    line = {
        "description": "Framing",
        "quantity": 40,
        "unit_cost": 25,
        "rate": 25,
        "cost_code_id": code,
        "cost_type": "material",
    }
    bid = {
        "customer_id": owner,
        "job_id": job["id"],
        "date": "2026-03-02",
        "fee_pct": 10,
        "lines": [line],
        "pending_attachments": [sheet["id"]],
    }
    for status in ("accepted", "converted"):
        assert (
            c.post("/api/estimates", json={**bid, "status": status}).status_code == 422
        )
    made = _ok(c.post("/api/estimates", json=bid))
    read = _ok(c.get(f"/api/estimates/{made['id']}"))
    assert (read["status"], read["subtotal"], read["total"]) == (
        "pending",
        "1000.00",
        "1100.00",
    )
    kept = _ok(client.get(f"/api/attachments/estimate/{made['id']}"))
    assert [f["filename"] for f in kept] == ["takeoff.csv"]

    for refused in (
        c.put(f"/api/estimates/{made['id']}", json={"status": "accepted"}),
        c.post(f"/api/estimates/{made['id']}/accept", json={"job_id": job["id"]}),
        c.get(f"/api/jobs/{job['id']}"),
    ):
        assert refused.status_code == 403
        assert "Estimating hand-off pack" in refused.json()["detail"]
    assert _ok(client.get(f"/api/estimates/{made['id']}"))["status"] == "pending"
    assert _ok(client.get(f"/api/jobs/{job['id']}/budgets")) == []


def test_a_billing_program_fills_in_the_month_and_approves_nothing(
    client, seed_customer
):
    """Tower, $100,000 with 10% retainage: a $1,100 change order priced and
    sent, a third of the sitework billed, and both left for a person."""
    _construction(client)
    tower, _ = _two_line_job(client, seed_customer.id)
    job = tower["id"]

    c = _pack_client(client, "progress-billing")
    sitework, _ = _ok(c.get(f"/api/jobs/{job}/contract"))["sov"]
    steel = {
        "description": "Steel",
        "cost_type": "material",
        "quantity": 1,
        "unit_cost": 1000,
        "markup_pct": 10,
    }
    body = {"job_id": job, "kind": "owner", "title": "Added steel", "lines": [steel]}
    co = _ok(c.post("/api/change-orders", json=body))
    approved = {"status": "approved"}
    change = f"/api/change-orders/{co['id']}"
    assert c.post("/api/change-orders", json={**body, **approved}).status_code == 422
    assert c.put(change, json=approved).status_code == 422
    co = _ok(c.post(f"{change}/submit"))
    assert (co["status"], float(co["sell_total"])) == ("pending", 1100.0)

    month = {"job_id": job, "date": "2026-03-31"}
    assert (
        c.post("/api/pay-applications", json={**month, **approved}).status_code == 422
    )
    bill = _ok(c.post("/api/pay-applications", json=month))
    line = {"sov_line_id": sitework["id"], "this_period": 20000, "stored": 0}
    bill = f"/api/pay-applications/{bill['id']}"
    _ok(c.put(bill, json={"lines": [line]}))
    assert c.put(bill, json=approved).status_code == 422
    _ok(c.post(f"{bill}/submit"))
    _ok(c.put(bill, json={"retainage_pct": 5}))
    held = _ok(c.get(bill))
    assert (held["status"], held["totals"]["net_due"]) == ("submitted", 19000.0)
    _ok(c.put(bill, json={"retainage_pct": 10}))
    sent = _ok(c.get(bill))
    due = (sent["totals"]["retainage_to_date"], sent["totals"]["net_due"])
    assert (sent["status"], due) == ("submitted", (2000.0, 18000.0))

    for path in (f"{bill}/approve", f"/api/change-orders/{co['id']}/approve"):
        refused = c.post(path)
        assert refused.status_code == 403
        assert "Progress billing and change orders pack" in refused.json()["detail"]
    contract = _ok(client.get(f"/api/jobs/{job}/contract"))["contract"]
    assert contract["contract_amount"] == 100000
    assert _ok(client.get(bill))["invoice_id"] is None


def test_a_crew_app_sends_hours_once_and_approves_nothing(client, seed_customer):
    """Eight hours sent twice over a bad connection are one entry, waiting for
    a person, who approves it; the app cannot, nor change it afterwards."""
    job = _ok(
        client.post("/api/jobs", json={"name": "Barn", "customer_id": seed_customer.id})
    )
    worker = {"first_name": "Ann", "last_name": "Crew", "pay_rate": 31.5}
    _ok(client.post("/api/employees", json=worker))

    c = _pack_client(client, "field-time")
    (ann,) = _ok(c.get("/api/employees"))
    assert (ann["last_name"], ann["pay_rate"]) == ("Crew", 0)
    assert [j["id"] for j in _ok(c.get("/api/jobs"))] == [job["id"]]
    hours = {
        "employee_id": ann["id"],
        "job_id": job["id"],
        "date": "2026-03-02",
        "hours_regular": 8,
    }
    key = {"Idempotency-Key": "phone-1-0001"}
    sent = _ok(c.post("/api/time-entries", json=hours, headers=key))
    again = c.post("/api/time-entries", json=hours, headers=key)
    assert (_ok(again)["id"], again.headers["X-Replayed"]) == (sent["id"], "true")
    entry = f"/api/time-entries/{sent['id']}"
    _ok(c.post(f"{entry}/submit"))
    (kept,) = _ok(c.get("/api/time-entries"))
    assert (kept["status"], kept["hours_regular"]) == ("submitted", 8)

    for refused in (
        c.post(f"{entry}/approve", json={}),
        c.post(f"{entry}/post-to-job"),
        c.put(entry, json={"hours_regular": 12}),
    ):
        assert refused.status_code == 403
        assert "Field time pack" in refused.json()["detail"]
    assert _ok(client.post(f"{entry}/approve", json={}))["hours_regular"] == 8


def test_a_compliance_tracker_records_the_papers_and_never_sees_a_tax_id(
    client, seed_accounts, seed_customer
):
    """Ridgeline's first draw is paid with no waiver, so its second bill is on
    hold. The tracker records the waiver with its paper and a new certificate;
    a hold a person placed is still there."""
    _construction(client)
    sub, job, _first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    tax_id = "00-0000021"
    _ok(client.put(f"/api/vendors/{sub['id']}", json={"tax_id": tax_id}))
    _holds_on(client)
    bill = f"/api/bills/{second['id']}"
    assert _ok(client.get(bill))["on_hold"] is True

    c = _pack_client(client, "subcontractor-compliance")
    papers = f"/api/vendors/{sub['id']}/compliance"
    (missing,) = _ok(c.get("/api/reports/compliance"))["rows"]
    assert (missing["issue_key"], missing["amount"]) == ("lien_waiver", 1000.0)
    file = {"file": ("waiver.pdf", b"%PDF-1.4 signed", "application/pdf")}
    paper = c.post("/api/attachments/pending", files=file)
    waiver = {
        "vendor_id": sub["id"],
        "job_id": job["id"],
        "waiver_type": "unconditional_final",
        "amount": "1000.00",
        "pending_attachments": [_ok(paper)["id"]],
    }
    recorded = c.post("/api/incoming-lien-waivers", json=waiver)
    assert _ok(recorded)["attachment_count"] == 1
    assert _ok(client.get(bill))["on_hold"] is False  # SlowBooks Pro's own hold
    _ok(client.post(f"{bill}/hold", json={"reason": "Wait for the inspection"}))
    insured = c.patch(papers, json={"coi_expires": "2099-01-31"})
    assert _ok(insured)["coi_expires"] == "2099-01-31"
    notice = {"job_id": job["id"], "vendor_id": sub["id"], "notice_kind": "preliminary"}
    noticed = c.post("/api/lien-notices", json=notice)

    p = pack("subcontractor-compliance")
    answers = [paper, recorded, insured, noticed]
    for _method, path in p.reads():
        path = path.replace("{vendor_id}", str(sub["id"])).replace("{key}", p.key)
        answers.append(c.get(path))
    for answer in answers:
        _ok(answer)
        assert tax_id not in answer.text and "tax_id" not in answer.text

    for refused in (
        c.get(f"/api/vendors/{sub['id']}"),
        c.post(f"{bill}/release-hold"),
        c.post("/api/bills/apply-program-holds"),
        c.post("/api/bill-payments", json={}),
    ):
        assert refused.status_code == 403
        assert "Subcontractor compliance pack" in refused.json()["detail"]
    held = _ok(client.get(bill))
    assert (held["on_hold"], held["hold_reason"]) == (True, "Wait for the inspection")


def test_the_route_sales_pack_writes_sales_and_stock_and_deletes_nothing():
    p = pack("route-sales")
    assert (p.role, p.permissions) == ("bookkeeper", ())
    assert set(p.writes()) == {
        ("POST", "/api/customers"),
        ("PUT", "/api/customers/{customer_id}"),
        ("POST", "/api/items/{item_id}/adjust"),
        ("POST", "/api/inventory/adjustments"),
        ("POST", "/api/invoices"),
        ("PUT", "/api/invoices/{invoice_id}"),
        ("POST", "/api/invoices/{invoice_id}/void"),
        ("POST", "/api/credit-memos"),
        ("POST", "/api/credit-memos/{cm_id}/apply"),
        ("POST", "/api/credit-memos/{cm_id}/void"),
        ("POST", "/api/payments"),
    }
    # the whole settings answer is not a phone's to hold: only the part a
    # ticket and a new invoice need
    assert [path for _m, path in p.operations() if "/settings" in path] == [
        "/api/settings/sales-defaults"
    ]


def test_a_route_app_sells_counts_and_sends_again_without_doubling(client):
    """A driver's app adds a shop, sells it six cases, takes one back, is paid,
    and corrects its count. Each new record goes twice over a bad connection
    and is made once. It cannot delete, read the settings or change an item."""
    cases = _ok(
        client.post(
            "/api/items",
            json={
                "name": "Made-up Soda, case",
                "item_type": "product",
                "rate": 20,
                "cost": 12,
                "is_taxable": False,
                "track_inventory": True,
                "quantity_on_hand": 50,
            },
        )
    )

    c = _pack_client(client, "route-sales")
    me = _ok(c.get("/api/whoami"))
    assert (me["pack"], me["pack_title"]) == ("route-sales", "Route sales")

    def key():
        return {"Idempotency-Key": "truck-" + secrets.token_hex(8)}

    def twice(path, body, status=201):
        """Sent, and sent again with the same key: one answer."""
        k = key()
        first, again = (c.post(path, json=body, headers=k) for _ in range(2))
        assert first.status_code == again.status_code == status, again.text
        assert again.headers["X-Replayed"] == "true" and again.json() == first.json()
        return first.json()

    shop = _ok(c.post("/api/customers", json={"name": "Made-up Corner Market"}))
    _ok(c.put(f"/api/customers/{shop['id']}", json={"phone": "555-0100"}))
    assert shop["id"] in [x["id"] for x in _ok(c.get("/api/customers"))]
    (item,) = [i for i in _ok(c.get("/api/items")) if i["id"] == cases["id"]]
    _ok(c.get("/api/accounts"))

    line = {"item_id": item["id"], "description": "Soda", "rate": 20}
    sale = {"customer_id": shop["id"], "date": "2026-11-03", "tax_rate": 0}
    inv = twice("/api/invoices", {**sale, "lines": [{**line, "quantity": 6}]})
    assert inv["total"] == "120.00"
    (listed,) = _ok(c.get("/api/invoices"))
    assert listed["id"] == inv["id"]

    back = {**sale, "date": "2026-11-04", "original_invoice_id": inv["id"]}
    memo = twice("/api/credit-memos", {**back, "lines": [{**line, "quantity": 1}]})
    (kept,) = _ok(c.get("/api/credit-memos"))
    assert kept["id"] == memo["id"]
    twice(
        f"/api/credit-memos/{memo['id']}/apply",
        {"invoice_id": inv["id"], "amount": 20},
        200,
    )
    paid = twice(
        "/api/payments",
        {
            "customer_id": shop["id"],
            "date": "2026-11-04",
            "amount": "100.00",
            "allocations": [{"invoice_id": inv["id"], "amount": "100.00"}],
        },
    )
    (payment,) = _ok(c.get("/api/payments"))
    assert payment["id"] == paid["id"]
    _ok(c.get(f"/api/payments/{paid['id']}"))
    assert _ok(c.get(f"/api/invoices/{inv['id']}"))["balance_due"] == "0.00"
    assert _ok(c.get(f"/api/credit-memos/{memo['id']}"))["id"] == memo["id"]

    # 50 on the truck, six sold, one back: one is broken, and the count
    # finds one more short
    _ok(c.post(f"/api/items/{item['id']}/adjust", json={"quantity_delta": -1}))
    _ok(
        c.post(
            "/api/inventory/adjustments",
            json={"item_id": item["id"], "new_quantity": 43},
        )
    )
    assert len(_ok(c.get("/api/inventory/adjustments"))) == 1
    moves = _ok(c.get(f"/api/items/{item['id']}/movements"))
    assert float(moves[0]["balance_qty"]) == 43

    # the part of the settings a ticket and a new invoice need, and no more
    _ok(client.put("/api/settings", json={"company_name": "Made-Up Route Co"}))
    defaults = _ok(c.get("/api/settings/sales-defaults"))
    assert defaults["company_name"] == "Made-Up Route Co"
    assert set(defaults) == {
        "company_name",
        "company_address1",
        "company_address2",
        "company_city",
        "company_state",
        "company_zip",
        "company_phone",
        "company_email",
        "company_website",
        "home_currency",
        "default_terms",
        "default_tax_rate",
        "new_lines_taxable",
        "invoice_prefix",
        "allow_fractional_quantities",
        "inventory_refuse_oversell",
        "default_deposit_account_id",
    }

    for refused in (
        c.delete(f"/api/invoices/{inv['id']}"),
        c.delete(f"/api/customers/{shop['id']}"),
        c.get("/api/settings"),
        c.put(f"/api/items/{item['id']}", json={"rate": 1}),
        c.get(f"/api/items/{item['id']}"),
        c.post(f"/api/payments/{paid['id']}/void"),
        c.post(f"/api/invoices/{inv['id']}/email", json={}),
        c.get("/api/reports/profit-loss"),
    ):
        assert refused.status_code == 403, refused.text
        assert "Route sales pack" in refused.json()["detail"]
        assert "GET /api/packs/route-sales" in refused.json()["detail"]
    # nothing was made twice, and a person still can do the rest
    assert len(_ok(client.get("/api/invoices"))) == 1
    assert len(_ok(client.get("/api/payments"))) == 1
    _ok(client.get("/api/settings"))


def test_the_document_is_written_from_the_packs():
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "gen_api_packs_doc.py"), "--check"],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    assert r.returncode == 0, r.stdout + r.stderr
