"""No script of the app calls the browser's confirm(), alert() or prompt()
(#1706).

The browser heads those dialogs with the page's address. In the desktop
window that is "127.0.0.1:3001 says", which reads as an error to a new user.
utils.js has the app's own: askConfirm, askText, sayNotice and askChoice.
They return promises, so a call without `await` (or `.then`) goes ahead
whatever the answer; the second test refuses that too.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS_DIR = ROOT / "app/static/js"
JS_FILES = sorted(p for p in JS_DIR.glob("*.js") if p.name != "chart.umd.js")
PAGES = [ROOT / "index.html", *sorted((ROOT / "app/templates").rglob("*.html"))]

# confirm(...), window.confirm(...), or window.confirm handed on; not a
# method of the app's own (Overdraft.confirm, the install event's ev.prompt)
_NATIVE = re.compile(
    r"(?<![\w.$])(?:confirm|alert|prompt)\s*\("
    r"|\b(?:window|globalThis|self)\s*\.\s*(?:confirm|alert|prompt)\b"
)
# a method being defined under one of those names
_DEFINED = re.compile(r"^\s*(?:async\s+)?(?:confirm|alert|prompt)\s*\([^()]*\)\s*\{")
_COMMENT = re.compile(r"^\s*(?://|\*|/\*).*|\s//\s.*")

# Pages that are not the app's: a customer or an employee opens them in their
# own browser, at the server's public address, and they load none of the
# app's scripts. The portal's is a plain form whose submit waits for the answer.
_ALLOWED = {
    ("app/templates/portal/bank.html", "confirm('Remove this bank account?')"),
    ("app/templates/public_pay.html", "alert(data.detail ||"),
    ("app/templates/public_pay.html", "alert('Error: ' + e.message)"),
}


def _code_lines(path):
    for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        yield n, _COMMENT.sub("", line)


def test_the_scan_knows_a_native_dialog_when_it_sees_one():
    for call in (
        "if (!confirm('Void this bill?')) return;",
        "const x = window.prompt('Name:');",
        "onclick=\"if (confirm('Sure?')) go()\"",
        "`${alert(1)}`",
        "const ask = window.confirm;",
    ):
        assert _NATIVE.search(call), call
    for own in (
        "if (!(await askConfirm('Void this bill?'))) return;",
        "if (!(await Overdraft.confirm(id, 5))) return;",
        "asked = ev.prompt();",
        "_confirm(x)",
    ):
        assert not _NATIVE.search(own), own


def test_no_native_dialog_in_the_apps_scripts_or_pages():
    found, allowed = [], set()
    for path in JS_FILES + PAGES:
        name = path.relative_to(ROOT).as_posix()
        for n, line in _code_lines(path):
            if not _NATIVE.search(line) or _DEFINED.match(line):
                continue
            ok = {(f, part) for f, part in _ALLOWED if f == name and part in line}
            allowed |= ok
            if not ok:
                found.append(f"{name}:{n}: {line.strip()}")
    assert not found, (
        "the browser's own dialog is headed with the page's address; use "
        "askConfirm, askText or sayNotice (utils.js):\n" + "\n".join(found)
    )
    assert allowed == _ALLOWED, "an exemption no longer needed: take it off the list"


# Every helper that answers with a promise because it may ask.
_ASKS = re.compile(
    r"(?<![\w$])(?:askConfirm|askText|askChoice|sayNotice|ZeroTotal\.ask"
    r"|(?:ClassWarn|TxnWarn)\.ok(?:Value)?|Overdraft\.confirm"
    r"|PaymentTerms\.asksOverride|PaymentsPage\._asksOverdraw"
    r"|BillingSchedulePage\._askDate|SettingsPage\._confirmFiscalCalendar"
    r"|InvoicesPage\.creditLimitOk)\("
)


def test_every_question_is_waited_for():
    found = []
    for path in JS_FILES:
        for n, line in _code_lines(path):
            for m in _ASKS.finditer(line):
                before = line[: m.start()].rstrip()
                if before.endswith(("await", "function", "=>")):
                    continue
                found.append(f"{path.name}:{n}: {line.strip()}")
    assert not found, "asked without await, so any answer goes ahead:\n" + "\n".join(
        found
    )
