"""Identify zero-cash Desktop checks that applied one vendor credit to one deposit."""

from decimal import Decimal
from xml.etree import ElementTree


def credit_only(db, folder, cash, keys, dates):
    db.execute("""CREATE TABLE IF NOT EXISTS desktop_reversal_credit(
        payment_id INTEGER PRIMARY KEY, target TEXT NOT NULL, credit_id INTEGER UNIQUE,
        cents INTEGER NOT NULL CHECK(cents>0))""")
    db.execute("DELETE FROM desktop_reversal_credit")
    mapping = dict(db.execute("""SELECT m.source_id,m.target_id FROM qb_source_map m
        JOIN desktop_settlement s ON s.payment_id=m.target_id AND s.side='AP'
        JOIN bill_payments p ON p.id=s.payment_id WHERE m.kind='BillPaymentCheck'
        AND p.amount=0 AND s.cents=0"""))
    seen = {}
    for file in folder.glob("*BillPaymentCheck*.xml"):
        for record in ElementTree.parse(file).iter("BillPaymentCheckRet"):
            sid = record.findtext("TxnID")
            if sid not in mapping:
                continue
            items = record.findall("AppliedToTxnRet")
            if len(items) != 1 or items[0].findtext("TxnType") != "Deposit":
                continue
            links = items[0].findall("LinkedTxn")
            if len(links) != 1 or links[0].findtext("TxnType") != "VendorCredit":
                continue
            value = -Decimal(links[0].findtext("Amount")) * 100
            if value <= 0 or value != value.to_integral_value():
                continue
            evidence = (
                items[0].findtext("TxnID"),
                links[0].findtext("TxnID"),
                int(value),
            )
            if seen.setdefault(sid, evidence) != evidence:
                raise ValueError("Conflicting source credit applications")
    count = 0
    for sid, (target, source_credit, amount) in seen.items():
        pid = mapping[sid]
        posting, vid, day = db.execute(
            "SELECT transaction_id,vendor_id,date FROM bill_payments WHERE id=?", (pid,)
        ).fetchone()
        native = db.execute(
            """SELECT v.id FROM vendor_credits v JOIN qb_source_map m ON
            m.target_id=v.id AND m.kind='VendorCredit' WHERE m.source_id=? AND v.vendor_id=?
            AND v.status='APPLIED' AND v.balance_remaining=0 AND round(v.amount_applied*100)=?
            AND round(v.total*100)=? AND NOT EXISTS(SELECT 1 FROM vendor_credit_applications a
            WHERE a.vendor_credit_id=v.id)""",
            (source_credit, vid, amount, amount),
        ).fetchone()
        if (
            not native
            or not posting
            or dates[target] != {day}
            or cash[sid]
            or db.execute(
                "SELECT 1 FROM transaction_lines WHERE transaction_id=?", (posting,)
            ).fetchone()
        ):
            continue
        # Leave the original deposit's bank and A/P journal in place.
        candidates = [r for r in cash[target] if r[0] == day]
        original = db.execute(
            """SELECT l.debit,l.credit,l.account_id,l.class_id,l.job_id,l.customer_id
            FROM qb_gl_map g JOIN transaction_lines l ON l.transaction_id=g.txn
            WHERE g.qbid=? AND l.basis='accrual'""",
            (target,),
        ).fetchall()
        if not original:
            continue
        for debit, credit, *dims in original:
            key = (int((Decimal(str(debit)) - Decimal(str(credit))) * 100), *dims)
            matches = [r for r in candidates if keys[r[1]] == key]
            if len(matches) != 1:
                break
            candidates.remove(matches[0])
        else:
            recognized = cash[source_credit]
            if (
                not candidates
                or sum(r[3] for r in candidates) != amount
                or any(r[3] <= 0 for r in candidates)
                or not recognized
                or any(r[0] != day or r[3] >= 0 for r in recognized)
                or sum(r[3] for r in recognized) != -amount
            ):
                continue
            if db.execute(
                "SELECT count(*) FROM desktop_settlement WHERE side='AP' AND payment_id=? AND target=? AND cents=0",
                (pid, target),
            ).fetchone() != (1,):
                continue
            db.execute(
                "INSERT INTO desktop_reversal_verified VALUES('AP',?,?)", (pid, posting)
            )
            db.execute(
                "INSERT INTO desktop_reversal_target VALUES('AP',?,?,?,?)",
                (pid, target, day, amount),
            )
            db.execute(
                "INSERT INTO desktop_reversal_credit VALUES(?,?,?,?)",
                (pid, target, native[0], amount),
            )
            db.executemany(
                "INSERT INTO desktop_reversal_cash VALUES('AP',?,?)",
                [(pid, r[1]) for r in candidates + recognized],
            )
            count += 1
    return count
