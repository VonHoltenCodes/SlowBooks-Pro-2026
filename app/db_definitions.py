"""The one definition of each figure the books derive (#1843).

What an invoice still owes, what is left of a credit, what a customer owes,
an account's balance, an item's count: each is worked out from other rows,
and each used to be worked out again by every screen that showed it. Here
each has ONE definition, a view in the company's own database, and the
screens read that. See docs/design/one-definition.md.

The triggers that keep the figures stored on the rows in step with these
views are in app/db_triggers.py; they are installed and taken out here, with
the views.

The views are not part of the migration history. `alembic` drops them before
it changes a schema and puts them back once the schema is this build's
(migrations/env.py): on SQLite a migration rebuilds a table by copying,
dropping and renaming it, and the rename fails while a view names a table
that is not there. `create_all` puts them in too (`register`, below), which
is how the app's start-up and every other company a server opens get them.

Every figure is the accrual reading, in home currency unless it says it is
in the document's own. A void document's figures are zero. One row per
document or contact, keyed by its id, and each is read by id through
indexes, so one row costs a few lookups and not a scan.

Written with subqueries, EXISTS and CASE only: no window function and no
common table expression, so any SQLite 3 the app can open reads them, as does
every PostgreSQL it supports.
"""

from __future__ import annotations

import functools
import hashlib
import re

from sqlalchemy import (
    BigInteger,
    Boolean,
    Column,
    Date,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    event,
    inspect,
    text,
)

PREFIX = "sbp_"

# ── what a query reads ───────────────────────────────────────────────────
# Kept apart from the models' metadata: create_all and alembic's autogenerate
# must not take a view for a table.

view_metadata = MetaData()


def _money(name: str) -> Column:
    return Column(name, Numeric(15, 2))


def _view(name: str, *columns: Column) -> Table:
    return Table(name, view_metadata, *columns)


invoice_settlement = _view(
    "sbp_invoice_settlement",
    Column("invoice_id", Integer, primary_key=True),
    Column("customer_id", Integer),
    _money("total"),
    _money("retainage_held"),
    _money("retainage_released"),
    _money("payments_applied"),
    _money("payments_returned"),
    _money("credits_applied"),
    _money("amount_paid"),
    _money("balance_due"),
    _money("home_balance_due"),
)
bill_settlement = _view(
    "sbp_bill_settlement",
    Column("bill_id", Integer, primary_key=True),
    Column("vendor_id", Integer),
    _money("total"),
    _money("retainage_held"),
    _money("retainage_released"),
    _money("payments_applied"),
    _money("credits_applied"),
    _money("amount_paid"),
    _money("balance_due"),
    _money("home_balance_due"),
)
credit_memo_remaining = _view(
    "sbp_credit_memo_remaining",
    Column("credit_memo_id", Integer, primary_key=True),
    Column("customer_id", Integer),
    _money("total"),
    _money("amount_applied"),
    _money("amount_refunded"),
    _money("balance_remaining"),
)
vendor_credit_remaining = _view(
    "sbp_vendor_credit_remaining",
    Column("vendor_credit_id", Integer, primary_key=True),
    Column("vendor_id", Integer),
    _money("total"),
    _money("amount_applied"),
    _money("balance_remaining"),
)
payment_remaining = _view(
    "sbp_payment_remaining",
    Column("payment_id", Integer, primary_key=True),
    Column("customer_id", Integer),
    _money("amount"),
    _money("amount_applied"),
    _money("amount_refunded"),
    _money("unapplied"),
    _money("home_unapplied"),
)
bill_payment_remaining = _view(
    "sbp_bill_payment_remaining",
    Column("bill_payment_id", Integer, primary_key=True),
    Column("vendor_id", Integer),
    _money("amount"),
    _money("amount_applied"),
    _money("unapplied"),
    _money("home_unapplied"),
)
receivable_line = _view(
    "sbp_receivable_line",
    Column("transaction_line_id", Integer, primary_key=True),
    Column("transaction_id", Integer),
    Column("customer_id", Integer),
    _money("amount"),
    _money("applied"),
    _money("remaining"),
)
payable_line = _view(
    "sbp_payable_line",
    Column("transaction_line_id", Integer, primary_key=True),
    Column("transaction_id", Integer),
    Column("vendor_id", Integer),
    _money("amount"),
    _money("applied"),
    _money("remaining"),
)
customer_balance = _view(
    "sbp_customer_balance",
    Column("customer_id", Integer, primary_key=True),
    _money("open_invoices"),
    _money("open_credits"),
    _money("unapplied_payments"),
    _money("journal_lines"),
    _money("balance"),
)
vendor_balance = _view(
    "sbp_vendor_balance",
    Column("vendor_id", Integer, primary_key=True),
    _money("open_bills"),
    _money("open_credits"),
    _money("unapplied_payments"),
    _money("journal_lines"),
    _money("balance"),
)
account_balance = _view(
    "sbp_account_balance",
    Column("account_id", Integer, primary_key=True),
    _money("debits"),
    _money("credits"),
    _money("balance"),
)
item_on_hand = _view(
    "sbp_item_on_hand",
    Column("item_id", Integer, primary_key=True),
    Column("quantity", Numeric(14, 4)),
)


# ── the cash reading (#1843, stage three): see "the cash reading" below ──
cash_settlement = _view(
    "sbp_cash_settlement",
    Column("kind", String(20)),
    Column("document_id", Integer),
    Column("entry_id", Integer),
    Column("date", Date),
    Column("cents", BigInteger),
)
cash_unapplied = _view(
    "sbp_cash_unapplied",
    Column("side", String(10)),
    Column("entry_id", Integer),
    Column("cents", BigInteger),
)
cash_recognized = _view(
    "sbp_cash_recognized",
    Column("kind", String(20)),
    Column("document_id", Integer),
    Column("entry_id", Integer),
    Column("account_id", Integer),
    Column("class_id", Integer),
    Column("job_id", Integer),
    Column("cost_code_id", Integer),
    Column("cost_type", String(20)),
    Column("function", String(20)),
    Column("ord", BigInteger),
    Column("cents", BigInteger),
)
cash_ledger = _view(
    "sbp_cash_ledger",
    Column("id", BigInteger, primary_key=True),
    Column("transaction_id", Integer),
    Column("account_id", Integer),
    _money("debit"),
    _money("credit"),
    Column("description", String(300)),
    Column("job_id", Integer),
    Column("class_id", Integer),
    Column("cost_code_id", Integer),
    Column("customer_id", Integer),
    Column("cost_type", String(20)),
    Column("equipment_id", Integer),
    Column("function", String(20)),
    Column("is_billable", Boolean),
    Column("billed_invoice_line_id", Integer),
    Column("cleared", Boolean),
    Column("reconciliation_id", Integer),
    Column("deposit_transaction_id", Integer),
    Column("deposit_position", Integer),
    Column("basis", String(10)),
    Column("recognizes_invoice_id", Integer),
    Column("recognizes_bill_id", Integer),
)


def before_reading(db) -> None:
    """Say, before a session reads a view on PostgreSQL, that this query is
    not worth compiling: the planner prices one lookup per document as a long
    query and spends seconds compiling what runs in a fraction of one. For
    the rest of the transaction only."""
    if db.get_bind().dialect.name == "postgresql":
        db.execute(text("SET LOCAL jit = off"))


# ── the SQL ──────────────────────────────────────────────────────────────


def _home(dialect: str, amount: str, rate: str) -> str:
    """`amount` (two decimals) in home currency at a document's booked rate,
    to the cent, a half cent away from zero: contact_balances.home_amount.
    No rate, or a rate of zero, is one.

    PostgreSQL keeps exact decimals. SQLite keeps both as floating point, so
    there it is worked in whole cents and hundred-millionths, the places the
    columns hold: 0.5 of a cent must round as it does on paper."""
    if dialect == "postgresql":
        return f"ROUND({amount} * COALESCE(NULLIF({rate}, 0), 1), 2)"
    cents = f"CAST(ROUND({amount} * 100) AS INTEGER)"
    scaled = f"CAST(ROUND({rate} * 100000000) AS INTEGER)"
    return (
        f"(CASE WHEN COALESCE({rate}, 0) IN (0, 1) THEN {amount} "
        f"ELSE (CASE WHEN {amount} < 0 THEN -1 ELSE 1 END) * "
        f"ROUND(((ABS({cents}) * {scaled} + 50000000) / 100000000) / 100.0, 2) END)"
    )


def _sum(what: str, source: str) -> str:
    """One document's rows added up; none is zero."""
    return f"COALESCE((SELECT SUM({what}) FROM {source}), 0)"


# a stored yes/no that may be empty: `is not true` reads empty as no
_NOT_VOIDED = "({0}.is_voided IS NULL OR NOT {0}.is_voided)"


def _returned(payment_id: str) -> str:
    """The bank sent the payment back and the return stands (#1841)."""
    return (
        "EXISTS (SELECT 1 FROM transactions rt "
        f"WHERE rt.source_type = 'payment_return' AND rt.source_id = {payment_id} "
        "AND NOT EXISTS (SELECT 1 FROM transactions rv "
        "WHERE rv.source_type = 'payment_return_void' AND rv.source_id = rt.id))"
    )


def _refunded(kind: str, document_id: str) -> str:
    """What was paid back of a payment or credit memo (#1840): the money's
    own lines of its standing refunds."""
    return _sum(
        "fl.credit",
        "transactions ft JOIN transaction_lines fl ON fl.transaction_id = ft.id "
        f"WHERE ft.source_type = '{kind}' AND ft.source_id = {document_id} "
        "AND fl.basis = 'both' AND fl.credit > 0 "
        "AND NOT EXISTS (SELECT 1 FROM transactions fv "
        f"WHERE fv.source_type = '{kind}_void' AND fv.source_id = ft.id)",
    )


def _status(alias: str) -> str:
    """A document's status as text: PostgreSQL holds an enum type, which
    compares with none but its own words."""
    return f"COALESCE(CAST({alias}.status AS VARCHAR(20)), '')"


def _quoted(values) -> str:
    return ", ".join(f"'{v}'" for v in sorted(values))


def _voided_entries() -> str:
    """The ids of the entries a void reversed, by the two conventions
    services/voids.py keeps (#448); read from its lists, so a void type
    classified there is one here."""
    from app.services.voids import DOCUMENT_KEYED_VOIDS, TRANSACTION_KEYED_VOIDS

    by_table: dict[str, list[str]] = {}
    for void_type, (model, _id, _txn) in DOCUMENT_KEYED_VOIDS.items():
        by_table.setdefault(model.__tablename__, []).append(void_type)
    parts = [
        "SELECT source_id AS transaction_id FROM transactions "
        f"WHERE source_type IN ({_quoted(TRANSACTION_KEYED_VOIDS)}) "
        "AND source_id IS NOT NULL"
    ]
    for table, void_types in sorted(by_table.items()):
        parts.append(
            "SELECT d.transaction_id FROM transactions v "
            f"JOIN {table} d ON d.id = v.source_id "
            f"WHERE v.source_type IN ({_quoted(void_types)}) "
            "AND d.transaction_id IS NOT NULL"
        )
    return " UNION ALL ".join(parts)


def _control_line(side: dict, number: str, documents, amount: str, party: str) -> str:
    """Each line on a control account that names a contact, is not the posting
    of one of its documents and is not voided (control_journal_lines), signed
    as the account grows, with what payments that stand settled of it (#1288).
    A payment the bank returned settles nothing."""
    from app.services.control_accounts import expected_type

    s = side
    not_documents = " AND ".join(
        f"COALESCE(t.source_type, '') NOT LIKE '{d.replace('_', '!_')}%' ESCAPE '!'"
        for d in documents
    )
    live = _NOT_VOIDED.format("p")
    if s["returns"]:
        live = f"{live} AND NOT {_returned('p.id')}"
    settled = _sum(
        "la.amount",
        f"{s['ledger']} la JOIN {s['payments']} p ON p.id = la.{s['payment_id']} "
        f"WHERE la.transaction_line_id = l.id AND {live}",
    )
    return (
        f"SELECT l.id AS transaction_line_id, l.transaction_id, {party} AS {s['party']}, "
        f"{amount} AS amount, {settled} AS applied, {amount} - {settled} AS remaining "
        "FROM transaction_lines l JOIN transactions t ON t.id = l.transaction_id "
        # "+ 0" keeps the contact's own index in use: read by the account,
        # each contact would go through every line on Accounts Receivable
        "JOIN accounts a ON a.id = l.account_id + 0 "
        f"WHERE {party} IS NOT NULL AND a.account_number = '{number}' "
        f"AND a.account_type = '{expected_type(number).upper()}' "
        f"AND l.basis <> 'cash' AND {not_documents} "
        "AND COALESCE(t.source_type, '') NOT LIKE '%!_void' ESCAPE '!' "
        f"AND t.id NOT IN ({_voided_entries()})"
    )


def _settlement(dialect: str, side: dict) -> str:
    """What is still owed on an invoice or a bill: its total, less the
    retainage it holds back, less the payments and credits applied to it. An
    invoice bills the retainage it releases on top of its total, so that is
    added; a release bill's total IS what it releases, so there it is only
    told. A payment the bank returned is no payment."""
    doc, s = side["table"], side

    def home(amount: str) -> str:
        return _home(dialect, amount, "d.exchange_rate")

    paid = (
        f"{s['allocations']} pa JOIN {s['payments']} p ON p.id = pa.{s['payment_id']} "
        f"WHERE pa.{s['id']} = d.id AND {_NOT_VOIDED.format('p')}"
    )
    returned = ""
    if s["returns"]:
        returned = _sum("pa.amount", f"{paid} AND {_returned('p.id')}")
        paid = f"{paid} AND NOT {_returned('p.id')}"
    credited = (
        f"{s['applications']} ca JOIN {s['credits']} c ON c.id = ca.{s['credit_id']} "
        f"WHERE ca.{s['id']} = d.id AND {_status('c')} <> 'VOID'"
    )
    due = "x.total - x.retainage_held"
    home_released = ""
    if s["released_on_top"]:
        due += " + x.retainage_released"
        home_released = f"+ {home('COALESCE(d.retainage_released, 0)')} "
    nothing = f"x.status {s['not_owed']}"
    returned_inner = f"{returned} AS payments_returned, " if returned else ""
    returned_outer = "ROUND(x.payments_returned, 2) AS payments_returned, "
    return (
        f"SELECT x.id AS {s['id']}, x.{s['party']}, x.total, x.retainage_held, "
        "x.retainage_released, "
        "ROUND(x.payments_applied, 2) AS payments_applied, "
        f"{returned_outer if returned else ''}"
        "ROUND(x.credits_applied, 2) AS credits_applied, "
        "ROUND(x.payments_applied + x.credits_applied, 2) AS amount_paid, "
        f"CASE WHEN {nothing} THEN 0 ELSE "
        f"ROUND({due} - x.payments_applied - x.credits_applied, 2) END AS balance_due, "
        f"CASE WHEN {nothing} THEN 0 ELSE "
        "ROUND(x.home_billed - x.home_paid - x.credits_applied, 2) END "
        "AS home_balance_due "
        f"FROM (SELECT d.id, d.{s['party']}, {_status('d')} AS status, "
        "COALESCE(d.total, 0) AS total, "
        "COALESCE(d.retainage_held, 0) AS retainage_held, "
        "COALESCE(d.retainage_released, 0) AS retainage_released, "
        f"{home('COALESCE(d.total, 0)')} - {home('COALESCE(d.retainage_held, 0)')} "
        f"{home_released}AS home_billed, "
        f"{_sum('pa.amount', paid)} AS payments_applied, "
        # each payment relieved the control account at the document's own rate
        f"{_sum(home('pa.amount'), paid)} AS home_paid, "
        f"{returned_inner}"
        f"{_sum('ca.amount', credited)} AS credits_applied "
        f"FROM {doc} d) x"
    )


_INVOICES = {
    "table": "invoices",
    "id": "invoice_id",
    "party": "customer_id",
    "allocations": "payment_allocations",
    "ledger": "payment_ledger_applications",
    "ledger_line": "sbp_receivable_line",
    "payments": "payments",
    "payment_id": "payment_id",
    "applications": "credit_applications",
    "credits": "credit_memos",
    "credit_id": "credit_memo_id",
    "returns": True,
    "released_on_top": True,
    # a draft of either is not in the books, so nothing is owed on it
    "not_owed": "IN ('VOID', 'DRAFT')",
}
_BILLS = {
    "table": "bills",
    "id": "bill_id",
    "party": "vendor_id",
    "allocations": "bill_payment_allocations",
    "ledger": "bill_payment_ledger_applications",
    "ledger_line": "sbp_payable_line",
    "payments": "bill_payments",
    "payment_id": "bill_payment_id",
    "applications": "vendor_credit_applications",
    "credits": "vendor_credits",
    "credit_id": "vendor_credit_id",
    "returns": False,
    "released_on_top": False,
    "not_owed": "IN ('VOID', 'DRAFT')",
}


def _credit(side: dict, refunds: str) -> str:
    """What is left of a credit memo or vendor credit: its total, less what
    was applied to documents that stand, less what was paid back."""
    s = side
    applied = _sum(
        "ca.amount",
        f"{s['applications']} ca JOIN {s['table']} i ON i.id = ca.{s['id']} "
        f"WHERE ca.{s['credit_id']} = d.id AND {_status('i')} <> 'VOID'",
    )
    refunded_inner = f"{refunds} AS amount_refunded, " if refunds else ""
    refunded_outer = (
        "ROUND(x.amount_refunded, 2) AS amount_refunded, " if refunds else ""
    )
    less = " - x.amount_refunded" if refunds else ""
    return (
        f"SELECT x.id AS {s['credit_id']}, x.{s['party']}, x.total, "
        f"ROUND(x.amount_applied, 2) AS amount_applied, {refunded_outer}"
        "CASE WHEN x.status = 'VOID' THEN 0 "
        f"ELSE ROUND(x.total - x.amount_applied{less}, 2) END AS balance_remaining "
        f"FROM (SELECT d.id, d.{s['party']}, {_status('d')} AS status, "
        f"COALESCE(d.total, 0) AS total, {refunded_inner}"
        f"{applied} AS amount_applied FROM {s['credits']} d) x"
    )


def _on_ledger(side: dict, only: str = "") -> str:
    """What of a payment is applied to journal lines that stand (#1288)."""
    s = side
    return _sum(
        "la.amount",
        f"{s['ledger']} la JOIN {s['ledger_line']} jl "
        "ON jl.transaction_line_id = la.transaction_line_id "
        f"WHERE la.{s['payment_id']} = p.id{only}",
    )


def _payment(dialect: str, side: dict, refunds: str) -> str:
    """What is left of a payment: its amount, less what was applied to
    documents and journal lines that stand, less what was paid back. Nothing is left of a void
    one, or of one the bank returned. One applied for more than it came to
    (an import can) has nothing left; it is not owed back."""
    s = side
    applied = _sum(
        "pa.amount",
        f"{s['allocations']} pa JOIN {s['table']} i ON i.id = pa.{s['id']} "
        f"WHERE pa.{s['payment_id']} = p.id AND {_status('i')} <> 'VOID'",
    )
    live = _NOT_VOIDED.format("p")
    if s["returns"]:
        live = f"{live} AND NOT {_returned('p.id')}"
    left = "ROUND(x.amount - x.amount_applied, 2)"
    unapplied = f"(CASE WHEN x.live = 1 AND {left} > 0 THEN {left} ELSE 0 END" + (
        " - CASE WHEN x.live = 1 THEN x.amount_refunded ELSE 0 END)" if refunds else ")"
    )
    refunded_inner = f"{refunds} AS amount_refunded, " if refunds else ""
    refunded_outer = (
        "ROUND(x.amount_refunded, 2) AS amount_refunded, " if refunds else ""
    )
    return (
        f"SELECT x.id AS {s['payment_id']}, x.{s['party']}, x.amount, "
        f"ROUND(x.amount_applied, 2) AS amount_applied, {refunded_outer}"
        f"ROUND({unapplied}, 2) AS unapplied, "
        f"{_home(dialect, f'ROUND({unapplied}, 2)', 'x.exchange_rate')} "
        "AS home_unapplied "
        f"FROM (SELECT p.id, p.{s['party']}, p.exchange_rate, "
        f"COALESCE(p.amount, 0) AS amount, {refunded_inner}"
        f"{applied} + {_on_ledger(s)} AS amount_applied, "
        f"CASE WHEN {live} THEN 1 ELSE 0 END AS live "
        f"FROM {s['payments']} p) x"
    )


def _contact(table: str, party: str, documents: str, parts: dict) -> str:
    inner = ", ".join(
        f"{_sum(f'v.{column}', f'{view} v WHERE v.{party} = c.id')} AS {name}"
        for name, (view, column) in parts.items()
    )
    return (
        f"SELECT x.id AS {party}, "
        + ", ".join(f"ROUND(x.{n}, 2) AS {n}" for n in parts)
        + f", ROUND(x.{documents} - x.open_credits - x.unapplied_payments "
        "+ x.journal_lines, 2) AS balance "
        f"FROM (SELECT c.id, {inner} FROM {table} c) x"
    )


def definitions(dialect: str) -> dict[str, str]:
    """{view: its SELECT}, in the order they are made: a contact's balance
    reads the settlements."""
    from app.services.control_accounts import PAYABLE, RECEIVABLE
    from app.services.control_journal_lines import AP_DOCUMENTS, AR_DOCUMENTS

    return {
        "sbp_invoice_settlement": _settlement(dialect, _INVOICES),
        "sbp_bill_settlement": _settlement(dialect, _BILLS),
        "sbp_credit_memo_remaining": _credit(
            _INVOICES, _refunded("credit_memo_refund", "d.id")
        ),
        "sbp_vendor_credit_remaining": _credit(_BILLS, ""),
        "sbp_receivable_line": _control_line(
            _INVOICES,
            RECEIVABLE,
            AR_DOCUMENTS,
            "(l.debit - l.credit)",
            "l.customer_id",  # the line's own customer (#606)
        ),
        "sbp_payable_line": _control_line(
            _BILLS,
            PAYABLE,
            AP_DOCUMENTS,
            "(l.credit - l.debit)",
            # the entry's vendor (#491): a ledger line names none of its own
            "t.vendor_id",
        ),
        "sbp_payment_remaining": _payment(
            dialect, _INVOICES, _refunded("payment_refund", "p.id")
        ),
        "sbp_bill_payment_remaining": _payment(dialect, _BILLS, ""),
        "sbp_customer_balance": _contact(
            "customers",
            "customer_id",
            "open_invoices",
            {
                "open_invoices": ("sbp_invoice_settlement", "home_balance_due"),
                "open_credits": ("sbp_credit_memo_remaining", "balance_remaining"),
                "unapplied_payments": ("sbp_payment_remaining", "home_unapplied"),
                "journal_lines": ("sbp_receivable_line", "remaining"),
            },
        ),
        "sbp_vendor_balance": _contact(
            "vendors",
            "vendor_id",
            "open_bills",
            {
                "open_bills": ("sbp_bill_settlement", "home_balance_due"),
                "open_credits": ("sbp_vendor_credit_remaining", "balance_remaining"),
                "unapplied_payments": ("sbp_bill_payment_remaining", "home_unapplied"),
                "journal_lines": ("sbp_payable_line", "remaining"),
            },
        ),
        "sbp_account_balance": (
            "SELECT x.id AS account_id, ROUND(x.debits, 2) AS debits, "
            "ROUND(x.credits, 2) AS credits, "
            # the side the account grows on: accounting.natural_delta
            "CASE WHEN x.account_type IN ('ASSET', 'EXPENSE', 'COGS') "
            "THEN ROUND(x.debits - x.credits, 2) "
            "ELSE ROUND(x.credits - x.debits, 2) END AS balance "
            "FROM (SELECT a.id, a.account_type, "
            + _sum(
                "l.debit",
                "transaction_lines l WHERE l.account_id = a.id AND l.basis <> 'cash'",
            )
            + " AS debits, "
            + _sum(
                "l.credit",
                "transaction_lines l WHERE l.account_id = a.id AND l.basis <> 'cash'",
            )
            + " AS credits FROM accounts a) x"
        ),
        "sbp_item_on_hand": (
            "SELECT i.id AS item_id, ROUND("
            + _sum("m.quantity", "inventory_movements m WHERE m.item_id = i.id")
            + ", 4) AS quantity FROM items i"
        ),
        **cash_definitions(dialect),
    }


# ── the cash reading ─────────────────────────────────────────────────────
#
# What the ledger says on the cash basis, worked out from the same documents
# and settlements the accrual reading has (docs/design/one-definition.md,
# "Stage three", and docs/design/cash-basis.md for the rules). Nothing in it
# is read from a cash line the app wrote.
#
# The one idea: by any day, the cash basis has recognized of a document its
# own income, tax, cost or expense lines, prorated to what had been settled
# of it by then. A settlement recognizes the difference it makes.
#
#   sbp_cash_settlement    what settled each document, entry by entry
#   sbp_cash_release       whose held retainage each release gives back
#   sbp_cash_own_line      each such document's own lines, netted
#   sbp_cash_document_line what a document has to recognize, line by line
#   sbp_cash_recognized    what each settlement recognized, line by line
#   sbp_cash_unapplied     money received or paid on no document yet
#   sbp_cash_ledger        the reading: the columns of transaction_lines
#
# Amounts are whole cents, credits positive. These use window functions, and
# the release view a recursive common table expression over a small JSON
# array: SQLite 3.38 or later (3.25 for the windows, 3.38 for JSON always
# being built in), and any PostgreSQL the app supports.

_ACCRUAL_KEYS = {
    "invoice": ("invoice", "invoice_edit", "late_fee"),
    "bill": ("bill", "bill_edit"),
    "credit_memo": ("credit_memo",),
}
# The entries whose cash lines this works out. A cash line in any other entry
# was entered by a person (a journal entry made for the cash basis only): it
# is the only record of itself and is read as it stands.
CASH_DERIVED_SOURCES = (
    "payment",
    "payment_void",
    "payment_return",
    "payment_return_void",
    "payment_refund",
    "payment_refund_void",
    "bill_payment",
    "bill_payment_void",
    "credit_memo",
    "credit_memo_void",
    "credit_memo_refund",
    "credit_memo_refund_void",
    "vendor_credit",
    "vendor_credit_void",
)
CASH_DIMENSIONS = ("class_id", "job_id", "cost_code_id", "cost_type", "function")
# derived lines are numbered above every line on file and below what a
# JavaScript number holds: 2^52 + entry * 2^20 + the line's place in it
LINE_ID_BASE = 4503599627370496
_LINE_ID_STEP = 1048576


def _cents(dialect: str, amount: str) -> str:
    kind = "BIGINT" if dialect == "postgresql" else "INTEGER"
    return f"CAST(ROUND({amount} * 100) AS {kind})"


def _whole(dialect: str, total: str) -> str:
    """A sum of cents as a whole number (PostgreSQL sums integers to a
    numeric)."""
    return f"CAST({total} AS {'BIGINT' if dialect == 'postgresql' else 'INTEGER'})"


def _dollars(dialect: str, cents: str) -> str:
    if dialect == "postgresql":
        return f"ROUND({cents} / 100.0, 2)"
    return f"({cents} / 100.0)"


def _share(dialect: str, cents: str, part: str, whole: str) -> str:
    """`cents` * `part` / `whole` to the cent, a half cent away from zero,
    whatever their signs; zero when `whole` is. Exact: SQLite's integers are
    64 bits, so there the multiplication is done in two steps, which holds
    for documents up to $46 billion."""
    a, p, t = f"ABS({cents})", f"ABS({part})", f"ABS({whole})"
    if dialect == "postgresql":
        size = f"CAST(DIV(2::numeric * {a} * {p} + {t}, 2::numeric * {t}) AS BIGINT)"
    else:
        rest = f"(({a} * ({p} / 1000000)) % {t} * 1000000 + {a} * ({p} % 1000000))"
        size = (
            f"(({a} * ({p} / 1000000)) / {t} * 1000000 + {rest} / {t} "
            f"+ CASE WHEN 2 * ({rest} % {t}) >= {t} THEN 1 ELSE 0 END)"
        )
    return (
        f"CASE WHEN {whole} = 0 THEN 0 WHEN {part} = {whole} THEN {cents} ELSE "
        f"CASE WHEN ({cents} < 0) <> (({part} < 0) <> ({whole} < 0)) "
        f"THEN -1 ELSE 1 END * {size} END"
    )


def _prorated(dialect: str, source: str, over: str) -> str:
    """`source` with a `share` beside each line: `cents` prorated by `part`
    out of `whole`, the lines of one `over` adding up to `part` exactly. The
    odd cent goes on the largest share, the first by `ord` of equal ones;
    when every share rounds to nothing there is none (`largest` is 0)."""
    return (
        "SELECT z.*, "
        + _whole(
            dialect,
            "z.rounded + CASE WHEN z.place = 1 AND z.largest > 0 "
            "THEN z.part - z.placed ELSE 0 END",
        )
        + " AS share FROM ("
        f"SELECT y.*, SUM(y.rounded) OVER (PARTITION BY {over}) AS placed, "
        f"MAX(ABS(y.rounded)) OVER (PARTITION BY {over}) AS largest, "
        f"ROW_NUMBER() OVER (PARTITION BY {over} "
        "ORDER BY ABS(y.rounded) DESC, y.ord) AS place FROM ("
        f"SELECT x.*, {_share(dialect, 'x.cents', 'x.part', 'x.whole')} AS rounded "
        f"FROM ({source}) x) y) z"
    )


def _standing_entry(kind: str, alias: str) -> str:
    """An entry of `kind` no void entry reversed (customer_refunds.standing)."""
    return (
        f"{alias}.source_type = '{kind}' AND NOT EXISTS (SELECT 1 FROM transactions "
        f"{alias}v WHERE {alias}v.source_type = '{kind}_void' "
        f"AND {alias}v.source_id = {alias}.id)"
    )


def _imported_invoices() -> str:
    """The invoices whose income an old QuickBooks Online ledger import
    posted, while that posting stands: it counts on both bases already, so
    what pays them recognizes nothing (qbo_documents.import_posting)."""
    from app.services.qbo_documents import REVERSALS

    return (
        "SELECT i.id FROM invoices i "
        "JOIN qbo_mappings m ON m.slowbooks_id = i.id "
        "AND m.entity_type IN ('invoice', 'sales_receipt') "
        "JOIN (SELECT LOWER(REPLACE(q.qbo_id, ' ', '')) AS named, q.slowbooks_id "
        "FROM qbo_mappings q WHERE q.entity_type = 'ledger') g "
        "ON g.named = LOWER(REPLACE(m.entity_type, '_', '') || ':' || m.qbo_id) "
        "JOIN transactions gt ON gt.id = g.slowbooks_id "
        "WHERE i.transaction_id IS NULL AND NOT EXISTS (SELECT 1 FROM transactions gv "
        f"WHERE gv.source_type IN ({_quoted(REVERSALS)}) AND gv.source_id = gt.id)"
    )


def _cash_settlements(dialect: str) -> str:
    """Each entry that settled part of a document and what it settled, in
    home currency at the document's own rate: a payment's allocations, an
    early-payment discount, the bank's return of a payment (which takes its
    part back, on its own day) and a refund of a credit memo. Voided ones
    settle nothing."""

    def allocated(rate_of: str) -> str:
        return f"SUM({_cents(dialect, _home(dialect, 'pa.amount', rate_of))})"

    def discount(s: dict, original: str, taken_with: str, sign: str) -> str:
        where = f"AND c.{original} NOT IN ({_imported_invoices()}) " if not sign else ""
        return (
            f"SELECT '{s['kind']}', c.{original}, t.id, t.date, "
            f"{sign}{_cents(dialect, 'c.total')} FROM {s['credits']} c "
            "JOIN transactions t ON t.id = c.transaction_id "
            f"WHERE c.{taken_with} IS NOT NULL AND c.{original} IS NOT NULL {where}"
            f"AND {_status('c')} <> 'VOID'"
        )

    invoice, bill = {**_INVOICES, "kind": "invoice"}, {**_BILLS, "kind": "bill"}
    return " UNION ALL ".join(
        [
            "SELECT 'invoice' AS kind, pa.invoice_id AS document_id, "
            f"t.id AS entry_id, t.date AS date, {allocated('d.exchange_rate')} AS cents "
            "FROM payment_allocations pa JOIN payments p ON p.id = pa.payment_id "
            "JOIN transactions t ON t.id = p.transaction_id "
            "JOIN invoices d ON d.id = pa.invoice_id "
            f"WHERE {_NOT_VOIDED.format('p')} "
            f"AND pa.invoice_id NOT IN ({_imported_invoices()}) "
            "GROUP BY pa.invoice_id, t.id, t.date",
            "SELECT 'invoice', pa.invoice_id, rt.id, rt.date, "
            f"-{allocated('d.exchange_rate')} FROM transactions rt "
            "JOIN payments p ON p.id = rt.source_id AND p.transaction_id IS NOT NULL "
            "JOIN payment_allocations pa ON pa.payment_id = p.id "
            "JOIN invoices d ON d.id = pa.invoice_id "
            f"WHERE {_standing_entry('payment_return', 'rt')} "
            f"AND {_NOT_VOIDED.format('p')} "
            f"AND pa.invoice_id NOT IN ({_imported_invoices()}) "
            "GROUP BY pa.invoice_id, rt.id, rt.date",
            discount(invoice, "original_invoice_id", "discount_payment_id", ""),
            "SELECT 'bill', pa.bill_id, t.id, t.date, "
            f"-{allocated('d.exchange_rate')} FROM bill_payment_allocations pa "
            "JOIN bill_payments p ON p.id = pa.bill_payment_id "
            "JOIN transactions t ON t.id = p.transaction_id "
            "JOIN bills d ON d.id = pa.bill_id "
            f"WHERE {_NOT_VOIDED.format('p')} GROUP BY pa.bill_id, t.id, t.date",
            discount(bill, "original_bill_id", "discount_bill_payment_id", "-"),
            "SELECT 'credit_memo', ft.source_id, ft.id, ft.date, "
            f"-SUM({_cents(dialect, 'fl.credit')}) FROM transactions ft "
            "JOIN transaction_lines fl ON fl.transaction_id = ft.id "
            f"WHERE {_standing_entry('credit_memo_refund', 'ft')} "
            "AND fl.basis = 'both' AND fl.credit > 0 "
            "GROUP BY ft.source_id, ft.id, ft.date",
        ]
    )


def _cash_unapplied(dialect: str) -> str:
    """The part of a payment on no document, at the payment's own rate: what
    is still so today, so money applied later counts as applied on the day it
    came in. A return takes it back whole and a refund the part paid back.

    Money applied to a journal line (#1288) is not unapplied: the entry counts
    on the cash basis on its own date, so the payment has nothing of it to
    recognize. An entry that counts nothing itself on the cash basis (one that
    only moves a balance between customers or vendors, or an opening balance
    on the accrual basis only) leaves the money on no document here."""

    counted = (
        " AND EXISTS (SELECT 1 FROM transaction_lines ol "
        "WHERE ol.transaction_id = jl.transaction_id AND ol.basis = 'both' "
        f"AND ol.account_id NOT IN (COALESCE({_account('1100')}, 0), "
        f"COALESCE({_account('2000')}, 0)))"
    )

    def left(s: dict) -> str:
        applied = _sum(
            "pa.amount",
            f"{s['allocations']} pa JOIN {s['table']} i ON i.id = pa.{s['id']} "
            f"WHERE pa.{s['payment_id']} = p.id",
        )
        amount = (
            f"ROUND(COALESCE(p.amount, 0) - {applied} - {_on_ledger(s, counted)}, 2)"
        )
        return _cents(dialect, _home(dialect, amount, "p.exchange_rate"))

    live = f"p.transaction_id IS NOT NULL AND {_NOT_VOIDED.format('p')}"
    received = (
        f"SELECT p.id, p.transaction_id, {left(_INVOICES)} AS cents "
        f"FROM payments p WHERE {live}"
    )
    paid = (
        f"SELECT p.transaction_id, {left(_BILLS)} AS cents "
        f"FROM bill_payments p WHERE {live}"
    )
    return " UNION ALL ".join(
        [
            "SELECT 'income' AS side, u.transaction_id AS entry_id, u.cents AS cents "
            f"FROM ({received}) u WHERE u.cents > 0",
            f"SELECT 'income', rt.id, -u.cents FROM ({received}) u "
            "JOIN transactions rt ON rt.source_id = u.id "
            f"WHERE u.cents > 0 AND {_standing_entry('payment_return', 'rt')}",
            f"SELECT 'income', ft.id, -SUM({_cents(dialect, 'fl.credit')}) "
            "FROM transactions ft JOIN payments p ON p.id = ft.source_id "
            "JOIN transaction_lines fl ON fl.transaction_id = ft.id "
            f"WHERE {_standing_entry('payment_refund', 'ft')} AND {live} "
            "AND fl.basis = 'both' AND fl.credit > 0 GROUP BY ft.id",
            "SELECT 'expense', u.transaction_id, -u.cents "
            f"FROM ({paid}) u WHERE u.cents > 0",
        ]
    )


def _retained(kind: str) -> str:
    """The documents holding or releasing retainage, in cents of their own
    currency. A negative amount held is a release (cash_basis._retainage_of)."""
    table, group = ("invoices", "job_id") if kind == "invoice" else ("bills", "po_id")
    held, released = (
        "COALESCE(d.retainage_held, 0)",
        "COALESCE(d.retainage_released, 0)",
    )
    return (
        f"SELECT '{kind}' AS kind, d.id, d.{group} AS grp, d.exchange_rate, "
        f"{_status('d')} AS status, "
        f"CASE WHEN {held} > 0 THEN {held} ELSE 0 END AS held, "
        f"{released} - CASE WHEN {held} < 0 THEN {held} ELSE 0 END AS released "
        f"FROM {table} d WHERE {held} <> 0 OR {released} <> 0"
    )


def _cash_releases(dialect: str) -> str:
    """Whose held retainage each release gives back: on the owner's side the
    job's invoices, on the sub's the commitment's bills, oldest first. Each
    release takes from the documents held before it in proportion to what
    each still holds, to the cent, so what one release leaves is what the
    next draws on: one document after another, carrying the amounts still
    held as [[document, cents], ...]."""
    pg = dialect == "postgresql"
    start = "CAST('[]' AS JSONB)" if pg else "'[]'"

    def pots(of: str) -> str:
        if pg:
            return (
                "SELECT CAST(e.value ->> 0 AS BIGINT) AS id, "
                "CAST(e.value ->> 1 AS BIGINT) AS cents "
                f"FROM jsonb_array_elements({of}.pots) e"
            )
        return (
            "SELECT json_extract(e.value, '$[0]') AS id, "
            "json_extract(e.value, '$[1]') AS cents "
            f"FROM json_each({of}.pots) e"
        )

    gather = (
        "COALESCE(jsonb_agg(jsonb_build_array(k.id, k.cents) ORDER BY k.id), '[]')"
        if pg
        else "json_group_array(json_array(k.id, k.cents))"
    )

    def drawn(of: str) -> str:
        source = (
            f"SELECT h.id, h.cents, h.id AS ord, h.whole, CASE WHEN {of}.released < "
            f"h.whole THEN {of}.released ELSE h.whole END AS part "
            "FROM (SELECT g.id, g.cents, CAST(SUM(g.cents) OVER () AS "
            f"{'BIGINT' if pg else 'INTEGER'}) AS whole FROM ({pots(of)}) g) h"
        )
        return _prorated(dialect, source, "y.whole")

    after = (
        f"(SELECT {gather} FROM (SELECT w.id, w.cents - w.share AS cents "
        f"FROM ({drawn('s')}) w WHERE w.cents <> w.share "
        "UNION ALL SELECT s.id, s.held WHERE s.held > 0) k)"
    )
    live = "r.grp IS NOT NULL AND r.status NOT IN ('VOID', 'DRAFT')"
    docs = " UNION ALL ".join(
        f"SELECT r.kind, r.id, r.grp, {_cents(dialect, 'r.held')} AS held, "
        f"{_cents(dialect, 'r.released')} AS released, "
        "ROW_NUMBER() OVER (PARTITION BY r.grp ORDER BY r.id) AS n "
        f"FROM ({_retained(kind)}) r WHERE {live}"
        for kind in ("invoice", "bill")
    )
    if pg:
        shares = (
            "SELECT s.kind, s.id AS document_id, w.id AS holder_id, w.share AS cents "
            f"FROM steps s JOIN LATERAL ({drawn('s')}) w ON TRUE WHERE s.released > 0 AND w.share <> 0"
        )
    else:
        source = (
            "SELECT s.kind, s.id AS release_id, json_extract(e.value, '$[0]') AS id, "
            "json_extract(e.value, '$[1]') AS cents, json_extract(e.value, '$[0]') "
            "AS ord, s.released FROM steps s, json_each(s.pots) e WHERE s.released > 0"
        )
        source = (
            "SELECT h.*, CASE WHEN h.released < h.whole THEN h.released "
            "ELSE h.whole END AS part FROM (SELECT g.*, SUM(g.cents) OVER "
            f"(PARTITION BY g.kind, g.release_id) AS whole FROM ({source}) g) h"
        )
        shares = (
            "SELECT w.kind, w.release_id AS document_id, w.id AS holder_id, "
            f"w.share AS cents FROM ({_prorated(dialect, source, 'y.kind, y.release_id')}) w "
            "WHERE w.share <> 0"
        )
    return (
        f"WITH RECURSIVE docs AS ({docs}), steps AS ("
        f"SELECT d.kind, d.id, d.grp, d.held, d.released, d.n, {start} AS pots "
        "FROM docs d WHERE d.n = 1 UNION ALL "
        f"SELECT d.kind, d.id, d.grp, d.held, d.released, d.n, {after} "
        "FROM steps s JOIN docs d ON d.kind = s.kind AND d.grp = s.grp "
        f"AND d.n = s.n + 1) {shares}"
    )


def _account(number: str) -> str:
    """The id of a control account: number and type (control_accounts)."""
    from app.services.control_accounts import expected_type

    return (
        f"(SELECT MIN(ca.id) FROM accounts ca WHERE ca.account_number = '{number}' "
        f"AND ca.account_type = '{expected_type(number).upper()}')"
    )


def _role_account(role: str) -> str:
    """The id of an account the app makes on first need: the one recorded,
    else the one carrying its first name (system_accounts.find)."""
    from app.services import system_accounts

    spec = system_accounts.roles()[role]
    name = spec.name.replace("'", "''")
    return (
        "COALESCE((SELECT MIN(ra.id) FROM accounts ra JOIN settings rs "
        f"ON rs.key = '{system_accounts.setting_key(role)}' "
        "AND rs.value = CAST(ra.id AS VARCHAR(20))), "
        f"(SELECT ra.id FROM accounts ra WHERE ra.name = '{name}' ORDER BY "
        f"CASE WHEN ra.account_type = '{spec.account_type.name}' THEN 0 ELSE 1 END, "
        "ra.id LIMIT 1))"
    )


def _own_entry(table: str) -> str:
    """The entry a document names as its own although it was not posted as
    one (a program wrote it under another source): the document's all the
    same, or its income would count when it is dated and again when paid."""
    from app.services.cash_basis import ACCRUAL_SOURCE_TYPES

    return (
        f"SELECT o.transaction_id, o.id AS document_id FROM {table} o "
        "JOIN transactions ot ON ot.id = o.transaction_id "
        f"WHERE COALESCE(ot.source_type, '') NOT IN ({_quoted(ACCRUAL_SOURCE_TYPES)})"
    )


def _cash_own_lines(dialect: str) -> str:
    """The lines of each document that was settled or holds retainage, all
    but the control account's and the retainage account's, netted by account
    and dimensions. A late fee's are apart, with the entry it came in: it is
    part of the invoice from that day on."""
    columns = ("account_id", *CASH_DIMENSIONS)
    named = ", ".join(f"l.{d}" for d in columns)
    grouped = ", ".join(f"n.{d}" for d in columns)
    amount = f"{_cents(dialect, 'l.credit')} - {_cents(dialect, 'l.debit')}"
    late = "CASE WHEN t.source_type = 'late_fee' THEN t.id END"
    wanted = {
        "invoice": "SELECT pa.invoice_id FROM payment_allocations pa "
        f"UNION SELECT r.id FROM ({_retained('invoice')}) r",
        "bill": "SELECT pa.bill_id FROM bill_payment_allocations pa "
        f"UNION SELECT r.id FROM ({_retained('bill')}) r",
        "credit_memo": "SELECT ft.source_id FROM transactions ft "
        "WHERE ft.source_type = 'credit_memo_refund'",
    }
    control = {"invoice": "1100", "bill": "2000", "credit_memo": "1100"}
    # found by its number alone, as cash_basis._retainage_ids finds it
    held = {"invoice": "1150", "bill": "2050"}
    parts = []
    for kind, sources in _ACCRUAL_KEYS.items():
        keep = f"l.basis <> 'cash' AND l.account_id <> COALESCE({_account(control[kind])}, 0)"
        if kind in held:
            keep += (
                " AND l.account_id <> COALESCE((SELECT MIN(ha.id) FROM accounts ha "
                f"WHERE ha.account_number = '{held[kind]}'), 0)"
            )
        parts.append(
            f"SELECT '{kind}' AS kind, t.source_id AS document_id, {named}, "
            f"{late} AS late_entry, {amount} AS cents, l.id AS line_id "
            "FROM transactions t JOIN transaction_lines l ON l.transaction_id = t.id "
            f"WHERE t.source_type IN ({_quoted(sources)}) AND {keep} "
            f"AND t.source_id IN ({wanted[kind]})"
        )
        if kind in held:
            table = "invoices" if kind == "invoice" else "bills"
            parts.append(
                f"SELECT '{kind}', o.document_id, {named}, NULL, {amount}, l.id "
                f"FROM ({_own_entry(table)}) o "
                "JOIN transaction_lines l ON l.transaction_id = o.transaction_id "
                f"WHERE {keep} AND o.document_id IN ({wanted[kind]})"
            )
    return (
        f"SELECT n.kind, n.document_id, {grouped}, n.late_entry, "
        f"{_whole(dialect, 'SUM(n.cents)')} AS cents, MIN(n.line_id) AS ord "
        f"FROM ({' UNION ALL '.join(parts)}) n "
        f"GROUP BY n.kind, n.document_id, {grouped}, n.late_entry "
        "HAVING SUM(n.cents) <> 0"
    )


def _cash_document_lines(dialect: str) -> str:
    """What a document has to recognize as it is settled. Most: its own
    lines. An invoice holding retainage gives its sales tax whole and its
    other lines less the part held, since retainage is held on the work,
    before tax. A bill that only holds spreads what was paid over all of its
    lines, which comes to the same. A release adds the held part of the
    documents it gives back, on their accounts, jobs and codes
    (cash_basis.recognition_pool)."""
    columns = ", ".join(("account_id", *CASH_DIMENSIONS))
    named = ", ".join(f"o.{d}" for d in ("account_id", *CASH_DIMENSIONS))
    home = _cents(dialect, _home(dialect, "r.held", "r.exchange_rate"))
    back = _cents(
        dialect, _home(dialect, _dollars(dialect, "g.cents"), "h.exchange_rate")
    )
    kept = (
        "SELECT b.*, CASE WHEN ABS(b.hold) > ABS(b.whole) THEN 0 "
        "ELSE b.whole - b.hold END AS part FROM (SELECT c.*, r.hold "
        "FROM carry c JOIN special r ON r.kind = c.kind AND r.id = c.document_id) b"
    )
    given = (
        "SELECT c.*, g.document_id AS release_id, "
        f"CASE WHEN g.kind = 'bill' THEN -1 ELSE 1 END * {back} AS part "
        "FROM sbp_cash_release g JOIN carry c "
        "ON c.kind = g.kind AND c.document_id = g.holder_id "
        f"JOIN ({_retained('invoice')} UNION ALL {_retained('bill')}) h "
        "ON h.kind = g.kind AND h.id = g.holder_id"
    )
    # equal shares are told apart by order: the tax, the document's own
    # lines, then each released document's
    step = 1099511627776
    return (
        # the documents whose lines are not simply their own
        f"WITH special AS MATERIALIZED (SELECT r.kind, r.id, "
        f"CASE WHEN r.kind = 'bill' THEN -1 ELSE 1 END * {home} AS hold "
        f"FROM ({_retained('invoice')} UNION ALL {_retained('bill')}) r "
        "WHERE r.kind = 'invoice' OR r.released > 0), "
        f"sorted AS MATERIALIZED (SELECT o.kind, o.document_id, {named}, o.cents, o.ord, "
        "CASE WHEN o.kind = 'invoice' AND a.account_type = 'LIABILITY' "
        "THEN 1 ELSE 0 END AS entire FROM sbp_cash_own_line o "
        "JOIN accounts a ON a.id = o.account_id "
        f"JOIN ({_retained('invoice')} UNION ALL {_retained('bill')}) r "
        "ON r.kind = o.kind AND r.id = o.document_id), "
        f"carry AS MATERIALIZED (SELECT c.*, {_whole(dialect, 'SUM(c.cents) OVER (PARTITION BY c.kind, c.document_id)')} "
        "AS whole FROM sorted c WHERE c.entire = 0), "
        f"kept AS ({_prorated(dialect, kept, 'y.kind, y.document_id')}), "
        f"given AS ({_prorated(dialect, given, 'y.kind, y.release_id, y.document_id')}), "
        f"pool AS (SELECT e.kind, e.document_id, {columns}, e.cents, e.ord "
        "FROM sorted e JOIN special s ON s.kind = e.kind AND s.id = e.document_id "
        "WHERE e.entire = 1 "
        f"UNION ALL SELECT kind, document_id, {columns}, share, {step} + ord FROM kept "
        f"UNION ALL SELECT kind, release_id, {columns}, share, "
        f"{step} * (1 + document_id) + ord FROM given) "
        f"SELECT o.kind, o.document_id, {named}, o.late_entry, o.cents, o.ord "
        "FROM sbp_cash_own_line o LEFT JOIN special s "
        "ON s.kind = o.kind AND s.id = o.document_id WHERE s.id IS NULL "
        f"UNION ALL SELECT kind, document_id, {columns}, NULL, "
        f"{_whole(dialect, 'SUM(cents)')}, MIN(ord) FROM pool "
        f"GROUP BY kind, document_id, {columns} HAVING SUM(cents) <> 0"
    )


def _cash_recognized(dialect: str) -> str:
    """What each settlement recognized of its document: the document's lines
    prorated to what was settled by then, less the same as of the settlement
    before it. Settlements go in the order of their dates, and of entry on
    one day. So the shares of one settlement add up to it exactly, and a
    document settled whole has recognized each of its lines to the cent.

    A late fee counts from the settlements after it was charged, or from the
    one that settles more than the invoice came to without it. A document
    with nothing to recognize (an import that posted no lines, or a cent of
    many small lines) is recognized as money on no document.

    Entries in a closed period keep the lines they were filed with
    (cash_filing.py) and are not worked out here. What those lines recognized
    of a document comes first: the first settlement after the close takes the
    running total less what was filed, so what a change since then moved is
    recognized in the open period, and the document still comes out whole."""
    whole_int = "BIGINT" if dialect == "postgresql" else "INTEGER"
    dims = ("account_id", *CASH_DIMENSIONS)
    line_dims = ", ".join(f"l.{d}" for d in dims)
    filed = (
        f"SELECT s.kind, s.document_id, {line_dims}, MIN(l.id) AS ord, "
        + _whole(
            dialect,
            f"SUM({_cents(dialect, 'l.credit')} - {_cents(dialect, 'l.debit')})",
        )
        + " AS cents FROM sbp_cash_settlement s "
        "JOIN transactions e ON e.id = s.entry_id AND e.cash_lines_filed IS NOT NULL "
        "JOIN transaction_lines l ON l.transaction_id = e.id AND l.basis = 'cash' "
        "WHERE ((s.kind = 'invoice' AND l.recognizes_invoice_id = s.document_id) "
        "OR (s.kind = 'bill' AND l.recognizes_bill_id = s.document_id) "
        "OR s.kind = 'credit_memo') "
        f"AND l.account_id <> COALESCE({_account('1100')}, 0) "
        f"AND l.account_id <> COALESCE({_account('2000')}, 0) "
        f"GROUP BY s.kind, s.document_id, {line_dims}"
    )
    settled = (
        "SELECT v.kind, v.document_id, v.entry_id, v.date, COALESCE(b.cents, 0) + "
        "SUM(v.cents) OVER (PARTITION BY v.kind, v.document_id "
        "ORDER BY v.date, v.entry_id) AS part, "
        "ROW_NUMBER() OVER (PARTITION BY v.kind, v.document_id "
        "ORDER BY v.date, v.entry_id) AS nth FROM sbp_cash_settlement v "
        "JOIN transactions e ON e.id = v.entry_id AND e.cash_lines_filed IS NULL "
        "LEFT JOIN (SELECT kind, document_id, SUM(cents) AS cents FROM filed "
        "GROUP BY kind, document_id) b "
        "ON b.kind = v.kind AND b.document_id = v.document_id"
    )
    cells = (
        "SELECT v.kind, v.document_id, v.entry_id, v.date, "
        f"CAST(v.part AS {whole_int}) AS part, "
        + ", ".join(f"p.{d}" for d in dims)
        + ", p.ord, p.cents AS line_cents, p.late_entry, f.date AS late_date, "
        "SUM(CASE WHEN p.late_entry IS NULL THEN p.cents ELSE 0 END) OVER "
        "(PARTITION BY v.kind, v.document_id, v.entry_id) AS without_late "
        "FROM settled v LEFT JOIN sbp_cash_document_line p "
        "ON p.kind = v.kind AND p.document_id = v.document_id "
        "LEFT JOIN transactions f ON f.id = p.late_entry"
    )
    counted = (
        "SELECT b.*, CASE WHEN b.late_entry IS NULL OR b.late_date < b.date "
        "OR (b.late_date = b.date AND b.late_entry < b.entry_id) "
        "OR ABS(b.part) > ABS(b.without_late) THEN COALESCE(b.line_cents, 0) "
        f"ELSE 0 END AS cents FROM ({cells}) b"
    )
    source = (
        "SELECT n.*, CAST(SUM(n.cents) OVER (PARTITION BY n.kind, n.document_id, "
        f"n.entry_id) AS {whole_int}) AS whole FROM ({counted}) n"
    )
    states = _prorated(dialect, source, "y.kind, y.document_id, y.entry_id")
    before = "PARTITION BY q.kind, q.document_id, q.ord ORDER BY q.date, q.entry_id"
    named = ", ".join(f"q.{d}" for d in dims)
    lines = (
        f"SELECT q.kind, q.document_id, q.entry_id, {named}, q.ord, "
        f"q.share - LAG(q.share, 1, 0) OVER ({before}) AS cents FROM states q"
    )
    nothing = "CASE WHEN q.largest > 0 THEN 0 ELSE q.part END"
    fallback = (
        "SELECT q.kind, q.document_id, q.entry_id, "
        "CASE WHEN q.kind = 'bill' THEN "
        f"{_role_account('unapplied_cash_expense')} "
        f"ELSE {_role_account('unapplied_cash_income')} END, "
        + ", ".join("NULL" for _ in CASH_DIMENSIONS)
        + f", 0, {nothing} - LAG({nothing}, 1, 0) OVER (PARTITION BY q.kind, "
        "q.document_id ORDER BY q.date, q.entry_id) FROM states q WHERE q.place = 1"
    )
    filed_dims = ", ".join(f"f.{d}" for d in dims)
    taken = (
        f"SELECT v.kind, v.document_id, v.entry_id, {filed_dims}, f.ord, -f.cents "
        "FROM filed f JOIN settled v ON v.kind = f.kind "
        "AND v.document_id = f.document_id AND v.nth = 1"
    )
    netted = ", ".join(f"r.{d}" for d in ("kind", "document_id", "entry_id", *dims))
    return (
        f"WITH filed AS MATERIALIZED ({filed}), settled AS MATERIALIZED ({settled}), states AS MATERIALIZED ({states}) "
        f"SELECT {netted}, MIN(r.ord) AS ord, "
        f"{_whole(dialect, 'SUM(r.cents)')} AS cents "
        f"FROM ({lines} UNION ALL {fallback} UNION ALL {taken}) r "
        f"WHERE r.cents <> 0 GROUP BY {netted} HAVING SUM(r.cents) <> 0"
    )


def _cash_ledger(dialect: str) -> str:
    """The ledger on the cash basis, in the columns of transaction_lines:

    - the lines that count on both bases, an entry of an invoice, bill or
      credit's own never among them, tagged or not;
    - the cash lines a person entered;
    - the cash lines a closed period was filed with (cash_filing.py), as they
      stand; nothing is worked out for those entries;
    - what each settlement recognized, and money on no document yet;
    - one line on Accounts Receivable or Payable that balances an entry's
      recognition, so there each reads zero (an early-payment discount's
      is on the discount's own account).

    A derived line names its document and carries the entry's words. Its id
    is above any line on file: nothing can be cleared, billed or edited by
    it."""
    from app.services.cash_basis import ACCRUAL_SOURCE_TYPES

    yes_no = ("FALSE", "TRUE") if dialect == "postgresql" else ("0", "1")
    kept = [c.name for c in cash_ledger.columns]
    # a payment's entry another program's posting stands in for: a payment's
    # all the same, and so is what voids it
    settling = " UNION ALL ".join(
        f"SELECT p.transaction_id FROM {table} p JOIN transactions pt "
        "ON pt.id = p.transaction_id WHERE COALESCE(pt.source_type, '') "
        f"NOT IN ({_quoted(CASH_DERIVED_SOURCES)})"
        for table in ("payments", "bill_payments")
    )
    on_file = (
        "SELECT "
        + ", ".join(f"l.{c} AS {c}" for c in kept)
        + " FROM transaction_lines l JOIN transactions t ON t.id = l.transaction_id "
        "WHERE (l.basis = 'both' "
        f"AND COALESCE(t.source_type, '') NOT IN ({_quoted(ACCRUAL_SOURCE_TYPES)}) "
        f"AND l.transaction_id NOT IN (SELECT w.transaction_id FROM ({_own_entry('invoices')}) w) "
        f"AND l.transaction_id NOT IN (SELECT w.transaction_id FROM ({_own_entry('bills')}) w)) "
        "OR (l.basis = 'cash' "
        "AND (t.cash_lines_filed IS NOT NULL OR ("
        f"COALESCE(t.source_type, '') NOT IN ({_quoted(CASH_DERIVED_SOURCES)}) "
        f"AND l.transaction_id NOT IN ({settling}) AND NOT EXISTS ("
        "SELECT 1 FROM transactions vt WHERE t.source_type = "
        "vt.source_type || '_void' AND t.source_id = vt.id "
        f"AND vt.id IN ({settling})))))"
    )
    dims = ", ".join(CASH_DIMENSIONS)
    ar, ap = _account("1100"), _account("2000")
    recognized = (
        f"SELECT kind, document_id, entry_id, account_id, {dims}, ord, cents "
        "FROM sbp_cash_recognized"
    )
    unapplied = (
        "SELECT NULL, NULL, u.entry_id, CASE WHEN u.side = 'expense' THEN "
        f"{_role_account('unapplied_cash_expense')} ELSE "
        f"{_role_account('unapplied_cash_income')} END, "
        + ", ".join("NULL" for _ in CASH_DIMENSIONS)
        + ", 1, u.cents FROM sbp_cash_unapplied u"
    )
    # what is not a discount's balances on the control account
    balancing = (
        "SELECT NULL, NULL, b.entry_id, CASE "
        "WHEN t.source_type IN ('credit_memo', 'vendor_credit') THEN ("
        "SELECT MIN(dl.account_id) FROM transaction_lines dl "
        "WHERE dl.transaction_id = b.entry_id AND dl.basis <> 'cash' "
        f"AND dl.account_id NOT IN (COALESCE({ar}, 0), COALESCE({ap}, 0))) "
        f"WHEN b.payable = 1 THEN {ap} ELSE {ar} END, "
        + ", ".join("NULL" for _ in CASH_DIMENSIONS)
        + f", 2, -{_whole(dialect, 'SUM(b.cents)')} FROM ("
        "SELECT entry_id, CASE WHEN kind = 'bill' THEN 1 ELSE 0 END AS payable, cents "
        "FROM sbp_cash_settlement UNION ALL "
        "SELECT entry_id, CASE WHEN side = 'expense' THEN 1 ELSE 0 END, cents "
        "FROM sbp_cash_unapplied) b JOIN transactions t ON t.id = b.entry_id "
        "GROUP BY b.entry_id, b.payable, t.source_type HAVING SUM(b.cents) <> 0"
    )
    # a discount on an invoice whose income an import posted: only the
    # discount moves, against Accounts Receivable
    imported = (
        "SELECT c.transaction_id AS entry_id, "
        f"{_cents(dialect, 'c.total')} AS cents FROM credit_memos c "
        "WHERE c.discount_payment_id IS NOT NULL AND c.transaction_id IS NOT NULL "
        f"AND {_status('c')} <> 'VOID' "
        f"AND c.original_invoice_id IN ({_imported_invoices()})"
    )
    blank = ", ".join("NULL" for _ in CASH_DIMENSIONS)
    imported_discount = (
        "SELECT NULL, NULL, x.entry_id, (SELECT MIN(dl.account_id) "
        "FROM transaction_lines dl WHERE dl.transaction_id = x.entry_id "
        f"AND dl.basis <> 'cash' AND dl.account_id <> {ar}), {blank}, 1, -x.cents "
        f"FROM ({imported}) x UNION ALL "
        f"SELECT NULL, NULL, x.entry_id, {ar}, {blank}, 2, x.cents FROM ({imported}) x"
    )
    derived = (
        f"{recognized} UNION ALL {unapplied} UNION ALL {balancing} "
        f"UNION ALL {imported_discount}"
    )
    size = _dollars(dialect, "ABS(d.cents)")
    zero = "0.00" if dialect == "postgresql" else "0"
    number = (
        "ROW_NUMBER() OVER (PARTITION BY d.entry_id "
        "ORDER BY d.kind, d.document_id, d.ord, d.account_id)"
    )
    worked_out = (
        f"SELECT {LINE_ID_BASE} + {_whole(dialect, 'd.entry_id')} * {_LINE_ID_STEP} "
        f"+ {number}, d.entry_id, d.account_id, "
        f"CASE WHEN d.cents < 0 THEN {size} ELSE {zero} END, "
        f"CASE WHEN d.cents > 0 THEN {size} ELSE {zero} END, "
        "CAST(SUBSTR(t.description, 1, 300) AS VARCHAR(300)), "
        "COALESCE(d.job_id, t.job_id), COALESCE(d.class_id, t.class_id), "
        f"d.cost_code_id, NULL, d.cost_type, NULL, d.function, {yes_no[0]}, NULL, "
        # reconciliation, deposit and its place: a line worked out has none
        f"{yes_no[0]}, NULL, NULL, NULL, 'cash', "
        "CASE WHEN d.kind = 'invoice' THEN d.document_id END, "
        "CASE WHEN d.kind = 'bill' THEN d.document_id END "
        f"FROM ({derived}) d JOIN transactions t ON t.id = d.entry_id "
        "WHERE t.cash_lines_filed IS NULL"
    )
    return f"{on_file} UNION ALL {worked_out}"


def cash_definitions(dialect: str) -> dict[str, str]:
    """The views of the cash reading, in the order they are made."""
    return {
        "sbp_cash_settlement": _cash_settlements(dialect),
        "sbp_cash_unapplied": _cash_unapplied(dialect),
        "sbp_cash_release": _cash_releases(dialect),
        "sbp_cash_own_line": _cash_own_lines(dialect),
        "sbp_cash_document_line": _cash_document_lines(dialect),
        "sbp_cash_recognized": _cash_recognized(dialect),
        "sbp_cash_ledger": _cash_ledger(dialect),
    }


# The ledger view, with the views it reads opened out, is one statement
# that reads some three thousand tables, and the views under it use common
# table expressions. SQLite 3.54.0 and 3.54.1 refuse a statement that comes
# to a common table expression after its thousandth table ("VIEWs and/or
# subqueries nested too deep"), which there is every read of the cash basis
# (#1988). Worked out a step at a time, each step kept for the next to read,
# the steps that have a common table expression read some five hundred
# tables each, and the last, the largest, has none.
# tests/test_cash_reading_in_steps_1988.py holds the steps to both.
CASH_LEDGER_STEPS = ("sbp_cash_document_line", "sbp_cash_recognized", "sbp_cash_ledger")


@functools.lru_cache(maxsize=None)
def _cash_step_selects(dialect: str) -> tuple[str, ...]:
    views = cash_definitions(dialect)
    return tuple(views[view] for view in CASH_LEDGER_STEPS)


def cash_ledger_steps(dialect: str, table) -> list[tuple[str, str]]:
    """The cash ledger worked out in steps: [(table, SELECT)], to be run in
    order, each SELECT kept as its table. `table(view)` names the table a
    step's rows are kept in. Each step is its view's own definition, reading
    the steps before it from their tables; the last is the ledger, with the
    rows and columns of `sbp_cash_ledger`."""
    steps: list[tuple[str, str]] = []
    kept: dict[str, str] = {}
    for view, select in zip(CASH_LEDGER_STEPS, _cash_step_selects(dialect)):
        for earlier, name in kept.items():
            select = re.sub(rf"\b{earlier}\b", name, select)
        kept[view] = table(view)
        steps.append((kept[view], select))
    return steps


def _statements(dialect: str) -> dict[tuple, str]:
    """{(kind, name): the CREATE statement}, in the order they are made: the
    views, then the triggers that read them (app/db_triggers.py)."""
    from app import db_triggers

    views = {
        ("view", name): f"CREATE VIEW {name} AS {select}"
        for name, select in definitions(dialect).items()
    }
    return {**views, **db_triggers.statements(dialect)}


def _tables() -> set[str]:
    """Every table a definition reads."""
    from app.services.voids import DOCUMENT_KEYED_VOIDS

    return {
        "accounts",
        "customers",
        "vendors",
        "items",
        "inventory_movements",
        # the cash reading's
        "qbo_mappings",
        "settings",
        "transactions",
        "transaction_lines",
        *(model.__tablename__ for model, _i, _t in DOCUMENT_KEYED_VOIDS.values()),
        *(
            side[key]
            for side in (_INVOICES, _BILLS)
            for key in (
                "table",
                "allocations",
                "ledger",
                "payments",
                "applications",
                "credits",
            )
        ),
    }


# ── putting them in and taking them out ──────────────────────────────────


def _mark(sql: str) -> str:
    return "sbp:" + hashlib.sha256(sql.encode()).hexdigest()


_PG_INSTALLED = """
SELECT 'view', c.relname, '', obj_description(c.oid, 'pg_class')
FROM pg_class c
WHERE c.relkind = 'v' AND c.relnamespace = current_schema()::regnamespace
AND c.relname LIKE 'sbp!_%' ESCAPE '!'
UNION ALL
SELECT 'function', p.proname, pg_get_function_identity_arguments(p.oid),
obj_description(p.oid, 'pg_proc')
FROM pg_proc p
WHERE p.pronamespace = current_schema()::regnamespace
AND p.proname LIKE 'sbp!_%' ESCAPE '!'
UNION ALL
SELECT 'trigger', t.tgname, c.relname, obj_description(t.oid, 'pg_trigger')
FROM pg_trigger t JOIN pg_class c ON c.oid = t.tgrelid
WHERE NOT t.tgisinternal AND c.relnamespace = current_schema()::regnamespace
AND t.tgname LIKE 'sbp!_%' ESCAPE '!'
"""


def _installed(connection) -> dict[tuple, tuple[str, str]]:
    """{(kind, name): (what it was made from, where it is)}, for every sbp_
    view, trigger and function there is. SQLite keeps the statement itself;
    PostgreSQL rewrites it, so there each carries a comment naming the
    statement. "Where" is a trigger's table and a function's arguments,
    which PostgreSQL asks for to drop one."""
    if connection.dialect.name == "sqlite":
        rows = connection.execute(
            text(
                "SELECT type, name, sql FROM sqlite_master "
                "WHERE type IN ('view', 'trigger') "
                "AND name LIKE 'sbp!_%' ESCAPE '!'"
            )
        )
        return {(kind, name): (_mark(sql or ""), "") for kind, name, sql in rows}
    return {
        (kind, name): (mark or "", where)
        for kind, name, where, mark in connection.execute(text(_PG_INSTALLED))
    }


def _name(name: str) -> str:
    """A name as SQL quotes it. The names in a file someone else made can
    hold anything."""
    return '"' + name.replace('"', '""').replace(":", "\\:") + '"'


def install(connection, afresh: bool = False) -> bool:
    """Make every view and trigger what this build says it is, in the
    caller's transaction. Books whose own are this build's already are only
    read, so every start and every worker can ask; `afresh` makes them again
    whatever is there, for books that came out of a dump, whose comments say
    only what the dump says. True when anything was written."""
    from app.db_triggers import table_of

    wanted = _statements(connection.dialect.name)
    there = {key: mark for key, (mark, _where) in _installed(connection).items()}
    if not afresh and there == {key: _mark(sql) for key, sql in wanted.items()}:
        return False
    drop(connection)
    for (kind, name), sql in wanted.items():
        connection.execute(text(sql))
        if connection.dialect.name == "postgresql":
            on = f" ON {table_of(sql)}" if kind == "trigger" else ""
            connection.execute(
                text(f"COMMENT ON {kind.upper()} {name}{on} IS '{_mark(sql)}'")
            )
    return True


def drop(connection) -> None:
    """Remove every sbp_ view, trigger and function, whichever build made
    it, and whoever: this is also what makes a file from somewhere else safe
    to write to (backup_files.inspect). Dropping one fires nothing."""
    installed = _installed(connection)
    postgres = connection.dialect.name == "postgresql"
    views = [name for kind, name in installed if kind == "view"]
    # the views that read others first
    order = list(reversed(definitions(connection.dialect.name)))
    known = [n for n in order if n in views]
    views = [*sorted(set(views) - set(known)), *known]
    for kind, names in (
        ("trigger", [n for k, n in installed if k == "trigger"]),
        ("function", [n for k, n in installed if k == "function"]),
        ("view", views),
    ):
        for name in names:
            sql = f"DROP {kind.upper()} IF EXISTS {_name(name)}"
            if postgres:
                where = installed[(kind, name)][1]
                if kind == "trigger":
                    sql += f" ON {_name(where)}"
                elif kind == "function":
                    sql += f"({where})"
                sql += " CASCADE"
            connection.execute(text(sql))


def install_if_whole(connection, afresh: bool = False) -> bool:
    """`install`, on a database that has every table they read, and the
    column the cash reading came with; one with part of the schema (a
    migration test's, a repair's, one not migrated yet) is left without."""
    here = inspect(connection)
    if not _tables() <= set(here.get_table_names()):
        return False
    if "cash_lines_filed" not in {c["name"] for c in here.get_columns("transactions")}:
        return False
    return install(connection, afresh)


_FILE_OBJECTS = (
    "SELECT type, name, sql FROM sqlite_master WHERE type IN ('view', 'trigger') "
    "AND name LIKE 'sbp!_%' ESCAPE '!'"
)


def file_is_this_builds(conn) -> bool:
    """Whether a company file's sbp_ views and triggers are exactly what this
    build installs, or it has none. `conn` is a driver's connection to the
    file (company_file.connect_raw)."""
    found = {(kind, name): sql for kind, name, sql in conn.execute(_FILE_OBJECTS)}
    return not found or found == _statements("sqlite")


def strip_file(conn) -> None:
    """Take every sbp_ view and trigger out of a company file, on a driver's
    connection to it. Nothing else is written, so nothing fires."""
    for kind, name, _sql in conn.execute(_FILE_OBJECTS).fetchall():
        quoted = name.replace('"', '""')
        conn.execute(f'DROP {kind} "{quoted}"')
    conn.commit()


def register(metadata) -> None:
    """Have `metadata.create_all` put them in after the tables, and
    `drop_all` take them out before (PostgreSQL drops no table a view
    reads)."""

    @event.listens_for(metadata, "after_create")
    def _install(_target, connection, **_kw):
        install_if_whole(connection)

    @event.listens_for(metadata, "before_drop")
    def _drop(_target, connection, **_kw):
        drop(connection)
