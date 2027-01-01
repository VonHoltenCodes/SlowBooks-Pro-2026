"""Turning an install that already has companies into a firm, and back
(#1961, stage 2): who may start it, that no company is changed by it, what
proves a person may bring a company in, what a company left out keeps, the
matches, the backups, and the undo with its conditions."""

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.audit import AuditLog
from app.models.backups import Backup
from app.models.settings import Settings
from app.routes import firm_conversion as routes
from app.services import firm_companies, firm_conversion, firm_store
from tests import firm_1961, made_up

THREE = ("Alpha Hardware", "Bravo Food Pantry", "Cedar Dental")


def _run(client, answer):
    assert answer.status_code == 202, answer.text
    run = answer.json()["run"]
    firm_companies.wait(run)
    r = client.get(f"/api/auth/firm/runs/{run}")
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["state"] == "finished", out
    return out


def _by_file(out):
    return {r["file"]: r for r in out["results"]}


def _setting(install, filename, key):
    with firm_1961.company(install, filename) as db:
        row = db.query(Settings).filter_by(key=key).first()
        return None if row is None else row.value


def _firm_id(install, filename):
    return _setting(install, filename, "firm_id") or None


def _backups(install, filename):
    with firm_1961.company(install, filename) as db:
        return [(b.filename, b.notes) for b in db.query(Backup).order_by(Backup.id)]


def _set_up(install, filename, password):
    from app.models.users import User
    from app.services.auth import AUTH_PASSWORD_KEY, hash_password

    hashed = hash_password(password)
    with firm_1961.company(install, filename) as db:
        row = db.query(Settings).filter_by(key=AUTH_PASSWORD_KEY).first()
        if row is None:
            db.add(Settings(key=AUTH_PASSWORD_KEY, value=hashed))
        else:
            row.value = hashed
        db.add(
            User(
                username="admin",
                display_name="Admin",
                password_hash=hashed,
                role="admin",
                is_active=True,
            )
        )
        db.commit()


@pytest.fixture
def plain(tmp_path, monkeypatch):
    """Three companies and no firm profile. Alpha and Bravo are each set up
    with an administrator of their own (different passwords); Cedar is as
    it was made, nobody's yet."""
    with firm_1961.host(tmp_path, monkeypatch, firm=False, companies=THREE) as made:
        made.admins = {}
        for filename in made.files[:2]:
            password = made_up.password()
            client = TestClient(app)
            if filename == made.files[0]:
                r = client.post("/api/auth/setup", json={"password": password})
                assert r.status_code == 200, r.text
            else:
                # set up as its own administrator would have, before
                _set_up(made, filename, password)
                r = client.post("/api/auth/company", json={"file": filename})
                assert r.status_code == 200, r.text
                r = client.post(
                    "/api/auth/login", json={"username": "admin", "password": password}
                )
                assert r.status_code == 200, r.text
            made.admins[filename] = (client, password)
        yield made
        firm_companies.forget_runs()


def _convert(plain, filename=None, **more):
    """Alpha's administrator sets up the firm profile as "morgan"."""
    filename = filename or plain.files[0]
    client, password = plain.admins[filename]
    plain.passwords["morgan"] = made_up.password()
    body = {
        "firm_name": firm_1961.FIRM_NAME,
        "username": "morgan",
        "display_name": "Morgan Reyes",
        "password": plain.passwords["morgan"],
        "current_password": password,
        # the server serves several companies: an administrator's sign-in
        # for the other one that somebody has set up
        "also": _other_sign_ins(plain, filename),
        **more,
    }
    return client, client.post("/api/auth/firm/convert", json=body)


def _other_sign_ins(plain, filename):
    return [
        {"username": "admin", "password": word}
        for other, (_client, word) in plain.admins.items()
        if other != filename
    ]


def test_on_a_server_it_takes_an_administrators_sign_in_for_every_company(plain):
    """One company's administrator cannot change the sign-in page of the
    others: each company somebody has set up has to be proved, with their
    own sign-in or another administrator's given with it. A company nobody
    has set up needs none."""
    alpha, bravo, _cedar = plain.files
    told = plain.admins[alpha][0].get("/api/auth/firm/convert").json()
    assert told["offered"] is True and told["every_company"] == routes.EVERY_COMPANY

    # nobody else's sign-in: refused, naming the company, nothing made
    _client, r = _convert(plain, also=[])
    assert r.status_code == 403, r.text
    said = r.json()["detail"]
    assert said.startswith("Nothing was changed.")
    assert "Bravo Food Pantry" in said
    assert "Cedar Dental" not in said and "Alpha Hardware" not in said
    assert not firm_store.exists()

    # a wrong password for it, and a user of it who is no administrator
    _client, r = _convert(
        plain, also=[{"username": "admin", "password": made_up.password()}]
    )
    assert r.status_code == 403 and not firm_store.exists()
    clerk_word = firm_1961.add_local_user(plain, bravo, "clerk", role="bookkeeper")
    _client, r = _convert(plain, also=[{"username": "clerk", "password": clerk_word}])
    assert r.status_code == 403 and not firm_store.exists()

    # more sign-ins than the form takes is not a way round it
    many = [{"username": "admin", "password": made_up.password()} for _ in range(11)]
    _client, r = _convert(plain, also=many)
    assert r.status_code == 422 and not firm_store.exists()

    # and the refusals changed no company
    for filename in plain.files:
        assert _firm_id(plain, filename) is None

    # with Bravo's own administrator's sign-in it is made
    _client, r = _convert(plain)
    assert r.status_code == 201, r.text
    assert firm_store.exists()


def _setup_lines(install, filename):
    with firm_1961.company(install, filename) as db:
        return [
            (a.action, a.username, a.source, a.new_values)
            for a in db.query(AuditLog)
            .filter_by(table_name=routes.AUDIT_TABLE)
            .order_by(AuditLog.id)
        ]


def test_sign_ins_that_prove_no_company_are_written_to_the_audit_log(plain):
    alpha, bravo, _cedar = plain.files
    # nothing given: nothing to record
    _client, r = _convert(plain, also=[])
    assert r.status_code == 403
    assert _setup_lines(plain, alpha) == []

    guesses = [made_up.password() for _ in range(3)]
    _client, r = _convert(
        plain, also=[{"username": "admin", "password": word} for word in guesses]
    )
    assert r.status_code == 403 and "Bravo Food Pantry" in r.json()["detail"]
    (line,) = _setup_lines(plain, alpha)
    assert line[:3] == ("CHECK", "admin", "admin")
    assert line[3] == {
        "what": routes.AUDIT_WORDS,
        "sign_ins_given": 3,
        "proved_no_company": 3,
    }
    # never a password, and never the usernames that were tried
    with firm_1961.company(plain, alpha) as db:
        everything = " ".join(
            str((a.old_values, a.new_values, a.changed_fields))
            for a in db.query(AuditLog)
        )
    assert not any(word in everything for word in guesses)
    assert plain.admins[alpha][1] not in everything
    # the other companies' logs say nothing of it
    assert _setup_lines(plain, bravo) == []

    # one wrong and the right one: the profile is made, and the line is
    # written all the same
    also = [{"username": "admin", "password": made_up.password()}]
    also += _other_sign_ins(plain, alpha)
    _client, r = _convert(plain, also=also)
    assert r.status_code == 201, r.text
    assert _setup_lines(plain, alpha)[1][3] == {
        "what": routes.AUDIT_WORDS,
        "sign_ins_given": 2,
        "proved_no_company": 1,
    }


def test_sign_ins_that_all_prove_a_company_write_no_line(plain):
    _client, r = _convert(plain)
    assert r.status_code == 201, r.text
    assert _setup_lines(plain, plain.files[0]) == []


def test_the_refusal_names_at_most_ten_companies():
    names = [f"Company {n}" for n in range(1, 14)]
    said = routes._not_every_company(names)
    assert "Company 10 and 3 more" in said and "Company 11" not in said


def test_who_may_set_up_a_firm_profile_and_what_they_are_told(plain):
    alpha, bravo, _cedar = plain.files
    assert TestClient(app).get("/api/auth/firm/convert").status_code == 401
    r = TestClient(app).post(
        "/api/auth/firm/convert",
        json={
            "firm_name": "x",
            "username": "morgan",
            "password": made_up.password(),
            "current_password": made_up.password(),
        },
    )
    assert r.status_code == 401
    # one of the company's users who is not an administrator
    password = firm_1961.add_local_user(plain, alpha, "clerk", role="bookkeeper")
    clerk = TestClient(app)
    r = clerk.post("/api/auth/login", json={"username": "clerk", "password": password})
    assert r.status_code == 200, r.text
    r = clerk.get("/api/auth/firm/convert")
    assert (r.status_code, r.json()["detail"]) == (403, routes.ADMIN_OF_THE_COMPANY)
    # the administrator is told, before anything is made
    admin, _ = plain.admins[alpha]
    told = admin.get("/api/auth/firm/convert").json()
    assert told["offered"] is True and told["companies"] == 3
    assert told["what_changes"] == list(routes.WHAT_CHANGES)
    assert "their own username and password do not open" in told["what_others_see"]
    assert "Remove the firm profile" in told["what_undoes_it"]
    # not without their own password again
    before = {f: firm_1961.users_of(plain, f) for f in plain.files}
    _client, r = _convert(plain, current_password=made_up.password())
    assert r.status_code == 403
    _client, r = _convert(plain, password="short")
    assert r.status_code == 400
    assert not firm_store.exists()
    assert {f: firm_1961.users_of(plain, f) for f in plain.files} == before
    # an API token never
    r = TestClient(app).get(
        "/api/auth/firm/convert",
        headers={"Authorization": "Bearer " + made_up.password()},
    )
    assert r.status_code in (401, 403)


def test_setting_it_up_changes_the_sign_in_and_no_company(plain):
    alpha, bravo, cedar = plain.files
    before = {f: firm_1961.users_of(plain, f) for f in plain.files}
    bravo_admin, bravo_password = plain.admins[bravo]
    client, r = _convert(plain)
    assert (r.status_code, r.json()) == (
        201,
        {"status": "ok", "authenticated": False, "username": "morgan"},
    )
    # the firm profile, its first administrator, a copy beside the backups
    directory = firm_store.load()
    assert firm_store.firm_name() == firm_1961.FIRM_NAME
    assert list(directory["people"]) == ["morgan"]
    assert firm_store.is_admin("morgan")
    assert list((plain.dir / "backups").glob("firm-directory-*.json"))
    actions = [line["action"] for line in firm_store.audit_lines()]
    assert "firm profile set up on an install with companies" in actions
    # no company was changed: its users, their passwords, no firm id
    assert {f: firm_1961.users_of(plain, f) for f in plain.files} == before
    assert [_firm_id(plain, f) for f in plain.files] == [None, None, None]
    # every company has an address of its own
    links = firm_store.links()
    assert sorted(links) == sorted(plain.files)
    # the person who did it is signed in to the firm, in no company
    status = client.get("/api/auth/status").json()
    assert status["authenticated"] is False
    assert status["firm"]["signed_in"] is True and status["firm"]["admin"] is True
    assert status["firm"]["companies"] == []
    assert status["firm"].get("first_company") is None
    # everyone else: the firm's sign-in, which names no company
    assert TestClient(app).get("/api/auth/status").json()["firm"] == {"sign_in": True}
    # a company left out works as before for someone already in it...
    assert bravo_admin.get("/api/customers").status_code == 200
    assert bravo_admin.get("/api/auth/status").json()["company_name"] == (
        "Bravo Food Pantry"
    )
    # ...and its own address is how its people sign in from now on
    fresh = TestClient(app)
    body = {"username": "admin", "password": bravo_password}
    r = fresh.post("/api/auth/firm/login", json=body)
    assert r.status_code == 401
    for wrong in (links[alpha], "no-such-code"):
        r = fresh.post("/api/auth/firm/company-login", json={**body, "link": wrong})
        assert r.status_code == 401
    r = fresh.post("/api/auth/firm/company-login", json={**body, "link": links[bravo]})
    assert r.status_code == 200, r.text
    assert fresh.get("/api/auth/status").json()["company_name"] == "Bravo Food Pantry"
    assert fresh.get("/api/customers").status_code == 200
    # a second firm profile is refused
    r = bravo_admin.post(
        "/api/auth/firm/convert",
        json={
            "firm_name": "Another",
            "username": "pat",
            "password": made_up.password(),
            "current_password": bravo_password,
        },
    )
    assert (r.status_code, r.json()["detail"]) == (409, routes.ALREADY_A_FIRM)
    assert bravo_admin.get("/api/auth/firm/convert").json()["offered"] is False
    # and the company's administrator is no firm administrator
    for path in ("survey", "prove", "bring-in"):
        r = bravo_admin.post(f"/api/auth/firm/companies/{path}", json={})
        assert r.status_code in (401, 403, 422), (path, r.text)
    assert bravo_admin.post("/api/auth/firm/remove", json={}).status_code in (401, 403)


def test_a_company_comes_in_only_on_its_own_administrators_word(plain):
    alpha, bravo, cedar = plain.files
    _alpha_admin, alpha_password = plain.admins[alpha]
    morgan, r = _convert(plain)
    assert r.status_code == 201
    firm_store.add_person("morgan", "lee", "Lee Park", "bookkeeper")
    clerk_password = firm_1961.add_local_user(plain, alpha, "clerk", role="bookkeeper")
    before = {f: firm_1961.users_of(plain, f) for f in plain.files}

    out = _run(morgan, morgan.post("/api/auth/firm/companies/survey"))
    links = firm_store.links()
    assert {f: (r["here"], r["path"]) for f, r in _by_file(out).items()} == {
        alpha: ("own", "/?company=" + links[alpha]),
        bravo: ("own", "/?company=" + links[bravo]),
        cedar: ("new", "/?company=" + links[cedar]),
    }

    def prove(username, password, **more):
        return morgan.post(
            "/api/auth/firm/companies/prove",
            json={"username": username, "password": password, **more},
        )

    # a wrong password, a user who is not an administrator, a username that
    # is not there: one answer, and nothing to bring in
    answers = set()
    for username, password in (
        ("admin", made_up.password()),
        ("clerk", clerk_password),
        ("nobody", alpha_password),
    ):
        out = _run(morgan, prove(username, password, files=[alpha, bravo]))
        answers |= {(r["outcome"], r["note"]) for r in out["results"]}
        r = morgan.post(
            "/api/auth/firm/companies/bring-in",
            json={"proof": out["id"], "companies": {alpha: {}, bravo: {}}},
        )
        got = _by_file(_run(morgan, r))
        assert {f: (r["outcome"], r["note"]) for f, r in got.items()} == {
            alpha: ("skipped", firm_conversion.PROVE_FIRST),
            bravo: ("skipped", firm_conversion.PROVE_FIRST),
        }
    assert answers == {("skipped", firm_conversion.NOT_PROVED)}
    assert {f: firm_1961.users_of(plain, f) for f in plain.files} == before
    assert [_firm_id(plain, f) for f in plain.files] == [None, None, None]
    assert [_backups(plain, f) for f in plain.files] == [[], [], []]

    # Alpha's own administrator: Alpha is proved, Bravo (another password)
    # is not, and the company nobody has set up needs no proof
    proof = _run(morgan, prove("admin", alpha_password))
    got = _by_file(proof)
    assert got[alpha]["outcome"] == "done"
    assert [u["username"] for u in got[alpha]["users"]] == ["admin", "clerk"]
    assert (got[bravo]["outcome"], got[bravo]["note"]) == (
        "skipped",
        firm_conversion.NOT_PROVED,
    )
    assert "users" not in got[bravo]
    assert (got[cedar]["outcome"], got[cedar]["here"]) == ("done", "new")
    # a run that is somebody else's, or is not there, proves nothing
    firm_store.add_person("morgan", "pat", "", "admin")
    plain.passwords["pat"] = made_up.password()
    firm_store.set_own_password("pat", plain.passwords["pat"])
    pat = TestClient(app)
    r = pat.post(
        "/api/auth/firm/login",
        json={"username": "pat", "password": plain.passwords["pat"]},
    )
    assert r.status_code == 200, r.text
    for client, run in ((pat, proof["id"]), (morgan, "no-such-run")):
        r = client.post(
            "/api/auth/firm/companies/bring-in",
            json={"proof": run, "companies": {alpha: {}}},
        )
        assert (r.status_code, r.json()["detail"]) == (409, firm_conversion.PROOF_OLD)

    # bring them in: every company asked for, only the proved ones changed
    r = morgan.post(
        "/api/auth/firm/companies/bring-in",
        json={"proof": proof["id"], "companies": {alpha: {}, bravo: {}, cedar: {}}},
    )
    got = _by_file(_run(morgan, r))
    assert got[alpha]["outcome"] == "done" and got[alpha]["matched"] == []
    assert (got[bravo]["outcome"], got[bravo]["note"]) == (
        "skipped",
        firm_conversion.PROVE_FIRST,
    )
    assert got[cedar]["outcome"] == "done"
    assert firm_1961.users_of(plain, bravo) == before[bravo]
    assert _firm_id(plain, bravo) is None
    fid = firm_store.firm_id()
    assert (_firm_id(plain, alpha), _firm_id(plain, cedar)) == (fid, fid)
    # Alpha's own users are as they were, passwords and all; the firm's
    # staff are beside them with their firm roles
    users = {u[0]: u for u in firm_1961.users_of(plain, alpha)}
    assert {n: users[n] for n in ("admin", "clerk")} == {u[0]: u for u in before[alpha]}
    assert [users[n][1:] for n in ("lee", "morgan", "pat")] == [
        ("firm", "bookkeeper", True, "!"),
        ("firm", "admin", True, "!"),
        ("firm", "admin", True, "!"),
    ]
    # a backup of the company was made first, and is among its backups
    ((name, notes),) = _backups(plain, alpha)
    assert name.startswith("alpha-hardware_") and name.endswith("-before-firm.db")
    assert notes == "Before the company was brought into the firm"
    assert (plain.dir / "backups" / name).stat().st_size > 0
    # the company's audit log names who did it
    with firm_1961.company(plain, alpha) as db:
        rows = db.query(AuditLog).filter_by(table_name="users", action="INSERT").all()
        assert {r.username for r in rows if r.source == "firm profile"} == {"morgan"}
    # the firm's people open it from their list; its own users by its address
    names = [
        c["name"] for c in morgan.get("/api/auth/status").json()["firm"]["companies"]
    ]
    assert names == ["Alpha Hardware", "Cedar Dental"]
    own = TestClient(app)
    r = own.post(
        "/api/auth/firm/company-login",
        json={"link": links[alpha], "username": "clerk", "password": clerk_password},
    )
    assert r.status_code == 200, r.text
    # again: already in the firm, nothing more
    r = morgan.post(
        "/api/auth/firm/companies/bring-in",
        json={"proof": proof["id"], "companies": {alpha: {}}},
    )
    got = _by_file(_run(morgan, r))
    assert (got[alpha]["outcome"], got[alpha]["note"]) == (
        "already",
        firm_conversion.IN_THE_FIRM,
    )
    assert len(_backups(plain, alpha)) == 1
    lines = [
        line
        for line in firm_store.audit_lines()
        if line["action"] == "companies brought into the firm"
    ]
    assert len(lines) == 5


def test_a_companys_user_is_matched_to_a_firm_person_only_by_choice(plain):
    alpha, bravo, _cedar = plain.files
    _admin, bravo_password = plain.admins[bravo]
    morgan, r = _convert(plain)
    assert r.status_code == 201
    firm_store.add_person("morgan", "lee", "Lee Park", "bookkeeper")
    firm_1961.add_local_user(plain, bravo, "lee", role="readonly")
    firm_1961.add_local_user(plain, bravo, "sam", role="accountant")
    proof = _run(
        morgan,
        morgan.post(
            "/api/auth/firm/companies/prove",
            json={"username": "admin", "password": bravo_password},
        ),
    )
    r = morgan.post(
        "/api/auth/firm/companies/bring-in",
        json={
            "proof": proof["id"],
            "companies": {bravo: {"admin": "morgan", "sam": "nobody", "ghost": "lee"}},
        },
    )
    got = _by_file(_run(morgan, r))[bravo]
    assert got["outcome"] == "done"
    assert got["matched"] == [{"was": "admin", "is": "morgan"}]
    # lee's username is one of the company's own users: not matched, so not
    # silently made the firm's lee, and said
    assert got["not_added"] == ["lee"]
    assert "ghost: not one of this company's own users." in got["note"]
    assert "sam: nobody is not in the firm." in got["note"]
    users = {u[0]: u[1:] for u in firm_1961.users_of(plain, bravo)}
    assert users["morgan"] == ("firm", "admin", True, "!")
    assert "admin" not in users
    assert users["lee"][:3] == ("local", "readonly", True)
    assert users["lee"][3].startswith("$")
    assert users["sam"][:3] == ("local", "accountant", True)
    # the matched sign-in's old password opens nothing now
    links = firm_store.links()
    r = TestClient(app).post(
        "/api/auth/firm/company-login",
        json={"link": links[bravo], "username": "admin", "password": bravo_password},
    )
    assert r.status_code == 401


def test_ten_attempts_that_prove_nothing_lock_proving(plain):
    alpha = plain.files[0]
    morgan, r = _convert(plain)
    assert r.status_code == 201
    for _ in range(10):
        _run(
            morgan,
            morgan.post(
                "/api/auth/firm/companies/prove",
                json={
                    "username": "admin",
                    "password": made_up.password(),
                    "files": [alpha],
                },
            ),
        )
    r = morgan.post(
        "/api/auth/firm/companies/prove",
        json={
            "username": "admin",
            "password": plain.admins[alpha][1],
            "files": [alpha],
        },
    )
    assert (r.status_code, r.json()["detail"]) == (429, firm_conversion.PROVING_LOCKED)
    plain.clock.at += 15 * 60 + 1
    out = _run(
        morgan,
        morgan.post(
            "/api/auth/firm/companies/prove",
            json={
                "username": "admin",
                "password": plain.admins[alpha][1],
                "files": [alpha],
            },
        ),
    )
    assert out["results"][0]["outcome"] == "done"
    assert "proving locked" in [line["action"] for line in firm_store.audit_lines()]


def _prove(client, username, password, **more):
    return client.post(
        "/api/auth/firm/companies/prove",
        json={"username": username, "password": password, **more},
    )


def test_a_company_nobody_has_set_up_does_not_clear_the_count(plain):
    # Cedar is nobody's yet: it needs no proof, and it is no proof either
    morgan, r = _convert(plain)
    assert r.status_code == 201
    for _ in range(10):
        out = _run(morgan, _prove(morgan, "admin", made_up.password()))
        assert {r["outcome"] for r in out["results"]} == {"skipped", "done"}
    r = _prove(morgan, "admin", made_up.password())
    assert (r.status_code, r.json()["detail"]) == (429, firm_conversion.PROVING_LOCKED)


def test_a_run_with_a_failed_check_counts_whatever_else_it_proved(plain):
    alpha, bravo, _cedar = plain.files
    morgan, r = _convert(plain)
    assert r.status_code == 201
    for _ in range(5):
        # a guess at Bravo's administrator, then Alpha's own administrator's
        # sign-in against every company: Alpha is proved, Bravo is not
        _run(morgan, _prove(morgan, "admin", made_up.password(), files=[bravo]))
        out = _run(morgan, _prove(morgan, "admin", plain.admins[alpha][1]))
        assert _by_file(out)[alpha]["outcome"] == "done"
        assert _by_file(out)[bravo]["outcome"] == "skipped"
    r = _prove(morgan, "admin", plain.admins[alpha][1], files=[alpha])
    assert (r.status_code, r.json()["detail"]) == (429, firm_conversion.PROVING_LOCKED)


def test_a_run_that_proved_every_company_it_checked_clears_the_count(plain):
    alpha, _bravo, cedar = plain.files
    morgan, r = _convert(plain)
    assert r.status_code == 201
    for _ in range(9):
        _run(morgan, _prove(morgan, "admin", made_up.password(), files=[alpha]))
    assert firm_store.person("morgan")["proofs_failed"] == 9
    # a run that checked no password changes nothing
    _run(morgan, _prove(morgan, "admin", made_up.password(), files=[cedar]))
    assert firm_store.person("morgan")["proofs_failed"] == 9
    _run(morgan, _prove(morgan, "admin", plain.admins[alpha][1], files=[alpha]))
    assert firm_store.person("morgan")["proofs_failed"] == 0
    # and the company nobody has set up can still be brought in without one
    proof = _run(morgan, _prove(morgan, "admin", made_up.password(), files=[cedar]))
    assert firm_conversion.proved_files("morgan", proof["id"]) == {cedar}


def test_a_proof_is_good_for_thirty_minutes(plain, monkeypatch):
    alpha = plain.files[0]
    morgan, r = _convert(plain)
    assert r.status_code == 201
    proof = _run(
        morgan,
        morgan.post(
            "/api/auth/firm/companies/prove",
            json={"username": "admin", "password": plain.admins[alpha][1]},
        ),
    )
    run = firm_companies.kept(proof["id"], "morgan")
    run["proved_at"] -= 31 * 60
    r = morgan.post(
        "/api/auth/firm/companies/bring-in",
        json={"proof": proof["id"], "companies": {alpha: {}}},
    )
    assert (r.status_code, r.json()["detail"]) == (409, firm_conversion.PROOF_OLD)
    assert _firm_id(plain, alpha) is None


# ---- removing the firm profile ----------------------------------------------


@pytest.fixture
def firm(tmp_path, monkeypatch):
    """A firm's install made as a firm: no company has a user of its own."""
    with firm_1961.host(tmp_path, monkeypatch, companies=THREE) as made:
        yield made
        firm_companies.forget_runs()


def _firm_in(install, username="morgan"):
    client = TestClient(app)
    r = client.post(
        "/api/auth/firm/login",
        json={"username": username, "password": install.passwords[username]},
    )
    assert r.status_code == 200, r.text
    return client


def test_removing_needs_an_administrator_of_its_own_in_every_company(firm):
    alpha, bravo, cedar = firm.files
    morgan = _firm_in(firm)
    assert morgan.get("/api/auth/firm/remove").json() == {
        "what_it_does": list(routes.WHAT_REMOVING_DOES)
    }
    lee = _firm_in(firm, "lee")
    assert lee.post("/api/auth/firm/remove", json={"check": True}).status_code == 403
    own_password = firm_1961.add_local_user(firm, bravo, "owner", role="admin")
    before = {f: firm_1961.users_of(firm, f) for f in firm.files}
    # looking: which companies stop it
    out = _run(morgan, morgan.post("/api/auth/firm/remove", json={"check": True}))
    assert {f: (r["outcome"], r.get("note")) for f, r in _by_file(out).items()} == {
        alpha: ("skipped", firm_conversion.NEEDS_ADMIN),
        bravo: ("done", None),
        cedar: ("skipped", firm_conversion.NEEDS_ADMIN),
    }
    # not without the firm administrator's own password
    for body in ({}, {"password": made_up.password()}):
        r = morgan.post("/api/auth/firm/remove", json=body)
        assert (r.status_code, r.json()["detail"]) == (403, routes.WRONG_FIRM_PASSWORD)
    # one company stops it: nothing is changed anywhere
    out = _run(
        morgan,
        morgan.post(
            "/api/auth/firm/remove", json={"password": firm.passwords["morgan"]}
        ),
    )
    assert out["refused"] == firm_conversion.BLOCKED and "removed" not in out
    assert firm_store.exists()
    assert {f: firm_1961.users_of(firm, f) for f in firm.files} == before
    assert [_backups(firm, f) for f in firm.files] == [[], [], []]
    # a new administrator that cannot be one: refused before anything
    r = morgan.post(
        "/api/auth/firm/remove",
        json={
            "password": firm.passwords["morgan"],
            "admin_username": "owner",
            "admin_password": "short",
        },
    )
    assert r.status_code == 400
    # with an administrator to give the companies that have none
    new_password = made_up.password()
    out = _run(
        morgan,
        morgan.post(
            "/api/auth/firm/remove",
            json={
                "password": firm.passwords["morgan"],
                "admin_username": "keeper",
                "admin_password": new_password,
            },
        ),
    )
    assert "refused" not in out and out["removed"].startswith("firm-removed-")
    got = _by_file(out)
    assert {
        f: (r["outcome"], r["made_admin"], r["turned_off"]) for f, r in got.items()
    } == {
        alpha: ("done", True, 2),
        bravo: ("done", False, 2),
        cedar: ("done", True, 2),
    }
    # the directory is kept aside, not deleted; the install has no firm
    assert not firm_store.exists()
    assert (firm.dir / out["removed"]).exists()
    assert list((firm.dir / "backups").glob("firm-directory-*.json"))
    assert TestClient(app).get("/api/auth/firm/staff").status_code == 404
    # each company: backed up first, the firm's rows off and still there,
    # an administrator of its own, its own sign-in back
    for filename in firm.files:
        users = {u[0]: u[1:] for u in firm_1961.users_of(firm, filename)}
        assert users["morgan"][:3] == ("firm", "admin", False)
        assert users["lee"][:3] == ("firm", "bookkeeper", False)
        assert _firm_id(firm, filename) is None
        ((name, notes),) = _backups(firm, filename)
        assert notes == "Before the firm profile was removed"
        assert (firm.dir / "backups" / name).exists()
    users = {u[0]: u[1:] for u in firm_1961.users_of(firm, alpha)}
    assert users["keeper"][:3] == ("local", "admin", True)
    assert "keeper" not in {u[0] for u in firm_1961.users_of(firm, bravo)}
    # the firm sign-in that did it is over; the sign-in page is the
    # company's own again, and the new administrator opens it
    status = morgan.get("/api/auth/status").json()
    assert status["authenticated"] is False and "firm" not in status
    assert status["setup_needed"] is False
    keeper = TestClient(app)
    r = keeper.post(
        "/api/auth/login", json={"username": "keeper", "password": new_password}
    )
    assert r.status_code == 200, r.text
    assert keeper.get("/api/customers").status_code == 200
    owner = TestClient(app)
    assert owner.post("/api/auth/company", json={"file": bravo}).status_code == 200
    r = owner.post(
        "/api/auth/login", json={"username": "owner", "password": own_password}
    )
    assert r.status_code == 200, r.text
    assert owner.get("/api/auth/status").json()["company_name"] == "Bravo Food Pantry"
    # the run is still read by its id, by the page that started it; no
    # other run is
    r = TestClient(app).get(f"/api/auth/firm/runs/{out['id']}")
    assert r.status_code == 200 and r.json()["removed"] == out["removed"]
    assert TestClient(app).get("/api/auth/firm/runs/no-such-run").status_code == 404


def test_set_up_brought_in_and_removed_again_leaves_companies_as_they_were(plain):
    alpha, bravo, cedar = plain.files
    _admin, alpha_password = plain.admins[alpha]
    morgan, r = _convert(plain)
    assert r.status_code == 201
    before = {f: firm_1961.users_of(plain, f) for f in plain.files}
    proof = _run(
        morgan,
        morgan.post(
            "/api/auth/firm/companies/prove",
            json={"username": "admin", "password": alpha_password, "files": [alpha]},
        ),
    )
    r = morgan.post(
        "/api/auth/firm/companies/bring-in",
        json={"proof": proof["id"], "companies": {alpha: {}}},
    )
    assert _by_file(_run(morgan, r))[alpha]["outcome"] == "done"
    out = _run(
        morgan,
        morgan.post(
            "/api/auth/firm/remove", json={"password": plain.passwords["morgan"]}
        ),
    )
    assert out.get("removed"), out
    got = _by_file(out)
    assert (got[alpha]["outcome"], got[alpha]["made_admin"]) == ("done", False)
    assert (got[bravo]["outcome"], got[cedar]["outcome"]) == ("already", "already")
    # Bravo and Cedar were never touched; Alpha has its own users as they
    # were, and the firm's row turned off beside them
    assert firm_1961.users_of(plain, bravo) == before[bravo]
    assert firm_1961.users_of(plain, cedar) == before[cedar]
    users = firm_1961.users_of(plain, alpha)
    assert [u for u in users if u[1] == "local"] == before[alpha]
    assert [u[:4] for u in users if u[1] == "firm"] == [
        ("morgan", "firm", "admin", False)
    ]
    client = TestClient(app)
    r = client.post("/api/auth/login", json={"password": alpha_password})
    assert r.status_code == 200, r.text
    # and a firm profile can be set up again
    assert client.get("/api/auth/firm/convert").json()["offered"] is True


def test_the_desktop_window_offers_its_one_company_its_own_sign_in(
    tmp_path, monkeypatch
):
    """The app's own window has no address bar to put a company's code in,
    and has one company open: that company's own users sign in there
    without one, while the company has an address at all."""
    with firm_1961.host(
        tmp_path, monkeypatch, firm=False, companies=("Alpha Hardware",), served=False
    ) as plain:
        alpha = plain.files[0]
        admin = TestClient(app)
        password = made_up.password()
        assert (
            admin.post("/api/auth/setup", json={"password": password}).status_code
            == 200
        )
        plain.admins = {alpha: (admin, password)}
        _client, r = _convert(plain)
        assert r.status_code == 201, r.text
        body = {"username": "admin", "password": password}
        window = TestClient(app, client=("127.0.0.1", 50000))
        status = window.get("/api/auth/status").json()
        assert status["desktop"] is True
        assert status["firm"] == {"sign_in": True, "own_sign_in": True}
        # another computer is told nothing, and needs the address
        far = TestClient(app)
        assert far.get("/api/auth/status").json()["firm"] == {"sign_in": True}
        assert far.post("/api/auth/firm/company-login", json=body).status_code == 401
        # a wrong password in the window is a wrong password
        r = window.post(
            "/api/auth/firm/company-login",
            json={"username": "admin", "password": made_up.password()},
        )
        assert r.status_code == 401
        r = window.post("/api/auth/firm/company-login", json=body)
        assert r.status_code == 200, r.text
        assert window.get("/api/auth/status").json()["company_name"] == "Alpha Hardware"
        # the address taken away shuts the company's own users out here too
        firm_store.remove_link("morgan", alpha)
        window = TestClient(app, client=("127.0.0.1", 50000))
        assert window.get("/api/auth/status").json()["firm"] == {"sign_in": True}
        assert window.post("/api/auth/firm/company-login", json=body).status_code == 401
        firm_companies.forget_runs()


def test_a_server_never_signs_a_companys_user_in_without_its_address(plain):
    alpha = plain.files[0]
    _client, r = _convert(plain)
    assert r.status_code == 201
    window = TestClient(app, client=("127.0.0.1", 50000))
    assert window.get("/api/auth/status").json()["firm"] == {"sign_in": True}
    r = window.post(
        "/api/auth/firm/company-login",
        json={"username": "admin", "password": plain.admins[alpha][1]},
    )
    assert r.status_code == 401


def test_the_person_who_sets_it_up_is_shown_their_recovery_codes_next(plain):
    from app.routes import firm as firm_routes

    client, r = _convert(plain)
    assert r.status_code == 201, r.text
    firm = client.get("/api/auth/status").json()["firm"]
    assert firm["signed_in"] is True and firm["recovery_codes_owed"] is True
    # nothing goes on until they are shown and said to be saved
    r = client.post("/api/auth/company", json={"file": plain.files[0]})
    assert (r.status_code, r.json()) == (
        403,
        {"detail": firm_routes.RECOVERY_CODES_FIRST},
    )
    r = TestClient(app).post(
        "/api/auth/firm/login",
        json={"username": "morgan", "password": plain.passwords["morgan"]},
    )
    assert r.json()["recovery_codes_owed"] is True
    shown = client.post("/api/auth/firm/recovery-codes", json={})
    assert shown.status_code == 200 and len(shown.json()["codes"]) == 10
    assert client.get("/api/auth/status").json()["firm"]["recovery_codes_owed"] is True
    said = client.post("/api/auth/firm/recovery-codes/saved")
    assert (said.status_code, said.json()) == (
        200,
        {"status": "ok", "authenticated": False, "companies": []},
    )
    firm = client.get("/api/auth/status").json()["firm"]
    assert "recovery_codes_owed" not in firm and firm["recovery_codes_left"] == 10
    kept = (plain.dir / "firm.json").read_text(encoding="utf-8")
    assert all(code not in kept for code in shown.json()["codes"])
