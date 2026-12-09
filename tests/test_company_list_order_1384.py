"""Companies listed by name (#1384).

The company picker, the Companies page, the sign-in screen and the topbar's
company switch listed companies in the order they were created. They now
read A to Z by name, case ignored, rows of the same name in the order they
came. The company open now stays marked, the manifest keeps its own order on
disk, and which company opens at start (last_opened, else the first one
added) is unchanged.
"""

import json

import pytest

import desktop_launcher as dl
from app.services import company_service, served_companies

# the order they were added, which is no longer the order shown
ADDED = [
    {"name": "harbor Light", "file": "harbor.db"},
    {"name": "Zephyr Tools", "file": "zephyr.db"},
    {"name": "acme Supply", "file": "acme-lower.db"},
    {"name": "Birch Lane", "file": "birch.db"},
    {"name": "Acme Supply", "file": "acme-upper.db"},
]
SHOWN = ["acme Supply", "Acme Supply", "Birch Lane", "harbor Light", "Zephyr Tools"]


@pytest.fixture
def manifest(tmp_path, monkeypatch):
    """A data folder whose manifest names five companies, last opened
    zephyr.db, with the app connected to birch.db."""
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    (tmp_path / "companies").mkdir()
    path = tmp_path / "companies.json"
    path.write_text(
        json.dumps({"companies": ADDED, "last_opened": "zephyr.db"}),
        encoding="utf-8",
    )
    url = "sqlite:///" + (tmp_path / "companies" / "birch.db").as_posix()
    monkeypatch.setattr(company_service, "DATABASE_URL", url)
    return path


def test_by_name_is_case_blind_and_stable():
    rows = [dict(r) for r in ADDED]
    out = company_service.by_name(rows)
    assert [r["name"] for r in out] == SHOWN
    # the two "Acme Supply" rows keep the order they came in
    assert [r["file"] for r in out[:2]] == ["acme-lower.db", "acme-upper.db"]
    # the list handed in is not reordered in place
    assert [r["file"] for r in rows] == [r["file"] for r in ADDED]
    # a row with no name sorts first rather than failing
    out = company_service.by_name([{"name": "B", "file": "b.db"}, {"name": None}])
    assert [r["name"] for r in out] == [None, "B"]


def test_the_picker_and_companies_page_list_by_name(manifest):
    listed = company_service.manifest_list_companies()
    assert [c["name"] for c in listed] == SHOWN
    # the company open now is still the one marked
    assert [c["file"] for c in listed if c["is_current"]] == ["birch.db"]
    # the manifest on disk keeps the order the companies were added in
    on_disk = json.loads(manifest.read_text(encoding="utf-8"))
    assert [c["file"] for c in on_disk["companies"]] == [c["file"] for c in ADDED]


def test_which_company_opens_at_start_is_unchanged(manifest, monkeypatch):
    # last_opened is read as before
    assert company_service.get_last_opened() == "zephyr.db"
    # with none, the first company added, not the first by name
    data = json.loads(manifest.read_text(encoding="utf-8"))
    data.pop("last_opened")
    manifest.write_text(json.dumps(data), encoding="utf-8")
    assert company_service.get_last_opened() is None
    assert company_service.first_listed_file() == "harbor.db"

    started = []
    monkeypatch.setattr(
        dl, "launch_company", lambda f, *a, **k: started.append(f) or object()
    )
    monkeypatch.setattr(dl, "_migrate_other_companies", lambda *a, **k: [])
    dl._start_default_company(3999)
    assert started == ["harbor.db"]


def test_first_listed_file_with_no_companies(manifest):
    manifest.write_text(json.dumps({"companies": []}), encoding="utf-8")
    assert company_service.first_listed_file() is None


def test_the_sign_in_screen_and_topbar_list_by_name(manifest, monkeypatch):
    monkeypatch.setattr(served_companies, "current_file", lambda: "zephyr.db")
    rows = served_companies.names_for_sign_in()
    assert [r["name"] for r in rows] == SHOWN
    assert [r["file"] for r in rows if r["current"]] == ["zephyr.db"]
    # the served list itself (what a switch checks against) is untouched
    assert [r["file"] for r in served_companies.listed()] == [c["file"] for c in ADDED]


def test_a_server_database_list_reads_by_name(db_session, monkeypatch):
    """The server edition's list from its companies table (a Postgres
    install): by name, case ignored, the database it serves among them,
    still flagged."""
    from app.models.companies import Company

    for name, database in [
        ("walnut Grove", "walnut"),
        ("Aspen Ridge", "aspen"),
        ("maple Court", "maple"),
    ]:
        db_session.add(Company(name=name, database_name=database, is_active=True))
    db_session.flush()
    monkeypatch.setattr(company_service, "_is_sqlite", lambda: False)
    monkeypatch.setattr(company_service, "_current_database_name", lambda: "served")
    rows = company_service.list_companies(db_session)
    names = [r["name"] for r in rows]
    assert names == sorted(names, key=str.casefold)
    assert {"Aspen Ridge", "maple Court", "walnut Grove"} <= set(names)
    assert [r["database_name"] for r in rows if r["is_current"]] == ["served"]
