"""The Install app entry in Settings: shown only where the browser can install
SlowBooks Pro (Chrome, Edge and Android fire beforeinstallprompt; Safari on an
iPhone or iPad gets the Add to Home Screen steps), and gone once installed, and
never in the desktop app. The source checks; tests/test_install_app_button_browser.py
runs it in playwright's Chromium."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PWA = (ROOT / "app" / "static" / "js" / "pwa.js").read_text(encoding="utf-8")
SETTINGS = (ROOT / "app" / "static" / "js" / "settings.js").read_text(encoding="utf-8")


def test_the_install_code_is_a_separate_block_at_the_end_of_pwa_js():
    assert PWA.rstrip().endswith("})();")
    first = PWA.index("if (!ios) return;")
    assert "window.SlowBooksInstall = {" in PWA[first:]


def test_the_desktop_window_never_listens():
    block = PWA[PWA.index("window.SlowBooksInstall = {") :]
    guard = block.index("if (desktopApp()) return;")
    listen = block.index("addEventListener('beforeinstallprompt'")
    assert guard < listen


def test_the_ios_tip_is_the_ios_26_wording_and_static_text():
    assert "Tap Share, then View More, then Add to Home Screen." in SETTINGS
    start = SETTINGS.index('id="settings-install-app"')
    section = SETTINGS[start : SETTINGS.index('<div class="settings-section"', start)]
    assert "innerHTML" not in section
    assert section.count("${") == 1
    assert "${hintList(" in section


def test_the_section_is_hidden_until_the_loader_shows_it():
    """The section starts hidden; the loader, called once from the load list,
    is what shows it."""
    marker = 'id="settings-install-app"'
    at = SETTINGS.index(marker)
    tag = SETTINGS[SETTINGS.rindex("<div", 0, at) : SETTINGS.index(">", at)]
    assert " hidden " in tag
    assert (
        "SettingsPage.loadPostSoundPref();\n            SettingsPage.loadInstallApp();"
        in SETTINGS
    )
    assert "loadInstallApp() {" in SETTINGS


def test_nothing_is_offered_without_a_secure_context_or_when_installed():
    start = PWA.index("state: function () {")
    state = PWA[start : PWA.index("prompt: function () {", start)]
    assert "!window.isSecureContext" in state
    assert "installed" in state
    assert "standalone()" in state


def test_prompt_that_throws_resolves_unavailable():
    block = PWA[PWA.index("prompt: function ()") :]
    block = block[: block.index("if (desktopApp()) return;")]
    assert "try {" in block and "asked = ev.prompt();" in block
    assert (
        "return Promise.resolve('unavailable'); // a prompt() that throws at once"
        in block
    )


def test_load_install_app_guards_state():
    body = SETTINGS[SETTINGS.index("loadInstallApp() {") :]
    body = body[: body.index("installApp() {", 10)]
    assert "try {" in body and "catch (e)" in body
    assert "window.SlowBooksInstall.state() || { kind: 'none' }" in body
    assert (
        "const st = window.SlowBooksInstall ? window.SlowBooksInstall.state()"
        not in body
    )
