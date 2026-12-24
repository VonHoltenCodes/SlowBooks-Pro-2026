"""Local, advisory reconciliation evidence. Never posts or invokes a model.

Scores are deterministic heuristics, not calibrated probabilities. The existing
one-to-one feed match remains the authoritative mutation. Group candidates are
deliberately advisory until the feed supports durable many-to-many allocations.
"""

from collections import Counter
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations

from fastapi import HTTPException
from sqlalchemy import exists, or_, and_

from app.models.attachments import Attachment
from app.models.audit import AuditLog
from app.models.banking import BankAccount, BankTransaction
from app.models.transactions import Transaction, TransactionLine
from app.services import bank_matching, reconciliation
from app.services.audit import log_event
from app.services.bank_register import balance_as_of, voided_transaction_ids
from app.services.closing_date import check_closing_date

MAX_GROUP_POOL = 24
MAX_GROUP_RESULTS = 10
MAX_CANDIDATES = 100
MAX_EXCEPTION_ROWS = 200


def _norm(value):
    return " ".join((value or "").casefold().split())


def _money(value):
    return format(Decimal(str(value)).quantize(Decimal("0.01")), "f")


def _attachments(db, txns):
    """Only explicit company-local accounting document associations.
    An image attachment is evidence availability, NOT verified check OCR.
    Never expose bytes, filenames, legacy shared-folder files or HR records.
    """
    keys = {}
    for txn in txns:
        types = [("journal_entry", txn.id)]
        if txn.source_type in ("bank_entry", "expense", "cc_charge"):
            types.append((txn.source_type, txn.id))
        elif txn.source_type in ("payment", "bill_payment") and txn.source_id:
            types.append((txn.source_type, txn.source_id))
        for key in types:
            keys.setdefault(key, set()).add(txn.id)
    result = {}
    # Bound the SQL parameter count (including on SQLite).
    entries = list(keys)
    for start in range(0, len(entries), 100):
        for att in db.query(Attachment).filter(
            Attachment.employee_id.is_(None),
            Attachment.mime_type.in_(
                ("image/jpeg", "image/png", "image/webp", "image/tiff")
            ),
            or_(
                *(
                    and_(Attachment.entity_type == k[0], Attachment.entity_id == k[1])
                    for k in entries[start : start + 100]
                )
            ),
        ):
            if att.missing or att.from_shared_folder:
                continue
            for txn_id in keys[(att.entity_type, att.entity_id)]:
                result.setdefault(txn_id, []).append(att.id)
    return {key: sorted(ids) for key, ids in result.items()}


def _score(bt, candidate, history_count):
    score = 50
    reasons = ["Exact amount and direction"]
    days = candidate["days_off"]
    if days <= 5:
        score += 20 - 3 * days
        reasons.append(f"Posting date within {days} days" if days else "Same date")
    ref = _norm(bt.check_number)
    if ref:
        if ref == _norm(candidate["reference"]):
            score += 25
            reasons.append("Matching check/reference number")
        elif candidate["reference"]:
            score -= 30
            reasons.append("Conflicting check/reference number")
        else:
            reasons.append("No ledger reference to verify check number")
    if _norm(bt.payee) and _norm(bt.payee) == _norm(candidate["payee"]):
        score += 5
        reasons.append("Matching payee")
        if history_count:
            score += min(5, history_count)
            reasons.append(
                f"{history_count} earlier linked statement rows for this payee (up to 1000 reviewed)"
            )
    if candidate["image_attachment_ids"]:
        reasons.append("Linked image available for human inspection (not OCR-verified)")
    return max(0, min(100, score)), reasons


def _combinations(rows, target):
    """Bounded same-direction exact sums, never mix unrelated debit/credit legs."""
    matches = []
    for n in (2, 3):
        for group in combinations(rows, n):
            if sum((amount for _, amount in group), Decimal(0)) == target:
                matches.append([row_id for row_id, _ in group])
                if len(matches) == MAX_GROUP_RESULTS:
                    return matches, True
    return matches, False


def group_candidates(db, bt, account_id):
    amount = Decimal(bt.amount)
    if not amount:
        return [], False
    start, end = bt.date - timedelta(days=5), bt.date + timedelta(days=5)
    linked = exists().where(BankTransaction.transaction_line_id == TransactionLine.id)
    side = TransactionLine.debit if amount > 0 else TransactionLine.credit
    opposite = TransactionLine.credit if amount > 0 else TransactionLine.debit
    ledger = (
        db.query(TransactionLine, Transaction)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(
            TransactionLine.account_id == account_id,
            TransactionLine.reconciliation_id.is_(None),
            ~linked,
            side > 0,
            side < abs(amount),
            opposite == 0,
            Transaction.date >= start,
            Transaction.date <= end,
            ~Transaction.source_type.like("%\\_void", escape="\\"),
        )
        .order_by(Transaction.date, TransactionLine.id)
        .limit(MAX_GROUP_POOL + 1)
        .all()
    )
    excluded = voided_transaction_ids(db, {txn.id for _, txn in ledger})
    groups, truncated = _combinations(
        [
            (line.id, Decimal(line.debit) - Decimal(line.credit))
            for line, txn in ledger[:MAX_GROUP_POOL]
            if txn.id not in excluded
        ],
        amount,
    )
    output = [
        {"statement_ids": [bt.id], "ledger_line_ids": group, "amount": _money(amount)}
        for group in groups
    ]
    # The inverse case: this bank row and nearby unmatched bank rows sum to
    # one existing ledger line. Never claim a group has been allocated.
    other = (
        db.query(BankTransaction)
        .filter(
            BankTransaction.bank_account_id == bt.bank_account_id,
            BankTransaction.id != bt.id,
            BankTransaction.match_status == "unmatched",
            BankTransaction.transaction_line_id.is_(None),
            BankTransaction.date >= start,
            BankTransaction.date <= end,
            BankTransaction.amount > 0 if amount > 0 else BankTransaction.amount < 0,
        )
        .order_by(BankTransaction.date, BankTransaction.id)
        .limit(MAX_GROUP_POOL + 1)
        .all()
    )
    truncated |= len(ledger) > MAX_GROUP_POOL or len(other) > MAX_GROUP_POOL
    pairs = [(o,) for o in other[:MAX_GROUP_POOL]]
    pairs += list(combinations(other[:MAX_GROUP_POOL], 2))
    # Look up potentially larger ledger lines once; avoid query per combination.
    larger = (
        db.query(TransactionLine, Transaction)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(
            TransactionLine.account_id == account_id,
            TransactionLine.reconciliation_id.is_(None),
            ~linked,
            side > abs(amount),
            opposite == 0,
            Transaction.date >= start,
            Transaction.date <= end,
            ~Transaction.source_type.like("%\\_void", escape="\\"),
        )
        .order_by(Transaction.date, TransactionLine.id)
        .limit(MAX_GROUP_POOL + 1)
        .all()
    )
    truncated |= len(larger) > MAX_GROUP_POOL
    excluded = voided_transaction_ids(db, {txn.id for _, txn in larger})
    totals = {}
    for line, txn in larger[:MAX_GROUP_POOL]:
        if txn.id not in excluded:
            totals.setdefault(Decimal(line.debit) - Decimal(line.credit), []).append(
                line.id
            )
    for pair in pairs:
        total = amount + sum((Decimal(o.amount) for o in pair), Decimal(0))
        for lid in totals.get(total, []):
            if len(output) >= MAX_GROUP_RESULTS:
                return output, True
            output.append(
                {
                    "statement_ids": sorted([bt.id, *(o.id for o in pair)]),
                    "ledger_line_ids": [lid],
                    "amount": _money(total),
                }
            )
    return output, truncated


def suggestions(db, bt, days="30", include_groups=True, include_evidence=True):
    account = bank_matching._feed_account(db, bt)
    if bt.match_status != "unmatched" or bt.transaction_line_id:
        raise HTTPException(409, "Statement line is no longer awaiting review")
    if days not in bank_matching.MATCH_RANGES:
        raise HTTPException(422, "Invalid matching range")
    candidates = (
        bank_matching.candidate_lines(
            db, account.id, bt.amount, bt.date, bank_matching.MATCH_RANGES[days]
        )
        if bt.amount
        else []
    )
    truncated = len(candidates) > MAX_CANDIDATES
    candidates = candidates[:MAX_CANDIDATES]
    ids = {c["transaction_id"] for c in candidates}
    images = (
        _attachments(db, db.query(Transaction).filter(Transaction.id.in_(ids)).all())
        if ids and include_evidence
        else {}
    )
    history = []
    if _norm(bt.payee):
        history = (
            db.query(BankTransaction.payee)
            .filter(
                BankTransaction.bank_account_id == bt.bank_account_id,
                BankTransaction.date < bt.date,
                BankTransaction.date >= bt.date - timedelta(days=365),
                BankTransaction.match_status.in_(("manual", "auto", "added")),
                BankTransaction.transaction_line_id.is_not(None),
            )
            .order_by(BankTransaction.date.desc(), BankTransaction.id.desc())
            .limit(1000)
            .all()
        )
    history_count = sum(_norm(payee) == _norm(bt.payee) for (payee,) in history)
    decisions = _decisions(db, bt.id)
    for c in candidates:
        c["image_attachment_ids"] = images.get(c["transaction_id"], [])
        c["score"], c["reasons"] = _score(bt, c, history_count)
        previous = decisions.get(c["line_id"])
        c["previous_decision"] = (
            previous.get("assisted_match_decision") if previous else None
        )
    candidates.sort(key=lambda c: (-c["score"], c["days_off"], c["line_id"]))
    groups, groups_truncated = (
        group_candidates(db, bt, account.id) if include_groups else ([], False)
    )
    return {
        "statement_id": bt.id,
        "amount": _money(bt.amount),
        "candidates": candidates,
        "ambiguous": truncated or len(candidates) > 1 or bool(groups),
        "truncated": truncated,
        "groups": groups,
        "groups_truncated": groups_truncated,
        "score_kind": "local heuristic, not probability",
    }


def _decisions(db, bt_id):
    result = {}
    for event in (
        db.query(AuditLog)
        .filter_by(
            table_name="bank_transactions",
            record_id=bt_id,
            source="reconciliation_assistance",
        )
        .order_by(AuditLog.id.desc())
        .limit(500)
    ):
        value = event.new_values or {}
        if value.get("line_id"):
            result.setdefault(value["line_id"], value)
    return result


def review_match(db, bt_id, line_id, decision, days):
    """Human-only endpoint caller must enforce principal/role. Lock and
    refresh both rows before revalidating. Match writes the existing link,
    not a new transaction. Repeated approval of the same link is a no-op.
    """
    bt = (
        db.query(BankTransaction)
        .filter_by(id=bt_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if bt is None:
        raise HTTPException(404, "Statement line not found")
    if (
        decision == "approve"
        and bt.transaction_line_id == line_id
        and bt.match_status == "manual"
    ):
        return {"decision": decision, "line_id": line_id, "already_applied": True}
    line = (
        db.query(TransactionLine)
        .filter_by(id=line_id)
        .populate_existing()
        .with_for_update()
        .first()
    )
    if line is None:
        raise HTTPException(404, "Ledger line not found")
    result = suggestions(db, bt, days, include_groups=False)
    candidate = next((c for c in result["candidates"] if c["line_id"] == line_id), None)
    if candidate is None:
        raise HTTPException(409, "Match is no longer eligible; refresh suggestions")
    # A suggestion is linked only through the existing matching service.
    if decision == "approve":
        check_closing_date(db, bt.date)
        check_closing_date(db, date_for(db, line))
        bank_matching.match(db, bt, line_id)
    evidence = {
        "assisted_match_decision": decision,
        "line_id": line_id,
        "score": candidate["score"],
        "reasons": candidate["reasons"],
        "image_attachment_ids": candidate["image_attachment_ids"],
        "score_version": 1,
    }
    if decision == "reject" and _decisions(db, bt.id).get(line_id) == evidence:
        return {"decision": decision, "line_id": line_id, "already_applied": True}
    log_event(
        db,
        "bank_transactions",
        bt.id,
        "UPDATE",
        new_values=evidence,
        changed_fields=["assisted_match_decision"],
        source="reconciliation_assistance",
    )
    return {"decision": decision, "line_id": line_id, "already_applied": False}


def date_for(db, line):
    return db.get(Transaction, line.transaction_id).date


def exceptions(db, recon, include_evidence=True):
    """Live exception summary, not a historical snapshot of the bank feed.
    The original reconciliation remains the authoritative report.
    """
    reconciliation._open(recon)
    data = reconciliation.session(db, recon, exact=True)
    rows = data["transactions"]
    txns = (
        db.query(Transaction)
        .filter(Transaction.id.in_({r["transaction_id"] for r in rows}))
        .all()
    )
    images = _attachments(db, txns) if include_evidence else {}
    outstanding = []
    missing = []
    for row in rows:
        if not row["reconciled"]:
            days = (recon.statement_date - date_for_row(row)).days
            outstanding.append(
                {
                    "line_id": row["id"],
                    "age_days": days,
                    "amount": _money(row["amount"]),
                    "reference": row["reference"],
                    "payee": row["payee"],
                    "source_link": row["source_link"],
                }
            )
        if (
            include_evidence
            and row["check_number"]
            and not images.get(row["transaction_id"])
        ):
            missing.append(
                {
                    "line_id": row["id"],
                    "date": row["date"],
                    "payee": row["payee"],
                    "reference": row["reference"],
                    "source_link": row["source_link"],
                }
            )
    feed = (
        db.query(BankTransaction)
        .join(BankAccount)
        .filter(
            BankAccount.account_id == recon.account_id,
            BankTransaction.date <= recon.statement_date,
            BankTransaction.match_status == "unmatched",
            BankTransaction.transaction_line_id.is_(None),
        )
        .order_by(BankTransaction.date, BankTransaction.id)
        .all()
    )
    counts = Counter(
        (r.date, r.amount, _norm(r.check_number), _norm(r.payee)) for r in feed
    )
    duplicate = [
        r.id
        for r in feed
        if counts[(r.date, r.amount, _norm(r.check_number), _norm(r.payee))] > 1
    ]
    register, _ = balance_as_of(db, recon.account, recon.statement_date)
    outstanding.sort(key=lambda row: (-row["age_days"], row["line_id"]))
    return {
        "statement_date": data["statement_date"],
        "statement_balance": _money(recon.statement_balance),
        "beginning_balance": _money(recon.beginning_balance),
        "register_balance": _money(register),
        "difference": _money(data["difference"]),
        "cleared_count": sum(r["reconciled"] for r in rows),
        "ledger_count": len(rows),
        "outstanding_count": len(outstanding),
        "outstanding": outstanding[:MAX_EXCEPTION_ROWS],
        "unmatched_count": len(feed),
        "potential_duplicate_count": len(duplicate),
        "potential_duplicate_statement_ids": duplicate[:MAX_EXCEPTION_ROWS],
        "missing_check_image_count": len(missing) if include_evidence else None,
        "missing_check_image_line_ids": [
            row["line_id"] for row in missing[:MAX_EXCEPTION_ROWS]
        ],
        "missing_reference_images": missing[:MAX_EXCEPTION_ROWS],
        "unmatched": [
            {
                "id": r.id,
                "date": r.date.isoformat(),
                "amount": _money(r.amount),
                "payee": r.payee,
                "reference": r.check_number,
            }
            for r in feed[:MAX_EXCEPTION_ROWS]
        ],
    }


def date_for_row(row):
    return date.fromisoformat(row["date"])
