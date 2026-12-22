"""The Brokerage reports (#1696): each one's figures against deals a person
can check by hand, the three-way reconciliation with a difference put there on
purpose, and the PDF, Print page and CSV of every report. Names and figures
are made up."""

import csv
import io
import re
from datetime import date
from decimal import Decimal

import pytest

from app.models.accounts import Account
from app.models.brokerage import TrustEntry
from app.models.transactions import Transaction, TransactionLine
from tests.test_brokerage_1696 import (
    API,
    DAY,
    _agent,
    _close,
    _deal,
    _ok,
    _plan,
    _refused,
    _vendor,
)
from tests.test_brokerage_trust_1696 import (
    _enter,
    _entries,
    _named,
    _reconcile,
    _trust,
)

REPORTS = "/api/reports/brokerage-"
YEAR = "start_date=2026-01-01&end_date=2026-12-31"


def _get(client, path):
    return _ok(client.get(REPORTS + path))


def _section(data, title):
    return next(s for s in data["sections"] if s["title"] == title)


def _pick(rows, *keys):
    return [tuple(r.get(k) for k in keys) for r in rows]


@pytest.fixture()
def co(client, seed_accounts):
    _ok(
        client.put(
            "/api/settings",
            json={"company_type": "real_estate", "feature_brokerage": "true"},
        )
    )
    return client


def test_agent_production(co):
    plan = _plan(co, cap_amount=5000)
    one = _agent(co, plan=plan, office="North")
    two = _agent(co, "Blake Agent", plan=_plan(co, "Half", 50))
    _agent(co, "Casey Agent")
    _close(co, _deal(co, [one], "1 Way"))
    # both sides of a deal two agents share: 2 sides, 800,000 of volume
    halves = [{"agent_id": a, "share_percent": 50} for a in (one, two)]
    _close(co, _deal(co, halves, "2 Way", side="both", commission_percent=6))
    _close(co, _deal(co, [two], "3 Way"), "2027-01-10")
    _deal(co, [two], "4 Way")
    data = _get(co, f"agents?{YEAR}")
    s = data["sections"][0]
    # 1 Way: 12,000, 8,400 and 3,600. 2 Way: 12,000 each; the cap leaves
    # 1,400 to the company from the first agent and half from the second
    assert _pick(
        s["rows"], "agent", "office", "sides", "volume", "earned", "company_share"
    ) == [
        ("Avery Agent", "North", 2, 800000, 19000, 5000),
        ("Blake Agent", "", 1, 400000, 6000, 6000),
        ("Casey Agent", "", 0, 0, 0, 0),
    ]
    assert _pick(s["rows"], "cap", "toward_cap", "left") == [
        (5000, 5000, 0),
        (None, None, None),
        (None, None, None),
    ]
    total = s["total"]
    # the total is the company's own: 3 sides, and the 36,000 is all there
    assert (total["sides"], total["volume"]) == (3, 1200000)
    assert total["earned"] + total["company_share"] == 36000


def test_a_team_split_is_the_leads_commission(co):
    team = _ok(co.post(f"{API}/teams", json={"name": "Test Team"}))["id"]
    lead = _agent(co, "Lee Lead", plan=_plan(co, "Lead"), team_id=team, leads_team=True)
    fee = {"name": "Team split", "kind": "team", "percent": 10, "timing": "agent_share"}
    member = _agent(co, plan=_plan(co, "Member", fees=[fee]), team_id=team)
    _close(co, _deal(co, [member]))
    rows = _get(co, f"agents?{YEAR}")["sections"][0]["rows"]
    # 8,400 less 1,200 to the lead, who has no side of it
    assert _pick(rows, "agent", "sides", "earned") == [
        ("Avery Agent", 1, 7200),
        ("Lee Lead", 0, 1200),
    ]
    data = _get(co, f"agent-statement?agent_id={lead}&{YEAR}")
    assert _pick(_section(data, "Commissions")["rows"], "commission") == [(1200,)]


def test_pending_closings(co):
    agent = _agent(co, plan=_plan(co))
    _deal(co, [agent], "2 Way", expected_closing_date="2026-09-01")
    _deal(co, [agent], "1 Way", expected_closing_date="2026-07-01")
    _deal(co, [], "3 Way")
    _close(co, _deal(co, [agent], "4 Way"))
    fell = _deal(co, [agent], "5 Way")
    _ok(co.put(f"{API}/deals/{fell}", json={"status": "fell_through"}))
    data = _get(co, "pending")
    s = data["sections"][0]
    assert _pick(s["rows"], "property", "commission", "company_share") == [
        ("1 Way", 12000, 3600),
        ("2 Way", 12000, 3600),
        ("3 Way", 12000, None),
    ]
    assert (s["total"]["commission"], s["total"]["company_share"]) == (36000, 7200)
    assert data["notes"] == ["3 Way: Put at least one agent on the deal."]


def test_commission_by_lead_source_and_by_office(co):
    north = _agent(co, plan=_plan(co), office="North")
    south = _agent(co, "Blake Agent", plan=_plan(co, "Half", 50), office="South")
    _close(co, _deal(co, [north], "1 Way", lead_source="Sign"))
    _close(co, _deal(co, [south], "2 Way", lead_source="sign ", side="both"))
    _close(co, _deal(co, [south], "3 Way", price=100000))
    data = _get(co, f"sources?{YEAR}")
    keys = ("name", "deals", "sides", "volume", "commission", "company_share")
    assert data["title"] == "Commission by Lead Source"
    assert _pick(data["sections"][0]["rows"], *keys) == [
        ("Sign", 2, 3, 1200000, 24000, 9600),
        ("Not set", 1, 1, 100000, 3000, 1500),
    ]
    data = _get(co, f"sources?by=office&{YEAR}")
    assert _pick(data["sections"][0]["rows"], *keys) == [
        ("South", 2, 3, 900000, 15000, 7500),
        ("North", 1, 1, 400000, 12000, 3600),
    ]
    assert data["sections"][0]["total"]["commission"] == 27000
    assert co.get(f"{REPORTS}sources?by=color").status_code == 422


def test_an_agents_statement(co):
    agent = _agent(co, plan=_plan(co))
    for day, amount in (("2026-01-05", 400), ("2026-08-01", 100)):
        _ok(
            co.post(
                f"{API}/agents/{agent}/charges",
                json={"date": day, "description": "Desk fee", "amount": amount},
            )
        )
    bill = _close(co, _deal(co, [agent], "1 Way"))["bills"][0]["id"]
    direct = {"agent_id": agent, "share_percent": 100, "paid_at_closing": True}
    _close(co, _deal(co, [direct], "2 Way", closing_company="Test Title Co"))
    vendor = next(
        v["id"] for v in _ok(co.get("/api/vendors")) if v["name"] == "Avery Agent"
    )
    _ok(
        co.post(
            "/api/bill-payments",
            json={
                "vendor_id": vendor,
                "date": "2026-07-01",
                "amount": 3000,
                "check_number": "501",
                "pay_from_account_id": _named(co, "Checking"),
                "allocations": [{"bill_id": bill, "amount": 3000}],
            },
        )
    )
    data = _get(co, f"agent-statement?agent_id={agent}&{YEAR}")
    assert data["title"] == "Agent Statement: Avery Agent"
    # 8,400 twice, the first less the 400 owed: 8,000 on a bill, 8,400 paid
    # at the closing, and 3,000 of the bill paid since
    assert [r["amount"] for r in _section(data, "Summary")["rows"]] == [
        16800,
        -400,
        16400,
        11400,
        5000,
        100,
    ]
    assert _pick(
        _section(data, "Commissions")["rows"], "property", "commission", "charges"
    ) == [("1 Way", 8400, 400), ("2 Way", 8400, 0)]
    assert _pick(_section(data, "Payments")["rows"], "date", "reference", "amount") == [
        (DAY, "Test Title Co", 8400),
        ("2026-07-01", "501", 3000),
    ]
    assert _pick(_section(data, "Charges")["rows"], "amount", "owed") == [
        (400, 0),
        (100, 100),
    ]
    # up to the day before: nothing had been earned, and the 400 was owed
    data = _get(
        co,
        f"agent-statement?agent_id={agent}&start_date=2026-01-01&end_date=2026-06-14",
    )
    assert [r["amount"] for r in _section(data, "Summary")["rows"]] == [
        0,
        0,
        0,
        0,
        0,
        400,
    ]
    _refused(co.get(f"{REPORTS}agent-statement?agent_id=99"), 404, "Agent not found")


def test_earnest_money_by_holder(co):
    account = _trust(co)
    one, two = _deal(co, [], "1 Way"), _deal(co, [], "2 Way")
    _ok(_enter(co, one, account, amount=5000))
    for deal, name, amount, more in (
        (one, "Test Title Co", 1000, {"delivered_date": "2026-05-02"}),
        (two, "test title co", 2000, {"delivered_date": "2026-05-03"}),
        (two, "Test Attorney", 500, {}),
        (
            two,
            "Gone Escrow",
            900,
            {
                "delivered_date": "2026-05-01",
                "released_date": "2026-05-20",
                "release_reason": "fell_through",
            },
        ),
    ):
        kind = "attorney" if "Attorney" in name else "title_company"
        body = {"holder_kind": kind, "holder_name": name, "amount": amount, **more}
        _ok(co.post(f"{API}/deals/{deal}/earnest-money", json=body))
    data = _get(co, "earnest-money?as_of=2026-06-01")
    held = _section(data, "Held")
    assert _pick(held["rows"], "holder", "amount") == [
        ("Trust Checking", 5000),
        ("Total Trust Checking", 5000),
        ("Test Title Co", 1000),
        ("test title co", 2000),
        ("Total Test Title Co", 3000),
    ]
    assert held["total"]["amount"] == 8000
    assert _pick(_section(data, "Not delivered yet")["rows"], "holder", "amount") == [
        ("Test Attorney", 500)
    ]
    # before its release the third was held too
    data = _get(co, "earnest-money?as_of=2026-05-10")
    assert _section(data, "Held")["total"]["amount"] == 8900


def test_balances_and_a_deals_ledger(co):
    account = _trust(co)
    one, two = _deal(co, [], "1 Way"), _deal(co, [], "2 Way")
    _ok(_enter(co, one, account, amount=5000, reference="1001"))
    _ok(_enter(co, one, account, "refund", 2000, "2026-05-10"))
    wrong = _entries(_ok(_enter(co, one, account, "refund", 500, "2026-05-11")))[-1]
    _ok(co.post(f"{API}/trust/{wrong['id']}/void"))
    _ok(_enter(co, two, account, amount=700))
    _ok(_enter(co, two, account, "refund", 700, "2026-05-02"))
    data = _get(co, "trust-balances?as_of=2026-06-01")
    keys = ("property", "received", "paid", "balance")
    assert _pick(data["sections"][0]["rows"], *keys) == [("1 Way", 5000, 2000, 3000)]
    data = _get(co, "trust-balances?as_of=2026-06-01&include_zero=true")
    assert _pick(data["sections"][0]["rows"], *keys)[1] == ("2 Way", 700, 700, 0)
    assert data["sections"][0]["total"]["balance"] == 3000
    data = _get(co, "trust-balances?as_of=2026-05-05")
    assert data["sections"][0]["total"]["balance"] == 5000
    data = _get(co, f"trust-ledger?deal_id={one}")
    s = _section(data, "Trust Checking")
    assert _pick(s["rows"], "what", "received", "paid", "running") == [
        ("Received", 5000, None, 5000),
        ("Returned to the buyer", None, 2000, 3000),
        ("Returned to the buyer (void)", None, None, 3000),
    ]
    assert (s["total"]["received"], s["total"]["paid"], s["total"]["running"]) == (
        5000,
        2000,
        3000,
    )
    _refused(co.get(f"{REPORTS}trust-ledger?deal_id=99"), 404, "Deal not found")
    checking = _named(co, "Checking")
    _refused(
        co.get(f"{REPORTS}trust-balances?account_id={checking}"),
        404,
        "not a trust account",
    )


FROM_STATEMENT = "From the bank statement to the books"
FROM_LEDGERS = "From the deals' ledgers to the books"


def test_three_way_reconciliation(co, db_session):
    _refused(co.get(f"{REPORTS}trust-reconciliation"), 404, "No bank account is marked")
    account = _trust(co)
    one, two = _deal(co, [], "1 Way"), _deal(co, [], "2 Way")
    a = _entries(_ok(_enter(co, one, account, amount=5000)))[0]["transaction_id"]
    b = _entries(_ok(_enter(co, two, account, amount=3000)))[0]["transaction_id"]
    # before any bank statement: two of the three, and what to do
    data = _get(co, "trust-reconciliation?as_of=2026-05-31")
    assert data["statement_balance"] is None and data["agree"] is False
    assert (data["book_balance"], data["ledger_total"]) == (8000, 8000)
    assert "Reconcile it under Banking" in data["notes"][0]
    # everything on the May statement: all three agree
    _reconcile(co, account, "2026-05-31", 8000, [a, b])
    data = _get(co, "trust-reconciliation?as_of=2026-06-10")
    figures = ("statement_balance", "book_balance", "ledger_total")
    assert [data[k] for k in figures] == [8000, 8000, 8000]
    assert data["agree"] is True and data["statement_date"] == "2026-05-31"
    assert _section(data, FROM_STATEMENT)["rows"] == []
    # June: a check not cashed yet, a deposit not there yet, and one voided,
    # which is no difference at all
    _ok(_enter(co, one, account, "refund", 1000, "2026-06-20", reference="77"))
    _ok(_enter(co, two, account, amount=400, on="2026-06-30"))
    rows = _entries(_ok(_enter(co, two, account, "refund", 50, "2026-06-21")))
    gone = next(e["id"] for e in rows if e["amount"] == 50)
    _ok(co.post(f"{API}/trust/{gone}/void"))
    _reconcile(co, account, "2026-06-30", 8000, [])
    data = _get(co, "trust-reconciliation?as_of=2026-07-15")
    assert [data[k] for k in figures] == [8000, 7400, 7400]
    s = _section(data, FROM_STATEMENT)
    assert _pick(s["rows"], "date", "reference", "amount") == [
        ("2026-06-20", "77", -1000),
        ("2026-06-30", "", 400),
    ]
    assert s["total"]["amount"] == -600 and "Blair Buyer" in s["rows"][0]["what"]
    assert _section(data, FROM_LEDGERS)["rows"] == []
    assert _pick(
        _section(data, "The deals' ledgers")["rows"], "property", "balance"
    ) == [
        ("1 Way", 4000),
        ("2 Way", 3400),
    ]


def test_three_way_names_what_no_deal_has(co, db_session):
    """An entry no page of the program can make, put straight in the ledger."""
    account = _trust(co)
    deal = _deal(co, [], "1 Way")
    a = _entries(_ok(_enter(co, deal, account, amount=5000)))[0]["transaction_id"]
    income = next(
        x["id"] for x in _ok(co.get("/api/accounts")) if x["account_type"] == "income"
    )
    txn = Transaction(
        date=date(2026, 5, 9), description="Bank interest", source_type="manual"
    )
    db_session.add(txn)
    db_session.flush()
    for acct, debit, credit in ((account, 12, 0), (income, 0, 12)):
        db_session.add(
            TransactionLine(
                transaction_id=txn.id,
                account_id=acct,
                debit=Decimal(debit),
                credit=Decimal(credit),
            )
        )
    db_session.get(Account, account).balance += 12
    db_session.commit()
    _reconcile(co, account, "2026-05-31", 5012, [a, txn.id])
    data = _get(co, "trust-reconciliation?as_of=2026-05-31")
    assert (data["statement_balance"], data["book_balance"]) == (5012, 5012)
    assert data["ledger_total"] == 5000 and data["agree"] is False
    s = _section(data, FROM_LEDGERS)
    assert _pick(s["rows"], "what", "amount") == [
        ("On no deal's ledger: Journal entry, Bank interest", 12)
    ]
    assert s["total"]["amount"] == 12
    # a ledger row whose amount is not what was posted is said too
    row = db_session.query(TrustEntry).one()
    row.amount = Decimal(4990)
    db_session.commit()
    s = _section(_get(co, "trust-reconciliation?as_of=2026-05-31"), FROM_LEDGERS)
    assert _pick(s["rows"], "amount") == [(12,), (10,)]
    assert "are not the same" in s["rows"][1]["what"]


def test_every_report_prints_and_saves(co):
    account = _trust(co)
    agent = _agent(co, plan=_plan(co))
    deal = _deal(co, [agent], "1 Way")
    _ok(_enter(co, deal, account))
    _close(co, _deal(co, [agent], "2 Way", lead_source="=1+1"))
    _vendor(co, "Unused")
    for path, said in (
        (f"agents?{YEAR}", "Avery Agent"),
        ("pending", "1 Way"),
        (f"sources?{YEAR}", "Not set"),
        (f"agent-statement?agent_id={agent}&{YEAR}", "2 Way"),
        ("earnest-money?as_of=2026-06-01", "Total Trust Checking"),
        ("trust-balances?as_of=2026-06-01", "1 Way"),
        (f"trust-ledger?deal_id={deal}", "Blair Buyer"),
        ("trust-reconciliation?as_of=2026-06-01", "The three balances"),
    ):
        name, _, query = path.partition("?")
        data = _get(co, path)
        said = "=1+1" if name == "sources" else said
        page = co.get(f"{REPORTS}{name}/print?{query}")
        assert page.status_code == 200 and said in page.text, name
        text = co.get(f"{REPORTS}{name}/csv?{query}").text
        rows = list(csv.reader(io.StringIO(text.lstrip("\ufeff"))))
        assert ["Report", data["title"]] in rows, name
        assert [c["label"] for c in data["sections"][0]["columns"]] in rows, name
        assert said in text, name
        assert not re.search(r"(^|,)=1", text), "a cell a spreadsheet would run"
        assert co.get(f"{REPORTS}{name}?color=red").status_code == 422, name


def test_a_report_with_nothing_in_it_still_draws(co):
    _trust(co)
    for name in ("agents", "pending", "sources", "earnest-money", "trust-balances"):
        data = _get(co, name)
        assert data["sections"][0]["empty"] in (
            co.get(f"{REPORTS}{name}/print").text.replace("&#39;", "'")
        ), name


def test_another_company_type_has_none_of_them(client, seed_accounts):
    for name in ("agents", "pending", "trust-reconciliation"):
        _refused(client.get(REPORTS + name), 409, "for real estate companies")
        assert client.get(f"{REPORTS}{name}/csv").status_code == 409


def test_a_bookkeeper_has_none_of_them():
    from app.main import _role_allows

    for role in ("bookkeeper", "readonly", "accountant"):
        assert not _role_allows(role, "GET", f"{REPORTS}agents/pdf")
    assert _role_allows("admin", "GET", f"{REPORTS}agents/pdf")
