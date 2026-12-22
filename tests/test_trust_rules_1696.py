"""Brokerage (#1696), stage 3: a state's trust account rule. Illinois is the
one here, 68 Ill. Adm. Code 1450.750 as amended effective July 7, 2025: its
due dates and warnings, its records in print, and the brokerage's own money in
a trust account, which every state has. Every name and figure is made up."""

import csv
import io
import random
from datetime import date

import pytest

from app.models.bank_check_details import BankCheckDetails
from app.models.brokerage import RULE_TABLES, TrustOwnEntry
from app.services import trust_rules
from app.services.audit_redaction import HR_TABLES
from app.services.business_days import Calendar, federal_holidays
from app.services.trust_rules.base import KINDS, Context
from tests.test_brokerage_1696 import API, _agent, _balances, _close, _deal, _ok
from tests.test_brokerage_1696 import _plan, _refused
from tests.test_brokerage_trust_1696 import (
    HELD,
    _enter,
    _entries,
    _named,
    _reconcile,
    _trust,
)

REPORT = "/api/reports/brokerage-state-record"
RECORDS = ("journal", "ledgers", "reconciliation", "log")


@pytest.fixture()
def today(monkeypatch):
    """Say which day it is to the rules."""
    was = trust_rules.context

    def on(day):
        monkeypatch.setattr(
            trust_rules,
            "context",
            lambda db: Context(date.fromisoformat(day), was(db).days),
        )

    return on


def _company(client, state):
    body = {"company_type": "real_estate", "feature_brokerage": "true"}
    _ok(client.put("/api/settings", json={**body, "company_state": state}))


@pytest.fixture()
def co(client, seed_accounts, today):
    _company(client, "IL")
    today("2026-05-01")
    return client


@pytest.fixture()
def deal(co):
    return _deal(
        co,
        [_agent(co, plan=_plan(co))],
        contract_date="2026-05-01",
        expected_closing_date="2026-06-30",
    )


def _row(client, account):
    rows = _ok(client.get(f"{API}/trust-accounts"))
    return next(r["id"] for r in rows if r["account_id"] == account)


def _items(client, deal, cite):
    """[(kind, due, text)] of a deal's items from one subsection."""
    got = _ok(client.get(f"{API}/deals/{deal}"))["trust"]["state"]["items"]
    assert all(i["kind"] in KINDS for i in got)
    return [(i["kind"], i["due"], i["text"]) for i in got if cite in i["cite"]]


def _one(client, deal, cite):
    got = _items(client, deal, cite)
    assert len(got) == 1, got
    return got[0]


def _escrow(client, deal, **fields):
    return _ok(client.put(f"{API}/deals/{deal}/escrow", json=fields))


def _own(client, trust_id, kind, amount, other, on="2026-05-01", **more):
    body = {"kind": kind, "amount": amount, "date": on, "other_account_id": other}
    return client.post(
        f"{API}/trust-accounts/{trust_id}/own-funds", json={**body, **more}
    )


def _month(client, trust_id, month):
    got = _ok(client.get(f"{API}/trust-accounts/{trust_id}"))["months"]
    return next(m for m in got if m["month"].startswith(month))


# ── business days ─────────────────────────────────────────────────────────


def test_business_days_skip_weekends_and_observed_holidays():
    assert len(federal_holidays(2026)) == 11
    assert date(2026, 7, 3) in federal_holidays(2026)  # July 4 is a Saturday
    assert date(2027, 7, 5) in federal_holidays(2027)  # July 4 is a Sunday
    # New Year's Day 2028 is a Saturday, observed in the year before
    assert date(2027, 12, 31) in federal_holidays(2027)
    assert date(2028, 1, 1) not in federal_holidays(2028)
    days = Calendar()
    for start, due in (
        ("2026-05-04", "2026-05-05"),  # Monday
        ("2026-05-08", "2026-05-11"),  # Friday
        ("2026-05-09", "2026-05-11"),  # Saturday
        ("2026-05-22", "2026-05-26"),  # Friday before Memorial Day
        ("2026-11-25", "2026-11-27"),  # the day before Thanksgiving
    ):
        assert days.next_after(date.fromisoformat(start)).isoformat() == due
    assert days.before(date(2026, 5, 27), 2) == date(2026, 5, 22)
    assert Calendar.of([date(2026, 5, 5)]).next_after(date(2026, 5, 4)) == date(
        2026, 5, 6
    )
    assert days.friday_note(date(2026, 7, 2), date(2026, 7, 6)) == date(2026, 7, 3)
    assert days.friday_note(date(2026, 5, 22), date(2026, 5, 26)) is None


# ── which state ───────────────────────────────────────────────────────────


def test_the_state_is_the_companys_or_the_one_chosen(client, seed_accounts):
    for said in ("IL", "il", " Illinois "):
        _company(client, said)
        got = _ok(client.get(f"{API}/trust-rules"))
        assert (got["state"], got["chosen"]) == ("IL", None), said
    assert got["rule"] == (
        "Illinois, 68 Ill. Adm. Code 1450.750, as amended effective July 7, 2025"
    )
    assert "sponsoring broker remains responsible" in got["sentence"]
    assert [r["key"] for r in got["records"]] == list(RECORDS)
    assert any(
        "once a month" in c["text"] and c["cite"] == "1450.755(b)"
        for c in got["checklist"]
    )
    url = f"{API}/trust-rules"
    got = _ok(client.put(url, json={"state": "OH"}))
    assert (got["state"], got["chosen"], got["rule"]) == ("OH", "OH", None)
    _refused(client.put(url, json={"state": "ZZ"}), 422, "Choose a state")
    got = _ok(client.put(url, json={"state": None, "closed_days": ["2026-05-05"]}))
    assert (got["state"], got["closed_days"]) == ("IL", ["2026-05-05"])
    _company(client, "")
    assert "Choose the state" in _ok(client.get(url))["sentence"]


def test_another_state_is_told_its_rules_are_not_added(co, db_session, deal):
    account = _trust(co)
    _company(co, "Ohio")
    got = _ok(_enter(co, deal, account, on="2026-01-02", paid_by="cash"))
    assert got["trust"]["state"] == {"rule": None, "items": [], "pay_notes": []}
    rules = _ok(co.get(f"{API}/trust-rules"))
    assert rules["sentence"].startswith(
        "Ohio's trust account due dates and record layouts are not added yet."
    )
    assert rules["records"] == rules["checklist"] == rules["open"] == []
    trust_id = _row(co, account)
    got = _ok(_own(co, trust_id, "in", 100, _named(co, "Checking")))
    assert (got["own_funds"], got["rule"], got["own_note"]) == (100, None, "")
    assert got["items"] == got["months"] == []
    # nothing it is told, and nothing posted, has Illinois' words in it
    pages = (rules, got, _ok(co.get(f"{API}/deals/{deal}"))["trust"])
    for words in ("Illinois", "1450", "service charges", "sponsoring"):
        for page in pages:
            said = {k: v for k, v in page.items() if k != "states"}
            assert words not in str(said), words
    entry = _ok(co.get(f"/api/journal/{got['own_entries'][0]['transaction_id']}"))
    assert "own funds, Trust Checking" in str(entry)
    for record in RECORDS:
        for kind in ("", "/pdf", "/csv", "/print"):
            r = co.get(f"{REPORT}{kind}?record={record}")
            _refused(r, 409, "Ohio's trust account due dates")
    # the generic reports still answer
    base = f"/api/reports/brokerage-trust-reconciliation?account_id={account}"
    assert _ok(co.get(base))["own_funds"] == 100


# ── (d): in the bank by the next business day ─────────────────────────────


@pytest.mark.parametrize(
    "contract, received, due",
    [
        ("2026-05-04", "2026-05-04", "2026-05-05"),
        ("2026-05-08", "2026-05-08", "2026-05-11"),  # over a weekend
        ("2026-05-22", "2026-05-22", "2026-05-26"),  # and Memorial Day
        ("2026-05-11", "2026-05-06", "2026-05-12"),  # came with the offer: (A)
        ("2026-05-04", "2026-05-13", "2026-05-14"),  # came after it: (B)
    ],
)
def test_a_deposit_is_due_the_next_business_day(
    co, today, deal, contract, received, due
):
    account = _trust(co)
    _escrow(co, deal, contract_date=contract)
    got = _ok(_enter(co, deal, account, on=received))
    entry = _entries(got)[0]["id"]
    today(due)
    assert _one(co, deal, "(d)(1)")[:2] == ("due", due)
    today("2026-05-29")
    kind, day, text = _one(co, deal, "(d)(1)")
    assert (kind, day) == ("late", due) and "$5,000.00 received from Blair" in text
    url = f"{API}/trust/{entry}"
    _ok(co.put(url, json={"deposited_date": due}))
    assert _items(co, deal, "(d)(1)") == []
    _ok(co.put(url, json={"deposited_date": "2026-05-28"}))
    kind, _day, text = _one(co, deal, "(d)(1)")
    assert kind == "past" and "was done on May 28, 2026" in text


def test_a_day_the_bank_was_closed_moves_the_due_date(co, deal):
    account = _trust(co)
    _ok(_enter(co, deal, account))  # Friday, May 1
    assert _one(co, deal, "(d)(1)")[1] == "2026-05-04"
    _ok(co.put(f"{API}/trust-rules", json={"closed_days": ["2026-05-04"]}))
    assert _one(co, deal, "(d)(1)")[1] == "2026-05-05"
    # a holiday observed on a Friday, when the bank may have been open
    _escrow(co, deal, contract_date="2026-07-02")
    _kind, due, text = _one(co, deal, "(d)(1)")
    assert due == "2026-07-06" and "if your bank was open, it was due then" in text


def test_the_start_is_asked_for_when_it_is_not_known(co, today, deal):
    account = _trust(co)
    _escrow(co, deal, contract_date=None)
    entry = _entries(_ok(_enter(co, deal, account)))[0]["id"]
    kind, due, text = _one(co, deal, "(d)(1)")
    assert (kind, due) == ("todo", None) and "Enter the contract date" in text
    url = f"{API}/trust/{entry}"
    _ok(co.put(url, json={"deposit_clock": "receipt"}))
    assert _one(co, deal, "(d)(1)")[1] == "2026-05-04"
    # the contract's day, not there yet, is still asked for
    _ok(co.put(url, json={"deposit_clock": "contract"}))
    assert _one(co, deal, "(d)(1)")[0] == "todo"
    # in time whichever it runs from
    _ok(co.put(url, json={"deposit_clock": None, "deposited_date": "2026-05-04"}))
    assert _items(co, deal, "(d)(1)") == []
    _refused(co.put(url, json={"deposited_date": "2026-04-30"}), 422, "before it was")
    _refused(co.put(url, json={"deposit_clock": "x"}), 422, "runs from")
    _refused(co.put(url, json={"paid_by": "x"}), 422, "by check, in cash")
    more = {"deposited_date": "2026-04-30"}
    _refused(_enter(co, deal, account, **more), 422, "before it was received")
    more = {"paid_by": "cash"}
    _refused(_enter(co, deal, account, "refund", 1, **more), 422, "belong to a receipt")


def test_cash_asks_for_a_receipt(co, deal):
    account = _trust(co)
    got = _ok(_enter(co, deal, account, paid_by="cash", on_behalf_of="Casey Buyer"))
    kind, _due, text = _one(co, deal, "(c)")
    assert kind == "todo" and "Blair Buyer paid $5,000.00 in cash" in text
    entry = _entries(got)[0]["id"]
    _ok(co.put(f"{API}/trust/{entry}", json={"receipt_given_date": "2026-05-01"}))
    assert _items(co, deal, "(c)") == []


def test_nothing_from_before_the_rule_took_effect_is_measured(co, deal):
    account = _trust(co)
    _escrow(co, deal, contract_date="2025-06-02")
    _ok(_enter(co, deal, account, on="2025-06-02", paid_by="cash"))
    assert _items(co, deal, "(d)(1)") == _items(co, deal, "(c)") == []


# ── (f), (g): paying out ──────────────────────────────────────────────────


def _held(co, deal, **more):
    """$5,000 in trust, deposited in time, with the parties named."""
    account = _trust(co)
    _ok(_enter(co, deal, account, deposited_date="2026-05-04"))
    _escrow(co, deal, seller_names="Sam Seller", buyer_names="Blair Buyer", **more)
    return account


def test_the_ledger_asks_for_the_parties(co, deal):
    account = _trust(co)
    assert _items(co, deal, "(i)(2)") == []
    _ok(_enter(co, deal, account))
    assert "the seller and the buyer" in _one(co, deal, "(i)(2)")[2]
    _escrow(co, deal, seller_names="Sam Seller", buyer_names="Blair Buyer")
    assert _items(co, deal, "(i)(2)") == []


def test_paying_out_is_due_the_business_day_after_notice(co, today, deal):
    account = _held(co, deal)
    _ok(co.put(f"{API}/deals/{deal}", json={"status": "fell_through"}))
    kind, due, text = _one(co, deal, "(g)(1)(A)")
    assert (kind, due) == ("todo", None) and "had notice that this deal ended" in text
    _escrow(co, deal, notice_date="2026-05-22")  # Friday before Memorial Day
    today("2026-05-26")
    assert _one(co, deal, "(g)(1)(A)")[:2] == ("due", "2026-05-26")
    today("2026-05-27")
    assert _one(co, deal, "(g)(1)(A)")[:2] == ("late", "2026-05-26")
    # all principals' written direction, with its date and who gave it
    _refused(
        co.put(f"{API}/deals/{deal}/escrow", json={"direction_kind": "written"}),
        422,
        "its date and who gave it",
    )
    said = {"direction_date": "2026-05-26", "direction_note": "Both principals"}
    _escrow(co, deal, direction_kind="written", **said)
    assert _items(co, deal, "(g)(1)(A)") == []
    kind, _due, text = _one(co, deal, "(g)(1)(B)")
    assert kind == "note" and "Both principals, dated May 26, 2026" in text
    blank = {"direction_kind": None, "direction_date": None, "direction_note": None}
    _escrow(co, deal, **blank)
    _ok(_enter(co, deal, account, "refund", 5000, on="2026-05-28"))
    kind, due, text = _one(co, deal, "(g)(1)(A)")
    assert (kind, due) == ("past", "2026-05-26") and "done on May 28, 2026" in text


def test_paid_in_time_nothing_is_said(co, today, deal):
    account = _held(co, deal)
    _ok(co.put(f"{API}/deals/{deal}", json={"status": "fell_through"}))
    _escrow(co, deal, notice_date="2026-05-22")
    _ok(_enter(co, deal, account, "refund", 5000, on="2026-05-26"))
    today("2026-06-15")
    assert _ok(co.get(f"{API}/deals/{deal}"))["trust"]["state"]["items"] == []


def test_commission_leaves_between_the_closing_and_the_next_business_day(
    co, today, deal
):
    account = _held(co, deal)
    checking = _named(co, "Checking")
    _ok(co.put(f"{API}/deals/{deal}", json={"commission_from_trust": 5000}))
    _close(co, deal, "2026-06-26")  # Friday
    today("2026-06-29")
    assert _one(co, deal, "(g)(2)")[:2] == ("due", "2026-06-29")
    today("2026-06-30")
    assert _one(co, deal, "(g)(2)")[:2] == ("late", "2026-06-29")
    said = {"direction_date": "2026-06-26", "direction_note": "Both principals"}
    _escrow(co, deal, direction_kind="written", **said)
    assert _items(co, deal, "(g)(2)") == []
    # a contract's own terms are for paying out before the closing: not this
    _escrow(co, deal, direction_kind="contract")
    assert _one(co, deal, "(g)(2)")[0] == "late"

    def move(day):
        got = _ok(
            _enter(
                co, deal, account, "commission", 5000, on=day, to_account_id=checking
            )
        )
        return max(e["id"] for e in _entries(got))

    late = move("2026-06-30")
    assert _one(co, deal, "(g)(2)")[0] == "past"
    _ok(co.post(f"{API}/trust/{late}/void"))
    early = move("2026-06-25")
    assert "before the deal closed on Jun 26, 2026" in _one(co, deal, "(g)(2)")[2]
    _ok(co.post(f"{API}/trust/{early}/void"))
    move("2026-06-29")
    assert _items(co, deal, "(g)(2)") == []


def test_the_closing_agent_is_paid_up_to_two_business_days_before(co, deal):
    account = _held(co, deal, contract_date="2026-05-01")
    _ok(co.put(f"{API}/deals/{deal}", json={"expected_closing_date": "2026-05-27"}))
    notes = _ok(co.get(f"{API}/deals/{deal}"))["trust"]["state"]["pay_notes"]
    assert "to the closing agent from May 22, 2026" in notes[0]
    got = _ok(_enter(co, deal, account, "closing", 5000, on="2026-05-21"))
    kind, _due, text = _one(co, deal, "(g)(5)")
    assert kind == "past" and "from May 22, 2026" in text
    _ok(co.post(f"{API}/trust/{_entries(got)[-1]['id']}/void"))
    _ok(_enter(co, deal, account, "closing", 5000, on="2026-05-22"))
    assert _items(co, deal, "(g)") == []
    _ok(co.put(f"{API}/deals/{deal}", json={"expected_closing_date": None}))
    assert _one(co, deal, "(g)(5)")[0] == "todo"


def test_money_paid_before_the_end_answers_for_it(co, today, deal):
    account = _held(co, deal)
    today("2026-05-12")
    _ok(_enter(co, deal, account, "refund", 1000, on="2026-05-12"))
    kind, _due, text = _one(co, deal, "(f), (g)")
    assert kind == "past" and "before the deal closed or ended" in text
    # (g)(6): a written direction received before the closing is also a due date
    said = {"direction_date": "2026-05-08", "direction_note": "Both principals"}
    _escrow(co, deal, direction_kind="written", **said)
    assert _items(co, deal, "(f), (g)") == []
    assert _one(co, deal, "(g)(6)")[:2] == ("past", "2026-05-11")
    said["direction_date"] = "2026-05-11"
    _escrow(co, deal, direction_kind="written", **said)
    assert _items(co, deal, "(g)(6)") == []
    for kind in ("contract", "court"):
        _escrow(co, deal, direction_kind=kind)
        assert _items(co, deal, "(f), (g)") == [], kind
    assert _one(co, deal, "(g)(8)")[0] == "todo"
    assert _ok(co.get(f"{API}/deals/{deal}"))["trust"]["state"]["pay_notes"] == []


# ── (h): disputes ─────────────────────────────────────────────────────────


def test_disputed_money_is_held_and_paying_it_warns(co, today, deal):
    account = _held(co, deal)
    _ok(co.put(f"{API}/deals/{deal}", json={"status": "fell_through"}))
    _escrow(co, deal, notice_date="2026-05-06")
    today("2026-05-20")
    assert _one(co, deal, "(g)(1)(A)")[0] == "late"
    _escrow(co, deal, disputed_date="2026-05-07", dispute_note="Both want it")
    assert _items(co, deal, "(g)") == []
    kind, _due, text = _one(co, deal, "(h)(1)")
    assert kind == "hold" and "Hold the $5,000.00" in text
    for words in ("written release", "civil action", "State Treasurer"):
        assert words in text
    state = _ok(co.get(f"{API}/deals/{deal}"))["trust"]["state"]
    assert "in dispute" in state["pay_notes"][0]
    # it warns, and does not refuse
    _ok(_enter(co, deal, account, "refund", 1000, on="2026-05-20"))
    kinds = [i[0] for i in _items(co, deal, "(h)(1)")]
    assert kinds == ["past", "hold"]
    for fields, words in (
        ({"dispute_outcome": "release"}, "how the dispute ended and the day"),
        (
            {"dispute_outcome": "release", "dispute_outcome_date": "2026-05-01"},
            "can't end before",
        ),
        ({"disputed_date": None}, "the day the dispute began"),
        ({"dispute_outcome": "x"}, "A dispute ends with"),
    ):
        _refused(co.put(f"{API}/deals/{deal}/escrow", json=fields), 422, words)
    _escrow(co, deal, dispute_outcome="release", dispute_outcome_date="2026-05-22")
    assert _one(co, deal, "(h)(1)(A)")[:2] == ("due", "2026-05-26")
    today("2026-05-27")
    assert _one(co, deal, "(h)(1)(A)")[0] == "late"
    _ok(_enter(co, deal, account, "refund", 4000, on="2026-05-26"))
    assert _items(co, deal, "(h)(1)(A)") == []
    for outcome, cite in (("court", "(h)(1)(B)"), ("state", "(h)(1)(C)")):
        _escrow(co, deal, dispute_outcome=outcome)
        assert _one(co, deal, cite)[0] == "note"


# ── (b)(5): the brokerage's own money ─────────────────────────────────────


def test_own_funds_are_a_ledger_of_their_own(co, db_session, deal):
    account = _held(co, deal)
    checking, trust_id = _named(co, "Checking"), _row(co, account)
    fees = _named(co, "Bank Charges & Fees")
    _refused(_own(co, trust_id, "in", 100, account), 409, "operating bank account")
    _refused(_own(co, trust_id, "fee", 5, checking), 409, "expense account")
    _refused(_own(co, trust_id, "out", 5, checking), 409, "other people's money")
    _refused(_own(co, trust_id, "x", 5, checking), 422, "put in, taken by the bank")
    got = _ok(_own(co, trust_id, "in", 100, checking))
    first = got["own_entries"][0]
    entry = _ok(co.get(f"/api/journal/{first['transaction_id']}"))
    assert "own funds for service charges, Trust Checking" in str(entry)
    got = _ok(_own(co, trust_id, "fee", 15, fees, on="2026-05-29"))
    assert (got["own_funds"], got["held"], got["book_balance"]) == (85, 5000, 5085)
    assert "used" in got["own_entries"][0]["cannot_void_reason"]
    # what the owner put in from their own pocket is equity
    equity = _named(co, "Owner's Equity")
    _ok(_own(co, trust_id, "in", 50, equity))
    _refused(_own(co, trust_id, "out", 136, checking), 409, "below zero on May 29")
    more = {"on": "2026-05-30"}
    _refused(
        _own(co, trust_id, "out", 136, checking, **more), 409, "can't be taken out"
    )
    got = _ok(_own(co, trust_id, "out", 50, equity, on="2026-05-30"))
    assert _balances(db_session) == {
        "Trust Checking": "5085.00",
        "Checking": "-100.00",
        "Bank Charges & Fees": "15.00",
        HELD: "-5000.00",
    }
    fee = got["own_entries"][-2]["id"]
    got = _ok(co.post(f"{API}/trust-own/{fee}/void"))
    assert (got["own_funds"], got["book_balance"]) == (100, 5100)
    _refused(co.post(f"{API}/trust-own/{fee}/void"), 409, "already void")
    # the journal can't void it, and the account stays a trust account
    txn = first["transaction_id"]
    _refused(co.post(f"/api/journal/{txn}/void"), 400, "brokerage's own money")
    _refused(co.delete(f"{API}/trust-accounts/{trust_id}"), 409, "stays a trust")


def test_own_funds_keep_to_a_closed_period_and_a_reconciliation(co, deal):
    account = _held(co, deal)
    trust_id, checking = _row(co, account), _named(co, "Checking")
    got = _ok(_own(co, trust_id, "in", 100, checking, on="2026-05-05"))
    first = _entries(_ok(co.get(f"{API}/deals/{deal}")))[0]["transaction_id"]
    own = got["own_entries"][0]
    _reconcile(co, account, "2026-05-31", 5100, [first, own["transaction_id"]])
    r = co.post(f"{API}/trust-own/{own['id']}/void")
    assert r.status_code in (400, 409) and "reconcil" in r.text, r.text
    _ok(co.put("/api/settings", json={"closing_date": "2026-06-30"}))
    r = _own(co, trust_id, "in", 5, checking, on="2026-06-15")
    assert r.status_code in (400, 403, 409) and "clos" in r.text, r.text
    assert _ok(co.get(f"{API}/trust-accounts/{trust_id}"))["own_funds"] == 100


def test_a_charge_can_run_past_what_is_there_and_says_so(co, deal):
    account = _held(co, deal)
    trust_id = _row(co, account)
    got = _ok(_own(co, trust_id, "fee", 12, _named(co, "Bank Charges & Fees")))
    assert got["own_funds"] == -12 and "short by that much" in got["own_warning"]
    # putting it back is right whatever day it is entered for
    got = _ok(_own(co, trust_id, "in", 12, _named(co, "Checking"), on="2026-05-04"))
    assert (got["own_funds"], got["own_warning"]) == (0, "")


def test_own_funds_are_no_more_than_the_banks_minimum(co, deal):
    account = _held(co, deal)
    trust_id = _row(co, account)
    url = f"{API}/trust-accounts/{trust_id}"

    def said():
        rows = _ok(co.get(url))["items"]
        return " ".join(i["text"] for i in rows if "(b)(5)" in i["cite"])

    assert said() == ""
    _ok(_own(co, trust_id, "in", 150, _named(co, "Checking")))
    assert "Enter the least the bank asks" in said()
    _ok(co.put(url, json={"own_minimum": 100}))
    assert (
        "$50.00 more than the $100.00" in said() and "Enter where the proof" in said()
    )
    _ok(co.put(url, json={"own_minimum": 150, "own_minimum_proof": "Fee schedule"}))
    assert said() == ""


def test_the_books_tie_with_own_funds_in_them(co, db_session, deal):
    account = _held(co, deal)
    trust_id = _row(co, account)
    url = f"/api/reports/brokerage-trust-reconciliation?account_id={account}"
    labels = [r["label"] for r in _ok(co.get(url))["sections"][0]["rows"]]
    assert not any("own funds" in x for x in labels)  # as it printed before
    first = _entries(_ok(co.get(f"{API}/deals/{deal}")))[0]["transaction_id"]
    got = _ok(_own(co, trust_id, "in", 100, _named(co, "Checking")))
    own = got["own_entries"][0]["transaction_id"]
    _reconcile(co, account, "2026-05-31", 5100, [first, own])
    got = _ok(co.get(f"{url}&as_of=2026-06-01"))
    assert got["agree"] is True
    assert (got["statement_balance"], got["book_balance"]) == (5100, 5100)
    assert (got["ledger_total"], got["own_funds"]) == (5000, 100)
    assert got["sections"][2]["rows"] == []
    sheet = _ok(
        co.get(f"{REPORT}?record=reconciliation&account_id={account}&as_of=2026-06-01")
    )
    assert sheet["agree"] is True
    assert "statement, the journal and the ledgers agree" in str(sheet["notes"])


# ── (i)(3): the monthly reconciliation ────────────────────────────────────


def test_a_statement_is_reconciled_within_ten_days(co, today, deal):
    account = _held(co, deal)
    trust_id = _row(co, account)
    url = f"{API}/trust-accounts/{trust_id}"
    assert _ok(co.get(url))["months"] == []
    today("2026-07-05")
    # nothing came in or went out in June
    may, june = _month(co, trust_id, "2026-05"), _month(co, trust_id, "2026-06")
    assert (may["activity"], june["activity"]) == (True, False)
    assert (may["keep_until"], june["due"]) == ("2031-05-31", None)

    def said():
        rows = _ok(co.get(url))["items"]
        return [(i["kind"], i["due"]) for i in rows if "(i)(3)" in i["cite"]]

    assert said() == [("todo", None)]
    day = {"statement_date": "2026-05-31", "received_date": "2026-06-03"}
    _refused(
        co.post(f"{url}/statements", json={**day, "received_date": "2026-05-30"}),
        422,
        "on or after the day it ends",
    )
    _ok(co.post(f"{url}/statements", json=day))
    assert said() == [("late", "2026-06-13")]
    today("2026-06-13")
    assert said() == [("due", "2026-06-13")]
    # finished under Banking, on the day this test runs: late
    first = _entries(_ok(co.get(f"{API}/deals/{deal}")))[0]["transaction_id"]
    _reconcile(co, account, "2026-05-31", 5000, [first])
    assert said() == [("past", "2026-06-13")]
    # the day entered here wins over it
    got = _ok(
        co.post(f"{url}/statements", json={**day, "reconciled_date": "2026-06-10"})
    )
    assert said() == []
    # a statement received for a month with no activity asks for nothing
    today("2026-07-20")
    _ok(
        co.post(
            f"{url}/statements",
            json={"statement_date": "2026-06-30", "received_date": "2026-07-02"},
        )
    )
    assert said() == [] and _month(co, trust_id, "2026-06")["due"] is None
    kept = next(m for m in got["months"] if m["statement_id"])["statement_id"]
    _ok(co.delete(f"{API}/trust-statements/{kept}"))
    assert _month(co, trust_id, "2026-05")["received_date"] is None


def test_everything_open_is_on_the_trust_page(co, today, deal):
    account = _trust(co)
    _ok(_enter(co, deal, account))
    today("2026-05-20")
    got = _ok(co.get(f"{API}/trust-rules"))["open"]
    assert (got[0]["what"], got[0]["kind"]) == ("1 Test Lane", "late")
    assert got[0]["link"] == f"#/brokerage/deals/{deal}"
    assert any(r["link"] == f"#/brokerage/trust/{_row(co, account)}" for r in got)
    assert {r["kind"] for r in got} <= {"late", "due", "hold", "todo"}


# ── (i): the records ──────────────────────────────────────────────────────


@pytest.fixture()
def books(co, deal):
    """A sale and a lease in one account, with own funds."""
    account = _held(co, deal)
    _ok(_enter(co, deal, account, "refund", 2000, on="2026-05-12", reference="2001"))
    lease = _deal(co, [], "2 Test Lane", deal_type="lease")
    _escrow(co, lease, seller_names="Lee Landlord", buyer_names="Toni Tenant")
    _ok(
        _enter(
            co,
            lease,
            account,
            amount=900,
            on="2026-05-06",
            party="Robin Relative",
            on_behalf_of="Toni Tenant",
        )
    )
    _ok(_own(co, _row(co, account), "in", 100, _named(co, "Checking"), on="2026-05-05"))
    return account


def _record(client, record, account, **more):
    query = {"record": record, "account_id": account, **more}
    query.setdefault("start_date", "2026-05-01")
    query.setdefault("end_date", "2026-05-31")
    return _ok(client.get(REPORT, params=query))


def test_the_journal_is_in_order_with_a_running_balance(co, books):
    got = _record(co, "journal", books)
    assert got["title"] == "Escrow Journal: Trust Checking"
    assert "1450.750(i)(1)" in got["notes"][0]
    rows = got["sections"][0]["rows"]
    assert [(r["date"], r["name"], r["running"]) for r in rows] == [
        ("2026-05-01", "Balance brought forward", 0),
        ("2026-05-01", "Blair Buyer", 5000),
        ("2026-05-05", "The brokerage", 5100),
        # (i)(1)(A): on whose behalf
        ("2026-05-06", "Toni Tenant (from Robin Relative)", 6000),
        ("2026-05-12", "Blair Buyer", 4000),
    ]
    assert (rows[-1]["reference"], rows[-1]["paid"]) == ("2001", 2000)
    later = _record(co, "journal", books, start_date="2026-05-10")
    assert later["sections"][0]["rows"][0]["running"] == 6000


def test_the_ledgers_are_a_deal_each_by_type(co, books):
    got = _record(co, "ledgers", books)
    assert [(s["group"], s["title"]) for s in got["sections"]] == [
        ("Sales", "1 Test Lane"),
        ("Leases", "2 Test Lane"),
        (
            "The brokerage's own funds",
            "The brokerage's own funds, for service charges",
        ),
    ]
    sale, lease, _own_part = got["sections"]
    assert sale["notes"] == ["Seller: Sam Seller. Buyer: Blair Buyer."]
    assert lease["notes"] == ["Landlord: Lee Landlord. Tenant: Toni Tenant."]
    assert [(r["received"], r["paid"], r["running"]) for r in sale["rows"]] == [
        (5000, None, 5000),
        (None, 2000, 3000),
    ]
    assert sale["rows"][1]["reference"] == "2001"
    # paid down to nothing before the period, a deal is no longer listed
    _ok(_enter(co, 2, books, "refund", 900, on="2026-05-20", party="Toni Tenant"))
    june = {"start_date": "2026-06-01", "end_date": "2026-06-30"}
    after = _record(co, "ledgers", books, **june)
    assert [s["group"] for s in after["sections"]] == [
        "Sales",
        "The brokerage's own funds",
    ]


def test_the_worksheet_compares_the_three_and_counts_checks_out(co, today, books):
    trust_id = _row(co, books)
    lines = _record(co, "journal", books)["sections"][0]["rows"][1:]
    txns = [int(r["link"].rsplit("/", 1)[1]) for r in lines]
    # the check of May 12 had not cleared
    _reconcile(co, books, "2026-05-31", 6000, txns[:-1])
    _ok(
        co.post(
            f"{API}/trust-accounts/{trust_id}/statements",
            json={"statement_date": "2026-05-31", "received_date": "2026-06-03"},
        )
    )
    today("2026-06-20")
    got = _record(co, "reconciliation", books, as_of="2026-06-20")
    figures = {r["label"]: r["amount"] for r in got["sections"][0]["rows"]}
    assert figures["Balance on the bank statement"] == 6000
    assert figures["In the books and not on the statement"] == -2000
    assert (
        figures["Bank balance with those counted"]
        == figures["Balance of the journal"]
        == figures["Balance of the ledgers"]
        == 4000
    )
    assert got["agree"] is True
    dates = {r["label"]: r["date"] for r in got["sections"][2]["rows"]}
    assert dates["Reconciliation due"] == "2026-06-13"
    assert dates["Keep until"] == "2031-05-31"


def test_the_log_keeps_account_numbers_masked_but_on_paper(co, db_session, books):
    number = "".join(random.choices("123456789", k=10))
    url = f"{API}/trust-accounts/{_row(co, books)}"
    _refused(co.put(url, json={"account_number": "12 x"}), 422, "is digits")
    _ok(
        co.put(
            url,
            json={
                "bank_name": "Test Bank",
                "bank_address": "5 Test Plaza\nTestville",
                "account_number": number,
                "deal_id": 1,
            },
        )
    )
    # leaving it out keeps it
    got = _ok(co.put(url, json={"bank_name": "Test Bank"}))
    assert got["account_number_last_four"] == number[-4:]
    assert number not in str(got)
    kept = db_session.query(BankCheckDetails).filter_by(account_id=books).one()
    assert number not in kept.account_number_enc
    assert not any("(i)(5)" in i["cite"] for i in got["items"])
    row = _record(co, "log", books)["sections"][0]["rows"][0]
    assert (row["number"], row["bank"]) == (f"Ends in {number[-4:]}", "Test Bank")
    assert (row["address"], row["deal"]) == ("5 Test Plaza\nTestville", "1 Test Lane")
    query = "?record=log&full_numbers=true"
    assert number not in co.get(REPORT + query).text
    assert number not in co.get(f"{REPORT}/csv{query}").text

    # on paper, whole when it is asked for and not otherwise
    assert number in co.get(f"{REPORT}/print{query}").text
    assert number not in co.get(f"{REPORT}/print?record=log").text


def test_every_record_prints_and_exports(co, books):
    for record in RECORDS:
        query = {"record": record, "start_date": "2026-05-01", "end_date": "2026-05-31"}
        page = co.get(f"{REPORT}/print", params=query)  # the PDF's own html
        assert page.status_code == 200 and "1450.750(i)" in page.text, record
        r = co.get(f"{REPORT}/csv", params=query)
        rows = list(csv.reader(io.StringIO(r.text)))
        assert any("1450.750(i)" in c for row in rows for c in row), record
        assert (["Sales"] in rows) == (record == "ledgers")


def test_the_new_tables_are_an_administrators(co, db_session, deal):
    assert {t.__tablename__ for t in RULE_TABLES} <= HR_TABLES
    # a deal an account was opened for can still be deleted
    account = _trust(co)
    url = f"{API}/trust-accounts/{_row(co, account)}"
    assert _ok(co.put(url, json={"deal_id": deal}))["deal_address"] == "1 Test Lane"
    _ok(co.delete(f"{API}/deals/{deal}"))
    assert _ok(co.get(url))["deal_id"] is None
    assert db_session.query(TrustOwnEntry).count() == 0
    _ok(
        co.post(
            f"{url}/statements",
            json={"statement_date": "2026-05-31", "received_date": "2026-06-01"},
        )
    )
    _ok(co.delete(url))
