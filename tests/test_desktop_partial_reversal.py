"""A partial application must have a unique financial effect on its target."""

import sqlite3
from pathlib import Path
import sys

import pytest

sys.path.insert(
    0, str(Path(__file__).resolve().parents[1] / "tools" / "desktop_settlements")
)
from desktop_cash_witness import partial_rows
from install_reversal_evidence import cents


@pytest.mark.parametrize("other_account,accepted", [(3, True), (4, False)])
def test_exact_cents_require_unambiguous_reporting_dimensions(other_account, accepted):
    pytest.importorskip("z3")
    with sqlite3.connect(":memory:") as db:
        db.executescript("""
            create table accounts(id,account_number);
            insert into accounts values (2,'1100');
            create table transaction_lines(transaction_id,basis,debit,credit,account_id,class_id,job_id,customer_id);
            insert into transaction_lines values (1,'accrual',1,0,1,null,null,null),(1,'accrual',0,1,2,null,null,null);
            create table desktop_reversal_cash(line_id);
        """)
        issued, applied = "2020-01-01", "2020-02-01"
        cash = {
            "p": [(issued, 1, 1, 100), (issued, 2, 1, -100), (applied, 3, 1, 100)],
            "i": [(applied, 4, 2, -100), (applied, 5, 2, -100)],
        }
        keys = {
            i: (net, account, None, None, None)
            for i, net, account in [
                (1, 100, 1),
                (2, -100, 2),
                (3, 100, 2),
                (4, -100, 3),
                (5, -100, other_account),
            ]
        }
        rows = partial_rows(
            db,
            "p",
            issued,
            1,
            [("i", "Invoice", 100, 0)],
            {"i": {applied}},
            cash,
            keys,
            "AR",
            -1,
            cents,
        )
        assert bool(rows) is accepted
        if accepted:
            assert len(rows) == 4
            assert sum(r[3] for r in rows) == 0
