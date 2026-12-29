"""The product's name in text a user reads is "SlowBooks Pro" (round 13, P12-3).

The desktop Sign Out confirmation said "Sign out of SlowBooks?". This pins
that sentence, sweeps the page scripts and templates for a bare "SlowBooks"
outside comments, and pins the server and launcher sentences fixed with it.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
JS = ROOT / "app" / "static" / "js"
TEMPLATES = ROOT / "app" / "templates"

# A bare "SlowBooks": not "SlowBooks Pro", not the companion app's name
# "SlowBooks Switchboard", not the relay's or the suggested Google project's
# name, and not part of an identifier, header, path or URL
# (SlowBooksBoot, X-SlowBooks-Company, SlowBooks-Pro-2026, ...).
BARE = re.compile(r"SlowBooks(?! Pro| Switchboard| relay| Mail)(?![A-Za-z_\-.])")
COMMENT = re.compile(r"^\s*(//|\*|/\*|\{#)")


def _offending_lines(paths):
    found = []
    for path in paths:
        for n, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if COMMENT.match(line):
                continue
            if BARE.search(line):
                found.append(f"{path.relative_to(ROOT)}:{n}: {line.strip()}")
    return found


def test_sign_out_confirmation_names_the_product():
    src = (JS / "bootstrap.js").read_text(encoding="utf-8")
    assert "askConfirm('Sign out of SlowBooks Pro?')" in src
    assert "Sign out of SlowBooks?" not in src


def test_page_scripts_and_templates_never_say_bare_slowbooks():
    paths = sorted(JS.glob("*.js")) + sorted(TEMPLATES.rglob("*.html"))
    assert paths
    assert _offending_lines(paths) == []


def test_the_window_itself_never_says_bare_slowbooks():
    # the sidebar's footer read "(c) 2026 SlowBooks" (round 13, P13-1)
    shell = ROOT / "index.html"
    html = re.sub(r"<!--.*?-->", "", shell.read_text(encoding="utf-8"), flags=re.S)
    assert "&copy; 2026 SlowBooks Pro\n" in html
    # the home screen's label under the icon is the short name, kept to the
    # twelve characters a phone shows (tests/test_install_as_app.py)
    short_name = 'name="apple-mobile-web-app-title" content="SlowBooks"'
    assert [
        line.strip()
        for line in html.splitlines()
        if BARE.search(line) and short_name not in line
    ] == []


def test_server_and_launcher_sentences_name_the_product():
    expected = {
        "desktop_launcher.py": "; SlowBooks Pro needs ",
        "app/services/document_check.py": '"SlowBooks Pro figures this form "',
        "app/services/qbo_export_import.py": "SlowBooks Pro keeps for its control",
        "app/routes/simplefin.py": "imports into a SlowBooks Pro account",
        "app/services/bank_csv_import.py": (
            "SlowBooks Pro doesn't recognize this file's columns"
        ),
        "app/services/ai_service.py": "Point SlowBooks Pro at any",
        "app/services/mercury_service.py": "matching entry in SlowBooks Pro.",
        "app/templates/analytics_pdf.html": "<title>SlowBooks Pro Analytics",
    }
    for rel, words in expected.items():
        assert words in (ROOT / rel).read_text(encoding="utf-8"), rel
