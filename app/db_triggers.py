"""The triggers that keep the stored figures (#1843, stage two).

`invoices.balance_due`, `accounts.balance` and the rest are columns because
lists sort and filter on them. What each should say is a view
(app/db_definitions.py). A trigger on every table such a view reads brings
the columns into line in the statement that changed the row, whoever wrote
it: the app, an import, a script, a person with a database tool. No Python
works these figures out. See docs/design/one-definition.md.

There are two kinds, each described once below and written out for SQLite
and for PostgreSQL:

- `RULES`: a document's own figures, set from its row of the view. Reading
  one document's row costs a few lookups by index.
- `RUNNING`: an account's balance and an item's quantity, moved by what the
  row added or took away. Their views add up every line of the account or
  every movement of the item, so setting them from the view on each line
  would make an import's cost grow with the square of its length. Books
  Check holds both to their views, and an account's is set to its view at
  every start.

A paid, partial or open status follows the money when a trigger moves it;
an unsent, sent, draft or void one is a person's, and stays.

Installed, compared and dropped with the views by db_definitions.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import event as orm_event, select
from sqlalchemy.orm.attributes import set_committed_value

PREFIX = "sbp_"


@dataclass(frozen=True)
class Kept:
    """A table with stored figures: the view that defines them, and what each
    column takes from it. `{v}` is the view's row and `{d}` the table's."""

    table: str
    view: str
    key: str
    figures: dict
    status: str = ""  # the status the money gives, "" when it gives none
    # other columns of the row the figures depend on
    reads: tuple = ()
    # statuses that change what is owed, going in or coming out
    outside: tuple = ()


# A draft bill owes nothing yet, so its view says 0, and the column says what
# it will come to: the bill's own page and Edit Bill show that.
_DRAFT_BILL = (
    "CASE WHEN {d}.status = 'DRAFT' "
    "THEN ROUND({v}.total - {v}.retainage_held - {v}.amount_paid, 2) "
    "ELSE {v}.balance_due END"
)
# A draft invoice the same; what it releases of the retainage is on top.
_DRAFT_INVOICE = _DRAFT_BILL.replace(
    "{v}.retainage_held", "{v}.retainage_held + {v}.retainage_released"
)
_APPLIED = "CASE WHEN {d}.status = 'VOID' THEN 0 ELSE {v}.amount_applied END"
_CREDIT_STATUS = (
    "CASE WHEN {d}.status = 'VOID' THEN {d}.status "
    "WHEN {v}.balance_remaining <= 0 THEN 'APPLIED' "
    "WHEN {d}.status = 'APPLIED' THEN 'ISSUED' ELSE {d}.status END"
)


def _document_status(open_word: str, outside: tuple) -> str:
    kept = ", ".join(f"'{s}'" for s in outside)
    return (
        f"CASE WHEN {{d}}.status IN ({kept}) THEN {{d}}.status "
        "WHEN {v}.balance_due <= 0 THEN 'PAID' "
        "WHEN {v}.amount_paid > 0 THEN 'PARTIAL' "
        f"WHEN {{d}}.status IN ('PAID', 'PARTIAL') THEN '{open_word}' "
        "ELSE {d}.status END"
    )


KEPT = {
    k.table: k
    for k in (
        Kept(
            "invoices",
            "sbp_invoice_settlement",
            "invoice_id",
            {"amount_paid": "{v}.amount_paid", "balance_due": _DRAFT_INVOICE},
            status=_document_status("SENT", ("VOID", "DRAFT")),
            reads=("total", "retainage_held", "retainage_released"),
            outside=("VOID", "DRAFT"),
        ),
        Kept(
            "bills",
            "sbp_bill_settlement",
            "bill_id",
            {"amount_paid": "{v}.amount_paid", "balance_due": _DRAFT_BILL},
            status=_document_status("UNPAID", ("VOID", "DRAFT")),
            reads=("total", "retainage_held", "retainage_released"),
            outside=("VOID", "DRAFT"),
        ),
        Kept(
            "credit_memos",
            "sbp_credit_memo_remaining",
            "credit_memo_id",
            {"amount_applied": _APPLIED, "balance_remaining": "{v}.balance_remaining"},
            status=_CREDIT_STATUS,
            reads=("total",),
            outside=("VOID",),
        ),
        Kept(
            "vendor_credits",
            "sbp_vendor_credit_remaining",
            "vendor_credit_id",
            {"amount_applied": _APPLIED, "balance_remaining": "{v}.balance_remaining"},
            status=_CREDIT_STATUS,
            reads=("total",),
            outside=("VOID",),
        ),
        Kept(
            "accounts",
            "sbp_account_balance",
            "account_id",
            {"balance": "{v}.balance"},
            # the side the account grows on
            reads=("account_type",),
        ),
    )
}


@dataclass(frozen=True)
class Rule:
    """Rows of `table` that decide figures kept on other rows: which ones, as
    a SELECT of ids for the changed row `{r}`."""

    name: str
    table: str
    settles: tuple  # ((kept table, ids), ...)
    columns: tuple = ()  # an UPDATE matters when one of these changes
    outside: tuple = ()  # or when the status goes in or out of these
    where: str = ""  # only rows like this


def _applied_to(rows: str, theirs: str, mine: str) -> str:
    return f"SELECT x.{theirs} FROM {rows} x WHERE x.{mine} = {{r}}.id"


_RETURNED = (
    "SELECT pa.invoice_id FROM payment_allocations pa "
    "WHERE {r}.source_type = 'payment_return' AND pa.payment_id = {r}.source_id "
    "UNION SELECT pa.invoice_id FROM transactions rt "
    "JOIN payment_allocations pa ON pa.payment_id = rt.source_id "
    "WHERE {r}.source_type = 'payment_return_void' AND rt.id = {r}.source_id "
    "AND rt.source_type = 'payment_return'"
)
_REFUNDED = (
    "SELECT {r}.source_id WHERE {r}.source_type = 'credit_memo_refund' "
    "UNION SELECT ft.source_id FROM transactions ft "
    "WHERE {r}.source_type = 'credit_memo_refund_void' AND ft.id = {r}.source_id "
    "AND ft.source_type = 'credit_memo_refund'"
)

RULES = (
    Rule(
        "payment_allocations",
        "payment_allocations",
        (("invoices", "SELECT {r}.invoice_id"),),
        columns=("payment_id", "invoice_id", "amount"),
    ),
    Rule(
        "payments",
        "payments",
        (
            (
                "invoices",
                _applied_to("payment_allocations", "invoice_id", "payment_id"),
            ),
        ),
        columns=("is_voided",),
    ),
    Rule(
        "credit_applications",
        "credit_applications",
        (
            ("invoices", "SELECT {r}.invoice_id"),
            ("credit_memos", "SELECT {r}.credit_memo_id"),
        ),
        columns=("credit_memo_id", "invoice_id", "amount"),
    ),
    Rule(
        "credit_memos_voided",
        "credit_memos",
        (
            (
                "invoices",
                _applied_to("credit_applications", "invoice_id", "credit_memo_id"),
            ),
        ),
        outside=("VOID",),
    ),
    Rule(
        "invoices_voided",
        "invoices",
        (
            (
                "credit_memos",
                _applied_to("credit_applications", "credit_memo_id", "invoice_id"),
            ),
        ),
        outside=("VOID",),
    ),
    # a check the bank returned, a credit memo paid back, and either undone
    Rule(
        "transactions",
        "transactions",
        (("invoices", _RETURNED), ("credit_memos", _REFUNDED)),
        columns=("source_type", "source_id"),
        where=(
            "{r}.source_type IN ('payment_return', 'payment_return_void', "
            "'credit_memo_refund', 'credit_memo_refund_void')"
        ),
    ),
    # what was paid back is the money's own line of the refund's entry
    Rule(
        "refund_lines",
        "transaction_lines",
        (
            (
                "credit_memos",
                "SELECT ft.source_id FROM transactions ft "
                "WHERE ft.id = {r}.transaction_id "
                "AND ft.source_type = 'credit_memo_refund'",
            ),
        ),
        columns=("transaction_id", "credit", "basis"),
        where="{r}.credit > 0 AND {r}.basis = 'both'",
    ),
    Rule(
        "bill_payment_allocations",
        "bill_payment_allocations",
        (("bills", "SELECT {r}.bill_id"),),
        columns=("bill_payment_id", "bill_id", "amount"),
    ),
    Rule(
        "bill_payments",
        "bill_payments",
        (
            (
                "bills",
                _applied_to("bill_payment_allocations", "bill_id", "bill_payment_id"),
            ),
        ),
        columns=("is_voided",),
    ),
    Rule(
        "vendor_credit_applications",
        "vendor_credit_applications",
        (
            ("bills", "SELECT {r}.bill_id"),
            ("vendor_credits", "SELECT {r}.vendor_credit_id"),
        ),
        columns=("vendor_credit_id", "bill_id", "amount"),
    ),
    Rule(
        "vendor_credits_voided",
        "vendor_credits",
        (
            (
                "bills",
                _applied_to(
                    "vendor_credit_applications", "bill_id", "vendor_credit_id"
                ),
            ),
        ),
        outside=("VOID",),
    ),
    Rule(
        "bills_voided",
        "bills",
        (
            (
                "vendor_credits",
                _applied_to(
                    "vendor_credit_applications", "vendor_credit_id", "bill_id"
                ),
            ),
        ),
        outside=("VOID",),
    ),
)


@dataclass(frozen=True)
class Running:
    """A figure moved by what each row of `table` adds to it."""

    name: str
    table: str
    link: str
    target: str
    column: str
    places: int
    adds: str  # what the row `{r}` adds
    signed: str  # that amount `{a}` as the target's row takes it
    columns: tuple
    where: str = ""


RUNNING = (
    Running(
        "transaction_lines",
        "transaction_lines",
        "account_id",
        "accounts",
        "balance",
        2,
        "COALESCE({r}.debit, 0) - COALESCE({r}.credit, 0)",
        "CASE WHEN accounts.account_type IN ('ASSET', 'EXPENSE', 'COGS') "
        "THEN {a} ELSE -({a}) END",
        ("account_id", "debit", "credit", "basis"),
        # the stored balance is the accrual reading (#483)
        where="{r}.basis <> 'cash'",
    ),
    Running(
        "inventory_movements",
        "inventory_movements",
        "item_id",
        "items",
        "quantity_on_hand",
        4,
        "COALESCE({r}.quantity, 0)",
        "{a}",
        ("item_id", "quantity"),
    ),
)


# ── bringing rows to their definition ────────────────────────────────────


def _is_not(dialect: str) -> str:
    return "IS DISTINCT FROM" if dialect == "postgresql" else "IS NOT"


# An item's count is kept by a running rule, so it has no entry in KEPT. The
# quantity of an item whose stock is not tracked is a note a person typed.
_COUNTED = Kept(
    "items",
    "sbp_item_on_hand",
    "item_id",
    {
        "quantity_on_hand": "CASE WHEN {d}.track_inventory THEN {v}.quantity "
        "ELSE {d}.quantity_on_hand END"
    },
)
# every table with stored figures, in the order `whole` brings them in line
WHOLE = (*KEPT, _COUNTED.table)


def _defined(table: str, follow: bool, whole: bool) -> tuple:
    """(the table's Kept, what each of its columns should be). `whole` is for
    books written without the triggers: a status that does not fit the money
    is off too, though the amounts agree. A draft stays one until something
    is paid or applied on it."""
    kept = _COUNTED if table == _COUNTED.table else KEPT[table]
    sets = {c: x.format(v="v", d=table) for c, x in kept.figures.items()}
    if follow and kept.status:
        status = kept.status.format(v="v", d=table)
        if whole:
            settled = next(iter(sets.values()))
            status = (
                f"CASE WHEN {table}.status = 'DRAFT' AND {settled} = 0 "
                f"THEN {table}.status ELSE {status} END"
            )
        sets["status"] = status
    return kept, sets


def _differs(dialect: str, table: str, kept: Kept, sets: dict, whole: bool) -> str:
    return " OR ".join(
        f"({x}) {_is_not(dialect)} {table}.{c}"
        for c, x in sets.items()
        if whole or c in kept.figures
    )


def unsettled(dialect: str, table: str) -> tuple[tuple, str]:
    """(columns, SELECT) for the rows `settle(..., whole=True)` would write:
    the id, each column as it is stored, then each as it should be."""
    kept, sets = _defined(table, follow=True, whole=True)
    return tuple(sets), (
        f"SELECT {table}.id, "
        + ", ".join(f"{table}.{c}" for c in sets)
        + ", "
        + ", ".join(f"{x} AS new_{c}" for c, x in sets.items())
        + f" FROM {table} JOIN {kept.view} v ON v.{kept.key} = {table}.id "
        f"WHERE {_differs(dialect, table, kept, sets, True)} ORDER BY {table}.id"
    )


def settle(
    dialect: str, table: str, ids: str = "", follow: bool = True, whole: bool = False
) -> str:
    """The UPDATE that sets the figures stored on `table` from its view, for
    the ids `ids` selects or for every row. Rows that agree are not written,
    so a trigger that fires on its own write finds nothing to do. `follow`:
    the status goes where the money went. `whole`: see _defined."""
    kept, sets = _defined(table, follow, whole)
    differs = _differs(dialect, table, kept, sets, whole)
    # as the models' onupdate says it: the row changed now
    sets["updated_at"] = "CURRENT_TIMESTAMP"
    some = f"{table}.id IN ({ids})" if ids else ""
    if dialect == "postgresql":
        return (
            f"UPDATE {table} SET "
            + ", ".join(f"{c} = {x}" for c, x in sets.items())
            + f" FROM {kept.view} v WHERE v.{kept.key} = {table}.id "
            + (f"AND {some} " if some else "")
            + f"AND ({differs})"
        )
    row = f"FROM {kept.view} v WHERE v.{kept.key} = {table}.id"
    return (
        f"UPDATE {table} SET ({', '.join(sets)}) = "
        f"(SELECT {', '.join(sets.values())} {row}) WHERE "
        + (f"{some} AND " if some else "")
        + f"EXISTS (SELECT 1 {row} AND ({differs}))"
    )


def _changed(dialect: str, columns, outside) -> str:
    """The WHEN of an UPDATE trigger: one of these columns is another value,
    or the status went in or out of `outside`."""
    differ = _is_not(dialect)
    parts = [f"OLD.{c} {differ} NEW.{c}" for c in columns]
    parts += [f"(OLD.status = '{s}') {differ} (NEW.status = '{s}')" for s in outside]
    return " OR ".join(parts)


# (suffix, event, the rows of it)
_EVENTS = (
    ("added", "INSERT", ("NEW",)),
    ("changed", "UPDATE", ("OLD", "NEW")),
    ("removed", "DELETE", ("OLD",)),
)


def _when(dialect: str, event: str, rows, columns, outside, where: str) -> str:
    parts = []
    if event == "UPDATE":
        parts.append(f"({_changed(dialect, columns, outside)})")
    if where:
        parts.append(f"({' OR '.join(where.format(r=r) for r in rows)})")
    return " AND ".join(parts)


def _of(columns, outside) -> str:
    return ", ".join([*columns, *(["status"] if outside else [])])


def _ids(select: str, rows) -> str:
    return " UNION ".join(select.format(r=r) for r in rows)


def _own_events():
    """Each kept table's own row: new, or one of the columns its figures read
    changed. The stored figures are among them, so a value written straight
    into one does not stand; a running figure's is not, since moving it is
    that same write."""
    running = {r.target for r in RUNNING}
    for kept in KEPT.values():
        columns = kept.reads
        if kept.table not in running:
            columns += tuple(kept.figures)
        yield kept, columns


# ── SQLite ───────────────────────────────────────────────────────────────


def _sqlite_trigger(name, event, table, of, when, body) -> str:
    fires = f"UPDATE OF {of}" if event == "UPDATE" else event
    return (
        f"CREATE TRIGGER {name} AFTER {fires} ON {table} FOR EACH ROW "
        + (f"WHEN {when} " if when else "")
        + "BEGIN "
        + " ".join(f"{statement};" for statement in body)
        + " END"
    )


def _sqlite() -> dict:
    made = {}

    def add(name, event, table, columns, outside, when, body):
        made[("trigger", name)] = _sqlite_trigger(
            name, event, table, _of(columns, outside), when, body
        )

    for kept, columns in _own_events():
        for suffix, event, rows in _EVENTS[:2]:
            add(
                f"{PREFIX}{kept.table}_{suffix}",
                event,
                kept.table,
                columns,
                kept.outside,
                _when("sqlite", event, rows, columns, kept.outside, ""),
                # a new row's status is what whoever wrote it says it is
                [settle("sqlite", kept.table, "NEW.id", follow=event == "UPDATE")],
            )
    for rule in RULES:
        for suffix, event, rows in _EVENTS:
            add(
                f"{PREFIX}{rule.name}_{suffix}",
                event,
                rule.table,
                rule.columns,
                rule.outside,
                _when("sqlite", event, rows, rule.columns, rule.outside, rule.where),
                [settle("sqlite", t, _ids(ids, rows)) for t, ids in rule.settles],
            )
    for run in RUNNING:
        for suffix, event, rows in _EVENTS:
            body = []
            for r in rows:
                amount = run.adds.format(r=r)
                sign = "-" if r == "OLD" else "+"
                counts = f" AND {run.where.format(r=r)}" if run.where else ""
                body.append(
                    f"UPDATE {run.target} SET {run.column} = "
                    f"ROUND(COALESCE({run.column}, 0) {sign} "
                    f"({run.signed.format(a=amount)}), {run.places}), "
                    "updated_at = CURRENT_TIMESTAMP "
                    f"WHERE id = {r}.{run.link}{counts}"
                )
            add(
                f"{PREFIX}{run.name}_{suffix}",
                event,
                run.table,
                run.columns,
                (),
                _when("sqlite", event, rows, run.columns, (), ""),
                body,
            )
    return made


# ── PostgreSQL ───────────────────────────────────────────────────────────


def _function(name: str, arguments: str, returns: str, body: str) -> str:
    # jit: see db_definitions.before_reading. enable_seqscan: every read is of
    # one record by its id, and a session keeps the plan it made first; made
    # on the empty tables of new books, that plan would read whole tables
    # for each row of an import
    return (
        f"CREATE FUNCTION {name}({arguments}) RETURNS {returns} "
        f"LANGUAGE plpgsql SET jit = off SET enable_seqscan = off AS $sbp$ {body} $sbp$"
    )


def _pg_settle(table: str) -> str:
    """Set the figures of some rows, one at a time and in the order of their
    ids. Each row is locked first and read after: another session that has
    just changed what it depends on is waited for, and its rows are then
    seen. The lock is the one an UPDATE takes, so it does not wait for a
    foreign key's."""
    return _function(
        f"{PREFIX}settle_{table}",
        "wanted integer[], follow boolean",
        "void",
        "DECLARE one integer; BEGIN "
        "FOR one IN SELECT DISTINCT w FROM unnest(wanted) w "
        "WHERE w IS NOT NULL ORDER BY w LOOP "
        f"PERFORM 1 FROM {table} WHERE id = one FOR NO KEY UPDATE; "
        f"IF follow THEN {settle('postgresql', table, 'one')}; "
        f"ELSE {settle('postgresql', table, 'one', follow=False)}; END IF; "
        "END LOOP; END",
    )


def _pg_running(run: Running) -> dict:
    """Once per statement, from every row it wrote: one UPDATE per account
    however many lines, with the accounts locked in the order of their ids,
    so two postings to the same accounts cannot wait for each other."""

    def moved(rows: str, sign: str) -> str:
        return (
            f"SELECT r.{run.link} AS id, {sign}({run.adds.format(r='r')}) AS a "
            f"FROM {rows} r"
            + (f" WHERE {run.where.format(r='r')}" if run.where else "")
        )

    made, name = {}, f"{PREFIX}{run.name}"
    for suffix, event, rows in _EVENTS:
        tables = {"NEW": ("added_rows", ""), "OLD": ("removed_rows", "-")}
        change = " UNION ALL ".join(moved(*tables[r]) for r in rows)
        change = (
            f"SELECT c.id, SUM(c.a) AS a FROM ({change}) c GROUP BY c.id "
            "HAVING SUM(c.a) <> 0"
        )
        full = f"{name}_{suffix}"
        made[("function", full)] = _function(
            full,
            "",
            "trigger",
            "BEGIN "
            f"PERFORM 1 FROM {run.target} WHERE id IN (SELECT m.id FROM ({change}) m) "
            "ORDER BY id FOR NO KEY UPDATE; "
            f"UPDATE {run.target} SET {run.column} = "
            f"ROUND(COALESCE({run.target}.{run.column}, 0) + "
            f"({run.signed.format(a='m.a')}), {run.places}), "
            "updated_at = CURRENT_TIMESTAMP "
            f"FROM ({change}) m WHERE {run.target}.id = m.id; "
            "RETURN NULL; END",
        )
        named = " ".join(f"{r} TABLE AS {tables[r][0]}" for r in rows)
        made[("trigger", full)] = (
            f"CREATE TRIGGER {full} AFTER {event} ON {run.table} "
            f"REFERENCING {named} FOR EACH STATEMENT EXECUTE FUNCTION {full}()"
        )
    return made


def _postgresql() -> dict:
    functions, triggers = {}, {}

    def add(name, event, table, columns, outside, when, calls):
        functions[("function", name)] = _function(
            name, "", "trigger", f"BEGIN {' '.join(calls)} RETURN NULL; END"
        )
        fires = f"UPDATE OF {_of(columns, outside)}" if event == "UPDATE" else event
        triggers[("trigger", name)] = (
            f"CREATE TRIGGER {name} AFTER {fires} ON {table} FOR EACH ROW "
            + (f"WHEN ({when}) " if when else "")
            + f"EXECUTE FUNCTION {name}()"
        )

    for table in KEPT:
        functions[("function", f"{PREFIX}settle_{table}")] = _pg_settle(table)
    for kept, columns in _own_events():
        for suffix, event, rows in _EVENTS[:2]:
            follow = "true" if event == "UPDATE" else "false"
            add(
                f"{PREFIX}{kept.table}_{suffix}",
                event,
                kept.table,
                columns,
                kept.outside,
                _when("postgresql", event, rows, columns, kept.outside, ""),
                [f"PERFORM {PREFIX}settle_{kept.table}(ARRAY[NEW.id], {follow});"],
            )
    for rule in RULES:
        for suffix, event, rows in _EVENTS:
            add(
                f"{PREFIX}{rule.name}_{suffix}",
                event,
                rule.table,
                rule.columns,
                rule.outside,
                _when(
                    "postgresql", event, rows, rule.columns, rule.outside, rule.where
                ),
                [
                    f"PERFORM {PREFIX}settle_{t}(ARRAY({_ids(ids, rows)}), true);"
                    for t, ids in rule.settles
                ],
            )
    for run in RUNNING:
        for key, sql in _pg_running(run).items():
            (functions if key[0] == "function" else triggers)[key] = sql
    return {**functions, **triggers}


def statements(dialect: str) -> dict:
    """{(kind, name): the CREATE statement}, in the order they are made."""
    return _postgresql() if dialect == "postgresql" else _sqlite()


def table_of(sql: str) -> str:
    """The table a CREATE TRIGGER statement puts its trigger on."""
    return sql.split(" ON ", 1)[1].split(" ", 1)[0]


# ── the session's side ───────────────────────────────────────────────────


def _read_new_row(mapper, connection, row) -> None:
    table = mapper.local_table
    figures = list(KEPT[table.name].figures)
    kept = connection.execute(
        select(*(table.c[n] for n in figures)).where(table.c.id == row.id)
    ).one()
    for name, value in zip(figures, kept):
        set_committed_value(row, name, value)


def read_back(*models) -> None:
    """Have a new row of these models take the figures the database gave it:
    it was inserted with whatever the object said (nothing, as a rule), and
    the trigger has set them since. So the object, and the audit log's INSERT
    made from it, say what the row says. For a change to what a row's figures
    depend on, see stored_figures.settled."""
    for model in models:
        orm_event.listen(model, "after_insert", _read_new_row)
