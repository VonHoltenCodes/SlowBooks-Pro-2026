"""Automatic updates (#1991): the backups before an install fail closed.

A company list that cannot be read, or an entry in it that cannot be
backed up, is a failed backup: nothing is installed. Only "no companies
yet" (no list and no company file) is an empty success. The list itself is
written to a file beside it and moved into place, so a reader never sees
half of it.
"""

import json
import os

import pytest

from app.services import (
    auto_update_admin,
    auto_update_desktop,
    auto_update_server,
    company_service,
)
from tests.test_auto_update_desktop_1991 import _Desk
from tests.test_served_companies import served  # noqa: F401  (the fixture)

NEW = "99.0.0"


# ---------------------------------------------------------------------------
# The list, read strictly
# ---------------------------------------------------------------------------


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    (tmp_path / "companies").mkdir()
    return tmp_path


def _list(data, companies):
    (data / "companies.json").write_text(
        json.dumps({"companies": companies, "last_opened": None}), encoding="utf-8"
    )


def test_no_list_reads_as_none_and_a_good_one_as_itself(data):
    assert company_service.read_manifest_strict() is None
    _list(data, [{"name": "Harbor", "file": "harbor.db"}])
    assert company_service.read_manifest_strict()["companies"] == [
        {"name": "Harbor", "file": "harbor.db"}
    ]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "{",
        '{"companies": [{"name": "Harbor", "fi',
        "[]",
        '{"companies": {"a": 1}}',
        '{"companies": ["harbor.db"]}',
        '{"last_opened": null}',
    ],
)
def test_a_list_that_does_not_read_as_one_is_an_error_not_an_empty_list(data, text):
    (data / "companies.json").write_text(text, encoding="utf-8")
    with pytest.raises(company_service.ManifestUnreadable):
        company_service.read_manifest_strict()
    # everyone else is answered as before
    assert isinstance(company_service._read_manifest(), dict)


def test_a_list_that_cannot_be_opened_is_an_error(data):
    (data / "companies.json").mkdir()  # reading it fails on every system
    with pytest.raises(company_service.ManifestUnreadable):
        company_service.read_manifest_strict()


def test_the_list_is_written_beside_itself_and_moved_into_place(data, monkeypatch):
    _list(data, [{"name": "Harbor", "file": "harbor.db"}])
    moves = []
    real = os.replace

    def replace(src, dst):
        # the whole new list is in the other file before the move
        moves.append(json.loads(open(src, encoding="utf-8").read()))
        assert os.path.dirname(src) == os.path.dirname(dst)
        real(src, dst)

    monkeypatch.setattr(company_service.os, "replace", replace)
    new = {"companies": [{"name": "Cove", "file": "cove.db"}], "last_opened": None}
    company_service._write_manifest(new)
    assert moves == [new]
    assert json.loads((data / "companies.json").read_text(encoding="utf-8")) == new
    assert [p.name for p in data.iterdir() if p.is_file()] == ["companies.json"]


def test_a_move_windows_refuses_for_a_moment_is_tried_again(data, monkeypatch):
    calls = []
    real = os.replace

    def replace(src, dst):
        calls.append(1)
        if len(calls) < 3:
            raise PermissionError(5, "Access is denied")
        real(src, dst)

    monkeypatch.setattr(company_service.os, "replace", replace)
    monkeypatch.setattr(company_service.time, "sleep", lambda s: None)
    company_service._write_manifest({"companies": [], "last_opened": None})
    assert len(calls) == 3
    assert company_service.read_manifest_strict() == {
        "companies": [],
        "last_opened": None,
    }


def test_a_move_that_never_goes_through_still_saves_the_list(data, monkeypatch):
    def replace(src, dst):
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(company_service.os, "replace", replace)
    monkeypatch.setattr(company_service.time, "sleep", lambda s: None)
    new = {"companies": [{"name": "Cove", "file": "cove.db"}], "last_opened": None}
    company_service._write_manifest(new)
    assert company_service.read_manifest_strict() == new
    assert [p.name for p in data.iterdir() if p.is_file()] == ["companies.json"]


# ---------------------------------------------------------------------------
# The desktop app
# ---------------------------------------------------------------------------


def _company(data, name):
    path = data / "companies" / name
    path.write_bytes(b"SQLite format 3\x00" + b"\x00" * 100)
    return path


def test_no_companies_yet_is_nothing_to_copy(data):
    assert auto_update_desktop.backup_listed_companies() == []


def test_every_listed_company_is_copied(data):
    _company(data, "harbor.db")
    _company(data, "cove.db")
    _list(
        data,
        [{"name": "Harbor", "file": "harbor.db"}, {"name": "Cove", "file": "cove.db"}],
    )
    made = auto_update_desktop.backup_listed_companies()
    assert [r["company"] for r in made] == ["harbor.db", "cove.db"]
    assert all(r.get("made") for r in made)
    assert len(list((data / "backups").iterdir())) == 2


@pytest.mark.parametrize("text", ["{", "[]", '{"companies": 7}'])
def test_a_list_that_cannot_be_read_is_a_failed_backup(data, text):
    _company(data, "harbor.db")
    (data / "companies.json").write_text(text, encoding="utf-8")
    made = auto_update_desktop.backup_listed_companies()
    assert [r for r in made if r.get("failed")]
    assert not (data / "backups").exists()


def test_company_files_with_no_list_are_a_failed_backup(data):
    _company(data, "harbor.db")
    made = auto_update_desktop.backup_listed_companies()
    assert len(made) == 1 and made[0].get("failed")


@pytest.mark.parametrize("name", ["", "../harbor.db", "harbor", 7, None])
def test_an_entry_whose_file_name_is_not_one_is_a_failed_backup(data, name):
    _company(data, "cove.db")
    _list(data, [{"name": "Harbor", "file": name}, {"name": "Cove", "file": "cove.db"}])
    made = auto_update_desktop.backup_listed_companies()
    assert made[0].get("failed") and made[0]["company"] == "Harbor"
    assert made[1].get("made")


def test_a_listed_company_whose_file_is_gone_has_nothing_to_copy(data):
    _list(data, [{"name": "Harbor", "file": "harbor.db"}])
    made = auto_update_desktop.backup_listed_companies()
    assert made == [{"company": "harbor.db", "skipped": "its file is not there"}]


def test_the_close_installs_nothing_when_the_list_cannot_be_read(tmp_path, data):
    (tmp_path / "home").mkdir()
    desk = _Desk(tmp_path / "home")
    desk.on()
    desk.stage()
    _company(data, "harbor.db")
    (data / "companies.json").write_text("{", encoding="utf-8")
    desk.backups = auto_update_desktop.backup_listed_companies
    assert desk.closed() == "backup-failed"
    assert "run" not in desk.log
    state = desk.state()
    assert state["pending"] == {} and state["download"]["nights"]
    assert state["attempts"][-1]["step"] == "backup"


# ---------------------------------------------------------------------------
# The server
# ---------------------------------------------------------------------------


def test_the_server_backs_up_nothing_it_cannot_list(served):  # noqa: F811
    (served / "companies.json").write_text('{"companies": [{"na', encoding="utf-8")
    made = auto_update_server.backup_every_company(NEW)
    assert [r for r in made if r.get("failed")]
    assert not [r for r in made if r.get("made")]
    assert list((served / "backups").iterdir()) == []
    # the Audit Log line still reaches the company the server was started for
    assert auto_update_admin.served_files() == [None]


def test_a_served_entry_whose_file_name_is_not_one_is_a_failed_backup(
    served,  # noqa: F811
):
    manifest = served / "companies.json"
    listed = json.loads(manifest.read_text(encoding="utf-8"))
    listed["companies"].append({"name": "Odd One", "file": "../odd.db"})
    manifest.write_text(json.dumps(listed), encoding="utf-8")
    made = auto_update_server.backup_every_company(NEW)
    assert [r["company"] for r in made if r.get("failed")] == ["Odd One"]
    assert len([r for r in made if r.get("made")]) == 2


def test_a_server_with_no_list_backs_up_the_company_it_was_started_for(
    served,  # noqa: F811
):
    (served / "companies.json").unlink()
    made = auto_update_server.backup_every_company(NEW)
    assert len(made) == 1 and made[0].get("made")
