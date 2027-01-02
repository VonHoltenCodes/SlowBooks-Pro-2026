"""Two migrations in one process, at the same time.

Alembic keeps the migration it is running in names on its own modules, one
set for the whole process, and takes them away when the run ends. Two runs
that overlap (two threads of the desktop app's window, each bringing a
company file up to date) ended with the second one's clean-up finding the
names already gone: ``KeyError: 'script'``, which the company picker showed
as the one word 'script' under the list, with the company not opened
(2.35.0-rc.1 gate, a brand-new user's first company).

Every place the app runs a migration inside its own process takes one lock
first, so they run one after the other.
"""

import threading
from pathlib import Path

from sqlalchemy import create_engine, text

from app.services import company_service, migration_lock


def _head(path: Path) -> str:
    engine = create_engine("sqlite:///" + path.as_posix())
    try:
        with engine.connect() as conn:
            return conn.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar()
    finally:
        engine.dispose()


def test_two_company_files_migrated_at_once_both_finish(tmp_path):
    failed = []
    start = threading.Barrier(2)

    def run(path: Path) -> None:
        try:
            start.wait(timeout=30)
            company_service._migrate_to_head("sqlite:///" + path.as_posix())
        except BaseException as exc:  # the defect raised KeyError('script')
            failed.append(repr(exc))

    files = [tmp_path / "one.db", tmp_path / "two.db"]
    threads = [threading.Thread(target=run, args=(f,)) for f in files]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=600)
    assert not any(t.is_alive() for t in threads)
    assert failed == []
    heads = {_head(f) for f in files}
    assert len(heads) == 1 and None not in heads


def test_every_in_process_migration_takes_the_lock():
    """By the source: a ``command.upgrade`` anywhere in the app or the
    launcher sits inside ``with migration_lock.one_at_a_time():``."""
    root = Path(__file__).resolve().parent.parent
    sources = [root / "desktop_launcher.py", *sorted((root / "app").rglob("*.py"))]
    found = 0
    for source in sources:
        lines = source.read_text(encoding="utf-8").splitlines()
        for n, line in enumerate(lines):
            if "command.upgrade(" not in line or line.lstrip().startswith("#"):
                continue
            found += 1
            indent = len(line) - len(line.lstrip())
            held = False
            for before in reversed(lines[max(0, n - 12) : n]):
                if not before.strip():
                    continue
                if len(before) - len(before.lstrip()) < indent:
                    held = "migration_lock.one_at_a_time()" in before
                    break
            assert held, f"{source.relative_to(root)}:{n + 1} migrates outside the lock"
    assert found >= 5, found


def test_the_lock_can_be_taken_again_by_the_thread_that_holds_it():
    with migration_lock.one_at_a_time():
        with migration_lock.one_at_a_time():
            pass
