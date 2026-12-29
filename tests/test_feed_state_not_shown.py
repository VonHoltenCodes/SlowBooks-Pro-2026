"""What a bank feed keeps for itself is not a setting anyone reads.

A feed stores the accounts it last saw at the bank (their names, last four
digits and balances), which of them is which bank account here, and where
each left off, in the settings table. Those rows went out with every other
setting: in `GET /api/settings`, which every role and every API token can
read and which email templates are drawn from; in the audit log, value and
all, each time a balance moved; and in an accountant's copy.

The statements and check images a feed keeps are held closer still: no
setting, no audit snapshot, and no row or byte of them in a copy.
"""

import json

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.database import engine_kwargs
from app.models.audit import AuditLog
from app.models.settings import Settings
from app.services import company_file
from app.services.audit_redaction import REDACTED
from app.services.ledgersync_service import _last_four_only
from app.services.settings_service import (
    FEED_SEEN_KEYS,
    FEED_STATE_KEYS,
    DEFAULT_SETTINGS,
    get_all_settings,
    get_setting_raw,
    set_setting,
)
from tests import test_ledgersync
from tests.test_ledgersync import (
    ACCOUNT,
    ACCOUNTS,
    DOCUMENTS,
    account,
    connect_and_map,
    documents_account,
    page,
)

# LedgerSync as the feed's own tests stand it up, and a bank account to map
fake = test_ledgersync.fake
bank = test_ledgersync.bank

BALANCE = "4321.09"
PAYEE = b"A private payee"


def _seen_again(client, fake, **changes):
    """The bank reports the account again, changed."""
    fake.answers["GET", ACCOUNTS] = page(account(**changes))
    r = client.post("/api/ledgersync/refresh")
    assert r.status_code == 200, r.text


def _settings_rows(db_session, key):
    db_session.expire_all()
    row = db_session.query(Settings).filter(Settings.key == key).one()
    return (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "settings", AuditLog.record_id == row.id)
        .order_by(AuditLog.id)
        .all()
    )


def test_the_settings_answer_has_none_of_a_feeds_own_state(
    client, db_session, bank, fake
):
    connect_and_map(client, bank)
    _seen_again(client, fake, current_balance=BALANCE)
    # it is kept, and the feed's own page still shows it
    assert BALANCE in get_setting_raw(db_session, "ledgersync_accounts_cache")
    assert BALANCE in client.get("/api/ledgersync/status").text
    # so is the bank account chosen for a statements-and-images account
    fake.answers["GET", ACCOUNTS] = page(
        account(current_balance=BALANCE), documents_account()
    )
    assert client.post("/api/ledgersync/refresh").status_code == 200
    r = client.post(
        "/api/ledgersync/documents/link", json={"mapping": {DOCUMENTS: bank.id}}
    )
    assert r.status_code == 200, r.text
    assert DOCUMENTS in get_setting_raw(db_session, "ledgersync_document_map")
    answer = client.get("/api/settings")
    assert answer.status_code == 200
    assert not FEED_STATE_KEYS & set(answer.json())
    assert BALANCE not in answer.text and ACCOUNT not in answer.text
    assert DOCUMENTS not in answer.text
    # nor what email templates and every other reader are given
    db_session.expire_all()
    assert not FEED_STATE_KEYS & set(get_all_settings(db_session))


def test_a_save_does_not_write_a_feeds_state(client, db_session, bank, fake):
    connect_and_map(client, bank)
    # one that a Save would write if it were sent (it is among the settings
    # every company starts with), and one that is not
    assert "simplefin_account_map" in DEFAULT_SETTINGS
    kept = json.dumps({"ACT-1": bank.id})
    set_setting(db_session, "simplefin_account_map", kept)
    db_session.commit()
    before = get_setting_raw(db_session, "ledgersync_account_map")
    r = client.put(
        "/api/settings",
        json={
            "company_name": "Harbor Light",
            "simplefin_account_map": "{}",
            "ledgersync_account_map": "{}",
        },
    )
    assert r.status_code == 200, r.text
    db_session.expire_all()
    assert get_setting_raw(db_session, "company_name") == "Harbor Light"
    assert get_setting_raw(db_session, "simplefin_account_map") == kept
    assert get_setting_raw(db_session, "ledgersync_account_map") == before


def test_the_audit_log_says_what_a_feed_saw_changed_and_not_to_what(
    client, db_session, bank, fake
):
    connect_and_map(client, bank)
    _seen_again(client, fake, current_balance=BALANCE)
    rows = _settings_rows(db_session, "ledgersync_accounts_cache")
    assert any(r.action == "UPDATE" for r in rows)
    for r in rows:
        for values in (r.old_values, r.new_values):
            if values and values.get("value"):
                assert values["value"] == REDACTED
    log = client.get("/api/audit?table_name=settings&limit=500")
    assert log.status_code == 200
    assert BALANCE not in log.text
    # which account is which is a person's choice, and stays in the log
    mapped = _settings_rows(db_session, "ledgersync_account_map")
    assert any(
        r.new_values and bank.id in json.loads(r.new_values["value"]).values()
        for r in mapped
    )


def test_every_seen_key_is_a_feeds_state():
    assert FEED_SEEN_KEYS <= FEED_STATE_KEYS


def test_a_row_written_before_this_is_redacted_when_it_is_read(
    client, db_session, bank, fake
):
    """A changed row's snapshot holds its value and not its key, so an older
    version's row can be told only by the setting's id."""
    connect_and_map(client, bank)
    row = (
        db_session.query(Settings)
        .filter(Settings.key == "ledgersync_accounts_cache")
        .one()
    )
    old = json.dumps([{"name": "Operating", "balance": BALANCE}])
    db_session.add(
        AuditLog(
            table_name="settings",
            record_id=row.id,
            action="UPDATE",
            old_values={"value": "[]"},
            new_values={"value": old},
            changed_fields=["value"],
            source="api",
            username="admin",
        )
    )
    db_session.commit()
    log = client.get(f"/api/audit?table_name=settings&record_id={row.id}")
    assert log.status_code == 200 and log.json()
    assert BALANCE not in log.text
    assert all(
        r["new_values"]["value"] == REDACTED
        for r in log.json()
        if (r["new_values"] or {}).get("value")
    )
    # the audit log in the year-end package reads the same way
    from app.services.closing_date_exceptions import fields_of, record_names

    written = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "settings", AuditLog.record_id == row.id)
        .all()
    )
    names = record_names(db_session)
    assert BALANCE not in json.dumps([fields_of(r, names) for r in written])


def test_an_accountants_copy_carries_no_feed_state(tmp_path):
    from app.services.accountants_copy import _strip_owner

    plain = tmp_path / "copy.db"
    conn = company_file.connect_raw(plain, None)
    conn.execute(
        "CREATE TABLE settings (id INTEGER PRIMARY KEY, key TEXT UNIQUE, value TEXT)"
    )
    conn.execute(
        "CREATE TABLE audit_log (id INTEGER PRIMARY KEY, table_name TEXT, "
        "record_id INTEGER, action TEXT, old_values TEXT, new_values TEXT)"
    )
    cache = json.dumps([{"name": "Operating", "balance": BALANCE}])
    for n, key in enumerate(sorted(FEED_STATE_KEYS), start=1):
        conn.execute("INSERT INTO settings VALUES (?, ?, ?)", (n, key, cache))
    conn.execute("INSERT INTO settings VALUES (90, 'company_name', 'Harbor Light')")
    # a statement and a check image a feed kept, and a file that is not one
    conn.execute(
        "CREATE TABLE stored_files (id INTEGER PRIMARY KEY, kind TEXT, data BLOB)"
    )
    conn.execute(
        "CREATE TABLE bank_feed_statements (id INTEGER PRIMARY KEY, "
        "external_id TEXT, stored_file_id INTEGER)"
    )
    conn.execute(
        "CREATE TABLE bank_feed_check_images (id INTEGER PRIMARY KEY, "
        "external_id TEXT, payee TEXT, check_number TEXT, stored_file_id INTEGER)"
    )
    for n, kind in enumerate(("bank_statement", "check_image", "attachment"), 1):
        conn.execute(
            "INSERT INTO stored_files VALUES (?, ?, ?)",
            (n, kind, b"fernet:v1:" + PAYEE),
        )
    conn.execute("INSERT INTO bank_feed_statements VALUES (1, 'stmt_FDE_1', 1)")
    conn.execute(
        "INSERT INTO bank_feed_check_images VALUES (1, 'chk_FDE_1', ?, '1001', 2)",
        (PAYEE.decode(),),
    )
    seen = sorted(FEED_STATE_KEYS).index("ledgersync_accounts_cache") + 1
    conn.execute(
        "INSERT INTO audit_log VALUES (1, 'settings', ?, 'UPDATE', ?, ?)",
        (seen, json.dumps({"value": "[]"}), json.dumps({"value": cache})),
    )
    conn.execute(
        "INSERT INTO audit_log VALUES (2, 'settings', 90, 'UPDATE', ?, ?)",
        (json.dumps({"value": "Harbor"}), json.dumps({"value": "Harbor Light"})),
    )
    conn.commit()
    conn.close()
    _strip_owner(
        plain,
        {
            "copy_id": "c" * 36,
            "token": "t" * 64,
            "dividing_date": "2026-03-31",
            "made_at": "2026-10-20T00:00:00+00:00",
            "company_name": "Harbor Light",
            "last_txn_id": 0,
        },
    )
    conn = company_file.connect_raw(plain, None)
    try:
        keys = {r[0] for r in conn.execute("SELECT key FROM settings")}
        files = [tuple(r) for r in conn.execute("SELECT id, kind FROM stored_files")]
        kept = [
            conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
            for table in ("bank_feed_statements", "bank_feed_check_images")
        ]
        log = {
            r[0]: (r[1], r[2])
            for r in conn.execute("SELECT id, old_values, new_values FROM audit_log")
        }
    finally:
        conn.close()
    assert not FEED_STATE_KEYS & keys and "company_name" in keys
    # no statement or check image, row or bytes; an attachment stays
    assert kept == [0, 0]
    assert files == [(3, "attachment")]
    assert BALANCE not in json.dumps(log)
    assert json.loads(log[1][1])["value"] == REDACTED
    # an ordinary setting's change is still there to read
    assert json.loads(log[2][1])["value"] == "Harbor Light"


def test_a_number_in_an_account_name_is_cut_to_its_last_four(client, bank, fake):
    number = "".join(str((n * 7 + 3) % 10) for n in range(12))
    assert _last_four_only(f"Operating {number}") == f"Operating …{number[-4:]}"
    spaced = f"{number[:4]} {number[4:8]}-{number[8:]}"
    assert _last_four_only(f"Checking {spaced}") == f"Checking …{number[-4:]}"
    # a year, a range of years, a date, a branch or a short number is part
    # of the name
    for name in (
        "Payroll 2026",
        "Tax Reserve 2025-2026",
        "Payroll 2026-01-15",
        "Q4 2026 2027 plan",
        "2024 2025 2026 plan",
        "Branch 0042 Savings",
        "Reserve 123456",
    ):
        assert _last_four_only(name) == name
    # the other feeds keep a name the same way
    from app.services import mercury_service, simplefin_service

    seen = simplefin_service.account_summaries(
        {"accounts": [{"id": "ACT-1", "name": f"Operating {number}"}]}
    )
    assert seen[0]["name"] == f"Operating …{number[-4:]}"
    assert mercury_service.last_four_only is simplefin_service.last_four_only
    connect_and_map(client, bank)
    _seen_again(client, fake, name=f"Operating {number}", mask=number)
    status = client.get("/api/ledgersync/status")
    assert number not in status.text
    assert f"Operating …{number[-4:]}" in status.text


def test_a_database_error_does_not_carry_the_values_it_was_run_with(tmp_path):
    from sqlalchemy import create_engine

    url = f"sqlite:///{tmp_path / 'errors.db'}"
    kwargs = engine_kwargs(url)
    assert kwargs["hide_parameters"] is True
    engine = create_engine(url, **kwargs)
    payee = "A private payee's words"
    try:
        with engine.begin() as conn:
            conn.execute(text("CREATE TABLE lines (payee TEXT UNIQUE)"))
            conn.execute(text("INSERT INTO lines VALUES (:p)"), {"p": payee})
        try:
            with engine.begin() as conn:
                conn.execute(text("INSERT INTO lines VALUES (:p)"), {"p": payee})
        except IntegrityError as exc:
            assert payee not in str(exc)
        else:
            raise AssertionError("the second row was not refused")
    finally:
        engine.dispose()
