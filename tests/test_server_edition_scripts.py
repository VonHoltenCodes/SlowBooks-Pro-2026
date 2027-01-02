"""The Server Edition install script and the installer agree with the app
about where a server keeps its books, and the task they register survives
an update, a battery and three days (2.31.3).

Read as text, so they run on every platform. What they guard:

- The script copies desktop books from %LOCALAPPDATA%\\SlowBooksPro\\data
  (the launcher's data dir) and passes `--data-dir <home>\\data`, so the .env
  the launcher writes beside the data dir lands in the home, not in
  C:\\ProgramData itself. The 2.31.2 script looked one folder too high and
  copied nothing, and its .env ended up at C:\\ProgramData\\.env.
- The task is registered with Register-ScheduledTask and explicit settings:
  no execution time limit (schtasks /Create left Task Scheduler's 72-hour
  default), allowed to start and to keep running on battery, restarted when
  it dies.
- The firewall rule covers private and domain networks only.
- The data home is restricted to SYSTEM and Administrators.
- The installer starts the task again on a Server Edition host instead of
  offering to open the desktop window, which took the server's port.
- Windows PowerShell 5.1 reads a BOM-less script as ANSI, so the scripts
  stay ASCII.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts" / "windows"
INSTALL = SCRIPTS / "serveredition-install.ps1"
ISS = ROOT / "packaging" / "windows" / "SlowBooksPro.iss"


def test_the_scripts_are_ascii():
    for path in SCRIPTS.glob("*.ps1"):
        text = path.read_text(encoding="utf-8")
        bad = [ch for ch in text if ord(ch) > 127]
        assert not bad, f"{path.name}: non-ASCII {bad[:5]}"


def test_the_server_data_dir_is_the_launchers_layout():
    text = INSTALL.read_text(encoding="utf-8")
    assert '$ServerData = Join-Path $DataDir "data"' in text
    # the task's argument names the data\ folder, so the launcher's .env
    # (data dir's parent) is <home>\.env
    assert re.search(
        r'--data-dir `"\$ServerData`"', text
    ), "the task must pass --data-dir <home>\\data"
    # desktop books are looked for where the launcher keeps them
    assert '$DesktopData = Join-Path $DesktopHome "data"' in text
    assert 'Join-Path $env:LOCALAPPDATA "SlowBooksPro"' in text
    # the 2.31.2 layout is moved into place, keys included
    assert 'Join-Path $env:ProgramData ".env"' in text
    assert "Move-Item $oldEnv" in text


def test_the_task_has_no_time_limit_and_runs_on_battery():
    text = INSTALL.read_text(encoding="utf-8")
    assert "Register-ScheduledTask -TaskName $TaskName" in text
    assert not any(
        ln.strip().startswith("schtasks /Create") for ln in text.splitlines()
    )
    start = text.index("New-ScheduledTaskSettingsSet")
    block = text[start : text.index("Register-ScheduledTask", start)]
    for flag in (
        "-AllowStartIfOnBatteries",
        "-DontStopIfGoingOnBatteries",
        "-ExecutionTimeLimit ([TimeSpan]::Zero)",
        "-RestartCount",
    ):
        assert flag in block, flag
    assert "New-ScheduledTaskTrigger -AtStartup" in text
    assert re.search(r'New-ScheduledTaskPrincipal -UserId "SYSTEM"', text)


def test_the_firewall_rule_is_private_and_domain_only():
    text = INSTALL.read_text(encoding="utf-8")
    rule = re.search(r"netsh advfirewall firewall add rule(.*?)\| Out-Null", text, re.S)
    assert rule and "profile=domain,private" in rule.group(1), rule and rule.group(1)


def test_the_data_home_is_restricted_to_system_and_administrators():
    text = INSTALL.read_text(encoding="utf-8")
    assert re.search(
        r"icacls \$DataDir /inheritance:r /grant:r .*S-1-5-18.*S-1-5-32-544", text
    )


def test_the_script_stops_the_server_before_touching_the_books():
    text = INSTALL.read_text(encoding="utf-8")
    stop = text.index("Stop-ScheduledTask -TaskName $TaskName")
    assert stop < text.index("Move-Item") and stop < text.index("Copy-Item")


def _run_entries():
    text = ISS.read_text(encoding="utf-8")
    m = re.search(r"^\[Run\][ \t]*$(.*?)(?=^\[\w+\][ \t]*$|\Z)", text, re.M | re.S)
    assert m
    # continuation lines end in a backslash
    joined = re.sub(r"\\\n\s*", " ", m.group(1))
    return [
        ln.strip()
        for ln in joined.splitlines()
        if ln.strip() and not ln.lstrip().startswith(";")
    ]


def test_the_installer_restarts_the_server_task_and_skips_the_window_on_a_server_host():
    entries = _run_entries()
    launch = [e for e in entries if "SlowBooksPro.exe" in e and "postinstall" in e]
    assert len(launch) == 1 and "Check: not ServerTaskExists" in launch[0], launch
    start = [e for e in entries if "schtasks.exe" in e]
    assert len(start) == 1, start
    assert (
        "/Run /TN SlowBooksProServer" in start[0]
        # only an all-users install starts the SYSTEM task again (#699)
        and "Check: IsAdminInstallMode and ServerTaskExists" in start[0]
    ), start[0]
    text = ISS.read_text(encoding="utf-8")
    assert "function ServerTaskExists(): Boolean;" in text
    assert (
        "'/Query /TN ' + ServerTask" in text
        and "ServerTask = 'SlowBooksProServer'" in text
    )


def test_the_install_acl_grants_on_the_folder_and_resets_the_files():
    # W-90 (2.31.3 gate): a /T grant with /inheritance:r stripped every
    # existing file's entries and gave it none, so the server could not read
    # companies.json. The grant goes on the folder; the files are reset to
    # inherit; icacls' exit code is checked; the server's /health is awaited.
    text = INSTALL.read_text(encoding="utf-8")
    grant = [
        ln
        for ln in text.splitlines()
        if "/inheritance:r" in ln and not ln.lstrip().startswith("#")
    ]
    assert len(grant) == 1 and "/T" not in grant[0] and "/grant:r" in grant[0]
    assert "/reset /T /C" in text
    assert text.count("$LASTEXITCODE -ne 0") >= 2
    assert "/health" in text and "Get-Content $log -Tail" in text
    assert "Get-NetConnectionProfile" in text and "Set-NetConnectionProfile" in text


# ---------------------------------------------------------------------------
# Started by the app (#1961): -FromApp and -KeepProcessId
# ---------------------------------------------------------------------------

UNINSTALL = SCRIPTS / "serveredition-uninstall.ps1"


def _code(path):
    """The script without its comment lines."""
    return "\n".join(
        ln
        for ln in path.read_text(encoding="utf-8").splitlines()
        if not ln.lstrip().startswith("#")
    )


def _param_block(path):
    text = path.read_text(encoding="utf-8")
    m = re.search(r"^param\((.*?)^\)", text, re.M | re.S)
    assert m, path.name
    return m.group(1)


def test_run_by_hand_the_new_switches_are_off():
    # neither switch given: $FromApp is false and no process has id 0, so
    # the script stops what it always stopped and ends as it always did
    for path in (INSTALL, UNINSTALL):
        block = _param_block(path)
        assert "[switch]$FromApp" in block, path.name
        assert "[int]$KeepProcessId = 0" in block, path.name
    block = _param_block(INSTALL)
    assert "[int]$Port = 3001" in block
    assert '[string]$DataDir = "$env:ProgramData\\SlowBooksPro"' in block
    # the parameters come before any statement, after #Requires
    for path in (INSTALL, UNINSTALL):
        code = _code(path).strip()
        assert code.startswith("param("), path.name
        assert "#Requires -RunAsAdministrator" in path.read_text(encoding="utf-8")


def test_the_apps_window_is_the_one_process_left_running():
    for path in (INSTALL, UNINSTALL):
        code = _code(path)
        kills = [ln for ln in code.splitlines() if "Stop-Process -Force" in ln]
        assert len(kills) == 1, path.name
        start = code.index("Get-Process -Name SlowBooksPro")
        stop = code.index("Stop-Process -Force", start)
        assert (
            "Where-Object { $_.Id -ne $KeepProcessId }" in code[start:stop]
        ), path.name


def test_a_failure_exits_1_by_hand_and_with_its_own_code_from_the_app():
    code = _code(INSTALL)
    helper = code[code.index("function Stop-Install([int]$code) {") :]
    helper = helper[: helper.index("\n}\n")]
    assert "if ($FromApp) {" in helper and "exit $code" in helper
    assert helper.rstrip().endswith("exit 1")
    assert code.count("Stop-Install 12") == 3  # the three icacls steps
    assert code.count("Stop-Install 13") == 1  # the server did not answer
    # the only bare exits left are the helper's own and the -FromApp ones
    bare = re.findall(r"(?<![\w(-])exit (\$code|\d+)(?=[\s;}]|$)", code)
    assert sorted(bare) == ["$code", "$code", "1", "10", "11"], bare
    # by hand a missing exe still throws its sentence
    missing = code[code.index("if (-not (Test-Path $ExePath)) {") :]
    missing = missing[: missing.index("\n}\n")]
    assert "if ($FromApp) { exit 10 }" in missing and "throw (" in missing
    assert missing.index("exit 10") < missing.index("throw (")


def test_from_the_app_the_exe_must_be_under_program_files():
    # the task runs it as SYSTEM: a copy in a folder its user can write to
    # would let that user run a program as SYSTEM
    code = _code(INSTALL)
    check = code[code.index("$pf = (Get-ItemProperty") :]
    check = check[: check.index("\n}\n")]
    assert "HKLM:\\SOFTWARE\\Microsoft\\Windows\\CurrentVersion" in check
    assert "ProgramFilesDir" in check
    assert "if ($FromApp) { exit 11 }" in check
    # run by hand it goes on, as it always has, and says what that means
    assert check.index("if ($FromApp) { exit 11 }") < check.index("WARNING:")
    assert "is not under Program Files" in check
    assert "$env:ProgramFiles" not in code  # Windows' record, not a variable
    # before anything is stopped, moved or registered
    assert code.index("exit 11") < code.index("Stop-ScheduledTask")
    assert code.index("exit 11") < code.index("Register-ScheduledTask")


def test_from_the_app_the_ending_says_what_the_person_needs_to_know():
    code = _code(INSTALL)
    end = code[code.rindex("if ($FromApp) {") :]
    assert "if ($KeptServerBooks) { $code += 2 }" in end
    assert "if ($public) { $code += 4 }" in end
    assert end.rstrip().endswith("exit $code\n}")
    assert "$KeptServerBooks = $false" in code
    kept = code[code.index("leaving them as-is") :]
    assert "$KeptServerBooks = $true" in kept[:120]
    # the codes the app reads are the ones the header lists
    header = INSTALL.read_text(encoding="utf-8").split("#Requires")[0]
    for n in ("0", "2", "4", "6", "10", "11", "12", "13", "15", "1"):
        assert re.search(rf"^#\s+{n}  ", header, re.M), n
    from app.services import office_serving

    assert office_serving.KEPT_SERVER_BOOKS == 2 and office_serving.PUBLIC_NETWORK == 4
    assert set(office_serving._FAILURES) == {10, 11, 12, 13, 15}


def test_a_set_up_whose_server_does_not_answer_takes_back_what_it_made():
    # From the app the dialog says "The office is not being served": a task
    # left registered would start the server at the next startup, or as soon
    # as whatever held the port let go.
    code = _code(INSTALL)
    # whether the task was there is read before this run touches it
    was = code.index(
        "if (Get-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue) { $TaskWasThere = $true }"
    )
    assert "$TaskWasThere = $false" in code[:was]
    assert was < code.index("Stop-ScheduledTask -TaskName $TaskName")
    assert was < code.index("Register-ScheduledTask")
    failed = code[code.index("if (-not $healthy) {") :]
    failed = failed[: failed.index("$public = Get-NetConnectionProfile")]
    undo = failed[failed.index("if ($FromApp -and -not $TaskWasThere) {") :]
    undo = undo[: undo.index("Fix what it says")]
    for step in (
        "Stop-ScheduledTask -TaskName $TaskName",
        "Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false",
        "Stop-OtherCopies",
        'netsh advfirewall firewall delete rule name="$RuleName"',
    ):
        assert step in undo, step
    # 13 only when the task is really gone; otherwise 15, which says it is not
    gone = undo.index("if (Get-ScheduledTask -TaskName $TaskName")
    assert undo.index("Stop-Install 15", gone) < undo.index("Stop-Install 13", gone)
    assert "Stop-Install 13" not in undo[:gone]
    # by hand, and on a PC that had the task already, nothing is taken away
    rest = failed[failed.index("Fix what it says") :]
    assert "Stop-Install 15" in rest and "Unregister" not in rest
    # the books and the folder are never part of the taking back
    assert "Remove-Item" not in code


def test_the_window_with_no_company_brings_no_books_along():
    block = _param_block(INSTALL)
    assert "[switch]$NoDesktopBooks" in block
    assert "NoDesktopBooks" not in UNINSTALL.read_text(encoding="utf-8")
    code = _code(INSTALL)
    first = code.index("if ($NoDesktopBooks -and -not (Test-HasBooks $ServerData)) {")
    copy = code.index(
        "} elseif (-not (Test-HasBooks $ServerData) -and (Test-HasBooks $DesktopData)) {"
    )
    kept = code.index("} elseif (Test-HasBooks $ServerData) {")
    assert first < copy < kept
    # between the switch and the copy nothing is copied
    assert "Copy-Item" not in code[first:copy]
    # and there is one place that copies from the desktop folder
    assert code.count("Test-HasBooks $DesktopData") == 1


def test_the_log_is_kept_only_from_the_app_and_never_stops_the_set_up():
    code = _code(INSTALL)
    assert code.count("Start-Transcript") == 1
    line = next(ln for ln in code.splitlines() if "Start-Transcript" in ln)
    assert line.strip().startswith("try {") and "catch { }" in line
    assert 'Join-Path $DataDir "serveredition-install.log"' in line
    before = code[: code.index("Start-Transcript")]
    assert before.rstrip().endswith("if ($FromApp) {\n    try {")
    # the folder is there before the log is opened in it
    assert before.index("New-Item -ItemType Directory -Force -Path $ServerData") > 0
    from app.services import office_serving

    assert office_serving.INSTALL_LOG.endswith(
        "\\SlowBooksPro\\serveredition-install.log"
    )


def test_no_prompt_and_nothing_a_locked_down_powershell_refuses():
    # the app starts them with no window: nothing may wait for a key, and
    # nothing beyond the core language (a policy that holds unsigned scripts
    # to it refuses .NET types, Add-Type and the like)
    for path in (INSTALL, UNINSTALL):
        code = _code(path)
        for word in ("Read-Host", "Get-Credential", "pause", "PromptForChoice"):
            assert not re.search(rf"\b{word}\b", code, re.I), (path.name, word)
        assert "Add-Type" not in code and "New-Object" not in code
        types = set(re.findall(r"\[([A-Za-z.]+)\]", code))
        assert types <= {"int", "string", "switch", "TimeSpan"}, (path.name, types)


def test_the_uninstall_says_when_the_task_is_still_there():
    code = _code(UNINSTALL)
    end = code[code.index("if ($FromApp) {") :]
    assert 'if (Get-ScheduledTask -TaskName "SlowBooksProServer") { exit 14 }' in end
    assert "exit 0" in end
    # after the task and the rule are removed
    assert code.index("schtasks /Delete") < code.index("if ($FromApp) {")
    assert code.index("netsh advfirewall firewall delete rule") < code.index("exit 14")
    # by hand its closing lines are still written
    assert "Server Edition task + firewall rule removed." in code
    assert "Your books are untouched at" in code


# --- what is carried from the desktop data folder to the server's ------------


def _block(text, start, end):
    begin = text.index(start)
    return text[begin : text.index(end, begin)]


def _carried(block):
    """The names a block of the script carries: its one `foreach ($name in
    ...)` list, and whether the root company files and the .env go too."""
    listed = re.search(r"foreach \(\$name in ([^)]+)\)", block)
    assert listed, "the block names what it carries in one list"
    names = re.findall(r'"([^"]+)"', listed.group(1))
    assert names and "," not in "".join(names)
    return names


def _desktop_copy_block():
    return _block(
        INSTALL.read_text(encoding="utf-8"),
        'Write-Host ">> Copying your desktop books',
        "} elseif (Test-HasBooks $ServerData)",
    )


def _old_layout_move_block():
    return _block(
        INSTALL.read_text(encoding="utf-8"),
        'Write-Host ">> Moving the books from',
        "# Bring existing desktop-mode books along",
    )


def test_the_firm_profile_is_carried_with_the_books():
    from app.services import firm_store

    firm_files = {
        firm_store.FILE_NAME,
        firm_store.PREVIOUS_FILE_NAME,
        firm_store.AUDIT_FILE_NAME,
    }
    copied = _carried(_desktop_copy_block())
    assert firm_files <= set(copied), copied
    assert {"companies", "companies.json", "uploads", "backups"} <= set(copied)
    # the 2.31.2 layout's move takes them too
    assert firm_files <= set(_carried(_old_layout_move_block()))
    # locks, the window's own files and the desktop's notes stay behind
    from app.services import office_serving, startup_progress

    for stays in (
        firm_store.LOCK_FILE_NAME,
        office_serving.MARKER_NAME,
        startup_progress.FILENAME,
        "webview",
        "local-templates",
    ):
        assert stays not in copied, stays


def test_every_data_folder_file_is_decided_in_the_script():
    # a file the app keeps in the data folder is named in the script, under
    # what goes to the server or under what stays
    import desktop_launcher
    from app.services import (
        firm_store,
        local_templates,
        office_serving,
        startup_progress,
        switchboard_link,
    )

    text = INSTALL.read_text(encoding="utf-8")
    for name in (
        firm_store.FILE_NAME,
        firm_store.PREVIOUS_FILE_NAME,
        firm_store.AUDIT_FILE_NAME,
        firm_store.LOCK_FILE_NAME,
        firm_store.REMOVED_PREFIX,
        office_serving.MARKER_NAME,
        startup_progress.FILENAME,
        local_templates.DATA_SUBFOLDER,
        switchboard_link.LINK_FILE.rsplit(".", 1)[0],
        desktop_launcher.TEXT_SIZE_FILE,
        desktop_launcher.WINDOW_GEOMETRY_FILE,
        desktop_launcher.APP_LOCK_FILE,
        "launcher.log",
        "connect-urls.txt",
        "webview",
        "viewer",
        ".keyring",
    ):
        assert name in text, name


def test_a_data_folder_carried_by_the_scripts_list_signs_the_firm_in(
    tmp_path, monkeypatch
):
    import shutil

    from fastapi.testclient import TestClient

    import app.database as db_module
    from app.main import app
    from app.services import firm_store, firm_users, served_companies
    from tests import firm_1961

    block = _desktop_copy_block()
    names = _carried(block)
    assert "Get-ChildItem -Path $DesktopData -Filter *.db -File" in block
    desk = tmp_path / "data"
    desk.mkdir()
    with firm_1961.host(desk, monkeypatch) as install:
        # the firm's log and the kept previous copy are there to be carried
        assert firm_store.audit_path().is_file()
        carried = tmp_path / "carried"
        carried.mkdir()
        for name in names:
            src = desk / name
            if src.is_dir():
                shutil.copytree(src, carried / name)
            elif src.exists():
                shutil.copy2(src, carried / name)
        for src in desk.glob("*.db"):
            shutil.copy2(src, carried / src.name)
        # the server's data folder holds what was carried and nothing else
        db_module.forget_company_engines()
        db_module.engine.dispose()
        for left in list(desk.iterdir()):
            shutil.rmtree(left) if left.is_dir() else left.unlink()
        for src in list(carried.iterdir()):
            shutil.move(str(src), str(desk / src.name))
        firm_store.forget_cache()
        firm_users.forget_grants()
        served_companies._manifest_cache.update(stamp=None, rows=[])

        client = TestClient(app)
        status = client.get("/api/auth/status").json()
        assert not status.get("companies"), status
        r = client.post(
            "/api/auth/firm/login",
            json={"username": "lee", "password": install.passwords["lee"]},
        )
        assert r.status_code == 200, r.text
        r = client.post("/api/auth/company", json={"file": install.files[1]})
        assert r.status_code == 200, r.text
        assert client.get("/api/customers").status_code == 200
        assert firm_store.audit_lines(), "the firm's log came along"
