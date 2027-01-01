"""The backup at close always gets its line in launcher.log (#1735).

The window's process can end before the server it started has: Command-Q on
a Mac, End task, a crash. The server then makes the backup at close by
itself. It ends with os._exit, which writes out nothing it had printed, so
that backup had no line in launcher.log and the server's earlier lines were
lost with it. The server now writes the line itself, saying that it was the
one that made the backup, and writes its output out before it ends.
"""

import subprocess
import sys
from pathlib import Path

import desktop_launcher as dl
from app.services import close_backup

ROOT = Path(dl.__file__).resolve().parent


class _Server:
    """A server child that came up and served its company."""

    _slowbooks_port = 3999
    _slowbooks_served = True

    def __init__(self, events):
        self.events = events
        self.alive = True

    def poll(self):
        return None if self.alive else 0

    def terminate(self):
        self.events.append("server stopped")
        self.alive = False

    def wait(self, timeout=None):
        return 0


def test_the_line_says_what_was_made_or_not_and_by_whom():
    results = [
        {"company": "", "made": "a.db", "removed": []},
        {"company": "b.db", "failed": "There was not enough free disk space."},
        {"company": "c.db", "skipped": "off"},
    ]
    assert dl.close_backup_lines(results, 1.23) == [
        "Backup at close: made a.db in 1.2 s",
        "Backup at close: not made (There was not enough free disk space.) in 1.2 s",
    ]
    assert dl.close_backup_lines(results[:1], 0.5, "by the server") == [
        "Backup at close: made a.db in 0.5 s (by the server)"
    ]
    assert dl.close_backup_lines(None, 1) == []
    assert dl.close_backup_lines([], 1) == []


def test_the_server_writes_the_line_when_the_windows_process_is_gone(
    monkeypatch, capsys
):
    monkeypatch.setattr(
        close_backup, "run_at_close", lambda: [{"company": "", "made": "a.db"}]
    )
    dl._close_backup_before_exit()
    line = capsys.readouterr().out.strip()
    assert line.startswith("Backup at close: made a.db in ")
    assert line.endswith("(by the server, after the window's process had gone)")

    # nothing made (the setting is off, or the launcher had asked already)
    monkeypatch.setattr(close_backup, "run_at_close", lambda: [])
    dl._close_backup_before_exit()
    assert capsys.readouterr().out == ""


# As the parent watcher ends a server: the backup, then os._exit, with the
# output going to a file as it does to launcher.log.
ENDING = """
import os, sys
sys.path.insert(0, sys.argv[1])
import desktop_launcher as dl
from app.services import close_backup
print("a line the server printed earlier")
close_backup.run_at_close = lambda: [{"company": "", "made": "a.db"}]
dl._close_backup_before_exit()
os._exit(0)
"""


def test_the_line_reaches_the_log_though_the_server_ends_with_os_exit(tmp_path):
    log = tmp_path / "launcher.log"
    with open(log, "w", encoding="utf-8") as out:
        subprocess.run(
            [sys.executable, "-c", ENDING, str(ROOT)],
            stdout=out,
            stderr=subprocess.STDOUT,
            check=True,
            timeout=120,
        )
    lines = log.read_text(encoding="utf-8").splitlines()
    assert lines[0] == "a line the server printed earlier"
    assert lines[1].startswith("Backup at close: made a.db in ")


def test_a_backup_that_raises_never_stops_the_exit(monkeypatch, capsys):
    def boom():
        raise RuntimeError("never stops the exit")

    monkeypatch.setattr(close_backup, "run_at_close", boom)
    dl._close_backup_before_exit()
    assert capsys.readouterr().out == ""


def test_a_server_already_stopping_gets_a_line_from_the_launcher(monkeypatch, capsys):
    """The server stopped answering because it is stopping by itself and
    makes the backup in its shutdown: the launcher waits, and says so."""

    class _Opener:
        def open(self, request, timeout=None):
            raise dl.urllib.error.URLError(ConnectionRefusedError())

    monkeypatch.setattr(dl.urllib.request, "build_opener", lambda *a: _Opener())
    dl.ask_for_close_backup(_Server([]))
    said = capsys.readouterr().out.strip()
    assert said.startswith("Backup at close: the server was stopping already")


# --- Windows' answers, with a stand-in for kernel32 --------------------------
