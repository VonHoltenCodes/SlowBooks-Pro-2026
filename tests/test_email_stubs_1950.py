"""Email password-protected pay stubs from a processed pay run (#1950).

Each employee's stub PDF, the one the Stub PDF button makes, is locked with
a password (AES-256) and emailed to the address on the employee's record.
The password is the company-wide rule (the first four letters of the last
name, lower case, then the last four of the Social Security number) unless
the employee's record holds one of its own.

What these tests hold to: the locked file is the same pages; the password,
the last four and a per-employee password reach no email, log line, audit
row, emails log or answer; only an administrator signed in can send,
schedule or set a password; a second press sends nothing twice; a scheduled
send runs once, on its day or when the app is next opened.

No test sends email: smtplib.SMTP is the recording fake the email tests
use. No password, key or Social Security number is written here: each is
made per run (`secrets`, tests/made_up.py).
"""

import io
import json
import logging
import secrets
import smtplib
import ssl
from datetime import date, timedelta
from email import message_from_string
from email.header import decode_header, make_header
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import app
from app.models.audit import AuditLog
from app.models.email_log import EmailLog
from app.models.email_templates import EmailTemplate
from app.models.payroll import Employee
from app.models.stub_emails import PayStubEmail, PayStubEmailSchedule
from app.models.users import ROLE_ACCOUNTANT, ROLE_BOOKKEEPER, ROLE_READONLY
from app.services import pdf_lock, stub_emails, stub_password
from app.services.settings_service import get_all_settings, set_setting
from tests import made_up
from tests.test_api_token_payroll_grant_755 import _bearer, _mint
from tests.test_rbac_users import _mk_user

ROOT = Path(__file__).resolve().parents[1]
PAY_DATE = "2026-10-02"


def _last_four() -> str:
    """Four digits that are nobody's, made per run, and that no date, id or
    year in these tests can spell by accident."""
    return str(3000 + secrets.randbelow(7000))


def _employee(client, first="Pat", last="Worker", email="pat@example.com", **more):
    body = {
        "first_name": first,
        "last_name": last,
        "pay_type": "salary",
        "pay_rate": 62400,
        "pay_frequency": "biweekly",
        "filing_status": "single",
        "email": email,
        **more,
    }
    r = client.post("/api/employees", json=body)
    assert r.status_code == 201, r.text
    return r.json()


def _run(client, employee_ids, pay_date=PAY_DATE, process=True) -> dict:
    r = client.post(
        "/api/payroll",
        json={
            "period_start": "2026-09-13",
            "period_end": "2026-09-26",
            "pay_date": pay_date,
            "stubs": [{"employee_id": i} for i in employee_ids],
        },
    )
    assert r.status_code == 201, r.text
    run = r.json()
    if process:
        assert client.post(f"/api/payroll/{run['id']}/process").status_code == 200
    return run


def _stub_of(run, emp_id) -> int:
    return next(s["id"] for s in run["stubs"] if s["employee_id"] == emp_id)


@pytest.fixture
def smtp(monkeypatch, db_session):
    """Email set up and faked: the list of (envelope, message) sent, with
    `fail_for`, the addresses the server refuses."""

    class Sent(list):
        fail_for: set

    sent = Sent()

    class FakeSMTP:
        fail_for: set = set()

        def __init__(self, *a, **k):
            pass

        def ehlo_or_helo_if_needed(self):
            pass

        def has_extn(self, name):
            return name == "starttls"

        def starttls(self, context=None):
            assert context.verify_mode == ssl.CERT_REQUIRED

        def ehlo(self):
            pass

        def login(self, *a):
            pass

        def sendmail(self, _from, to, message):
            if set(to) & FakeSMTP.fail_for:
                raise smtplib.SMTPRecipientsRefused(
                    {t: (550, b"5.1.1 no such user") for t in to}
                )
            sent.append((list(to), message_from_string(message)))

        def quit(self):
            pass

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    set_setting(db_session, "smtp_host", "mail.example.com")
    set_setting(db_session, "smtp_from_email", "books@example.com")
    db_session.commit()
    sent.fail_for = FakeSMTP.fail_for = set()
    return sent


@pytest.fixture
def fake_pdf(monkeypatch):
    """No native rendering and no real lock: the stub is a marker and the
    lock records the password it was given, so a test can say which
    password was used without a reader. The tests that open a real locked
    file do not use this."""
    from app.services import paystub_pdf

    locked_with = []

    def fake_lock(pdf, password):
        locked_with.append(password)
        return b"%PDF-locked\n" + pdf[:20]

    monkeypatch.setattr(
        paystub_pdf, "render_pdf", lambda html, **kw: b"%PDF-1.7\n" + html.encode()
    )
    monkeypatch.setattr(pdf_lock, "lock_pdf", fake_lock)
    return locked_with


@pytest.fixture
def staff(client, seed_accounts):
    """Two employees with an address and the last four on file, on one
    processed run."""
    four = {"pat": _last_four(), "lee": _last_four()}
    pat = _employee(
        client, "Pat", "Worker", "pat@example.com", ssn_last_four=four["pat"]
    )
    lee = _employee(
        client, "Lee", "O'Neil-Park", "lee@example.com", ssn_last_four=four["lee"]
    )
    run = _run(client, [pat["id"], lee["id"]])
    return {
        "pat": pat,
        "lee": lee,
        "run": run,
        "four": four,
        "password": {"pat": "work" + four["pat"], "lee": "onei" + four["lee"]},
    }


def _send(client, run_id, **body):
    return client.post(f"/api/payroll/{run_id}/stub-emails/send", json=body)


def _by_name(answer) -> dict:
    return {r["employee_name"]: r for r in answer["results"]}


def _subject(message) -> str:
    return str(make_header(decode_header(message["Subject"])))


def _body(message) -> str:
    for part in message.walk():
        if part.get_content_type() == "text/html":
            return part.get_payload(decode=True).decode("utf-8")
    raise AssertionError("no body")


def _attachment(message):
    for part in message.walk():
        if part.get_content_disposition() == "attachment":
            return part.get_filename(), part.get_payload(decode=True)
    raise AssertionError("no attachment")


# ---------------------------------------------------------------------------
# The default rule, and its edges
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "last_name, letters",
    [
        ("Worker", "work"),
        ("WORKER", "work"),
        ("O'Brien", "obri"),
        ("Smith-Jones", "smit"),
        ("St. John", "stjo"),
        ("de la Cruz", "dela"),
        ("Van Der Berg", "vand"),
        ("Li", "li"),
        ("Ng", "ng"),
        ("O", "o"),
        ("Núñez", "nune"),
        ("Müller", "mull"),
        ("Åberg", "aber"),
        ("Łukasz", "luka"),
        ("Sørensen", "sore"),
        ("Strauß", "stra"),
        ("Ælfric", "aelf"),
        ("İnan", "inan"),
        ("Smith 3rd", "smit"),
        ("  Lee  ", "lee"),
    ],
)
def test_the_letters_of_a_last_name(last_name, letters):
    assert stub_password.name_letters(last_name)[: stub_password.LETTERS] == letters


@pytest.mark.parametrize("last_name", ["", "   ", "-", "'", "1234", "3-1", None])
def test_a_last_name_with_no_letters_has_none(last_name):
    assert stub_password.name_letters(last_name) == ""


@pytest.mark.parametrize(
    "last_name", ["Иванов", "Παπαδόπουλος", "王", "Smith-Иванов", "山田"]
)
def test_a_last_name_in_another_alphabet_has_no_default_password(last_name):
    assert stub_password.name_letters(last_name) is None


def _person(**fields):
    emp = Employee(first_name="A", last_name="Worker", **fields)
    return emp


def test_the_default_password_is_the_letters_then_the_last_four():
    four = _last_four()
    assert stub_password.password_for(_person(ssn_last_four=four)) == "work" + four
    short = Employee(first_name="A", last_name="Li", ssn_last_four=four)
    assert stub_password.password_for(short) == "li" + four


@pytest.mark.parametrize(
    "fields, reason",
    [
        ({"ssn_last_four": None}, stub_password.NO_SSN),
        ({"ssn_last_four": ""}, stub_password.NO_SSN),
        ({"ssn_last_four": "12"}, stub_password.NO_SSN),
        ({"stub_password_mode": "own"}, stub_password.NO_OWN_PASSWORD),
    ],
)
def test_why_there_is_no_password(fields, reason):
    assert stub_password.why_no_password(_person(**fields)) == reason


def test_the_reasons_for_a_name_without_a_default_password():
    four = _last_four()
    no_letters = Employee(first_name="A", last_name="---", ssn_last_four=four)
    assert stub_password.why_no_password(no_letters) == stub_password.NO_LETTERS
    other = Employee(first_name="A", last_name="Иванов", ssn_last_four=four)
    assert stub_password.why_no_password(other) == stub_password.OTHER_ALPHABET
    # and neither sentence holds a digit of the number
    for sentence in (stub_password.NO_LETTERS, stub_password.OTHER_ALPHABET):
        assert four not in sentence


def test_the_rule_is_said_in_words_for_the_administrator_and_the_employee():
    assert "first four letters" in stub_password.RULE_WORDS
    assert "last four digits" in stub_password.RULE_WORDS
    hint = stub_password.EMPLOYEE_HINT[stub_password.DEFAULT]
    assert "first four letters of your last name" in hint and "lower case" in hint
    assert "without the accent" in hint and "fewer than four" in hint


# ---------------------------------------------------------------------------
# A password of the employee's own: encrypted, write-only
# ---------------------------------------------------------------------------


def _stored(db_session, emp_id):
    return db_session.execute(
        text(
            "SELECT stub_password_mode, stub_password_enc FROM employees WHERE id = :i"
        ),
        {"i": emp_id},
    ).one()


def test_an_own_password_is_saved_encrypted_and_never_answered(client, db_session):
    word = made_up.password()
    emp = _employee(client)
    assert emp["stub_password_mode"] == "default" and emp["has_stub_password"] is False
    r = client.put(
        f"/api/employees/{emp['id']}",
        json={"stub_password_mode": "own", "stub_password": word},
    )
    assert r.status_code == 200, r.text
    assert word not in r.text
    got = r.json()
    assert got["stub_password_mode"] == "own" and got["has_stub_password"] is True
    assert "stub_password" not in got and "stub_password_enc" not in got
    mode, enc = _stored(db_session, emp["id"])
    assert mode == "own" and enc and word not in enc
    assert enc.startswith("v1:")
    db_session.expire_all()
    assert stub_password.password_for(db_session.get(Employee, emp["id"])) == word
    for path in ("/api/employees", f"/api/employees/{emp['id']}"):
        assert word not in client.get(path).text


def test_the_same_password_again_writes_no_new_ciphertext(client, db_session):
    word = made_up.password()
    emp = _employee(client, stub_password_mode="own", stub_password=word)
    before = _stored(db_session, emp["id"])[1]
    r = client.put(f"/api/employees/{emp['id']}", json={"stub_password": word})
    assert r.status_code == 200, r.text
    db_session.expire_all()
    assert _stored(db_session, emp["id"])[1] == before


def test_back_to_the_usual_rule_clears_the_own_password(client, db_session):
    emp = _employee(client, stub_password_mode="own", stub_password=made_up.password())
    r = client.put(
        f"/api/employees/{emp['id']}", json={"stub_password_mode": "default"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["has_stub_password"] is False
    assert _stored(db_session, emp["id"]) == ("default", None)


def test_own_without_a_password_is_refused_in_a_sentence(client):
    emp = _employee(client)
    r = client.put(f"/api/employees/{emp['id']}", json={"stub_password_mode": "own"})
    assert r.status_code == 400
    assert r.json()["detail"] == stub_password.OWN_NEEDED


@pytest.mark.parametrize(
    "make", ["short", "long", "space", "accent", "control", "list"]
)
def test_a_password_that_cannot_be_used_is_refused_without_repeating_it(client, make):
    base = made_up.password()
    word = {
        "short": base[:5],
        "long": base * 6,
        "space": " " + base,
        "accent": base + "é",
        "control": base + "\n",
        "list": [base],
    }[make]
    emp = _employee(client)
    r = client.put(
        f"/api/employees/{emp['id']}",
        json={"stub_password_mode": "own", "stub_password": word},
    )
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == stub_password.OWN_INVALID
    assert base[:5] not in r.text


def test_a_rule_that_is_not_one_is_refused(client):
    emp = _employee(client)
    r = client.put(f"/api/employees/{emp['id']}", json={"stub_password_mode": "none"})
    assert r.status_code == 400 and r.json()["detail"] == stub_password.MODE_INVALID


def test_the_audit_log_says_the_password_changed_and_never_what_it_is(
    client, db_session
):
    word = made_up.password()
    emp = _employee(client)
    client.put(
        f"/api/employees/{emp['id']}",
        json={"stub_password_mode": "own", "stub_password": word},
    )
    _, enc = _stored(db_session, emp["id"])
    rows = db_session.query(AuditLog).filter(AuditLog.table_name == "employees").all()
    blob = json.dumps([[r.old_values, r.new_values, r.changed_fields] for r in rows])
    assert word not in blob and enc not in blob
    assert "stub_password_enc" in blob  # it says the column changed
    answered = client.get("/api/audit", params={"table_name": "employees"}).text
    assert word not in answered and enc not in answered


# ---------------------------------------------------------------------------
# Who may: an administrator signed in, and nobody else
# ---------------------------------------------------------------------------


def _signed_in(db_session, role):
    password = made_up.password() + made_up.password()
    name = f"u-{role}-{secrets.token_hex(3)}"
    _mk_user(db_session, name, password, role)
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return c


def _every_route(run_id):
    return [
        ("get", "/api/payroll/stub-emails", None),
        ("post", "/api/payroll/stub-emails/run-due", None),
        ("get", f"/api/payroll/{run_id}/stub-emails", None),
        ("post", f"/api/payroll/{run_id}/stub-emails/send", {}),
        ("put", f"/api/payroll/{run_id}/stub-emails/schedule", {}),
        ("delete", f"/api/payroll/{run_id}/stub-emails/schedule", None),
    ]


@pytest.mark.parametrize("role", [ROLE_BOOKKEEPER, ROLE_ACCOUNTANT, ROLE_READONLY])
def test_no_other_role_reaches_any_of_it(
    client, db_session, staff, smtp, fake_pdf, role
):
    other = _signed_in(db_session, role)
    for method, path, body in _every_route(staff["run"]["id"]):
        kw = {"json": body} if body is not None else {}
        r = getattr(other, method)(path, **kw)
        assert r.status_code == 403, (method, path, r.text)
    assert smtp == [] and fake_pdf == []


@pytest.mark.parametrize("role", ["bookkeeper", "readonly"])
def test_no_api_token_reaches_any_of_it_payroll_grant_or_not(
    client, db_session, staff, smtp, fake_pdf, role
):
    grant = {"allow_payroll": True} if role == "bookkeeper" else {}
    token = _bearer(_mint(client, f"agent-{role}", role=role, **grant)["token"])
    for method, path, body in _every_route(staff["run"]["id"]):
        kw = {"json": body} if body is not None else {}
        r = getattr(token, method)(path, **kw)
        assert r.status_code == 403, (method, path, r.text)
    assert smtp == [] and fake_pdf == []
    assert db_session.query(PayStubEmail).count() == 0
    assert db_session.query(PayStubEmailSchedule).count() == 0


def test_the_routes_refuse_a_token_themselves():
    """The gate in app.main refuses first; each route says it again, so the
    rule holds if the gate's lists change."""
    source = (ROOT / "app/routes/payroll/stub_emails.py").read_text(encoding="utf-8")
    assert source.count("_administrator(request)") == source.count("@router.")
    assert "token_principal" in source and "require_admin(request)" in source


def test_a_payroll_token_cannot_set_a_password_or_change_the_rule(client, db_session):
    word = made_up.password()
    emp = _employee(client, stub_password_mode="own", stub_password=word)
    token = _bearer(_mint(client, "books-agent", allow_payroll=True)["token"])
    for body in (
        {"stub_password": made_up.password()},
        {"stub_password_mode": "default"},
        {"stub_password_mode": "own", "stub_password": made_up.password()},
    ):
        r = token.put(f"/api/employees/{emp['id']}", json=body)
        assert r.status_code == 403, r.text
        assert "API token" in r.json()["detail"]
    r = token.post(
        "/api/employees",
        json={
            "first_name": "New",
            "last_name": "Hire",
            "stub_password_mode": "own",
            "stub_password": made_up.password(),
        },
    )
    assert r.status_code == 403
    # what it may still do is unchanged, and the password is as it was
    assert (
        token.put(f"/api/employees/{emp['id']}", json={"city": "Tampa"}).status_code
        == 200
    )
    db_session.expire_all()
    assert stub_password.password_for(db_session.get(Employee, emp["id"])) == word
    # and it reads that one is set, never the password
    seen = token.get(f"/api/employees/{emp['id']}")
    assert seen.json()["has_stub_password"] is True and word not in seen.text


def test_no_pack_of_api_operations_may_hold_the_routes():
    import re

    from app.services.api_packs import NEVER_IN_A_PACK

    for _, path, _ in _every_route(7):
        assert any(re.search(p, path) for p in NEVER_IN_A_PACK), path


def test_no_response_schema_carries_a_password():
    import importlib
    import pkgutil

    import app.schemas as schemas
    from pydantic import BaseModel

    carriers = set()
    for mod in pkgutil.iter_modules(schemas.__path__):
        module = importlib.import_module(f"app.schemas.{mod.name}")
        for obj in vars(module).values():
            if isinstance(obj, type) and issubclass(obj, BaseModel):
                if {"stub_password", "stub_password_enc"} & set(obj.model_fields):
                    carriers.add(obj.__name__)
    assert carriers == {"EmployeeCreate", "EmployeeUpdate"}


# ---------------------------------------------------------------------------
# Send now
# ---------------------------------------------------------------------------


def test_the_preview_says_who_and_which_rule_before_anything_is_sent(
    client, staff, smtp, fake_pdf
):
    own = _employee(
        client,
        "Sam",
        "Rivera",
        "sam@example.com",
        stub_password_mode="own",
        stub_password=made_up.password(),
    )
    run = _run(client, [staff["pat"]["id"], own["id"]], pay_date="2026-10-16")
    r = client.get(f"/api/payroll/{run['id']}/stub-emails")
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["processed"] is True and got["paused"] is False
    assert got["rules"]["default"] == stub_password.RULE_WORDS
    assert got["default_send_on"] == "2026-10-15" and got["days_before"] == 1
    rows = {i["employee_name"]: i for i in got["items"]}
    assert rows["Pat Worker"]["password_rule"] == "default"
    assert rows["Sam Rivera"]["password_rule"] == "own"
    assert all(i["will_send"] and i["reason"] is None for i in got["items"])
    assert rows["Pat Worker"]["to"] == "pat@example.com"
    assert smtp == [] and fake_pdf == []


def test_send_now_locks_each_stub_with_its_own_password(client, staff, smtp, fake_pdf):
    r = _send(client, staff["run"]["id"])
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["sent"], got["failed"], got["skipped"]) == (2, 0, 0)
    assert sorted(fake_pdf) == sorted(staff["password"].values())
    assert [to for to, _ in smtp] == [["pat@example.com"], ["lee@example.com"]]
    lines = _by_name(got)
    assert lines["Pat Worker"]["status"] == "sent"
    assert lines["Lee O'Neil-Park"]["to"] == "lee@example.com"
    name, data = _attachment(smtp[0][1])
    assert name == f"Pay-Stub_{PAY_DATE}_Pat-Worker.pdf"
    assert data.startswith(b"%PDF-locked")


def test_the_email_says_a_stub_is_attached_and_how_the_password_is_formed(
    client, staff, smtp, fake_pdf
):
    _send(client, staff["run"]["id"])
    message = smtp[0][1]
    assert _subject(message) == "Your pay stub for Oct 02, 2026"
    body = _body(message)
    assert "Hello Pat," in body and "is attached as a PDF" in body
    assert "first four letters of your last name" in body
    assert "last four digits of your Social Security number" in body
    # the employee only: no Cc header, one envelope address
    assert message["Cc"] is None and message["To"] == "pat@example.com"


def test_no_pay_figure_is_in_the_email(client, staff, smtp, fake_pdf):
    run = client.get(f"/api/payroll/{staff['run']['id']}").json()
    _send(client, staff["run"]["id"])
    figures = set()
    for stub in run["stubs"]:
        for key in ("gross_pay", "net_pay", "federal_tax", "ss_tax", "medicare_tax"):
            value = float(stub[key])
            if value:
                figures |= {f"{value:.2f}", f"{value:,.2f}"}
    assert figures
    for _, message in smtp:
        words = _subject(message) + _body(message)
        assert not [f for f in figures if f in words]
        assert "$" not in words and "62400" not in words and "62,400" not in words


def test_the_always_copy_addresses_are_not_copied_on_a_pay_stub(
    client, db_session, staff, smtp, fake_pdf
):
    set_setting(db_session, "smtp_always_cc", "office@example.com")
    set_setting(db_session, "smtp_always_bcc", "archive@example.com")
    db_session.commit()
    _send(client, staff["run"]["id"])
    assert [to for to, _ in smtp] == [["pat@example.com"], ["lee@example.com"]]
    logs = db_session.query(EmailLog).filter(EmailLog.entity_type == "pay_stub").all()
    assert len(logs) == 2 and all(not (l.cc or l.bcc) for l in logs)


def test_test_mode_sends_to_the_test_address_as_every_email_does(
    client, db_session, staff, smtp, fake_pdf
):
    set_setting(db_session, "email_safe_mode_enabled", "true")
    set_setting(db_session, "email_safe_mode_redirect_to", "tryout@example.com")
    db_session.commit()
    got = _send(client, staff["run"]["id"]).json()
    assert got["sent"] == 2
    assert [to for to, _ in smtp] == [["tryout@example.com"]] * 2
    assert "test" in json.dumps(got).lower()


def test_an_own_password_locks_that_employees_stub(client, staff, smtp, fake_pdf):
    word = made_up.password()
    r = client.put(
        f"/api/employees/{staff['lee']['id']}",
        json={"stub_password_mode": "own", "stub_password": word},
    )
    assert r.status_code == 200, r.text
    got = _send(client, staff["run"]["id"])
    assert word not in got.text
    assert sorted(fake_pdf) == sorted([staff["password"]["pat"], word])
    lee = next(m for to, m in smtp if to == ["lee@example.com"])
    assert "the pay stub password your employer gave you" in _body(lee)
    assert "Social Security" not in _body(lee).split("employer gave you")[0]


def test_who_is_skipped_and_why(client, seed_accounts, smtp, fake_pdf):
    four = _last_four()
    ok = _employee(client, "Pat", "Worker", "pat@example.com", ssn_last_four=four)
    no_mail = _employee(client, "Noah", "Mail", None, ssn_last_four=four)
    no_ssn = _employee(client, "Nia", "Number", "nia@example.com")
    no_letters = _employee(client, "Kit", "3-1", "kit@example.com", ssn_last_four=four)
    other = _employee(client, "Ivan", "Иванов", "ivan@example.com", ssn_last_four=four)
    run = _run(client, [e["id"] for e in (ok, no_mail, no_ssn, no_letters, other)])
    before = {
        i["employee_name"]: i
        for i in client.get(f"/api/payroll/{run['id']}/stub-emails").json()["items"]
    }
    got = _send(client, run["id"]).json()
    assert (got["sent"], got["failed"], got["skipped"]) == (1, 0, 4)
    lines = _by_name(got)
    assert lines["Noah Mail"]["reason"] == stub_emails.NO_EMAIL
    assert lines["Nia Number"]["reason"] == stub_password.NO_SSN
    assert lines["Kit 3-1"]["reason"] == stub_password.NO_LETTERS
    assert lines["Ivan Иванов"]["reason"] == stub_password.OTHER_ALPHABET
    assert all(lines[n]["status"] == "skipped" for n in lines if n != "Pat Worker")
    # the screen said the same before anything was sent
    for name, line in lines.items():
        assert before[name]["reason"] == (
            line["reason"] if line["status"] == "skipped" else None
        )
    assert len(smtp) == 1 and len(fake_pdf) == 1


def test_own_rule_with_a_password_this_install_cannot_read_is_skipped(
    client, db_session, staff, smtp, fake_pdf, monkeypatch
):
    from app.services import encryption

    client.put(
        f"/api/employees/{staff['pat']['id']}",
        json={"stub_password_mode": "own", "stub_password": made_up.password()},
    )
    monkeypatch.setattr(
        encryption, "_fernets", [encryption._derive_fernet(secrets.token_urlsafe(24))]
    )
    lines = _by_name(_send(client, staff["run"]["id"]).json())
    assert lines["Pat Worker"]["status"] == "skipped"
    assert lines["Pat Worker"]["reason"] == stub_password.OWN_UNREADABLE
    assert lines["Lee O'Neil-Park"]["status"] == "sent"


def test_a_failed_send_says_so_and_the_rest_still_go(client, staff, smtp, fake_pdf):
    smtp.fail_for.add("pat@example.com")
    got = _send(client, staff["run"]["id"]).json()
    assert (got["sent"], got["failed"]) == (1, 1)
    pat = _by_name(got)["Pat Worker"]
    assert pat["status"] == "failed" and pat["reason"].startswith("The email")
    assert staff["password"]["pat"] not in json.dumps(got)


def test_only_a_processed_run_is_emailed(client, seed_accounts, smtp, fake_pdf):
    emp = _employee(client, ssn_last_four=_last_four())
    draft = _run(client, [emp["id"]], process=False)
    r = _send(client, draft["id"])
    assert r.status_code == 409 and r.json()["detail"] == stub_emails.NOT_PROCESSED
    voided = _run(client, [emp["id"]], pay_date="2026-10-16")
    assert (
        client.post(
            f"/api/payroll/{voided['id']}/void", params={"confirm": "true"}
        ).status_code
        == 200
    )
    assert _send(client, voided["id"]).status_code == 409
    assert (
        client.put(
            f"/api/payroll/{voided['id']}/stub-emails/schedule", json={}
        ).status_code
        == 409
    )
    assert _send(client, 999999).status_code == 404
    assert smtp == []


def test_email_not_set_up_is_said_and_nothing_is_recorded(
    client, db_session, staff, fake_pdf
):
    r = _send(client, staff["run"]["id"])
    assert r.status_code == 400 and r.json()["detail"] == stub_emails.NOT_SET_UP
    assert db_session.query(PayStubEmail).count() == 0


# ---------------------------------------------------------------------------
# Safe to repeat
# ---------------------------------------------------------------------------


def test_a_second_press_sends_nobody_the_same_stub_twice(client, staff, smtp, fake_pdf):
    first = _send(client, staff["run"]["id"]).json()
    second = _send(client, staff["run"]["id"]).json()
    assert first["sent"] == 2
    assert (second["sent"], second["already_sent"]) == (0, 2)
    assert len(smtp) == 2
    preview = client.get(f"/api/payroll/{staff['run']['id']}/stub-emails").json()
    assert all(i["already_sent"] and not i["will_send"] for i in preview["items"])


def test_a_retry_sends_only_what_did_not_go(client, staff, smtp, fake_pdf):
    smtp.fail_for.add("pat@example.com")
    _send(client, staff["run"]["id"])
    smtp.fail_for.clear()
    again = _send(client, staff["run"]["id"]).json()
    assert (again["sent"], again["already_sent"]) == (1, 1)
    assert [to for to, _ in smtp] == [["lee@example.com"], ["pat@example.com"]]


def test_a_skipped_employee_is_sent_once_the_record_is_fixed(
    client, seed_accounts, smtp, fake_pdf
):
    emp = _employee(client, "Nia", "Number", "nia@example.com")
    run = _run(client, [emp["id"]])
    assert _send(client, run["id"]).json()["skipped"] == 1
    four = _last_four()
    client.put(f"/api/employees/{emp['id']}", json={"ssn_last_four": four})
    assert _send(client, run["id"]).json()["sent"] == 1
    assert fake_pdf == ["numb" + four]


def test_send_again_is_asked_for_by_name(client, staff, smtp, fake_pdf):
    _send(client, staff["run"]["id"])
    pat_stub = _stub_of(staff["run"], staff["pat"]["id"])
    again = _send(client, staff["run"]["id"], again=True, stub_ids=[pat_stub]).json()
    assert again["sent"] == 1 and again["trigger"] == "again"
    assert [to for to, _ in smtp][-1] == ["pat@example.com"] and len(smtp) == 3
    r = _send(client, staff["run"]["id"], stub_ids=[999999])
    assert r.status_code == 404


def test_a_stub_another_send_holds_is_passed_over(
    client, db_session, staff, smtp, fake_pdf
):
    pat_stub = _stub_of(staff["run"], staff["pat"]["id"])
    db_session.add(
        PayStubEmail(
            pay_run_id=staff["run"]["id"],
            pay_stub_id=pat_stub,
            employee_id=staff["pat"]["id"],
            status="sending",
            recipient="pat@example.com",
            trigger="now",
            sent_at=stub_emails._now(),
        )
    )
    db_session.commit()
    got = _send(client, staff["run"]["id"]).json()
    assert (got["sent"], got["taken"]) == (1, 1)
    assert [to for to, _ in smtp] == [["lee@example.com"]]


def test_a_claim_that_never_finished_is_tried_again(
    client, db_session, staff, smtp, fake_pdf
):
    pat_stub = _stub_of(staff["run"], staff["pat"]["id"])
    db_session.add(
        PayStubEmail(
            pay_run_id=staff["run"]["id"],
            pay_stub_id=pat_stub,
            employee_id=staff["pat"]["id"],
            status="sending",
            recipient="pat@example.com",
            trigger="now",
            sent_at=stub_emails._now() - stub_emails.STALE_CLAIM - timedelta(minutes=1),
        )
    )
    db_session.commit()
    assert _send(client, staff["run"]["id"]).json()["sent"] == 2


# ---------------------------------------------------------------------------
# The pause
# ---------------------------------------------------------------------------


def test_a_pause_holds_send_now_with_a_sentence(
    client, db_session, staff, smtp, fake_pdf
):
    r = client.put("/api/settings", json={"auto_email_pause_pay_stubs": "true"})
    assert r.status_code == 200, r.text
    assert (
        client.get(f"/api/payroll/{staff['run']['id']}/stub-emails").json()["paused"]
        is True
    )
    r = _send(client, staff["run"]["id"])
    assert r.status_code == 400 and r.json()["detail"] == stub_emails.PAUSED_MESSAGE
    assert smtp == []
    client.put("/api/settings", json={"auto_email_pause_pay_stubs": "false"})
    assert _send(client, staff["run"]["id"]).json()["sent"] == 2


def test_a_pause_pressed_during_a_send_holds_the_rest(
    client, db_session, staff, smtp, fake_pdf, monkeypatch
):
    real = stub_emails._send_one

    def send_then_pause(db, *a, **k):
        line = real(db, *a, **k)
        set_setting(db, "auto_email_pause_pay_stubs", "true")
        db.commit()
        return line

    monkeypatch.setattr(stub_emails, "_send_one", send_then_pause)
    got = _send(client, staff["run"]["id"]).json()
    assert (got["sent"], got["held"]) == (1, 1)
    assert got["stopped"] == stub_emails.PAUSED_DURING and len(smtp) == 1


def test_the_pause_is_not_one_of_the_customer_emails(client):
    kinds = [k["kind"] for k in client.get("/api/automatic-emails").json()["kinds"]]
    assert kinds == ["reminders", "statements", "letters"]
    assert (
        client.put("/api/automatic-emails/pay_stubs", json={"paused": True}).status_code
        == 422
    )


# ---------------------------------------------------------------------------
# Scheduling
# ---------------------------------------------------------------------------


def _schedule(client, run_id, **body):
    return client.put(f"/api/payroll/{run_id}/stub-emails/schedule", json=body)


def _future_run(client, staff, days=10):
    pay_date = date.today() + timedelta(days=days)
    return (
        _run(
            client,
            [staff["pat"]["id"], staff["lee"]["id"]],
            pay_date=pay_date.isoformat(),
        ),
        pay_date,
    )


def test_by_default_a_run_is_scheduled_for_the_day_before_the_pay_date(
    client, staff, smtp, fake_pdf
):
    run, pay_date = _future_run(client, staff)
    r = _schedule(client, run["id"])
    assert r.status_code == 200, r.text
    assert r.json()["schedule"]["send_on"] == (pay_date - timedelta(days=1)).isoformat()
    assert r.json()["schedule"]["status"] == "scheduled"
    assert smtp == []  # nothing is sent by scheduling
    seen = client.get(f"/api/payroll/{run['id']}/stub-emails").json()["schedule"]
    assert seen["send_on"] == (pay_date - timedelta(days=1)).isoformat()


def test_settings_change_how_many_days_before(client, staff, smtp, fake_pdf):
    run, pay_date = _future_run(client, staff)
    assert (
        client.put(
            "/api/settings", json={"pay_stub_email_days_before": "3"}
        ).status_code
        == 200
    )
    assert (
        _schedule(client, run["id"]).json()["schedule"]["send_on"]
        == (pay_date - timedelta(days=3)).isoformat()
    )
    client.put("/api/settings", json={"pay_stub_email_days_before": "0"})
    assert (
        _schedule(client, run["id"]).json()["schedule"]["send_on"]
        == pay_date.isoformat()
    )
    for bad in ("-1", "15", "two"):
        r = client.put("/api/settings", json={"pay_stub_email_days_before": bad})
        assert r.status_code in (400, 422), r.text


def test_the_administrator_can_pick_the_day(client, staff, smtp, fake_pdf):
    run, pay_date = _future_run(client, staff)
    day = (date.today() + timedelta(days=4)).isoformat()
    assert (
        _schedule(client, run["id"], send_on=day).json()["schedule"]["send_on"] == day
    )
    r = _schedule(
        client, run["id"], send_on=(date.today() - timedelta(days=1)).isoformat()
    )
    assert r.status_code == 400 and "has passed" in r.json()["detail"]
    r = client.delete(f"/api/payroll/{run['id']}/stub-emails/schedule")
    assert r.json() == {"removed": True, "schedule": None}
    assert (
        client.get(f"/api/payroll/{run['id']}/stub-emails").json()["schedule"] is None
    )


def test_a_default_day_that_has_passed_is_refused_toward_send_now(client, staff):
    # the staff run's pay date is long past
    r = _schedule(client, staff["run"]["id"])
    assert r.status_code == 400 and "Send now" in r.json()["detail"]


def test_nothing_is_sent_before_the_day(client, db_session, staff, smtp, fake_pdf):
    run, pay_date = _future_run(client, staff)
    _schedule(client, run["id"])
    got = stub_emails.run_due(db_session, date.today())
    assert got == {"ran": False, "reason": "nothing_due", "runs": []}
    assert smtp == []


def test_on_the_day_the_scheduled_send_goes_once(
    client, db_session, staff, smtp, fake_pdf
):
    run, pay_date = _future_run(client, staff)
    _schedule(client, run["id"])
    day = pay_date - timedelta(days=1)
    got = stub_emails.run_due(db_session, day, actor="scheduled run")
    assert got["ran"] is True
    assert got["runs"][0]["sent"] == 2 and got["runs"][0]["pay_run_id"] == run["id"]
    assert len(smtp) == 2
    # asked again (the app's own look, an administrator's window): nothing more
    assert stub_emails.run_due(db_session, day)["ran"] is False
    assert client.post("/api/payroll/stub-emails/run-due").json()["ran"] is False
    assert len(smtp) == 2
    sched = client.get(f"/api/payroll/{run['id']}/stub-emails").json()["schedule"]
    assert sched["status"] == "done" and sched["note"] == "2 sent."
    row = db_session.query(PayStubEmail).filter_by(pay_run_id=run["id"]).first()
    assert row.trigger == "scheduled" and row.sent_by == "scheduled run"


def test_send_now_before_the_day_leaves_the_scheduled_send_nothing_to_do(
    client, db_session, staff, smtp, fake_pdf
):
    run, pay_date = _future_run(client, staff)
    _schedule(client, run["id"])
    _send(client, run["id"])
    got = stub_emails.run_due(db_session, pay_date)
    assert got["runs"][0]["sent"] == 0 and len(smtp) == 2


def test_the_app_closed_on_the_day_sends_when_it_is_next_opened(
    client, db_session, staff, smtp, fake_pdf
):
    run, pay_date = _future_run(client, staff)
    _schedule(client, run["id"])
    late = pay_date - timedelta(days=1) + timedelta(days=stub_emails.LATE_DAYS)
    assert stub_emails.run_due(db_session, late)["runs"][0]["sent"] == 2


def test_too_long_after_the_day_nothing_is_sent_and_the_run_says_so(
    client, db_session, staff, smtp, fake_pdf
):
    run, pay_date = _future_run(client, staff)
    _schedule(client, run["id"])
    late = pay_date + timedelta(days=stub_emails.LATE_DAYS)
    got = stub_emails.run_due(db_session, late)
    assert got["runs"] == [{"pay_run_id": run["id"], "status": "missed"}]
    assert smtp == []
    sched = client.get(f"/api/payroll/{run['id']}/stub-emails").json()["schedule"]
    assert sched["status"] == "missed" and "Send now" in sched["note"]
    seen = client.get("/api/payroll/stub-emails").json()
    assert [s["pay_run_id"] for s in seen["scheduled"]] == [run["id"]]
    # a person can still send it
    assert _send(client, run["id"]).json()["sent"] == 2


def test_a_paused_scheduled_send_waits_and_goes_when_resumed(
    client, db_session, staff, smtp, fake_pdf
):
    run, pay_date = _future_run(client, staff)
    _schedule(client, run["id"])
    day = pay_date - timedelta(days=1)
    client.put("/api/settings", json={"auto_email_pause_pay_stubs": "true"})
    assert stub_emails.run_due(db_session, day)["reason"] == "paused"
    assert smtp == []
    client.put("/api/settings", json={"auto_email_pause_pay_stubs": "false"})
    assert (
        stub_emails.run_due(db_session, day + timedelta(days=1))["runs"][0]["sent"] == 2
    )


def test_a_scheduled_send_waits_for_email_to_be_set_up(
    client, db_session, staff, fake_pdf
):
    run, pay_date = _future_run(client, staff)
    _schedule(client, run["id"])
    got = stub_emails.run_due(db_session, pay_date)
    assert got["reason"] == "no_smtp"
    assert db_session.query(PayStubEmailSchedule).one().status == "scheduled"


def test_a_voided_runs_schedule_sends_nothing(
    client, db_session, staff, smtp, fake_pdf
):
    run, pay_date = _future_run(client, staff)
    _schedule(client, run["id"])
    r = client.post(f"/api/payroll/{run['id']}/void", params={"confirm": "true"})
    assert r.status_code == 200, r.text
    stub_emails.run_due(db_session, pay_date)
    assert smtp == []
    assert db_session.query(PayStubEmailSchedule).one().status == "missed"


def test_a_schedule_another_process_claimed_is_left_to_it(
    client, db_session, staff, smtp, fake_pdf
):
    run, pay_date = _future_run(client, staff)
    _schedule(client, run["id"])
    sched = db_session.query(PayStubEmailSchedule).one()
    sched.status = "sending"
    sched.ran_at = stub_emails._now()
    db_session.commit()
    assert stub_emails.run_due(db_session, pay_date)["ran"] is False
    assert smtp == []
    # a claim that never finished is picked up again
    sched.ran_at = stub_emails._now() - stub_emails.STALE_CLAIM - timedelta(minutes=1)
    db_session.commit()
    assert stub_emails.run_due(db_session, pay_date)["runs"][0]["sent"] == 2


def test_the_apps_own_look_sends_what_is_due_once_someone_has_signed_in(
    client, db_session, staff, smtp, fake_pdf, monkeypatch
):
    from app.services import scheduler

    run, pay_date = _future_run(client, staff)
    _schedule(client, run["id"])
    day = pay_date - timedelta(days=1)
    # a company that asks for a sign-in, and nobody has yet: nothing
    monkeypatch.setattr(scheduler, "_signed_in_as", None)
    monkeypatch.setattr(scheduler, "needs_sign_in", lambda db: True)
    assert stub_emails.run_once(today=lambda: day) is None
    assert smtp == []
    # signed in: it goes, in that person's name
    monkeypatch.setattr(scheduler, "_signed_in_as", "pat.admin")
    got = stub_emails.run_once(today=lambda: day)
    assert got["runs"][0]["sent"] == 2 and len(smtp) == 2
    db_session.expire_all()
    rows = db_session.query(PayStubEmail).filter_by(pay_run_id=run["id"]).all()
    assert {r.sent_by for r in rows} == {"pat.admin"}
    entry = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == stub_emails.AUDIT_ACTION)
        .one()
    )
    assert entry.new_values["trigger"] == "scheduled"
    # and a look that fails says so in the log and raises nothing
    monkeypatch.setattr(stub_emails, "run_due", lambda *a, **k: 1 / 0)
    assert stub_emails.run_once(today=lambda: day) is None


def test_the_apps_own_look_waits_for_a_sign_in_and_is_off_in_tests(monkeypatch):
    import os

    from app.services import scheduler

    assert os.environ.get(scheduler.ENV_SWITCH) in ("0", "false", "off", "no")
    assert stub_emails.start() is None
    source = (ROOT / "app/services/stub_emails.py").read_text(encoding="utf-8")
    run_once = source[
        source.index("def run_once") : source.index("async def _keep_sending")
    ]
    assert "scheduler.needs_sign_in(db)" in run_once
    main = (ROOT / "app/main.py").read_text(encoding="utf-8")
    assert (
        "_stub_emails.start()" in main and "_scheduler.stop(_stub_email_task)" in main
    )


# ---------------------------------------------------------------------------
# Where the secrets do not go
# ---------------------------------------------------------------------------


def test_no_secret_reaches_a_log_an_audit_row_an_email_or_an_answer(
    client, db_session, staff, smtp, fake_pdf, caplog
):
    """One run with both rules, a failure, a skip, a retry and a scheduled
    send; then everything that was written or answered is searched for the
    derived password, the own password and the last four."""
    own_word = made_up.password()
    run_id = staff["run"]["id"]
    answers = []

    def keep(r):
        answers.append(r.text)
        return r

    with caplog.at_level(logging.DEBUG):
        keep(
            client.put(
                f"/api/employees/{staff['lee']['id']}",
                json={"stub_password_mode": "own", "stub_password": own_word},
            )
        )
        keep(client.get(f"/api/payroll/{run_id}/stub-emails"))
        smtp.fail_for.add("pat@example.com")
        keep(_send(client, run_id))
        smtp.fail_for.clear()
        keep(_send(client, run_id))
        keep(_send(client, run_id, again=True))
        keep(client.get(f"/api/payroll/{run_id}/stub-emails"))
        keep(client.get("/api/payroll/stub-emails"))
        future, pay_date = _future_run(client, staff)
        keep(_schedule(client, future["id"]))
        stub_emails.run_due(db_session, pay_date)
        keep(client.get(f"/api/payroll/{future['id']}/stub-emails"))
        keep(client.get("/api/email-log"))
        keep(client.get("/api/audit", params={"table_name": "pay_runs"}))
        keep(client.get("/api/audit", params={"table_name": "pay_stub_emails"}))
    assert staff["password"]["pat"] in fake_pdf and own_word in fake_pdf

    passwords = [staff["password"]["pat"], staff["password"]["lee"], own_word]
    fours = list(staff["four"].values())

    def clean(what, blob, digits=True):
        for secret in passwords + (fours if digits else []):
            assert secret not in blob, f"{what} holds a secret"

    # every answer of the feature's own routes, and the logs they can read
    clean("an API answer", "\n".join(answers[1:]))
    clean("the employee answer", answers[0], digits=False)  # last four is its own field
    # log lines
    clean("a log line", "\n".join(r.getMessage() for r in caplog.records), digits=False)
    clean("a log line", caplog.text, digits=False)
    # the emails: subject, body, file name
    assert len(smtp) >= 5
    for _, message in smtp:
        name, _data = _attachment(message)
        clean("an email", _subject(message) + _body(message) + name)
    # the emails log
    logs = db_session.query(EmailLog).filter(EmailLog.entity_type == "pay_stub").all()
    assert logs
    clean(
        "the emails log",
        json.dumps(
            [[l.recipient, l.subject, l.error_message, l.cc, l.bcc] for l in logs]
        ),
    )
    # the audit log: the run's entries and the rows of the two tables
    rows = (
        db_session.query(AuditLog)
        .filter(
            AuditLog.table_name.in_(
                ("pay_runs", "pay_stub_emails", "pay_stub_email_schedules")
            )
        )
        .all()
    )
    sends = [r for r in rows if r.action == stub_emails.AUDIT_ACTION]
    assert len(sends) == 4
    clean(
        "an audit row",
        json.dumps(
            [[r.old_values, r.new_values, r.changed_fields] for r in rows], default=str
        ),
    )
    # the rows kept
    kept = db_session.execute(text("SELECT * FROM pay_stub_emails")).all()
    kept += db_session.execute(text("SELECT * FROM pay_stub_email_schedules")).all()
    clean("a kept row", json.dumps([list(r) for r in kept], default=str))


def test_the_sends_are_in_the_audit_log(client, db_session, staff, smtp, fake_pdf):
    _send(client, staff["run"]["id"])
    entry = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == stub_emails.AUDIT_ACTION)
        .one()
    )
    assert entry.table_name == "pay_runs" and entry.record_id == staff["run"]["id"]
    values = entry.new_values
    assert values["trigger"] == "now" and values["sent"] == 2
    assert {e["employee"] for e in values["employees"]} == {
        "Pat Worker",
        "Lee O'Neil-Park",
    }
    assert {e["password_rule"] for e in values["employees"]} == {"default"}
    assert entry.username


def test_the_new_tables_are_hr_rows_in_the_audit_log(
    client, db_session, staff, smtp, fake_pdf
):
    from app.services.audit_redaction import HR_TABLES

    assert {"pay_stub_emails", "pay_stub_email_schedules"} <= HR_TABLES
    _send(client, staff["run"]["id"])
    reader = _signed_in(db_session, ROLE_ACCOUNTANT)
    seen = reader.get("/api/audit", params={"limit": 500})
    assert seen.status_code == 200, seen.text
    assert (
        "pay_stub_emails" not in seen.text and stub_emails.AUDIT_ACTION not in seen.text
    )


def test_the_email_template_is_given_nothing_secret_to_print(
    client, db_session, staff, smtp, fake_pdf
):
    """An administrator may edit the words; whatever they write, the
    template has no amount, digit or password to reach."""
    context = stub_emails.template_context(
        db_session.get(Employee, staff["pat"]["id"]),
        db_session.get(stub_emails.PayRun, staff["run"]["id"]),
        {"company_name": "Example Co"},
        "default",
    )
    assert set(context) == {
        "employee_first_name",
        "employee_name",
        "pay_date",
        "period_start",
        "period_end",
        "password_hint",
        "company",
    }
    assert staff["four"]["pat"] not in json.dumps(context, default=str)
    client.get("/api/email-templates")  # seeds the default
    tpl = (
        db_session.query(EmailTemplate).filter_by(name=stub_emails.TEMPLATE_NAME).one()
    )
    assert tpl.template_type == "pay_stub"
    tpl.subject_template = (
        "Stub {{ pay_date | fdate }} {{ ssn_last_four }} {{ password }}"
    )
    tpl.body_template = (
        "<p>{{ employee_name }} {{ ssn }} {{ net_pay }} {{ gross_pay }} "
        "{{ stub_password }} {{ password }}</p><p>{{ password_hint }}</p>"
    )
    db_session.commit()
    _send(client, staff["run"]["id"])
    message = smtp[0][1]
    assert _subject(message) == "Stub Oct 02, 2026"
    assert staff["four"]["pat"] not in _body(message)
    assert "Pat Worker" in _body(message)


def test_the_default_words_hold_no_figure_digit_or_password():
    words = stub_emails.TEMPLATE_SUBJECT + stub_emails.TEMPLATE_BODY
    for name in ("net", "gross", "rate", "amount", "ssn", "password }}", "$"):
        assert name not in words.replace("password_hint", "").lower()


def test_a_template_that_cannot_be_rendered_fails_the_send_in_a_sentence(
    client, db_session, staff, smtp, fake_pdf
):
    client.get("/api/email-templates")
    tpl = (
        db_session.query(EmailTemplate).filter_by(name=stub_emails.TEMPLATE_NAME).one()
    )
    tpl.body_template = "{% if %}"
    db_session.commit()
    got = _send(client, staff["run"]["id"]).json()
    assert got["failed"] == 2 and smtp == []
    assert got["results"][0]["reason"] == stub_emails.TEMPLATE_BROKEN


def test_send_test_renders_the_pay_stub_template(client, db_session, smtp):
    templates = client.get("/api/email-templates").json()
    tpl = next(t for t in templates if t["name"] == stub_emails.TEMPLATE_NAME)
    r = client.post(f"/api/email-templates/{tpl['id']}/send-test")
    assert r.status_code == 200, r.text
    assert "first four letters of your last name" in _body(smtp[0][1])


# ---- Preview in the template's editor (the 2.35.0 gate) ---------------------


def _preview(who, **more):
    """What the editor's Preview button asks: the words typed, by name."""
    body = {
        "template_name": stub_emails.TEMPLATE_NAME,
        "template_type": stub_emails.TEMPLATE_TYPE,
        "subject_template": stub_emails.TEMPLATE_SUBJECT,
        "body_template": stub_emails.TEMPLATE_BODY,
        **more,
    }
    return who.post("/api/email-templates/preview", json=body)


def test_the_pay_stub_template_previews_with_a_made_up_employee(
    client, db_session, staff, smtp, fake_pdf
):
    """The words a send would write, for nobody real: no invoice is asked
    for, nothing is sent, locked or written."""
    rows = (
        db_session.query(EmailLog).count(),
        db_session.query(PayStubEmail).count(),
        db_session.query(EmailTemplate).count(),
    )
    r = _preview(client)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["subject"] == "Your pay stub for Mar 13, 2026"
    assert "<p>Hello Test,</p>" in got["html_body"]
    assert stub_password.EMPLOYEE_HINT[stub_password.DEFAULT] in got["html_body"]
    assert got["resolved_to_nothing"] == [] and got["unavailable"] == []
    assert got["conditional"] == []
    # the same words the real send writes for the same context
    context = stub_emails.template_context(
        Employee(first_name="Test", last_name="Employee"),
        SimpleNamespace(
            pay_date=date(2026, 3, 13),
            period_start=date(2026, 3, 1),
            period_end=date(2026, 3, 14),
        ),
        get_all_settings(db_session),
        stub_password.DEFAULT,
    )
    assert stub_emails.render_email(db_session, context) == (
        got["subject"],
        got["html_body"],
    )
    # nobody's record is in it, and no password
    said = r.text
    for word in ("Pat", "Worker", "Lee", "Neil", "example.com"):
        assert word not in said, word
    for key in ("pat", "lee"):
        assert staff["four"][key] not in said
        assert staff["password"][key] not in said
    assert smtp == [] and fake_pdf == []
    assert rows == (
        db_session.query(EmailLog).count(),
        db_session.query(PayStubEmail).count(),
        db_session.query(EmailTemplate).count(),
    )


def test_the_preview_says_how_the_password_is_formed_under_each_rule(client):
    hints = stub_password.EMPLOYEE_HINT
    assert set(hints) == set(stub_password.MODES)
    for rule in stub_password.MODES:
        got = _preview(client, password_rule=rule).json()
        assert f"<p>{hints[rule]}</p>" in got["html_body"], rule
        for other in set(hints) - {rule}:
            assert hints[other] not in got["html_body"]
    assert "first four letters of your last name" in hints[stub_password.DEFAULT]
    assert "your employer gave you" in hints[stub_password.OWN]
    r = _preview(client, password_rule="neither")
    assert r.status_code == 400 and r.json()["detail"] == stub_password.MODE_INVALID


def test_the_preview_shows_what_is_typed_and_has_no_password_to_show(
    client, db_session
):
    """The words typed, unsaved, through the send's own context: a name
    that would print a password, a digit or a figure is a blank, and the
    preview says which."""
    word = made_up.password()
    four = _last_four()
    _employee(
        client,
        "Test",
        "Employee",
        ssn_last_four=four,
        stub_password_mode="own",
        stub_password=word,
    )
    r = _preview(
        client,
        password_rule="own",
        subject_template="Stub {{ pay_date | fdate }} {{ password }}",
        body_template=(
            "<p>{{ employee_name }} {{ ssn_last_four }} {{ stub_password }} "
            "{{ net_pay }} {{ pay_url }}</p><p>{{ password_hint }}</p>"
        ),
    )
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["subject"].strip() == "Stub Mar 13, 2026"
    assert got["html_body"] == (
        "<p>Test Employee    </p>"
        f"<p>{stub_password.EMPLOYEE_HINT[stub_password.OWN]}</p>"
    )
    assert word not in r.text and four not in r.text
    blank = {"password", "ssn_last_four", "stub_password", "net_pay", "pay_url"}
    assert set(got["unavailable"]) == blank and got["conditional"] == []
    # the saved template is as it was
    client.get("/api/email-templates")
    tpl = (
        db_session.query(EmailTemplate).filter_by(name=stub_emails.TEMPLATE_NAME).one()
    )
    assert tpl.body_template == stub_emails.TEMPLATE_BODY
    broken = _preview(client, body_template="{% if %}")
    assert broken.status_code == 400
    assert "could not be rendered" in broken.json()["detail"]


def test_a_preview_by_type_alone_needs_no_invoice(client):
    """The gate's find: the route answered "Choose an invoice to preview
    against." for the pay stub template."""
    for named in (
        {"template_name": stub_emails.TEMPLATE_NAME, "template_type": ""},
        {"template_name": "", "template_type": stub_emails.TEMPLATE_TYPE},
    ):
        r = _preview(client, **named)
        assert r.status_code == 200, r.text
        assert "Hello Test" in r.json()["html_body"]


@pytest.mark.parametrize("role", [ROLE_BOOKKEEPER, ROLE_ACCOUNTANT, ROLE_READONLY])
def test_the_preview_is_an_administrators(client, db_session, role):
    """As every template's preview is (2.34.1); a Bookkeeper who may run
    payroll is not an administrator of the templates either."""
    r = _preview(_signed_in(db_session, role))
    assert r.status_code == 403, r.text
    assert "Hello" not in r.text and "password is" not in r.text
    grant = {"allow_payroll": True} if role == ROLE_BOOKKEEPER else {}
    if role != ROLE_ACCOUNTANT:
        token = _bearer(_mint(client, f"agent-{role}", role=role, **grant)["token"])
        r = _preview(token)
        assert r.status_code == 403, r.text
        assert "Hello" not in r.text and "password is" not in r.text


def test_send_test_and_the_preview_use_the_same_made_up_employee(
    client, db_session, smtp
):
    templates = client.get("/api/email-templates").json()
    tpl = next(t for t in templates if t["name"] == stub_emails.TEMPLATE_NAME)
    assert client.post(f"/api/email-templates/{tpl['id']}/send-test").status_code == 200
    got = _preview(client).json()
    assert _subject(smtp[0][1]) == got["subject"]
    assert "Hello Test," in _body(smtp[0][1])


# ---------------------------------------------------------------------------
# The lock: AES-256, and the same pages (these render a real PDF)
# ---------------------------------------------------------------------------


def _text_and_streams(reader):
    return (
        [p.extract_text() for p in reader.pages],
        [p.get_contents().get_data() for p in reader.pages],
    )


def test_the_locked_stub_opens_with_the_password_to_the_same_pages(
    client, db_session, staff, smtp
):
    pypdf = pytest.importorskip("pypdf")
    stub_id = _stub_of(staff["run"], staff["pat"]["id"])
    plain = client.get(f"/api/payroll/{staff['run']['id']}/paystub/{stub_id}")
    assert plain.status_code == 200 and plain.content.startswith(b"%PDF")
    assert _send(client, staff["run"]["id"]).json()["sent"] == 2
    pat = next(m for to, m in smtp if to == ["pat@example.com"])
    name, locked = _attachment(pat)
    assert name.endswith(".pdf") and locked.startswith(b"%PDF")
    assert locked != plain.content

    reader = pypdf.PdfReader(io.BytesIO(locked))
    assert reader.is_encrypted
    # AES-256: the standard security handler, revision 6, AESV3 with a
    # 256-bit key, for the text and the streams alike
    handler = reader.trailer["/Encrypt"]
    assert (handler["/V"], handler["/R"], handler["/Length"]) == (5, 6, 256)
    assert handler["/CF"]["/StdCF"]["/CFM"] == "/AESV3"
    assert handler["/StmF"] == "/StdCF" and handler["/StrF"] == "/StdCF"
    # locked: not readable without the password, nor with a wrong one
    with pytest.raises(Exception):
        pypdf.PdfReader(io.BytesIO(locked)).pages[0].extract_text()
    assert not pypdf.PdfReader(io.BytesIO(locked)).decrypt(staff["password"]["lee"])
    assert b"Pat Worker" not in locked

    assert reader.decrypt(staff["password"]["pat"])
    before = pypdf.PdfReader(io.BytesIO(plain.content))
    assert len(reader.pages) == len(before.pages) >= 1
    text_after, streams_after = _text_and_streams(reader)
    text_before, streams_before = _text_and_streams(before)
    assert text_after == text_before and "Pat Worker" in text_before[0]
    # and the pages' own content, byte for byte
    assert streams_after == streams_before
    assert [p.mediabox for p in reader.pages] == [p.mediabox for p in before.pages]


def test_lock_pdf_takes_a_password_of_the_employees_own(client, staff):
    pypdf = pytest.importorskip("pypdf")
    stub_id = _stub_of(staff["run"], staff["pat"]["id"])
    plain = client.get(f"/api/payroll/{staff['run']['id']}/paystub/{stub_id}").content
    word = made_up.password()
    reader = pypdf.PdfReader(io.BytesIO(pdf_lock.lock_pdf(plain, word)))
    assert reader.decrypt(word)
    assert len(reader.pages) == len(pypdf.PdfReader(io.BytesIO(plain)).pages)


def test_a_lock_that_fails_names_no_password():
    word = made_up.password()
    with pytest.raises(pdf_lock.PdfLockError) as caught:
        pdf_lock.lock_pdf(b"not a pdf", word)
    assert word not in str(caught.value) and caught.value.__cause__ is None
    with pytest.raises(pdf_lock.PdfLockError):
        pdf_lock.lock_pdf(b"%PDF-1.7", "")


def test_the_stub_pdf_button_is_the_same_function_the_email_uses():
    exports = (ROOT / "app/routes/payroll/exports.py").read_text(encoding="utf-8")
    assert "pdf, name = paystub_pdf_file(db, stub)" in exports
    service = (ROOT / "app/services/stub_emails.py").read_text(encoding="utf-8")
    assert "paystub_pdf_file(db, stub)" in service
    # nothing of the stub's template or renderer is touched by the lock
    lock = (ROOT / "app/services/pdf_lock.py").read_text(encoding="utf-8")
    assert "paystub" not in lock and "weasyprint" not in lock.lower()


# ---------------------------------------------------------------------------
# Packaging
# ---------------------------------------------------------------------------


def test_pypdf_is_required_and_named_in_both_bundles():
    req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    line = next(l for l in req.splitlines() if l.startswith("pypdf"))
    assert ">=" in line and "<" in line
    for spec in (
        "packaging/windows/SlowBooksPro.spec",
        "packaging/macos/SlowBooksPro-mac.spec",
    ):
        source = (ROOT / spec).read_text(encoding="utf-8")
        assert (
            '"pypdf",' in source and '"pypdf._crypt_providers._cryptography",' in source
        )
    launcher = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    assert "pdf_lock.lock_pdf(pdf, word)" in launcher


def test_the_lock_uses_the_cryptography_package_the_app_already_requires():
    pytest.importorskip("pypdf")
    from pypdf._crypt_providers import crypt_provider

    assert crypt_provider[0] == "cryptography"


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------


# (the dialog's own logic is tests/js/stub_emails_1950.test.cjs, which
# tests/test_js_node_suites.py runs)


def test_the_window_has_the_button_the_settings_and_the_script():
    js = ROOT / "app" / "static" / "js"
    index = (ROOT / "index.html").read_text(encoding="utf-8")
    assert '<script src="/static/js/stub_emails.js"></script>' in index
    payroll = (js / "payroll.js").read_text(encoding="utf-8")
    assert (
        "StubEmails.open(${run.id})" in payroll and ">Email stubs</button>" in payroll
    )
    assert "run.status === 'processed' && typeof StubEmails" in payroll
    assert "StubEmails.checkDue()" in (js / "app.js").read_text(encoding="utf-8")
    settings = (js / "settings.js").read_text(encoding="utf-8")
    section = settings[settings.index('id="settings-pay-stub-emails"') :]
    section = section[: section.index('id="settings-payroll-accounts"')]
    for name in ("pay_stub_email_days_before", "auto_email_pause_pay_stubs"):
        assert f'name="{name}"' in section
    # the rule and what the lock is for, in words, and no example password
    assert "first four letters" in section and "last four digits" in section
    assert "can be guessed by someone determined" in section
    # no page script ever holds or shows a password it was sent
    dialog = (js / "stub_emails.js").read_text(encoding="utf-8")
    assert "stub_password" not in dialog and "ssn" not in dialog.lower()


# ---------------------------------------------------------------------------
# The accountant's copy, Activity, and a changed payroll key
# ---------------------------------------------------------------------------


def test_the_accountants_copy_carries_no_password_and_no_waiting_send(tmp_path):
    import sqlite3

    from app.services.accountants_copy import _strip_owner

    db = tmp_path / "copy.db"
    con = sqlite3.connect(db)
    con.executescript(
        "CREATE TABLE employees (id INTEGER PRIMARY KEY, stub_password_mode TEXT, "
        "stub_password_enc TEXT);"
        "CREATE TABLE pay_stub_email_schedules (id INTEGER PRIMARY KEY, "
        "pay_run_id INTEGER, send_on TEXT, status TEXT);"
        "CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT);"
        "CREATE TABLE audit_log (id INTEGER PRIMARY KEY, table_name TEXT, "
        "old_values TEXT, new_values TEXT);"
    )
    con.execute(
        "INSERT INTO employees VALUES (1, 'own', ?)",
        ("v1:" + secrets.token_urlsafe(40),),
    )
    con.execute(
        "INSERT INTO pay_stub_email_schedules VALUES (1, 1, '2026-10-01', 'scheduled')"
    )
    con.execute(
        "INSERT INTO audit_log VALUES (1, 'employees', NULL, ?)",
        (json.dumps({"stub_password_enc": "v1:left-from-an-old-row"}),),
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
    assert con.execute(
        "SELECT stub_password_mode, stub_password_enc FROM employees"
    ).fetchone() == ("own", None)
    assert con.execute("SELECT COUNT(*) FROM pay_stub_email_schedules").fetchone() == (
        0,
    )
    assert "v1:" not in con.execute("SELECT new_values FROM audit_log").fetchone()[0]
    con.close()


def test_activity_says_the_password_changed_and_never_a_value():
    from app.services.activity import _FIELD_WORDS, _PRIVATE_FIELDS

    assert "stub_password_enc" in _PRIVATE_FIELDS
    assert _FIELD_WORDS["stub_password_enc"] == "Pay stub password"
    assert _FIELD_WORDS["stub_password_mode"] == "Pay stub password rule"


def test_a_changed_payroll_key_rewraps_the_password(client, db_session, monkeypatch):
    from app.services import encryption

    word = made_up.password()
    emp = _employee(client, stub_password_mode="own", stub_password=word)
    before = _stored(db_session, emp["id"])[1]
    old = encryption._fernets[0]
    new = encryption._derive_fernet(secrets.token_urlsafe(24))
    monkeypatch.setattr(encryption, "_fernets", [new, old])
    encryption.rewrap_all(db_session)
    db_session.commit()
    db_session.expire_all()
    after = _stored(db_session, emp["id"])[1]
    assert after != before and word not in after
    # the new key alone now opens it
    monkeypatch.setattr(encryption, "_fernets", [new])
    assert stub_password.password_for(db_session.get(Employee, emp["id"])) == word
