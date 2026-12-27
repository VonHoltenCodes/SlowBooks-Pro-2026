"""Build a private cash-line ownership manifest from a verified Desktop staging export."""

import sqlite3
import sys
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path


def cents(value):
    result = Decimal(str(value)) * 100
    if result != result.to_integral_value():
        raise ValueError("Non-cent transaction line")
    return int(result)


def install(folder):
    with sqlite3.connect(
        (Path(folder) / "staging.db").resolve().as_uri() + "?mode=rw", uri=True
    ) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("""CREATE TABLE IF NOT EXISTS desktop_reversal_target(
            side TEXT, payment_id INTEGER, target TEXT, target_date TEXT NOT NULL,
            home_cents INTEGER NOT NULL, PRIMARY KEY(side,payment_id,target))""")
        db.execute("""CREATE TABLE IF NOT EXISTS desktop_reversal_cash(
            side TEXT,payment_id INTEGER,line_id INTEGER UNIQUE REFERENCES transaction_lines(id),
            PRIMARY KEY(side,payment_id,line_id))""")
        db.execute(
            """CREATE TABLE IF NOT EXISTS desktop_reversal_verified(
            side TEXT,payment_id INTEGER,posting_id INTEGER NOT NULL,PRIMARY KEY(side,payment_id))"""
        )
        db.execute("""CREATE TABLE IF NOT EXISTS desktop_reversal_receipt(
            side TEXT,payment_id INTEGER,PRIMARY KEY(side,payment_id))""")
        if db.execute("SELECT 1 FROM desktop_reversal_receipt LIMIT 1").fetchone():
            raise ValueError(
                "Rebuild reversal evidence only on a fresh comparison copy"
            )
        for table in (
            "desktop_reversal_cash",
            "desktop_reversal_target",
            "desktop_reversal_verified",
        ):
            db.execute("DELETE FROM " + table)
        # The report identifies both the source transaction and recognition date.
        cash = defaultdict(list)
        keys = {}
        for sid, dt, lid, tid, debit, credit, *dimensions in db.execute(
            """SELECT r.txn_id,r.source_day,l.id,
                l.transaction_id,l.debit,l.credit,l.account_id,l.class_id,l.job_id,l.customer_id FROM qb_cash_report_line r
                JOIN transaction_lines l ON l.id=r.target_line"""
        ):
            keys[lid] = (cents(debit) - cents(credit), *dimensions)
            if sid:
                cash[sid].append((dt, lid, tid, cents(debit) - cents(credit)))
        dates = defaultdict(set)
        for sid, dt in db.execute("SELECT qbid,dt FROM qb_gl_map"):
            dates[sid].add(dt)
        links = defaultdict(list)
        claimants = defaultdict(set)
        for sid, target, typ, amount, discount in db.execute(
            "SELECT * FROM qb_payment_link"
        ):
            amt = cents(amount)
            links[sid].append((target, typ, amt, cents(discount or 0)))
            if amt and len(dates[sid]) == len(dates[target]) == 1:
                dt = max(dates[sid] | dates[target])
                claimants[target, dt].add(sid)

        def shared_rows(target, dt, candidates, payer):
            """Partition a shared recognition by the exact opposite payment-line amounts.
            Equal amounts must have interchangeable account and reporting dimensions.
            Every claimant and every cent of the target must participate."""
            pool = defaultdict(list)
            for r in candidates:
                pool[r[3]].append(r)
            demand = {}
            for owner in sorted(claimants[target, dt]):
                due = {
                    t: amt
                    for t, _, amt, _ in links[owner]
                    if amt and len(dates[t]) == 1 and max(dates[t] | dates[owner]) == dt
                }
                amounts = Counter(-r[3] for r in cash[owner] if r[0] == dt)
                for other, applied_amount in due.items():
                    if other == target:
                        continue
                    other_rows = [r for r in cash[other] if r[0] == dt]
                    if (
                        claimants[other, dt] == {owner}
                        and abs(sum(r[3] for r in other_rows)) == applied_amount
                        and all(r[3] * other_rows[0][3] > 0 for r in other_rows)
                    ):
                        amounts.subtract(r[3] for r in other_rows)
                    elif any(r[3] in pool for r in other_rows):
                        return []
                    else:
                        for n in {r[3] for r in other_rows}:
                            amounts.pop(n, None)
                for n in list(amounts):
                    if n > 0 and n not in pool and -n not in pool:
                        cancel = min(amounts[n], amounts[-n])
                        amounts[n] -= cancel
                        amounts[-n] -= cancel
                if (
                    any(v < 0 for v in amounts.values())
                    or abs(sum(n * v for n, v in amounts.items())) != due[target]
                ):
                    return []
                demand[owner] = +amounts
            allocations = defaultdict(list)
            totals = sum(demand.values(), Counter())
            supply = Counter({n: len(group) for n, group in pool.items()})
            # The bank and control legs can have the same denomination as an
            # application. Cancel an extra opposing pair only for a single owner.
            excess = totals - supply
            for n, count in list(excess.items()):
                if n <= 0:
                    continue
                owners = [
                    who
                    for who, counts in demand.items()
                    if counts[n] >= count and counts[-n] >= count
                ]
                if excess[-n] != count or len(owners) != 1:
                    return []
                demand[owners[0]][n] -= count
                demand[owners[0]][-n] -= count
            totals = sum(demand.values(), Counter())
            if totals - supply:
                return []
            residual = supply - totals
            if residual:
                if dates[target] != {dt} or any(
                    residual[n] != residual[-n] for n in residual
                ):
                    return []
                ordinary = next(
                    (kind for t, kind, _, _ in links[payer] if t == target), None
                )
                if ordinary not in ("Invoice", "Bill"):
                    return []
                # Negative document items settle portions of positive items at issue.
                # Their mirrored cash pieces are independent of the external payments.
                sign = -1 if ordinary == "Invoice" else 1
                control = db.execute(
                    "SELECT l.account_id FROM qb_gl_map g JOIN transaction_lines l ON l.transaction_id=g.txn JOIN accounts a ON a.id=l.account_id WHERE g.qbid=? AND l.basis='accrual' AND a.account_number=?",
                    (target, "1100" if sign == -1 else "2000"),
                ).fetchall()
                if len(control) != 1:
                    return []
                original = Counter()
                for debit, credit, *dims in db.execute(
                    """SELECT l.debit,l.credit,l.account_id,l.class_id,l.job_id,l.customer_id
                    FROM qb_gl_map g JOIN transaction_lines l ON l.transaction_id=g.txn WHERE g.qbid=? AND l.basis='accrual' AND l.account_id!=?""",
                    (target, control[0][0]),
                ):
                    net = cents(debit) - cents(credit)
                    if net * sign < 0:
                        original[tuple(dims)] += net
                matched = Counter()
                for n, count in residual.items():
                    if totals[n] and len({keys[r[1]] for r in pool[n]}) != 1:
                        from desktop_document_split import split_document

                        return split_document(
                            db, target, dt, ordinary, candidates, demand, payer, keys
                        )
                    if n * sign < 0:
                        for r in pool[n][:count]:
                            matched[keys[r[1]][1:]] += n
                if matched != original:
                    return []
            for n, group in pool.items():
                owners = [owner for owner, counts in demand.items() if counts[n]]
                if len(owners) > 1 and len({keys[r[1]] for r in group}) != 1:
                    from desktop_document_split import split_document

                    ordinary = next(
                        (kind for t, kind, _, _ in links[payer] if t == target), None
                    )
                    if ordinary not in ("Invoice", "Bill"):
                        return []
                    return split_document(
                        db, target, dt, ordinary, candidates, demand, payer, keys
                    )
                for owner in owners:
                    for _ in range(demand[owner][n]):
                        allocations[owner].append(group.pop())
            return allocations[payer]

        for side, table, ordinary, sign in (
            ("AR", "payments", "Invoice", -1),
            ("AP", "bill_payments", "Bill", 1),
        ):
            reasons = Counter()
            query = f"""SELECT DISTINCT s.payment_id,p.transaction_id,m.source_id,p.date,
                       p.amount,p.currency,p.exchange_rate FROM desktop_settlement s
                       JOIN {table} p ON p.id=s.payment_id JOIN qb_source_map m
                       ON m.target_id=p.id AND m.target_table=? WHERE s.side=?"""
            for pid, posting, sid, paid, amount, currency, rate in db.execute(
                query, (table, side)
            ):
                parts = links[sid]
                if (
                    not posting
                    or dates[sid] != {paid}
                    or currency not in (None, "", "USD")
                    or Decimal(str(rate or 1)) != 1
                    or any(d or amt < 0 for _, _, amt, d in parts)
                    or any(len(dates[t]) != 1 for t, _, _, _ in parts)
                ):
                    reasons["unsupported source detail"] += 1
                    continue
                rows = list(cash[sid])
                owned = {r[1] for r in rows}
                attached = {
                    r[0]
                    for r in db.execute(
                        "SELECT id FROM transaction_lines WHERE transaction_id=? AND basis='cash'",
                        (posting,),
                    )
                }
                if (
                    not cents(amount)
                    or not rows
                    or not attached <= owned
                    or sum(r[3] for r in rows) != -sign * cents(amount)
                ):
                    reasons["cash ownership incomplete"] += 1
                    continue
                for target, typ, amt, _ in parts:
                    if not amt:
                        continue
                    (target_date,) = dates[target]
                    dt = max(paid, target_date)
                    candidates = [r for r in cash[target] if r[0] == dt]
                    # On its original date a check can carry its independent journal
                    # plus payment recognition. Retain the entire original journal only
                    # when each line has exactly one dimensional match in the cash report.
                    if (
                        typ != ordinary
                        and dt == target_date
                        and any(r[3] * sign <= 0 for r in candidates)
                    ):
                        original = db.execute(
                            """SELECT l.debit,l.credit,l.account_id,l.class_id,l.job_id,l.customer_id
                            FROM qb_gl_map g JOIN transaction_lines l ON l.transaction_id=g.txn
                            WHERE g.qbid=? AND g.dt=? AND l.basis='accrual'""",
                            (target, dt),
                        ).fetchall()
                        remaining = list(candidates)
                        for debit, credit, *dimensions in original:
                            key = (cents(debit) - cents(credit), *dimensions)
                            matches = [r for r in remaining if keys[r[1]] == key]
                            if len(matches) != 1:
                                break
                            remaining.remove(matches[0])
                        else:
                            candidates = remaining
                    if len(claimants[target, dt]) > 1:
                        candidates = shared_rows(target, dt, candidates, sid)
                    if (
                        not candidates
                        or (
                            typ != ordinary
                            and any(r[3] * sign <= 0 for r in candidates)
                        )
                        or sum(r[3] for r in candidates) != sign * amt
                    ):
                        from desktop_cash_witness import partial_rows

                        rows = partial_rows(
                            db,
                            sid,
                            paid,
                            posting,
                            parts,
                            dates,
                            cash,
                            keys,
                            side,
                            sign,
                            cents,
                        )
                        break
                    rows.extend(candidates)
                if rows:
                    by_day = Counter()
                    for dt, lid, tid, net in rows:
                        by_day[dt] += net
                    if not any(by_day.values()) and len(rows) == len(
                        {r[1] for r in rows}
                    ):
                        db.execute(
                            "INSERT INTO desktop_reversal_verified VALUES(?,?,?)",
                            (side, pid, posting),
                        )
                        for target, typ, amt, _ in parts:
                            if typ != ordinary:
                                db.execute(
                                    "INSERT INTO desktop_reversal_target VALUES(?,?,?,?,?)",
                                    (side, pid, target, next(iter(dates[target])), amt),
                                )
                        db.executemany(
                            "INSERT INTO desktop_reversal_cash VALUES(?,?,?)",
                            [(side, pid, r[1]) for r in rows],
                        )
                        reasons["verified"] += 1
                        continue
                reasons["recognition shared or ambiguous"] += 1
            print(side, dict(reasons))
        from desktop_credit_only import credit_only

        print(
            "Additional credit-only reversals",
            credit_only(db, Path(folder), cash, keys, dates),
        )


if __name__ == "__main__":
    install(sys.argv[1])
