"""Match observed opposing cents subject to source-document line counts."""

from collections import Counter, defaultdict
from decimal import Decimal


def split_document(db, target, dt, kind, rows, demand, payer, keys):
    try:
        import z3
    except ImportError:
        return []
    sign = -1 if kind == "Invoice" else 1
    control = "1100" if kind == "Invoice" else "2000"
    source = db.execute(
        """SELECT l.debit,l.credit,l.account_id,l.class_id,l.job_id,l.customer_id,l.description,a.account_number
        FROM qb_gl_map g JOIN transaction_lines l ON l.transaction_id=g.txn JOIN accounts a ON a.id=l.account_id
        WHERE g.qbid=? AND l.basis='accrual'""",
        (target,),
    ).fetchall()
    positive = defaultdict(list)
    negative = defaultdict(list)
    for dr, cr, *dims, account in source:
        if account == control:
            continue
        value = int((Decimal(str(dr)) - Decimal(str(cr))) * 100) * sign
        if value > 0:
            positive[tuple(dims)].append(value)
        elif value < 0:
            negative[tuple(dims)].append(-value)
    all_demands = {who: counts.copy() for who, counts in demand.items()}
    funding_count = {who: 1 for who in demand}
    pools = defaultdict(list)
    internal_totals = Counter()
    for row in rows:
        n = row[3]
        memo = db.execute(
            "SELECT description FROM transaction_lines WHERE id=?", (row[1],)
        ).fetchone()[0]
        key = (*keys[row[1]][1:], memo)
        if n * sign > 0 and key in positive:
            pools[n, key].append(row)
        elif n * sign < 0 and key in negative:
            who = ("internal", key)
            all_demands.setdefault(who, Counter())[-n] += 1
            funding_count[who] = len(negative[key])
            internal_totals[key] += abs(n)
        else:
            return []
    if any(internal_totals[k] != sum(v) for k, v in negative.items()):
        return []
    if any(any(n * sign <= 0 for n in counts) for counts in all_demands.values()):
        return []
    solver = z3.Solver()
    solver.set(timeout=8000)
    by_value = defaultdict(list)
    by_slot = defaultdict(list)
    by_owner = defaultdict(list)
    for i, ((n, key), group) in enumerate(pools.items()):
        variables = []
        owners = [o for o, counts in all_demands.items() if counts[n]]
        for j, owner in enumerate(owners):
            v = z3.Int(f"v_{i}_{j}") if len(owners) > 1 else len(group)
            if not isinstance(v, int):
                solver.add(v >= 0, v <= min(len(group), all_demands[owner][n]))
            variables.append(v)
            by_value[owner, n].append(v)
            by_slot[owner, key].append(v)
            by_owner[owner].append((v, n, key, group))
        solver.add(sum(variables) == len(group))
    for owner, counts in all_demands.items():
        for n, count in counts.items():
            solver.add(sum(by_value[owner, n]) == count)
        if sum(counts.values()) > funding_count[owner] * sum(
            map(len, positive.values())
        ):
            continue  # Multiple recognition tranches; use the other funders as constraints.
        for key, values in positive.items():
            solver.add(sum(by_slot[owner, key]) <= funding_count[owner] * len(values))
    if solver.check() != z3.sat:
        return []
    model = solver.model()

    def value(v):
        return v if isinstance(v, int) else model.eval(v).as_long()

    # Only return a witness if the requested payment's amount in each
    # reporting dimension is identical in every feasible assignment.
    changes = []
    for owner in (payer,):
        expressions = defaultdict(list)
        for v, n, key, group in by_owner[owner]:
            expressions[key[:-1]].append(v * n)
        for terms in expressions.values():
            expr = sum(terms)
            if not isinstance(expr, int):
                changes.append(expr != value(expr))
    if changes:
        solver.add(z3.Or(*changes))
        if solver.check() != z3.unsat:
            return []
    result = defaultdict(list)
    for owner in all_demands:
        for v, n, key, group in by_owner[owner]:
            count = value(v)
            result[owner].extend(group[:count])
            del group[:count]
    return result[payer]
