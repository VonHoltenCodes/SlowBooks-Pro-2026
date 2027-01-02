"""The sign-in page in the app's own window on a firm's install (#1961):
what auth.js draws when the status says `firm.window`, on the fake page
tests/js/firm_auth_probe.js builds. No list of company files is offered,
a company's own user types the company's sign-in code, and "Many clients"
at the launcher's first screen lands on the firm profile form."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests import made_up

ROOT = Path(__file__).resolve().parents[1]
needs_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node is not installed"
)
BRIDGE = ["show_picker", "reset_firm_admin_password", "reset_firm_admins"]

SIGNED_OUT = {
    "setup_needed": False,
    "authenticated": False,
    "multi_user": False,
    "company_name": "",
    "accountants_copy": None,
    "desktop": True,
    "firm": {"sign_in": True, "window": True},
}


def _probe(**scenario):
    out = subprocess.run(
        [
            "node",
            str(ROOT / "tests" / "js" / "firm_auth_probe.js"),
            json.dumps(scenario),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
        cwd=ROOT,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@needs_node
def test_the_firms_sign_in_offers_no_list_of_company_files():
    out = _probe(statuses=[SIGNED_OUT], bridge=BRIDGE)
    assert "Choose a different company" not in out["html"] + out["link_row"]
    assert "auth-switch-company" not in out["html"] + out["link_row"]
    assert out["bridge_calls"] == []
    # the same page in the window of one company still offers it
    one = dict(SIGNED_OUT, firm={"sign_in": True})
    assert (
        "Choose a different company"
        in _probe(statuses=[one], bridge=BRIDGE)["link_row"]
    )


@needs_node
def test_a_companys_own_user_types_the_companys_sign_in_code():
    out = _probe(statuses=[SIGNED_OUT], bridge=BRIDGE)
    assert "ask the firm for your company’s sign-in code" in out["html"]
    assert "Sign in to this company with its own sign-in" not in out["html"]
    typed = made_up.password()
    out = _probe(
        statuses=[SIGNED_OUT],
        bridge=BRIDGE,
        click="#auth-own-here",
        values={
            "#auth-company-code": " http://127.0.0.1:3001/?company=Abc123_defGHI ",
            "#auth-username": "client",
            "#auth-password": typed,
        },
        submit=True,
    )
    assert 'id="auth-company-code"' in out["after_click_html"]
    assert "Company sign-in code" in out["after_click_html"]
    assert out["calls"] == [
        {
            "url": "/api/auth/firm/company-login",
            "body": {
                "username": "client",
                "password": typed,
                "link": "Abc123_defGHI",
            },
        }
    ]


@needs_node
def test_many_clients_at_the_first_screen_lands_on_the_firm_profile():
    status = {
        "setup_needed": True,
        "authenticated": False,
        "multi_user": False,
        "company_name": "",
        "accountants_copy": None,
        "desktop": True,
        "has_data": False,
        "firm_window": True,
    }
    out = _probe(
        statuses=[status], offer={"offered": True, "supported": True}, bridge=BRIDGE
    )
    html = out["html"]
    assert "Your firm" in html and 'id="firm_name"' in html
    # not the two questions again, and never one company's setup form
    assert "One business, or many clients?" not in html
    assert 'id="operator_name"' not in html
    assert out["bridge_calls"] == []
    # Back goes to the launcher's first screen
    back = _probe(
        statuses=[status],
        offer={"offered": True, "supported": True},
        bridge=BRIDGE,
        click="#auth-firm-back",
    )
    assert back["bridge_calls"] == [["show_picker"]]


@needs_node
def test_a_firm_window_with_no_firm_profile_goes_back_to_the_launcher():
    """The firm profile was removed (or none can be made): the page asks
    the launcher for its own first screen and sets nothing up."""
    status = {
        "setup_needed": True,
        "authenticated": False,
        "multi_user": False,
        "company_name": "",
        "accountants_copy": None,
        "desktop": True,
        "has_data": False,
        "firm_window": True,
    }
    out = _probe(
        statuses=[status], offer={"offered": False, "supported": True}, bridge=BRIDGE
    )
    assert out["bridge_calls"] == [["show_picker"]]
    assert "Your firm" not in out["html"] and 'id="operator_name"' not in out["html"]
    assert out["calls"] == []


@needs_node
def test_the_firms_own_books_are_made_only_when_the_box_is_ticked():
    status = {
        "setup_needed": True,
        "authenticated": False,
        "multi_user": False,
        "company_name": "",
        "accountants_copy": None,
        "desktop": True,
        "has_data": False,
        "firm_window": True,
    }
    typed = made_up.password()
    values = {
        "#firm_name": "Harbor Ledger Group",
        "#firm_display_name": "Avery Stone",
        "#firm_username": "avery",
        "#auth-password": typed,
        "#auth-password-confirm": typed,
    }
    out = _probe(
        statuses=[status],
        offer={"offered": True, "supported": True},
        bridge=BRIDGE,
        values=values,
        submit=True,
    )
    assert [c["url"] for c in out["calls"]] == ["/api/auth/firm/setup"]
    assert out["calls"][0]["body"] == {
        "firm_name": "Harbor Ledger Group",
        "display_name": "Avery Stone",
        "username": "avery",
        "password": typed,
    }


def test_the_pages_treat_the_firm_window_as_a_served_install():
    js = ROOT / "app" / "static" / "js"
    companies = (js / "companies.js").read_text(encoding="utf-8")
    is_desktop = companies[companies.index("_isDesktop() {") :]
    is_desktop = is_desktop[: is_desktop.index("},")]
    assert "App.firmWindow === true) return false;" in is_desktop
    app = (js / "app.js").read_text(encoding="utf-8")
    assert "App.firmWindow = a.firm_window === true;" in app
    assert "App.firm = a.firm && typeof a.firm === 'object' ? a.firm : null;" in app
    auth = (js / "auth.js").read_text(encoding="utf-8")
    offers = auth[auth.index("function offersPicker() {") :]
    assert offers.index("if (firmWindow) return false;") < offers.index(
        "return desktopWindow"
    )
    # a new firm profile no longer forces a company on its administrator
    render = auth[auth.index("function renderFirm(onSuccess, asked) {") :]
    render = render[: render.index("form.addEventListener")]
    assert "firm.first_company === true" not in render


def test_round_twos_findings_in_the_pages():
    """What the second round of the 2.35.0 release candidate's gate found in
    the window on a firm's install, read from the sources."""
    js = ROOT / "app" / "static" / "js"
    auth = (js / "auth.js").read_text(encoding="utf-8")
    # no company is named in the title bar on any of the firm's screens
    plain = auth[auth.index("function plainTitle() {") :]
    plain = plain[: plain.index("function renderFirm(")]
    assert 'document.title = "SlowBooks Pro 2026";' in plain
    assert 'App.setWindowTitle("")' in plain
    render = auth[auth.index("function renderFirm(onSuccess, asked) {") :]
    assert render.index("plainTitle();") < render.index("firm.signed_in === true")
    # two columns of codes only where two whole codes fit side by side
    assert "columns:2 13.5em;column-gap:44px;white-space:nowrap;" in auth
    # the firm's page: Esc closes it, and Close goes back to what opened it
    page = (js / "firm_page.js").read_text(encoding="utf-8")
    opened = page[page.index("async open(opts) {") : page.index("    close() {")]
    assert "else FirmPage._opener = document.activeElement;" in opened
    assert "if (e.key !== 'Escape' || e.defaultPrevented) return;" in opened
    closed = page[page.index("    close() {") :]
    closed = closed[: closed.index("async _run(")]
    assert "opener.focus();" in closed
    # an opened backup of a company that was in the firm comes back in it
    assert "comes back in the firm, with the people who were in it" in page
    # New recovery codes: the sheet is headed for the person
    staff = (js / "firm_staff.js").read_text(encoding="utf-8")
    assert "me.display_name || me.username || me.name || ''" in staff
    # a company just made is on the top bar's list without a reload
    companies = (js / "companies.js").read_text(encoding="utf-8")
    drawn = companies[companies.index("    async render() {") :]
    assert "CompaniesPage._refreshSwitch();" in drawn[:400]
    # the window asks at every start, so the company's own choice is not shown
    settings = (js / "settings.js").read_text(encoding="utf-8")
    pref = settings[settings.index("async loadSignInPref() {") :]
    pref = pref[: pref.index("},")]
    assert "if (sys && sys.desktop && !firmWindow)" in pref
    # the start page names no list on a firm's install while the sign-in opens
    launcher = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    firm = launcher[launcher.index("if (info.firm) {") :]
    assert "Opening the sign-in page" in firm[: firm.index("await openFirm();")]
