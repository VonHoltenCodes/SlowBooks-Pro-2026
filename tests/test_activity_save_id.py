"""Activity tells one save from the next by the save's id (2.33.1), not by
the clock.

Every audit row one save writes carries the same random save_id: every row
of one request, however many times it commits, or of one commit outside a
request. A record's Activity groups rows by that id, so a save whose rows
were stamped seconds apart (a stalled machine) is still one entry, and two
saves by the same person in the same second are two. Rows written before the
column existed have none and are grouped by the clock exactly as before.
"""

from datetime import timedelta

import pytest

from app.models.audit import AuditLog
from app.models.contacts import Customer
from app.services.audit import begin_request_save, log_event
from tests.test_document_activity_894 import _activity, _age, _customer, _invoice


def _rows_after(db, last_id):
    return db.query(AuditLog).filter(AuditLog.id > last_id).order_by(AuditLog.id).all()


def _last_id(db):
    row = db.query(AuditLog).order_by(AuditLog.id.desc()).first()
    return row.id if row else 0


def _edit(client, db, inv_id, body):
    """One save of the invoice; its audit rows."""
    before = _last_id(db)
    r = client.put(f"/api/invoices/{inv_id}", json=body)
    assert r.status_code == 200, r.text
    rows = _rows_after(db, before)
    assert rows, "the save wrote no audit rows"
    return rows


def _stamp(db, rows, when, step=0):
    """Stamp a save's rows from `when`, `step` seconds apart."""
    for i, row in enumerate(rows):
        row.timestamp = when + timedelta(seconds=i * step)
    db.commit()


def _kinds(client, inv_id):
    return [e["kind"] for e in _activity(client, "invoice", inv_id)["events"]]


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    """The chart an invoice posts to."""


_LINE = {"description": "work", "quantity": 1, "rate": 100, "line_order": 0}


def test_every_row_of_one_save_has_one_id_and_the_next_save_another(client, db_session):
    cust = _customer(client)
    first = _rows_after(db_session, 0)
    inv = _invoice(client, cust["id"])
    made = _rows_after(db_session, first[-1].id if first else 0)
    edit = _edit(
        client, db_session, inv["id"], {"due_date": "2026-07-15", "lines": [_LINE]}
    )
    ids = {r.save_id for r in made}
    assert len(ids) == 1 and None not in ids, ids
    # random, 32 hex characters: nothing about who saved or when
    (sid,) = ids
    assert len(sid) == 32 and int(sid, 16) >= 0
    assert {r.save_id for r in edit} != ids
    assert len({r.save_id for r in edit}) == 1


def test_a_save_stamped_seconds_apart_is_one_entry(client, db_session):
    cust = _customer(client)
    inv = _invoice(client, cust["id"])
    _age(db_session)
    rows = _edit(
        client,
        db_session,
        inv["id"],
        {
            "due_date": "2026-07-15",
            "lines": [_LINE | {"quantity": 2}, _LINE | {"description": "more"}],
        },
    )
    assert len(rows) > 1
    # a stalled machine: three seconds between each of the save's rows
    _stamp(db_session, rows, rows[0].timestamp, step=3)
    assert _kinds(client, inv["id"]) == ["edited", "created"]


def test_two_saves_in_one_second_are_two_entries(client, db_session):
    cust = _customer(client)
    inv = _invoice(client, cust["id"])
    _age(db_session)
    one = _edit(client, db_session, inv["id"], {"due_date": "2026-07-15"})
    two = _edit(client, db_session, inv["id"], {"due_date": "2026-07-31"})
    _stamp(db_session, one + two, one[0].timestamp)
    events = _activity(client, "invoice", inv["id"])["events"]
    assert [e["kind"] for e in events] == ["edited", "edited", "created"], events


def _forget_ids(db, rows):
    """Rows as a book written before 2.33.1 holds them: no save id."""
    for row in rows:
        row.save_id = None
    db.commit()


def test_rows_from_before_keep_the_clock_rule(client, db_session):
    cust = _customer(client)
    inv = _invoice(client, cust["id"])
    _age(db_session)
    one = _edit(client, db_session, inv["id"], {"due_date": "2026-07-15"})
    two = _edit(client, db_session, inv["id"], {"due_date": "2026-07-31"})
    _forget_ids(db_session, _rows_after(db_session, 0))
    # in the same second: read as one save, as they always were
    _stamp(db_session, one + two, one[0].timestamp)
    assert _kinds(client, inv["id"]) == ["edited", "created"]
    # far apart: two
    _stamp(db_session, two, one[0].timestamp + timedelta(minutes=5))
    assert _kinds(client, inv["id"]) == ["edited", "edited", "created"]


def test_an_old_row_never_joins_a_new_save_however_close(client, db_session):
    cust = _customer(client)
    inv = _invoice(client, cust["id"])
    _age(db_session)
    old = _edit(client, db_session, inv["id"], {"due_date": "2026-07-15"})
    new = _edit(client, db_session, inv["id"], {"due_date": "2026-07-31"})
    _forget_ids(db_session, old)
    when = old[0].timestamp
    _stamp(db_session, old + new, when)
    assert _kinds(client, inv["id"]) == ["edited", "edited", "created"]
    # and a new save's rows stay one entry with an old save's rows between
    # them in time
    _stamp(db_session, new, when, step=4)
    _stamp(db_session, old, when + timedelta(seconds=2))
    assert _kinds(client, inv["id"]) == ["edited", "edited", "created"]


def test_a_request_is_one_save_however_many_times_it_commits(db_session):
    begin_request_save(db_session)
    a = Customer(name="Sample A", is_active=True)
    db_session.add(a)
    db_session.commit()
    a.name = "Sample A2"
    db_session.commit()
    log_event(db_session, "customers", a.id, "NOTE", new_values={"note": "x"})
    db_session.commit()
    rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.record_id == a.id, AuditLog.table_name == "customers")
        .all()
    )
    assert [r.action for r in rows] == ["INSERT", "UPDATE", "NOTE"]
    assert len({r.save_id for r in rows}) == 1 and rows[0].save_id


def test_outside_a_request_each_commit_is_its_own_save(db_session):
    a = Customer(name="Sample B", is_active=True)
    db_session.add(a)
    db_session.flush()
    a.name = "Sample B1"
    db_session.commit()  # one save: both flushes
    a.name = "Sample B2"
    db_session.commit()
    savepoint = db_session.begin_nested()
    a.name = "Sample B3"
    savepoint.commit()  # a savepoint released: the save goes on
    a.name = "Sample B4"
    db_session.commit()
    a.name = "Sample B5"
    db_session.flush()
    db_session.rollback()  # nothing kept; the next write is a new save
    log_event(db_session, "customers", a.id, "NOTE", new_values={"note": "y"})
    db_session.commit()
    rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.record_id == a.id, AuditLog.table_name == "customers")
        .order_by(AuditLog.id)
        .all()
    )
    assert [r.action for r in rows] == ["INSERT"] + ["UPDATE"] * 4 + ["NOTE"]
    ids = [r.save_id for r in rows]
    assert None not in ids
    assert ids[0] == ids[1]  # made and renamed in one commit
    assert ids[2] not in ids[:2]
    assert ids[3] == ids[4] and ids[3] not in ids[:3]
    assert ids[5] not in ids[:5]


def test_the_audit_log_page_does_not_show_the_id(client):
    _customer(client)
    r = client.get("/api/audit?limit=5")
    assert r.status_code == 200, r.text
    assert r.json() and all("save_id" not in row for row in r.json())


# ── the AI key's provider, read from the audit log by save ─────────────────


def _settings_saves(db_session, *writes):
    """Audit rows of the provider ("p") and key ("k") settings, in id order:
    (kind, value, save id, seconds after a fixed time)."""
    from datetime import datetime

    from app.models.settings import Settings
    from tests.test_ai_key_provider import ANT_KEY, _forget_history, _history

    _history(db_session, {"ai_provider": "anthropic", "ai_api_key": ANT_KEY})
    _forget_history(db_session)
    ids = dict(db_session.query(Settings.key, Settings.id))
    when = datetime(2026, 9, 2, 9, 0, 0)
    for kind, value, save, seconds in writes:
        db_session.add(
            AuditLog(
                table_name="settings",
                record_id=ids["ai_provider"] if kind == "p" else ids["ai_api_key"],
                action="UPDATE",
                new_values={"value": value},
                timestamp=when + timedelta(seconds=seconds),
                save_id=save,
            )
        )
        db_session.flush()
    db_session.commit()


def test_a_keys_save_is_its_rows_not_its_second(db_session):
    from app.routes.analytics import _owner_from_audit

    # one save stamped across two seconds, its key logged ahead of its own
    # provider: that provider's key
    _settings_saves(db_session, ("k", "fernet:v1:x", "s1", 0), ("p", "grok", "s1", 1))
    assert _owner_from_audit(db_session) == "grok"


def test_two_saves_in_one_second_are_told_apart_by_their_ids(db_session):
    from app.routes.analytics import _owner_from_audit

    # a Custom key saved, then a switch to OpenAI in the same second: the
    # key stays Custom's (without ids the second could not be told apart)
    _settings_saves(
        db_session,
        ("p", "custom", "s1", 0),
        ("k", "fernet:v1:x", "s1", 0),
        ("p", "openai", "s2", 0),
    )
    assert _owner_from_audit(db_session) == "custom"


def test_the_id_stands_in_for_the_clock_only():
    """Rows of one save under another source are a group of their own, as
    they were when the clock grouped them: an entry is worded from its first
    row, and a change made past the closing date must still say so."""
    from types import SimpleNamespace

    from app.services.activity import _group

    def row(i, source, username="pat", save_id="a" * 32):
        return SimpleNamespace(
            id=i, save_id=save_id, username=username, source=source, timestamp=None
        )

    rows = [
        row(1, "api"),
        row(2, "api"),
        row(3, "closing_date_override"),
        row(4, "closing_date_override"),
        row(5, "api", save_id="b" * 32),
        row(6, "api", username="lee"),
    ]
    assert [[r.id for r in g] for g in _group(rows)] == [[1, 2], [3, 4], [5], [6]]
