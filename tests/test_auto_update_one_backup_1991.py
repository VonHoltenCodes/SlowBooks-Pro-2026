"""Automatic updates (#1991): the copies before an update are made once.

On a Mac the disk image is offered once a day until the person drags it
over; the company files were copied again at every one of those closes.
Now there is one run of the copies for each offered version. On Windows a
close that stopped on a company that could not be copied does not copy
the others again the same day.
"""

import json
import sqlite3
from datetime import timedelta

import pytest

from app.services import auto_update, auto_update_desktop
from tests.test_auto_update_1991 import _manifest
from tests.test_auto_update_desktop_1991 import _Desk


@pytest.fixture
def mac(tmp_path):
    d = _Desk(tmp_path, mode="mac-prepare", plat="macos")
    d.on()
    d.stage()
    return d


@pytest.fixture
def desk(tmp_path):
    d = _Desk(tmp_path)
    d.on()
    d.stage()
    return d


# ---------------------------------------------------------------------------
# The Mac: one run for each offered version
# ---------------------------------------------------------------------------


def test_the_copies_are_made_once_however_many_days_it_is_offered(mac):
    assert mac.closed() == "offered"
    for _ in range(5):
        mac.now += timedelta(days=1)
        assert mac.closed() == "offered"
    assert mac.log.count("backup") == 1
    assert len(mac.opened) == 6
    done = mac.state()["backed_up"]
    assert done["complete"] is True and done["companies"] == ["harbor.db"]


def test_a_newer_version_offered_gets_its_own_copies(mac):
    assert mac.closed() == "offered"
    mac.now += timedelta(days=1)
    newer = "99.1.0"
    mac.stage(version=newer)
    mac.manifest = _manifest(newer)
    assert mac.closed() == "offered"
    assert mac.log.count("backup") == 2
    assert mac.state()["backed_up"]["version"] == newer


def test_a_run_that_failed_is_not_the_one_run(mac):
    mac.backup_results = [
        {"company": "harbor.db", "made": "harbor_x.db"},
        {"company": "reef.db", "failed": "its file could not be copied"},
    ]
    assert mac.closed() == "backup-failed"
    assert mac.state()["backed_up"]["complete"] is False
    mac.now += timedelta(days=1)
    mac.backup_results = [
        {"company": "harbor.db", "made": "harbor_y.db"},
        {"company": "reef.db", "made": "reef_y.db"},
    ]
    assert mac.closed() == "offered"
    assert mac.log.count("backup") == 2
    mac.now += timedelta(days=1)
    assert mac.closed() == "offered"
    assert mac.log.count("backup") == 2


def test_the_mac_message_still_says_a_copy_was_made(mac):
    assert mac.closed() == "offered"
    mac.now += timedelta(days=1)
    assert mac.closed() == "offered"
    assert all("A copy of every company file was made" in t for t in mac.told)


# ---------------------------------------------------------------------------
# Windows: not again the same day
# ---------------------------------------------------------------------------


def test_what_was_copied_today_is_not_copied_again_after_a_failure(desk):
    desk.backup_results = [
        {"company": "harbor.db", "made": "harbor_x.db"},
        {"company": "reef.db", "failed": "its file could not be copied"},
    ]
    assert desk.closed() == "backup-failed"
    assert desk.backup_skips == [frozenset()]
    desk.backup_results = [{"company": "reef.db", "made": "reef_x.db"}]
    desk.now += timedelta(hours=1)
    assert desk.closed() == "installing"
    assert desk.backup_skips[-1] == frozenset({"harbor.db"})
    done = desk.state()["backed_up"]
    assert done["companies"] == ["harbor.db", "reef.db"] and done["complete"]


def test_the_next_day_every_company_is_copied_again(desk):
    desk.backup_results = [
        {"company": "harbor.db", "made": "harbor_x.db"},
        {"company": "reef.db", "failed": "its file could not be copied"},
    ]
    assert desk.closed() == "backup-failed"
    desk.now += timedelta(days=1)
    desk.backup_results = [
        {"company": "harbor.db", "made": "harbor_y.db"},
        {"company": "reef.db", "made": "reef_y.db"},
    ]
    assert desk.closed() == "installing"
    assert desk.backup_skips[-1] == frozenset()


def test_windows_copies_on_the_day_it_installs_even_after_a_good_run(desk):
    """A good run yesterday and no install after it: the books have
    changed since, so today's install has today's copies."""
    state = desk.state()
    state["backed_up"] = {
        "version": state["staged"]["version"],
        "day": auto_update_desktop._day(desk.now - timedelta(days=1)),
        "companies": ["harbor.db"],
        "complete": True,
    }
    auto_update.save_state(desk.places.state, state)
    assert desk.closed() == "installing"
    assert desk.backup_skips == [frozenset()]


# ---------------------------------------------------------------------------
# The real copies leave out what they are told was made
# ---------------------------------------------------------------------------


def test_the_listed_companies_already_copied_are_left_out(tmp_path, monkeypatch):
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    companies = tmp_path / "companies"
    companies.mkdir()
    for name in ("harbor.db", "reef.db"):
        with sqlite3.connect(companies / name) as db:
            db.execute("create table t (x)")
    (tmp_path / "companies.json").write_text(
        json.dumps(
            {
                "companies": [
                    {"name": "Harbor", "file": "harbor.db"},
                    {"name": "Reef", "file": "reef.db"},
                ],
                "last_opened": None,
            }
        ),
        encoding="utf-8",
    )
    first = auto_update_desktop.backup_listed_companies()
    assert [r["company"] for r in first] == ["harbor.db", "reef.db"]
    assert all(r.get("made") for r in first)
    second = auto_update_desktop.backup_listed_companies(frozenset({"harbor.db"}))
    assert [r["company"] for r in second] == ["reef.db"] and second[0].get("made")
    # a list that cannot be read still fails closed, whatever was made before
    (tmp_path / "companies.json").write_text("{", encoding="utf-8")
    third = auto_update_desktop.backup_listed_companies(frozenset({"harbor.db"}))
    assert third[0].get("failed")
