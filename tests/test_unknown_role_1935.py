"""A role this version does not know is refused everything (#1935).

Roles are checked when they are written, so a sign-in or an API token can
only carry another value from a company file edited by hand, or one a newer
version gave a role this one has not heard of. Such a value used to fall
through the gate as a bookkeeper's, and the helper that hides an estimate's
cost side let it read the cost. Now every place that decides by role is
closed to it: the gate refuses each request with one sentence, the helpers
in app.routes._roles refuse rather than answer, and the sign-in status
carries the sentence so the page shows it with Sign out in place of the
shell.
"""

import secrets
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.main import _role_allows, _role_refusal
from app.models.api_tokens import ApiToken
from app.models.users import VALID_ROLES, User, is_known_role
from app.routes import _roles
from app.routes._roles import (
    UNKNOWN_ROLE_HEADER,
    UNKNOWN_ROLE_REFUSAL,
    UNKNOWN_ROLE_TOKEN_REFUSAL,
)
from app.services import auth as auth_service
from tests import made_up

# a role no version defines, new each run
MADE_UP = "role-" + secrets.token_hex(4)
JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"


def _request(role, token=None):
    """What a route is handed, as far as the role helpers read it."""
    state = SimpleNamespace()
    if token is not None:
        state.token_principal = token
    return SimpleNamespace(session={"role": role}, state=state)


def _user(db_session, role):
    name = "person-" + secrets.token_hex(3)
    word = made_up.password()
    db_session.add(
        User(
            username=name,
            display_name="Pat",
            password_hash=auth_service.hash_password(word),
            role=role,
            is_active=True,
        )
    )
    db_session.commit()
    return name, word


def _sign_in(client, name, word):
    client.post("/api/auth/logout")
    r = client.post("/api/auth/login", json={"username": name, "password": word})
    assert r.status_code == 200, r.text


def _refused(r, sentence=UNKNOWN_ROLE_REFUSAL):
    assert r.status_code == 403, (r.status_code, r.text)
    assert r.json()["detail"] == sentence
    assert r.headers.get(UNKNOWN_ROLE_HEADER) == "1"


# ---- the sentence ----------------------------------------------------------


def test_the_sentence_says_what_is_wrong_and_who_sets_it():
    assert "a role this version of SlowBooks Pro does not know" in UNKNOWN_ROLE_REFUSAL
    assert UNKNOWN_ROLE_REFUSAL.endswith(
        "An administrator can set its role under Settings → Users."
    )
    assert "Settings, API Tokens" in UNKNOWN_ROLE_TOKEN_REFUSAL


# ---- each place that decides by role ---------------------------------------


def test_only_the_four_roles_are_known():
    assert all(is_known_role(r) for r in VALID_ROLES)
    for value in (MADE_UP, "", None, "Admin", "admin ", 1, ("admin",)):
        assert not is_known_role(value), value


@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/invoices"),
        ("POST", "/api/invoices"),
        ("GET", "/api/settings"),
        ("GET", "/api/system"),
        ("PUT", "/api/settings"),
        ("GET", "/api/payroll"),
        ("GET", "/api/audit"),
        ("GET", "/api/whoami"),
        # a read whatever the method, for every role that is one
        ("POST", "/api/print-tokens"),
        ("GET", "/api/payments/payment-link/0"),
        ("POST", "/api/journal"),
        ("PUT", "/api/preferences/enter_moves"),
    ],
)
def test_the_gate_allows_an_unknown_role_nothing(method, path):
    for value in (MADE_UP, "", None):
        assert _role_allows(value, method, path) is False
    assert _role_refusal(MADE_UP, method, path) == UNKNOWN_ROLE_REFUSAL
    # and the administrator still passes, so the rule above is the role's
    assert _role_allows("admin", method, path) is True


@pytest.mark.parametrize(
    "helper",
    [
        _roles.current_role,
        _roles.is_admin,
        _roles.require_admin,
        _roles.reads_mail_server_words,
        _roles.may_run_payroll,
        _roles.may_download_backups,
        _roles.sees_estimate_cost,
        _roles.sends_documents,
    ],
)
def test_every_role_helper_refuses_an_unknown_role(helper):
    with pytest.raises(HTTPException) as refusal:
        helper(_request(MADE_UP))
    assert refusal.value.status_code == 403
    assert refusal.value.detail == UNKNOWN_ROLE_REFUSAL
    assert refusal.value.headers == {UNKNOWN_ROLE_HEADER: "1"}


@pytest.mark.parametrize(
    "helper",
    [
        _roles.current_role,
        _roles.is_admin,
        _roles.require_admin,
        _roles.may_run_payroll,
        _roles.may_download_backups,
        _roles.sees_estimate_cost,
        _roles.sends_documents,
    ],
)
# the made-up role has a fixed id: its own text differs in each worker of
# a parallel run, and the workers must collect the same tests
@pytest.mark.parametrize("role", [pytest.param(MADE_UP, id="made-up"), "", None])
def test_every_role_helper_refuses_a_token_with_an_unknown_role(helper, role):
    # every permission a token can carry, on a role that is not one; the
    # session behind it is an administrator's, which the token never borrows
    token = {
        "label": "agent",
        "role": role,
        "allow_backups": True,
        "allow_payroll": True,
        "allow_imports": True,
        "allow_tax_forms": True,
    }
    request = SimpleNamespace(
        session={"role": "admin"}, state=SimpleNamespace(token_principal=token)
    )
    with pytest.raises(HTTPException) as refusal:
        helper(request)
    assert refusal.value.status_code == 403
    assert refusal.value.detail == UNKNOWN_ROLE_TOKEN_REFUSAL


def test_the_cost_side_and_the_pay_address_are_named_by_who_reads_them():
    # open to the two roles that are listed, closed to the other two: a
    # role added later reads neither until it is added to the list
    for helper in (_roles.sees_estimate_cost, _roles.sends_documents):
        assert helper(_request("admin")) is True
        assert helper(_request("bookkeeper")) is True
        assert helper(_request("accountant")) is False
        assert helper(_request("readonly")) is False
        # a session with no role is the operator's own, as it always was
        assert helper(_request(None)) is True


def test_a_journal_entry_is_not_editable_by_an_unknown_role():
    from app.routes.journal import _je_editable

    txn = SimpleNamespace(source_type="manual")
    assert _je_editable(txn, False, "bookkeeper") is True
    assert _je_editable(txn, False) is True
    assert _je_editable(txn, False, MADE_UP) is False
    assert _je_editable(txn, False, "") is False


def test_other_companies_statements_are_closed_to_an_unknown_role():
    from app.services.combined_reports import _reads_statements

    assert _reads_statements("readonly") is True
    assert _reads_statements(MADE_UP) is False


def test_a_scheduled_run_is_not_credited_to_an_unknown_role(monkeypatch):
    from app.services import scheduler

    monkeypatch.setattr(scheduler, "_signed_in_as", None)
    monkeypatch.setattr(scheduler, "_wake_the_task", lambda: None)
    scheduler.note_sign_in("pat", MADE_UP)
    assert scheduler._signed_in_as == scheduler.SCHEDULED_RUN


# ---- a person signed in ----------------------------------------------------


def test_a_sign_in_with_an_unknown_role_sees_the_sentence_and_signs_out(
    client, db_session
):
    name, word = _user(db_session, MADE_UP)
    _sign_in(client, name, word)

    # what the page needs to say why and to offer Sign out: the status, the
    # page itself and its files
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is True
    assert status["role_unknown"] == UNKNOWN_ROLE_REFUSAL
    assert status["user"]["role"] == MADE_UP
    assert client.get("/").status_code == 200
    assert client.get("/static/js/auth.js").status_code == 200

    # everything else, reads and writes, the shell's own first reads, a
    # person's own preferences and the print address every role may make
    for method, path in (
        ("GET", "/api/invoices"),
        ("GET", "/api/customers"),
        ("GET", "/api/system"),
        ("GET", "/api/settings"),
        ("GET", "/api/whoami"),
        ("GET", "/api/estimates"),
        ("GET", "/api/employees"),
        ("GET", "/api/reports/profit-loss"),
        ("GET", "/api/preferences/enter_moves"),
        ("PUT", "/api/preferences/enter_moves"),
        ("POST", "/api/print-tokens"),
        ("POST", "/api/customers"),
        ("POST", "/api/journal"),
        ("PUT", "/api/settings"),
        ("GET", "/api/users"),
        ("DELETE", "/api/invoices/1"),
    ):
        _refused(client.request(method, path, json={} if method != "GET" else None))

    assert client.post("/api/auth/logout").status_code == 200
    after = client.get("/api/auth/status").json()
    assert after["authenticated"] is False
    assert "role_unknown" not in after
    assert client.get("/api/invoices").status_code == 401


@pytest.mark.parametrize("role", VALID_ROLES)
def test_a_known_role_is_not_told_its_role_is_unknown(client, db_session, role):
    name, word = _user(db_session, role)
    _sign_in(client, name, word)
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is True
    assert "role_unknown" not in status
    r = client.get("/api/invoices")
    assert r.status_code == 200, r.text
    assert UNKNOWN_ROLE_HEADER not in r.headers


def test_the_operators_own_sign_in_is_not_told_either(client):
    # a company with one password and no user list: no role, the operator's
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is True
    assert "role_unknown" not in status


def test_a_role_changed_under_a_sign_in_is_refused_on_the_next_request(
    client, db_session
):
    name, word = _user(db_session, "bookkeeper")
    _sign_in(client, name, word)
    assert client.get("/api/invoices").status_code == 200
    # the file edited by hand: no session version bumped, as the app would
    db_session.query(User).filter(User.username == name).update({"role": MADE_UP})
    db_session.commit()
    _refused(client.get("/api/invoices"))
    assert client.get("/api/auth/status").json()["role_unknown"] == UNKNOWN_ROLE_REFUSAL


# ---- an API token ----------------------------------------------------------


def test_a_token_with_an_unknown_role_is_refused_with_its_permissions(
    client, db_session
):
    r = client.post(
        "/api/tokens",
        json={
            "label": "agent-1935",
            "role": "bookkeeper",
            "allow_backups": True,
            "allow_payroll": True,
            "allow_imports": True,
            "allow_tax_forms": True,
        },
    )
    assert r.status_code == 201, r.text
    headers = {"Authorization": f"Bearer {r.json()['token']}"}
    client.post("/api/auth/logout")
    # as made, its permissions reach what the role alone does not
    assert client.get("/api/backups", headers=headers).status_code == 200
    assert client.get("/api/tax-forms/941", headers=headers).status_code != 403

    db_session.query(ApiToken).filter(ApiToken.label == "agent-1935").update(
        {"role": MADE_UP}
    )
    db_session.commit()
    for method, path in (
        ("GET", "/api/invoices"),
        ("GET", "/api/whoami"),
        ("POST", "/api/customers"),
        # each permission rode on a role; this one is not known
        ("GET", "/api/backups"),
        ("POST", "/api/backups"),
        ("GET", "/api/tax-forms/941"),
        ("GET", "/api/payroll"),
        ("POST", "/api/migration/dry-run"),
        ("GET", "/api/preferences/enter_moves"),
    ):
        _refused(
            client.request(
                method, path, headers=headers, json={} if method != "GET" else None
            ),
            UNKNOWN_ROLE_TOKEN_REFUSAL,
        )


# ---- the page --------------------------------------------------------------


def test_the_page_shows_the_servers_sentence_and_sign_out():
    auth_js = (JS / "auth.js").read_text(encoding="utf-8")
    # the status's sentence is drawn as it came, with Sign out, and the shell
    # behind is not handed the session
    assert "status.role_unknown" in auth_js
    assert "renderUnknownRole(status.role_unknown)" in auth_js
    assert '"/api/auth/logout"' in auth_js
    shown = auth_js.index("renderUnknownRole(status.role_unknown)")
    # before the signed-in page is handed on (with a firm profile, #1961,
    # that is where a setup that answered "Several people" ends)
    assert shown < auth_js.index("if (status.authenticated) {", shown)
    assert (
        "return true;"
        in auth_js[shown : auth_js.index("if (status.authenticated) {", shown)]
    )
    # a refusal met later (the role changed under the sign-in) opens the
    # same box, by the header the gate sets
    api_js = (JS / "api.js").read_text(encoding="utf-8")
    assert f"res.headers.get('{UNKNOWN_ROLE_HEADER}') === '1'" in api_js
    assert api_js.count("API.roleUnknown(res)") == 2
