"""Round 2 of the email sign-in: the built-in Microsoft app, asking who
hosts the mail, and the key file. Every HTTP call is mocked; nothing
reaches a real provider."""

import json
import re
import secrets
import shutil
import smtplib
import subprocess
import uuid
from pathlib import Path

import httpx
import pytest

import tests.test_smtp_tls_verify as tls_stub
from app.services import email_errors, email_oauth
from app.services.email_service import send_email
from app.services.settings_service import get_setting_raw
from tests.test_email_oauth import (
    ACCESS_TOKEN,
    ACCOUNT,
    DEVICE_CODE,
    MS_CLIENT_ID,
    USER_CODE,
    device_answer,
    form,
    mock_client,
    token_answer,
)
from tests.test_email_oauth_smtp import last_log_row
from tests.test_smtp_tls_verify import StubSMTP, _configure

pki = tls_stub.pki
trust_ca = tls_stub.trust_ca

BUILTIN = str(uuid.uuid4())


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """No test may open a real connection: the service's own client factory
    fails the test unless a mock client is passed. Cached tokens are cleared
    around every test so none leaks into the next."""

    def blocked(*args, **kwargs):
        raise AssertionError("network")

    monkeypatch.setattr(email_oauth.httpx, "Client", blocked)
    email_oauth.forget()
    yield
    email_oauth.forget()


def test_without_a_built_in_id_microsoft_needs_the_admins_own(db_session, monkeypatch):
    monkeypatch.setattr(email_oauth, "BUILTIN_MS_CLIENT_ID", "")
    with pytest.raises(ValueError):
        email_oauth.start(
            db_session,
            "microsoft",
            "",
            tenant="organizations",
            client=mock_client(lambda r: httpx.Response(500)),
        )
    assert email_oauth.status(db_session)["builtin_ms"] is False


def test_the_built_in_id_starts_a_sign_in_when_none_is_entered(db_session, monkeypatch):
    monkeypatch.setattr(email_oauth, "BUILTIN_MS_CLIENT_ID", BUILTIN)
    recorded = []

    def handler(request):
        recorded.append(form(request))
        return httpx.Response(200, json=device_answer())

    result = email_oauth.start(
        db_session,
        "microsoft",
        "",
        tenant="organizations",
        client=mock_client(handler),
    )
    assert result["user_code"] == USER_CODE
    assert recorded[0]["client_id"] == BUILTIN
    assert get_setting_raw(db_session, email_oauth.K_CLIENT_ID) in ("", None)
    assert email_oauth.status(db_session)["builtin_ms"] is True


def test_the_built_in_id_is_used_to_poll_and_refresh(db_session, monkeypatch):
    monkeypatch.setattr(email_oauth, "BUILTIN_MS_CLIENT_ID", BUILTIN)
    started = []

    def start_handler(request):
        started.append(form(request))
        return httpx.Response(200, json=device_answer())

    email_oauth.start(
        db_session,
        "microsoft",
        "",
        tenant="organizations",
        client=mock_client(start_handler),
    )
    polled = []

    def poll_handler(request):
        polled.append(form(request))
        return httpx.Response(200, json=token_answer())

    result = email_oauth.poll_microsoft(db_session, client=mock_client(poll_handler))
    assert result["status"] == "connected"
    assert polled[0]["client_id"] == BUILTIN
    assert email_oauth.status(db_session)["ms_builtin_in_use"] is True
    email_oauth.forget()
    refreshed = []

    def refresh_handler(request):
        refreshed.append(form(request))
        return httpx.Response(200, json=token_answer())

    account, token = email_oauth.access_token(
        db_session, client=mock_client(refresh_handler)
    )
    assert refreshed[0]["client_id"] == BUILTIN
    assert account == ACCOUNT
    assert token == ACCESS_TOKEN


def test_an_admins_own_app_wins_over_the_built_in_one(db_session, monkeypatch):
    monkeypatch.setattr(email_oauth, "BUILTIN_MS_CLIENT_ID", BUILTIN)
    recorded = []

    def handler(request):
        recorded.append(form(request))
        return httpx.Response(200, json=device_answer())

    email_oauth.start(
        db_session,
        "microsoft",
        MS_CLIENT_ID,
        tenant="organizations",
        client=mock_client(handler),
    )
    assert recorded[0]["client_id"] == MS_CLIENT_ID
    # saved only once the sign-in succeeds
    assert get_setting_raw(db_session, email_oauth.K_CLIENT_ID) in ("", None)
    email_oauth.poll_microsoft(
        db_session,
        client=mock_client(lambda r: httpx.Response(200, json=token_answer())),
    )
    assert get_setting_raw(db_session, email_oauth.K_CLIENT_ID) == MS_CLIENT_ID
    assert email_oauth.ms_client_id(db_session) == MS_CLIENT_ID


def test_admin_consent_needed_gets_its_own_sentence():
    req = email_oauth.build_ms_device_poll("organizations", MS_CLIENT_ID, DEVICE_CODE)

    def handler(request):
        return httpx.Response(
            400,
            json={
                "error": "invalid_grant_x",
                "error_description": (
                    "AADSTS65001: The user or administrator has not consented"
                ),
            },
        )

    with pytest.raises(email_oauth.OAuthError) as e:
        email_oauth._post(mock_client(handler), req, email_oauth.MICROSOFT)
    assert e.value.kind == "consent"
    assert "Grant admin consent" in e.value.sentence()
    assert "AADSTS" not in e.value.sentence()


def test_every_email_sign_in_route_is_admin_only():
    from app.routes._roles import require_admin
    from app.routes.settings import router

    paths = [
        route
        for route in router.routes
        if getattr(route, "path", "").startswith("/api/settings/email-oauth/")
    ]
    assert len(paths) >= 7
    for route in paths:
        assert any(
            getattr(d, "call", None) is require_admin
            for d in route.dependant.dependencies
        ), route.path
    for gone in ("/email-oauth/suggest", "/email-oauth/detect"):
        assert not any(
            getattr(route, "path", "").endswith(gone) for route in router.routes
        ), gone


def test_a_refused_password_on_microsoft_points_to_the_sign_in():
    err = smtplib.SMTPAuthenticationError(
        535,
        b"5.7.139 Authentication unsuccessful, basic authentication is disabled.",
    )
    s = email_errors.failure_sentence(err, host="smtp.office365.com")
    assert "Sign in with Microsoft" in s
    assert "is turning off password sign-in" in s
    assert re.search(r"20\d\d", s) is None
    assert "Sign in with Microsoft" in email_errors.failure_sentence(
        err, host="smtp-mail.outlook.com"
    )
    assert (
        email_errors.failure_sentence(err, host="mail.example.com")
        == "The server rejected the username or password \u2014 check both."
    )


def test_an_existing_password_setup_sends_exactly_as_before(db_session, pki, trust_ca):
    stub = StubSMTP(*pki["trusted"])
    try:
        _configure(db_session, stub.port, secrets.token_urlsafe(12))
        ok = send_email(
            db_session,
            to_email="client@example.test",
            subject="Invoice 1001",
            html_body="<p>Invoice 1001</p>",
        )
    finally:
        stub.close()
    assert ok
    assert not any("XOAUTH2" in c.upper() for c in stub.commands)
    assert any(c.upper().startswith("AUTH") for c in stub.commands)
    assert last_log_row(db_session).status == "sent"
    assert get_setting_raw(db_session, "email_auth") in (None, "", "password")


def test_the_key_file_is_read_in_the_browser():
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    root = Path(__file__).resolve().parents[1]
    proc = subprocess.run(
        ["node", "tests/js/email_client_file_probe.js"],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    # the probe makes its client ID and secret up at run time and says
    # which it used
    assert got["desktop"] == {
        "ok": True,
        "clientId": got["used"]["clientId"],
        "clientSecret": got["used"]["clientSecret"],
    }
    assert len(got["used"]["clientSecret"]) >= 20
    for key in ("web", "notjson", "empty", "noid", "nosecret", "toobig", "array"):
        assert got[key]["ok"] is False, key
        message = got[key]["message"]
        assert isinstance(message, str) and message, key
    assert "Web application" in got["web"]["message"]
    assert "client secret" in got["nosecret"]["message"]


def test_nothing_looks_up_the_mail_provider():
    # the user is asked who hosts the mail; no address or domain is sent
    # anywhere to guess it
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "js" / "email_signin.js").read_text(
        encoding="utf-8"
    )
    service = (root / "app" / "services" / "email_oauth.py").read_text(encoding="utf-8")
    for text in (js, service):
        assert "cloudflare-dns" not in text
        assert "email-oauth/detect" not in text
        assert "dns-query" not in text
    assert not hasattr(email_oauth, "detect")
    assert not hasattr(email_oauth, "lookup_mx")
    # the Chromium 101 floor: no arrow functions, optional chaining, nullish
    # coalescing or template literals in the file
    for pattern in ("=>", "?.", "??", "`"):
        assert pattern not in js, pattern


def test_the_wizard_asks_who_hosts_the_email(tmp_path):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    root = Path(__file__).resolve().parents[1]
    js_path = (root / "app" / "static" / "js" / "email_signin.js").as_posix()
    probe = tmp_path / "section_probe.js"
    probe.write_text(
        "globalThis.window = globalThis;\n"
        "globalThis.escapeHtml = function (v) { return v; };\n"
        "require(" + json.dumps(js_path) + ");\n"
        "var h = window.EmailSignIn.sectionHtml;\n"
        "process.stdout.write(JSON.stringify({\n"
        "  fresh: h({}, true),\n"
        "  google: h({email_auth: 'google', email_oauth_account: 'a@b.example'}, true),\n"
        "  password: h({email_auth: 'password', smtp_host: 'mail.example'}, true)\n"
        "}));\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        ["node", str(probe)],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    for html in got.values():
        assert "Who hosts your email?" in html
        assert "Google (Gmail or Google Workspace)" in html
        assert "Microsoft (Outlook.com or Microsoft 365)" in html
        assert "> Other</label>" in html
    # nothing is answered for a new install; a saved choice stays ticked
    assert " checked" not in got["fresh"]
    assert re.search(r'value="google"[^>]* checked', got["google"])
    assert re.search(r'value="password"[^>]* checked', got["password"])


def test_the_built_in_microsoft_app_id_is_set_and_shaped_like_one():
    # every shipped copy signs in with this ID, so it must never go empty
    assert (
        email_oauth.check_client_id("microsoft", email_oauth.BUILTIN_MS_CLIENT_ID)
        is None
    )
    assert email_oauth.builtin_ms_client_id() == email_oauth.BUILTIN_MS_CLIENT_ID


def test_the_own_app_steps_take_smtp_send_from_microsoft_graph():
    # Microsoft Graph lists SMTP.Send in every directory; the Exchange
    # Online entry only exists in a directory that has Exchange
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "js" / "email_signin.js").read_text(
        encoding="utf-8"
    )
    assert "copyRowHtml('API', 'Microsoft Graph')" in js
    assert "Office 365 Exchange Online" not in js


def test_a_finished_sign_in_is_not_reported_as_an_unsaved_or_outside_change(tmp_path):
    # the server saves the method, mail server, port and username when a
    # sign-in finishes or is disconnected; the Settings form's memory of
    # what is saved and the app's copy of the settings must take them, or
    # the page calls them unsaved edits and, on the next focus, a change
    # made somewhere else
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    root = Path(__file__).resolve().parents[1]
    js_path = (root / "app" / "static" / "js" / "email_signin.js").as_posix()
    js = Path(js_path).read_text(encoding="utf-8")
    assert js.count("serverSaved();") == 3
    start = js.index("    var OWN_FIELDS = ")
    end = js.index("    function markRadios() {")
    probe = tmp_path / "own_saves_probe.js"
    probe.write_text(
        "var asked = [];\n"
        "var dirtyChecks = 0;\n"
        "var SettingsPage = {\n"
        "  _snapshot: {email_auth: 'password', smtp_host: 'mail.example',"
        " smtp_port: '587', smtp_user: 'a', smtp_password: '', company_name: 'Before'},\n"
        "  _formData: function () { return {email_auth: 'microsoft',"
        " company_name: 'After'}; },\n"
        "  _updateDirty: function () { dirtyChecks += 1; }\n"
        "};\n"
        "var App = {refreshSettings: function (r) { asked.push(r); }};\n"
        + js[start:end]
        + "\nserverSaved();\n"
        "process.stdout.write(JSON.stringify({snap: SettingsPage._snapshot,"
        " asked: asked, dirtyChecks: dirtyChecks}));\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        ["node", str(probe)],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    # the sign-in's own fields now match the form; another edit stays unsaved
    assert got["snap"] == {"email_auth": "microsoft", "company_name": "Before"}
    assert got["asked"] == ["email-signin"]
    assert got["dirtyChecks"] == 1


def _run_from_probe(tmp_path, setup, calls):
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "js" / "email_signin.js").read_text(
        encoding="utf-8"
    )
    start = js.index("    var OWN_FIELDS = ")
    end = js.index("    function markRadios() {")
    probe = tmp_path / "saved_from_probe.js"
    probe.write_text(
        "var state = {settings: {smtp_from_email: ''}};\n"
        "var App = {refreshSettings: function () {}};\n"
        + setup
        + js[start:end]
        + calls
        + "\nprocess.stdout.write(JSON.stringify({snap: SettingsPage._snapshot,"
        " box: typeof box === 'undefined' ? null : {value: box.value,"
        " defaultValue: box.defaultValue}, settings: state.settings}));\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        ["node", str(probe)],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    return json.loads(proc.stdout)


# The Settings page stands in for the real one: the form reads the box,
# the snapshot is what was last saved.
_FROM_PAGE = (
    "var box = {value: %s, defaultValue: ''};\n"
    "var document = {querySelector: function (q) {"
    " return q.indexOf('smtp_from_email') >= 0 ? box : null; }};\n"
    "var SettingsPage = {\n"
    "  _snapshot: {email_auth: 'password', smtp_from_email: ''},\n"
    "  _formData: function () { return {email_auth: 'microsoft',"
    " smtp_from_email: box.value}; },\n"
    "  _updateDirty: function () {}\n"
    "};\n"
)


def test_a_sign_in_that_filled_the_from_address_fills_the_box(tmp_path):
    # the server put the signed-in mailbox in an empty From address; the
    # box shows it and the form's memory of what is saved has it, so a
    # later Save sends it rather than the empty box
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    got = _run_from_probe(
        tmp_path,
        _FROM_PAGE % "''",
        "takeSavedFrom({connected: true, from_email: 'books@example.test',"
        " from_email_set: true});\nserverSaved();\n",
    )
    assert got["box"] == {
        "value": "books@example.test",
        "defaultValue": "books@example.test",
    }
    assert got["snap"]["smtp_from_email"] == "books@example.test"
    assert got["settings"]["smtp_from_email"] == "books@example.test"


def test_a_from_address_the_server_left_alone_is_not_touched(tmp_path):
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    got = _run_from_probe(
        tmp_path,
        _FROM_PAGE % "''",
        "takeSavedFrom({connected: true, from_email: 'billing@example.test',"
        " from_email_set: false});\n",
    )
    assert got["box"]["value"] == ""
    assert got["snap"]["smtp_from_email"] == ""


def test_an_unsaved_edit_in_the_from_box_is_kept(tmp_path):
    # the user typed a From address and has not saved it: the box keeps
    # it, and it still counts as an unsaved change against what the
    # server now holds
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    got = _run_from_probe(
        tmp_path,
        _FROM_PAGE % "'billing@example.test'",
        "takeSavedFrom({connected: true, from_email: 'books@example.test',"
        " from_email_set: true});\n",
    )
    assert got["box"]["value"] == "billing@example.test"
    assert got["snap"]["smtp_from_email"] == "books@example.test"


def test_the_from_box_step_needs_no_page(tmp_path):
    # the harness's document may have no lookups at all; nothing throws
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    got = _run_from_probe(
        tmp_path,
        "var document = {};\nvar SettingsPage = {_snapshot: null};\n",
        "takeSavedFrom({from_email: 'books@example.test', from_email_set: true});\n",
    )
    assert got["snap"] is None
    assert got["settings"]["smtp_from_email"] == "books@example.test"


def test_both_sign_in_finishes_take_the_saved_from_address():
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "js" / "email_signin.js").read_text(
        encoding="utf-8"
    )
    assert js.count("takeSavedFrom(res);") == 2
    for name in ("function doGoogleFinish(", "function pollOnce("):
        body = js[js.index(name) :]
        assert body.index("takeSavedFrom(res);") < body.index("serverSaved();")


def test_the_built_in_microsoft_step_asks_which_kind_of_account():
    # the built-in app takes work and personal accounts, and each kind signs
    # in through its own authority, so the wizard asks and sends the answer
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "js" / "email_signin.js").read_text(
        encoding="utf-8"
    )
    assert "What kind of Microsoft account is it?" in js
    assert "Work or school (Microsoft 365)" in js
    assert "Personal (Outlook.com, Hotmail or Live)" in js
    assert "msBuiltin() ? (w.personal ? 'consumers' : '')" in js


def test_a_microsoft_code_says_its_kind_and_swaps_for_the_other():
    # the kind picker is gone once a code shows, and Microsoft refuses a code
    # asked for the other kind on its own page; the code names its kind and
    # one button gets the other kind's
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "js" / "email_signin.js").read_text(
        encoding="utf-8"
    )
    assert "This code is for a work or school account (Microsoft 365)." in js
    assert "Get a code for a personal account instead" in js
    assert "This code is for a personal account (Outlook.com, Hotmail or Live)." in js
    assert "Get a code for a work or school account instead" in js
    # shown with the code, for the built-in app only (an own app has a tenant)
    assert "if (builtin) html += msCodeKindHtml(w);" in js
    # the swap drops the code as Cancel does, flips the kind, asks again
    swap = js[js.index("function doMsOtherKind(btn)") :]
    swap = swap[: swap.index("\n    }\n") + 1]
    cancel = swap.index("'/settings/email-oauth/cancel'")
    assert swap.index("stopPolling();") < cancel
    flip = swap.index("w.personal = !w.personal;")
    assert flip < swap.index("doMsGetCode(btn);")
    assert ".then(next).catch(next)" in swap


def test_the_wizard_text_stays_within_the_browser_floor_and_names_no_date():
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "js" / "email_signin.js").read_text(
        encoding="utf-8"
    )
    assert "Use my own Entra app" in js
    assert "Personal Gmail address? An app password is quicker" in js
    assert "myaccount.google.com/apppasswords" in js
    assert "Microsoft is turning off password sign-in for Office 365 mail." in js
    line = next(ln for ln in js.splitlines() if "turning off password sign-in" in ln)
    assert re.search(r"20\d\d", line) is None
    css = (root / "app" / "static" / "css" / "email-signin.css").read_text(
        encoding="utf-8"
    )
    assert "color-mix(" not in css
    assert ":has(" not in css


def _signin_race_probe(tmp_path, scenario):
    """Run the Microsoft code/poll functions of email_signin.js in node with
    a hand-driven API and timers, and return what the wizard ended up on."""
    root = Path(__file__).resolve().parents[1]
    js = (root / "app" / "static" / "js" / "email_signin.js").read_text(
        encoding="utf-8"
    )
    codes = js[
        js.index("    function doMsGetCode(btn) {") : js.index(
            "    function checkPayload(provider) {"
        )
    ]
    polls = js[
        js.index("    function startPolling() {") : js.index(
            "    window.EmailSignIn = {"
        )
    ]
    first, second = secrets.token_hex(4).upper(), secrets.token_hex(4).upper()
    probe = tmp_path / "swap_race_probe.js"
    probe.write_text(
        "var calls = [];\n"
        "function send(url) {\n"
        "  var c = {url: url};\n"
        "  c.promise = new Promise(function (ok, fail) { c.ok = ok; c.fail = fail; });\n"
        "  calls.push(c);\n"
        "  return c.promise;\n"
        "}\n"
        "var API = {post: function (url) { return send(url); }};\n"
        "var timers = [];\n"
        "function setTimeout(fn) { timers.push(fn); return timers.length; }\n"
        "function clearTimeout(id) { timers[id - 1] = null; }\n"
        "function setInterval() { return 1; }\n"
        "function clearInterval() {}\n"
        "var rootEl = {};\n"
        "var document = {body: {contains: function () { return true; }}};\n"
        "function el(id) { return id === 'eo-root' ? rootEl : null; }\n"
        "var LINKS = {msDeviceLogin: 'https://login.example/device'};\n"
        "function msBuiltin() { return true; }\n"
        "function currentFromAddress() { return ''; }\n"
        "function renderBody() {}\n"
        "function toast() {}\n"
        "function setSavedMethod() {}\n"
        "function serverSaved() {}\n"
        "function fmtMmSs() { return ''; }\n"
        "function errToAlert(err) { return {message: err.message, kind: err.kind}; }\n"
        "var state = {alert: null, status: null, forcedWizard: '', wizard: {microsoft: {\n"
        "  personal: false, started: false, userCode: '', intervalMs: 5000,\n"
        "  polling: false, pollTimer: null, countdownTimer: null, attempt: 0}}};\n"
        + codes
        + polls
        + "function flush() { return new Promise(function (r) { setImmediate(r); }); }\n"
        "function last(url) {\n"
        "  for (var i = calls.length - 1; i >= 0; i--) if (calls[i].url === url) return calls[i];\n"
        "}\n"
        "function fireTimers() {\n"
        "  var due = timers; timers = [];\n"
        "  due.forEach(function (fn) { if (fn) fn(); });\n"
        "}\n"
        "var btn = {disabled: false};\n"
        "var w = state.wizard.microsoft;\n"
        "var scenario = " + json.dumps(scenario) + ";\n"
        "(async function () {\n"
        "  doMsGetCode(btn);\n"
        "  last('/settings/email-oauth/start').ok({user_code: "
        + json.dumps(first)
        + ", expires_in: 900, interval: 5});\n"
        "  await flush();\n"
        "  fireTimers();\n"
        "  var oldPoll = last('/settings/email-oauth/poll');\n"
        "  if (scenario === 'cancel') { doMsCancel(btn); } else { doMsOtherKind(btn); }\n"
        "  last('/settings/email-oauth/cancel').ok({});\n"
        "  await flush();\n"
        "  if (scenario === 'cancel') doMsGetCode(btn);\n"
        "  last('/settings/email-oauth/start').ok({user_code: "
        + json.dumps(second)
        + ", expires_in: 900, interval: 5});\n"
        "  await flush();\n"
        "  var shown = w.userCode;\n"
        "  if (scenario === 'stale-success') {\n"
        "    oldPoll.ok({connected: true, provider: 'microsoft', account: 'a@b.example'});\n"
        "  } else {\n"
        "    oldPoll.fail({message: 'There is no sign-in waiting.', kind: 'no_pending'});\n"
        "  }\n"
        "  await flush();\n"
        "  var pollsBefore = calls.filter(function (c) {\n"
        "    return c.url === '/settings/email-oauth/poll'; }).length;\n"
        "  fireTimers();\n"
        "  var pollsAfter = calls.filter(function (c) {\n"
        "    return c.url === '/settings/email-oauth/poll'; }).length;\n"
        "  process.stdout.write(JSON.stringify({shown: shown, code: w.userCode,\n"
        "    started: w.started, polling: w.polling, alert: state.alert,\n"
        "    connected: !!(state.status && state.status.connected), personal: w.personal,\n"
        "    pollsBefore: pollsBefore, pollsAfter: pollsAfter}));\n"
        "})();\n",
        encoding="utf-8",
    )
    proc = subprocess.run(
        ["node", str(probe)],
        cwd=root,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert proc.returncode == 0, proc.stderr
    return second, json.loads(proc.stdout)


@pytest.mark.parametrize("scenario", ["swap", "cancel", "stale-success"])
def test_a_late_answer_for_a_dropped_code_leaves_the_new_code_alone(tmp_path, scenario):
    # a check-in still waiting on Microsoft when the code is swapped for the
    # other kind (or cancelled and a new one asked for) answers after the new
    # code is on screen; that answer belongs to the dropped code and must not
    # stop the new code's polling, clear it, or connect anything
    if shutil.which("node") is None:
        pytest.skip("node is not installed")
    second, got = _signin_race_probe(tmp_path, scenario)
    assert got["shown"] == second
    assert got["code"] == second
    assert got["started"] is True
    assert got["polling"] is True
    assert got["alert"] is None
    assert got["connected"] is False
    # the new code keeps checking in
    assert got["pollsAfter"] == got["pollsBefore"] + 1
    if scenario == "swap":
        assert got["personal"] is True


def test_no_sign_in_waiting_names_the_button_that_starts_one():
    # there is no Start button; the sentence names the one each wizard has
    ms = email_oauth.OAuthError("no_pending", "microsoft").sentence()
    google = email_oauth.OAuthError("no_pending", "google").sentence()
    assert "Press Get my sign-in code to begin." in ms
    assert "Press Sign in with Google to begin." in google
    for kind in ("no_pending", "pending_expired", "state"):
        for provider in ("microsoft", "google"):
            text = email_oauth.OAuthError(kind, provider).sentence()
            assert "Press Start" not in text
