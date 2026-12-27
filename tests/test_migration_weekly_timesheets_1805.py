"""Existing native and imported time survive the additive weekly migration."""

from pathlib import Path
import sqlite3

from alembic import command
from alembic.config import Config

ROOT = Path(__file__).resolve().parents[1]
PREV = "c1099e5a7b301"
REVISION = "1805a7e5c001"
LAST = "1805a7e5c003"


def test_weekly_columns_upgrade_and_downgrade_keep_original_time(tmp_path):
    path = tmp_path / "old.db"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + path.as_posix()
    command.upgrade(cfg, PREV)
    with sqlite3.connect(path) as db:
        db.execute(
            "INSERT INTO employees (id, first_name, last_name, pay_type, pay_rate, pay_frequency, filing_status, state_allowances, state_extra_withholding) VALUES (1, 'Lee', 'Park', 'HOURLY', 20, 'BIWEEKLY', 'SINGLE', 0, 0)"
        )
        db.execute(
            "INSERT INTO time_entries (id, employee_id, date, hours_regular, status, source, service, customer_job) VALUES (1, 1, '2026-09-14', 8, 'APPROVED', 'quickbooks', 'Labor', 'Old client')"
        )
    command.upgrade(cfg, REVISION)
    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT hours_regular, source, service, customer_job, customer_id, work_type_id, billable, portal_entered, return_reason FROM time_entries"
        ).fetchone() == (8, "quickbooks", "Labor", "Old client", None, None, 0, 0, None)
        assert {r[2] for r in db.execute("PRAGMA foreign_key_list(time_entries)")} >= {
            "customers",
            "items",
        }
    command.stamp(cfg, PREV)
    command.upgrade(cfg, REVISION)  # fresh-schema/idempotence path
    command.downgrade(cfg, PREV)
    with sqlite3.connect(path) as db:
        assert db.execute(
            "SELECT hours_regular, source, service, customer_job FROM time_entries"
        ).fetchone() == (8, "quickbooks", "Labor", "Old client")
        assert "customer_id" not in {
            r[1] for r in db.execute("PRAGMA table_info(time_entries)")
        }


def test_upgrade_from_the_step_before_keeps_what_came_before(tmp_path):
    # one chain: the timesheet steps follow the API pack column and the rest
    for start in (PREV,):
        path = tmp_path / f"{start}.db"
        cfg = Config(str(ROOT / "alembic.ini"))
        cfg.set_main_option("script_location", str(ROOT / "migrations"))
        cfg.attributes["database_url"] = "sqlite:///" + path.as_posix()
        command.upgrade(cfg, start)
        # the timesheet steps by name: later steps follow them
        command.upgrade(cfg, LAST)
        command.downgrade(cfg, REVISION)
        with sqlite3.connect(path) as db:
            assert "ix_time_entries_employee_date_id" not in {
                r[1] for r in db.execute("PRAGMA index_list(time_entries)")
            }
        command.upgrade(cfg, LAST)
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT version_num FROM alembic_version").fetchall() == [
                ("1805a7e5c003",)
            ]
            assert "ix_time_entries_employee_date_id" in {
                r[1] for r in db.execute("PRAGMA index_list(time_entries)")
            }
            assert "pack" in {r[1] for r in db.execute("PRAGMA table_info(api_tokens)")}
            assert "work_type_id" in {
                r[1] for r in db.execute("PRAGMA table_info(time_entries)")
            }
