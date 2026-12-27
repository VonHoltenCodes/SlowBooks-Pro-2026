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

import hashlib

from sqlalchemy import (
    Column,
    Integer,
    MetaData,
    Numeric,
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


def _journal(number: str, documents, amount: str, party: str) -> str:
    """The lines on a control account naming the contact that are not the
    posting of one of its documents, nor voided (control_journal_lines)."""
    from app.services.control_accounts import expected_type

    not_documents = " AND ".join(
        f"COALESCE(t.source_type, '') NOT LIKE '{d.replace('_', '!_')}%' ESCAPE '!'"
        for d in documents
    )
    return _sum(
        amount,
        "transaction_lines l JOIN transactions t ON t.id = l.transaction_id "
        # "+ 0" keeps the contact's own index in use: read by the account,
        # each contact would go through every line on Accounts Receivable
        "JOIN accounts a ON a.id = l.account_id + 0 "
        f"WHERE {party} AND a.account_number = '{number}' "
        f"AND a.account_type = '{expected_type(number).upper()}' "
        f"AND l.basis <> 'cash' AND {not_documents} "
        "AND COALESCE(t.source_type, '') NOT LIKE '%!_void' ESCAPE '!' "
        f"AND t.id NOT IN ({_voided_entries()})",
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
    "payments": "payments",
    "payment_id": "payment_id",
    "applications": "credit_applications",
    "credits": "credit_memos",
    "credit_id": "credit_memo_id",
    "returns": True,
    "released_on_top": True,
    "not_owed": "= 'VOID'",
}
_BILLS = {
    "table": "bills",
    "id": "bill_id",
    "party": "vendor_id",
    "allocations": "bill_payment_allocations",
    "payments": "bill_payments",
    "payment_id": "bill_payment_id",
    "applications": "vendor_credit_applications",
    "credits": "vendor_credits",
    "credit_id": "vendor_credit_id",
    "returns": False,
    "released_on_top": False,
    # a draft bill is not a payable yet; a draft invoice is posted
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


def _payment(dialect: str, side: dict, refunds: str) -> str:
    """What is left of a payment: its amount, less what was applied to
    documents that stand, less what was paid back. Nothing is left of a void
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
        f"{applied} AS amount_applied, CASE WHEN {live} THEN 1 ELSE 0 END AS live "
        f"FROM {s['payments']} p) x"
    )


def _contact(table: str, party: str, documents: str, parts: dict, journal: str) -> str:
    inner = ", ".join(
        f"{_sum(f'v.{column}', f'{view} v WHERE v.{party} = c.id')} AS {name}"
        for name, (view, column) in parts.items()
    )
    names = [*parts, "journal_lines"]
    return (
        f"SELECT x.id AS {party}, "
        + ", ".join(f"ROUND(x.{n}, 2) AS {n}" for n in names)
        + f", ROUND(x.{documents} - x.open_credits - x.unapplied_payments "
        "+ x.journal_lines, 2) AS balance "
        f"FROM (SELECT c.id, {inner}, {journal} AS journal_lines FROM {table} c) x"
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
            },
            # the line's own customer (#606)
            _journal(
                RECEIVABLE, AR_DOCUMENTS, "l.debit - l.credit", "l.customer_id = c.id"
            ),
        ),
        "sbp_vendor_balance": _contact(
            "vendors",
            "vendor_id",
            "open_bills",
            {
                "open_bills": ("sbp_bill_settlement", "home_balance_due"),
                "open_credits": ("sbp_vendor_credit_remaining", "balance_remaining"),
                "unapplied_payments": ("sbp_bill_payment_remaining", "home_unapplied"),
            },
            # the entry's vendor (#491): a ledger line names none of its own
            _journal(PAYABLE, AP_DOCUMENTS, "l.credit - l.debit", "t.vendor_id = c.id"),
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
    }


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
        "transactions",
        "transaction_lines",
        *(model.__tablename__ for model, _i, _t in DOCUMENT_KEYED_VOIDS.values()),
        *(
            side[key]
            for side in (_INVOICES, _BILLS)
            for key in ("table", "allocations", "payments", "applications", "credits")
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
    """`install`, on a database that has every table they read; one with
    part of the schema (a migration test's, a repair's) is left without."""
    if not _tables() <= set(inspect(connection).get_table_names()):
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
