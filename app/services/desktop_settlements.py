"""Read optional settlement evidence installed by the Desktop migration."""

from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import inspect, text


def _installed(db, table):
    if db is None:
        return False
    key = ("desktop_settlement_table", table)
    if key not in db.info:
        db.info[key] = inspect(db.connection()).has_table(table)
    return db.info[key]


def applied(db, side, as_of=None, payment_id=None):
    """Amounts in payment currency, stored as integer cents by the importer."""
    if not _installed(db, "desktop_settlement"):
        return {}
    query = "SELECT payment_id, SUM(cents) FROM desktop_settlement WHERE side=:side"
    params = {"side": side}
    if payment_id is not None:
        query += " AND payment_id=:pid"
        params["pid"] = payment_id
    if as_of is not None:
        query += " AND effective_date<=:as_of"
        params["as_of"] = as_of.isoformat()
    rows = db.execute(text(query + " GROUP BY payment_id"), params)
    return {pid: Decimal(cents) / 100 for pid, cents in rows}


def amount(db, side, payment_id):
    return applied(db, side, payment_id=payment_id).get(payment_id, Decimal(0))


def prepare_void(db, side, payment):
    """Claim the imported reversal and reverse separately stored cash recognition."""
    if payment.id not in applied(db, side, payment_id=payment.id):
        return
    from collections import defaultdict
    from app.models.transactions import Transaction, TransactionLine
    from app.services.accounting import create_journal_entry, reversing_lines

    params = {"side": side, "pid": payment.id}
    where = " WHERE side=:side AND payment_id=:pid"
    verified = (
        _installed(db, "desktop_reversal_verified")
        and db.execute(
            text("SELECT posting_id FROM desktop_reversal_verified" + where), params
        ).scalar_one_or_none()
    )
    if not verified or verified != payment.transaction_id:
        raise HTTPException(
            409,
            "The import has insufficient posting evidence to void "
            "this payment on both accounting bases.",
        )

    credit = None
    credit_cents = 0
    credit_target = None
    if side == "AP" and _installed(db, "desktop_reversal_credit"):
        evidence = db.execute(
            text(
                "SELECT credit_id,cents,target FROM desktop_reversal_credit WHERE payment_id=:pid"
            ),
            params,
        ).first()
        if evidence:
            from app.models.vendor_credits import VendorCredit, VendorCreditStatus

            credit_id, credit_cents, credit_target = evidence
            credit = (
                db.query(VendorCredit)
                .filter_by(id=credit_id)
                .with_for_update()
                .one_or_none()
            )
            if (
                credit is None
                or credit.vendor_id != payment.vendor_id
                or credit.status != VendorCreditStatus.APPLIED
                or credit.amount_applied != Decimal(credit_cents) / 100
                or credit.balance_remaining
            ):
                raise HTTPException(409, "The imported vendor credit has changed.")
    params.update(credit_cents=credit_cents, credit_target=credit_target)
    # Require a complete target set before changing the journal or any document.
    missing = db.execute(
        text("""
        SELECT 1 FROM desktop_settlement s LEFT JOIN desktop_reversal_target t
          ON t.side=s.side AND t.payment_id=s.payment_id AND t.target=s.target
        WHERE s.side=:side AND s.payment_id=:pid
          AND (t.target IS NULL OR t.home_cents != s.cents + CASE WHEN s.target=:credit_target THEN :credit_cents ELSE 0 END) LIMIT 1
    """),
        params,
    ).first()
    if missing:
        raise HTTPException(409, "Imported settlement target evidence is incomplete.")

    claim = db.execute(
        text(
            "INSERT INTO desktop_reversal_receipt(side,payment_id) "
            "VALUES(:side,:pid) ON CONFLICT(side,payment_id) DO NOTHING"
        ),
        params,
    )
    if not claim.rowcount:
        raise HTTPException(409, "This payment reversal has already been recorded.")

    ids = list(
        db.execute(
            text("SELECT line_id FROM desktop_reversal_cash" + where), params
        ).scalars()
    )
    rows = (
        db.query(Transaction.date, TransactionLine)
        .join(TransactionLine, TransactionLine.transaction_id == Transaction.id)
        .filter(TransactionLine.id.in_(ids))
        .execution_options(ledger_basis="all")
        .all()
    )
    if len(rows) != len(ids) or not rows:
        raise HTTPException(409, "Imported cash posting lines are missing.")
    by_date = defaultdict(list)
    for day, line in rows:
        if line.basis != "cash" or line.reconciliation_id:
            raise HTTPException(409, "An imported cash line changed or was reconciled.")
        # The ordinary payment void already reverses the payment's own entry.
        if line.transaction_id != payment.transaction_id:
            by_date[day].append(line)
    for day, lines in sorted(by_date.items()):
        reversal = reversing_lines(lines)
        for data, original in zip(reversal, lines):
            data["customer_id"] = original.customer_id
        create_journal_entry(
            db,
            day,
            "Void imported payment cash recognition",
            reversal,
            source_type="desktop_" + side.lower() + "_cash_void",
            source_id=payment.id,
        )
    if credit is not None:
        credit.amount_applied -= Decimal(credit_cents) / 100
        credit.balance_remaining += Decimal(credit_cents) / 100
        credit.status = VendorCreditStatus.ISSUED


def reopened_items(db, side, as_of):
    if not _installed(db, "desktop_reversal_receipt"):
        return []
    from datetime import date

    table, contact = (
        ("payments", "customer_id") if side == "AR" else ("bill_payments", "vendor_id")
    )
    query = f"""SELECT p.{contact}, t.target_date, t.home_cents
                FROM desktop_reversal_receipt r JOIN desktop_reversal_target t
                  ON t.side=r.side AND t.payment_id=r.payment_id
                JOIN desktop_settlement s ON s.side=t.side AND s.payment_id=t.payment_id AND s.target=t.target
                JOIN {table} p ON p.id=r.payment_id
                WHERE r.side=:side AND p.is_voided"""
    params = {"side": side}
    if as_of is not None:
        query += " AND s.effective_date<=:as_of"
        params["as_of"] = as_of.isoformat()
    return [
        (cid, date.fromisoformat(due), Decimal(cents) / 100)
        for cid, due, cents in db.execute(text(query), params)
    ]


def open_items(db, side, as_of=None):
    """Standalone ledger items still open at the migration snapshot, in home currency."""
    if not _installed(db, "desktop_open_item"):
        return []
    from datetime import date

    query = "SELECT contact_id, due_date, cents FROM desktop_open_item WHERE side=:side"
    params = {"side": side}
    if as_of is not None:
        query += " AND snapshot_date<=:as_of"
        params["as_of"] = as_of.isoformat()
    return reopened_items(db, side, as_of) + [
        (cid, date.fromisoformat(due), Decimal(cents) / 100)
        for cid, due, cents in db.execute(text(query), params)
    ]


def age(row, due, as_of, balance):
    days = (as_of - due).days
    column = (
        "current"
        if days <= 0
        else "over_30" if days <= 30 else "over_60" if days <= 60 else "over_90"
    )
    row[column] += balance
    row["total"] += balance


def managed_targets(db, side, as_of):
    """Transaction/contact pairs represented by the imported snapshot."""
    if not _installed(db, "desktop_managed_target"):
        return set()
    sql = (
        "SELECT transaction_id,contact_id FROM desktop_managed_target WHERE side=:side"
    )
    params = {"side": side}
    if as_of is not None:
        sql += " AND snapshot_date<=:as_of"
        params["as_of"] = as_of.isoformat()
    return {tuple(row) for row in db.execute(text(sql), params)}
