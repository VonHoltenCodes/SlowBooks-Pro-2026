"""Transparent historical classification evidence, not a calibrated probability."""

from collections import defaultdict
from datetime import timedelta
from difflib import SequenceMatcher

from sqlalchemy.orm import Session, selectinload

from app.models.transactions import Transaction, TransactionLine
from app.services.bank_dedupe import normalise_text
from app.services.bank_matching import _feed_account
from app.services.bank_register import payees_for, voided_transaction_ids

LOOKBACK_DAYS = 730
HALF_LIFE_DAYS = 180
MAX_HISTORY = 1000
SOURCES = ("expense", "bank_entry", "cc_charge", "transfer", "manual", "deposit")


def _similarity(a, b):
    a, b = normalise_text(a), normalise_text(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if min(len(a), len(b)) < 5:
        return 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def category_evidence(db: Session, statement, proposed_account_id=None):
    bank = _feed_account(db, statement)
    # Only prior postings on the same bank account and same money direction.
    side = TransactionLine.credit if statement.amount < 0 else TransactionLine.debit
    rows = (
        db.query(Transaction)
        .filter(
            Transaction.source_type.in_(SOURCES),
            Transaction.date >= statement.date - timedelta(days=LOOKBACK_DAYS),
            Transaction.date < statement.date,
            Transaction.lines.any((TransactionLine.account_id == bank.id) & (side > 0)),
        )
        .options(selectinload(Transaction.lines).selectinload(TransactionLine.account))
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .limit(MAX_HISTORY)
        .all()
    )
    ignored = voided_transaction_ids(db, [row.id for row in rows])
    names = payees_for(db, rows)
    groups = defaultdict(list)
    for row in rows:
        if row.id in ignored or row.replaced_by_id or row.is_adjusting:
            continue
        if row.source_type == "manual" and not row.description:
            continue
        score = max(
            _similarity(a, b)
            for a in (statement.payee, statement.description)
            for b in (names.get(row.id), row.description, row.memo)
        )
        if score < 0.8:
            continue
        other = {
            line.account_id: line.account
            for line in row.lines
            if line.account_id != bank.id
        }
        # Mixed/split allocations are evidence of uncertainty, not examples
        # for a single-account classification.
        if len(other) != 1:
            groups[None].append((row, score, None))
            continue
        account_id, account = next(iter(other.items()))
        if account is None or not account.is_active:
            groups[None].append((row, score, None))
            continue
        groups[account_id].append((row, score, account))

    def weight(entry):
        row, similarity, _account = entry
        return similarity * 2 ** (-(statement.date - row.date).days / HALF_LIFE_DAYS)

    total = sum(weight(entry) for group in groups.values() for entry in group)
    suggestions = []
    for account_id, matches in groups.items():
        if account_id is None:
            continue
        support = sum(weight(entry) for entry in matches)
        agreement = support / total
        # Agreement across all similar history, discounted by effective
        # recent sample size (three weighted examples is 50% support).
        confidence = round(100 * agreement * support / (support + 3), 1)
        suggestions.append(
            {
                "account_id": account_id,
                "account_name": matches[0][2].name,
                "confidence": confidence,
                "similar_count": len(matches),
                "most_recent": matches[0][0].date.isoformat(),
                "weighted_support": round(support, 3),
                "weighted_agreement": round(agreement, 3),
                "examples": [
                    {
                        "transaction_id": r.id,
                        "date": r.date.isoformat(),
                        "payee": names.get(r.id, ""),
                    }
                    for r, _, _ in matches[:5]
                ],
            }
        )
    suggestions.sort(key=lambda item: (-item["confidence"], item["account_id"]))
    result = {
        "method": "historical_recency_v1",
        "lookback_days": LOOKBACK_DAYS,
        "recency_half_life_days": HALF_LIFE_DAYS,
        "history_limit": MAX_HISTORY,
        "similar_count": sum(len(group) for group in groups.values()),
        "suggestions": suggestions[:10],
    }
    if proposed_account_id is not None:
        match = next(
            (item for item in suggestions if item["account_id"] == proposed_account_id),
            None,
        )
        result["proposed_account_id"] = proposed_account_id
        result["confidence"] = match["confidence"] if match else 0.0
        result["proposed_evidence"] = match
    return result
