"""Can run payroll on a Bookkeeper's sign-in (#2010).

Payroll and HR were an administrator's, so a bookkeeper who ran payroll had
to be made an administrator and was handed users and settings with it. An
API token could already be a Bookkeeper that runs payroll (#755). An
administrator can now tick the same box on a Bookkeeper's sign-in. It reaches
what the token's box reaches, by the same rule in the gate, and what a
person running payroll also does at the screen: the direct deposit file for
a run and the employees' weekly timesheets. The parts of an employee that
are a sign-in, an identity paper or a bank account, the full Social Security
number, onboarding and a delete stay an administrator's. Pay is shown to that
sign-in wherever it is hidden from one that cannot run payroll. The box is
read from the user's row on every request, so ticking it, clearing it,
changing the role or turning the user off takes effect on the next one.
"""

import secrets
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.users import ROLE_ADMIN, ROLE_BOOKKEEPER, User
from app.routes import _roles
from app.routes.employees import _FULL_SSN_ADMIN_ONLY
from app.routes.users import BOOKKEEPER_ONLY, NOT_YOUR_OWN
from app.services import auth as auth_service
from tests import made_up
from tests.test_employee_full_ssn_1654 import _number
from tests.test_labor_rate_readers_2341 import (  # noqa: F401  (books: a fixture)
    LAST,
    NAME,
    RATE,
    books,
)

GATE = "Your role doesn't allow this action"
EMPLOYEE = {
    "first_name": "Dale",
    "last_name": "Whitaker",
    "pay_type": "salary",
    "pay_rate": 68000,
    "pay_frequency": "biweekly",
    "filing_status": "married",
    "work_state": "FL",
    "ssn_last_four": "4821",
}


def _add_user(client, role=ROLE_BOOKKEEPER, **fields):
    """A user made by the administrator through the API; (row, password)."""
    name, word = f"{role}-{secrets.token_hex(3)}", made_up.password()
    r = client.post(
        "/api/users", json={"username": name, "password": word, "role": role, **fields}
    )
    assert r.status_code == 201, r.text
    return r.json(), word


def _signed_in(user, word):
    """A client of its own, signed in as the user; the administrator's
    stays signed in beside it."""
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": user["username"], "password": word})
    assert r.status_code == 200, r.text
    return c


def _refused_by_the_gate(r):
    assert r.status_code == 403, (r.status_code, r.text)
    assert r.json()["detail"] == GATE, r.text


def _not_refused(r):
    assert r.status_code not in (401, 403), (r.status_code, r.text)


# the payroll areas, one read each
PAYROLL_READS = (
    "/api/payroll",
    "/api/payroll/earnings-types",
    "/api/payroll/local-tax/jurisdictions",
    "/api/tax-forms/941",
    "/api/benefits/codes",
    "/api/deductions/garnishments",
    "/api/union/locals",
    "/api/document-audits",
)


@pytest.fixture
def people(client):
    """A Bookkeeper with the box and one without, each signed in."""
    plain, plain_word = _add_user(client)
    boxed, boxed_word = _add_user(client, allow_payroll=True)
    assert plain["allow_payroll"] is False and boxed["allow_payroll"] is True
    return SimpleNamespace(
        admin=client,
        plain=_signed_in(plain, plain_word),
        boxed=_signed_in(boxed, boxed_word),
        plain_row=plain,
        boxed_row=boxed,
    )


# ---- the gate --------------------------------------------------------------


def test_without_the_box_a_bookkeeper_is_as_before(people):
    for path in PAYROLL_READS:
        _refused_by_the_gate(people.plain.get(path))
    _refused_by_the_gate(people.plain.post("/api/employees", json=EMPLOYEE))
    _refused_by_the_gate(people.plain.post("/api/payroll", json={}))
    status = people.plain.get("/api/auth/status").json()
    assert status["user"]["can_run_payroll"] is False
    # the daily books, as always
    assert people.plain.get("/api/invoices").status_code == 200


def test_with_the_box_a_bookkeeper_reaches_the_payroll_areas(people, seed_accounts):
    api = people.boxed
    assert api.get("/api/auth/status").json()["user"]["can_run_payroll"] is True
    for path in PAYROLL_READS:
        _not_refused(api.get(path))
    # an employee added and edited, with the pay fields
    r = api.post("/api/employees", json=EMPLOYEE)
    assert r.status_code == 201, r.text
    emp = r.json()
    got = api.get(f"/api/employees/{emp['id']}").json()
    assert float(got["pay_rate"]) == 68000 and got["filing_status"] == "married"
    assert got["ssn_last_four"] == "4821"
    r = api.put(f"/api/employees/{emp['id']}", json={"pay_rate": 70000})
    assert r.status_code == 200, r.text
    _not_refused(api.get(f"/api/employees/{emp['id']}/ytd"))
    _not_refused(api.get(f"/api/employees/{emp['id']}/opening-ytd"))
    # a pay run is the box's to make: the request is read, not turned away
    assert api.post("/api/payroll", json={}).status_code == 422
    # ... and the other Bookkeeper still reads the employee without the pay
    blank = people.plain.get(f"/api/employees/{emp['id']}").json()
    assert float(blank["pay_rate"]) == 0 and blank["ssn_last_four"] is None


def test_the_direct_deposit_file_and_the_weekly_timesheets_come_with_the_box(
    people, seed_accounts
):
    """What a person running payroll does at the screen beyond what a token
    does: the direct deposit file for a run, from the originating account
    saved in Settings, and the employees' weekly timesheets, their review
    and the hours report. The other Bookkeeper gets none of it."""
    emp = people.boxed.post("/api/employees", json=EMPLOYEE).json()
    reads = (
        "/api/payroll/1/nacha",
        f"/api/time-entries/weekly?employee_id={emp['id']}&week=2027-01-04",
        "/api/time-entries/hours-report?start=2027-01-01&end=2027-01-31",
    )
    for path in reads:
        _not_refused(people.boxed.get(path))
        _refused_by_the_gate(people.plain.get(path))
    # no such run: the request was read, and answered by the route
    assert people.boxed.get("/api/payroll/1/nacha").status_code == 404
    # the review and the delete of a week are the box's too
    _not_refused(people.boxed.post("/api/time-entries/weekly/review", json={}))
    _refused_by_the_gate(people.plain.post("/api/time-entries/weekly/review", json={}))


def test_what_stays_an_administrators(people, seed_accounts):
    api = people.boxed
    emp = api.post("/api/employees", json=EMPLOYEE).json()
    eid = emp["id"]
    for method, path in (
        # a sign-in, an identity paper, a bank account
        ("GET", f"/api/employees/{eid}/portal-token"),
        ("POST", f"/api/employees/{eid}/portal-token"),
        ("GET", f"/api/employees/{eid}/portal-access"),
        ("GET", f"/api/employees/{eid}/everify"),
        ("GET", f"/api/employees/{eid}/bank-accounts"),
        ("POST", f"/api/employees/{eid}/bank-accounts"),
        ("GET", f"/api/employees/{eid}/documents"),
        # the full Social Security number
        ("POST", f"/api/employees/{eid}/ssn"),
        # a direct deposit file made for an originating account sent with
        # the request, in place of the one saved in Settings
        ("POST", "/api/payroll/1/nacha"),
        # emailing pay stubs (#1950), reads included
        ("GET", "/api/payroll/stub-emails"),
        ("GET", "/api/payroll/1/stub-emails"),
        ("POST", "/api/payroll/1/stub-emails/send"),
        # onboarding, and a delete under an employee
        ("GET", f"/api/onboarding/{eid}"),
        ("DELETE", f"/api/employees/{eid}/opening-ytd"),
        # the administrator's own work
        ("PUT", "/api/settings"),
        ("POST", "/api/users"),
        ("POST", "/api/tokens"),
        ("POST", "/api/backups"),
        ("POST", "/api/migration/quickbooks/dry-run"),
        ("POST", "/api/companies"),
    ):
        body = None if method in ("GET", "DELETE") else {}
        _refused_by_the_gate(api.request(method, path, json=body))
    # the lists of users and tokens are refused by their own routes
    assert api.get("/api/users").status_code == 403
    assert api.get("/api/tokens").status_code == 403


def test_the_full_social_security_number_is_an_administrators_to_enter(
    people, seed_accounts
):
    api = people.boxed
    # one the app takes: in the issued ranges, as the full-number tests make it
    number, _formatted = _number()
    r = api.post("/api/employees", json={**EMPLOYEE, "ssn": number})
    assert r.status_code == 403 and r.json()["detail"] == _FULL_SSN_ADMIN_ONLY
    assert number not in r.text
    emp = api.post("/api/employees", json=EMPLOYEE).json()
    r = api.put(f"/api/employees/{emp['id']}", json={"ssn": number})
    assert r.status_code == 403 and r.json()["detail"] == _FULL_SSN_ADMIN_ONLY
    # the administrator enters it; the Bookkeeper reads that one is on file
    r = people.admin.put(f"/api/employees/{emp['id']}", json={"ssn": number})
    assert r.status_code == 200, r.text
    got = api.get(f"/api/employees/{emp['id']}").json()
    assert got["has_full_ssn"] is True and number not in str(got)
    # ... and cannot clear it, or print it on a report
    r = api.put(f"/api/employees/{emp['id']}", json={"ssn": ""})
    assert r.status_code == 403 and r.json()["detail"] == _FULL_SSN_ADMIN_ONLY
    from app.routes.union_payroll import _full_ssn_allowed

    asking = SimpleNamespace(
        session={"role": ROLE_BOOKKEEPER}, state=SimpleNamespace(session_payroll=True)
    )
    assert _full_ssn_allowed(asking, False) is False
    with pytest.raises(HTTPException) as refusal:
        _full_ssn_allowed(asking, True)
    assert refusal.value.status_code == 403


# ---- may_run_payroll, and the pay it shows ----------------------------------


def _asking(role, box=None, token=None):
    state = SimpleNamespace()
    if box is not None:
        state.session_payroll = box
    if token is not None:
        state.token_principal = token
    return SimpleNamespace(session={"role": role}, state=state)


def test_may_run_payroll_follows_the_gates_stamp():
    assert _roles.may_run_payroll(_asking("admin")) is True
    assert _roles.may_run_payroll(_asking("bookkeeper")) is False
    assert _roles.may_run_payroll(_asking("bookkeeper", box=False)) is False
    assert _roles.may_run_payroll(_asking("bookkeeper", box=True)) is True
    # only the gate's own True counts
    assert _roles.may_run_payroll(_asking("bookkeeper", box="yes")) is False
    # a token answers for itself, never by a sign-in's stamp
    token = {"role": "bookkeeper", "allow_payroll": False}
    assert _roles.may_run_payroll(_asking("bookkeeper", True, token)) is False
    token = {"role": "bookkeeper", "allow_payroll": True}
    assert _roles.may_run_payroll(_asking("bookkeeper", token=token)) is True
    # the box does not make an administrator
    assert _roles.is_admin(_asking("bookkeeper", box=True)) is False
    with pytest.raises(HTTPException):
        _roles.require_admin(_asking("bookkeeper", box=True))


def test_pay_is_shown_in_job_costs_tickets_and_the_audit_log(
    client, db_session, books  # noqa: F811
):
    plain, plain_word = _add_user(client)
    boxed, boxed_word = _add_user(client, allow_payroll=True)
    without, with_box = _signed_in(plain, plain_word), _signed_in(boxed, boxed_word)
    cost = f"/api/job-costs/{books['cost']['id']}"
    ticket = f"/api/field-tickets/{books['ticket']['id']}"
    log = ("/api/audit", {"table_name": "job_cost_lines", "limit": 500})

    # job costing: the rate, and whose hours they are
    labor = with_box.get(cost).json()["lines"][0]
    assert float(labor["rate"]) == float(RATE)
    assert labor["description"].startswith(f"{NAME}: ")
    assert labor["employee_id"] == books["emp"]["id"]
    hidden = without.get(cost).json()["lines"][0]
    assert hidden["rate"] is None and hidden["employee_id"] is None
    assert LAST not in without.get(cost).text

    # a field ticket: its cost side
    (line,) = with_box.get(ticket).json()["lines"]
    assert line["cost_rate"] == float(RATE)
    (line,) = without.get(ticket).json()["lines"]
    assert line["cost_rate"] is None and line["cost_amount"] is None

    # the audit log's snapshot of the labor line
    shown = with_box.get(log[0], params=log[1])
    assert shown.status_code == 200 and LAST in shown.text
    assert LAST not in without.get(log[0], params=log[1]).text

    # a job's transactions and the Profit & Loss detail, through the same
    # stamp on the request (labor_text)
    rows = with_box.get(f"/api/jobs/{books['job']['id']}/transactions")
    assert LAST in rows.text
    rows = without.get(f"/api/jobs/{books['job']['id']}/transactions")
    assert rows.status_code == 200 and LAST not in rows.text


def test_the_audit_logs_hr_rows_stay_an_administrators(people, seed_accounts):
    """The employee and pay run tables' own rows in the audit log were an
    administrator's before, a payroll token included, and still are: they
    take in bank accounts, portal sign-ins and onboarding."""
    people.boxed.post("/api/employees", json=EMPLOYEE)
    assert "employees" in people.admin.get("/api/audit/tables").json()
    assert "employees" not in people.boxed.get("/api/audit/tables").json()
    rows = people.boxed.get("/api/audit", params={"table_name": "employees"})
    assert rows.status_code == 200 and rows.json() == []


# ---- withdrawn, with no one signing in again --------------------------------


def test_ticking_and_clearing_the_box_reaches_a_sign_in_on_its_next_request(people):
    api, uid = people.plain, people.plain_row["id"]
    _refused_by_the_gate(api.get("/api/payroll"))
    r = people.admin.put(f"/api/users/{uid}", json={"allow_payroll": True})
    assert r.status_code == 200 and r.json()["allow_payroll"] is True
    # the same sign-in, on its next request
    assert api.get("/api/payroll").status_code == 200
    assert api.get("/api/auth/status").json()["user"]["can_run_payroll"] is True
    r = people.admin.put(f"/api/users/{uid}", json={"allow_payroll": False})
    assert r.status_code == 200 and r.json()["allow_payroll"] is False
    _refused_by_the_gate(api.get("/api/payroll"))
    status = api.get("/api/auth/status").json()
    assert status["authenticated"] is True
    assert status["user"]["can_run_payroll"] is False
    # still signed in, a Bookkeeper as before
    assert api.get("/api/invoices").status_code == 200


def test_a_role_changed_away_clears_the_box_for_good(people, db_session):
    api, uid = people.boxed, people.boxed_row["id"]
    assert api.get("/api/payroll").status_code == 200
    r = people.admin.put(f"/api/users/{uid}", json={"role": "accountant"})
    assert r.status_code == 200 and r.json()["allow_payroll"] is False
    # a role change ends the sign-in; nothing of payroll answers it
    assert api.get("/api/payroll").status_code == 401
    db_session.expire_all()
    assert db_session.get(User, uid).allow_payroll is False
    # back to Bookkeeper: the box does not come back with the role
    r = people.admin.put(f"/api/users/{uid}", json={"role": "bookkeeper"})
    assert r.status_code == 200 and r.json()["allow_payroll"] is False


def test_a_user_turned_off_is_signed_out(people):
    api, uid = people.boxed, people.boxed_row["id"]
    assert api.get("/api/payroll").status_code == 200
    r = people.admin.put(f"/api/users/{uid}", json={"is_active": False})
    assert r.status_code == 200, r.text
    assert api.get("/api/payroll").status_code == 401
    assert api.get("/api/auth/status").json()["authenticated"] is False


def test_the_gate_believes_the_row_not_the_cookie(people, db_session):
    """The session keeps a copy of the box; it is written from the row on
    every request and honored only then. The row changed by hand, with no
    session version bumped, is the answer on the next request."""
    api, uid = people.boxed, people.boxed_row["id"]
    assert api.get("/api/payroll").status_code == 200
    db_session.query(User).filter(User.id == uid).update({"allow_payroll": False})
    db_session.commit()
    _refused_by_the_gate(api.get("/api/payroll"))
    # a row that says the box on another role gives nothing
    db_session.query(User).filter(User.id == uid).update(
        {"allow_payroll": True, "role": "readonly"}
    )
    db_session.commit()
    _refused_by_the_gate(api.get("/api/payroll"))
    assert api.get("/api/auth/status").json()["user"]["can_run_payroll"] is False
    row = db_session.get(User, uid)
    db_session.refresh(row)
    assert row.runs_payroll is False


# ---- who may set it ---------------------------------------------------------


@pytest.mark.parametrize("role", ["accountant", "readonly", "admin"])
def test_the_box_is_a_bookkeepers_only(client, role):
    name, word = f"{role}-{secrets.token_hex(3)}", made_up.password()
    r = client.post(
        "/api/users",
        json={"username": name, "password": word, "role": role, "allow_payroll": True},
    )
    assert r.status_code == 400 and r.json()["detail"] == BOOKKEEPER_ONLY
    made, _word = _add_user(client, role=role)
    r = client.put(f"/api/users/{made['id']}", json={"allow_payroll": True})
    assert r.status_code == 400 and r.json()["detail"] == BOOKKEEPER_ONLY
    assert made["allow_payroll"] is False
    # clearing a box that is not there is no error
    r = client.put(f"/api/users/{made['id']}", json={"allow_payroll": False})
    assert r.status_code == 200 and r.json()["allow_payroll"] is False


def test_only_an_administrator_sets_it(people, client):
    uid, other = people.boxed_row["id"], people.plain_row["id"]
    # not the person themselves, and not another Bookkeeper, box or no box
    for api in (people.boxed, people.plain):
        for target in (uid, other):
            _refused_by_the_gate(
                api.put(f"/api/users/{target}", json={"allow_payroll": True})
            )
    # not an API token, a payroll one included, so not the AI assistant
    r = client.post(
        "/api/tokens",
        json={"label": "agent-2010", "role": "bookkeeper", "allow_payroll": True},
    )
    assert r.status_code == 201, r.text
    program = TestClient(app)
    program.headers["Authorization"] = f"Bearer {r.json()['token']}"
    r = program.put(f"/api/users/{other}", json={"allow_payroll": True})
    assert r.status_code == 403
    assert r.json()["detail"] == "API tokens cannot manage users or tokens"
    rows = {u["id"]: u for u in client.get("/api/users").json()}
    assert rows[other]["allow_payroll"] is False


def test_an_administrator_does_not_hand_it_to_themselves(client, db_session):
    first, first_word = _add_user(client, role=ROLE_ADMIN)
    _add_user(client, role=ROLE_ADMIN)  # so the first may step down
    me = _signed_in(first, first_word)
    r = me.put(
        f"/api/users/{first['id']}", json={"role": "bookkeeper", "allow_payroll": True}
    )
    assert r.status_code == 403 and r.json()["detail"] == NOT_YOUR_OWN
    # nothing of the request was kept
    db_session.expire_all()
    row = db_session.get(User, first["id"])
    assert row.role == ROLE_ADMIN and row.allow_payroll is False


def test_the_change_is_in_the_audit_log(people, db_session):
    uid = people.plain_row["id"]
    acting = people.admin.get("/api/auth/status").json()

    def last():
        return (
            db_session.query(AuditLog)
            .filter(AuditLog.table_name == "users", AuditLog.record_id == uid)
            .order_by(AuditLog.id.desc())
            .first()
        )

    people.admin.put(f"/api/users/{uid}", json={"allow_payroll": True})
    row = last()
    assert row.action == "UPDATE" and "allow_payroll" in row.changed_fields
    assert row.old_values["allow_payroll"] is False
    assert row.new_values["allow_payroll"] is True
    # who did it: the administrator signed in, not the person it was given to
    assert row.username and row.username != people.plain_row["username"]
    if acting.get("user"):
        assert row.username == acting["user"]["username"]
    people.admin.put(f"/api/users/{uid}", json={"allow_payroll": False})
    db_session.expire_all()
    row = last()
    assert row.old_values["allow_payroll"] is True
    assert row.new_values["allow_payroll"] is False
    # and the administrator reads it there
    listed = people.admin.get(
        "/api/audit", params={"table_name": "users", "record_id": uid}
    ).json()
    assert any("allow_payroll" in (r.get("changed_fields") or []) for r in listed)


def test_a_sign_in_with_no_user_row_is_unchanged(client):
    """A company with one password and no user list: the operator's own
    sign-in, an administrator's, with no box to read."""
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is True
    assert client.get("/api/payroll").status_code == 200


def test_single_sign_on_clears_the_box_when_the_role_moves(db_session):
    from app.services import oidc_users

    user = User(
        username="sso-" + secrets.token_hex(3),
        display_name="Sso",
        password_hash=auth_service.hash_password(made_up.password()),
        role=ROLE_BOOKKEEPER,
        is_active=True,
        allow_payroll=True,
    )
    db_session.add(user)
    db_session.commit()
    assert user.runs_payroll is True
    oidc_users.synchronize(db_session, user, ROLE_BOOKKEEPER)
    assert user.allow_payroll is True
    oidc_users.synchronize(db_session, user, "accountant")
    assert user.allow_payroll is False and user.runs_payroll is False
    oidc_users.synchronize(db_session, user, ROLE_BOOKKEEPER)
    assert user.allow_payroll is False
    db_session.rollback()


# ---- the migration ----------------------------------------------------------


def test_the_migration_adds_the_column_off_and_takes_it_away(tmp_path):
    """b2010a5e7c31 on a SQLite file at the revision before: a user that
    exists starts without the box, and going back leaves the table as it
    was."""
    import sqlalchemy as sa
    from alembic import command

    from tests.test_migration_api_token_pack import _cfg

    before, revision = "f1969d0e7a3b", "b2010a5e7c31"
    url = f"sqlite:///{tmp_path / 'books.db'}"
    engine = sa.create_engine(url)

    def has():
        names = {c["name"] for c in sa.inspect(engine).get_columns("users")}
        return "allow_payroll" in names

    try:
        command.upgrade(_cfg(url), before)
        # the first migration makes the tables from the models as they are
        # now, so the column may be there already
        if has():
            command.stamp(_cfg(url), revision)
            command.downgrade(_cfg(url), before)
        assert not has()
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO users (username, display_name, password_hash, "
                    "role, is_active, created_at) VALUES ('old', 'Old', 'x', "
                    "'bookkeeper', :on, '2026-01-01')"
                ),
                {"on": True},
            )
        command.upgrade(_cfg(url), revision)
        assert has()
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text("SELECT username, allow_payroll FROM users")
            ).fetchall()
            assert [(name, bool(box)) for name, box in rows] == [("old", False)]
        # over what is already there: nothing to do
        command.stamp(_cfg(url), before)
        command.upgrade(_cfg(url), revision)
        command.downgrade(_cfg(url), before)
        assert not has()
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT username FROM users")).fetchall() == [
                ("old",)
            ]
    finally:
        engine.dispose()
