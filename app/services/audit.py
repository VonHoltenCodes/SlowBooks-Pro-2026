# ============================================================================
# Audit Log Service — SQLAlchemy event hook for automatic change tracking
# Logs all INSERT/UPDATE/DELETE operations to the audit_log table
# ============================================================================

import uuid
from datetime import datetime
from decimal import Decimal
from sqlalchemy import LargeBinary, and_, event, inspect, select
from sqlalchemy.orm import Session

from app.models.audit import AuditLog
from app.services.audit_redaction import REDACTED, is_secret_column, redact_values
from app.services.request_context import acting_source, acting_username


def _actor(session) -> str | None:
    """Who is acting: the Session's own info dict (stamped by get_db —
    travels with the object, immune to task/context propagation quirks),
    falling back to the request contextvar for sessions created outside
    the request cycle."""
    # Fall back to an explicit "system" principal rather than NULL. A
    # tamper-evident trail with anonymous rows is weaker than it looks:
    # NULL is ambiguous between "the system did it" (token last_used_at
    # stamps, startup writes) and "attribution failed". Naming the machine
    # principal makes the distinction auditable — a NULL username is now
    # always a bug, never a normal state.
    return session.info.get("acting_username") or acting_username.get() or "system"


# The save a row belongs to (2.33.1): session.info keys. A record's Activity
# shows each save as one entry; it used to tell a save's rows by the clock
# (within two seconds of each other), so a slow save read as two entries and
# two quick saves as one. Every row now carries its save's id.
#
# What one save is: one request, from get_db (begin_request_save), however
# many times it commits, because a request is one thing a person did (a save
# that commits its document and then numbers it is still one save). A Session
# opened outside a request (a scheduled run, a startup task, a service called
# with a session of its own) has no request: each of its commits is one save,
# and the id is dropped when its transaction ends.
SAVE_ID_KEY = "audit_save_id"
_REQUEST_SAVE_KEY = "audit_save_id_is_request"


def _new_save_id() -> str:
    """A random id: nothing about who saved or when, and never the same for
    two saves (concurrent requests each get their own)."""
    return uuid.uuid4().hex


def begin_request_save(session) -> None:
    """Name the save of the request this Session serves: every audit row it
    writes, in every commit, carries the same id. Called by get_db."""
    session.info[SAVE_ID_KEY] = _new_save_id()
    session.info[_REQUEST_SAVE_KEY] = True


def _save_id(session) -> str | None:
    """The id of the save the session is writing (see SAVE_ID_KEY)."""
    info = getattr(session, "info", None)
    if not isinstance(info, dict):
        return None
    sid = info.get(SAVE_ID_KEY)
    if not sid:
        sid = info[SAVE_ID_KEY] = _new_save_id()
    return sid


def _after_transaction_end(session, transaction):
    """Outside a request, a commit (or a rollback) ends the save: the next
    write is a new one. A savepoint ending ends nothing."""
    if transaction.parent is not None:
        return
    info = getattr(session, "info", None)
    if isinstance(info, dict) and not info.get(_REQUEST_SAVE_KEY):
        info.pop(SAVE_ID_KEY, None)


# Tables to skip auditing.
# audit_log itself must be skipped to prevent infinite recursion (the
# audit entries we're about to write would themselves trigger writes).
# The others are already audit/log-style tables — every insert into them
# IS the audit event, and double-logging in audit_log only adds noise
# (and risks the same recursion if a future migration adds an `id` set
# via trigger). Keep this set in sync with new audit-style models.
_SKIP_TABLES = {
    "audit_log",  # primary audit table (recursion guard)
    "portal_accesses",  # portal cookie / token claim access log
    "login_attempts",  # admin failed-login tracking
    "oidc_logins",  # ephemeral browser challenges
    "document_audits",  # hash-chain document audit
    "request_keys",  # retry-safe request identities (#292): the payment is the event
    "email_log",  # outbound email send log
    # A bank feed's statements and check images: a row holds a payee and a
    # check number read off a file no API token may see, and the audit log
    # is read by tokens and carried in an accountant's copy. The sync that
    # brought them is the event; which account they belong to is a setting,
    # and that choice is logged.
    "bank_feed_statements",
    "bank_feed_check_images",
}

# Column values that must never be snapshotted into audit JSON — the users
# table is audited (who created/changed accounts matters), its hashes are not.
# The one list, for every action and for settings rows, is
# app/services/audit_redaction.py (2.24.0 gate, NEW-148: an UPDATE copied the
# hash before and after, and a settings row carried its secret value).
_REDACT_COLUMNS = {"password_hash"}


def _serialize_value(val):
    """Convert a value to JSON-serializable form."""
    if val is None:
        return None
    if isinstance(val, (int, bool, str, float)):
        return val
    # Decimal (money) BEFORE the float fallback — float() would round-trip
    # money through binary float and silently lose precision in the audit
    # record (the ledger's record of record). Keep it exact as a string.
    if isinstance(val, Decimal):
        return str(val)
    if isinstance(val, datetime):
        return val.isoformat()
    if hasattr(val, "isoformat"):
        return val.isoformat()
    if hasattr(val, "value"):  # enum
        return val.value
    try:
        return float(val)
    except (TypeError, ValueError):
        return str(val)


def _is_file_content(column) -> bool:
    """A file's bytes (stored_files.data). Never copied into the audit log:
    a deleted W-4 must be gone, not kept as text in audit_log, and a deleted
    row's deferred bytes cannot be loaded after the DELETE anyway. The row's
    name, size and sha256 are logged; they say what the file was."""
    return isinstance(getattr(column, "type", None), LargeBinary)


def _get_instance_dict(instance):
    """Get a dict of column values from a model instance."""
    mapper = inspect(type(instance))
    result = {}
    for col in mapper.columns:
        key = col.key
        if _is_file_content(col):
            continue
        val = getattr(instance, key, None)
        if (
            (key in _REDACT_COLUMNS or is_secret_column(key))
            and isinstance(val, str)
            and val
        ):
            result[key] = REDACTED
            continue
        result[key] = _serialize_value(val)
    return redact_values(getattr(instance, "__tablename__", ""), result)


def log_event(
    db: Session,
    table_name: str,
    record_id: int,
    action: str,
    old_values: dict = None,
    new_values: dict = None,
    changed_fields: list = None,
    source: str = "api",
    username: str | None = None,
):
    """Manually log an audit event. ``username`` names the actor when the
    caller knows it; otherwise the session's own (see _actor)."""
    entry = AuditLog(
        table_name=table_name,
        record_id=record_id,
        action=action,
        old_values=old_values,
        new_values=new_values,
        changed_fields=changed_fields,
        source=source,
        username=username or _actor(db),
        save_id=_save_id(db),
    )
    db.add(entry)


def audited_bulk_delete(db: Session, query) -> int:
    """Delete the rows a query names, with a DELETE audit event for each —
    the event, with the old_values, that deleting the instance through
    the session writes; returns how many.

    The contract for a posted document's line replacement (#289): editing
    a bill's or an invoice's lines, and re-posting its journal, removed
    the old lines with Query.delete(), which never passes through
    session.deleted, so the after_flush hook saw nothing — the edit's own
    UPDATE and the new lines' INSERTs were in the log, the old lines'
    amounts were not. Every caller that replaces lines goes through here,
    in the same transaction as the replacement, so the log carries each
    old line (its account and amounts) and each new one.

    Each row is deleted through the session and flushed here: the hook
    writes its event, and the identity map lets the row go. The first
    version logged each row itself and then bulk-deleted with
    synchronize_session=False, which left the loaded rows in the session;
    when SQLite reused their ids for the new lines, SQLAlchemy warned
    "Identity map already had an identity" on every edit (2.23.0 gate,
    NEW-91)."""
    rows = query.all()
    for row in rows:
        db.delete(row)
    db.flush()
    return len(rows)


def _source(session) -> str:
    """What a change is logged as coming from."""
    # A change made into a closed period with the closing-date password
    # (#342): the override's own row is written by closing_date, and every
    # row this request changes after it carries the same source, so the
    # Closing Date Exceptions report can list what the override touched. A
    # save made by confirming the closed-period warning (no password set,
    # #1277) carries its own source, "closing_date_warned".
    from app.services.closing_date import override_source

    source = "api"
    info = getattr(session, "info", None)
    closing_source = override_source(session)
    if closing_source:
        source = closing_source
    else:
        # a request running an import (#894): "import:<its name>", so a
        # document's Activity says which import made it
        source = (
            (info.get("audit_source") if isinstance(info, dict) else None)
            or acting_source.get()
            or source
        )
    return source


def _after_flush(session, flush_context):
    """SQLAlchemy after_flush event — captures all changes."""
    audit_entries = []
    source = _source(session)
    save_id = _save_id(session)

    # New objects (INSERT)
    for obj in session.new:
        table = getattr(obj, "__tablename__", None)
        if not table or table in _SKIP_TABLES:
            continue
        record_id = getattr(obj, "id", None)
        if record_id is None:
            continue
        new_vals = _get_instance_dict(obj)
        audit_entries.append(
            AuditLog(
                table_name=table,
                record_id=record_id,
                action="INSERT",
                old_values=None,
                new_values=new_vals,
                changed_fields=list(new_vals.keys()),
                source=source,
                username=_actor(session),
                save_id=save_id,
            )
        )

    # Modified objects (UPDATE)
    stored_before = flush_context.attributes.get(_STORED_BEFORE, {})
    for obj in session.dirty:
        table = getattr(obj, "__tablename__", None)
        if not table or table in _SKIP_TABLES:
            continue
        if not session.is_modified(obj, include_collections=False):
            continue
        record_id = getattr(obj, "id", None)
        if record_id is None:
            continue

        insp = inspect(obj)
        old_vals = {}
        new_vals = {}
        changed = []
        file_content = {c.key for c in insp.mapper.columns if _is_file_content(c)}
        # what the row held before this flush, for the fields set while they
        # were not loaded (read in _before_flush; see _unloaded_changes)
        stored = stored_before.get(insp)
        for attr in insp.attrs:
            if attr.key in file_content:
                continue
            hist = attr.history
            if hist.has_changes():
                key = attr.key
                if stored is not None and key in stored and not hist.deleted:
                    old_val = stored[key]
                    new_val = hist.added[0] if hist.added else None
                    if _same_value(insp, key, old_val, new_val):
                        continue  # set to what it already was: no change
                else:
                    old_val = hist.deleted[0] if hist.deleted else None
                    new_val = hist.added[0] if hist.added else None
                if _blank(old_val) and _blank(new_val):
                    # nothing before and nothing after: a form saves its
                    # empty boxes as "" over a record made with none of
                    # them set, and every one of them was listed as changed
                    # beside the real change (round 15)
                    continue
                old_vals[key] = _serialize_value(old_val)
                new_vals[key] = _serialize_value(new_val)
                changed.append(key)
        # a secret moved is noted as moved, never as what it was
        old_vals = redact_values(table, old_vals) or old_vals
        new_vals = redact_values(table, new_vals) or new_vals
        if table == "settings":
            # the row's key is what tells a secret setting from the rest
            key_now = getattr(obj, "key", None)
            from app.services.audit_redaction import sensitive_setting_keys

            if key_now in sensitive_setting_keys():
                for vals in (old_vals, new_vals):
                    if vals.get("value") not in (None, ""):
                        vals["value"] = REDACTED

        if changed:
            audit_entries.append(
                AuditLog(
                    table_name=table,
                    record_id=record_id,
                    action="UPDATE",
                    old_values=old_vals,
                    new_values=new_vals,
                    changed_fields=changed,
                    source=source,
                    username=_actor(session),
                    save_id=save_id,
                )
            )

    # Deleted objects (DELETE)
    for obj in session.deleted:
        table = getattr(obj, "__tablename__", None)
        if not table or table in _SKIP_TABLES:
            continue
        record_id = getattr(obj, "id", None)
        if record_id is None:
            continue
        old_vals = _get_instance_dict(obj)
        audit_entries.append(
            AuditLog(
                table_name=table,
                record_id=record_id,
                action="DELETE",
                old_values=old_vals,
                new_values=None,
                changed_fields=None,
                source=source,
                username=_actor(session),
                save_id=save_id,
            )
        )

    # Add audit entries to session (they'll be flushed in the next flush)
    for entry in audit_entries:
        session.add(entry)


# Log-style tables that keep their own actor column (#894): the audit log
# skips them, so the row itself says who did it. Stamped here, once, for
# every place that writes one.
_ACTOR_STAMPED_TABLES = {"email_log"}


# flush_context.attributes key: {InstanceState: {attribute key: stored value}}
_STORED_BEFORE = "slowbooks_audit_stored_before"


def _unloaded_changes(insp) -> list:
    """The column attributes of a changed object that were set while they
    were not loaded: their history has the new value and no old one.

    A route that commits and then edits an object it loaded before the
    commit sets attributes on an expired object (a commit expires every
    loaded object). SQLAlchemy then keeps no "before" for them, so the UPDATE
    row said null for each and counted a field set to the value it already
    had as changed (2.33.0 round 13, NEW-310: a portal W-4 save logged all
    eleven fields, and a save that changed nothing still wrote a row). A
    loaded NULL is not this case: its history's deleted is [None], and it
    is logged as before."""
    keys = []
    for prop in insp.mapper.column_attrs:
        if len(prop.columns) != 1 or _is_file_content(prop.columns[0]):
            continue
        hist = insp.attrs[prop.key].history
        if hist.added and not hist.deleted and not hist.unchanged:
            keys.append(prop.key)
    return keys


def _read_stored(session, insp, keys) -> dict:
    """The row's stored values for those attributes, read by primary key with
    a plain Core select on the session's connection: no ORM query, so no
    autoflush and nothing about the object or the flush changes. The column
    types turn the values into what a loaded attribute holds (Decimal, an
    enum, a date), so they compare and serialize the way loaded ones do."""
    mapper = insp.mapper
    columns = [mapper.column_attrs[key].columns[0] for key in keys]
    where = and_(*(col == val for col, val in zip(mapper.primary_key, insp.identity)))
    conn = session.connection(bind_arguments={"mapper": mapper})
    row = conn.execute(select(*columns).where(where)).first()
    return dict(zip(keys, row)) if row is not None else {}


def log_moved(session, row, before: dict) -> None:
    """An UPDATE event for what the database changed on `row` itself (#1843:
    an invoice's balance when a payment is applied to it), from the values
    the object held before. No flush carries such a change, so _after_flush
    cannot see it. Nothing in a session the hooks are not on."""
    if not session.info.get(_AUDITED):
        return
    insp = inspect(row)
    moved = {
        key: (old, getattr(row, key))
        for key, old in before.items()
        if not _same_value(insp, key, old, getattr(row, key))
    }
    if not moved:
        return
    log_event(
        session,
        row.__tablename__,
        row.id,
        "UPDATE",
        old_values={k: _serialize_value(old) for k, (old, _new) in moved.items()},
        new_values={k: _serialize_value(new) for k, (_old, new) in moved.items()},
        changed_fields=list(moved),
        source=_source(session),
    )


def _blank(value) -> bool:
    """A field with nothing in it: not set, or text with no characters."""
    return value is None or (isinstance(value, str) and value == "")


def _same_value(insp, key, stored, new) -> bool:
    """The comparison SQLAlchemy makes for a loaded attribute (its column
    type's compare_values), so a stored 16.00 and a new 16 are the same here
    as they are when the object was loaded."""
    column = insp.mapper.column_attrs[key].columns[0]
    return bool(column.type.compare_values(stored, new))


def _read_before_values(session, flush_context) -> None:
    """For each changed object with fields set while unloaded, read what its
    row holds now, before the flush writes over it; _after_flush uses it as
    the before value. One select per such object, none for any other."""
    stored = {}
    for obj in session.dirty:
        table = getattr(obj, "__tablename__", None)
        if not table or table in _SKIP_TABLES:
            continue
        insp = inspect(obj)
        identity = insp.identity
        # one table and a known, whole primary key; anything else keeps the
        # unknown before value (null) it always had
        if (
            identity is None
            or None in identity
            or len(insp.mapper.tables) != 1
            or len(identity) != len(insp.mapper.primary_key)
        ):
            continue
        keys = _unloaded_changes(insp)
        if not keys:
            continue
        try:
            values = _read_stored(session, insp, keys)
        except Exception:
            # the extra read only makes the log more exact: if it fails, the
            # row is logged as before (no before value) and the save goes on.
            # (It reads the very row the flush is about to update, so a
            # failure in the database itself would stop that UPDATE too.)
            continue
        if values:
            stored[insp] = values
    if stored:
        flush_context.attributes[_STORED_BEFORE] = stored


def _before_flush(session, flush_context, instances):
    """Name the actor on a new email-log row that does not name one, and read
    the before values the after_flush hook cannot know (_read_before_values)."""
    session.info[_AUDITED] = True
    for obj in session.new:
        if getattr(obj, "__tablename__", None) not in _ACTOR_STAMPED_TABLES:
            continue
        if getattr(obj, "username", None) is None:
            try:
                obj.username = _actor(session)
            except Exception:
                pass  # attribution must never break a write
    _read_before_values(session, flush_context)


_HOOKED_FLAG = "_slowbooks_audit_hook_attached"
# session.info: this session's flushes are audited
_AUDITED = "slowbooks_audited"


def register_audit_hooks(session_factory):
    """Register the after_flush hook on the session factory.

    Idempotent: registering the same factory twice would otherwise attach
    the listener twice and write duplicate audit_log rows for every change.

    Uses a sentinel attribute on the factory rather than `event.contains`.
    Under the pytest test suite many short-lived sessionmakers are created
    and GC'd in sequence; CPython's allocator readily reuses the freed id,
    and SQLAlchemy's event registry can hold a stale entry against that
    id from a prior (collected) factory. `event.contains` then returns a
    false-positive True for the *new* factory, so `event.listen` is skipped
    and the new factory ends up with no listener attached — every flush
    bypasses the audit hook silently. The sentinel attribute lives on the
    factory instance itself, so id-reuse cannot leak across instances.
    """
    if getattr(session_factory, _HOOKED_FLAG, False):
        return
    event.listen(session_factory, "before_flush", _before_flush)
    event.listen(session_factory, "after_flush", _after_flush)
    event.listen(session_factory, "after_transaction_end", _after_transaction_end)
    setattr(session_factory, _HOOKED_FLAG, True)
