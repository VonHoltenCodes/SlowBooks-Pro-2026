"""First-run setup for a firm (#1961, stage 1): one business, or many
clients? On a new install that can hold a firm profile the first screen may
offer one; making it makes the firm's first person, its administrator, and
the first company is set up next with no password of its own. One business
is the setup it always was."""

import json
import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routes import firm as firm_routes
from app.services import firm_store, firm_users
from tests import firm_1961, made_up

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    """A new install: the one company it started with, nobody's yet."""
    with firm_1961.host(
        tmp_path, monkeypatch, firm=False, companies=("My Company",), served=False
    ) as made:
        yield made


def _firm(password=None, **over):
    body = {
        "firm_name": firm_1961.FIRM_NAME,
        "username": "Morgan",
        "display_name": "Morgan Reyes",
        "password": password or made_up.password(),
    }
    body.update(over)
    return body


TODAY = {
    "setup_needed": True,
    "authenticated": False,
    "multi_user": False,
    "company_name": "",
    "accountants_copy": None,
    "desktop": False,
    "has_data": False,
}


def test_a_new_install_is_offered_a_firm_profile_and_its_status_is_todays(fresh):
    client = TestClient(app)
    assert client.get("/api/auth/status").json() == TODAY
    assert client.get("/api/auth/firm/offer").json() == {
        "offered": True,
        "supported": True,
    }
    # asking changes nothing
    assert client.get("/api/auth/status").json() == TODAY
    assert not (fresh.dir / "firm.json").exists()


def test_one_business_is_the_setup_it_always_was(fresh):
    client = TestClient(app)
    password = made_up.password()
    r = client.post(
        "/api/auth/setup", json={"password": password, "company_name": "Cedar Bend"}
    )
    assert (r.status_code, r.json()) == (200, {"status": "ok", "authenticated": True})
    status = client.get("/api/auth/status").json()
    assert "firm" not in status and status["user"]["username"] == "admin"
    assert firm_1961.users_of(fresh, fresh.files[0])[0][:3] == (
        "admin",
        "local",
        "admin",
    )
    # ...and the firm path is no longer offered: stage 1 is for new installs
    assert client.get("/api/auth/firm/offer").json()["offered"] is False
    r = TestClient(app).post("/api/auth/firm/setup", json=_firm())
    assert (r.status_code, r.json()) == (409, {"detail": firm_routes.NOT_OFFERED})
    assert not (fresh.dir / "firm.json").exists()


def test_many_clients_makes_the_firm_and_then_the_first_company(fresh):
    client = TestClient(app)
    password = made_up.password()
    r = client.post("/api/auth/firm/setup", json=_firm(password))
    assert (r.status_code, r.json()) == (
        200,
        {"status": "ok", "authenticated": False, "first_company": True},
    )
    path = fresh.dir / "firm.json"
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert password not in path.read_text(encoding="utf-8")
    assert firm_store.firm_name() == firm_1961.FIRM_NAME
    assert firm_store.is_admin("morgan")
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is False and status["setup_needed"] is False
    assert status["firm"] == {
        "sign_in": True,
        "signed_in": True,
        "username": "morgan",
        "display_name": "Morgan Reyes",
        "must_change_password": False,
        "companies": [],
        # Firm Staff is reached from the list of companies too
        "admin": True,
        # the firm's administrator is shown their recovery codes first
        "recovery_codes_owed": True,
        "first_company": True,
        "first_company_name": "",
    }
    # nothing is open yet, and someone else learns nothing
    assert client.get("/api/customers").status_code == 401
    other = TestClient(app).get("/api/auth/status").json()
    assert other["firm"] == {"sign_in": True} and other["company_name"] == ""

    # The recovery codes come before the first company: it cannot be set
    # up until they have been shown and the person has said they saved them.
    body = {"company_name": "Cedar Bend Bakery"}
    refused = (403, {"detail": firm_routes.RECOVERY_CODES_FIRST})
    r = client.post("/api/auth/firm/company-setup", json=body)
    assert (r.status_code, r.json()) == refused
    shown = client.post("/api/auth/firm/recovery-codes", json={})
    assert shown.status_code == 200 and len(shown.json()["codes"]) == 10
    r = client.post("/api/auth/firm/company-setup", json=body)
    assert (r.status_code, r.json()) == refused  # shown, not yet saved
    assert firm_1961.users_of(fresh, fresh.files[0]) == []
    said = client.post("/api/auth/firm/recovery-codes/saved")
    assert (said.status_code, said.json()) == (
        200,
        {"status": "ok", "authenticated": False, "first_company": True},
    )
    status = client.get("/api/auth/status").json()["firm"]
    assert "recovery_codes_owed" not in status
    assert status["first_company"] is True and status["recovery_codes_left"] == 10
    for code in shown.json()["codes"]:
        assert code not in path.read_text(encoding="utf-8")

    r = client.post(
        "/api/auth/firm/company-setup",
        json={
            "company_name": "Cedar Bend Bakery",
            "entity_type": "s_corp",
            "use_account_numbers": "false",
        },
    )
    assert (r.status_code, r.json()) == (200, {"status": "ok", "authenticated": True})
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is True and status["setup_needed"] is False
    assert status["company_name"] == "Cedar Bend Bakery"
    assert status["user"]["username"] == "morgan" and status["user"]["role"] == "admin"
    assert status["firm"] == {
        "staff": True,
        "name": firm_1961.FIRM_NAME,
        "admin": True,
        "recovery_codes_left": 10,
    }
    assert firm_1961.users_of(fresh, fresh.files[0]) == [
        ("morgan", "firm", "admin", True, "!")
    ]
    settings = client.get("/api/settings").json()
    assert settings["entity_type"] == "s_corp"
    assert settings["use_account_numbers"] == "false"
    with firm_1961.company(fresh, fresh.files[0]) as db:
        assert firm_users.belongs(db)
    assert [c["name"] for c in client.get("/api/companies").json()] == [
        "Cedar Bend Bakery"
    ]
    actions = [line["action"] for line in firm_store.audit_lines()]
    assert "firm profile made" in actions and "first company set up" in actions
    # done once
    r = client.post("/api/auth/firm/company-setup", json={"company_name": "Again"})
    assert (r.status_code, r.json()) == (
        409,
        {"detail": firm_routes.FIRST_COMPANY_REFUSAL},
    )
    # a later sign-in goes straight into the one company
    again = TestClient(app)
    r = again.post(
        "/api/auth/firm/login", json={"username": "morgan", "password": password}
    )
    assert r.json() == {"status": "ok", "authenticated": True}


def test_a_firm_profile_is_made_once(fresh):
    first = TestClient(app).post("/api/auth/firm/setup", json=_firm())
    assert first.status_code == 200
    before = (fresh.dir / "firm.json").read_text(encoding="utf-8")
    r = TestClient(app).post("/api/auth/firm/setup", json=_firm(username="eve"))
    assert (r.status_code, r.json()) == (409, {"detail": firm_routes.NOT_OFFERED})
    assert firm_store.person("eve") is None
    after = json.loads((fresh.dir / "firm.json").read_text(encoding="utf-8"))
    assert after["firm_id"] == json.loads(before)["firm_id"]
    assert TestClient(app).get("/api/auth/firm/offer").json()["offered"] is False
    # and the old setup no longer answers on this install
    r = TestClient(app).post("/api/auth/setup", json={"password": made_up.password()})
    assert r.status_code == 403


@pytest.mark.parametrize(
    "over",
    [
        {"password": made_up.password()[:5]},
        {"username": "a b"},
        {"username": "operator"},
        {"firm_name": "   "},
    ],
)
def test_a_refused_firm_profile_leaves_nothing_behind(fresh, over):
    r = TestClient(app).post("/api/auth/firm/setup", json=_firm(**over))
    assert r.status_code == 400, r.text
    assert not (fresh.dir / "firm.json").exists()
    assert TestClient(app).get("/api/auth/status").json() == TODAY


def test_the_first_company_is_a_firm_administrators_to_set_up(fresh):
    body = {"company_name": "Cedar Bend Bakery"}
    # no firm profile: the operation is not there
    assert (
        TestClient(app).post("/api/auth/firm/company-setup", json=body).status_code
        == 404
    )
    admin = TestClient(app)
    password = made_up.password()
    admin.post("/api/auth/firm/setup", json=_firm(password))
    firm_1961.save_codes(admin)
    r = TestClient(app).post("/api/auth/firm/company-setup", json=body)
    assert (r.status_code, r.json()) == (401, {"detail": "Not authenticated"})
    added = firm_store.add_person("morgan", "lee", "Lee", "bookkeeper")
    lee = TestClient(app)
    lee.post(
        "/api/auth/firm/login",
        json={"username": "lee", "password": added["password"]},
    )
    r = lee.post("/api/auth/firm/company-setup", json=body)
    assert (r.status_code, r.json()) == (403, {"detail": firm_routes.ONE_TIME_FIRST})
    lee.post("/api/auth/firm/password", json={"new_password": made_up.password()})
    assert "first_company" not in lee.get("/api/auth/status").json()["firm"]
    r = lee.post("/api/auth/firm/company-setup", json=body)
    assert (r.status_code, r.json()) == (403, {"detail": firm_routes.FIRM_ADMIN_ONLY})
    r = admin.post(
        "/api/auth/firm/company-setup",
        json=body,
        headers={"Authorization": "Bearer " + made_up.password()},
    )
    assert (r.status_code, r.json()) == (403, {"detail": firm_routes.TOKEN_REFUSAL})
    assert firm_1961.users_of(fresh, fresh.files[0]) == []
    assert admin.post("/api/auth/firm/company-setup", json=body).status_code == 200
    # both are in it, with the roles the firm gave them
    assert [u[:3] for u in firm_1961.users_of(fresh, fresh.files[0])] == [
        ("lee", "firm", "bookkeeper"),
        ("morgan", "firm", "admin"),
    ]


def test_an_install_with_a_second_company_is_not_offered_one(tmp_path, monkeypatch):
    with firm_1961.host(tmp_path, monkeypatch, firm=False):
        assert TestClient(app).get("/api/auth/firm/offer").json() == {
            "offered": False,
            "supported": True,
        }
        r = TestClient(app).post("/api/auth/firm/setup", json=_firm())
        assert (r.status_code, r.json()) == (409, {"detail": firm_routes.NOT_OFFERED})
        assert not (tmp_path / "firm.json").exists()


def test_a_postgresql_install_gets_no_firm_profile(fresh, monkeypatch):
    monkeypatch.setattr(
        firm_store, "DATABASE_URL", "postgresql://books@localhost:5432/books"
    )
    firm_store.forget_cache()
    client = TestClient(app)
    assert client.get("/api/auth/firm/offer").json() == {
        "offered": False,
        "supported": False,
    }
    r = client.post("/api/auth/firm/setup", json=_firm())
    assert (r.status_code, r.json()) == (
        409,
        {
            "detail": "A firm profile needs the desktop app or the Windows Server Edition for now."
        },
    )
    assert not (fresh.dir / "firm.json").exists()
    # a firm.json left in the data folder is not read there either
    assert client.get("/api/auth/status").json() == TODAY


# ---- the screens (auth.js under node) --------------------------------------

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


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


@needs_node
def test_the_first_screen_asks_the_two_questions():
    out = _probe(statuses=[TODAY], offer={"offered": True, "supported": True})
    html = out["html"]
    assert "One business, or many clients?" in html
    assert "Just me on this computer, or several people?" in html
    # the setup form is not up yet, and nothing is asked twice
    assert 'id="operator_name"' not in html
    # several people: one short paragraph and the guide, nothing turned on
    assert html.count('<p id="auth-serving-note" hidden') == 1
    assert "https://www.slowbookspro.com/docs/server-edition/" in html
    assert out["calls"] == []


@needs_node
def test_one_business_just_me_goes_on_to_todays_setup():
    out = _probe(
        statuses=[TODAY], offer={"offered": True, "supported": True}, submit=True
    )
    assert 'id="operator_name"' in out["final_html"]
    assert 'id="auth-password-confirm"' in out["final_html"]
    assert "Set up SlowBooks Pro 2026" in out["final_html"]
    assert out["calls"] == []


@needs_node
def test_many_clients_goes_on_to_the_firm_profile():
    out = _probe(
        statuses=[TODAY],
        offer={"offered": True, "supported": True},
        checked=["#auth-clients-many"],
        submit=True,
    )
    html = out["final_html"]
    assert "Your firm" in html and 'id="firm_name"' in html
    assert "just one more company" in html
    assert 'id="company_name"' not in html


@needs_node
def test_an_install_that_is_not_offered_one_opens_on_todays_setup():
    for offer in ({"offered": False, "supported": False}, None):
        out = _probe(statuses=[TODAY], offer=offer)
        assert 'id="operator_name"' in out["html"]
        assert "One business, or many clients?" not in out["html"]


@needs_node
def test_a_new_firms_administrator_is_asked_for_the_first_company():
    status = dict(
        TODAY,
        setup_needed=False,
        company_name="",
        firm={
            "sign_in": True,
            "signed_in": True,
            "username": "morgan",
            "display_name": "Morgan Reyes",
            "must_change_password": False,
            "companies": [],
            "first_company": True,
            "first_company_name": "Cedar Bend Bakery",
        },
    )
    out = _probe(
        statuses=[status],
        values={"#company_name": "Cedar Bend Bakery", "#entity_choice": "llc:s_corp"},
        checked=["#use_account_numbers"],
        submit=True,
    )
    assert "The first company" in out["html"]
    assert 'value="Cedar Bend Bakery"' in out["html"]
    assert 'id="auth-password"' not in out["html"]
    assert out["calls"] == [
        {
            "url": "/api/auth/firm/company-setup",
            "body": {
                "company_name": "Cedar Bend Bakery",
                "entity_type": "llc",
                "llc_tax_election": "s_corp",
                "use_account_numbers": "true",
            },
        }
    ]
    assert out["reloads"] == 1


def test_several_people_is_wired_to_serve_this_office():
    """Stage 4's own functions, called and not copied: in the app the
    ServeOffice screen after setup, in the picker the launcher's bridge."""
    import re
    from pathlib import Path

    import desktop_launcher as dl

    root = Path(__file__).resolve().parent.parent
    auth = (root / "app/static/js/auth.js").read_text(encoding="utf-8")
    assert "window.ServeOffice.start()" in auth
    assert 'bridgeFor("office_serving_state")' in auth
    # the page never asks for the set-up itself, nor a ticket
    assert "serve_office(" not in auth and "/server-edition/office" not in auth
    picker = dl.PICKER_HTML
    for call in (
        "api.office_serving_state()",
        "pywebview.api.serve_office('')",
        "pywebview.api.open_served_office()",
    ):
        assert picker.count(call) == 1, call
    # no sentence of stage 4's is written again in the picker: the refusal,
    # what will happen, the warning and the result are the launcher's
    from app.services import office_serving

    for sentence in (
        office_serving.SIGN_IN_FIRST,
        office_serving.DECLINED,
        office_serving.NOT_INSTALLED,
        *office_serving.WHAT_WILL_HAPPEN,
    ):
        assert sentence not in picker
    block = re.search(r'<section class="office".*?</section>', picker, re.S).group(0)
    assert 'id="office" hidden' in block and block.count("<button") == 5
