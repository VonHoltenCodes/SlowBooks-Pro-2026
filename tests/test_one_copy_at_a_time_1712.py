"""One window of SlowBooks Pro at a time per data folder (#1712).

Two copies started close together both looked for a server, saw none, and
the second then took the first one's server for its own: a window on another
company than the one picked, dead when the first closed. The app now holds a
lock the operating system lets go of, a second copy says it is already
running and exits, and no copy takes a server it did not start.

The tests with real processes run on every system: the lock is a file lock
on macOS and Linux and a named mutex on Windows, taken by the same call.
"""

import http.server
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

import desktop_launcher as dl

ROOT = Path(dl.__file__).resolve().parent


@pytest.fixture
def folder(tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(data))
    return data


# --- real processes ----------------------------------------------------------

# Takes the lock as the app does, starts a child the way start_server()
# does, says the child's pid, and never cleans up.
HOLDER = """
import subprocess, sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import desktop_launcher as dl
let_go = dl.take_app_lock(Path(sys.argv[2]))
child = subprocess.Popen(
    [sys.executable, "-c", "import time; time.sleep(120)"],
    stdout=open(sys.argv[3], "w"), stderr=subprocess.STDOUT,
)
print(child.pid, flush=True)
time.sleep(120)
"""


@pytest.fixture
def holder(folder, tmp_path):
    """Another process that holds the folder, and a child of its own."""
    proc = subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(ROOT), str(folder), str(tmp_path / "out")],
        stdout=subprocess.PIPE,
        text=True,
    )
    child = int(proc.stdout.readline())
    yield proc
    proc.kill()
    proc.wait()
    proc.stdout.close()
    os.kill(child, signal.SIGTERM)


def test_a_second_process_is_refused_until_the_first_dies(holder, folder, tmp_path):
    with pytest.raises(dl.AppAlreadyRunning):
        dl.take_app_lock(folder, wait=0)
    # another data folder is another app
    dl.take_app_lock(tmp_path / "other", wait=0)()

    # killed, with no cleanup, and its server child still running: the
    # child does not have the lock, and nothing is left to clear up
    holder.kill()
    holder.wait()
    let_go = dl.take_app_lock(folder)
    with pytest.raises(dl.AppAlreadyRunning):  # and it is really held now
        dl.take_app_lock(folder, wait=0)
    let_go()
    dl.take_app_lock(folder, wait=0)()


def test_the_second_copy_says_so_logs_one_line_and_exits_zero(holder, folder):
    """The launcher itself, started as the shortcut starts it; only the
    native box is a stand-in, which prints what it was asked to show."""
    second = subprocess.run(
        [
            sys.executable,
            "-c",
            "import json, sys\n"
            f"sys.path.insert(0, {str(ROOT)!r})\n"
            "import desktop_launcher as dl\n"
            "dl._show_error_box = lambda m, **k: print(\n"
            "    json.dumps([m, k]), file=sys.__stdout__)\n"
            "sys.argv = ['desktop_launcher.py', '--hidden']\n"
            "sys.exit(dl.main())\n",
        ],
        env={**os.environ, "SLOWBOOKS_DATA_DIR": str(folder)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert second.returncode == 0, second.stderr
    message, options = json.loads(second.stdout)
    assert message == (
        "SlowBooks Pro is already running. If you just closed it, it may still "
        "be saving its backup: give it a moment and try again."
    )
    assert options == {"title": "SlowBooks Pro", "error": False}
    log = (folder / "launcher.log").read_text(encoding="utf-8")
    lines = [line for line in log.splitlines() if line and "====" not in line]
    assert len(lines) == 1 and lines[0].startswith("INFO: SlowBooks Pro is already")


# --- who takes it ------------------------------------------------------------


@pytest.fixture
def launcher(folder, monkeypatch):
    """main() with everything it would start noted, not run."""
    ran = []
    monkeypatch.setattr(
        dl, "take_app_lock", lambda f: ran.append("lock") or (lambda: ran.append("go"))
    )
    monkeypatch.setattr(dl, "prepare_env", lambda **k: ran.append("prepare"))
    monkeypatch.setattr(dl, "_name_env_file", lambda: "")
    monkeypatch.setattr(dl, "get_env_value", lambda key: None)
    for name in (
        "run_window",
        "run_headless",
        "run_smoke_test",
        "_serve",
        "_repair_schema",
    ):
        monkeypatch.setattr(dl, name, lambda *a, _n=name, **k: ran.append(_n) or 0)

    def start(*argv):
        monkeypatch.setattr(sys, "argv", ["desktop_launcher.py", *argv])
        assert dl.main() == 0
        return ran

    return start


@pytest.mark.parametrize("argv", [[], ["--port", "3010"]])
def test_the_window_holds_the_lock_from_before_env_until_it_has_ended(launcher, argv):
    assert launcher(*argv) == ["lock", "prepare", "run_window", "go"]


@pytest.mark.parametrize(
    "argv, ran",
    [
        (["--_serve"], ["_serve"]),
        (["--_repair-schema"], ["_repair_schema"]),
        (["--setup-only"], ["prepare"]),
        (["--smoke-test"], ["prepare", "run_smoke_test"]),
        (["--serve-lan"], ["prepare", "run_headless"]),
        (["--no-window"], ["prepare", "run_headless"]),
    ],
)
def test_every_other_way_to_start_it_ignores_the_lock(launcher, argv, ran):
    assert launcher(*argv) == ran


# --- waiting, and a lock that does not work ----------------------------------


def test_a_copy_that_is_just_ending_is_waited_for(folder, monkeypatch):
    monkeypatch.setattr(dl.time, "sleep", lambda s: None)
    answers = [dl.AppAlreadyRunning(), dl.AppAlreadyRunning(), "let go"]

    def hold(_folder):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    assert dl.take_app_lock(folder, hold) == "let go"


def test_the_wait_is_short_and_ends(folder):
    def hold(_folder):
        raise dl.AppAlreadyRunning

    started = time.monotonic()
    with pytest.raises(dl.AppAlreadyRunning):
        dl.take_app_lock(folder, hold, wait=0.3)
    assert time.monotonic() - started >= 0.3
    assert dl.APP_LOCK_WAIT <= 2


@pytest.mark.parametrize("fault", [OSError(30, "read-only"), AttributeError("ctypes")])
def test_a_broken_lock_never_keeps_anyone_out(folder, capsys, fault):
    def hold(_folder):
        raise fault

    dl.take_app_lock(folder, hold)()
    said = capsys.readouterr().out.strip().splitlines()
    assert len(said) == 1 and said[0].endswith("starting anyway.")


# --- Windows' answers, with a stand-in for kernel32 --------------------------


class _Mutexes:
    def __init__(self, create, open=(None, 2)):
        self.create = lambda name: create
        self.open = lambda name: open
        self.closed = []

    def close(self, handle):
        self.closed.append(handle)


def test_a_new_mutex_is_kept_until_let_go():
    mutexes = _Mutexes(create=(7, 0))
    let_go = dl._hold_mutex("n", mutexes)
    assert mutexes.closed == []
    let_go()
    assert mutexes.closed == [7]


def test_the_handle_to_the_other_copys_mutex_is_not_kept():
    """Kept while the message is up, it would refuse a third copy after the
    first had closed."""
    mutexes = _Mutexes(create=(7, 183))
    with pytest.raises(dl.AppAlreadyRunning):
        dl._hold_mutex("n", mutexes)
    assert mutexes.closed == [7]


@pytest.mark.parametrize(
    "opened, outcome",
    [
        ((None, 5), dl.AppAlreadyRunning),  # there, an administrator's
        ((9, 0), dl.AppAlreadyRunning),
        ((None, 2), OSError),  # not there: Windows will not make one
    ],
)
def test_access_denied_is_another_copy_only_if_the_mutex_is_there(opened, outcome):
    mutexes = _Mutexes(create=(None, 5), open=opened)
    with pytest.raises(outcome):
        dl._hold_mutex("n", mutexes)
    assert mutexes.closed == ([9] if opened[0] else [])


def test_any_other_windows_error_is_a_broken_lock():
    with pytest.raises(OSError, match="6"):
        dl._hold_mutex("n", _Mutexes(create=(None, 6)))


def test_one_mutex_name_per_folder_however_it_is_written():
    name = dl._app_mutex_name("C:\\Users\\Pat\\Books\\data")
    assert name.startswith("Local\\SlowBooksPro-") and name.count("\\") == 1
    assert "Pat" not in name and len(name) < 260
    assert dl._app_mutex_name("c:/users/PAT/books/x/../data/") == name
    assert dl._app_mutex_name("C:\\Users\\Pat\\Books\\data2") != name


# --- a server this copy did not start ----------------------------------------


class _Other(http.server.BaseHTTPRequestHandler):
    """Another copy's server: it answers /health, with its own name."""

    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"status": "ok", "version": "1", "instance": "other"}')

    def log_message(self, *args):
        pass


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def server_env(folder, tmp_path, monkeypatch):
    monkeypatch.setenv("SLOWBOOKS_ENV_FILE", str(tmp_path / "none.env"))
    return "sqlite:///" + (tmp_path / "books.db").as_posix()


def test_another_copys_server_on_the_port_is_never_taken_for_ours(server_env, tmp_path):
    """The real server child against a port that is taken: it fails to take
    it and exits, and the wait says no though /health answers throughout."""
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Other) as other:
        threading.Thread(target=other.serve_forever, daemon=True).start()
        port = other.server_port
        with open(tmp_path / "server.log", "w") as log:
            proc = dl.start_server(server_env, port, output=log)
            try:
                assert dl._server_already_running(port)
                assert dl.wait_for_health(proc, port) is False
                assert proc.poll() is not None
            finally:
                dl.stop_server(proc)
                other.shutdown()


def test_our_own_server_is_known_by_its_name(server_env, tmp_path):
    port = _free_port()
    with open(tmp_path / "server.log", "w") as log:
        proc = dl.start_server(server_env, port, output=log)
        try:
            assert dl.wait_for_health(proc, port) is True
        finally:
            dl.stop_server(proc)
    # a name it only says on /health, never in the log
    assert proc._slowbooks_instance not in (tmp_path / "server.log").read_text()


def test_health_names_no_instance_unless_a_launcher_gave_one(client, monkeypatch):
    monkeypatch.delenv(dl.SERVER_INSTANCE_ENV, raising=False)
    assert set(client.get("/health").json()) == {"status", "version"}
    monkeypatch.setenv(dl.SERVER_INSTANCE_ENV, "ab12")
    assert client.get("/health").json()["instance"] == "ab12"


def test_a_port_taken_during_the_start_reads_as_already_running(folder, monkeypatch):
    from app.services import company_file, company_service, migration_floor

    looks = iter([False, True])  # free before the start, another's after it
    monkeypatch.setattr(dl, "_server_already_running", lambda port: next(looks))
    monkeypatch.setattr(company_service, "company_db_path", lambda f: folder / f)
    monkeypatch.setattr(company_file, "resolve_key", lambda: None)
    monkeypatch.setattr(migration_floor, "file_refusal", lambda *a: None)
    monkeypatch.setattr(dl, "migrate", lambda *a, **k: None)
    monkeypatch.setattr(dl, "start_server", lambda *a, **k: None)
    monkeypatch.setattr(dl, "wait_for_health", lambda *a, **k: False)
    with pytest.raises(RuntimeError, match="already running"):
        dl.launch_company("books.db", 3001, persist=False)


def test_the_message_is_a_notice_on_a_mac_not_a_fault(monkeypatch):
    calls = []
    monkeypatch.setattr(dl.sys, "platform", "darwin")
    monkeypatch.setattr(dl.subprocess, "run", lambda cmd, **k: calls.append(cmd))
    dl._show_error_box("text", title="SlowBooks Pro", error=False)
    (command,) = calls
    assert (
        'display alert "SlowBooks Pro" message (item 1 of argv) as informational'
        in command
    )
    assert command[-1] == "text"
