"""A new company starts with the backup at close on (#1708); a company that
already exists keeps the setting it has.

The setting is written into a new company's books as they are made. What no
setting means, off, is unchanged, so nothing here is a migration.
"""

import importlib.util
import secrets
import shutil
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

import desktop_launcher as dl
from app.database import get_db
from app.main import app
from app.models.settings import Settings
from app.services import backup_service, close_backup, company_service

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(company_service, "_is_sqlite", lambda: True)
    return tmp_path


@pytest.fixture(scope="module")
def new_books(tmp_path_factory):
    """One company file made the way every new one is, to copy."""
    path = tmp_path_factory.mktemp("new") / "new.db"
    company_service._init_company_db("sqlite:///" + path.as_posix(), "Harbor Light")
    return path


@pytest.fixture
def books(new_books, tmp_path):
    """open(existing=False) -> a session factory on a copy of the new books;
    existing: as an earlier version made them, with no setting written."""
    engines = []

    def _open(existing=False):
        path = tmp_path / f"books-{len(engines)}.db"
        shutil.copyfile(new_books, path)
        engine = create_engine(
            "sqlite:///" + path.as_posix(), connect_args={"check_same_thread": False}
        )
        engines.append(engine)
        made = sessionmaker(bind=engine, autoflush=False)
        if existing:
            with made() as db:
                db.query(Settings).filter(
                    Settings.key == close_backup.SETTING_ON
                ).delete()
                db.commit()
        return made

    yield _open
    for engine in engines:
        engine.dispose()


def _state(path):
    engine = create_engine("sqlite:///" + Path(path).as_posix())
    try:
        with sessionmaker(bind=engine)() as db:
            return close_backup.is_on(db), close_backup.keep_count(db)
    finally:
        engine.dispose()


def _rows(factory):
    with factory() as db:
        return {
            r.key: r.value
            for r in db.query(Settings).filter(Settings.key.like("backup_at_close%"))
        }


# --- every way a company is made --------------------------------------------


def test_new_company_in_the_desktop_app(data):
    out = dl.PickerApi(port=0).create_company("Harbor Light Bakery")
    assert out["success"] is True, out
    assert _state(company_service.company_db_path(out["file"])) == (True, 5)


def test_new_company_under_companies(data):
    """POST /api/companies, on the desktop and on a Server Edition host."""
    out = company_service.create_company(None, "Prairie Tool Co")
    assert out["success"] is True, out
    assert _state(company_service.company_db_path(out["file"])) == (True, 5)


def test_a_server_that_starts_with_no_company_makes_one(data, monkeypatch):
    opened = []
    monkeypatch.setattr(dl, "launch_company", lambda f, *a, **k: opened.append(f))
    dl._start_default_company(0)
    assert _state(company_service.company_db_path(opened[0])) == (True, 5)


def test_a_new_postgresql_company_is_made_by_the_same_code(monkeypatch):
    """create_company on PostgreSQL makes the books with _init_company_db,
    as the company file path does; what differs is start_on's own check."""
    seen = []
    monkeypatch.setattr(company_service, "_is_sqlite", lambda: False)
    monkeypatch.setattr(company_service, "_base_url", lambda: "postgresql://x/")
    monkeypatch.setattr(
        company_service, "_init_company_db", lambda url, **k: seen.append(url)
    )

    monkeypatch.setattr(company_service, "create_engine", MagicMock())
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    out = company_service.create_company(db, "Prairie Tool Co", "prairie_tool")
    assert out["success"] is True, out
    assert seen == ["postgresql://x/prairie_tool"]


@pytest.mark.parametrize("pg_dump, on", [("/usr/bin/pg_dump", True), (None, False)])
def test_postgresql_starts_on_only_where_it_can_work(monkeypatch, pg_dump, on):
    monkeypatch.setattr(close_backup.shutil, "which", lambda name: pg_dump)
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = None
    db.get_bind.return_value.dialect.name = "postgresql"
    assert close_backup.start_on(db) is on
    assert db.add.called is on


def _seed_script(monkeypatch, factory):
    """scripts/seed_database.py: the first start under Docker, and an
    install from source. It runs at every start."""
    spec = importlib.util.spec_from_file_location(
        "seed_database_1708", ROOT / "scripts" / "seed_database.py"
    )
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setattr(script, "SessionLocal", factory)
    script.seed()


def test_a_server_seeded_on_its_first_start(db_session, monkeypatch):
    """An empty migrated database (Docker): the seed makes the company."""
    factory = sessionmaker(bind=db_session.get_bind(), autoflush=False)
    from app.models.accounts import Account

    db_session.query(Account).delete()
    db_session.commit()
    _seed_script(monkeypatch, factory)
    assert _rows(factory) == {close_backup.SETTING_ON: "true"}


# --- first-run setup, and a company that already exists ---------------------


def _set_up(client, factory):
    def override():
        with factory() as db:
            yield db

    app.dependency_overrides[get_db] = override
    r = client.post(
        "/api/auth/setup",
        json={"password": secrets.token_urlsafe(12), "company_name": "Harbor Light"},
    )
    assert r.status_code == 200, r.text


def test_setup_leaves_a_new_company_with_it_on(unauthed_client, books, monkeypatch):
    factory = books()
    monkeypatch.setattr("app.database.SessionLocal", factory)
    _set_up(unauthed_client, factory)
    assert _rows(factory) == {close_backup.SETTING_ON: "true"}


def test_an_existing_company_is_left_as_it_was(unauthed_client, books, monkeypatch):
    """No setting written means off, through a server's restart and through
    Setup in books made earlier and not set up yet."""
    factory = books(existing=True)
    monkeypatch.setattr("app.database.SessionLocal", factory)
    _seed_script(monkeypatch, factory)
    _set_up(unauthed_client, factory)
    assert _rows(factory) == {}
    with factory() as db:
        assert close_backup.is_on(db) is False
        assert close_backup.make_at_close_backup(db) == {"skipped": "off"}


def test_a_company_that_turned_it_off_stays_off(books, monkeypatch):
    factory = books()
    with factory() as db:
        db.query(Settings).filter(Settings.key == close_backup.SETTING_ON).update(
            {"value": "false"}
        )
        db.commit()
        assert close_backup.start_on(db) is False
    _seed_script(monkeypatch, factory)
    assert _rows(factory) == {close_backup.SETTING_ON: "false"}


# --- closing a new company --------------------------------------------------


def _closing(factory, monkeypatch, folder):
    path = Path(factory.kw["bind"].url.database)
    monkeypatch.setattr(backup_service, "BACKUP_DIR", folder)
    monkeypatch.setattr(backup_service, "_is_sqlite", lambda: True)
    monkeypatch.setattr(backup_service, "_sqlite_db_path", lambda: path)
    with factory() as db:
        return close_backup.make_at_close_backup(db)


def test_a_new_company_closes_with_a_backup(books, tmp_path, monkeypatch):
    out = _closing(books(), monkeypatch, tmp_path / "backups")
    assert (tmp_path / "backups" / out["made"]).is_file()


def test_a_new_company_closes_when_no_backup_can_be_written(
    books, tmp_path, monkeypatch
):
    """The folder cannot be made, and the disk is full: each close goes on
    with a reason kept for the next open, and nothing is raised."""
    in_the_way = tmp_path / "in-the-way"
    in_the_way.write_text("a file where the folder would go")
    out = _closing(books(), monkeypatch, in_the_way)
    assert out == {"failed": close_backup.READ_ONLY}
    monkeypatch.setattr(
        close_backup.shutil, "disk_usage", lambda p: SimpleNamespace(free=0)
    )
    out = _closing(books(), monkeypatch, tmp_path / "backups")
    assert out == {"failed": close_backup.DISK_FULL}
