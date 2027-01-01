"""A firm administrator's recovery codes (#1961): ten, made and shown once
after they choose their own password; each sets a new password one time
from the sign-in page, in a browser or on the computer that serves the
office. The firm profile keeps a keyed hash of each and nothing a code can
be read back from."""

import json
import math
import re
import secrets

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.routes import firm as firm_routes
from app.services import firm_store
from tests import firm_1961, made_up

SHAPE = re.compile(r"[2-9A-HJKMNP-Z]{4}(?:-[2-9A-HJKMNP-Z]{4}){3}")
ELSEWHERE = ("192.0.2.77", 50000)


@pytest.fixture
def install(tmp_path, monkeypatch):
    with firm_1961.host(
        tmp_path, monkeypatch, staff=(("lee", "bookkeeper"), ("kim", "admin"))
    ) as made:
        yield made


@pytest.fixture
def owed(tmp_path, monkeypatch):
    """A firm whose administrator has not been shown their codes yet."""
    with firm_1961.host(tmp_path, monkeypatch, codes_saved=False) as made:
        yield made


def _sign_in(install, username, client=None, password=None):
    client = client or TestClient(app)
    r = client.post(
        "/api/auth/firm/login",
        json={
            "username": username,
            "password": password or install.passwords[username],
        },
    )
    return client, r


def _everything_kept(install) -> str:
    """Every file in the data folder that is text, as one string."""
    out = []
    for path in sorted(install.dir.rglob("*")):
        if path.is_file() and path.suffix in {".json", ".log", ".bak", ".txt", ""}:
            try:
                out.append(path.read_text(encoding="utf-8"))
            except (UnicodeDecodeError, OSError):
                continue
    return "\n".join(out)


def _in_no_form(code: str, text: str) -> bool:
    bare = code.replace("-", "")
    low = text.lower()
    return code.lower() not in low and bare.lower() not in low


def _recover(install, username, code, client=None, password=None):
    client = client or TestClient(app)
    password = password or made_up.password()
    r = client.post(
        "/api/auth/firm/recover",
        json={"username": username, "code": code, "new_password": password},
    )
    return r, password


# ---------------------------------------------------------------------------
# What a code is, and what is kept of it
# ---------------------------------------------------------------------------


def test_ten_codes_that_are_typed_without_guessing_at_a_letter(install):
    codes = install.codes["morgan"]
    assert len(codes) == firm_store.RECOVERY_CODES == 10
    assert len(set(codes)) == 10
    assert all(SHAPE.fullmatch(code) for code in codes)
    for unclear in "01OIL":
        assert unclear not in firm_store.RECOVERY_ALPHABET
    letters = len(codes[0].replace("-", ""))
    assert letters * math.log2(len(firm_store.RECOVERY_ALPHABET)) >= 60
    # made with the secrets module
    assert firm_store.secrets is secrets


def test_the_codes_cannot_be_read_back_from_anything_kept(install):
    firm_store.copy_to_backups()
    kept = _everything_kept(install)
    assert '"recovery"' in kept  # the hashes are there
    for username in ("morgan", "kim"):
        for code in install.codes[username]:
            assert _in_no_form(code, kept)
    record = json.loads((install.dir / "firm.json").read_text(encoding="utf-8"))
    hashes = record["people"]["morgan"]["recovery"]["hashes"]
    assert len(hashes) == 10 and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in hashes)
    # a hash is of the username and the code under the firm's own key: the
    # same code would not hash alike for another person or another firm
    assert len(record["recovery_salt"]) == 64
    assert not set(hashes) & set(record["people"]["kim"]["recovery"]["hashes"])
    # and no page is told them again
    morgan, r = _sign_in(install, "morgan")
    assert r.status_code == 200
    for path in ("/api/auth/status", "/api/auth/firm/staff", "/api/auth/firm/activity"):
        said = morgan.get(path).text
        assert all(_in_no_form(code, said) for code in install.codes["morgan"]), path


# ---------------------------------------------------------------------------
# Using one
# ---------------------------------------------------------------------------


def test_each_code_sets_a_new_password_once(install):
    codes = install.codes["morgan"]
    typed = [codes[0], codes[1].replace("-", ""), codes[2].lower(), f" {codes[3]} "]
    for used, code in enumerate(typed, 1):
        r, password = _recover(install, "morgan", code)
        assert (r.status_code, r.json()) == (200, {"status": "ok"}), code
        assert firm_store.recovery_left(firm_store.person("morgan")) == 10 - used
        # the new password signs in, the one before it does not
        assert _sign_in(install, "morgan", password=password)[1].status_code == 200
        assert _sign_in(install, "morgan")[1].status_code == 401
        install.passwords["morgan"] = password
        # and the code is spent
        again, _ = _recover(install, "morgan", code)
        assert (again.status_code, again.json()) == (
            401,
            {"detail": firm_routes.RECOVERY_REFUSAL},
        )
    assert _sign_in(install, "morgan")[1].status_code == 200


def test_the_username_may_be_typed_in_either_case(install):
    r, _ = _recover(install, " Morgan ", install.codes["morgan"][0])
    assert r.status_code == 200


def test_a_code_is_its_owners_alone(install):
    r, _ = _recover(install, "kim", install.codes["morgan"][0])
    assert r.status_code == 401
    assert firm_store.recovery_left(firm_store.person("morgan")) == 10


def test_using_a_code_ends_that_persons_sessions_everywhere(install):
    at_work, r = _sign_in(install, "morgan")
    assert r.json()["authenticated"] is False  # two companies: a list
    assert at_work.post("/api/auth/company", json={"file": install.files[0]}).json()[
        "authenticated"
    ]
    assert at_work.get("/api/auth/firm/staff").status_code == 200
    kim, _ = _sign_in(install, "kim")
    kim.post("/api/auth/company", json={"file": install.files[0]})
    r, _ = _recover(install, "morgan", install.codes["morgan"][0])
    assert r.status_code == 200
    assert at_work.get("/api/auth/firm/staff").status_code == 401
    assert at_work.get("/api/customers").status_code == 401
    # nobody else's
    assert kim.get("/api/auth/firm/staff").status_code == 200


def test_the_new_password_meets_the_firms_rules_whoever_is_named(install):
    for username in ("morgan", "nobody-here"):
        r, _ = _recover(install, username, install.codes["morgan"][0], password="short")
        assert (r.status_code, r.json()) == (
            400,
            {
                "detail": f"Password must be at least {firm_store.MIN_PASSWORD_LEN} characters"
            },
        )
    assert firm_store.recovery_left(firm_store.person("morgan")) == 10


def test_every_wrong_try_gets_one_answer_at_one_cost(install, monkeypatch):
    from app.services import auth as auth_service

    firm_store.update_person("morgan", "kim", is_active=False)
    locked = install.codes["morgan"][9]
    counts = {"hash": 0, "compare": 0, "write": 0}
    real_hash, real_save = auth_service.hash_password, firm_store._save
    real_compare = firm_store.hmac.compare_digest

    def hashing(password):
        counts["hash"] += 1
        return real_hash(password)

    def saving(*args, **kwargs):
        counts["write"] += 1
        return real_save(*args, **kwargs)

    class Hmac:
        new = staticmethod(firm_store.hmac.new)

        @staticmethod
        def compare_digest(a, b):
            counts["compare"] += 1
            return real_compare(a, b)

    # morgan is locked at one address
    for _ in range(firm_store.LOCKOUT_FAILURES):
        firm_store.check_sign_in("morgan", made_up.password(), address="192.0.2.9")
    monkeypatch.setattr(auth_service, "hash_password", hashing)
    monkeypatch.setattr(firm_store, "_save", saving)
    monkeypatch.setattr(firm_store, "hmac", Hmac)
    tries = {
        "a wrong code": ("morgan", firm_store._new_recovery_code(), "testclient"),
        "not a code at all": ("morgan", "x", "testclient"),
        "nobody by that name": (
            "nobody-here",
            install.codes["morgan"][0],
            "testclient",
        ),
        "not an administrator": ("lee", install.codes["morgan"][0], "testclient"),
        "a sign-in turned off": ("kim", install.codes["kim"][0], "testclient"),
        "locked, with a right code": ("morgan", locked, "192.0.2.9"),
    }
    seen = {}
    for what, (username, code, address) in tries.items():
        for key in counts:
            counts[key] = 0
        client = TestClient(app, client=(address, 50000))
        r, _ = _recover(install, username, code, client=client)
        seen[what] = (r.status_code, r.text, dict(counts))
    for what, (code, text, cost) in seen.items():
        assert code == 401, what
        assert json.loads(text) == {"detail": firm_routes.RECOVERY_REFUSAL}, what
        assert cost == {"hash": 1, "compare": 10, "write": 1}, what
    assert len({text for _code, text, _cost in seen.values()}) == 1
    # a right one costs the same
    for key in counts:
        counts[key] = 0
    r, _ = _recover(install, "morgan", install.codes["morgan"][0])
    assert r.status_code == 200
    assert counts == {"hash": 1, "compare": 10, "write": 1}
    # and nothing was spent by the tries that failed
    assert firm_store.recovery_left(firm_store.person("morgan")) == 9
    assert firm_store.recovery_left(firm_store.person("lee")) is None


def test_wrong_codes_and_wrong_passwords_count_toward_one_lock(install):
    here = TestClient(app)
    for _ in range(5):
        assert (
            _sign_in(install, "morgan", here, made_up.password())[1].status_code == 401
        )
    for _ in range(4):
        r, _ = _recover(install, "morgan", firm_store._new_recovery_code(), client=here)
        assert r.status_code == 401
    assert not firm_store.locked(firm_store.person("morgan"))
    r, _ = _recover(install, "morgan", firm_store._new_recovery_code(), client=here)
    assert r.status_code == 401
    assert firm_store.locked_at(firm_store.person("morgan"), "testclient")
    lines = [
        line
        for line in firm_store.audit_lines()
        if line["action"] == "sign-in locked" and line["subject"] == "morgan"
    ]
    assert len(lines) == 1 and lines[0]["details"]["address"] == "testclient"
    # locked there: the right password and a right code are both refused
    assert _sign_in(install, "morgan", here)[1].status_code == 401
    r, _ = _recover(install, "morgan", install.codes["morgan"][0], client=here)
    assert (r.status_code, r.json()) == (401, {"detail": firm_routes.RECOVERY_REFUSAL})
    assert firm_store.recovery_left(firm_store.person("morgan")) == 10
    # from another computer the code works, and lifts the lock
    other = TestClient(app, client=ELSEWHERE)
    r, password = _recover(install, "morgan", install.codes["morgan"][0], client=other)
    assert r.status_code == 200
    assert not firm_store.locked(firm_store.person("morgan"))
    assert _sign_in(install, "morgan", here, password)[1].status_code == 200
    # when the lock ends by itself a code works from the same computer too
    for _ in range(firm_store.LOCKOUT_FAILURES):
        _recover(install, "kim", firm_store._new_recovery_code(), client=here)
    assert (
        _recover(install, "kim", install.codes["kim"][0], client=here)[0].status_code
        == 401
    )
    install.clock.at += firm_store.LOCKOUT_SECONDS + 1
    assert (
        _recover(install, "kim", install.codes["kim"][0], client=here)[0].status_code
        == 200
    )


def test_the_firms_log_says_it_and_firm_staff_shows_it_without_a_code(install):
    code = install.codes["morgan"][4]
    r, password = _recover(install, "morgan", code)
    assert r.status_code == 200
    line = firm_store.audit_lines()[0]
    assert (line["actor"], line["action"], line["subject"]) == (
        "morgan",
        "recovered with a recovery code",
        "morgan",
    )
    assert line["details"] == {"left": 9, "address": "testclient"}
    log = (install.dir / "firm-audit.log").read_text(encoding="utf-8")
    assert _in_no_form(code, log) and password not in log
    # every firm administrator sees it in Firm Staff
    kim, _ = _sign_in(install, "kim")
    people = {
        p["username"]: p for p in kim.get("/api/auth/firm/staff").json()["people"]
    }
    assert people["morgan"]["recovery_codes_left"] == 9
    assert people["morgan"]["recovered_at"].startswith(line["at"][:10])
    assert people["kim"]["recovery_codes_left"] == 10
    assert people["kim"]["recovered_at"] is None
    # a person who is not an administrator has none
    assert people["lee"]["recovery_codes_left"] is None
    assert people["lee"]["recovered_at"] is None


def test_a_refused_try_is_told_nothing_it_typed(install):
    code = firm_store._new_recovery_code()
    r, password = _recover(install, "morgan", code)
    assert r.status_code == 401
    assert _in_no_form(code, r.text) and password not in r.text
    kept = _everything_kept(install)
    assert _in_no_form(code, kept) and password not in kept


# ---------------------------------------------------------------------------
# Shown once, to the administrator, before they go on
# ---------------------------------------------------------------------------


def test_an_administrator_is_shown_their_codes_before_any_company(owed):
    morgan, r = _sign_in(owed, "morgan")
    assert r.json() == {
        "status": "ok",
        "authenticated": False,
        "recovery_codes_owed": True,
    }
    status = morgan.get("/api/auth/status").json()["firm"]
    assert status["recovery_codes_owed"] is True and status["signed_in"] is True
    assert "recovery_codes_left" not in status
    # no company until the codes are saved
    r = morgan.post("/api/auth/company", json={"file": owed.files[0]})
    assert (r.status_code, r.json()) == (
        403,
        {"detail": firm_routes.RECOVERY_CODES_FIRST},
    )
    made = morgan.post("/api/auth/firm/recovery-codes", json={})
    assert made.status_code == 200
    first = made.json()["codes"]
    assert len(first) == 10 and all(SHAPE.fullmatch(c) for c in first)
    assert made.json()["saved"] is False
    # shown, and not yet said to be saved: still no company, and the page
    # that asks again is given a new set (the first is gone)
    assert (
        morgan.post("/api/auth/company", json={"file": owed.files[0]}).status_code
        == 403
    )
    assert morgan.get("/api/auth/status").json()["firm"]["recovery_codes_owed"] is True
    second = morgan.post("/api/auth/firm/recovery-codes", json={}).json()["codes"]
    assert not set(first) & set(second)
    said = morgan.post("/api/auth/firm/recovery-codes/saved")
    assert said.status_code == 200 and said.json()["authenticated"] is False
    assert {c["file"] for c in said.json()["companies"]} == set(owed.files)
    status = morgan.get("/api/auth/status").json()["firm"]
    assert "recovery_codes_owed" not in status and status["recovery_codes_left"] == 10
    assert (
        morgan.post("/api/auth/company", json={"file": owed.files[0]}).status_code
        == 200
    )
    # the set that was saved is the one that works
    assert _recover(owed, "morgan", first[0])[0].status_code == 401
    assert _recover(owed, "morgan", second[0])[0].status_code == 200
    # a later sign-in is not shown any
    morgan, r = _sign_in(owed, "morgan", password=made_up.password())
    assert r.status_code == 401


def test_a_person_made_an_administrator_is_shown_theirs_after_their_own_password(
    install,
):
    morgan, _ = _sign_in(install, "morgan")
    made = morgan.post(
        "/api/auth/firm/staff", json={"username": "pat", "role": "admin"}
    ).json()
    pat, r = _sign_in(install, "pat", password=made["password"])
    assert r.json() == {
        "status": "ok",
        "authenticated": False,
        "must_change_password": True,
    }
    # not while the one-time password stands
    assert pat.post("/api/auth/firm/recovery-codes", json={}).status_code == 403
    assert "recovery_codes_owed" not in pat.get("/api/auth/status").json()["firm"]
    own = made_up.password()
    r = pat.post("/api/auth/firm/password", json={"new_password": own})
    assert r.json() == {
        "status": "ok",
        "authenticated": False,
        "recovery_codes_owed": True,
    }
    codes, said = firm_1961.save_codes(pat)
    assert said["status"] == "ok"
    assert _recover(install, "pat", codes[0])[0].status_code == 200


def test_a_person_whose_role_becomes_administrator_is_shown_theirs_at_the_next_sign_in(
    install,
):
    lee, r = _sign_in(install, "lee")
    assert "recovery_codes_owed" not in r.json()
    # not theirs to ask for
    assert lee.post("/api/auth/firm/recovery-codes", json={}).status_code == 403
    assert lee.post("/api/auth/firm/recovery-codes/saved").status_code == 403
    firm_store.update_person("morgan", "lee", role="admin")
    assert lee.get("/api/auth/firm/staff").status_code == 401  # signed out
    lee, r = _sign_in(install, "lee")
    assert r.json()["recovery_codes_owed"] is True
    codes, _ = firm_1961.save_codes(lee)
    assert firm_store.recovery_left(firm_store.person("lee")) == 10
    assert len(codes) == 10


# ---------------------------------------------------------------------------
# A new set, and the ways a set is voided
# ---------------------------------------------------------------------------


def test_a_new_set_takes_the_current_password_and_voids_the_old(install):
    morgan, _ = _sign_in(install, "morgan")
    old = install.codes["morgan"]
    for body in ({}, {"current_password": made_up.password()}):
        r = morgan.post("/api/auth/firm/recovery-codes", json=body)
        assert (r.status_code, r.json()) == (
            403,
            {"detail": "The current password is not right."},
        )
    assert firm_store.recovery_left(firm_store.person("morgan")) == 10
    r = morgan.post(
        "/api/auth/firm/recovery-codes",
        json={"current_password": install.passwords["morgan"]},
    )
    assert r.status_code == 200 and r.json()["saved"] is True
    new = r.json()["codes"]
    assert len(new) == 10 and not set(new) & set(old)
    # this sign-in goes on, and nothing more is asked of it
    assert morgan.get("/api/auth/firm/staff").status_code == 200
    assert "recovery_codes_owed" not in _sign_in(install, "morgan")[1].json()
    line = firm_store.audit_lines()[0]
    assert (line["actor"], line["action"], line["details"]) == (
        "morgan",
        "recovery codes made",
        {"made": 10},
    )
    log = (install.dir / "firm-audit.log").read_text(encoding="utf-8")
    assert all(_in_no_form(code, log) for code in new + old)
    assert _recover(install, "morgan", old[0])[0].status_code == 401
    assert _recover(install, "morgan", new[0])[0].status_code == 200


@pytest.mark.parametrize("how", ["reset", "off", "role"])
def test_another_administrators_change_voids_a_persons_codes(install, how):
    morgan, _ = _sign_in(install, "morgan")
    code = install.codes["kim"][0]
    if how == "reset":
        one_time = morgan.post("/api/auth/firm/staff/kim/reset-password").json()[
            "password"
        ]
    elif how == "off":
        assert (
            morgan.put(
                "/api/auth/firm/staff/kim", json={"is_active": False}
            ).status_code
            == 200
        )
    else:
        assert (
            morgan.put(
                "/api/auth/firm/staff/kim", json={"role": "bookkeeper"}
            ).status_code
            == 200
        )
    assert (
        "recovery"
        not in json.loads((install.dir / "firm.json").read_text(encoding="utf-8"))[
            "people"
        ]["kim"]
    )
    assert _recover(install, "kim", code)[0].status_code == 401
    # an administrator again, with a password of their own: a new set
    if how == "reset":
        kim, r = _sign_in(install, "kim", password=one_time)
        assert r.json()["must_change_password"] is True
        assert _recover(install, "kim", code)[0].status_code == 401
        r = kim.post(
            "/api/auth/firm/password", json={"new_password": made_up.password()}
        )
    else:
        change = {"is_active": True} if how == "off" else {"role": "admin"}
        assert morgan.put("/api/auth/firm/staff/kim", json=change).status_code == 200
        assert _recover(install, "kim", code)[0].status_code == 401
        kim, r = _sign_in(install, "kim")
    assert r.json()["recovery_codes_owed"] is True
    codes, _ = firm_1961.save_codes(kim)
    assert code not in codes
    assert _recover(install, "kim", codes[0])[0].status_code == 200


def test_a_reset_at_the_computer_leaves_the_codes_as_they_were(install):
    firm_store.reset_at_the_computer("morgan", made_up.password(), "at the computer")
    assert firm_store.recovery_left(firm_store.person("morgan")) == 10
    assert _recover(install, "morgan", install.codes["morgan"][0])[0].status_code == 200


# ---------------------------------------------------------------------------
# Who may ask
# ---------------------------------------------------------------------------


def test_an_api_token_reaches_none_of_it(install):
    morgan, _ = _sign_in(install, "morgan")
    header = {"Authorization": "Bearer " + secrets.token_urlsafe(24)}
    asks = [
        (
            "/api/auth/firm/recover",
            {
                "username": "morgan",
                "code": install.codes["morgan"][0],
                "new_password": made_up.password(),
            },
        ),
        (
            "/api/auth/firm/recovery-codes",
            {"current_password": install.passwords["morgan"]},
        ),
        ("/api/auth/firm/recovery-codes/saved", None),
    ]
    for path, body in asks:
        # with a firm administrator's own session too
        for client in (TestClient(app), morgan):
            r = client.post(path, json=body, headers=header)
            assert (r.status_code, r.json()) == (
                403,
                {"detail": firm_routes.TOKEN_REFUSAL},
            ), path
    assert firm_store.recovery_left(firm_store.person("morgan")) == 10
    assert _sign_in(install, "morgan")[1].status_code == 200


def test_nobody_signed_in_is_given_codes(install):
    client = TestClient(app)
    assert client.post("/api/auth/firm/recovery-codes", json={}).status_code == 401
    assert client.post("/api/auth/firm/recovery-codes/saved").status_code == 401


def test_the_notice_count_is_in_the_status_of_the_person_signed_in(install):
    for code in install.codes["morgan"][:7]:
        r, password = _recover(install, "morgan", code)
        assert r.status_code == 200
        install.passwords["morgan"] = password
    morgan, _ = _sign_in(install, "morgan")
    firm = morgan.get("/api/auth/status").json()["firm"]
    assert firm["recovery_codes_left"] == 3 == firm_store.RECOVERY_LOW
    # in a company too
    morgan.post("/api/auth/company", json={"file": install.files[0]})
    assert morgan.get("/api/auth/status").json()["firm"]["recovery_codes_left"] == 3
    lee, _ = _sign_in(install, "lee")
    assert "recovery_codes_left" not in lee.get("/api/auth/status").json()["firm"]


def test_a_request_that_is_refused_for_its_shape_repeats_nothing(install):
    code = install.codes["morgan"][0]
    password = made_up.password()
    # too long to be a code, and a field under a wrong name
    for body in (
        {"username": "morgan", "code": code * 8, "new_password": password},
        {"username": "morgan", "recovery_code": code, "new_password": password},
    ):
        r = TestClient(app).post("/api/auth/firm/recover", json=body)
        assert r.status_code == 422
        assert _in_no_form(code, r.text) and password not in r.text
    assert firm_store.recovery_left(firm_store.person("morgan")) == 10
