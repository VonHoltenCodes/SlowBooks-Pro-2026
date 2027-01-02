"""The sign-in page on an install with a firm profile (#1961): who you are
first, then the companies that person can open. auth.js is run under node
on a small stand-in for the page (tests/js/firm_auth_probe.js); the statuses
it is given are the server's own (tests/test_firm_sign_in_1961.py pins
them)."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from tests import made_up

ROOT = Path(__file__).resolve().parents[1]

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")

BEFORE = {
    "setup_needed": False,
    "authenticated": False,
    "multi_user": False,
    "company_name": "",
    "accountants_copy": None,
    "desktop": False,
    "firm": {"sign_in": True},
}


def _signed_in(**more):
    firm = {
        "sign_in": True,
        "signed_in": True,
        "username": "lee",
        "display_name": "Lee Ortiz",
        "must_change_password": False,
        "companies": [
            {"file": "alpha-hardware.db", "name": "Alpha Hardware"},
            {"file": "bravo-food-pantry.db", "name": "Bravo Food Pantry"},
        ],
    }
    firm.update(more)
    return dict(BEFORE, firm=firm)


def _probe(**scenario):
    out = subprocess.run(
        [
            "node",
            str(ROOT / "tests" / "js" / "firm_auth_probe.js"),
            json.dumps(scenario),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_the_first_screen_asks_who_you_are_and_names_no_company():
    out = _probe(statuses=[BEFORE])
    assert out["overlays"] == 1 and out["results"] == [True, True]
    html = out["html"]
    assert 'id="auth-firm-change"' in out["link_row"]
    assert "Sign in to SlowBooks Pro" in html
    assert 'id="auth-username"' in html and 'id="auth-password"' in html
    # a typed username, never a list of names; and no company to choose
    assert "<select" not in html
    assert 'id="auth-company"' not in html
    assert "Unlock" not in html
    assert out["status_text"] == "Sign in to continue"
    assert out["status_company"] == ""


def test_signing_in_sends_the_one_password_to_the_firm_sign_in():
    password = made_up.password()
    out = _probe(
        statuses=[BEFORE],
        values={"#auth-username": " lee ", "#auth-password": password},
        submit=True,
    )
    assert out["calls"] == [
        {
            "url": "/api/auth/firm/login",
            "body": {"username": "lee", "password": password},
        }
    ]
    assert out["reloads"] == 1  # in a company: the page starts over in it


def test_a_refusal_stays_on_the_form_with_the_servers_sentence():
    out = _probe(
        statuses=[BEFORE],
        values={"#auth-username": "lee", "#auth-password": made_up.password()},
        answers=[{"status": 401, "detail": "Incorrect username or password"}],
        submit=True,
    )
    assert out["error"] == "Incorrect username or password"
    assert out["reloads"] == 0
    assert "Sign in to SlowBooks Pro" in out["final_html"]


def test_after_the_sign_in_the_persons_companies_are_offered():
    out = _probe(
        statuses=[BEFORE, _signed_in()],
        values={"#auth-username": "lee", "#auth-password": made_up.password()},
        answers=[{"status": "ok", "authenticated": False, "companies": []}],
        submit=True,
    )
    assert "Sign in to SlowBooks Pro" in out["html"]
    html = out["final_html"]
    assert "Choose a company" in html
    assert "Signed in as Lee Ortiz." in html
    assert "Alpha Hardware" in html and "Bravo Food Pantry" in html
    assert 'id="auth-password"' not in html


def test_choosing_a_company_opens_it():
    out = _probe(
        statuses=[_signed_in()],
        values={"#auth-company": "bravo-food-pantry.db"},
        submit=True,
    )
    assert out["calls"] == [
        {"url": "/api/auth/company", "body": {"file": "bravo-food-pantry.db"}}
    ]
    assert out["reloads"] == 1


def test_a_person_with_no_company_is_told_so():
    out = _probe(statuses=[_signed_in(companies=[])])
    assert "No company is open to you yet" in out["html"]
    assert 'id="auth-firm-sign-out"' in out["link_row"]
    assert 'id="auth-submit"' not in out["html"]


def test_in_the_apps_window_a_company_the_person_is_not_in_says_that():
    """2.35.0-rc.1 gate: the window has one company open, the one chosen
    from its list. A person in two other companies who opened a third read
    "No company is open to you yet"."""
    out = _probe(statuses=[dict(_signed_in(companies=[]), desktop=True)])
    assert "No company is open to you yet" not in out["html"]
    assert "This company is not open to you." in out["html"]
    assert "sign out and choose another company" in out["html"]
    assert 'id="auth-firm-sign-out"' in out["link_row"]


def test_a_firm_profile_that_cannot_be_read_is_said_on_the_sign_in_page():
    words = "The firm profile on this computer cannot be read."
    firm = {"sign_in": True, "unreadable": words + " <b>"}
    out = _probe(statuses=[dict(BEFORE, desktop=True, firm=firm)])
    assert 'id="auth-firm-unreadable" role="alert"' in out["html"]
    assert words + " &lt;b&gt;" in out["html"]
    assert 'id="auth-username"' in out["html"]
    # and nothing of the kind on an install whose profile reads
    assert "auth-firm-unreadable" not in _probe(statuses=[BEFORE])["html"]


def test_a_username_is_kept_as_typed():
    """macOS capitalized and autocorrected what was typed in a Username box
    ("ownro" was saved as "owner", 2.35.0-rc.1 gate)."""
    html = _probe(statuses=[BEFORE])["html"]
    box = html[html.index('id="auth-username"') :]
    box = box[: box.index(">")]
    for said in ('autocapitalize="none"', 'autocorrect="off"', 'spellcheck="false"'):
        assert said in box
    as_typed = 'autocapitalize="none" autocorrect="off" spellcheck="false"'
    for name, box_id in (
        ("firm_staff.js", "firm-new-username"),
        ("settings.js", "user-new-username"),
        ("firm_page.js", "firm-convert-username"),
        ("firm_page.js", "firm-prove-username"),
    ):
        page = (ROOT / "app" / "static" / "js" / name).read_text(encoding="utf-8")
        tag = page[page.index(f'id="{box_id}"') :]
        assert as_typed in tag[: tag.index(">")], box_id


def test_a_person_just_added_is_offered_for_matching():
    """2.35.0-rc.1 gate: the people offered beside each company user were
    the ones read when the page last looked, so a person added since was
    missing until Look again."""
    page = (ROOT / "app" / "static" / "js" / "firm_page.js").read_text(encoding="utf-8")
    prove = page[page.index("async prove(e)") :]
    prove = prove[: prove.index("const people = FirmPage._people.map")]
    assert "API.get('/auth/firm/staff')" in prove


def test_a_one_time_password_is_replaced_before_anything_opens():
    new = made_up.password()
    out = _probe(
        statuses=[_signed_in(must_change_password=True, companies=[])],
        values={"#auth-new-password": new, "#auth-new-password-confirm": new},
        submit=True,
    )
    assert "Set your password" in out["html"]
    assert 'id="auth-company"' not in out["html"]
    assert out["calls"] == [
        {"url": "/api/auth/firm/password", "body": {"new_password": new}}
    ]
    out = _probe(
        statuses=[_signed_in(must_change_password=True, companies=[])],
        values={
            "#auth-new-password": new,
            "#auth-new-password-confirm": made_up.password(),
        },
        submit=True,
    )
    assert out["calls"] == []
    assert out["error"] == "Passwords do not match."


def test_changing_your_password_signs_in_first_with_the_one_in_use():
    current, new = made_up.password(), made_up.password()
    out = _probe(
        statuses=[BEFORE],
        click="#auth-firm-change",
        values={
            "#auth-username": "lee",
            "#auth-password": current,
            "#auth-new-password": new,
            "#auth-new-password-confirm": new,
        },
        answers=[{"status": "ok", "authenticated": False, "companies": []}],
        submit=True,
    )
    assert "Change your password" in out["after_click_html"]
    assert out["calls"] == [
        {
            "url": "/api/auth/firm/login",
            "body": {"username": "lee", "password": current},
        },
        {
            "url": "/api/auth/firm/password",
            "body": {"new_password": new, "current_password": current},
        },
    ]


def test_a_companys_own_address_signs_in_to_that_company_only():
    code = made_up.password()[:24].replace("!", "x")
    password = made_up.password()
    out = _probe(
        statuses=[BEFORE],
        search="?company=" + code,
        values={"#auth-username": "client", "#auth-password": password},
        submit=True,
    )
    assert "Sign in to your books" in out["html"]
    assert 'id="auth-company"' not in out["html"]
    assert out["calls"] == [
        {
            "url": "/api/auth/firm/company-login",
            "body": {"username": "client", "password": password, "link": code},
        }
    ]


def test_with_no_firm_profile_the_page_is_the_one_it_was():
    status = {
        "setup_needed": False,
        "authenticated": False,
        "multi_user": False,
        "company_name": "Harbor Light Bakery",
        "accountants_copy": None,
        "desktop": False,
    }
    out = _probe(statuses=[status], search="?company=" + made_up._word())
    assert "Unlock Harbor Light Bakery" in out["html"]
    assert "Sign in to SlowBooks Pro" not in out["html"]
    assert 'id="auth-username"' not in out["html"]
    password = made_up.password()
    out = _probe(statuses=[status], values={"#auth-password": password}, submit=True)
    assert [c["url"] for c in out["calls"]] == ["/api/auth/login"]
    assert out["calls"][0]["body"]["password"] == password
