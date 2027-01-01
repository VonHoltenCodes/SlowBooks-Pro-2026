"""A new company starts as a copy of the install's blank company file (#1961).

Making a company file ran every migration from the first one, so a sheet of
fifty clients took most of half an hour. The first new company an install
makes now builds one blank, fully migrated file and keeps it
(app/services/blank_company.py); every later one starts as a copy of it and
is then seeded exactly as before. A company made that way is the company
the slow way makes, and the slow way is what runs whenever the kept file or
a copy of it is in any doubt.

The migrations run twice in this file, once for each way; every other test
stands in for them with a copy of the blank those two left.
"""

import hashlib
import os
import shutil
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from app.services import blank_company, company_service, firm_store

COMPANY = "Harbor Light Bakery"
LONG_AGO = "2020-01-01 00:00:00"


def _kept_files(data: Path) -> list[Path]:
    home = data / blank_company.FOLDER_NAME
    if not home.is_dir():
        return []
    return sorted(p for p in home.iterdir() if p.name.endswith(blank_company.SUFFIX))


def _query(path: Path, sql: str, *args):
    conn = sqlite3.connect(str(path))
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def _run(path: Path, *statements: str) -> None:
    conn = sqlite3.connect(str(path))
    try:
        for statement in statements:
            conn.execute(statement)
        conn.commit()
    finally:
        conn.close()


def _tables(conn) -> list[str]:
    return [
        name
        for (name,) in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite!_%' ESCAPE '!' ORDER BY name"
        )
    ]


def _everything(path: Path) -> dict:
    """The whole of a company file: how it is kept, its schema as SQLite
    wrote it down, and every row of every table, with the created and
    updated times left out and nothing else."""
    conn = sqlite3.connect(str(path))
    try:
        found = {
            "kept as": {
                pragma: conn.execute(f"PRAGMA {pragma}").fetchone()[0]
                for pragma in (
                    "journal_mode",
                    "page_size",
                    "auto_vacuum",
                    "encoding",
                    "user_version",
                    "application_id",
                )
            },
            "schema": sorted(
                conn.execute(
                    "SELECT type, name, tbl_name, sql FROM sqlite_master"
                ).fetchall(),
                key=repr,
            ),
        }
        for table in _tables(conn):
            columns = [
                row[1]
                for row in conn.execute(f'PRAGMA table_info("{table}")')
                if row[1] not in blank_company.STAMP_COLUMNS
            ]
            chosen = ", ".join(f'"{c}"' for c in columns)
            found[table] = (
                columns,
                sorted(conn.execute(f'SELECT {chosen} FROM "{table}"'), key=repr),
            )
        return found
    finally:
        conn.close()


def _stamps(path: Path) -> list[tuple[str, str, str]]:
    """(table, column, value) for every created and updated time in a file."""
    conn = sqlite3.connect(str(path))
    try:
        found = []
        for table in _tables(conn):
            for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall():
                if row[1] in blank_company.STAMP_COLUMNS:
                    found += [
                        (table, row[1], value)
                        for (value,) in conn.execute(
                            f'SELECT "{row[1]}" FROM "{table}" '
                            f'WHERE "{row[1]}" IS NOT NULL'
                        )
                    ]
        return found
    finally:
        conn.close()


def _is_a_good_company(path: Path, name: str) -> None:
    assert _query(path, "PRAGMA integrity_check") == [("ok",)]
    heads, _name = blank_company._identity()
    assert {r[0] for r in _query(path, "SELECT version_num FROM alembic_version")} == (
        set(heads)
    )
    assert _query(path, "SELECT value FROM settings WHERE key = 'company_name'") == [
        (name,)
    ]
    assert _query(path, "SELECT COUNT(*) FROM accounts")[0][0] > 20
    beside = sorted(p.name for p in path.parent.iterdir() if p.name != path.name)
    assert not [n for n in beside if n.startswith(path.name)], beside


# ---------------------------------------------------------------------------
# The two real runs: one company made the slow way, then two from the blank
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    """One company made the slow way in one install, and two made in
    another with nothing standing in for anything: the first builds the
    blank, the second only copies it. Which database each run of the
    migrations was for is kept."""
    slow_dir = tmp_path_factory.mktemp("slow-install")
    fast_dir = tmp_path_factory.mktemp("fast-install")
    migrated: list[str] = []
    migrate = company_service._migrate_to_head

    def counted(url):
        migrated.append(url)
        migrate(url)

    patch = pytest.MonkeyPatch()
    try:
        patch.setattr(company_service, "_migrate_to_head", counted)
        firm_store.forget_cache()

        patch.setenv("SLOWBOOKS_DATA_DIR", str(slow_dir))
        with patch.context() as only_here:
            only_here.setattr(blank_company, "start", lambda url: False)
            slow = company_service.manifest_create_company(COMPANY)
        assert slow["success"], slow
        after_slow = list(migrated)

        patch.setenv("SLOWBOOKS_DATA_DIR", str(fast_dir))
        first = company_service.manifest_create_company("Built The Blank")
        assert first["success"], first
        after_first = list(migrated)
        (kept,) = _kept_files(fast_dir)
        kept_bytes = kept.read_bytes()
        second = company_service.manifest_create_company(COMPANY)
        assert second["success"], second
        after_second = list(migrated)
    finally:
        patch.undo()
        firm_store.forget_cache()

    class Real:
        pass

    found = Real()
    found.slow_dir, found.fast_dir = slow_dir, fast_dir
    found.slow = slow_dir / "companies" / slow["file"]
    found.first = fast_dir / "companies" / first["file"]
    found.fast = fast_dir / "companies" / second["file"]
    found.kept = kept
    found.kept_bytes = kept_bytes
    found.after_slow = after_slow
    found.after_first = after_first
    found.after_second = after_second
    return found


def test_a_company_from_the_blank_is_the_company_the_slow_way_makes(real):
    slow, fast = _everything(real.slow), _everything(real.fast)
    assert slow.keys() == fast.keys()
    for part in slow:
        assert slow[part] == fast[part], part
    # the company that built the blank is one too: it is a copy like the rest
    first = _everything(real.first)
    for part in slow:
        if part != "settings":  # its name is its own
            assert slow[part] == first[part], part
    if os.name != "nt":
        assert real.fast.stat().st_mode == real.slow.stat().st_mode
    _is_a_good_company(real.fast, COMPANY)
    _is_a_good_company(real.slow, COMPANY)


def test_the_migrations_run_once_for_any_number_of_companies(real):
    # the slow way migrates the company file itself
    assert real.after_slow == ["sqlite:///" + real.slow.as_posix()]
    # the first company of an install builds the blank, under another name,
    # and is not migrated itself
    assert len(real.after_first) == 2
    built = real.after_first[1]
    assert built.endswith(blank_company.BUILDING_SUFFIX)
    assert f"/{blank_company.FOLDER_NAME}/" in built
    # the second runs no migration at all
    assert real.after_second == real.after_first


def test_the_kept_file_is_named_for_its_head_and_is_never_written_again(real):
    heads, name = blank_company._identity()
    assert real.kept.name == name
    assert name.startswith("-".join(heads) + ".")
    assert {
        r[0] for r in _query(real.kept, "SELECT version_num FROM alembic_version")
    } == set(heads)
    # making the second company from it changed nothing in it
    assert real.kept.read_bytes() == real.kept_bytes
    # it holds no company: no name, no chart of accounts, nobody
    assert _query(real.kept, "SELECT COUNT(*) FROM settings") == [(0,)]
    assert _query(real.kept, "SELECT COUNT(*) FROM accounts") == [(0,)]
    assert _query(real.kept, "SELECT COUNT(*) FROM users") == [(0,)]
    # and nothing is left beside it but the lock
    home = real.kept.parent
    assert sorted(p.name for p in home.iterdir()) == sorted(
        [name, blank_company.LOCK_FILE_NAME]
    )
    if os.name != "nt":
        # as a company file is made, and the lock as the firm directory's
        assert real.kept.stat().st_mode == real.slow.stat().st_mode
        assert (home / blank_company.LOCK_FILE_NAME).stat().st_mode & 0o777 == 0o600


def test_the_kept_file_is_no_company_no_backup_and_nothing_to_adopt(real):
    from app.services import backup_service, office_serving

    # the company list is the manifest
    manifest = (real.fast_dir / "companies.json").read_text(encoding="utf-8")
    assert blank_company.FOLDER_NAME not in manifest
    assert real.kept.name not in manifest
    # its name is not one a company file or a backup may have
    assert company_service.safe_company_filename(real.kept.name) is None
    assert backup_service._safe_backup_filename(real.kept.name) is None
    assert not real.kept.name.endswith(".db")
    # it is in a folder of its own: not the data folder, where the install
    # script and the server look for *.db to adopt, and not the folders the
    # companies, the backups and the uploads are kept in
    assert real.kept.parent.parent == real.fast_dir
    assert real.kept.parent.name not in ("companies", "backups", "uploads")
    assert sorted(p.name for p in (real.fast_dir / "companies").iterdir()) == sorted(
        [real.first.name, real.fast.name]
    )
    # an install with a blank and no company has no books
    alone = real.fast_dir.parent / "only-a-blank"
    shutil.copytree(real.kept.parent, alone / blank_company.FOLDER_NAME)
    try:
        assert office_serving.has_books(alone) is False
        assert office_serving.has_recovery_key_books(alone) is False
    finally:
        shutil.rmtree(alone)


# ---------------------------------------------------------------------------
# Everything else: the migrations stood in for by a copy of the blank
# ---------------------------------------------------------------------------


class Install:
    """A new install in a folder of its own, where "migrating" a database
    is copying the blank the real run built into it."""

    def __init__(self, data: Path, blank: bytes):
        self.data = data
        self.blank = blank
        self.migrated: list[str] = []
        self.heads, self.kept_name = blank_company._identity()
        self.slow_by = 0.0

    @property
    def home(self) -> Path:
        return self.data / blank_company.FOLDER_NAME

    @property
    def kept(self) -> Path:
        return self.home / self.kept_name

    @property
    def companies(self) -> Path:
        return self.data / "companies"

    def migrate(self, url: str) -> None:
        self.migrated.append(url)
        if self.slow_by:
            time.sleep(self.slow_by)
        Path(url[len("sqlite:///") :]).write_bytes(self.blank)

    def keep(self, content: bytes | None = None, name: str | None = None) -> Path:
        """Put a kept file in place, as an earlier new company left it."""
        self.home.mkdir(parents=True, exist_ok=True)
        path = self.home / (name or self.kept_name)
        path.write_bytes(self.blank if content is None else content)
        return path

    def make(self, name: str, **more) -> Path:
        made = company_service.manifest_create_company(name, **more)
        assert made["success"], made
        return self.companies / made["file"]

    def url(self, filename: str) -> str:
        return "sqlite:///" + (self.companies / filename).as_posix()


@pytest.fixture
def install(real, tmp_path, monkeypatch):
    found = Install(tmp_path, real.kept_bytes)
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(company_service, "_migrate_to_head", found.migrate)
    firm_store.forget_cache()
    yield found
    firm_store.forget_cache()


def test_the_times_in_a_new_company_are_the_time_it_was_made(install):
    """A blank built long ago: nothing in a company made from it says so,
    in any table, and the kept file itself is left as it was."""
    kept = install.keep()
    conn = sqlite3.connect(str(kept))
    try:
        stamped = 0
        for table in _tables(conn):
            for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall():
                if row[1] in blank_company.STAMP_COLUMNS:
                    stamped += conn.execute(
                        f'UPDATE "{table}" SET "{row[1]}" = ? '
                        f'WHERE "{row[1]}" IS NOT NULL',
                        (LONG_AGO,),
                    ).rowcount
        conn.commit()
    finally:
        conn.close()
    assert stamped >= 10  # the rows the migrations insert
    before = kept.read_bytes()

    started = datetime.now(timezone.utc).replace(microsecond=0, tzinfo=None)
    company = install.make(COMPANY)
    assert install.migrated == []

    conn = sqlite3.connect(str(company))
    try:
        for table in _tables(conn):
            for row in conn.execute(f'SELECT * FROM "{table}"'):
                assert not [
                    v for v in row if isinstance(v, str) and v.startswith("2020-01-01")
                ], (table, row)
    finally:
        conn.close()
    stamps = _stamps(company)
    assert len(stamps) >= stamped
    for table, column, value in stamps:
        at = datetime.strptime(value[:19], "%Y-%m-%d %H:%M:%S")
        assert started - timedelta(seconds=2) <= at <= started + timedelta(minutes=5), (
            table,
            column,
            value,
        )
    assert kept.read_bytes() == before
    _is_a_good_company(company, COMPANY)


def test_a_time_written_by_python_keeps_its_form(install):
    kept = install.keep()
    _run(
        kept,
        "UPDATE payment_terms SET created_at = '2020-01-01 00:00:00.000000'",
    )
    company = install.make(COMPANY)
    assert install.migrated == []
    values = {v for (v,) in _query(company, "SELECT created_at FROM payment_terms")}
    assert len(values) == 1
    (value,) = values
    assert len(value) == len("2020-01-01 00:00:00.000000") and not value.startswith(
        "2020"
    )


def test_a_kept_file_of_another_head_is_never_used_and_is_replaced(install):
    old = install.keep(name="000000000000.0123456789abcdef" + blank_company.SUFFIX)
    cut_short = install.keep(
        b"half a database",
        name=".000000000000.0123456789abcdef.blank.1.abcd"
        + blank_company.BUILDING_SUFFIX,
    )
    company = install.make(COMPANY)
    # the blank was built again, for this build; the company was not migrated
    assert len(install.migrated) == 1
    assert install.migrated[0].endswith(blank_company.BUILDING_SUFFIX)
    assert not old.exists() and not cut_short.exists()
    assert _kept_files(install.data) == [install.kept]
    _is_a_good_company(company, COMPANY)
    # and the next one only copies it
    second = install.make("Second Harbor")
    assert len(install.migrated) == 1
    _is_a_good_company(second, "Second Harbor")


def _garbage(install):
    install.keep(b"this is not a database at all" * 200)


def _cut_in_half(install):
    install.keep(install.blank[: len(install.blank) // 2])


def _another_head_inside(install):
    _run(install.keep(), "UPDATE alembic_version SET version_num = '000000000000'")


def _no_head_inside(install):
    _run(install.keep(), "DELETE FROM alembic_version")


def _another_builds_views(install):
    view = _query(
        install.keep(),
        "SELECT name FROM sqlite_master WHERE type = 'view' "
        "AND name LIKE 'sbp!_%' ESCAPE '!' ORDER BY name",
    )[0][0]
    _run(install.kept, f'DROP VIEW "{view}"', f'CREATE VIEW "{view}" AS SELECT 1 AS n')


def _left_with_a_log(install):
    conn = sqlite3.connect(str(install.keep()))
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    finally:
        conn.close()


def _a_page_overwritten(install):
    spoiled = bytearray(install.blank)
    middle = len(spoiled) // 2
    spoiled[middle : middle + 8192] = b"\xa5" * 8192
    install.keep(bytes(spoiled))


def _a_time_in_another_form(install):
    _run(install.keep(), "UPDATE payment_terms SET created_at = 'last Tuesday'")


@pytest.mark.parametrize(
    "spoil",
    [
        _garbage,
        _cut_in_half,
        _another_head_inside,
        _no_head_inside,
        _another_builds_views,
        _left_with_a_log,
        _a_page_overwritten,
        _a_time_in_another_form,
    ],
)
def test_a_kept_file_that_is_wrong_is_discarded_and_the_slow_way_runs(install, spoil):
    spoil(install)
    company = install.make(COMPANY)
    # the company file itself was migrated, as it always was
    assert install.migrated == [install.url(company.name)]
    _is_a_good_company(company, COMPANY)
    assert sorted(p.name for p in install.companies.iterdir()) == [company.name]
    # the kept file is gone, with anything SQLite left beside it
    assert [p.name for p in install.home.iterdir()] == [blank_company.LOCK_FILE_NAME]
    # the next new company builds a good one and is made from it
    second = install.make("Second Harbor")
    assert len(install.migrated) == 2
    assert install.migrated[1].endswith(blank_company.BUILDING_SUFFIX)
    _is_a_good_company(second, "Second Harbor")
    assert _kept_files(install.data) == [install.kept]


def test_a_build_that_fails_keeps_nothing_and_the_slow_way_answers(
    install, monkeypatch
):
    """The migrations fail: nothing that looks like a kept file is left,
    and the company fails as it did before, with no file of its own left."""

    def failing(url):
        install.migrated.append(url)
        Path(url[len("sqlite:///") :]).write_bytes(install.blank[:4096])
        raise RuntimeError("a migration failed")

    monkeypatch.setattr(company_service, "_migrate_to_head", failing)
    made = company_service.manifest_create_company(COMPANY)
    assert made["success"] is False
    assert "Failed to create company database" in made["error"]
    assert len(install.migrated) == 2  # the build, then the slow way
    assert list(install.companies.iterdir()) == []
    assert [p.name for p in install.home.iterdir()] == [blank_company.LOCK_FILE_NAME]
    assert company_service.manifest_list_companies() == []


def test_a_build_that_leaves_a_wrong_file_is_not_kept(install, monkeypatch):
    def wrong(url):
        install.migrated.append(url)
        path = Path(url[len("sqlite:///") :])
        path.write_bytes(install.blank)
        if path.name.endswith(blank_company.BUILDING_SUFFIX):
            _run(path, "UPDATE alembic_version SET version_num = '000000000000'")

    monkeypatch.setattr(company_service, "_migrate_to_head", wrong)
    company = install.make(COMPANY)
    assert len(install.migrated) == 2 and install.migrated[1] == install.url(
        company.name
    )
    _is_a_good_company(company, COMPANY)
    assert [p.name for p in install.home.iterdir()] == [blank_company.LOCK_FILE_NAME]


def test_a_company_that_cannot_be_seeded_leaves_no_file(install, monkeypatch):
    install.keep()

    def refuse(url, company_type):
        raise RuntimeError("no type today")

    monkeypatch.setattr(company_service, "_set_company_type", refuse)
    made = company_service.manifest_create_company(COMPANY)
    assert made["success"] is False
    assert list(install.companies.iterdir()) == []
    assert company_service.manifest_list_companies() == []
    assert install.kept.read_bytes() == install.blank


def test_only_a_new_file_in_the_companies_folder_starts_from_the_blank(install):
    install.keep()
    install.companies.mkdir()
    # a file somewhere else is migrated where it is
    elsewhere = install.data / "elsewhere" / "books.db"
    elsewhere.parent.mkdir()
    url = "sqlite:///" + elsewhere.as_posix()
    assert blank_company.start(url) is False
    assert not elsewhere.exists()
    company_service._init_company_db(url, company_name=COMPANY)
    assert install.migrated == [url]
    # a file that is there already is left as it is
    there = install.companies / "there-already.db"
    there.write_bytes(b"someone's")
    assert blank_company.start(install.url(there.name)) is False
    assert there.read_bytes() == b"someone's"
    # and a database that is no file is nothing to copy to
    assert blank_company.start("sqlite:///:memory:") is False
    assert blank_company.start("postgresql://localhost/somewhere") is False
    assert install.migrated == [url]


def test_a_postgresql_company_is_migrated_as_before(monkeypatch):
    """The blank is a file: a database on a server is never started from it."""
    seen = []
    monkeypatch.setattr(company_service, "_migrate_to_head", seen.append)
    monkeypatch.setattr(
        blank_company, "_start", lambda target: pytest.fail("a blank, on a server")
    )

    class Stop(Exception):
        pass

    def stop(*a, **k):
        raise Stop()

    # nothing is opened: the seeding that follows the migration is cut off
    monkeypatch.setattr(company_service, "create_engine", stop)
    url = "postgresql://localhost/new_company"
    with pytest.raises(Stop):
        company_service._init_company_db(url, company_name=COMPANY)
    assert seen == [url]


def test_without_the_lock_nothing_here_is_touched(install, monkeypatch):
    """Where the lock cannot be taken another process may be building the
    kept file: the company is made the slow way."""

    @contextmanager
    def not_held(lock_file=None):
        yield False

    monkeypatch.setattr(firm_store, "_between_processes", not_held)
    company = install.make(COMPANY)
    assert install.migrated == [install.url(company.name)]
    assert list(install.home.iterdir()) == []
    _is_a_good_company(company, COMPANY)
    # with a kept file there, it is neither read nor removed
    install.keep(b"not looked at")
    second = install.make("Second Harbor")
    assert install.migrated[1:] == [install.url(second.name)]
    assert install.kept.read_bytes() == b"not looked at"


def test_the_lock_is_a_file_of_its_own_not_the_firm_directorys(install, monkeypatch):
    seen = []
    real_lock = firm_store._between_processes

    @contextmanager
    def watched(lock_file=None):
        seen.append(lock_file)
        with real_lock(lock_file) as held:
            yield held

    monkeypatch.setattr(firm_store, "_between_processes", watched)
    install.make(COMPANY)
    assert install.home / blank_company.LOCK_FILE_NAME in seen
    assert not (install.data / firm_store.LOCK_FILE_NAME).exists()


def test_two_companies_made_at_once_are_two_good_companies(install):
    """Two threads, no kept file yet: one builds it, the other waits and
    copies it whole. The migrations run once."""
    install.slow_by = 0.4
    install.companies.mkdir()
    names = {"first-at-once.db": "First At Once", "second-at-once.db": "Second At Once"}
    together = threading.Barrier(len(names))
    failed: list[BaseException] = []

    def make(filename, name):
        try:
            together.wait(timeout=30)
            company_service._init_company_db(install.url(filename), company_name=name)
        except BaseException as exc:  # said by the assertion below
            failed.append(exc)

    threads = [threading.Thread(target=make, args=item) for item in names.items()]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=120)
    assert not failed, failed
    assert len(install.migrated) == 1
    assert install.migrated[0].endswith(blank_company.BUILDING_SUFFIX)
    for filename, name in names.items():
        _is_a_good_company(install.companies / filename, name)
    assert sorted(p.name for p in install.companies.iterdir()) == sorted(names)
    assert sorted(p.name for p in install.home.iterdir()) == sorted(
        [install.kept_name, blank_company.LOCK_FILE_NAME]
    )
    assert install.kept.read_bytes() == install.blank


def test_the_sample_company_and_the_sandboxes_start_from_the_blank(install):
    """They are made by + New Company's own path and then filled, so they
    start from the blank as any company does; putting a sandbox back builds
    its books again in a new file beside it, which does too."""
    from app.services import sandbox_company

    install.keep()
    sample = company_service.create_sample_company(None)
    assert sample["success"], sample
    assert sample["made"]["invoices"] > 0
    sandbox = sandbox_company.create_sandbox_company(None)
    assert sandbox["success"], sandbox
    path = install.companies / sandbox["file"]
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    _run(path, "UPDATE settings SET value = 'Changed' WHERE key = 'company_name'")
    again = sandbox_company.reset_sandbox_company(None, sandbox["file"])
    assert again["success"], again
    assert install.migrated == []
    assert hashlib.sha256(path.read_bytes()).hexdigest() != before
    assert _query(path, "SELECT value FROM settings WHERE key = 'company_name'") != [
        ("Changed",)
    ]
    assert _query(path, "PRAGMA integrity_check") == [("ok",)]
    assert sorted(p.name for p in install.companies.iterdir()) == sorted(
        [sample["file"], sandbox["file"]]
    )
    assert install.kept.read_bytes() == install.blank


def test_the_spreadsheet_page_says_which_company_takes_the_time():
    page = (
        Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "companies.js"
    ).read_text(encoding="utf-8")
    assert "Each one takes some seconds" not in page
    assert "the rest are quick" in page
