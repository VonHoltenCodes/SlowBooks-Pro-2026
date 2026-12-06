"""Exercise every evidenced void against an independently disposable SQLite copy."""

from collections import Counter
from decimal import Decimal
import os
from pathlib import Path
import sqlite3
import sys


def main():
    source, database = map(Path, sys.argv[1:3])
    if database.name != "test-voids.sqlite":
        raise ValueError("Use a disposable copy named test-voids.sqlite")
    sys.path.insert(0, str(source.resolve()))
    os.environ["DATABASE_URL"] = "sqlite:///" + database.resolve().as_posix()
    from sqlalchemy.orm import Session
    from fastapi import HTTPException
    from app.database import engine
    from app.routes.payments import void_payment
    from app.routes.bill_payments import void_bill_payment
    from app.services.contact_balances import customer_balance, vendor_balance

    with sqlite3.connect(database) as control:
        for side, payments, contact, route, balance in (
            ("AR", "payments", "customer_id", void_payment, customer_balance),
            ("AP", "bill_payments", "vendor_id", void_bill_payment, vendor_balance),
        ):
            results = Counter()
            for pid, cid, amount, posting, verified in control.execute(
                f"""SELECT DISTINCT p.id,p.{contact},p.amount,
                    p.transaction_id,v.posting_id FROM desktop_settlement s JOIN {payments} p ON p.id=s.payment_id
                    LEFT JOIN desktop_reversal_verified v ON v.side=s.side AND v.payment_id=s.payment_id
                    WHERE s.side=?""",
                (side,),
            ):
                with engine.connect() as conn:
                    conn.exec_driver_sql("BEGIN IMMEDIATE")
                    with Session(
                        bind=conn, join_transaction_mode="create_savepoint"
                    ) as db:
                        try:
                            if verified:
                                before = balance(db, cid)
                            route(pid, db=db)
                        except HTTPException as e:
                            if (
                                verified
                                or e.status_code != 409
                                or "evidence" not in str(e.detail)
                            ):
                                raise
                            results["insufficient evidence"] += 1
                        else:
                            assert verified
                            assert (
                                conn.exec_driver_sql(
                                    "SELECT count(*) FROM desktop_reversal_receipt WHERE side=? AND payment_id=?",
                                    (side, pid),
                                ).scalar_one()
                                == 1
                            )
                            docs, alloc, key, doc = (
                                (
                                    "invoices",
                                    "payment_allocations",
                                    "payment_id",
                                    "invoice_id",
                                )
                                if side == "AR"
                                else (
                                    "bills",
                                    "bill_payment_allocations",
                                    "bill_payment_id",
                                    "bill_id",
                                )
                            )
                            q = f"SELECT d.id,d.balance_due,sum(a.amount) FROM {docs} d JOIN {alloc} a ON a.{doc}=d.id WHERE a.{key}=? GROUP BY d.id"
                            for did, initial, increment in control.execute(q, (pid,)):
                                current = conn.exec_driver_sql(
                                    f"SELECT balance_due FROM {docs} WHERE id=?", (did,)
                                ).scalar_one()
                                assert Decimal(str(current)) == Decimal(
                                    str(initial)
                                ) + Decimal(str(increment))
                            if side == "AP":
                                for credit, amt in control.execute(
                                    "SELECT credit_id,cents FROM desktop_reversal_credit WHERE payment_id=?",
                                    (pid,),
                                ):
                                    remaining, status = conn.exec_driver_sql(
                                        "SELECT balance_remaining,status FROM vendor_credits WHERE id=?",
                                        (credit,),
                                    ).one()
                                    assert (
                                        status == "ISSUED"
                                        and Decimal(str(remaining))
                                        == Decimal(amt) / 100
                                    )
                            after = balance(db, cid)
                            assert after - before == Decimal(str(amount)), (
                                pid,
                                after - before,
                                amount,
                            )
                            # Independently match every original and reversal cent by day, basis and account.
                            lines = conn.exec_driver_sql(
                                """SELECT t.date,l.basis,l.account_id,l.class_id,l.job_id,l.customer_id,l.debit,l.credit
                                FROM transactions t JOIN transaction_lines l ON t.id=l.transaction_id
                                WHERE l.transaction_id=? OR l.id IN (SELECT line_id FROM desktop_reversal_cash
                                WHERE side=? AND payment_id=?) OR (t.source_type IN (?,?) AND t.source_id=?)""",
                                (
                                    posting,
                                    side,
                                    pid,
                                    (
                                        "payment_void"
                                        if side == "AR"
                                        else "bill_payment_void"
                                    ),
                                    "desktop_" + side.lower() + "_cash_void",
                                    pid,
                                ),
                            )
                            net = Counter()
                            for *dimensions, debit, credit in lines:
                                net[tuple(dimensions)] += Decimal(str(debit)) - Decimal(
                                    str(credit)
                                )
                            assert not any(net.values()), (pid, "unreversed posting")
                            try:
                                route(pid, db=db)
                            except HTTPException as e:
                                assert "already voided" in str(e.detail)
                            else:
                                raise AssertionError("duplicate void")
                            results["void verified"] += 1
                    conn.rollback()
            print(side, dict(results), flush=True)


if __name__ == "__main__":
    main()
