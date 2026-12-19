"""A journal entry's view names each line's account by its path (#1502).

The journal form's account list names a sub-account by its path, "Rental
One: Insurance" (#1480), but the entry's view named it by its leaf,
"Insurance", so a chart with "Insurance" under several parents read alike
there. Each line carries `account_path` now, the same "Parent: Child" the
form's list shows, beside the plain `account_name`; the view reads it."""

from decimal import Decimal

from app.models.accounts import Account, AccountType


def _sub_account(db, parent_name, name):
    parent = Account(
        name=parent_name, account_type=AccountType.EXPENSE, balance=Decimal("0")
    )
    db.add(parent)
    db.flush()
    child = Account(
        name=name,
        account_type=AccountType.EXPENSE,
        parent_id=parent.id,
        balance=Decimal("0"),
    )
    db.add(child)
    db.commit()
    return parent, child


def _post(client, debit_id, credit_id):
    r = client.post(
        "/api/journal",
        json={
            "date": "2026-09-02",
            "description": "Insure the rental",
            "lines": [
                {"account_id": debit_id, "debit": 120, "credit": 0},
                {"account_id": credit_id, "debit": 0, "credit": 120},
            ],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_the_entry_names_a_sub_account_by_its_path(client, db_session, seed_accounts):
    _parent, child = _sub_account(db_session, "Rental One", "Insurance")
    other = seed_accounts["2500"]
    entry_id = _post(client, child.id, other.id)

    e = client.get(f"/api/journal/{entry_id}").json()
    by_acct = {ln["account_id"]: ln for ln in e["lines"]}
    line = by_acct[child.id]
    assert line["account_path"] == "Rental One: Insurance"
    assert line["account_name"] == "Insurance"  # the leaf stays as it was
    # a top-level account's path is its name
    assert by_acct[other.id]["account_path"] == other.name

    # the Journal Entries list names it the same way
    listed = next(
        x
        for x in client.get("/api/journal", params={"start_date": "1900-01-01"}).json()[
            "entries"
        ]
        if x["id"] == entry_id
    )
    assert "Rental One: Insurance" in {ln["account_path"] for ln in listed["lines"]}


def test_an_account_made_inactive_later_still_reads_by_its_path(
    client, db_session, seed_accounts
):
    _parent, child = _sub_account(db_session, "Old Rentals", "Insurance")
    entry_id = _post(client, child.id, seed_accounts["2500"].id)
    child.is_active = False
    db_session.commit()

    e = client.get(f"/api/journal/{entry_id}").json()
    line = next(ln for ln in e["lines"] if ln["account_id"] == child.id)
    assert line["account_path"] == "Old Rentals: Insurance"
