"""Books Check notes an account the app posts to that an older version split
in two (#1432, the follow-up to PR #1434).

Before #1434, renaming one of the accounts the app posts to on its own made
the next posting create a second account under the old name, and the app
has posted there since. #1434 stops that happening again; a company it
already happened to still has two accounts holding one thing. Books Check
says so, naming both, and what can be done with what the app has. Nothing is
merged, moved, re-posted or blocked.

The evidence is the app's own postings for the role (system_accounts.
EVIDENCE: the source types its posting code stamps, on the role's side) on
an account that looks like the one the app made for the role and is not the
role's account. A name alone is never evidence. A company that was never
split must never see the row.
"""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import update

from app.models.accounts import Account, AccountType
from app.models.invoices import Invoice
from app.models.settings import Settings
from app.models.transactions import BASIS_CASH, Transaction, TransactionLine
from app.services import dashboard_widgets, system_accounts
from app.services.cash_basis import default_basis_for
from app.services.books_check import books_check
from app.services.system_accounts import (
    EVIDENCE,
    NOT_DETECTED,
    SETTING_PREFIX,
    findings,
    roles,
)
from tests.test_reads_never_seed import (
    _changed,
    _counts,
    _read,
    _reader,
    _statements_written,
)

ROOT = Path(__file__).resolve().parents[1]
ON = date(2026, 11, 2)
KEY = "system_accounts"


def _ok(r, codes=(200, 201)):
    assert r.status_code in codes, r.text
    return r.json()


def _rows(db):
    db.expire_all()
    return {r["key"]: r for r in books_check(db, ON)["rows"]}


def _entry(db, source_type, lines, cash=False):
    """An entry written as the posting code writes it: `lines` are
    (account id, debit, credit); `cash` makes them cash-basis lines that
    recognize no document (a payment's unapplied remainder), as a closed
    period keeps them on file (#1843)."""
    txn = Transaction(
        date=ON,
        description="posted",
        source_type=source_type,
        cash_lines_filed=ON if cash else None,
    )
    db.add(txn)
    db.flush()
    for account_id, debit, credit in lines:
        db.add(
            TransactionLine(
                transaction_id=txn.id,
                account_id=account_id,
                debit=Decimal(debit),
                credit=Decimal(credit),
                basis=BASIS_CASH if cash else default_basis_for(source_type),
            )
        )
    db.commit()
    return txn


def _post_for(db, role, account_id, other_id, amount="100.00"):
    """The app's own posting for `role` on `account_id`, against
    `other_id`: its source type, on the role's side."""
    ev = EVIDENCE[role]
    if ev.side == "credit":
        lines = [(other_id, amount, "0"), (account_id, "0", amount)]
    else:
        lines = [(account_id, amount, "0"), (other_id, "0", amount)]
    return _entry(db, ev.sources[0], lines, cash=ev.cash_unlinked)


def _old_split(db, role, other_id, number=True):
    """A split as an older version left it: the account it made for the
    role (its suggested number, made by the software) carrying the role's
    postings, renamed with no hook to record it (the UPDATE goes straight to
    the table), then a second account made under the original name, with
    no number since the first holds it, and posted to since. No record."""
    spec = roles()[role]
    # the seeded 6960 Bad Debt Expense is the one the app found and used
    older = db.query(Account).filter_by(name=spec.name).first()
    if older is None or not number:
        older = Account(
            name=spec.name,
            account_number=spec.number if number else None,
            account_type=spec.account_type,
            detail_type=spec.detail_type,
            is_system=True,
            balance=Decimal("0"),
        )
        if not number and db.query(Account).filter_by(name=spec.name).count():
            db.query(Account).filter_by(name=spec.name).update(
                {"name": f"{spec.name} (seeded)"}
            )
        db.add(older)
        db.commit()
    _post_for(db, role, older.id, other_id, "250.00")
    db.execute(
        update(Account.__table__)
        .where(Account.__table__.c.id == older.id)
        .values(name=f"{spec.name} (old)")
    )
    db.query(Settings).filter(Settings.key == SETTING_PREFIX + role).delete()
    db.commit()
    current = Account(
        name=spec.name,
        account_type=spec.account_type,
        detail_type=spec.detail_type,
        is_system=True,
        balance=Decimal("0"),
    )
    db.add(current)
    db.commit()
    _post_for(db, role, current.id, other_id, "40.00")
    db.expire_all()
    return db.get(Account, older.id), db.get(Account, current.id)


def _label(acct):
    return f"{acct.account_number} {acct.name}" if acct.account_number else acct.name


def _post_every_role_to_its_own_account(db, other_id):
    """Every detected role posted to as the app posts today: to the role's
    own account, made or adopted by `ensure`."""
    for role in EVIDENCE:
        acct = system_accounts.ensure(db, role)
        db.commit()
        _post_for(db, role, acct.id, other_id)


# ── the table beside the registry ─────────────────────────────────────────


def test_every_role_is_detected_or_says_why_not():
    assert set(EVIDENCE) | set(NOT_DETECTED) == set(roles())
    assert not set(EVIDENCE) & set(NOT_DETECTED)
    for role, why in NOT_DETECTED.items():
        assert len(why) > 20, role
    for role, ev in EVIDENCE.items():
        assert ev.words and ev.sources, role
        assert ev.side in ("debit", "credit", None), role
        # every detected role is the software's own account
        assert roles()[role].is_system, role


def test_every_evidence_source_is_one_the_posting_code_stamps():
    """The table names source types the app writes, not ones it might: each
    is a literal in the posting code (or wip_posting's SOURCE_ENTRY)."""
    code = "\n".join(
        p.read_text(encoding="utf-8")
        for p in (ROOT / "app").rglob("*.py")
        if p.name != "system_accounts.py"
    )
    for role, ev in EVIDENCE.items():
        for source in ev.sources:
            assert re.search(rf"[\"']{source}[\"']", code), (role, source)


# ── never split: no row ───────────────────────────────────────────────────


def test_the_bakery_has_no_row(client, books, db_session):
    # a real write-off: the app posts it to the seeded 6960 Bad Debt Expense
    inv = (
        db_session.query(Invoice)
        .filter(Invoice.balance_due > 0)
        .order_by(Invoice.id)
        .first()
    )
    _ok(client.post(f"/api/invoices/{inv.id}/write-off", json={"date": ON.isoformat()}))
    assert KEY not in _rows(db_session)
    assert findings(db_session, ON) == ([], [])


@pytest.mark.parametrize("company", ["business", "nonprofit", "construction"])
def test_a_seeded_company_posting_every_role_has_no_row(
    client, books, db_session, seed_accounts, company
):
    _ok(client.put("/api/settings", json={"company_type": company}))
    if company == "construction":
        _ok(client.post("/api/construction/setup"))
    if company == "nonprofit":
        _ok(client.post("/api/nonprofit/setup-accounts"))
    _post_every_role_to_its_own_account(db_session, seed_accounts["1000"].id)
    assert KEY not in _rows(db_session)
    assert findings(db_session, ON) == ([], [])


def test_a_chart_that_used_the_numbers_has_no_row(db_session, seed_accounts):
    """Every role made without its number (the chart had used them all) and
    posted to: the unnumbered accounts look alike, and none is a split."""
    for role in EVIDENCE:
        spec = roles()[role]
        if not db_session.query(Account).filter_by(account_number=spec.number).count():
            db_session.add(
                Account(
                    name=f"Imported {spec.number}",
                    account_number=spec.number,
                    account_type=spec.account_type,
                    is_system=False,
                )
            )
    db_session.commit()
    _post_every_role_to_its_own_account(db_session, seed_accounts["1000"].id)
    for role in EVIDENCE:
        if role != system_accounts.nonprofit("6960"):  # seeded, numbered
            assert system_accounts.find(db_session, role).account_number is None
    assert KEY not in _rows(db_session)


def test_renamed_after_the_fix_has_no_row(client, db_session, seed_accounts):
    cash = seed_accounts["1000"].id
    for role in EVIDENCE:
        acct = system_accounts.ensure(db_session, role)
        db_session.commit()
        _post_for(db_session, role, acct.id, cash)
        _ok(client.put(f"/api/accounts/{acct.id}", json={"name": f"{acct.name} 2"}))
        again = system_accounts.ensure(db_session, role)
        db_session.commit()
        assert again.id == acct.id
        _post_for(db_session, role, again.id, cash)
    assert KEY not in _rows(db_session)


def test_a_persons_own_account_under_a_roles_name_has_no_row(
    client, db_session, seed_accounts
):
    cash = seed_accounts["1000"].id
    # made by the person before the app needed it: the app adopts and uses it
    own = _ok(
        client.post(
            "/api/accounts",
            json={"name": "Use Tax Payable", "account_type": "liability"},
        )
    )
    role = system_accounts.construction("2220")
    assert system_accounts.ensure(db_session, role).id == own["id"]
    db_session.commit()
    _post_for(db_session, role, own["id"], cash)
    assert KEY not in _rows(db_session)
    # the role's account renamed since, and a new account of the person's
    # own under the old name, even with a bill's credit on it
    _ok(client.put(f"/api/accounts/{own['id']}", json={"name": "Use Tax Owed"}))
    mine = _ok(
        client.post(
            "/api/accounts",
            json={
                "name": "Use Tax Payable",
                "account_number": "2225",
                "account_type": "liability",
            },
        )
    )
    _post_for(db_session, role, mine["id"], cash)
    _post_for(db_session, system_accounts.construction("2050"), mine["id"], cash)
    assert KEY not in _rows(db_session)
    # an ordinary account the person made carrying any of the sources
    for role, ev in EVIDENCE.items():
        _post_for(db_session, role, mine["id"], cash)
    assert KEY not in _rows(db_session)


def test_ordinary_accounts_carrying_the_sources_are_not_splits(
    db_session, seed_accounts
):
    """The seeded accounts take invoice, bill, credit memo and payment
    lines every day: numbered, and not the roles' numbers, none is named."""
    a = seed_accounts
    _post_every_role_to_its_own_account(db_session, a["1000"].id)
    for role in EVIDENCE:
        spec = roles()[role]
        for acct in a.values():
            if acct.account_type == spec.account_type:
                _post_for(db_session, role, acct.id, a["1000"].id)
    assert KEY not in _rows(db_session)


# ── split by an older version: the row ───────────────────────────────────


@pytest.mark.parametrize("role", list(EVIDENCE))
def test_an_old_split_is_named(db_session, seed_accounts, role):
    older, current = _old_split(db_session, role, seed_accounts["1000"].id)
    assert older.name != current.name and older.id < current.id
    row = _rows(db_session)[KEY]
    assert row["status"] == "difference" and row["ok"] is False
    assert row["difference"] == 250.0
    sentence = row["sentence"]
    assert f"{_label(older)} and {current.name} both hold" in sentence
    assert "renamed in an earlier version" in sentence
    assert "$250.00" in sentence
    assert f"is {current.name} alone" in sentence
    assert "journal entry (Journal Entries)" in sentence
    assert "no step that merges two accounts" in sentence
    # the same once the app has adopted and recorded the second account
    assert system_accounts.ensure(db_session, role).id == current.id
    db_session.commit()
    assert _rows(db_session)[KEY]["sentence"] == sentence
    splits, wrong = findings(db_session, ON)
    assert [(s.role, s.older.id, s.current.id) for s in splits] == [
        (role, older.id, current.id)
    ]
    assert wrong == []


def test_an_old_split_with_no_numbers_is_named_when_only_one_role_fits(
    db_session, seed_accounts
):
    role = system_accounts.nonprofit("4400")
    older, current = _old_split(db_session, role, seed_accounts["1000"].id, False)
    assert older.account_number is None
    assert f"{older.name} and {current.name}" in _rows(db_session)[KEY]["sentence"]


def test_an_unnumbered_account_two_roles_fit_is_left_unnamed(db_session, seed_accounts):
    """2050 and 2220 both take a bill's credit: with no number, the older
    account cannot say which it held, so the row says nothing of it."""
    cash = seed_accounts["1000"].id
    _old_split(db_session, system_accounts.construction("2050"), cash, False)
    # 2220 made after it: the older account could have been either's
    system_accounts.ensure(db_session, system_accounts.construction("2220"))
    db_session.commit()
    assert KEY not in _rows(db_session)


def test_a_real_write_off_split_the_old_way(client, books, db_session):
    """Two real write-offs: the first to the seeded 6960, renamed the way an
    older version allowed (no record, no hook), then the second, which an
    older version sent to a new Bad Debt Expense. Both are named."""
    invoices = (
        db_session.query(Invoice)
        .filter(Invoice.balance_due > 0)
        .order_by(Invoice.id)
        .limit(2)
        .all()
    )
    first, second = invoices[0], invoices[1]
    first_due = Decimal(str(first.balance_due))
    _ok(client.post(f"/api/invoices/{first.id}/write-off", json={"date": "2026-11-01"}))
    seeded = db_session.query(Account).filter_by(account_number="6960").one()
    db_session.execute(
        update(Account.__table__)
        .where(Account.__table__.c.id == seeded.id)
        .values(name="Bad Debts")
    )
    db_session.query(Settings).filter(Settings.key.like(SETTING_PREFIX + "%")).delete(
        synchronize_session=False
    )
    remade = Account(
        name="Bad Debt Expense", account_type=AccountType.EXPENSE, is_system=True
    )
    db_session.add(remade)
    db_session.commit()
    _ok(
        client.post(
            f"/api/invoices/{second.id}/write-off", json={"date": ON.isoformat()}
        )
    )
    row = _rows(db_session)[KEY]
    assert row["sentence"].startswith(
        "6960 Bad Debts and Bad Debt Expense both hold invoice write-offs: "
        "6960 Bad Debts held them until it was renamed in an earlier version, "
        "which then made Bad Debt Expense under the old name and has posted "
        f"there since. 6960 Bad Debts holds ${first_due:,.2f} of them as of "
        f"{ON.isoformat()}. The financial statements show both, but what the "
        "app reads for invoice write-offs is Bad Debt Expense alone. Nothing "
        "has been moved or merged."
    )


# ── the words per company type ────────────────────────────────────────────


def test_the_nonprofit_words(client, db_session, seed_accounts):
    _ok(client.put("/api/settings", json={"company_type": "nonprofit"}))
    _old_split(db_session, system_accounts.nonprofit("6960"), seed_accounts["1000"].id)
    sentence = _rows(db_session)[KEY]["sentence"]
    assert "both hold pledge write-offs" in sentence
    # the chart's names stay as the chart has them
    assert "Bad Debt Expense (old) and Bad Debt Expense" in sentence


def test_the_construction_words(client, db_session, seed_accounts):
    _ok(client.put("/api/settings", json={"company_type": "construction"}))
    _old_split(
        db_session, system_accounts.construction("2050"), seed_accounts["1000"].id
    )
    sentence = _rows(db_session)[KEY]["sentence"]
    assert "the retainage held from subs' bills" in sentence


def test_the_business_words(db_session, seed_accounts):
    _old_split(
        db_session, system_accounts.construction("2050"), seed_accounts["1000"].id
    )
    assert "the retainage held from subcontractors' bills" in (
        _rows(db_session)[KEY]["sentence"]
    )


# ── a role account of the wrong type ──────────────────────────────────────


def _own_expense_use_tax(client):
    return _ok(
        client.post(
            "/api/accounts",
            json={
                "name": "Use Tax Payable",
                "account_number": "6480",
                "account_type": "expense",
            },
        )
    )


def test_a_role_account_of_the_wrong_type_is_noted(client, db_session, seed_accounts):
    own = _own_expense_use_tax(client)
    _ok(client.put("/api/settings", json={"company_type": "construction"}))
    _ok(client.post("/api/construction/setup"))
    # set up, but nothing posted to it yet: nothing to say
    assert KEY not in _rows(db_session)
    role = system_accounts.construction("2220")
    assert system_accounts.find(db_session, role).id == own["id"]
    _post_for(db_session, role, own["id"], seed_accounts["1000"].id)
    row = _rows(db_session)[KEY]
    assert row["sentence"] == (
        "6480 Use Tax Payable is an expense account, but the app posts the use "
        "tax accrued on purchases to it, which belong in a liability account. "
        "Change its Type in the Chart of Accounts (open the account and edit it)."
    )
    # a row about the account's Type has no money in it: no difference
    # figure, "Needs a look" in the window and the files, still counted as a
    # problem, and the summary does not call it a difference (#1456)
    assert row["status"] == "difference" and row["ok"] is False
    assert row["difference"] is None
    db_session.expire_all()
    data = books_check(db_session, ON)
    assert data["differences"] == 1
    assert (
        data["summary"] == "1 check needs a look as of 2026-11-02 — open Books Check."
    )
    csv_text = client.get(f"/api/reports/books-check/csv?as_of={ON.isoformat()}").text
    line = next(ln for ln in csv_text.splitlines() if ln.startswith(row["name"]))
    assert ",Needs a look,,,," in line and "0.00" not in line
    # the place the row names: the type changes there, and the note goes
    _ok(
        client.put(
            f"/api/accounts/{own['id']}",
            json={
                "account_type": "liability",
                "detail_type": "other_current_liability",
            },
        )
    )
    assert KEY not in _rows(db_session)


def test_a_persons_own_account_of_another_type_the_app_never_used_has_no_row(
    client, db_session, seed_accounts
):
    own = _own_expense_use_tax(client)
    # a business company: its own expense posted to by its own documents
    _entry(
        db_session,
        "bill",
        [(own["id"], "20.00", "0"), (seed_accounts["2000"].id, "0", "20.00")],
    )
    assert KEY not in _rows(db_session)


# ── it only reads, and stays cheap ────────────────────────────────────────


def test_books_check_writes_nothing_on_a_split_company(
    client, db_session, db_engine, seed_accounts
):
    _old_split(
        db_session, system_accounts.construction("2220"), seed_accounts["1000"].id
    )
    _own_expense_use_tax(client)
    api = _reader(client)
    api.get("/api/customers")  # a token's first request stamps it used
    r = _read(db_session, db_engine, api, "/api/reports/books-check")
    assert any(row["key"] == KEY for row in r.json()["rows"])
    _read(db_session, db_engine, api, "/api/reports/books-check/csv")
    # and straight through the service: no record of the second account
    before = _counts(db_session)
    with _statements_written(db_engine) as written:
        books_check(db_session, ON)
    assert written == []
    assert _changed(before, _counts(db_session)) == {}
    assert (
        db_session.query(Settings).filter(Settings.key.like("system_account_%")).count()
        == 0
    )


def test_the_books_check_pdf_writes_nothing_on_a_split_company(
    client, db_session, db_engine, seed_accounts
):
    """The printed report on its own: it needs the PDF library's native
    stack, which one CI machine lacks, and the test above must not be
    skipped with it."""
    _old_split(
        db_session, system_accounts.construction("2220"), seed_accounts["1000"].id
    )
    _own_expense_use_tax(client)
    api = _reader(client)
    api.get("/api/customers")  # a token's first request stamps it used
    _read(db_session, db_engine, api, "/api/reports/books-check/pdf")
    assert (
        db_session.query(Settings).filter(Settings.key.like("system_account_%")).count()
        == 0
    )


def test_the_detection_is_five_queries_whatever_the_chart(
    db_session, db_engine, seed_accounts
):
    from sqlalchemy import event

    _post_every_role_to_its_own_account(db_session, seed_accounts["1000"].id)
    for i in range(40):
        db_session.add(
            Account(name=f"Extra {i}", account_type=AccountType.EXPENSE, is_system=True)
        )
    db_session.commit()
    _old_split(
        db_session, system_accounts.construction("2220"), seed_accounts["1000"].id
    )
    seen = []

    def note(_conn, _cursor, statement, *_args):
        seen.append(statement)

    db_session.expire_all()
    event.listen(db_engine, "before_cursor_execute", note)
    try:
        splits, _wrong = findings(db_session, ON)
    finally:
        event.remove(db_engine, "before_cursor_execute", note)
    assert len(splits) == 1
    assert len(seen) == 5, seen


# ── the rest of Books Check ───────────────────────────────────────────────


def test_the_widget_and_the_files_carry_the_note(client, db_session, seed_accounts):
    _old_split(
        db_session, system_accounts.UNAPPLIED_INCOME_ROLE, seed_accounts["1000"].id
    )
    db_session.expire_all()
    w = dashboard_widgets.build(db_session, ["books_check"])["books_check"]
    assert w["differences"] == 1
    data = _ok(client.get(f"/api/reports/books-check?as_of={ON.isoformat()}"))
    row = next(r for r in data["rows"] if r["key"] == KEY)
    assert row["name"] == "Accounts the app posts to on its own"
    # the unapplied accounts hold cash-basis lines: the cash figure is named
    assert "$250.00" in row["sentence"]
    csv_text = client.get(f"/api/reports/books-check/csv?as_of={ON.isoformat()}").text
    assert row["name"] in csv_text


def test_the_summary_names_a_check_that_needs_a_look_apart_from_differences():
    # #1456: `differences` counts every problem row; `looks` those with no
    # money in them, which are not called a difference
    from app.services.books_check import summary_sentence

    today = date(2026, 12, 1)
    s = summary_sentence
    assert s(0, today, today) == "Your books agree with themselves as of today."
    assert s(2, today, today) == "2 differences — open Books Check."
    assert s(1, today, today, looks=1) == "1 check needs a look — open Books Check."
    assert s(2, today, today, looks=2) == "2 checks need a look — open Books Check."
    assert s(3, today, today, looks=1) == (
        "2 differences and 1 check that needs a look — open Books Check."
    )
    assert s(3, ON, today, looks=2) == (
        "1 difference and 2 checks that need a look as of 2026-11-02 — open "
        "Books Check."
    )
