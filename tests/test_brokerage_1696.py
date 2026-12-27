"""Brokerage (#1696), stage 1: agents, commission plans, deals, the
commission statement, closing and reopening. Every name, percent and price
is made up, in round numbers a person can check.

The deal most tests use: a $400,000 sale at 3% is a $12,000 commission."""

import json
from datetime import date
from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.audit import AuditLog
from app.models.bills import Bill, BillStatus
from app.models.brokerage import BrokerageDeal
from app.models.jobs import Job
from app.models.transactions import Transaction, TransactionLine
from app.services import features

API = "/api/brokerage"
DAY = "2026-06-15"


def _ok(r, codes=(200, 201)):
    assert r.status_code in codes, r.text
    return r.json()


def _refused(r, status, words):
    assert r.status_code == status, r.text
    detail = r.json()["detail"]
    said = detail if isinstance(detail, str) else json.dumps(detail)
    assert words in said, said


def _customer(client, name="Sample Seller"):
    return _ok(client.post("/api/customers?force=true", json={"name": name}))["id"]


def _vendor(client, name):
    return _ok(client.post("/api/vendors?force=true", json={"name": name}))["id"]


def _plan(client, name="Seventy", percent=70, **more):
    body = {"name": name, "agent_percent": percent, **more}
    return _ok(client.post(f"{API}/plans", json=body))["id"]


def _agent(client, name="Avery Agent", plan=None, **more):
    body = {"name": name, "plan_id": plan, **more}
    return _ok(client.post(f"{API}/agents", json=body))["id"]


def _deal(client, agents, address="1 Test Lane", **more):
    body = {
        "customer_id": more.pop("customer_id", None) or _customer(client, address),
        "property_address": address,
        "side": "listing",
        "price": 400000,
        "commission_percent": 3,
        "agents": [
            a if isinstance(a, dict) else {"agent_id": a, "share_percent": 100}
            for a in agents
        ],
        **more,
    }
    return _ok(client.post(f"{API}/deals", json=body))["id"]


def _close(client, deal, on=DAY, **more):
    return _ok(client.post(f"{API}/deals/{deal}/close", json={"date": on, **more}))


def _statement(client, deal, on=DAY):
    return _ok(client.get(f"{API}/deals/{deal}/statement?on={on}"))


def _lines(figured, n=0):
    return [(x["label"], x["amount"]) for x in figured["agents"][n]["lines"]]


def _balances(db):
    """Every account with a balance, by name, debits positive."""
    db.expire_all()
    out = {}
    for ln in db.query(TransactionLine):
        name = db.get(Account, ln.account_id).name
        out[name] = out.get(name, Decimal(0)) + ln.debit - ln.credit
    return {k: f"{v:.2f}" for k, v in out.items() if v}


@pytest.fixture()
def co(client, seed_accounts):
    return client


# ── the company type and the switch ───────────────────────────────────────


def test_only_a_real_estate_company_is_offered_brokerage(co):
    def switches():
        rows = _ok(co.get("/api/settings/features"))["features"]
        return {f["key"]: f["on"] for f in rows}

    for kind in ("business", "nonprofit", "construction"):
        _ok(co.put("/api/settings", json={"company_type": kind}))
        assert "brokerage" not in switches(), kind
    said = _ok(co.put("/api/settings", json={"company_type": "real_estate"}))
    assert "now a real estate company" in said["restart_note"]
    assert switches()["brokerage"] is False
    _ok(co.put("/api/settings", json={"feature_brokerage": "true"}))
    assert switches()["brokerage"] is True
    # stored on, and still off for any other type
    _ok(co.put("/api/settings", json={"company_type": "business"}))
    assert "brokerage" not in switches()
    stored = {"feature_brokerage": "true"}
    assert not features.is_on(stored, features.BY_KEY["brokerage"], "business")


def test_turning_it_off_says_what_stays(co):
    _ok(
        co.put(
            "/api/settings",
            json={"company_type": "real_estate", "feature_brokerage": "true"},
        )
    )
    _deal(co, [_agent(co, plan=_plan(co))])
    said = _ok(co.put("/api/settings", json={"feature_brokerage": "false"}))
    assert said["feature_notes"][0].startswith("1 deal and 1 agent stay as entered")


# ── plans ─────────────────────────────────────────────────────────────────


def test_a_plan_is_saved_as_entered_and_refuses_what_makes_no_sense(co):
    franchisor = _vendor(co, "Test Franchise")
    plan = _plan(
        co,
        "Tiered",
        60,
        cap_amount=20000,
        tiers=[
            {"threshold": 100000, "agent_percent": 80},
            {"threshold": 50000, "agent_percent": 70},
        ],
        fees=[
            {
                "name": "Franchise fee",
                "kind": "franchise",
                "percent": 6,
                "payee_vendor_id": franchisor,
            },
            {"name": "Deal fee", "amount": 250, "timing": "agent_share"},
        ],
    )
    got = _ok(co.get(f"{API}/plans/{plan}"))
    assert [t["threshold"] for t in got["tiers"]] == [50000, 100000]
    assert [f["name"] for f in got["fees"]] == ["Franchise fee", "Deal fee"]
    assert got["fees"][0]["payee_name"] == "Test Franchise"
    # an edit replaces the tiers, one at the same amount among them
    got = _ok(
        co.put(
            f"{API}/plans/{plan}",
            json={"tiers": [{"threshold": 50000, "agent_percent": 75}]},
        )
    )
    assert [(t["threshold"], t["agent_percent"]) for t in got["tiers"]] == [(50000, 75)]
    assert len(got["fees"]) == 2

    def refused(status, words, **body):
        body = {"name": "New", "agent_percent": 50, **body}
        _refused(co.post(f"{API}/plans", json=body), status, words)

    refused(409, "already a commission plan named", name="tiered")
    refused(422, "from 0 to 100", agent_percent=101)
    refused(422, "one and not both", fees=[{"name": "Fee"}])
    refused(422, "one and not both", fees=[{"name": "F", "percent": 1, "amount": 1}])
    refused(
        422,
        "who the franchise fee is paid to",
        fees=[{"name": "F", "kind": "franchise", "percent": 5}],
    )
    refused(
        422,
        "needs someone",
        fees=[{"name": "F", "amount": 5, "timing": "company_share"}],
    )
    refused(
        422,
        "Two tiers start",
        tiers=[
            {"threshold": 5, "agent_percent": 60},
            {"threshold": 5, "agent_percent": 70},
        ],
    )
    refused(422, "whole cents", cap_amount="10.005")
    _agent(co, plan=plan)
    _refused(co.delete(f"{API}/plans/{plan}"), 409, "the plan of 1 agent")


# ── agents and charges ────────────────────────────────────────────────────


def test_an_agent_is_a_vendor_with_a_profile(co, db_session):
    plan = _plan(co)
    got = _ok(
        co.post(
            f"{API}/agents",
            json={
                "name": "Avery Agent",
                "license_number": "T-100",
                "license_expires": "2020-01-31",
                "plan_id": plan,
                "plan_year_month": 7,
            },
        )
    )
    vendor = _ok(co.get(f"/api/vendors/{got['vendor_id']}"))
    assert vendor["name"] == "Avery Agent" and vendor["is_1099_vendor"]
    assert got["license_expired"] and got["plan_name"] == "Seventy"
    assert got["plan_year_start"].endswith("-07-01")
    _refused(
        co.post(f"{API}/agents", json={"name": "avery agent"}), 409, "already a vendor"
    )
    _refused(
        co.post(f"{API}/agents", json={"vendor_id": got["vendor_id"]}),
        409,
        "already has an agent profile",
    )
    _refused(
        co.put(
            f"{API}/agents/{got['id']}",
            json={"plan_year_month": 2, "plan_year_day": 29},
        ),
        422,
        "every year has",
    )
    _refused(
        co.put(f"{API}/agents/{got['id']}", json={"opening_commission": 5}),
        422,
        "as of",
    )


def test_a_team_has_one_lead(co):
    team = _ok(co.post(f"{API}/teams", json={"name": "North"}))["id"]
    _agent(co, "Lee Lead", team_id=team, leads_team=True)
    other = _agent(co, "Morgan Member", team_id=team)
    _refused(
        co.put(f"{API}/agents/{other}", json={"leads_team": True}),
        409,
        "Lee Lead already leads",
    )
    assert _ok(co.get(f"{API}/teams"))[0]["lead_name"] == "Lee Lead"
    _refused(co.delete(f"{API}/teams/{team}"), 409, "has 2 agents")


def test_charges_are_owed_until_billed_and_a_void_invoice_owes_them_again(
    co, db_session
):
    agent = _agent(co)
    ids = [
        _ok(
            co.post(
                f"{API}/agents/{agent}/charges",
                json={"date": day, "description": words, "amount": amount},
            )
        )["id"]
        for day, words, amount in (
            ("2026-01-01", "Desk fee", 100),
            ("2026-02-01", "Dues", 50),
        )
    ]
    before = _balances(db_session)
    assert _ok(co.get(f"{API}/agents/{agent}"))["owed"] == 150
    got = _ok(
        co.post(
            f"{API}/agents/{agent}/charges/bill",
            json={"charge_ids": ids, "date": "2026-03-01"},
        )
    )
    assert got["agent"]["owed"] == 0
    after = _balances(db_session)
    assert before == {} and after["Agent Charges Income"] == "-150.00"
    assert after["Accounts Receivable"] == "150.00"
    _refused(co.delete(f"{API}/charges/{ids[0]}"), 409, "has been billed")
    _refused(
        co.post(f"{API}/agents/{agent}/charges/bill", json={"charge_ids": ids}),
        409,
        "still owed",
    )
    _ok(co.post(f"/api/invoices/{got['invoice_id']}/void"))
    db_session.expire_all()
    assert _ok(co.get(f"{API}/agents/{agent}"))["owed"] == 150
    _ok(co.delete(f"{API}/charges/{ids[0]}"))


# ── the statement ─────────────────────────────────────────────────────────


def test_a_plain_split(co):
    deal = _deal(co, [_agent(co, plan=_plan(co))])
    s = _statement(co, deal)
    assert s["gross"] == "12000.00" and not s["posted"]
    assert _lines(s) == [
        ("Avery Agent's part of the commission, 100%", "12000.00"),
        ("Avery Agent's share, 70% of $12,000.00", "8400.00"),
        ("Net to Avery Agent", "8400.00"),
    ]
    assert s["company_share"] == "3600.00" and s["to_brokerage"] == "12000.00"


def test_fees_come_out_before_or_after_the_split_as_the_plan_says(co):
    franchisor = _vendor(co, "Test Franchise")
    outside = _vendor(co, "Outside Realty")
    plan = _plan(
        co,
        fees=[
            {
                "name": "Franchise fee",
                "kind": "franchise",
                "percent": 5,
                "payee_vendor_id": franchisor,
            },
            {"name": "Deal fee", "amount": 300, "timing": "agent_share"},
        ],
    )
    deal = _deal(
        co,
        [_agent(co, plan=plan)],
        referrals=[{"vendor_id": outside, "percent": 25}],
    )
    s = _statement(co, deal)
    # 12,000 - 3,000 referral - 600 franchise = 8,400 to split
    assert _lines(s) == [
        ("Avery Agent's part of the commission, 100%", "12000.00"),
        ("Less referral fee to Outside Realty", "-3000.00"),
        ("Less Franchise fee, 5% of $12,000.00, to Test Franchise", "-600.00"),
        ("Commission to split", "8400.00"),
        ("Avery Agent's share, 70% of $8,400.00", "5880.00"),
        ("Less Deal fee", "-300.00"),
        ("Net to Avery Agent", "5580.00"),
    ]
    assert s["company_lines"][0]["amount"] == "2520.00"
    assert s["company_share"] == "2820.00"  # its split and the deal fee
    # the same fees after the split instead
    _ok(
        co.put(
            f"{API}/plans/{plan}",
            json={
                "referral_timing": "agent_share",
                "fees": [
                    {
                        "name": "Franchise fee",
                        "kind": "franchise",
                        "percent": 5,
                        "timing": "company_share",
                        "payee_vendor_id": franchisor,
                    }
                ],
            },
        )
    )
    s = _statement(co, deal)
    assert s["agents"][0]["net"] == "5400.00"  # 8,400 - 3,000
    assert s["company_share"] == "3000.00"  # 3,600 - 600


def test_a_percent_of_what_is_left(co):
    plan = _plan(
        co,
        percent=50,
        fees=[
            {"name": "First", "percent": 10},
            {"name": "Second", "percent": 10, "percent_of": "remaining"},
        ],
    )
    s = _statement(co, _deal(co, [_agent(co, plan=plan)]))
    # 12,000 less 1,200 is 10,800, less 1,080
    assert s["agents"][0]["split_commission"] == "9720.00"


def test_several_agents_share_to_the_cent(co):
    plan = _plan(co, percent=50)
    agents = [
        {"agent_id": _agent(co, name, plan), "share_percent": share}
        for name, share in (
            ("A One", 33.3333),
            ("B Two", 33.3333),
            ("C Three", 33.3334),
        )
    ]
    deal = _deal(co, agents, price=0, commission_percent=None, commission_amount=100.01)
    s = _statement(co, deal)
    assert [a["lines"][0]["amount"] for a in s["agents"]] == ["33.34", "33.34", "33.33"]
    _ok(co.put(f"{API}/deals/{deal}", json={"agents": agents[:2]}))
    _refused(co.get(f"{API}/deals/{deal}/statement"), 422, "add up to 66.6666%")


def test_a_team_split_goes_to_the_lead(co, db_session):
    team = _ok(co.post(f"{API}/teams", json={"name": "North"}))["id"]
    plan = _plan(
        co,
        fees=[
            {
                "name": "Team split",
                "kind": "team",
                "percent": 25,
                "percent_of": "remaining",
                "timing": "agent_share",
            }
        ],
    )
    member = _agent(co, "Morgan Member", plan, team_id=team)
    deal = _deal(co, [member])
    _refused(co.get(f"{API}/deals/{deal}/statement"), 422, "no lead to pay it to")
    lead = _agent(co, "Lee Lead", plan, team_id=team, leads_team=True)
    s = _statement(co, deal)
    assert s["agents"][0]["net"] == "6300.00"  # 8,400 less a quarter
    bills = _close(co, deal)["bills"]
    assert {b["vendor_name"]: b["total"] for b in bills} == {
        "Lee Lead": 2100,
        "Morgan Member": 6300,
    }
    s = _statement(co, _deal(co, [lead], "2 Test Lane"))
    assert s["agents"][0]["net"] == "8400.00"
    assert "Lee Lead leads the team" in s["agents"][0]["notes"][0]


def test_tiers_split_the_deal_or_wait_for_the_next(co):
    tiers = [{"threshold": 18000, "agent_percent": 80}]
    split = _plan(co, "Split at the tier", 60, tiers=tiers)
    waits = _plan(co, "Next deal", 60, tiers=tiers, tier_method="next_deal")
    for plan, name, second in (
        (split, "Sam Split", "8400.00"),  # 6,000 at 60%, 6,000 at 80%
        (waits, "Wren Waits", "7200.00"),  # all of it at 60%
    ):
        agent = _agent(co, name, plan)
        _close(co, _deal(co, [agent], f"1 {name} Way"), "2026-02-01")
        two = _deal(co, [agent], f"2 {name} Way")
        s = _statement(co, two)
        assert s["agents"][0]["net"] == second
        assert s["agents"][0]["year_commission_before"] == "12000.00"
        _close(co, two)
        three = _deal(co, [agent], f"3 {name} Way")
        assert _statement(co, three)["agents"][0]["net"] == "9600.00"
        # the next plan year starts over
        assert _statement(co, three, "2027-01-01")["agents"][0]["net"] == "7200.00"


def test_the_cap_stops_the_companys_share_for_the_plan_year(co):
    plan = _plan(co, cap_amount=5000)
    agent = _agent(co, plan=plan, plan_year_month=4)
    _close(co, _deal(co, [agent], "1 Cap Way"), "2026-04-01")
    two = _deal(co, [agent], "2 Cap Way")
    s = _statement(co, two)
    # 3,600 kept before, so 1,400 of this one's 3,600
    assert s["company_share"] == "1400.00" and s["agents"][0]["net"] == "10600.00"
    assert any("Past the company's cap of $5,000.00" in x for x, _ in _lines(s))
    _close(co, two)
    three = _deal(co, [agent], "3 Cap Way")
    assert _statement(co, three)["company_share"] == "0.00"
    # its plan year ends on March 31
    assert _statement(co, three, "2027-03-31")["company_share"] == "0.00"
    assert _statement(co, three, "2027-04-01")["company_share"] == "3600.00"


def test_figures_from_before_slowbooks_count_in_their_plan_year(co):
    plan = _plan(co, cap_amount=5000)
    agent = _agent(
        co,
        plan=plan,
        opening_date="2026-03-31",
        opening_commission=16000,
        opening_company_share=4800,
    )
    deal = _deal(co, [agent])
    assert _statement(co, deal)["company_share"] == "200.00"
    assert _statement(co, deal, "2027-01-02")["company_share"] == "3600.00"


def test_what_the_agent_owes_comes_out_oldest_first(co):
    agent = _agent(co, plan=_plan(co, percent=10))  # 1,200 of 12,000
    for day, words, amount in (
        ("2026-05-01", "Insurance", 900),
        ("2026-01-01", "Desk fee", 500),
        ("2026-09-01", "Later dues", 40),  # not owed yet on the closing
    ):
        _ok(
            co.post(
                f"{API}/agents/{agent}/charges",
                json={"date": day, "description": words, "amount": amount},
            )
        )
    deal = _deal(co, [agent])
    s = _statement(co, deal)
    assert _lines(s)[-3:] == [
        ("Less Desk fee, owed since Jan 1, 2026", "-500.00"),
        ("Less Insurance, owed since May 1, 2026", "-700.00"),
        ("Net to Avery Agent", "0.00"),
    ]
    row = {"agent_id": agent, "share_percent": 100, "charges_limit": 600}
    _ok(co.put(f"{API}/deals/{deal}", json={"agents": [row]}))
    assert _statement(co, deal)["agents"][0]["net"] == "600.00"
    _close(co, deal)
    got = _ok(co.get(f"{API}/agents/{agent}"))
    assert got["owed"] == 840
    owed = {c["description"]: (c["taken"], c["owed"]) for c in got["charges"]}
    assert owed["Desk fee"] == (500, 0) and owed["Insurance"] == (100, 800)
    _refused(
        co.put(f"{API}/charges/{got['charges'][0]['id']}", json={"amount": 1}),
        409,
        "taken out of a commission",
    )
    _ok(co.post(f"{API}/deals/{deal}/reopen"))
    assert _ok(co.get(f"{API}/agents/{agent}"))["owed"] == 1440


# ── deals and their jobs ──────────────────────────────────────────────────


def test_a_deal_has_a_job_of_its_own(co, db_session):
    who = _customer(co)
    agent = _agent(co, plan=_plan(co))
    more = {"customer_id": who, "expected_closing_date": "2026-07-01"}
    one = _deal(co, [agent], property_city="Testville", property_state="IL", **more)
    two = _deal(co, [agent], **more)
    got = [_ok(co.get(f"{API}/deals/{d}")) for d in (one, two)]
    assert [g["job_name"] for g in got] == ["1 Test Lane", "1 Test Lane (2)"]
    job = db_session.get(Job, got[0]["job_id"])
    assert job.site_address == "1 Test Lane\nTestville, IL"
    assert job.projected_end_date == date(2026, 7, 1) and job.status == "in_progress"
    _refused(co.delete(f"/api/jobs/{job.id}"), 409, "still has 1 deal")
    _ok(co.put(f"{API}/deals/{two}", json={"property_address": "5 New Road"}))
    db_session.expire_all()
    assert db_session.get(Job, got[1]["job_id"]).name == "5 New Road"
    _ok(co.put(f"{API}/deals/{two}", json={"status": "fell_through"}))
    db_session.expire_all()
    assert db_session.get(Job, got[1]["job_id"]).status == "not_awarded"
    _refused(
        co.post(f"{API}/deals/{two}/close", json={"date": DAY}), 409, "fell through"
    )
    assert [d["id"] for d in _ok(co.get(f"{API}/deals?status=pending"))] == [one]
    _ok(co.delete(f"{API}/deals/{two}"))
    db_session.expire_all()
    assert db_session.get(Job, got[1]["job_id"]) is None


def test_a_deal_is_refused_in_sentences(co):
    who, agent = _customer(co), _agent(co)
    base = {"customer_id": who, "property_address": "1 Test Lane", "side": "buyer"}

    def refused(words, status=422, **body):
        _refused(co.post(f"{API}/deals", json={**base, **body}), status, words)

    refused("listing side, the buyer side or both", side="left")
    refused("not both", commission_percent=3, commission_amount=5)
    refused(
        "on the deal twice",
        agents=[{"agent_id": agent, "share_percent": 50}] * 2,
    )
    refused("Agent not found", 404, agents=[{"agent_id": 999, "share_percent": 50}])
    deal = _ok(co.post(f"{API}/deals", json=base))["id"]
    url = f"{API}/deals/{deal}/statement"
    _refused(co.get(url), 422, "Enter the deal's commission")
    _ok(co.put(f"{API}/deals/{deal}", json={"commission_amount": 1000}))
    _refused(co.get(url), 422, "at least one agent")
    row = {"agent_id": agent, "share_percent": 100}
    _ok(co.put(f"{API}/deals/{deal}", json={"agents": [row]}))
    _refused(co.get(url), 422, "has no commission plan")
    _refused(
        co.post(f"{API}/deals/{deal}/close", json={"date": DAY}), 409, "no commission"
    )


# ── closing ───────────────────────────────────────────────────────────────


def test_closing_posts_the_statement(co, db_session):
    outside = _vendor(co, "Outside Realty")
    agent = _agent(co, plan=_plan(co))
    _ok(
        co.post(
            f"{API}/agents/{agent}/charges",
            json={"date": "2026-01-01", "description": "Desk fee", "amount": 100},
        )
    )
    deal = _deal(co, [agent], referrals=[{"vendor_id": outside, "amount": 2000}])
    figured = _statement(co, deal)
    assert _balances(db_session) == {}  # shown in full before anything posts
    got = _close(co, deal)
    # 10,000 to split: 7,000 to the agent less 100, 3,000 to the company
    assert _balances(db_session) == {
        "Undeposited Funds": "12000.00",
        "Commission Income": "-12000.00",
        "Agent Commissions": "7000.00",
        "Agent Charges Income": "-100.00",
        "Referral Fees Paid": "2000.00",
        "Accounts Payable": "-8900.00",
    }
    assert {(b["vendor_name"], b["total"], b["status"]) for b in got["bills"]} == {
        ("Avery Agent", 6900, "unpaid"),
        ("Outside Realty", 2000, "unpaid"),
    }
    assert _statement(co, deal) == {**figured, "posted": True}
    # the deal's job carries its income and cost, and not the desk fee
    job = got["job_id"]
    on_job = db_session.query(TransactionLine).filter_by(job_id=job)
    income = sum(
        ln.credit - ln.debit
        for ln in on_job
        if db_session.get(Account, ln.account_id).account_type.value
        in ("income", "cogs")
    )
    assert income == Decimal("3000.00")
    db_session.expire_all()
    assert db_session.get(Job, job).status == "closed"
    # it can only be closed once, and only its notes still change
    _refused(co.post(f"{API}/deals/{deal}/close", json={"date": DAY}), 409, "already")
    _refused(co.put(f"{API}/deals/{deal}", json={"price": 5}), 409, "Reopen it")
    _ok(co.put(f"{API}/deals/{deal}", json={"notes": "Keys returned"}))
    _refused(co.delete(f"{API}/deals/{deal}"), 409, "has been closed")


def test_paid_at_the_closing_table_never_touches_the_bank(co, db_session):
    outside = _vendor(co, "Outside Realty")
    agent = _agent(co, plan=_plan(co))
    row = {"agent_id": agent, "share_percent": 100, "paid_at_closing": True}
    deal = _deal(
        co,
        [row],
        referrals=[{"vendor_id": outside, "amount": 2000, "paid_at_closing": True}],
    )
    got = _close(co, deal, deposit_account_id=_bank(co))
    assert got["bills"] == []
    assert _balances(db_session) == {
        "Checking": "3000.00",
        "Commission Income": "-12000.00",
        "Agent Commissions": "7000.00",
        "Referral Fees Paid": "2000.00",
    }


def _bank(client):
    rows = _ok(client.get("/api/accounts"))
    return next(a["id"] for a in rows if a["name"] == "Checking")


def test_all_of_it_paid_at_the_table_has_no_bank_line(co, db_session):
    row = {
        "agent_id": _agent(co, plan=_plan(co, percent=100)),
        "share_percent": 100,
        "paid_at_closing": True,
    }
    _close(co, _deal(co, [row]))
    assert _balances(db_session) == {
        "Commission Income": "-12000.00",
        "Agent Commissions": "12000.00",
    }


def test_nothing_is_saved_when_a_closing_is_refused(co, db_session):
    deal = _deal(co, [_agent(co, plan=_plan(co))])
    _ok(co.put("/api/settings", json={"closing_date": "2026-12-31"}))
    r = co.post(f"{API}/deals/{deal}/close", json={"date": DAY})
    assert r.status_code in (400, 403, 409, 422), r.text
    db_session.expire_all()
    assert db_session.query(Transaction).count() == 0
    assert db_session.query(Bill).count() == 0
    assert db_session.get(BrokerageDeal, deal).status == "pending"
    income = next(
        a["id"] for a in _ok(co.get("/api/accounts")) if a["account_type"] == "income"
    )
    _ok(co.put("/api/settings", json={"closing_date": ""}))
    _refused(
        co.post(
            f"{API}/deals/{deal}/close",
            json={"date": DAY, "deposit_account_id": income},
        ),
        409,
        "bank account",
    )


# ── reopening ─────────────────────────────────────────────────────────────


def test_a_deal_reopened_and_corrected_leaves_the_books_right(co, db_session):
    deal = _deal(co, [_agent(co, plan=_plan(co))])
    first = _close(co, deal)
    got = _ok(co.post(f"{API}/deals/{deal}/reopen"))
    assert got["status"] == "pending" and got["closed_date"] is None
    assert got["last_closed_date"] == DAY
    assert _balances(db_session) == {}
    _ok(co.put(f"{API}/deals/{deal}", json={"price": 500000}))
    again = _close(co, deal)
    assert _balances(db_session) == {
        "Undeposited Funds": "15000.00",
        "Commission Income": "-15000.00",
        "Agent Commissions": "10500.00",
        "Accounts Payable": "-10500.00",
    }
    # both closings are there: the first bill void, the second standing
    assert [b["status"] for b in again["bills"]] == ["void", "unpaid"]
    assert again["bills"][0]["id"] == first["bills"][0]["id"]
    kinds = [t.source_type for t in db_session.query(Transaction).order_by("id")]
    assert kinds == [
        "commission_closing",
        "bill",
        "bill_void",
        "commission_closing_void",
        "commission_closing",
        "bill",
    ]
    logged = [
        (
            json.loads(r.new_values)["status"]
            if isinstance(r.new_values, str)
            else r.new_values["status"]
        )
        for r in db_session.query(AuditLog)
        .filter(AuditLog.table_name == "brokerage_deals")
        .order_by(AuditLog.id)
        if r.new_values and "status" in r.new_values
    ]
    assert logged == ["pending", "closed", "pending", "closed"]


def test_reopening_waits_for_a_paid_bill_and_a_deposited_check(co, db_session):
    deal = _deal(co, [_agent(co, plan=_plan(co))])
    bill = _close(co, deal)["bills"][0]
    row = db_session.get(Bill, bill["id"])
    pay = _ok(
        co.post(
            "/api/bill-payments",
            json={
                "vendor_id": row.vendor_id,
                "date": "2026-06-20",
                "amount": 8400,
                "pay_from_account_id": _bank(co),
                "allocations": [{"bill_id": row.id, "amount": 8400}],
            },
        )
    )
    url = f"{API}/deals/{deal}/reopen"
    _refused(co.post(url), 409, "already paid")
    assert (
        "Void the payment first"
        in _ok(co.get(f"{API}/deals/{deal}"))["cannot_reopen_reason"]
    )
    _ok(co.post(f"/api/bill-payments/{pay['id']}/void"))
    # the commission check waits in Undeposited Funds for Make Deposits
    waiting = _ok(co.get("/api/deposits/pending"))
    waiting = waiting if isinstance(waiting, list) else waiting["items"]
    assert [Decimal(str(w["amount"])) for w in waiting] == [Decimal("12000")]
    made = _ok(
        co.post(
            "/api/deposits",
            json={
                "date": "2026-06-21",
                "deposit_to_account_id": _bank(co),
                "total": 12000,
                "line_ids": [waiting[0]["transaction_line_id"]],
            },
        )
    )
    _refused(co.post(url), 409, "Void that deposit first")
    _ok(co.post(f"/api/deposits/{made['transaction_id']}/void"))
    _ok(co.post(url))
    assert _balances(db_session) == {}


def test_the_closings_postings_are_not_undone_piecemeal(co, db_session):
    deal = _deal(co, [_agent(co, plan=_plan(co))])
    bill = _close(co, deal)["bills"][0]["id"]
    _refused(co.post(f"/api/bills/{bill}/void"), 409, "Reopen the deal")
    _refused(
        co.put(f"/api/bills/{bill}", json={"lines": [{"amount": 5}]}),
        409,
        "can't be changed here",
    )
    # what is on no posting still changes, the lines sent back as they were
    row = _ok(co.get(f"/api/bills/{bill}"))
    line = {
        k: row["lines"][0][k]
        for k in ("account_id", "job_id", "description", "quantity", "rate")
    }
    _ok(co.put(f"/api/bills/{bill}", json={"notes": "Pay Friday", "lines": [line]}))
    db_session.expire_all()
    txn = db_session.get(BrokerageDeal, deal).transaction_id
    _refused(co.post(f"/api/journal/{txn}/void"), 400, "Reopen the deal")
    _ok(co.post(f"{API}/deals/{deal}/reopen"))
    db_session.expire_all()
    assert db_session.get(Bill, bill).status == BillStatus.VOID


def test_a_corrected_deal_keeps_its_place_in_the_plan_year(co):
    agent = _agent(co, plan=_plan(co, cap_amount=5000))
    one = _deal(co, [agent], "1 Cap Way")
    two = _deal(co, [agent], "2 Cap Way")
    _close(co, one)
    assert _statement(co, two)["company_share"] == "1400.00"
    _close(co, two)  # the same day, after it
    _ok(co.post(f"{API}/deals/{one}/reopen"))
    s = _statement(co, one)
    # the first is still first: the second's share does not count against it
    assert s["company_share"] == "3600.00"
    assert "2 Cap Way" in s["warnings"][0]
    _close(co, one)
    _ok(co.post(f"{API}/deals/{two}/reopen"))
    assert _statement(co, two)["company_share"] == "1400.00"


# ── printing and who may see it ───────────────────────────────────────────


def test_the_statement_and_the_instruction_print(co):
    outside = _vendor(co, "Outside Realty")
    row = {
        "agent_id": _agent(co, plan=_plan(co)),
        "share_percent": 100,
        "paid_at_closing": True,
    }
    deal = _deal(
        co,
        [row],
        referrals=[{"vendor_id": outside, "amount": 2000}],
        closing_company="Test Title Co",
        closing_file_number="F-77",
    )
    page = co.get(f"{API}/deals/{deal}/statement/print?on={DAY}").text
    assert "COMMISSION STATEMENT" in page and "nothing is posted" in page
    assert "70% of $10,000.00" in page and "$7,000.00" in page
    page = co.get(f"{API}/deals/{deal}/disbursement/print?on={DAY}").text
    assert "Test Title Co" in page and "F-77" in page
    # the agent is paid at the table; the referral is the brokerage's to pay
    assert "$7,000.00" in page and "$5,000.00" in page and "Outside" not in page
    _close(co, deal)
    page = co.get(f"{API}/deals/{deal}/statement/print").text
    assert "nothing is posted" not in page and "Closed" in page
    # the closing's figures stay when the plan changes afterwards
    plan = _ok(co.get(f"{API}/plans"))[0]["id"]
    _ok(co.put(f"{API}/plans/{plan}", json={"agent_percent": 10}))
    assert _statement(co, deal)["agents"][0]["net"] == "7000.00"


def test_brokerage_is_an_administrators():
    from app.main import _ADMIN_ONLY_PREFIXES, _TOKEN_PAYROLL_PREFIXES
    from app.models.brokerage import TABLES
    from app.services.audit_redaction import HR_TABLES

    assert API in _ADMIN_ONLY_PREFIXES and API not in _TOKEN_PAYROLL_PREFIXES
    assert {t.__tablename__ for t in TABLES} <= HR_TABLES


def test_the_new_tables_ship_empty(client, db_session):
    """No plan, percent, cap or fee of SlowBooks Pro's own."""
    from app.models.brokerage import TABLES

    for table in TABLES:
        assert db_session.query(table).count() == 0
