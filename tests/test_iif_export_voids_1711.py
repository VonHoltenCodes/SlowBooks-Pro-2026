"""A voided entry stays out of the IIF export (#1711).

A voided deposit, register entry, card charge or transfer was written like a
live one, and came back in as live. A void is a second entry that reverses
the first, so each export has to look for it.
"""

import pytest

from app.models.transactions import Transaction
from app.services import iif_export

DAY = "2026-04-10"


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def _deposit(client, a, ref):
    _ok(
        client.post(
            "/api/deposits",
            json={
                "deposit_to_account_id": a["1000"].id,
                "date": DAY,
                "total": 50,
                "reference": ref,
                "other_lines": [
                    {"account_id": a["4000"].id, "amount": 50, "memo": "counter"}
                ],
            },
        )
    )


def _bank_entry(client, a, ref):
    _ok(
        client.post(
            "/api/banking/transactions",
            json={
                "account_id": a["1000"].id,
                "category_account_id": a["6400"].id,
                "date": DAY,
                "amount": -50,
                "payee": "Corner Store",
                "check_number": ref,
            },
        )
    )


def _cc_charge(client, a, ref):
    _ok(
        client.post(
            "/api/cc-charges",
            json={
                "date": DAY,
                "payee": "Corner Store",
                "account_id": a["6400"].id,
                "card_account_id": a["2100"].id,
                "amount": "50.00",
                "reference": ref,
            },
        )
    )


def _transfer(client, a, ref):
    _ok(
        client.post(
            "/api/transfers",
            json={
                "date": DAY,
                "from_account_id": a["1000"].id,
                "to_account_id": a["2100"].id,
                "amount": "50.00",
                "reference": ref,
            },
        )
    )


@pytest.mark.parametrize(
    "make, void, export",
    [
        (_deposit, "/api/deposits/{}/void", iif_export.export_deposits),
        (
            _bank_entry,
            "/api/banking/entries/{}/void",
            iif_export.export_register_entries,
        ),
        (_cc_charge, "/api/cc-charges/{}/void", iif_export.export_register_entries),
        (_transfer, "/api/transfers/{}/void", iif_export.export_transfers),
    ],
    ids=["deposit", "bank_entry", "cc_charge", "transfer"],
)
def test_a_voided_entry_is_left_out(
    client, db_session, seed_accounts, make, void, export
):
    make(client, seed_accounts, "KEPT-1")
    make(client, seed_accounts, "VOID-1")
    for text in (export(db_session), iif_export.export_all(db_session)):
        assert "KEPT-1" in text and "VOID-1" in text
    gone = db_session.query(Transaction).filter_by(reference="VOID-1").one()
    _ok(client.post(void.format(gone.id)))
    db_session.expire_all()
    for text in (export(db_session), iif_export.export_all(db_session)):
        assert "KEPT-1" in text and "VOID-1" not in text


def test_the_csv_export_of_deposits_leaves_a_voided_one_out(
    client, db_session, seed_accounts
):
    """The CSV of deposits adds up to what reached the bank, so a voided
    deposit is no line of it (as on the Deposits page and in the IIF)."""
    from app.services import csv_export

    for ref in ("KEPT-1", "VOID-1"):
        _deposit(client, seed_accounts, ref)
    gone = db_session.query(Transaction).filter_by(reference="VOID-1").one()
    _ok(client.post(f"/api/deposits/{gone.id}/void"))
    text = csv_export.export_deposits(db_session)
    assert "KEPT-1" in text
    assert "VOID-1" not in text
    assert len(text.strip().splitlines()) == 2  # the heading and one line
