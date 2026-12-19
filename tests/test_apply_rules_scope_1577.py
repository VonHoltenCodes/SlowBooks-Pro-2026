"""Where a run of the bank rules reaches (discussion #1577).

Bank Rules → Apply Rules Now runs on every bank and card account's To
Review and says how many lines changed in each. An account's To Review has
its own Apply rules, which runs on that account only, and saving a rule
from Rule… on a statement line runs the rules on that line's account
only. Rules themselves name no account."""

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.banking import BankTransaction
from app.services.ofx_import import import_transactions

ROOT = Path(__file__).resolve().parent.parent

_fitid = iter(range(1, 10_000))


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


@pytest.fixture
def feeds(client, seed_accounts):
    def feed(number, name):
        return _ok(
            client.post(
                "/api/banking/accounts",
                json={"name": name, "account_id": seed_accounts[number].id},
            )
        )

    return {"checking": feed("1000", "Checking"), "visa": feed("2100", "Visa")}


def _import(db, feed, *payees):
    import_transactions(
        db,
        feed["id"],
        [
            {
                "fitid": f"S{next(_fitid)}",
                "date": date(2026, 11, 20),
                "amount": Decimal("-10.00"),
                "payee": p,
                "memo": p,
            }
            for p in payees
        ],
    )
    db.expire_all()


def _waiting(db, feed):
    db.expire_all()
    return {
        bt.payee: bt.category_account_id
        for bt in db.query(BankTransaction).filter(
            BankTransaction.bank_account_id == feed["id"]
        )
    }


@pytest.fixture
def lines(db_session, feeds):
    """Lines in both accounts with no rule yet, so no category."""
    _import(db_session, feeds["checking"], "HARBOR A", "HARBOR B", "HARBOR C")
    _import(db_session, feeds["visa"], "HARBOR D", "HARBOR E")
    return feeds


def _rule(client, seed_accounts):
    return _ok(
        client.post(
            "/api/bank-rules",
            json={
                "name": "Harbor",
                "pattern": "HARBOR",
                "account_id": seed_accounts["6600"].id,
            },
        )
    )


def test_apply_rules_now_runs_on_every_account_and_counts_each(
    client, db_session, seed_accounts, lines
):
    _rule(client, seed_accounts)
    out = _ok(client.post("/api/bank-rules/apply"))
    assert out["matched"] == 5
    assert out["total_unmatched"] == 5
    assert out["accounts"] == [
        {"bank_account_id": lines["checking"]["id"], "name": "Checking", "changed": 3},
        # each by its account's name in the chart, as Banking and that
        # account's To Review show it, not the feed's own name ("Visa")
        {"bank_account_id": lines["visa"]["id"], "name": "Credit Card", "changed": 2},
    ]
    # nothing more to change: said plainly, with no accounts
    again = _ok(client.post("/api/bank-rules/apply"))
    assert (again["matched"], again["accounts"]) == (0, [])


def test_an_accounts_apply_runs_on_that_account_only(
    client, db_session, seed_accounts, lines
):
    repairs = seed_accounts["6600"].id
    _rule(client, seed_accounts)
    out = _ok(
        client.post(f"/api/bank-rules/apply?bank_account_id={lines['visa']['id']}")
    )
    assert out["matched"] == 2
    assert out["total_unmatched"] == 2  # the lines waiting in that account
    assert out["accounts"] == [
        {"bank_account_id": lines["visa"]["id"], "name": "Credit Card", "changed": 2}
    ]
    assert set(_waiting(db_session, lines["visa"]).values()) == {repairs}
    # the checking account's lines are out of its reach
    assert set(_waiting(db_session, lines["checking"]).values()) == {None}


def test_an_accounts_apply_keeps_a_hand_pick(client, db_session, seed_accounts, lines):
    supplies = seed_accounts["6400"].id
    line = (
        db_session.query(BankTransaction)
        .filter(BankTransaction.payee == "HARBOR D")
        .one()
    )
    _ok(
        client.patch(
            f"/api/banking/transactions/{line.id}",
            json={"category_account_id": supplies},
        )
    )
    _rule(client, seed_accounts)
    out = _ok(
        client.post(f"/api/bank-rules/apply?bank_account_id={lines['visa']['id']}")
    )
    assert out["matched"] == 1
    assert _waiting(db_session, lines["visa"])["HARBOR D"] == supplies


def test_an_accounts_apply_and_apply_rules_now_name_it_alike(
    client, db_session, seed_accounts, lines
):
    """Apply rules on an account's To Review names the account by its To
    Review heading, the chart account (BankingPage._ctx.accountName); Apply
    Rules Now names it by what the server answers, the same name."""
    _rule(client, seed_accounts)
    one = _ok(
        client.post(f"/api/bank-rules/apply?bank_account_id={lines['visa']['id']}")
    )
    assert [a["name"] for a in one["accounts"]] == [seed_accounts["2100"].name]
    js = _js("banking.js")
    assert "accountName: reg.account_name" in js
    body = js[js.index("async applyRules(") :]
    assert "BankingPage._ctx.accountName" in body[: body.index("\n    },\n")]


def test_an_unknown_account_is_refused(client, lines):
    r = client.post("/api/bank-rules/apply?bank_account_id=999999")
    assert r.status_code == 404
    assert r.json()["detail"] == "Bank account not found"


def _js(name):
    return (ROOT / "app" / "static" / "js" / name).read_text(encoding="utf-8")


def test_rule_from_a_line_runs_on_that_lines_account():
    js = _js("banking.js")
    start = js.index("async ruleFromLine(")
    body = js[start : js.index("async _keepNewVendor(", start)]
    assert "?bank_account_id=${feed}" in body
    assert "const feed = line.bank_account_id;" in body
    assert "API.post('/bank-rules/apply')" not in body


def test_the_review_list_has_its_own_apply_rules_for_writers_only():
    js = _js("banking.js")
    assert 'data-write onclick="BankingPage.applyRules(${feedId}, ${accountId})"' in js
    assert "/bank-rules/apply?bank_account_id=${feedId}" in js
    # a read-only or accountant sign-in is not offered it
    assert "'BankingPage.applyRules'" in _js("app.js")


def test_the_message_names_each_account():
    """BankRulesPage.applyMessage, run as written."""
    import shutil
    import subprocess

    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    js = _js("bank_rules.js")
    start = js.index("    lineCount(n)")
    end = js.index("\n    },\n", js.index("    applyMessage(")) + len("\n    },\n")
    script = "const BankRulesPage = {\n" + js[start:end] + "};\n" + """
const say = (r, w) => console.log(BankRulesPage.applyMessage(r, w));
say({matched: 7, accounts: [{name: 'Checking', changed: 4}, {name: 'Visa', changed: 3}]});
say({matched: 1, accounts: [{name: 'Visa', changed: 1}]});
say({matched: 0, accounts: []});
say({matched: 3, accounts: [{name: 'Visa', changed: 3}]}, 'Visa');
say({matched: 0, accounts: []}, 'Visa');
"""
    out = subprocess.run(
        [node, "-e", script], capture_output=True, text=True, check=True
    ).stdout.splitlines()
    assert out == [
        "Categories changed on 7 lines: 4 in Checking, 3 in Visa.",
        "Categories changed on 1 line in Visa.",
        "No categories changed in To Review.",
        "Categories changed on 3 lines in Visa.",
        "No categories changed in Visa's To Review.",
    ]
