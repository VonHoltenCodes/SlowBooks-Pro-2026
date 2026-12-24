"""An API token's "Can read tax forms" permission (#1755).

A program that only fills in tax forms had to be given "Can run payroll",
which also creates and voids pay runs and edits employees. This one reads the
forms' figures and nothing else, on a token of any role, and is off until an
administrator ticks it.
"""

import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import _is_token_tax_form_route, app
from app.models.api_tokens import ApiToken

ROLES = ("readonly", "accountant", "bookkeeper")
EMPLOYEE = {
    "first_name": "Jordan",
    "last_name": "Example",
    "pay_type": "salary",
    "pay_rate": 48000,
    "work_state": "TX",
    "ssn_last_four": "4821",
}
FORMS = (
    "/api/tax-forms/941?year=2026&quarter=1",
    "/api/tax-forms/940?year=2026",
    "/api/tax-forms/w2?year=2026",
    "/api/tax-forms/sui?year=2026&quarter=1",
    "/api/tax-forms/liability?year=2026&quarter=1",
    "/api/tax-forms/1099?year=2026",
    "/api/payroll/local-tax/report?year=2026&quarter=1",
    "/api/payroll/local-tax/report/csv?year=2026&quarter=1",
)


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def _mint(client, label, role="readonly", **extra):
    r = client.post("/api/tokens", json={"label": label, "role": role, **extra})
    assert r.status_code == 201, r.text
    return r.json()


def _bearer(secret):
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {secret}"
    return c


@pytest.fixture
def paid(client):
    """An employee with one processed pay run in Q1 2026."""
    r = client.post("/api/employees", json=EMPLOYEE)
    assert r.status_code == 201, r.text
    run = client.post(
        "/api/payroll",
        json={
            "period_start": "2026-03-01",
            "period_end": "2026-03-31",
            "pay_date": "2026-03-31",
            "stubs": [{"employee_id": r.json()["id"], "gross_override": 4000}],
        },
    )
    assert run.status_code == 201, run.text
    assert client.post(f"/api/payroll/{run.json()['id']}/process").status_code == 200
    return {"employee": r.json()["id"], "run": run.json()["id"]}


@pytest.mark.parametrize("role", ROLES)
def test_a_token_of_any_role_reads_the_forms_once_it_is_ticked(client, paid, role):
    plain = _bearer(_mint(client, f"plain-{role}", role)["token"])
    made = _mint(client, f"forms-{role}", role, allow_tax_forms=True)
    assert made["allow_tax_forms"] is True
    assert made["allow_payroll"] is False and made["allow_backups"] is False
    forms = _bearer(made["token"])
    for url in FORMS:
        assert plain.get(url).status_code == 403, url
        r = forms.get(url)
        assert r.status_code == 200, (url, r.text)
        assert r.content == client.get(url).content, url  # an administrator's
    assert forms.get(FORMS[0]).json()["num_employees"] == 1
    year = forms.get("/api/tax-forms/w2?year=2026").json()
    assert len(year["w2"]) == 1 and year["w3"]  # the W-3 comes with the W-2s


def test_it_prints_the_forms(client, paid, monkeypatch):
    from app.services.tax_forms import form_941

    monkeypatch.setattr(form_941, "render_pdf", lambda html, **kw: html.encode())
    forms = _bearer(_mint(client, "forms", allow_tax_forms=True)["token"])
    r = forms.get("/api/tax-forms/941/pdf?year=2026&quarter=1")
    assert r.status_code == 200 and "FORM 941" in r.text


@pytest.mark.parametrize("role", ROLES)
def test_it_opens_nothing_else(client, paid, role):
    api = _bearer(_mint(client, "forms", role, allow_tax_forms=True)["token"])
    emp, run = paid["employee"], paid["run"]
    refused = [
        "/api/payroll",
        f"/api/payroll/{run}",
        "/api/payroll/local-tax/jurisdictions",
        "/api/payroll/local-tax/registers",
        "/api/payroll/local-tax/report/pdf?year=2026&quarter=1",
        "/api/payroll/forms/941/2026/1/pdf",
        "/api/payroll/forms/w3/2026/pdf",
        "/api/document-audits",
        "/api/benefits/enrollments",
        "/api/deductions",
        "/api/union/locals",
        "/api/onboarding/tasks",
        f"/api/employees/{emp}/ytd",
        f"/api/employees/{emp}/ssn",
        f"/api/employees/{emp}/bank-accounts",
        f"/api/employees/{emp}/portal-token",
        "/api/tokens",
        "/api/backups/download/any.db",
    ]
    assert [u for u in refused if api.get(u).status_code != 403] == []
    writes = [
        api.post(f"/api/payroll/{run}/void"),
        api.post("/api/payroll", json={}),
        api.post("/api/payroll/forms/941/2026/1"),
        api.post("/api/payroll/local-tax/report/bill", json={}),
        api.post("/api/employees", json=EMPLOYEE),
        api.put(f"/api/employees/{emp}", json={"pay_rate": 1}),
    ]
    assert [w.status_code for w in writes] == [403] * len(writes)
    # the employee directory stays as redacted as the role has it
    listed = api.get("/api/employees")
    if role == "accountant":
        assert listed.status_code == 403
    else:
        assert float(listed.json()[0]["pay_rate"]) == 0


def test_full_social_security_numbers_stay_refused(client, paid):
    api = _bearer(_mint(client, "forms", allow_tax_forms=True)["token"])
    url = "/api/payroll/local-tax/report/csv?year=2026&quarter=1&full_ssn=true"
    assert api.get(url).status_code == 403


def test_the_gate_grants_a_get_and_no_other_method():
    for path in (
        "/api/tax-forms",
        "/api/tax-forms/w2/1/pdf",
        "/api/payroll/local-tax/report",
        "/api/payroll/local-tax/report/csv",
    ):
        assert _is_token_tax_form_route("GET", path), path
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            assert not _is_token_tax_form_route(method, path), (method, path)
    for path in (
        "/api/tax-forms-export",
        "/api/payroll/local-tax",
        "/api/payroll/local-tax/report/bill",
        "/api/payroll/local-tax/reports",
    ):
        assert not _is_token_tax_form_route("GET", path), path


def test_it_is_off_unless_ticked_and_can_be_cleared(client, db_session):
    made = _mint(client, "reader")
    assert made["allow_tax_forms"] is False
    api = _bearer(made["token"])
    assert api.get(FORMS[0]).status_code == 403
    url = f"/api/tokens/{made['id']}"
    assert client.put(url, json={"allow_tax_forms": True}).json()["allow_tax_forms"]
    assert api.get(FORMS[0]).status_code == 200
    # another change leaves it as it is
    assert client.put(url, json={"label": "reader-2"}).json()["allow_tax_forms"]
    r = client.put(url, json={"allow_tax_forms": False})
    assert r.json()["allow_tax_forms"] is False
    assert api.get(FORMS[0]).status_code == 403
    db_session.expire_all()
    assert db_session.get(ApiToken, made["id"]).allow_tax_forms is False


def test_a_revoked_token_reads_nothing(client):
    made = _mint(client, "gone", allow_tax_forms=True)
    client.put(f"/api/tokens/{made['id']}", json={"is_active": False})
    assert _bearer(made["token"]).get(FORMS[0]).status_code == 401


def test_the_migration_starts_every_token_without_it(tmp_path):
    from alembic import command
    from alembic.config import Config

    root = Path(__file__).resolve().parents[1]
    cfg = Config(str(root / "alembic.ini"))
    cfg.set_main_option("script_location", str(root / "migrations"))
    db = tmp_path / "tokens.db"
    cfg.attributes["database_url"] = "sqlite:///" + db.as_posix()

    def columns():
        with sqlite3.connect(db) as conn:
            return {r[1] for r in conn.execute("PRAGMA table_info(api_tokens)")}

    command.upgrade(cfg, "b83e5d2c1729")
    # a book from before it; create_all may have made the column already
    if "allow_tax_forms" in columns():
        command.stamp(cfg, "d94b7c2e1755")
        command.downgrade(cfg, "b83e5d2c1729")
    assert "allow_tax_forms" not in columns()
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO api_tokens (label, token_hash, token_hint, role, is_active,"
            " created_by, created_at) VALUES ('old', 'h', 'sbp_old', 'readonly', 1,"
            " 'pat', '2026-01-01')"
        )
    command.upgrade(cfg, "d94b7c2e1755")
    with sqlite3.connect(db) as conn:
        assert conn.execute("SELECT allow_tax_forms FROM api_tokens").fetchall() == [
            (0,)
        ]
    command.downgrade(cfg, "b83e5d2c1729")
    assert "allow_tax_forms" not in columns()
