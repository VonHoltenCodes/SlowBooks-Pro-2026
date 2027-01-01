"""#1966: the Hours box of an hourly employee on a new pay run always
started at 80, so a company whose hours differ every pay retyped it for
each employee. Settings → Payroll and checks → Pay Runs has "Hours on a new
pay run": never set, 80 as before; a number, the box starts at it; saved
empty, the box starts empty and the hours are typed. An administrator's, as
the other settings are. What the box starts at is tested in
tests/js/pay_run_default_hours_1966.test.cjs."""

import secrets
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.settings import DEFAULT_SETTINGS, Settings
from app.models.users import ROLE_ACCOUNTANT, ROLE_BOOKKEEPER, ROLE_READONLY
from app.services import company_template
from tests import made_up
from tests.test_rbac_users import _mk_user

KEY = "pay_run_default_hours"
ROOT = Path(__file__).resolve().parent.parent


def _put(client, value):
    return client.put("/api/settings", json={KEY: value})


def _read(client):
    return client.get("/api/settings").json()[KEY]


def test_never_set_it_reads_80_and_nothing_is_stored(client, db_session):
    assert DEFAULT_SETTINGS[KEY] == "80"
    assert _read(client) == "80"
    assert db_session.query(Settings).filter(Settings.key == KEY).count() == 0


@pytest.mark.parametrize(
    "typed, kept",
    [
        ("40", "40"),
        ("86.67", "86.67"),
        ("173.3", "173.3"),
        ("80.00", "80"),
        ("0", "0"),
        ("0.00", "0"),
        ("744", "744"),
        (72, "72"),
        (" 37.5 ", "37.5"),
    ],
)
def test_a_number_of_hours_is_saved_and_read_back(client, typed, kept):
    assert _put(client, typed).status_code == 200
    assert _read(client) == kept


def test_saved_empty_it_stays_empty_and_is_not_80_again(client, db_session):
    assert _put(client, "40").status_code == 200
    assert _put(client, "").status_code == 200
    assert _read(client) == ""
    row = db_session.query(Settings).filter(Settings.key == KEY).one()
    assert row.value == ""


@pytest.mark.parametrize(
    "bad", ["-1", "744.01", "745", "eighty", "80.125", "1e2x", "NaN", "Infinity"]
)
def test_anything_else_is_refused_in_words_and_nothing_is_saved(client, bad):
    assert _put(client, "40").status_code == 200
    r = _put(client, bad)
    assert r.status_code in (400, 422), r.text
    assert "Hours on a new pay run" in r.text
    assert _read(client) == "40"


def test_a_refused_value_saves_none_of_the_other_fields(client):
    before = client.get("/api/settings").json()["company_phone"]
    r = client.put("/api/settings", json={KEY: "900", "company_phone": "555-0100"})
    assert r.status_code in (400, 422), r.text
    assert client.get("/api/settings").json()["company_phone"] == before


def _signed_in(db_session, role):
    password = made_up.password() + made_up.password()
    name = f"u-{role}-{secrets.token_hex(3)}"
    _mk_user(db_session, name, password, role)
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return c


@pytest.mark.parametrize("role", [ROLE_BOOKKEEPER, ROLE_ACCOUNTANT, ROLE_READONLY])
def test_only_an_administrator_changes_it(client, db_session, role):
    assert _put(client, "40").status_code == 200
    other = _signed_in(db_session, role)
    assert _put(other, "20").status_code == 403
    assert _read(client) == "40"
    # the pay run form reads it, whoever is signed in
    assert other.get("/api/settings").json()[KEY] == "40"


def test_a_company_started_from_another_keeps_the_preference():
    assert KEY in company_template.COPIED_SETTINGS
    assert KEY not in company_template.NEVER_COPIED_SETTINGS


def test_an_empty_hours_box_is_refused_by_name_not_paid_80(client, seed_accounts):
    """The form sends 0 hours for an empty box; the run names the employee
    and is not made."""
    r = client.post(
        "/api/employees",
        json={
            "first_name": "Hourly",
            "last_name": "Worker",
            "pay_type": "hourly",
            "pay_rate": 20,
            "pay_frequency": "biweekly",
            "filing_status": "single",
        },
    )
    assert r.status_code == 201, r.text
    r = client.post(
        "/api/payroll",
        json={
            "period_start": "2026-03-01",
            "period_end": "2026-03-14",
            "pay_date": "2026-03-20",
            "stubs": [{"employee_id": r.json()["id"], "hours": 0}],
        },
    )
    assert r.status_code in (400, 422), r.text
    assert "Hourly Worker would be paid $0.00. Enter hours" in r.text
    assert client.get("/api/payroll").json() == []


def test_the_settings_page_has_the_box_beside_the_payroll_settings():
    js = (ROOT / "app/static/js/settings.js").read_text(encoding="utf-8")
    section = js[js.index('id="settings-pay-runs"') :]
    section = section[: section.index('aria-labelledby="settings-h-direct-deposit"')]
    assert 'data-group="payroll" data-feature="payroll"' in section
    assert f'name="{KEY}"' in section and 'min="0" max="744" step="any"' in section
    assert 'aria-describedby="settings-pay-run-hours-help"' in section
    payroll = (ROOT / "app/static/js/payroll.js").read_text(encoding="utf-8")
    assert "?'80':'0'" not in payroll
