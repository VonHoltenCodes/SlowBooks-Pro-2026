"""One person into, or out of, every company of the firm in one step
(#1961, stage 2): the run and each company's answer, what is skipped and
why, that a run can be made again, the per-person view and a change in one
company, and the lines each company's audit log and the firm's log get."""

import threading

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.users import User
from app.services import company_file, firm_companies, firm_store
from tests import firm_1961

THREE = ("Alpha Hardware", "Bravo Food Pantry", "Cedar Dental")


@pytest.fixture
def install(tmp_path, monkeypatch):
    with firm_1961.host(tmp_path, monkeypatch, companies=THREE) as made:
        yield made
        firm_companies.forget_runs()


def _signed_in(install, username="morgan"):
    """A firm person at the list of companies: in no company yet."""
    client = TestClient(app)
    r = client.post(
        "/api/auth/firm/login",
        json={"username": username, "password": install.passwords[username]},
    )
    assert r.status_code == 200, r.text
    return client


def _run(client, answer):
    assert answer.status_code == 202, answer.text
    run = answer.json()["run"]
    firm_companies.wait(run)
    r = client.get(f"/api/auth/firm/runs/{run}")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["state"] == "finished" and out["done"] == out["total"]
    return out


def _answers(out):
    return {
        r["file"]: (r["outcome"], r.get("here"), r.get("role")) for r in out["results"]
    }


def _row(install, filename, username):
    with firm_1961.company(install, filename) as db:
        u = db.query(User).filter_by(username=username).first()
        return None if u is None else (u.auth_source, u.role, u.is_active)


def _audit_lines(install, filename, username):
    with firm_1961.company(install, filename) as db:
        user = db.query(User).filter_by(username=username).first()
        if user is None:
            return []
        return [
            (a.action, a.username, a.source)
            for a in db.query(AuditLog)
            .filter_by(table_name="users", record_id=user.id)
            .order_by(AuditLog.id)
            .all()
        ]


def _add_person(client, username, role="accountant", every=False):
    r = client.post(
        "/api/auth/firm/staff",
        json={"username": username, "role": role, "every_company": every},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_a_new_person_is_put_in_every_company_with_the_box_ticked(install):
    morgan = _signed_in(install)
    made = _add_person(morgan, "kim", every=True)
    assert "password" in made and "run_refused" not in made
    firm_companies.wait(made["run"])
    out = morgan.get(f"/api/auth/firm/runs/{made['run']}").json()
    assert out["kind"] == "add" and out["subject"] == "kim"
    assert out["counts"] == {"done": 3, "already": 0, "skipped": 0}
    assert [r["name"] for r in out["results"]] == list(THREE)
    for filename in install.files:
        assert _row(install, filename, "kim") == ("firm", "accountant", True)
        # the company's own audit log has the line, under the administrator
        assert _audit_lines(install, filename, "kim") == [
            ("INSERT", "morgan", "firm staff")
        ]
    line = firm_store.audit_lines(1)[0]
    assert (line["actor"], line["action"], line["subject"]) == (
        "morgan",
        "put in every company",
        "kim",
    )
    assert line["details"] == {
        "role": "the role in the firm",
        "companies": 3,
        "done": 3,
        "already_so": 0,
        "skipped": 0,
    }


def test_without_the_box_a_new_person_is_in_no_company_yet(install):
    morgan = _signed_in(install)
    made = _add_person(morgan, "kim")
    assert "run" not in made
    assert [_row(install, f, "kim") for f in install.files] == [None, None, None]


def test_a_run_made_again_changes_nothing_and_says_so(install):
    morgan = _signed_in(install)
    _add_person(morgan, "kim")
    body = {"action": "add", "role": "readonly"}
    first = _run(morgan, morgan.post("/api/auth/firm/staff/kim/companies", json=body))
    assert first["counts"] == {"done": 3, "already": 0, "skipped": 0}
    again = _run(morgan, morgan.post("/api/auth/firm/staff/kim/companies", json=body))
    assert again["counts"] == {"done": 0, "already": 3, "skipped": 0}
    assert set(_answers(again).values()) == {("already", "in", "readonly")}
    for filename in install.files:
        assert len(_audit_lines(install, filename, "kim")) == 1


def test_a_person_already_in_a_company_keeps_the_role_it_gave_them(install):
    """lee is a bookkeeper in each company; Bravo made them read-only, and
    Cedar took them out."""
    with firm_1961.company(install, install.files[1]) as db:
        db.query(User).filter_by(username="lee").one().role = "readonly"
        db.commit()
    with firm_1961.company(install, install.files[2]) as db:
        db.query(User).filter_by(username="lee").one().is_active = False
        db.commit()
    morgan = _signed_in(install)
    out = _run(
        morgan,
        morgan.post(
            "/api/auth/firm/staff/lee/companies",
            json={"action": "add", "role": "accountant"},
        ),
    )
    assert _answers(out) == {
        install.files[0]: ("already", "in", "bookkeeper"),
        install.files[1]: ("already", "in", "readonly"),
        install.files[2]: ("done", "in", "accountant"),
    }
    assert "turned back on" in out["results"][2]["note"]
    assert _row(install, install.files[2], "lee") == ("firm", "accountant", True)


def test_what_is_skipped_is_named_with_its_reason(install, monkeypatch):
    """A company where one of its own users has the username, one whose
    file is gone, and one that is encrypted and locked: each says so, and
    the others are done."""
    firm_1961.add_local_user(install, install.files[0], "kim")
    (install.dir / "companies" / install.files[1]).rename(
        install.dir / "companies" / "elsewhere.db"
    )
    morgan = _signed_in(install)
    _add_person(morgan, "kim")
    out = _run(
        morgan,
        morgan.post("/api/auth/firm/staff/kim/companies", json={"action": "add"}),
    )
    notes = {r["file"]: (r["outcome"], r.get("note")) for r in out["results"]}
    assert notes == {
        install.files[0]: ("skipped", firm_companies.LOCAL_HAS_NAME),
        install.files[1]: ("skipped", firm_companies.MISSING),
        install.files[2]: ("done", "Added."),
    }
    assert _row(install, install.files[0], "kim") == ("local", "readonly", True)
    assert firm_store.audit_lines(1)[0]["details"]["skipped"] == 2

    # the file is back, but encrypted under a key this install does not hold
    (install.dir / "companies" / "elsewhere.db").rename(
        install.dir / "companies" / install.files[1]
    )
    locked = install.dir / "companies" / install.files[1]
    real = company_file.is_encrypted_file
    monkeypatch.setattr(
        company_file, "is_encrypted_file", lambda p: str(p) == str(locked) or real(p)
    )
    monkeypatch.setattr(company_file, "install_key", lambda: None)
    out = _run(
        morgan,
        morgan.post("/api/auth/firm/staff/kim/companies", json={"action": "add"}),
    )
    notes = {r["file"]: (r["outcome"], r.get("note")) for r in out["results"]}
    assert notes[install.files[1]] == ("skipped", firm_companies.LOCKED)
    assert notes[install.files[2]] == ("already", None)


def test_taking_a_person_out_turns_the_rows_off_and_ends_their_sessions(install):
    lee = _signed_in(install, "lee")
    assert (
        lee.post("/api/auth/company", json={"file": install.files[1]}).status_code
        == 200
    )
    assert lee.get("/api/customers").status_code == 200
    morgan = _signed_in(install)
    out = _run(
        morgan,
        morgan.post("/api/auth/firm/staff/lee/companies", json={"action": "remove"}),
    )
    assert out["counts"] == {"done": 3, "already": 0, "skipped": 0}
    for filename in install.files:
        # turned off, never deleted: the audit trail names the row
        assert _row(install, filename, "lee") == ("firm", "bookkeeper", False)
        assert _audit_lines(install, filename, "lee")[-1] == (
            "UPDATE",
            "morgan",
            "firm staff",
        )
    assert lee.get("/api/customers").status_code == 401
    # signed in again, lee is offered no company
    lee = _signed_in(install, "lee")
    assert lee.get("/api/auth/status").json()["firm"]["companies"] == []
    line = firm_store.audit_lines(1)[0]
    assert line["action"] == "taken out of every company" and line["subject"] == "lee"
    assert line["details"] == {"companies": 3, "done": 3, "already_so": 0, "skipped": 0}
    again = _run(
        morgan,
        morgan.post("/api/auth/firm/staff/lee/companies", json={"action": "remove"}),
    )
    assert again["counts"] == {"done": 0, "already": 3, "skipped": 0}


def test_a_company_is_never_left_with_no_active_administrator(install):
    """morgan is the only administrator of each company; Bravo has one of
    its own as well, and in Cedar lee is an administrator too."""
    firm_1961.add_local_user(install, install.files[1], "owner", "admin")
    with firm_1961.company(install, install.files[2]) as db:
        db.query(User).filter_by(username="lee").one().role = "admin"
        db.commit()
    morgan = _signed_in(install)
    _add_person(morgan, "pat", role="admin")
    pat_password = firm_1961.made_up.password()
    firm_store.set_own_password("pat", pat_password)
    pat = TestClient(app)
    r = pat.post(
        "/api/auth/firm/login", json={"username": "pat", "password": pat_password}
    )
    assert r.status_code == 200
    out = _run(
        pat,
        pat.post("/api/auth/firm/staff/morgan/companies", json={"action": "remove"}),
    )
    assert {r["file"]: (r["outcome"], r.get("note")) for r in out["results"]} == {
        install.files[0]: ("skipped", firm_companies.LAST_ADMIN),
        install.files[1]: ("done", None),
        install.files[2]: ("done", None),
    }
    assert _row(install, install.files[0], "morgan") == ("firm", "admin", True)
    # lee's sign-in is turned off in the firm: lee no longer counts in Cedar
    assert _row(install, install.files[2], "morgan") == ("firm", "admin", False)
    r = pat.put(
        f"/api/auth/firm/staff/morgan/companies/{install.files[2]}",
        json={"is_active": True, "role": "admin"},
    )
    assert r.json()["outcome"] == "done"
    assert (
        pat.put("/api/auth/firm/staff/lee", json={"is_active": False}).status_code
        == 200
    )
    out = _run(
        pat,
        pat.post("/api/auth/firm/staff/morgan/companies", json={"action": "remove"}),
    )
    assert {r["file"]: r["outcome"] for r in out["results"]} == {
        install.files[0]: "skipped",
        install.files[1]: "already",
        install.files[2]: "skipped",
    }


def test_the_per_person_view_and_a_change_in_one_company(install):
    firm_1961.add_local_user(install, install.files[2], "kim")
    morgan = _signed_in(install)
    _add_person(morgan, "kim")
    assert (
        morgan.put(
            f"/api/auth/firm/staff/kim/companies/{install.files[0]}",
            json={"is_active": True, "role": "readonly"},
        ).json()["outcome"]
        == "done"
    )
    before = {f: len(_audit_lines(install, f, "kim")) for f in install.files}
    lines = len(firm_store.audit_lines(0))
    out = _run(
        morgan,
        morgan.post("/api/auth/firm/staff/kim/companies", json={"action": "look"}),
    )
    assert _answers(out) == {
        install.files[0]: ("done", "in", "readonly"),
        install.files[1]: ("done", "out", None),
        install.files[2]: ("done", "local", None),
    }
    # a look writes nothing, in a company or in the firm's log
    assert before == {f: len(_audit_lines(install, f, "kim")) for f in install.files}
    assert len(firm_store.audit_lines(0)) == lines

    url = f"/api/auth/firm/staff/kim/companies/{install.files[0]}"
    r = morgan.put(url, json={"role": "accountant"})
    assert (r.json()["outcome"], r.json()["role"], r.json()["name"]) == (
        "done",
        "accountant",
        "Alpha Hardware",
    )
    assert _row(install, install.files[0], "kim") == ("firm", "accountant", True)
    line = firm_store.audit_lines(1)[0]
    assert (line["action"], line["subject"], line["details"]) == (
        "changed in one company",
        "kim",
        {"company": install.files[0], "role": "accountant", "in": True},
    )
    assert morgan.put(url, json={"role": "accountant"}).json()["outcome"] == "already"
    assert morgan.put(url, json={"is_active": False}).json()["here"] == "off"
    assert _row(install, install.files[0], "kim") == ("firm", "accountant", False)
    # one of the company's own users by that name is left alone
    r = morgan.put(
        f"/api/auth/firm/staff/kim/companies/{install.files[2]}",
        json={"is_active": True},
    )
    assert (r.json()["outcome"], r.json()["note"]) == (
        "skipped",
        firm_companies.LOCAL_HAS_NAME,
    )
    # the firm's last administrator of a company is not demoted there
    r = morgan.put(
        f"/api/auth/firm/staff/morgan/companies/{install.files[1]}",
        json={"role": "readonly"},
    )
    assert (r.json()["outcome"], r.json()["note"]) == (
        "skipped",
        firm_companies.LAST_ADMIN,
    )


def test_what_is_asked_for_has_to_be_there(install):
    morgan = _signed_in(install)
    r = morgan.post("/api/auth/firm/staff/nobody/companies", json={"action": "add"})
    assert (r.status_code, r.json()) == (404, {"detail": firm_store.NO_PERSON_MESSAGE})
    r = morgan.post(
        "/api/auth/firm/staff/lee/companies", json={"action": "add", "role": "owner"}
    )
    assert (r.status_code, r.json()) == (400, {"detail": "Invalid role"})
    assert (
        morgan.post(
            "/api/auth/firm/staff/lee/companies", json={"action": "delete"}
        ).status_code
        == 422
    )
    for name in ("zulu.db", "..%2Ffirm.json", "firm.json"):
        r = morgan.put(
            f"/api/auth/firm/staff/lee/companies/{name}", json={"role": "admin"}
        )
        assert r.status_code == 404, name
    r = morgan.get("/api/auth/firm/runs/nothing-here")
    assert (r.status_code, r.json()) == (404, {"detail": firm_companies.NO_RUN})


def test_one_run_at_a_time_and_a_run_is_its_starters(install, monkeypatch):
    morgan = _signed_in(install)
    _add_person(morgan, "pat", role="admin")
    held = threading.Event()
    real = firm_companies.where

    def slow(db, directory, username):
        held.wait(30)
        return real(db, directory, username)

    monkeypatch.setattr(firm_companies, "where", slow)
    r = morgan.post("/api/auth/firm/staff/lee/companies", json={"action": "look"})
    assert r.status_code == 202
    run = r.json()["run"]
    try:
        going = morgan.get(f"/api/auth/firm/runs/{run}").json()
        assert going["state"] == "running" and going["total"] == 3
        r = morgan.post("/api/auth/firm/staff/lee/companies", json={"action": "add"})
        assert (r.status_code, r.json()) == (
            409,
            {"detail": firm_companies.RUN_UNDER_WAY},
        )
        # a person is still added while a run is under way; the answer says
        # the run over the companies was not started
        made = _add_person(morgan, "kim", every=True)
        assert made["run_refused"] == firm_companies.RUN_UNDER_WAY and "run" not in made
        # another firm administrator is not shown this run
        pat_password = firm_1961.made_up.password()
        firm_store.set_own_password("pat", pat_password)
        pat = TestClient(app)
        pat.post(
            "/api/auth/firm/login", json={"username": "pat", "password": pat_password}
        )
        assert pat.get(f"/api/auth/firm/runs/{run}").status_code == 404
    finally:
        held.set()
    firm_companies.wait(run)
    assert morgan.get(f"/api/auth/firm/runs/{run}").json()["state"] == "finished"
    assert [_row(install, f, "lee")[2] for f in install.files] == [True, True, True]


def test_the_desktop_app_reaches_the_companies_it_does_not_have_open(
    tmp_path, monkeypatch
):
    """The desktop's server has one company open. The others are opened for
    the moment the change takes."""
    with firm_1961.host(
        tmp_path, monkeypatch, companies=THREE, served=False
    ) as install:
        try:
            morgan = _signed_in(install)
            made = _add_person(morgan, "kim", every=True)
            firm_companies.wait(made["run"])
            out = morgan.get(f"/api/auth/firm/runs/{made['run']}").json()
            assert out["counts"] == {"done": 3, "already": 0, "skipped": 0}
            for filename in install.files:
                assert _row(install, filename, "kim") == ("firm", "accountant", True)
                assert _audit_lines(install, filename, "kim") == [
                    ("INSERT", "morgan", "firm staff")
                ]
        finally:
            firm_companies.forget_runs()


def test_what_each_company_says_is_kept_until_its_file_changes(install, monkeypatch):
    """Opening every company at every sign-in and page load is seconds for a
    firm with hundreds, so what each company says is kept while its file is
    as it was. The list is only what is offered: a company is entered by
    its own row, asked then."""
    from contextlib import contextmanager

    from app.services import firm_users

    monkeypatch.setattr(firm_users, "GRANTS_KEPT_SECONDS", 900.0)
    firm_users.forget_grants()
    read = []
    really = firm_companies.opened

    @contextmanager
    def counted(filename):
        read.append(filename)
        with really(filename) as db:
            yield db

    monkeypatch.setattr(firm_companies, "opened", counted)

    def names(client):
        firm = client.get("/api/auth/status").json()["firm"]
        return [c["name"] for c in firm["companies"]]

    def reads():
        got = sorted(read)
        read.clear()
        return got

    lee = _signed_in(install, "lee")
    assert names(lee) == list(THREE)
    assert reads() == sorted(install.files)
    # again, another sign-in, and another person: no company is opened
    assert names(lee) == list(THREE)
    assert names(_signed_in(install, "lee")) == list(THREE)
    morgan = _signed_in(install)
    assert names(morgan) == list(THREE)
    assert reads() == []
    # a company changed behind the server's back is read again, alone
    with firm_1961.company(install, install.files[1]) as db:
        db.query(User).filter_by(username="lee").one().is_active = False
        db.commit()
    assert names(lee) == ["Alpha Hardware", "Cedar Dental"]
    assert reads() == [install.files[1]]
    assert (
        lee.post("/api/auth/company", json={"file": install.files[1]}).status_code
        == 404
    )
    # a change the server makes drops what is kept, for everyone
    r = morgan.put(
        f"/api/auth/firm/staff/lee/companies/{install.files[2]}",
        json={"is_active": False},
    )
    assert r.json()["outcome"] == "done"
    read.clear()
    assert names(lee) == ["Alpha Hardware"]
    assert reads() == sorted(install.files)
    # nothing is kept past its time, whatever the files say
    monkeypatch.setattr(firm_users, "GRANTS_KEPT_SECONDS", 0.0)
    assert names(lee) == ["Alpha Hardware"]
    assert reads() == sorted(install.files)
    # a row past its end date is not offered, from what is kept too
    monkeypatch.setattr(firm_users, "GRANTS_KEPT_SECONDS", 900.0)
    import datetime

    with firm_1961.company(install, install.files[0]) as db:
        row = db.query(User).filter_by(username="lee").one()
        row.expires_on = datetime.date(2000, 1, 1)
        db.commit()
    assert names(lee) == []
    assert names(lee) == []
