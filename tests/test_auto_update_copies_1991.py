"""Automatic updates (#1991): more than one copy of the desktop app.

The app's own lock is one per data folder, so two windows on two data
folders run side by side, while the update's record is one per person. A
copy holds a share of one lock file for as long as it runs as a window;
the install step runs only in a copy that holds it alone, and one copy at
a time works on the download. Whatever cannot be told for certain is
"not this time".
"""

import os
from datetime import timedelta
from pathlib import Path

import pytest

from app.services import auto_update, auto_update_lock
from app.services.auto_update_lock import Copies, FileLock
from tests.test_auto_update_desktop_1991 import RUNNING, _Desk

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def locks(tmp_path):
    made = []

    def make(name="update-running.lock"):
        lock = FileLock(tmp_path / name)
        made.append(lock)
        return lock

    yield make
    for lock in made:
        lock.release()


# ---------------------------------------------------------------------------
# The lock file
# ---------------------------------------------------------------------------


def test_any_number_of_copies_hold_a_share(locks):
    a, b, c = locks(), locks(), locks()
    assert a.take() and b.take() and c.take()
    assert (a.mode, b.mode, c.mode) == ("shared",) * 3


def test_it_is_held_alone_only_when_nobody_else_holds_a_share(locks):
    a, b = locks(), locks()
    assert a.take() and b.take()
    assert not a.take(exclusive=True)
    b.release()
    assert a.take(exclusive=True)
    assert a.mode == "exclusive"


def test_a_copy_that_asked_to_be_alone_and_was_refused_holds_nothing(locks):
    """The caller takes its share again: what is left after a refused
    change differs between systems, so nothing is assumed."""
    a, b = locks(), locks()
    assert a.take() and b.take()
    assert not a.take(exclusive=True)
    assert a.mode == ""
    assert a.take() and a.mode == "shared"


def test_no_share_while_a_copy_holds_it_alone(locks):
    a, b = locks(), locks()
    assert a.take(exclusive=True)
    assert not b.take()
    assert not b.take(exclusive=True)
    a.release()
    assert b.take()


def test_back_from_alone_to_a_share(locks):
    a, b = locks(), locks()
    assert a.take(exclusive=True)
    assert a.take()
    assert b.take()


def test_taking_it_twice_is_the_same_hold(locks):
    a = locks()
    assert a.take() and a.take()
    assert a.take(exclusive=True) and a.take(exclusive=True)


def test_a_lock_that_cannot_be_made_is_not_held_and_nothing_is_raised(tmp_path):
    in_the_way = tmp_path / "a-file"
    in_the_way.write_text("x", encoding="utf-8")
    lock = FileLock(in_the_way / "update-running.lock")
    assert not lock.take()
    assert not lock.take(exclusive=True)
    lock.release()


def test_a_link_in_its_place_is_not_a_lock(tmp_path):
    target = tmp_path / "elsewhere"
    target.write_text("x", encoding="utf-8")
    link = tmp_path / "update-running.lock"
    try:
        os.symlink(target, link)
    except (OSError, NotImplementedError):
        return  # this account may not make links (Windows): nothing to show
    lock = FileLock(link)
    assert not lock.take()
    lock.release()


def test_the_file_is_the_persons_own(tmp_path):
    lock = FileLock(tmp_path / "home" / "update-running.lock")
    assert lock.take()
    lock.release()
    assert (tmp_path / "home" / "update-running.lock").is_file()
    if os.name == "posix":
        mode = (tmp_path / "home" / "update-running.lock").stat().st_mode
        assert mode & 0o077 == 0


# ---------------------------------------------------------------------------
# The copies of the app
# ---------------------------------------------------------------------------


@pytest.fixture
def copies(tmp_path):
    made = []

    def make():
        one = Copies(tmp_path)
        made.append(one)
        return one

    yield make
    for one in made:
        one.gone()


def test_the_only_copy_is_alone(copies):
    a = copies()
    assert a.here()
    assert a.alone()


def test_two_copies_and_neither_is_alone(copies):
    a, b = copies(), copies()
    assert a.here() and b.here()
    assert not a.alone()
    assert not b.alone()
    # asking changed nothing: each still holds its share
    assert not a.alone()


def test_the_last_copy_left_is_alone(copies):
    a, b = copies(), copies()
    assert a.here() and b.here()
    b.gone()
    assert a.alone()


def test_a_copy_that_never_got_its_share_is_never_alone(copies):
    assert not copies().alone()


def test_a_copy_started_during_the_install_step_gets_no_share(copies):
    a, b = copies(), copies()
    assert a.here() and a.alone()
    assert not b.here()
    assert not b.alone()


def test_the_window_opens_after_all_and_the_share_is_held_again(copies):
    a, b = copies(), copies()
    assert a.here() and a.alone()
    a.share_again()
    assert b.here()
    assert not a.alone()


def test_not_alone_while_another_copy_works_on_the_download(copies, tmp_path):
    a = copies()
    assert a.here()
    work = FileLock(tmp_path / auto_update_lock.WORK)
    assert work.take(exclusive=True)
    try:
        assert not a.alone()
        # and the share is back, for the copy that did not get to be alone
        assert a.running.mode == "shared"
    finally:
        work.release()
    assert a.alone()


# ---------------------------------------------------------------------------
# The install step, in the launcher
# ---------------------------------------------------------------------------


@pytest.fixture
def desk(tmp_path):
    d = _Desk(tmp_path)
    d.on()
    d.stage()
    return d


def _closed(desk, alone):
    from app.services import auto_update_desktop

    return auto_update_desktop.Closed(
        desk.install,
        clock=desk.clock,
        backups=desk.backups,
        start_installer=desk.start_installer,
        hold=desk.hold,
        ask=desk.ask,
        open_image=desk.open_image,
        tell=desk.told.append,
        check=desk.check,
        fetch=desk.fetch,
        alone=alone,
        running=RUNNING,
    )


def test_nothing_is_installed_while_another_copy_runs(desk):
    before = desk.places.state.read_bytes()
    assert _closed(desk, lambda: False).run("close") == "another-copy"
    assert desk.log == [] and desk.started == []
    # the other copy's record is not read into and written back either
    assert desk.places.state.read_bytes() == before


def test_the_only_copy_installs(desk):
    assert _closed(desk, lambda: True).run("close") == "installing"
    assert len(desk.started) == 1


def test_a_question_that_cannot_be_answered_is_not_this_time(desk):
    def broken():
        raise OSError("no answer")

    assert _closed(desk, broken).run("close") == "another-copy"
    assert desk.started == []


def test_off_is_off_before_anyone_is_asked(tmp_path):
    d = _Desk(tmp_path)
    asked = []
    assert _closed(d, lambda: asked.append(1) or True).run("close") == "off"
    assert asked == []


# ---------------------------------------------------------------------------
# The download, in the app's server
# ---------------------------------------------------------------------------


def test_one_copy_at_a_time_works_on_the_download(tmp_path):
    d = _Desk(tmp_path)
    d.on()
    asked = []
    stager = d.stager()
    real = stager.fetch

    def fetch():
        asked.append(1)
        return real()

    stager.fetch = fetch
    other = FileLock(d.places.home / auto_update_lock.WORK)
    assert other.take(exclusive=True)
    try:
        assert stager.tick() == "another-copy"
        assert asked == []
    finally:
        other.release()
    d.now += timedelta(days=1)
    assert stager.tick() != "another-copy"
    assert asked == [1]
    # let go of when the look is over
    assert other.take(exclusive=True)
    other.release()


def test_the_download_waits_out_a_copy_at_its_install_step(tmp_path):
    d = _Desk(tmp_path)
    d.on()
    installing = Copies(d.places.home)
    assert installing.here() and installing.alone()
    try:
        assert d.stager().tick() == "another-copy"
    finally:
        installing.gone()


def test_off_takes_no_lock_and_makes_no_file(tmp_path):
    d = _Desk(tmp_path)
    assert d.stager().tick() == "off"
    assert not (d.places.home / auto_update_lock.WORK).exists()


# ---------------------------------------------------------------------------
# The launcher
# ---------------------------------------------------------------------------


def test_the_launcher_holds_its_share_before_the_step_at_start():
    text = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    main = text[text.index("def main() -> int:") :]
    share = main.index("_this_copy_is_here()")
    assert share < main.index('_automatic_update("start")')
    step = text[text.index("def _automatic_update(") :]
    step = step[: step.index("\ndef ")]
    assert "alone=_alone" in step
    # a step that did not install gives the share back for the window
    assert "share_again()" in step


def test_the_record_is_not_the_lock():
    """The lock files are their own: the record is moved into place at
    every save, which a held file would refuse on Windows."""
    assert auto_update_lock.RUNNING != auto_update.Places(Path("x")).state.name
    assert auto_update_lock.WORK != auto_update_lock.RUNNING
