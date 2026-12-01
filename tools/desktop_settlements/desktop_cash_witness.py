"""Resolve partial applications using exact payment-side control-account entries."""

from collections import Counter, defaultdict


def partial_rows(db, sid, paid, posting, parts, dates, cash, keys, side, sign, cents):
    try:
        import z3
    except ImportError:
        return []
    control = "1100" if side == "AR" else "2000"
    account_ids = {
        r[0]
        for r in db.execute(
            "select id from accounts where account_number=?", (control,)
        )
    }
    if len(account_ids) != 1:
        return []
    (account,) = account_ids
    owned = list(cash[sid])
    # Retain the payment journal in the manifest. Remove its original bank/control
    # pair only from the comparison with the payment's individual applications.
    originals = db.execute(
        "select debit,credit,account_id,class_id,job_id,customer_id from transaction_lines where transaction_id=? and basis='accrual'",
        (posting,),
    ).fetchall()
    if len(originals) != 2 or sum(cents(x[0]) - cents(x[1]) for x in originals) != 0:
        return []
    rest = list(owned)
    for dr, cr, *dims in originals:
        matches = [
            r
            for r in rest
            if r[0] == paid and keys[r[1]] == (cents(dr) - cents(cr), *dims)
        ]
        if len(matches) != 1:
            return []
        rest.remove(matches[0])
    if any(keys[r[1]][1] != account or r[3] * sign >= 0 for r in rest):
        return []
    targets = defaultdict(dict)
    for t, kind, amt, _ in parts:
        if not amt:
            continue
        day = max(paid, next(iter(dates[t])))
        if t in targets[day]:
            return []
        targets[day][t] = (kind, amt)
    if set(targets) != {r[0] for r in rest}:
        return []
    selected = list(owned)
    for day, applications in targets.items():
        demand = Counter(-r[3] for r in rest if r[0] == day)
        if sum(n * c for n, c in demand.items()) != sign * sum(
            v[1] for v in applications.values()
        ):
            return []
        groups = defaultdict(list)
        for target, (kind, amt) in applications.items():
            for r in cash[target]:
                if (
                    r[0] == day
                    and r[3] in demand
                    and (kind in ("Invoice", "Bill") or keys[r[1]][1] == account)
                ):
                    groups[target, keys[r[1]]].append(r)
        if side == "AP":
            # Some bills carry a separate same-day liability entry without a TxnID.
            # Require a unique linked bill and a unique opposing payment for it.
            for lid, tid, memo, name in db.execute(
                """select l.id,l.transaction_id,r.source_memo,r.name from qb_cash_report_line r join transaction_lines l on l.id=r.target_line
                where coalesce(r.txn_id,'')='' and r.source_day=? and r.txn_type='Bill' and l.account_id=? and coalesce(r.source_memo,'')!='' and coalesce(r.name,'')!=''""",
                (day, account),
            ):
                key = keys[lid]
                n = key[0]
                if n not in demand:
                    continue
                owners = {
                    v[0]
                    for v in db.execute(
                        """select distinct r.txn_id from qb_cash_report_line r join transaction_lines l on l.id=r.target_line join qb_source_map s on s.source_id=r.txn_id and s.target_table='bill_payments' where r.source_day=? and r.name=? and l.account_id=? and round((l.debit-l.credit)*100)=?""",
                        (day, name, account, -n),
                    )
                }
                if owners != {sid}:
                    continue
                same = {
                    v[0]
                    for v in db.execute(
                        "select distinct txn_id from qb_cash_report_line where source_memo=? and name=?",
                        (memo, name),
                    )
                }
                bills = [
                    t
                    for t, (kind, _) in applications.items()
                    if kind == "Bill" and t in same
                ]
                if len(bills) == 1:
                    groups[bills[0], key].append((day, lid, tid, n))
        solver = z3.Solver()
        solver.set(timeout=8000)
        amounts = defaultdict(list)
        by_target = defaultdict(list)
        by_dimension = defaultdict(list)
        variables = []
        for i, ((target, key), lines) in enumerate(groups.items()):
            v = z3.Int(f"group_{i}")
            solver.add(v >= 0, v <= len(lines))
            amounts[key[0]].append(v)
            by_target[target].append(v * key[0])
            by_dimension[target, key[1:]].append(v * key[0])
            variables.append((v, lines))
        for n, count in demand.items():
            solver.add(sum(amounts[n]) == count)
        for t, (_, amt) in applications.items():
            solver.add(sum(by_target[t]) == sign * amt)
        if solver.check() != z3.sat:
            return []
        model = solver.model()
        expressions = [sum(terms) for terms in by_dimension.values()]
        solver.add(z3.Or(*[expr != model.eval(expr) for expr in expressions]))
        if solver.check() != z3.unsat:
            return []
        for v, lines in variables:
            selected.extend(lines[: model.eval(v).as_long()])
    ids = [r[1] for r in selected]
    used = {x[0] for x in db.execute("select line_id from desktop_reversal_cash")}
    if len(ids) != len(set(ids)) or used.intersection(ids):
        return []
    return selected
