"""An employee's full Social Security number (#1654, piece 3 of union payroll).

Fund offices identify a member by the full number, so the employee record can
hold it: encrypted with the payroll key the way a direct-deposit account
number is, shown as the last four everywhere, read in full only through one
audited route (an administrator signed in) and one audited server function
for documents, never answered to an API token, never in an audit snapshot or
a log line, and never to the accountant's copy.

No number here belongs to anyone: each is built from parts in the issued
ranges by `_number()`, and the passwords are made per run.
"""

import json
import logging
import random
import secrets
import sqlite3
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.payroll import Employee
from app.models.users import ROLE_ACCOUNTANT, ROLE_BOOKKEEPER, ROLE_READONLY
from app.services import employee_ssn
from tests.test_api_token_payroll_grant_755 import _bearer, _mint
from tests.test_payroll import _create_employee
from tests.test_rbac_users import _mk_user

ROOT = Path(__file__).resolve().parents[1]
_RNG = random.Random(1654)


def _number() -> tuple[str, str]:
    """(nine digits, 123-45-6789 form) in the issued ranges: area 001-899
    but not 666, group 01-99, serial 0001-9999."""
    area = _RNG.choice([a for a in range(1, 900) if a != 666])
    group = _RNG.randint(1, 99)
    serial = _RNG.randint(1, 9999)
    digits = f"{area:03d}{group:02d}{serial:04d}"
    return digits, f"{digits[:3]}-{digits[3:5]}-{digits[5:]}"


def _with_parts(area: str, group: str, serial: str) -> str:
    return f"{area}-{group}-{serial}"


def _signed_in(db_session, role):
    password = secrets.token_urlsafe(18)
    name = f"u-{role}-{secrets.token_hex(3)}"
    _mk_user(db_session, name, password, role)
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return c


def _raw_column(db_session, emp_id):
    from sqlalchemy import text

    return db_session.execute(
        text("SELECT ssn_enc, ssn_last_four FROM employees WHERE id = :i"),
        {"i": emp_id},
    ).one()


def _never_holds(text_or_obj, digits, formatted):
    blob = text_or_obj if isinstance(text_or_obj, str) else json.dumps(text_or_obj)
    assert digits not in blob and formatted not in blob


# ---------------------------------------------------------------------------
# Encryption at rest, and the last four kept in step
# ---------------------------------------------------------------------------


def test_saved_encrypted_with_the_last_four_in_step(client, db_session):
    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    assert emp["ssn_last_four"] == digits[-4:]
    assert emp["has_full_ssn"] is True
    assert "ssn" not in emp and "ssn_enc" not in emp
    stored, last = _raw_column(db_session, emp["id"])
    assert stored.startswith("v1:")
    assert digits not in stored and formatted not in stored
    assert last == digits[-4:]
    from app.services.encryption import decrypt

    assert decrypt(stored) == digits


def test_dashes_are_optional_and_the_same_number_again_changes_nothing(
    client, db_session
):
    digits, formatted = _number()
    emp = _create_employee(client, ssn=digits)
    before, _ = _raw_column(db_session, emp["id"])
    r = client.put(f"/api/employees/{emp['id']}", json={"ssn": formatted})
    assert r.status_code == 200, r.text
    after, _ = _raw_column(db_session, emp["id"])
    assert after == before


def test_a_record_with_only_the_last_four_works_as_before(client, db_session):
    emp = _create_employee(client, ssn_last_four="0042")
    assert emp["ssn_last_four"] == "0042" and emp["has_full_ssn"] is False
    assert _raw_column(db_session, emp["id"])[0] is None
    r = client.put(f"/api/employees/{emp['id']}", json={"ssn_last_four": "0043"})
    assert r.status_code == 200 and r.json()["ssn_last_four"] == "0043"
    r = client.post(f"/api/employees/{emp['id']}/ssn", json={"purpose": "view"})
    assert r.status_code == 200
    assert r.json()["ssn"] is None and "last four" in r.json()["note"]


def test_the_last_four_cannot_drift_from_the_full_number(client, db_session):
    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    eid = emp["id"]
    other = "0000" if digits[-4:] != "0000" else "1111"
    # a different last four beside the full number
    r = client.put(
        f"/api/employees/{eid}", json={"ssn": formatted, "ssn_last_four": other}
    )
    assert r.status_code == 400 and "don't match" in r.json()["detail"]
    # a new last four alone, with a full number on file
    r = client.put(f"/api/employees/{eid}", json={"ssn_last_four": other})
    assert r.status_code == 400 and "full Social Security number on file" in (
        r.json()["detail"]
    )
    # the same last four is no change and is fine
    r = client.put(f"/api/employees/{eid}", json={"ssn_last_four": digits[-4:]})
    assert r.status_code == 200
    # four digits that replace the full number: the form sends both
    r = client.put(f"/api/employees/{eid}", json={"ssn": "", "ssn_last_four": other})
    assert r.status_code == 200, r.text
    assert r.json()["ssn_last_four"] == other and r.json()["has_full_ssn"] is False
    assert _raw_column(db_session, eid)[0] is None


def test_clearing_keeps_the_last_four_unless_they_are_cleared_too(client, db_session):
    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    r = client.put(f"/api/employees/{emp['id']}", json={"ssn": None})
    assert r.status_code == 200
    assert (
        r.json()["has_full_ssn"] is False and r.json()["ssn_last_four"] == digits[-4:]
    )
    emp2 = _create_employee(client, ssn=formatted)
    r = client.put(
        f"/api/employees/{emp2['id']}", json={"ssn": "", "ssn_last_four": ""}
    )
    assert r.status_code == 200
    assert r.json()["has_full_ssn"] is False and r.json()["ssn_last_four"] is None


# ---------------------------------------------------------------------------
# Validation
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "value",
    [
        "12345678",
        "1234567890",
        "12-345-6789",
        "abc-de-fghi",
        "123 45 6789",
    ],
)
def test_a_value_that_is_not_nine_digits_is_refused_in_words(client, value):
    r = client.post(
        "/api/employees", json={"first_name": "Hana", "last_name": "Lee", "ssn": value}
    )
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == employee_ssn.INVALID_MESSAGE
    assert value not in r.text


@pytest.mark.parametrize(
    "parts",
    [
        ("000", "12", "3456"),
        ("666", "12", "3456"),
        ("900", "12", "3456"),
        ("987", "65", "4321"),
        ("999", "12", "3456"),
        ("123", "00", "4567"),
        ("123", "45", "0000"),
    ],
)
def test_numbers_never_issued_are_refused(client, parts):
    value = _with_parts(*parts)
    r = client.post(
        "/api/employees", json={"first_name": "Hana", "last_name": "Lee", "ssn": value}
    )
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == employee_ssn.NEVER_ISSUED_MESSAGE
    assert value not in r.text and value.replace("-", "") not in r.text


def test_a_number_sent_as_a_number_is_refused_without_repeating_it(client):
    digits, _ = _number()
    r = client.post(
        "/api/employees",
        json={"first_name": "Hana", "last_name": "Lee", "ssn": int(digits)},
    )
    assert r.status_code == 400 and digits not in r.text


def test_a_422_never_repeats_the_number(client):
    digits, formatted = _number()
    # first_name missing: the error echoes the whole body
    r = client.post("/api/employees", json={"last_name": "Lee", "ssn": formatted})
    assert r.status_code == 422
    _never_holds(r.text, digits, formatted)
    # an unknown field named ssn on another form
    r = client.post("/api/customers", json={"name": "Acme", "ssn": formatted})
    assert r.status_code == 422
    _never_holds(r.text, digits, formatted)


def test_the_normalizer_takes_the_edges_of_the_issued_ranges():
    for value in (
        _with_parts("001", "01", "0001"),
        _with_parts("665", "99", "9999"),
        _with_parts("667", "01", "0001"),
        _with_parts("899", "99", "9999"),
    ):
        assert employee_ssn.normalize(value) == value.replace("-", "")


# ---------------------------------------------------------------------------
# Who may write and who may read it
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("role", [ROLE_BOOKKEEPER, ROLE_READONLY, ROLE_ACCOUNTANT])
def test_other_roles_neither_write_nor_read_it(client, db_session, role):
    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    other = _signed_in(db_session, role)
    r = other.post(f"/api/employees/{emp['id']}/ssn", json={"purpose": "view"})
    assert r.status_code == 403
    _never_holds(r.text, digits, formatted)
    r = other.put(f"/api/employees/{emp['id']}", json={"ssn": _number()[1]})
    assert r.status_code == 403
    r = other.get(f"/api/employees/{emp['id']}")
    if r.status_code == 200:  # the directory entry: no last four, no flag
        assert r.json()["ssn_last_four"] is None and r.json()["has_full_ssn"] is False
        _never_holds(r.text, digits, formatted)
    rows = other.get("/api/employees")
    if rows.status_code == 200:
        _never_holds(rows.text, digits, formatted)
        assert all(not e["has_full_ssn"] for e in rows.json())


def test_api_tokens_never_read_or_write_it(client, db_session):
    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    eid = emp["id"]
    plain = _bearer(_mint(client, "agent-books")["token"])
    payroll = _bearer(_mint(client, "agent-payroll", allow_payroll=True)["token"])
    for api in (plain, payroll):
        for purpose in ("view", "print", "export"):
            r = api.post(f"/api/employees/{eid}/ssn", json={"purpose": purpose})
            assert r.status_code == 403, r.text
            _never_holds(r.text, digits, formatted)
    # the payroll grant reads and edits the record, never the full number
    got = payroll.get(f"/api/employees/{eid}")
    assert got.status_code == 200
    assert got.json()["ssn_last_four"] == digits[-4:]
    assert got.json()["has_full_ssn"] is True
    _never_holds(got.text, digits, formatted)
    r = payroll.put(f"/api/employees/{eid}", json={"ssn": _number()[1]})
    assert r.status_code == 403 and "API token" in r.json()["detail"]
    r = payroll.put(f"/api/employees/{eid}", json={"ssn": ""})
    assert r.status_code == 403
    r = payroll.post(
        "/api/employees",
        json={"first_name": "Ana", "last_name": "Ruiz", "ssn": _number()[1]},
    )
    assert r.status_code == 403
    r = payroll.put(f"/api/employees/{eid}", json={"pay_rate": 30})
    assert r.status_code == 200, r.text
    assert _raw_column(db_session, eid)[0] is not None
    # no reveal row was written for any refused call
    db_session.expire_all()
    assert (
        db_session.query(AuditLog)
        .filter(AuditLog.action == employee_ssn.AUDIT_ACTION)
        .count()
        == 0
    )


def test_the_route_is_under_the_hr_gate():
    from app.main import _is_hr_sensitive, _is_token_payroll_route

    assert _is_hr_sensitive("/api/employees/7/ssn")
    assert not _is_token_payroll_route("POST", "/api/employees/7/ssn")


def test_a_portal_sign_in_sees_its_own_last_four_and_nothing_more(client, db_session):
    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    token = client.post(f"/api/employees/{emp['id']}/portal-token").json()[
        "portal_token"
    ]
    portal = TestClient(app)
    assert portal.get(f"/portal/{token}").status_code == 200
    for path in ("/portal/", "/portal/paystubs", "/portal/profile", "/portal/bank"):
        r = portal.get(path, follow_redirects=False)
        assert r.status_code == 200, path
        _never_holds(r.text, digits, formatted)
        stored = _raw_column(db_session, emp["id"])[0]
        assert stored not in r.text
    # the portal cookie is not a sign-in to the API
    r = portal.post(f"/api/employees/{emp['id']}/ssn", json={"purpose": "view"})
    assert r.status_code in (401, 403)
    _never_holds(r.text, digits, formatted)


# ---------------------------------------------------------------------------
# The audit trail: every read named, no number in any row
# ---------------------------------------------------------------------------


def _all_audit_text(db_session) -> str:
    db_session.expire_all()
    return json.dumps(
        [
            [r.table_name, r.action, r.old_values, r.new_values, r.changed_fields]
            for r in db_session.query(AuditLog).all()
        ],
        default=str,
    )


def test_each_read_writes_an_audit_row_and_no_row_holds_the_number(client, db_session):
    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    eid = emp["id"]
    for purpose in ("view", "print", "export"):
        r = client.post(f"/api/employees/{eid}/ssn", json={"purpose": purpose})
        assert r.status_code == 200, r.text
        assert r.json()["ssn"] == formatted
    db_session.expire_all()
    rows = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == employee_ssn.AUDIT_ACTION)
        .order_by(AuditLog.id)
        .all()
    )
    assert [r.new_values["purpose"] for r in rows] == ["view", "print", "export"]
    for row in rows:
        assert row.table_name == "employees" and row.record_id == eid
        assert row.username  # who
        assert row.new_values["field"] == "Social Security number"
    # change it, then clear it: each is an UPDATE that names the column only
    assert (
        client.put(f"/api/employees/{eid}", json={"ssn": _number()[1]}).status_code
        == 200
    )
    assert client.put(f"/api/employees/{eid}", json={"ssn": ""}).status_code == 200
    db_session.expire_all()
    updates = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.table_name == "employees",
            AuditLog.record_id == eid,
            AuditLog.action == "UPDATE",
        )
        .all()
    )
    touched = [u for u in updates if "ssn_enc" in (u.changed_fields or [])]
    assert len(touched) == 2
    for u in touched:
        assert u.old_values["ssn_enc"] in ("***", None)
        assert u.new_values["ssn_enc"] in ("***", None)
    text = _all_audit_text(db_session)
    _never_holds(text, digits, formatted)
    assert "v1:" not in text  # no ciphertext either
    # what the audit page answers
    page = client.get("/api/audit?table_name=employees")
    assert page.status_code == 200
    _never_holds(page.text, digits, formatted)


def test_the_activity_says_the_number_changed_and_nothing_more():
    from app.services.activity import _FIELD_WORDS, _PRIVATE_FIELDS

    assert _FIELD_WORDS["ssn_enc"] == "Social Security number"
    assert "ssn_enc" in _PRIVATE_FIELDS


def test_full_ssn_for_document_is_the_audited_door(client, db_session):
    digits, formatted = _number()
    emp_row = _create_employee(client, ssn=formatted)
    emp = db_session.get(Employee, emp_row["id"])
    got = employee_ssn.full_ssn_for_document(db_session, emp, "print", "payroll-clerk")
    db_session.commit()
    assert got == formatted
    row = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == employee_ssn.AUDIT_ACTION)
        .one()
    )
    assert row.username == "payroll-clerk" and row.record_id == emp.id
    # the row says whose number it was by name: the Audit Log otherwise
    # shows the employee as a record number
    assert row.new_values == {
        "field": "Social Security number",
        "purpose": "print",
        "employee": f"{emp.first_name} {emp.last_name}",
    }
    assert emp.first_name and emp.last_name
    with pytest.raises(ValueError):
        employee_ssn.full_ssn_for_document(db_session, emp, "curious", "x")
    # only the last four on file: nothing read, no row
    emp.ssn_enc = None
    db_session.commit()
    assert employee_ssn.full_ssn_for_document(db_session, emp, "view", "x") is None
    db_session.commit()
    assert (
        db_session.query(AuditLog)
        .filter(AuditLog.action == employee_ssn.AUDIT_ACTION)
        .count()
        == 1
    )


def test_a_purpose_outside_the_three_is_refused(client):
    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    r = client.post(f"/api/employees/{emp['id']}/ssn", json={"purpose": "curious"})
    assert r.status_code == 422
    _never_holds(r.text, digits, formatted)


# ---------------------------------------------------------------------------
# Keys: a changed key, rotation
# ---------------------------------------------------------------------------


def test_a_number_saved_under_another_key_says_so_and_can_be_entered_again(
    client, db_session, monkeypatch
):
    from app.services import encryption

    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    other = encryption._derive_fernet(secrets.token_urlsafe(24))
    monkeypatch.setattr(encryption, "_fernets", [other])
    r = client.post(f"/api/employees/{emp['id']}/ssn", json={"purpose": "view"})
    assert r.status_code == 409 and "payroll key" in r.json()["detail"]
    _never_holds(r.text, digits, formatted)
    got = client.get(f"/api/employees/{emp['id']}").json()
    assert got["has_full_ssn"] is True and got["ssn_last_four"] == digits[-4:]
    # entered again, it is saved under the key in use and reads back
    r = client.put(f"/api/employees/{emp['id']}", json={"ssn": formatted})
    assert r.status_code == 200
    r = client.post(f"/api/employees/{emp['id']}/ssn", json={"purpose": "view"})
    assert r.status_code == 200 and r.json()["ssn"] == formatted


def test_rewrap_moves_the_number_to_the_new_key(client, db_session, monkeypatch):
    from app.services import encryption

    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    old_key = encryption._fernets[0]
    new_key = encryption._derive_fernet(secrets.token_urlsafe(24))
    monkeypatch.setattr(encryption, "_fernets", [new_key, old_key])
    summary = encryption.rewrap_all(db_session)
    assert summary["failed"] == 0 and summary["rewrapped"] >= 1
    db_session.expire_all()
    monkeypatch.setattr(encryption, "_fernets", [new_key])
    stored = db_session.get(Employee, emp["id"]).ssn_enc
    assert encryption.decrypt(stored) == digits


# ---------------------------------------------------------------------------
# Never in a log
# ---------------------------------------------------------------------------


def test_no_log_record_holds_the_number(client, db_session, caplog, monkeypatch):
    from app.services import encryption

    digits, formatted = _number()
    with caplog.at_level(logging.DEBUG):
        emp = _create_employee(client, ssn=formatted)
        client.put(f"/api/employees/{emp['id']}", json={"ssn": digits})
        client.post(f"/api/employees/{emp['id']}/ssn", json={"purpose": "export"})
        client.post("/api/employees", json={"last_name": "x", "ssn": formatted})
        client.post(
            "/api/employees",
            json={
                "first_name": "a",
                "last_name": "b",
                "ssn": _with_parts("666", "12", "3456"),
            },
        )
        monkeypatch.setattr(
            encryption,
            "_fernets",
            [encryption._derive_fernet(secrets.token_urlsafe(24))],
        )
        client.post(f"/api/employees/{emp['id']}/ssn", json={"purpose": "view"})
    logged = "\n".join(r.getMessage() for r in caplog.records) + caplog.text
    _never_holds(logged, digits, formatted)
    assert "666-12-3456" not in logged


# ---------------------------------------------------------------------------
# The AI assistant and every employee answer
# ---------------------------------------------------------------------------

_SECRET_FIELDS = {"ssn", "ssn_enc"}


def test_no_response_schema_carries_the_number():
    """Every pydantic model under app/schemas: the full number is a field of
    the two request bodies only, and no model has the ciphertext column."""
    import importlib
    import pkgutil

    import app.schemas as schemas
    from pydantic import BaseModel

    carriers = set()
    for mod in pkgutil.iter_modules(schemas.__path__):
        module = importlib.import_module(f"app.schemas.{mod.name}")
        for obj in vars(module).values():
            if (
                isinstance(obj, type)
                and issubclass(obj, BaseModel)
                and obj.__module__ == module.__name__
            ):
                hits = _SECRET_FIELDS & set(obj.model_fields)
                if hits:
                    carriers.add((obj.__name__, *sorted(hits)))
    assert carriers == {("EmployeeCreate", "ssn"), ("EmployeeUpdate", "ssn")}


def test_no_documented_response_carries_the_number():
    """The OpenAPI document an AI assistant reads: no response anywhere has a
    property named ssn or ssn_enc."""
    spec = app.openapi()
    comps = spec.get("components", {}).get("schemas", {})

    def props(schema, seen):
        if not isinstance(schema, dict):
            return
        ref = schema.get("$ref")
        if ref:
            name = ref.rsplit("/", 1)[-1]
            if name not in seen:
                seen.add(name)
                yield from props(comps.get(name, {}), seen)
            return
        for k, v in (schema.get("properties") or {}).items():
            yield k
            yield from props(v, seen)
        for key in ("items", "additionalProperties"):
            yield from props(schema.get(key), seen)
        for key in ("anyOf", "allOf", "oneOf"):
            for s in schema.get(key) or []:
                yield from props(s, seen)

    bad = []
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            for code, resp in (op.get("responses") or {}).items():
                for media in (resp.get("content") or {}).values():
                    names = set(props(media.get("schema"), set()))
                    if names & _SECRET_FIELDS:
                        bad.append((method, path, code))
    assert not bad, bad


def test_the_assistant_tools_never_reach_the_number(client, db_session):
    """The built-in AI assistant's tools: none reads the employees table, and
    every tool that runs without arguments answers without the number or its
    ciphertext. (An AI assistant connected from outside uses an API token,
    which the tests above refuse.)"""
    import inspect

    from app.services import ai_actions, ai_service, ai_tools

    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    stored = _raw_column(db_session, emp["id"])[0]
    for module in (ai_tools, ai_actions, ai_service):
        src = inspect.getsource(module)
        assert "ssn" not in src and "Employee" not in src, module.__name__
    for name, spec in ai_tools.TOOLS.items():
        required = (spec.get("parameters") or spec.get("input_schema") or {}).get(
            "required"
        ) or []
        if required:
            continue
        out = ai_tools.call_tool(name, db_session)
        blob = json.dumps(out, default=str)
        _never_holds(blob, digits, formatted)
        assert stored not in blob


def test_every_employee_answer_walked(client, db_session):
    """Every GET under /api/employees for that employee, as the
    administrator: the last four and the flag, never the number."""
    from tests.test_api_sweep import ROUTES

    digits, formatted = _number()
    emp = _create_employee(client, ssn=formatted)
    stored = _raw_column(db_session, emp["id"])[0]
    walked = 0
    for path, params in ROUTES:
        if not path.startswith("/api/employees"):
            continue
        if params and params != ["emp_id"]:
            continue
        r = client.get(path.replace("{emp_id}", str(emp["id"])))
        _never_holds(r.text, digits, formatted)
        assert stored not in r.text
        walked += 1
    assert walked >= 4


# ---------------------------------------------------------------------------
# Backups and the accountant's copy
# ---------------------------------------------------------------------------


def test_the_accountants_copy_carries_no_full_number(tmp_path):
    from app.services.accountants_copy import _strip_owner

    db = tmp_path / "copy.db"
    con = sqlite3.connect(db)
    con.executescript(
        "CREATE TABLE employees (id INTEGER PRIMARY KEY, ssn_last_four TEXT, ssn_enc TEXT);"
        "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);"
        "CREATE TABLE audit_log (id INTEGER PRIMARY KEY, table_name TEXT, "
        "old_values TEXT, new_values TEXT);"
    )
    con.execute(
        "INSERT INTO employees VALUES (1, '1234', ?)",
        ("v1:" + secrets.token_urlsafe(40),),
    )
    con.execute(
        "INSERT INTO audit_log VALUES (1, 'employees', NULL, ?)",
        (json.dumps({"ssn_enc": "v1:left-from-an-old-row"}),),
    )
    con.commit()
    con.close()
    _strip_owner(
        db,
        {
            "copy_id": "c",
            "token": secrets.token_urlsafe(8),
            "dividing_date": "2026-12-31",
            "made_at": "now",
            "company_name": "Co",
            "last_txn_id": 0,
        },
    )
    con = sqlite3.connect(db)
    row = con.execute("SELECT ssn_enc, ssn_last_four FROM employees").fetchone()
    assert row == (None, "1234")
    audit = con.execute("SELECT new_values FROM audit_log").fetchone()[0]
    assert "v1:" not in audit
    con.close()


def test_the_docs_say_where_the_number_lives():
    features = (ROOT / "docs/features.md").read_text(encoding="utf-8")
    assert "full Social Security number" in features
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    # the release it shipped in
    unreleased = changelog[changelog.index("### v2.33.1 ") :]
    unreleased = unreleased[: unreleased.index("\n### v2.33.0")]
    # its own paragraph, and the union entry's last part on the reports
    assert "\n\n**An employee's full Social Security number can be kept" in unreleased
    assert "\n\n*Social Security numbers.* " in unreleased
    assert "full_ssn_for_document" in features
