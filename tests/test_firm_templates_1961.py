"""Template companies and many companies from a spreadsheet, on an install
with a firm profile (#1961, stages 2 and 3 together).

A firm person has no password in a company, so their standing in another
company is their firm row there: active, with the administrator's role, in
a company that is the firm's, while their firm sign-in is still good. A new
company made from a template starts like any other of the firm's: with the
firm's staff in it and its own firm id setting, never the template's."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.settings import Settings
from app.models.users import User
from app.routes import companies as companies_routes
from app.routes import firm as firm_routes
from app.services import company_bulk, company_template, firm_companies, firm_store
from app.services import firm_users
from tests import firm_1961

THREE = ("Alpha Hardware", "Bravo Food Pantry", "Cedar Dental")


@pytest.fixture
def install(tmp_path, monkeypatch):
    with firm_1961.host(tmp_path, monkeypatch, companies=THREE) as made:
        yield made
        firm_companies.forget_runs()


def _in(install, username, filename=None):
    """A firm person signed in, and in ``filename`` (else their first)."""
    client = TestClient(app)
    r = client.post(
        "/api/auth/firm/login",
        json={"username": username, "password": install.passwords[username]},
    )
    assert r.status_code == 200, r.text
    if filename:
        r = client.post("/api/auth/company", json={"file": filename})
        assert r.status_code == 200, r.text
    return client


def _session_of(username):
    """What a firm sign-in's session carries, as the sign-in writes it."""
    record = firm_store.person(username)
    return {
        firm_users.SESSION_USER_KEY: username,
        firm_users.SESSION_VERSION_KEY: int(record.get("session_version") or 0),
        firm_users.SESSION_FIRM_KEY: firm_store.firm_id(),
    }


def _set_row(install, filename, username, **changes):
    with firm_1961.company(install, filename) as db:
        row = db.query(User).filter_by(username=username).one()
        for key, value in changes.items():
            setattr(row, key, value)
        db.commit()


def _setting(install, filename, key):
    with firm_1961.company(install, filename) as db:
        row = db.query(Settings).filter_by(key=key).first()
        return None if row is None else row.value


def _offered(client):
    r = client.get("/api/companies/templates")
    assert r.status_code == 200, r.text
    return {c["file"] for c in r.json()}


def _make(client, name, template):
    return client.post("/api/companies", json={"name": name, "template": template})


def test_a_firm_administrator_starts_a_company_from_another_firm_company(install):
    alpha, bravo, cedar = install.files
    client = _in(install, "morgan", alpha)
    assert _offered(client) == {alpha, bravo, cedar}
    r = _make(client, "Juniper Row Bakery", bravo)
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["template"] == {"name": "Bravo Food Pantry", "file": bravo}
    new = made["file"]
    # like any other company of the firm: the firm's staff, with their firm
    # roles, and no password of its own for any of them
    assert [
        (u[0], u[1], u[2], u[3], u[4]) for u in firm_1961.users_of(install, new)
    ] == [
        ("lee", "firm", "bookkeeper", True, "!"),
        ("morgan", "firm", "admin", True, "!"),
    ]
    # ...and it is the firm's by its own setting
    assert _setting(install, new, "firm_id") == firm_store.firm_id()
    # the firm's own log has both names; the new company's log has neither
    # the other company's name nor its file
    (line,) = [
        entry
        for entry in firm_store.audit_lines()
        if entry["action"] == "company started from another"
    ]
    assert (line["actor"], line["subject"]) == ("morgan", new)
    assert line["details"] == {
        "company": "Juniper Row Bakery",
        "started_from": "Bravo Food Pantry",
        "started_from_file": bravo,
    }
    from app.models.audit import AuditLog

    with firm_1961.company(install, new) as db:
        (row,) = db.query(AuditLog).filter_by(table_name="company").all()
        assert row.new_values["started_from"] == "another company"
        assert "Bravo" not in str(row.new_values) and bravo not in str(row.new_values)
    # so the every-company actions reach it as they reach the others
    firm_store.add_person("morgan", "kim", "Kim Osei", "accountant")
    run = firm_companies.person_run("morgan", "kim", firm_companies.ADD)
    firm_companies.wait(run)
    out = firm_companies.progress(run, "morgan")
    assert {r["file"]: r["outcome"] for r in out["results"]} == {
        alpha: "done",
        bravo: "done",
        cedar: "done",
        new: "done",
    }


def test_a_firm_administrator_brings_the_bank_rules_and_memorized_entries(install):
    """The two choices go the firm administrator's way exactly as Start from
    does: by their firm row in the template company."""
    from datetime import date
    from decimal import Decimal

    from app.models.accounts import Account
    from app.models.bank_rules import BankRule
    from app.models.memorized import (
        KIND_JOURNAL,
        MODE_AUTO,
        MemorizedTransaction,
        MemorizedTransactionLine,
    )

    alpha, bravo, _cedar = install.files
    with firm_1961.company(install, bravo) as db:
        first, second = db.query(Account).order_by(Account.id).limit(2).all()
        db.add(BankRule(name="Fees", pattern="SERVICE FEE", account_id=first.id))
        db.add(BankRule(name="Nothing to set", pattern="HARBOR", vendor_id=3))
        entry = MemorizedTransaction(
            kind=KIND_JOURNAL,
            name="Month-end accrual",
            mode=MODE_AUTO,
            frequency="monthly",
            interval=1,
            start_date=date(2025, 1, 15),
            next_date=date(2025, 2, 15),
            anchor_day=15,
            entered_count=1,
        )
        entry.lines = [
            MemorizedTransactionLine(
                line_order=0, account_id=first.id, debit=Decimal("10.00")
            ),
            MemorizedTransactionLine(
                line_order=1, account_id=second.id, credit=Decimal("10.00")
            ),
        ]
        db.add(entry)
        db.commit()
        on_control = {
            a.id for a in (first, second) if str(a.account_number) in ("1100", "2000")
        }
    assert not on_control  # the entry is one the journal form takes

    body = {
        "name": "Juniper Row Bakery",
        "template": bravo,
        "copy_bank_rules": True,
        "copy_memorized_transactions": True,
    }
    # a firm bookkeeper is not an administrator of the template
    lee = _in(install, "lee", alpha)
    assert lee.post("/api/companies", json=body).status_code == 403

    client = _in(install, "morgan", alpha)
    r = client.post("/api/companies", json=body)
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["summary"] == (
        "1 bank rule (1 left out: without a vendor, customer or job it would "
        "do nothing). 1 memorized journal entry, paused."
    )
    with firm_1961.company(install, made["file"]) as db:
        rule = db.query(BankRule).one()
        assert (rule.name, rule.vendor_id) == ("Fees", None)
        mem = db.query(MemorizedTransaction).one()
        assert (mem.mode, mem.is_active, mem.entered_count) == ("remind", False, 0)
        assert mem.next_date >= date.today()
        assert len(mem.lines) == 2

    # a firm administrator whose row in the template is not an
    # administrator's brings nothing
    _set_row(install, bravo, "morgan", role="bookkeeper")
    body["name"] = "Alder Street Toys"
    r = client.post("/api/companies", json=body)
    assert r.status_code == 403, r.text
    assert r.json()["detail"] == company_template.TEMPLATE_NOT_YOURS


def test_the_templates_firm_id_is_never_copied(install):
    alpha = install.files[0]
    assert "firm_id" in company_template.NEVER_COPIED_SETTINGS
    assert _setting(install, alpha, "firm_id") == firm_store.firm_id()
    with firm_1961.company(install, alpha) as db:
        snapshot = company_template.read_template(db, name="Alpha Hardware", file=alpha)
    assert "firm_id" not in snapshot.settings
    assert "users" not in snapshot.tables


def test_the_role_in_the_other_company_decides(install):
    alpha, bravo, cedar = install.files
    # an administrator of the firm, but a bookkeeper in Bravo and turned
    # off in Cedar
    _set_row(install, bravo, "morgan", role="bookkeeper")
    _set_row(install, cedar, "morgan", is_active=False)
    client = _in(install, "morgan", alpha)
    assert _offered(client) == {alpha}
    for filename in (bravo, cedar):
        r = _make(client, "Juniper Row Bakery", filename)
        assert (r.status_code, r.json()["detail"]) == (
            403,
            company_template.TEMPLATE_NOT_YOURS,
        )
    session = _session_of("morgan")
    assert companies_routes._firm_admin_there(session, alpha) is True
    assert companies_routes._firm_admin_there(session, bravo) is False
    assert companies_routes._firm_admin_there(session, cedar) is False
    # a row past its end date is no standing either
    import datetime

    _set_row(install, alpha, "morgan", expires_on=datetime.date(2000, 1, 1))
    assert companies_routes._firm_admin_there(session, alpha) is False


def test_a_firm_person_who_is_not_an_administrator_there_may_not(install):
    alpha, bravo, _cedar = install.files
    # lee is an administrator in Alpha by that company's row, a bookkeeper
    # in Bravo, and not an administrator of the firm
    _set_row(install, alpha, "lee", role="admin")
    client = _in(install, "lee", alpha)
    assert _offered(client) == {alpha}
    session = _session_of("lee")
    assert companies_routes._firm_admin_there(session, alpha) is True
    assert companies_routes._firm_admin_there(session, bravo) is False
    # and a company is added by a firm administrator, template or not
    for template in (alpha, bravo):
        r = _make(client, "Juniper Row Bakery", template)
        assert (r.status_code, r.json()["detail"]) == (403, firm_routes.FIRM_ADMIN_ONLY)
    assert len(firm_companies.listed()) == 3


def test_turned_off_in_the_directory_is_no_standing_anywhere(install):
    alpha, bravo, _cedar = install.files
    firm_store.add_person("morgan", "pat", "Pat Lindqvist", "admin")
    install.passwords["pat"] = firm_1961.made_up.password()
    firm_store.set_own_password("pat", install.passwords["pat"])
    # a firm administrator: shown their recovery codes, and saved them
    firm_store.make_recovery_codes("pat", saved=True)
    run = firm_companies.person_run("morgan", "pat", firm_companies.ADD)
    firm_companies.wait(run)
    client = _in(install, "pat", alpha)
    session = _session_of("pat")
    assert _offered(client) == set(install.files)
    assert companies_routes._firm_admin_there(session, bravo) is True

    firm_store.update_person("morgan", "pat", is_active=False)
    # the rows in the companies are as they were; the sign-in is not
    assert firm_1961.users_of(install, bravo)[2][:4] == ("pat", "firm", "admin", True)
    assert companies_routes._firm_admin_there(session, bravo) is False
    assert companies_routes._firm_admin_there(session, alpha) is False
    assert client.get("/api/companies/templates").status_code == 401
    assert _make(client, "Juniper Row Bakery", bravo).status_code == 401
    assert len(firm_companies.listed()) == 3
    # a one-time password not yet replaced, and another firm's session,
    # are no standing either
    fresh = _session_of("morgan")
    assert companies_routes._firm_admin_there(fresh, bravo) is True
    assert (
        companies_routes._firm_admin_there(
            {**fresh, firm_users.SESSION_MUST_CHANGE_KEY: True}, bravo
        )
        is False
    )
    assert (
        companies_routes._firm_admin_there(
            {**fresh, firm_users.SESSION_FIRM_KEY: "another-firm"}, bravo
        )
        is False
    )
    assert (
        companies_routes._firm_admin_there(
            {**fresh, firm_users.SESSION_VERSION_KEY: -1}, bravo
        )
        is False
    )


def test_a_company_that_is_not_the_firms_is_not_reached_through_the_firm(install):
    alpha, bravo, cedar = install.files
    # Bravo was never brought into the firm; Cedar carries another firm's id.
    # Morgan's rows are still in both.
    with firm_1961.company(install, bravo) as db:
        db.query(Settings).filter_by(key="firm_id").delete()
        db.commit()
    with firm_1961.company(install, cedar) as db:
        db.query(Settings).filter_by(key="firm_id").one().value = "another-firm"
        db.commit()
    assert firm_1961.users_of(install, bravo)[1][:4] == (
        "morgan",
        "firm",
        "admin",
        True,
    )
    client = _in(install, "morgan", alpha)
    session = _session_of("morgan")
    assert _offered(client) == {alpha}
    for filename in (bravo, cedar):
        assert companies_routes._firm_admin_there(session, filename) is False
        r = _make(client, "Juniper Row Bakery", filename)
        assert (r.status_code, r.json()["detail"]) == (
            403,
            company_template.TEMPLATE_NOT_YOURS,
        )
    # a file that is not a company here at all
    assert companies_routes._firm_admin_there(session, "nothing-here.db") is False
    assert len(firm_companies.listed()) == 3


def _sheet():
    text = company_bulk.blank_sheet_csv() + "Juniper Row Bakery,LLC,Business,January,\n"
    return {"file": ("new.csv", text.encode(), "text/csv")}


def _report_body():
    return {"rows": [{"row": 2, "name": "Juniper Row Bakery", "result": "made"}]}


def test_many_companies_from_a_sheet_are_a_firm_administrators(install):
    alpha = install.files[0]
    # an administrator of the company who is not one of the firm: lee by the
    # company's row, and one of the company's own users
    _set_row(install, alpha, "lee", role="admin")
    lee = _in(install, "lee", alpha)
    password = firm_1961.add_local_user(install, alpha, "owner", role="admin")
    owner = TestClient(app)
    r = owner.post(
        "/api/auth/firm/company-login",
        json={
            "link": firm_store.make_link("morgan", alpha),
            "username": "owner",
            "password": password,
        },
    )
    assert r.status_code == 200, r.text
    for client in (lee, owner):
        assert client.get("/api/auth/status").json()["user"]["role"] == "admin"
        r = client.post("/api/companies/bulk/preview", files=_sheet())
        assert (r.status_code, r.json()["detail"]) == (403, firm_routes.FIRM_ADMIN_ONLY)
        r = client.post("/api/companies/bulk/report", json=_report_body())
        assert (r.status_code, r.json()["detail"]) == (403, firm_routes.FIRM_ADMIN_ONLY)
        r = client.post("/api/companies", json={"name": "Juniper Row Bakery"})
        assert (r.status_code, r.json()["detail"]) == (403, firm_routes.FIRM_ADMIN_ONLY)
    # a firm administrator who is not an administrator of the company in
    # hand is refused as anyone without that role is
    _set_row(install, alpha, "morgan", role="bookkeeper")
    morgan = _in(install, "morgan", alpha)
    assert morgan.post("/api/companies/bulk/preview", files=_sheet()).status_code == 403
    _set_row(install, alpha, "morgan", role="admin")
    morgan = _in(install, "morgan", alpha)
    r = morgan.post("/api/companies/bulk/preview", files=_sheet())
    assert r.status_code == 200, r.text
    assert "Juniper Row Bakery" in r.text
    r = morgan.post("/api/companies/bulk/report", json=_report_body())
    assert r.status_code == 200, r.text
    assert "Juniper Row Bakery" in r.text
    assert len(firm_companies.listed()) == 3
