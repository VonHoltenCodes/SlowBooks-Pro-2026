"""Install derived Desktop settlement evidence in a private staging copy only."""

import argparse
import sqlite3
from decimal import Decimal
from pathlib import Path
from xml.etree import ElementTree


def cents(value):
    amount = Decimal(value) * 100
    if amount != amount.to_integral_value():
        raise ValueError("Fractional cent in settlement")
    return int(amount)


def install(folder):
    with sqlite3.connect(
        (folder / "staging.db").resolve().as_uri() + "?mode=rw", uri=True
    ) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS desktop_settlement (
            side TEXT, payment_id INTEGER, target TEXT, effective_date TEXT NOT NULL,
            cents INTEGER NOT NULL, PRIMARY KEY(side,payment_id,target))""")
        db.execute("""CREATE TABLE IF NOT EXISTS desktop_open_item (
            side TEXT, source_id TEXT, ordinal INTEGER, contact_id INTEGER NOT NULL,
            due_date TEXT NOT NULL, snapshot_date TEXT NOT NULL, cents INTEGER NOT NULL,
            PRIMARY KEY(side,source_id,ordinal))""")
        db.execute("""CREATE TABLE IF NOT EXISTS desktop_managed_target(
            side TEXT, transaction_id INTEGER, contact_id INTEGER, snapshot_date TEXT,
            PRIMARY KEY(side,transaction_id,contact_id))""")
        db.execute("DELETE FROM desktop_managed_target")
        for table in ("desktop_settlement", "desktop_open_item"):
            db.execute("DELETE FROM " + table)
        for side, kind, ordinary in (
            ("AR", "Customer", "Invoice"),
            ("AP", "Vendor", "Bill"),
        ):
            kinds = (
                ("ReceivePayment", "")
                if side == "AR"
                else ("BillPaymentCheck", "BillPaymentCreditCard")
            )
            query = """SELECT m.target_id,l.linked_id,l.amount,
                     (SELECT MIN(dt) FROM qb_gl_map WHERE qbid=l.qbid),
                     (SELECT MIN(dt) FROM qb_gl_map WHERE qbid=l.linked_id)
                FROM qb_payment_link l JOIN qb_source_map m ON m.source_id=l.qbid
                WHERE m.kind IN (?,?) AND l.linked_type<>?"""
            for pid, target, value, paid, posted in db.execute(
                query, (*kinds, ordinary)
            ):
                db.execute(
                    "INSERT INTO desktop_settlement VALUES(?,?,?,?,?)",
                    (side, pid, target, max(paid, posted), cents(value)),
                )
            contacts = {}
            for record in ElementTree.parse(folder / f"list-{kind}.xml").iter(
                kind + "Ret"
            ):
                table, cid = db.execute(
                    "SELECT target_table,target_id FROM qb_source_map WHERE kind=? AND source_id=?",
                    (kind, record.findtext("ListID")),
                ).fetchone()
                if table == "jobs":
                    (cid,) = db.execute(
                        "SELECT customer_id FROM jobs WHERE id=?", (cid,)
                    ).fetchone()
                contacts[record.findtext("FullName") or record.findtext("Name")] = cid
            ledger_types = {"Check", "General Journal"}
            if side == "AR":
                ledger_types.add("Deposit")
            query = """SELECT qbid,ordinal,entity,due_date,txn_date,asof_date,open_amount,txn_type
                       FROM qb_open_item WHERE kind=?"""
            for qid, seq, entity, due, posted, snapshot, value, typ in db.execute(
                query, (side,)
            ):
                if typ in ledger_types:
                    db.execute(
                        "INSERT INTO desktop_open_item VALUES(?,?,?,?,?,?,?)",
                        (
                            side,
                            qid,
                            seq,
                            contacts[entity],
                            due or posted,
                            snapshot,
                            cents(value),
                        ),
                    )
            payments, party = (
                ("payments", "customer_id")
                if side == "AR"
                else ("bill_payments", "vendor_id")
            )
            # Both open and fully settled targets need an owner. Limit replacement
            # to the exact native journal/party covered by the source snapshot.
            snaps = db.execute(
                "SELECT DISTINCT asof_date FROM qb_open_item WHERE kind=?", (side,)
            ).fetchall()
            [(snapshot,)] = snaps
            db.execute(
                f"""INSERT OR IGNORE INTO desktop_managed_target
                SELECT s.side,g.txn,p.{party},? FROM desktop_settlement s
                JOIN {payments} p ON p.id=s.payment_id JOIN qb_gl_map g ON g.qbid=s.target
                WHERE s.side=?""",
                (snapshot, side),
            )
            db.execute(
                """INSERT OR IGNORE INTO desktop_managed_target
                SELECT o.side,g.txn,o.contact_id,o.snapshot_date FROM desktop_open_item o
                JOIN qb_gl_map g ON g.qbid=o.source_id WHERE o.side=?""",
                (side,),
            )
        for table in ("desktop_settlement", "desktop_open_item"):
            print(
                table,
                db.execute(
                    "SELECT side,count(*) FROM " + table + " GROUP BY side"
                ).fetchall(),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    install(parser.parse_args().folder)
