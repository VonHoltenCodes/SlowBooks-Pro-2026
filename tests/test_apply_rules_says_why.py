"""A run of the bank rules that changes nothing says why.

"No categories changed" used to be the whole answer whether no line
matched a rule, the lines the rules match already had their category, their
category had been picked by hand (which a rule never replaces), or the rule
they follow names no category. The answer now carries the counts and the
message gives the reason.
"""

import shutil
import subprocess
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
def feed(client, seed_accounts):
    return _ok(
        client.post(
            "/api/banking/accounts",
            json={"name": "Checking", "account_id": seed_accounts["1000"].id},
        )
    )


def _import(db, feed, *payees):
    import_transactions(
        db,
        feed["id"],
        [
            {
                "fitid": f"W{next(_fitid)}",
                "date": date(2026, 11, 20),
                "amount": Decimal("-10.00"),
                "payee": p,
                "memo": p,
            }
            for p in payees
        ],
    )
    db.expire_all()


def _rule(client, pattern, account_id=None, **fields):
    body = {"name": pattern.title(), "pattern": pattern, **fields}
    if account_id is not None:
        body["account_id"] = account_id
    return _ok(client.post("/api/bank-rules", json=body))


def _apply(client, feed=None):
    url = "/api/bank-rules/apply"
    if feed is not None:
        url += f"?bank_account_id={feed['id']}"
    return _ok(client.post(url))


def _found(out):
    return {
        k: out[k]
        for k in (
            "matched",
            "active_rules",
            "rules_matched",
            "already_set",
            "kept_by_hand",
            "without_category",
        )
    }


def test_no_rule_and_no_match(client, db_session, seed_accounts, feed):
    _import(db_session, feed, "HARBOR A", "HARBOR B")
    assert _found(_apply(client, feed)) == {
        "matched": 0,
        "active_rules": 0,
        "rules_matched": 0,
        "already_set": 0,
        "kept_by_hand": 0,
        "without_category": 0,
    }
    _rule(client, "ORCHARD", seed_accounts["6600"].id)
    out = _found(_apply(client, feed))
    assert (out["active_rules"], out["rules_matched"], out["matched"]) == (1, 0, 0)


def test_a_second_run_says_the_lines_already_have_the_category(
    client, db_session, seed_accounts, feed
):
    _import(db_session, feed, "HARBOR A", "HARBOR B", "ORCHARD")
    _rule(client, "HARBOR", seed_accounts["6600"].id)
    first = _found(_apply(client, feed))
    assert (first["matched"], first["rules_matched"], first["already_set"]) == (2, 2, 0)
    again = _found(_apply(client, feed))
    assert again == {
        "matched": 0,
        "active_rules": 1,
        "rules_matched": 2,
        "already_set": 2,
        "kept_by_hand": 0,
        "without_category": 0,
    }


def test_a_category_picked_by_hand_is_kept_and_counted(
    client, db_session, seed_accounts, feed
):
    _import(db_session, feed, "HARBOR A", "HARBOR B")
    by_hand = seed_accounts["6000"].id
    for line in db_session.query(BankTransaction).filter_by(bank_account_id=feed["id"]):
        _ok(
            client.patch(
                f"/api/banking/transactions/{line.id}",
                json={"category_account_id": by_hand},
            )
        )
    _rule(client, "HARBOR", seed_accounts["6600"].id)
    out = _found(_apply(client, feed))
    assert out == {
        "matched": 0,
        "active_rules": 1,
        "rules_matched": 2,
        "already_set": 0,
        "kept_by_hand": 2,
        "without_category": 0,
    }
    db_session.expire_all()
    kept = {
        (bt.category_account_id, bt.category_rule_id)
        for bt in db_session.query(BankTransaction).filter_by(
            bank_account_id=feed["id"]
        )
    }
    assert kept == {(by_hand, None)}


def test_a_rule_that_names_no_category_is_counted(
    client, db_session, seed_accounts, feed
):
    _import(db_session, feed, "HARBOR A")
    _rule(client, "HARBOR", memo="Harbor fuel")
    out = _found(_apply(client, feed))
    assert out == {
        "matched": 0,
        "active_rules": 1,
        "rules_matched": 1,
        "already_set": 0,
        "kept_by_hand": 0,
        "without_category": 1,
    }


def test_the_counts_stay_with_the_account_the_run_was_on(
    client, db_session, seed_accounts, feed
):
    other = _ok(
        client.post(
            "/api/banking/accounts",
            json={"name": "Visa", "account_id": seed_accounts["2100"].id},
        )
    )
    _import(db_session, feed, "HARBOR A")
    _import(db_session, other, "HARBOR B", "HARBOR C")
    _rule(client, "HARBOR", seed_accounts["6600"].id)
    assert _found(_apply(client, feed))["rules_matched"] == 1
    assert _found(_apply(client))["rules_matched"] == 3


def test_the_message_says_why_nothing_changed():
    """BankRulesPage.applyMessage and whyUnchanged, run as written."""
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    js = (ROOT / "app/static/js/bank_rules.js").read_text(encoding="utf-8")
    start = js.index("    lineCount(n)")
    end = js.index("\n    },\n", js.index("    applyMessage(")) + len("\n    },\n")
    script = "const BankRulesPage = {\n" + js[start:end] + "};\n" + """
const say = (r, w) => console.log(BankRulesPage.applyMessage(r, w));
const none = {matched: 0, accounts: [], already_set: 0, kept_by_hand: 0, without_category: 0};
say({...none, active_rules: 0, rules_matched: 0}, 'Checking');
say({...none, active_rules: 2, rules_matched: 0}, 'Checking');
say({...none, active_rules: 1, rules_matched: 3, kept_by_hand: 3}, 'Checking');
say({...none, active_rules: 1, rules_matched: 1, without_category: 1});
say({...none, active_rules: 3, rules_matched: 6, already_set: 3, kept_by_hand: 2, without_category: 1});
say({matched: 0, accounts: []}, 'Checking');
say({matched: 2, accounts: [{name: 'Checking', changed: 2}], active_rules: 1, rules_matched: 5, kept_by_hand: 3});
"""
    # node writes UTF-8, and the message holds a curly apostrophe
    out = subprocess.run(
        [node, "-e", script],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=True,
    ).stdout.splitlines()
    assert out == [
        "No categories changed in Checking's To Review. No rule is active.",
        "No categories changed in Checking's To Review. No line there matches an active rule.",
        "No categories changed in Checking's To Review. The rules match 3 lines: "
        "3 keep a category picked by hand.",
        "No categories changed in To Review. The rules match 1 line: "
        "1 follows a rule that sets no category.",
        "No categories changed in To Review. The rules match 6 lines: "
        "3 already have their rule\u2019s category, 2 keep a category picked by hand, "
        "1 follows a rule that sets no category.",
        "No categories changed in Checking's To Review.",
        "Categories changed on 2 lines in Checking.",
    ]
