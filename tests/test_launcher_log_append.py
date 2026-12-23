"""launcher.log is appended to by every process that writes it (the 2.33.3
gate, skytech W1-1). The server is a child that writes through the handle the
launcher opened; a second copy of the app adds its one line through a handle
of its own. On Windows the server's next line was written over that line,
because a handle opened by `open(path, "a")` appends only in the process that
opened it. This runs on every platform; Windows is the one that failed."""

import subprocess
import sys
import time

import desktop_launcher as dl

CHILD = """
import sys, time, pathlib
go = pathlib.Path(sys.argv[1])
print("server: request one", flush=True)
for _ in range(400):
    if go.exists():
        break
    time.sleep(0.025)
print("server: request two", flush=True)
"""

SECOND = (
    "INFO: SlowBooks Pro is already running with this data folder, "
    "so this second copy closes."
)


def _wait_for(path, text):
    for _ in range(400):
        if text in path.read_text(encoding="utf-8"):
            return
        time.sleep(0.025)
    raise AssertionError(f"{text!r} never reached the log")


def test_a_second_copys_line_is_not_written_over_by_the_first_copys_server(tmp_path):
    log, go = tmp_path / "launcher.log", tmp_path / "go"
    log.write_text("==== an earlier start ====\n", encoding="utf-8")
    fh = dl.open_log_for_append(log)
    try:
        fh.write("==== this start ====\n")
        child = subprocess.Popen(
            [sys.executable, "-c", CHILD, str(go)],
            stdout=fh,
            stderr=subprocess.STDOUT,
        )
        try:
            _wait_for(log, "server: request one")
            # the second copy: another process's handle, as the app opens it
            second = dl.open_log_for_append(log)
            second.write("\n==== the second copy ====\n" + SECOND + "\n")
            second.close()
            go.write_text("go", encoding="utf-8")
            assert child.wait(timeout=30) == 0
        finally:
            if child.poll() is None:
                child.kill()
        fh.write("launcher: closing\n")
    finally:
        fh.close()
    assert log.read_text(encoding="utf-8").splitlines() == [
        "==== an earlier start ====",
        "==== this start ====",
        "server: request one",
        "",
        "==== the second copy ====",
        SECOND,
        "server: request two",
        "launcher: closing",
    ]


def test_the_log_opens_as_text_and_keeps_what_it_held(tmp_path):
    log = tmp_path / "launcher.log"
    fh = dl.open_log_for_append(log)  # made when it is not there
    fh.write("first — line\n")
    fh.close()
    fh = dl.open_log_for_append(log)
    fh.write("second line\n")
    fh.close()
    assert log.read_text(encoding="utf-8") == "first — line\nsecond line\n"
