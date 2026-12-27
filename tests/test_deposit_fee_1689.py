"""Make Deposits takes a fee off the deposit (#1689).

A card processor used outside SlowBooks Pro pays a day's card payments out as
one deposit, less its fee. The deposit is the payments ticked, plus the other
lines (#792), less the fee: one debit to the bank for what arrived, one debit
to the fee's expense account. The page, the slip, the edit, the void, the
register, the exports and the matching carry it, and a deposit with no fee
posts and prints exactly as it did.
"""

from decimal import Decimal
from pathlib import Path

import pytest

from app import EDITION_NAME
from app.models.accounts import Account
from app.models.deposit_lines import DepositOtherLine
from app.models.transactions import Transaction, TransactionLine
from app.services import pdf_service
from app.services.books_check import books_check
from tests.deposit_slip_cases_1689 import CASES, PREPRINTED

D = Decimal
DAY = "2026-09-12"
FIXTURES = Path(__file__).parent / "fixtures" / "deposit_slip_1689"


@pytest.fixture
def acme(client):
    return client.post("/api/customers", json={"name": "Acme Diner"}).json()["id"]


@pytest.fixture
def waiting(client, seed_accounts, acme):
    """A $300 and a $100 card payment waiting in Undeposited Funds."""
    for amount in ("300.00", "100.00"):
        r = client.post(
            "/api/payments",
            json={
                "customer_id": acme,
                "date": "2026-09-10",
                "amount": amount,
                "method": "Credit Card",
                "allocations": [],
            },
        )
        assert r.status_code == 201, r.text
    return [
        p["transaction_line_id"] for p in client.get("/api/deposits/pending").json()
    ]


def _deposit(client, accounts, **body):
    return client.post(
        "/api/deposits",
        json={
            "deposit_to_account_id": accounts["1000"].id,
            "date": DAY,
            "reference": "BATCH-1",
            **body,
        },
    )


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _posted(db, txn_id):
    """{account name: debit less credit} of an entry."""
    db.expire_all()
    out = {}
    for ln in db.query(TransactionLine).filter(
        TransactionLine.transaction_id == txn_id
    ):
        name = db.get(Account, ln.account_id).name
        out[name] = out.get(name, D(0)) + D(str(ln.debit)) - D(str(ln.credit))
    return out


def _books_agree(db):
    db.expire_all()
    rows = books_check(db)["rows"]
    assert [(r["name"], r["sentence"]) for r in rows if r["ok"] is False] == []


@pytest.fixture
def net(client, seed_accounts, waiting):
    """Both payments deposited, less a $12 fee to the default account."""
    out = _ok(
        _deposit(
            client, seed_accounts, line_ids=waiting, total="388.00", fee={"amount": 12}
        )
    )
    return out["transaction_id"]


def test_the_bank_gets_the_net_and_the_fee_is_an_expense(
    client, db_session, seed_accounts, net
):
    assert _posted(db_session, net) == {
        "Checking": D("388.00"),
        "Undeposited Funds": D("-400.00"),
        "Merchant Account Fees": D("12.00"),
    }
    d = _ok(client.get(f"/api/deposits/{net}"))
    assert D(str(d["amount"])) == D("388.00") and d["payments_total"] == 400.0
    assert (d["fee"]["amount"], d["fee"]["account_name"]) == (
        12.0,
        "Merchant Account Fees",
    )
    # the fee is no line of money that came in
    assert d["other_lines"] == [] and d["other_items"] == 0
    listed = _ok(client.get("/api/deposits"))[0]
    assert D(str(listed["amount"])) == D("388.00") and listed["other_items"] == 0
    assert listed["account_name"] == "Checking"
    assert _ok(client.get("/api/deposits/pending")) == []
    _books_agree(db_session)


def test_the_register_shows_the_one_net_line(client, seed_accounts, net):
    reg = _ok(
        client.get(f"/api/banking/check-register?account_id={seed_accounts['1000'].id}")
    )
    rows = [e for e in reg["entries"] if e["source_type"] == "deposit"]
    assert [(e["amount"], e["source_link"]) for e in rows] == [
        (388.0, f"/#/deposits/{net}")
    ]


@pytest.mark.parametrize("basis", ["accrual", "cash"])
def test_the_fee_is_an_expense_on_the_deposits_date(client, net, basis):
    def fees(start, end):
        data = _ok(
            client.get(
                "/api/reports/profit-loss"
                f"?start_date={start}&end_date={end}&basis={basis}"
            )
        )
        return [
            e["amount"]
            for e in data["expenses"]
            if e["account_name"] == "Merchant Account Fees"
        ]

    assert [D(str(a)) for a in fees(DAY, DAY)] == [D("12")]
    assert fees("2026-09-01", "2026-09-11") == []


def test_a_chosen_account_memo_class_and_the_other_lines(
    client, db_session, seed_accounts, waiting
):
    cls = _ok(client.post("/api/classes", json={"name": "Counter"}))
    out = _ok(
        _deposit(
            client,
            seed_accounts,
            line_ids=waiting,
            other_lines=[{"account_id": seed_accounts["4900"].id, "amount": "50"}],
            fee={
                "amount": "10.00",
                "account_id": seed_accounts["6400"].id,
                "memo": "September batch",
                "class_id": cls["id"],
            },
        )
    )
    assert out["amount"] == 440.0
    line = (
        db_session.query(TransactionLine)
        .filter_by(
            transaction_id=out["transaction_id"], account_id=seed_accounts["6400"].id
        )
        .one()
    )
    assert (D(str(line.debit)), line.description, line.class_id) == (
        D("10.00"),
        "September batch",
        cls["id"],
    )
    d = _ok(client.get(f"/api/deposits/{out['transaction_id']}"))
    assert [o["amount"] for o in d["other_lines"]] == [50.0]
    assert (d["fee"]["memo"], d["fee"]["class_name"]) == ("September batch", "Counter")
    # the default account is made only when a fee needs it
    assert (
        db_session.query(Account).filter_by(name="Merchant Account Fees").count() == 0
    )


def test_a_typed_amount_is_what_reached_the_bank(
    client, db_session, seed_accounts, waiting
):
    out = _ok(_deposit(client, seed_accounts, total="97.00", fee={"amount": "3"}))
    assert _posted(db_session, out["transaction_id"]) == {
        "Checking": D("97.00"),
        "Undeposited Funds": D("-100.00"),
        "Merchant Account Fees": D("3.00"),
    }
    r = _deposit(client, seed_accounts, total="299.00", fee={"amount": "3"})
    assert r.status_code == 400
    assert "asked to deposit $302.00, the fee included" in r.json()["detail"]


@pytest.mark.parametrize(
    "fee, words",
    [
        ({"amount": "400.00"}, "nothing would reach the bank"),
        ({"amount": "401.00"}, "The $401.00 fee is as much as or more than"),
        ({"amount": "0"}, "enter what the processor kept"),
        ({"amount": "-5"}, "enter what the processor kept"),
        ({"amount": "5", "account": "1010"}, "Savings is not an expense account"),
        ({"amount": "5", "account_id": 999999}, "not in the chart of accounts"),
    ],
)
def test_a_fee_that_cannot_be_is_refused_in_a_sentence(
    client, db_session, seed_accounts, waiting, fee, words
):
    if "account" in fee:
        fee = {"amount": fee["amount"], "account_id": seed_accounts[fee["account"]].id}
    r = _deposit(client, seed_accounts, line_ids=waiting, fee=fee)
    assert r.status_code == 400, r.text
    assert words in r.json()["detail"]
    assert r.json()["detail"].endswith("Nothing was saved.")
    db_session.expire_all()
    assert db_session.query(Transaction).filter_by(source_type="deposit").count() == 0
    assert db_session.query(DepositOtherLine).count() == 0
    assert len(_ok(client.get("/api/deposits/pending"))) == 2


def test_a_fee_finer_than_a_cent_or_a_wrong_total_is_refused(
    client, seed_accounts, waiting
):
    r = _deposit(client, seed_accounts, line_ids=waiting, fee={"amount": "5.005"})
    assert r.status_code == 422 and "whole cents" in r.text
    r = _deposit(
        client, seed_accounts, line_ids=waiting, total="400.00", fee={"amount": "12"}
    )
    assert r.status_code == 400
    assert r.json()["detail"] == (
        "The payments ticked less the $12.00 fee come to $388.00, not $400.00. "
        "Reload Make Deposits and try again."
    )


# --- edit and void -------------------------------------------------------------


def test_an_edit_changes_keeps_and_takes_off_the_fee(
    client, db_session, seed_accounts, net
):
    def put(**body):
        d = _ok(client.put(f"/api/deposits/{net}", json=body))
        return D(str(d["amount"])), d["fee"] and d["fee"]["amount"]

    assert put(reference="BATCH-2") == (D("388.00"), 12.0)  # left out, kept
    assert put(fee={"amount": "15.50"}) == (D("384.50"), 15.5)
    assert put(
        other_lines=[{"account_id": seed_accounts["4900"].id, "amount": "20"}]
    ) == (D("404.50"), 15.5)
    r = client.put(f"/api/deposits/{net}", json={"fee": {"amount": "420.00"}})
    assert r.status_code == 400 and "nothing would reach the bank" in r.text
    assert put(fee=None, other_lines=[]) == (D("400.00"), None)
    assert _posted(db_session, net) == {
        "Checking": D("400.00"),
        "Undeposited Funds": D("-400.00"),
    }
    # and one put on a deposit that had none
    assert put(fee={"amount": "1.00"}) == (D("399.00"), 1.0)
    _books_agree(db_session)


def test_an_edit_keeps_a_fee_account_made_inactive_since(
    client, db_session, seed_accounts, net
):
    fee_id = _ok(client.get(f"/api/deposits/{net}"))["fee"]["account_id"]
    db_session.get(Account, fee_id).is_active = False
    db_session.commit()
    keep = {"amount": "13", "account_id": fee_id}
    assert (
        _ok(client.put(f"/api/deposits/{net}", json={"fee": keep}))["fee"]["amount"]
        == 13.0
    )


def test_a_void_takes_the_fee_back_with_the_deposit(
    client, db_session, seed_accounts, net
):
    r = _ok(client.post(f"/api/deposits/{net}/void"))
    assert r["voided"] and D(str(r["amount"])) == D("388.00")
    db_session.expire_all()
    for name in ("Checking", "Merchant Account Fees"):
        acct = db_session.query(Account).filter_by(name=name).one()
        assert D(str(acct.balance)) == 0, name
    assert len(_ok(client.get("/api/deposits/pending"))) == 2
    assert _ok(client.get(f"/api/deposits/{net}"))["fee"]["amount"] == 12.0
    _books_agree(db_session)


def test_a_closed_period_takes_no_fee(client, seed_accounts, waiting):
    _ok(client.put("/api/settings", json={"closing_date": "2026-09-30"}))
    r = _deposit(client, seed_accounts, line_ids=waiting, fee={"amount": "5"})
    assert r.status_code in (400, 403) and "clos" in r.text.lower()


def test_activity_says_the_fee_once(client, net):
    _ok(client.put(f"/api/deposits/{net}", json={"fee": {"amount": "15.00"}}))
    events = _ok(client.get(f"/api/activity?type=deposit&id={net}"))["events"]
    # the fee's row alone, not its ledger line again
    assert events[0]["details"] == [
        "Line Merchant Account Fees, -$15.00: Amount -$12.00 → -$15.00",
        "Total $388.00 → $385.00",
    ]
    assert events[-1]["details"] == [
        "Line: Deposit to Checking, debit $388.00",
        "Line: Merchant Account Fees, -$12.00",
    ]


# --- the slip ------------------------------------------------------------------


@pytest.mark.parametrize("name", sorted(CASES))
def test_a_slip_with_no_fee_prints_exactly_as_before(name):
    """The fixtures were rendered by the code before #1689 (the product's
    name in the footer aside, which carries the edition's year)."""
    deposit, settings = CASES[name]
    before = (FIXTURES / f"{name}.html").read_text(encoding="utf-8")
    for d in (deposit, {**deposit, "fee": None}):
        now = pdf_service.render_deposit_html(d, settings)
        footer = f"Generated by {EDITION_NAME}"
        assert now.replace(footer, "Generated by SlowBooks Pro") == before


def test_the_slip_shows_the_fee_and_the_net_total(client, net, monkeypatch):
    monkeypatch.setattr(pdf_service, "render_pdf", lambda html, **kw: html.encode())
    for path in ("pdf", "print-preview"):
        html = client.get(f"/api/deposits/{net}/{path}").text
        summary = html[html.index('<div class="summary">') :]
        places = [
            summary.index(text)
            for text in (
                "Payments",
                "$400.00",
                "Less processing fee",
                "-$12.00",
                "Total deposit",
                "$388.00",
            )
        ]
        assert places == sorted(places)


def test_a_deposit_with_a_fee_never_prints_on_the_banks_slip():
    """The bank's slip has no place for a fee, so its figures would not add
    up to its total: the plain slip prints instead, whatever the stock."""
    deposit, _ = CASES["payments"]
    fee = {"amount": 12.0, "account_name": "Merchant Account Fees"}
    html = pdf_service.render_deposit_html(
        {**deposit, "amount": 413.0, "fee": fee}, PREPRINTED
    )
    assert "slip-field" not in html and "Less processing fee" in html


# --- the exports ---------------------------------------------------------------


def test_the_exports_add_up_to_what_reached_the_bank(client, db_session, net):
    import csv
    import io

    from app.services import csv_export, iif_export

    rows = list(csv.DictReader(io.StringIO(csv_export.export_deposits(db_session))))
    assert {r["Bank Account"] for r in rows} == {"Checking"}
    assert sorted(D(r["Amount"]) for r in rows) == [D("-12.00"), D("400.00")]
    block = [
        ln.split("\t")
        for ln in iif_export.export_deposits(db_session).splitlines()
        if ln.startswith(("TRNS\t", "SPL\t"))
    ]
    assert len(block) == 3 and "Checking" in block[0]
    flat = [cell for row in block for cell in row]
    assert "388.00" in flat and "-400.00" in flat and "12.00" in flat


def test_an_iif_deposit_with_a_fee_comes_in_whole(client, db_session, net):
    from app.services import iif_export
    from app.services.iif_import import import_all

    text = iif_export.export_deposits(db_session).replace("BATCH-1", "BATCH-9")
    result = import_all(db_session, text)
    db_session.commit()
    made = db_session.query(Transaction).filter_by(reference="BATCH-9").all()
    assert len(made) == 1, result
    assert _posted(db_session, made[0].id) == _posted(db_session, net)
