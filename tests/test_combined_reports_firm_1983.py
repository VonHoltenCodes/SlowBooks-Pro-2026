"""Combined reports (#1983) for a person signed in through a firm profile
(#1961).

A firm person has one password, kept in the firm directory, and no password
in any company, so the test a company's own sign-in is put to (its password
opens the other company too) can never be met by one. For a firm person the
companies offered and allowed are the ones their own row grants, asked of
each company on every request:

- a person in three of four companies is offered, and may combine, exactly
  those three; the fourth is refused with the sentence any company that is
  not theirs gets, as a name that is no company's is;
- the role is the one the row in THAT company gives;
- taken out of a company, past an end date there, or the company no longer
  the firm's: not offered from the next request, whatever is kept of the
  lists of companies;
- a sign-in turned off in the firm is refused;
- Hide donor identity on the row in a company numbers that company's column;
- the desktop window, whose server has one company open, reads the others
  the same way and writes nothing to them;
- a company's own user on the firm's install, and an API token, are where
  they were.
"""

import hashlib
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.main import COMBINED_REPORTS_TOKEN_REFUSAL, app
from app.models.users import User
from app.services import combined_reports, firm_store, firm_users
from tests import firm_1961, made_up

FOUR = ("Alpha Hardware", "Bravo Food Pantry", "Cedar Dental", "Dune Supply")
YEAR = "start_date=2026-01-01&end_date=2026-12-31"
AS_OF = "as_of_date=2026-12-31"
OFFERED = "/api/reports/combined-companies"
EVERY_PATH = (
    f"/api/reports/combined-profit-loss?{YEAR}",
    f"/api/reports/combined-profit-loss/csv?{YEAR}",
    f"/api/reports/combined-profit-loss/pdf?{YEAR}",
    f"/api/reports/combined-profit-loss/print?{YEAR}",
    f"/api/reports/combined-balance-sheet?{AS_OF}",
    f"/api/reports/combined-balance-sheet/csv?{AS_OF}",
    f"/api/reports/combined-balance-sheet/pdf?{AS_OF}",
    f"/api/reports/combined-balance-sheet/print?{AS_OF}",
)


@pytest.fixture
def install(tmp_path, monkeypatch):
    """A firm's Server Edition host with four companies; morgan (the firm's
    administrator) and lee (a bookkeeper) start with a row in each."""
    with firm_1961.host(tmp_path, monkeypatch, companies=FOUR) as made:
        # what is kept of the lists of companies is kept as long as it is in
        # the app itself: nothing here may lean on it being asked afresh
        monkeypatch.setattr(firm_users, "GRANTS_KEPT_SECONDS", 3600.0)
        yield made


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    """The same firm at the desktop window: its server has Alpha open."""
    with firm_1961.host(tmp_path, monkeypatch, companies=FOUR, served=False) as made:
        monkeypatch.setattr(firm_users, "GRANTS_KEPT_SECONDS", 3600.0)
        yield made


def _row(install, filename, username, **changes):
    """Change a person's row in one company, in the file itself: behind the
    server's back, so nothing the server keeps is told."""
    with firm_1961.company(install, filename) as db:
        user = db.query(User).filter_by(username=username).one()
        for key, value in changes.items():
            setattr(user, key, value)
        db.commit()


def _firm(install, username="lee", company=0):
    """A firm person signed in and at work in one of their companies."""
    client = TestClient(app)
    r = client.post(
        "/api/auth/firm/login",
        json={"username": username, "password": install.passwords[username]},
    )
    assert r.status_code == 200, r.text
    if not r.json().get("authenticated"):
        r = client.post("/api/auth/company", json={"file": install.files[company]})
        assert r.status_code == 200, r.text
    return client


def _offered(client):
    r = client.get(OFFERED)
    assert r.status_code == 200, r.text
    return r.json()


def _files(client):
    return [c["file"] for c in _offered(client)["companies"]]


def _named(path, *files):
    return path + "".join(f"&companies={f}" for f in files)


def _digests(install, but=()):
    out = {}
    for path in sorted((install.dir / "companies").iterdir()):
        if path.name.endswith("-shm") or path.name.split(".db")[0] + ".db" in but:
            continue
        out[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


# ---- the companies a firm person is offered ---------------------------------


def test_a_firm_person_in_three_of_four_companies_gets_those_three(install):
    alpha, bravo, cedar, dune = install.files
    _row(install, dune, "lee", is_active=False)
    lee = _firm(install)
    offered = _offered(lee)
    assert offered["available"] is True
    assert [(c["file"], c["current"]) for c in offered["companies"]] == [
        (alpha, True),
        (bravo, False),
        (cedar, False),
    ]
    assert offered["left_out"] == []
    assert "Dune" not in lee.get(OFFERED).text
    # none named: the three, and no other
    data = lee.get(f"/api/reports/combined-profit-loss?{YEAR}").json()
    assert [c["file"] for c in data["companies"]] == [alpha, bravo, cedar]
    data = lee.get(_named(f"/api/reports/combined-balance-sheet?{AS_OF}", cedar, bravo))
    assert data.status_code == 200, data.text
    assert [c["file"] for c in data.json()["companies"]] == [bravo, cedar]
    # the same from another of their companies
    other = _firm(install, company=2)
    assert [(c["file"], c["current"]) for c in _offered(other)["companies"]] == [
        (alpha, False),
        (bravo, False),
        (cedar, True),
    ]
    # the firm's administrator is in all four
    assert _files(_firm(install, "morgan")) == [alpha, bravo, cedar, dune]


@pytest.mark.parametrize("path", EVERY_PATH)
def test_a_company_the_firm_person_is_not_in_is_refused_like_no_company(install, path):
    alpha, bravo, cedar, dune = install.files
    _row(install, dune, "lee", is_active=False)
    lee = _firm(install)
    answers = set()
    for named in (dune, "nobody.db", f"{bravo},{dune}"):
        r = lee.get(_named(path, alpha, named))
        answers.add((r.status_code, r.text))
    assert len(answers) == 1, answers
    status, body = answers.pop()
    assert status == 403
    assert combined_reports.NOT_YOURS in body.replace("\\u2019", "'")
    assert lee.get(_named(path, alpha, dune)).json() == {
        "detail": combined_reports.NOT_YOURS
    }


def test_a_company_with_no_row_of_theirs_is_not_offered(install):
    alpha, bravo, cedar, dune = install.files
    with firm_1961.company(install, cedar) as db:
        db.query(User).filter_by(username="lee").delete()
        db.commit()
    lee = _firm(install)
    assert _files(lee) == [alpha, bravo, dune]
    r = lee.get(_named(f"/api/reports/combined-profit-loss?{YEAR}", cedar))
    assert (r.status_code, r.json()) == (403, {"detail": combined_reports.NOT_YOURS})


def test_a_row_of_the_companys_own_by_the_same_name_grants_nothing(install):
    """A company's own user who happens to have the firm person's username
    is not the firm person."""
    from app.services.auth import hash_password

    alpha, bravo, cedar, dune = install.files
    _row(
        install,
        bravo,
        "lee",
        auth_source="local",
        password_hash=hash_password(install.passwords["lee"]),
    )
    lee = _firm(install)
    assert _files(lee) == [alpha, cedar, dune]


# ---- the role is the one the row in that company gives ----------------------


def test_the_role_asked_is_the_one_in_each_company(install, monkeypatch):
    alpha, bravo, cedar, dune = install.files
    _row(install, bravo, "lee", role="readonly")
    _row(install, cedar, "lee", role="accountant")
    asked = []
    real = combined_reports._reads_statements

    def reads(role):
        asked.append(role)
        return role != "readonly" and real(role)

    monkeypatch.setattr(combined_reports, "_reads_statements", reads)
    lee = _firm(install)  # a bookkeeper in Alpha, the company in hand
    assert _files(lee) == [alpha, cedar, dune]
    assert sorted(asked) == ["accountant", "bookkeeper", "readonly"]
    r = lee.get(_named(f"/api/reports/combined-profit-loss?{YEAR}", alpha, bravo))
    assert (r.status_code, r.json()) == (403, {"detail": combined_reports.NOT_YOURS})


def test_every_role_of_today_reads_the_statements_and_an_unknown_one_none(install):
    alpha, bravo, cedar, dune = install.files
    _row(install, bravo, "lee", role="readonly")
    _row(install, cedar, "lee", role="accountant")
    _row(install, dune, "lee", role="partner")  # no role this version has
    lee = _firm(install)
    assert _files(lee) == [alpha, bravo, cedar]
    r = lee.get(_named(f"/api/reports/combined-balance-sheet?{AS_OF}", dune))
    assert (r.status_code, r.json()) == (403, {"detail": combined_reports.NOT_YOURS})


# ---- out of a company: at once ----------------------------------------------


def test_taken_out_of_a_company_it_is_not_offered_from_the_next_request(install):
    alpha, bravo, cedar, dune = install.files
    lee = _firm(install)
    path = _named(f"/api/reports/combined-profit-loss?{YEAR}", alpha, bravo, cedar)
    assert _files(lee) == [alpha, bravo, cedar, dune]
    assert lee.get(path).status_code == 200
    # the list of companies the server keeps has lee in Cedar
    assert cedar in [c["file"] for c in lee.get("/api/companies").json()]
    _row(install, cedar, "lee", is_active=False)
    assert _files(lee) == [alpha, bravo, dune]
    r = lee.get(path)
    assert (r.status_code, r.json()) == (403, {"detail": combined_reports.NOT_YOURS})
    # past an end date there
    _row(install, bravo, "lee", expires_on=date.today() - timedelta(days=1))
    assert _files(lee) == [alpha, dune]
    # a company that is no longer this firm's
    with firm_1961.company(install, dune) as db:
        db.execute(
            text("UPDATE settings SET value = :v WHERE key = 'firm_id'"),
            {"v": "another-firm"},
        )
        db.commit()
    assert _files(lee) == [alpha]
    # and put back in, offered again
    _row(install, cedar, "lee", is_active=True)
    assert _files(lee) == [alpha, cedar]


def test_taken_out_by_the_firm_administrator_it_is_not_offered(install):
    from app.services import firm_companies

    alpha, bravo, cedar, dune = install.files
    lee = _firm(install)
    assert _files(lee) == [alpha, bravo, cedar, dune]
    directory = firm_store.load()
    with firm_companies.opened(bravo) as db:
        out = firm_companies.take_out(db, directory, "morgan", "lee")
    assert out["outcome"] == firm_companies.DONE
    assert _files(lee) == [alpha, cedar, dune]


def test_a_sign_in_turned_off_in_the_firm_is_refused(install):
    alpha, bravo, cedar, dune = install.files
    lee = _firm(install)
    assert lee.get(OFFERED).status_code == 200
    firm_store.update_person("morgan", "lee", is_active=False)
    for path in (OFFERED, *EVERY_PATH):
        r = lee.get(path)
        assert r.status_code == 401, (path, r.text)
        assert "Bravo" not in r.text


def test_a_firm_sign_in_that_is_not_good_now_reads_no_other_company(install):
    """Below the gate: the report itself, handed a firm sign-in's session
    that the directory no longer stands behind, opens no other company, and
    never puts a firm sign-in to a company's own password test."""
    from contextlib import ExitStack

    import app.database as db_module

    alpha, bravo, cedar, dune = install.files
    version = firm_store.person("lee")["session_version"]
    good = {
        "authenticated": True,
        "username": "lee",
        firm_users.SESSION_USER_KEY: "lee",
        firm_users.SESSION_VERSION_KEY: version,
        firm_users.SESSION_FIRM_KEY: firm_store.firm_id(),
        # what a company's own sign-in carries for a company it opens
        "company_files": [bravo],
        "company_files_fp": {bravo: "0" * 16},
    }

    def state(session, filename=bravo):
        with db_module.SessionLocal() as db, ExitStack() as stack:
            return combined_reports._Opened(session, db, stack).open(filename)[0]

    assert state(good) == "ok"
    for spoiled in (
        {**good, firm_users.SESSION_VERSION_KEY: version + 1},
        {**good, firm_users.SESSION_FIRM_KEY: "another-firm"},
        {**good, firm_users.SESSION_USER_KEY: "nobody"},
        {**good, firm_users.SESSION_MUST_CHANGE_KEY: True},
        {**good, "must_change_password": True},
        {**good, "authenticated": False},
        {k: v for k, v in good.items() if k != "authenticated"},
    ):
        assert state(spoiled) == "no", spoiled
    # a firm sign-in beside another person's row in the company in hand
    assert state({**good, "username": "morgan"}) == "no"
    # morgan's own sign-in does not read as lee
    assert state({**good, firm_users.SESSION_USER_KEY: "morgan"}) == "no"
    _row(install, bravo, "lee", is_active=False)
    assert state(good) == "no"
    firm_store.update_person("morgan", "lee", is_active=False)
    assert state(good, cedar) == "no"


# ---- a company file that cannot be read -------------------------------------


def test_a_file_that_cannot_be_read_is_not_named_to_a_firm_person(install):
    from app.services import migration_floor

    alpha, bravo, cedar, dune = install.files
    with firm_1961.company(install, cedar) as db:
        db.execute(
            text("UPDATE alembic_version SET version_num = :r"),
            {"r": migration_floor.MIGRATION_FLOOR},
        )
        db.commit()
    lee = _firm(install)
    offered = _offered(lee)
    assert [c["file"] for c in offered["companies"]] == [alpha, bravo, dune]
    assert offered["left_out"] == []
    r = lee.get(_named(f"/api/reports/combined-profit-loss?{YEAR}", cedar))
    assert (r.status_code, r.json()) == (403, {"detail": combined_reports.NOT_YOURS})


# ---- Hide donor identity, by the row in each company ------------------------


def _a_gift(install, filename, donor, amount):
    """A donor, and an income account that carries the donor's name."""
    from app.models.accounts import Account, AccountType
    from app.models.contacts import Customer
    from app.models.transactions import Transaction, TransactionLine

    with firm_1961.company(install, filename) as db:
        customer = Customer(name=donor)
        income = Account(
            name=f"Gifts from {donor}",
            account_number="4990",
            account_type=AccountType.INCOME,
        )
        bank = Account(
            name="Gift Checking", account_number="1090", account_type=AccountType.ASSET
        )
        db.add_all([customer, income, bank])
        db.flush()
        txn = Transaction(date=date(2026, 3, 3), description="a gift")
        db.add(txn)
        db.flush()
        db.add_all(
            [
                TransactionLine(
                    transaction_id=txn.id,
                    account_id=bank.id,
                    debit=Decimal(amount),
                    credit=Decimal(0),
                ),
                TransactionLine(
                    transaction_id=txn.id,
                    account_id=income.id,
                    debit=Decimal(0),
                    credit=Decimal(amount),
                ),
            ]
        )
        db.commit()
        return customer.id


def test_hide_donor_identity_is_applied_by_the_row_in_each_company(install):
    alpha, bravo, cedar, dune = install.files
    bravo_donor = _a_gift(install, bravo, "Juniper Larkspur Trust", "125.00")
    _a_gift(install, cedar, "Quillon Harrow Fund", "80.00")
    # read-only with the box in Bravo; read-only without it in Cedar
    _row(install, bravo, "lee", role="readonly", hide_donor_identity=True)
    _row(install, cedar, "lee", role="readonly")
    lee = _firm(install)  # a bookkeeper in Alpha
    path = _named(f"/api/reports/combined-profit-loss?{YEAR}", alpha, bravo, cedar)
    data = lee.get(path)
    assert data.status_code == 200, data.text
    labels = [r["label"] for r in data.json()["rows"] if r["kind"] == "account"]
    assert labels == [
        f"4990 - Gifts from Donor {bravo_donor}",
        "4990 - Gifts from Quillon Harrow Fund",
    ]
    for shown in (data.text, lee.get(path.replace("?", "/csv?", 1)).text):
        assert "Juniper" not in shown and "Larkspur" not in shown
        assert "Quillon Harrow Fund" in shown
    # the figures are the company's own
    row = next(r for r in data.json()["rows"] if r["label"].endswith(str(bravo_donor)))
    assert row["amounts"] == [None, 125.0, None]
    # the box on a row that is not read-only gives nothing, as in one company
    _row(install, bravo, "lee", role="accountant")
    assert "Gifts from Juniper Larkspur Trust" in lee.get(path).text


# ---- the desktop window -----------------------------------------------------


def test_the_desktop_window_reads_the_firm_persons_other_companies(desktop):
    from app.services import served_companies

    alpha, bravo, cedar, dune = desktop.files
    assert served_companies.enabled() is False
    _row(desktop, dune, "lee", is_active=False)
    _a_gift(desktop, bravo, "Juniper Larkspur Trust", "125.00")
    # a company file on the list with no sign-in and no firm: the picker
    # opens it for a company's own user, and a firm person has no row in it
    with firm_1961.company(desktop, cedar) as db:
        db.execute(text("DELETE FROM users"))
        db.execute(
            text("DELETE FROM settings WHERE key IN ('firm_id','auth_password_hash')")
        )
        db.commit()
    lee = _firm(desktop)
    before = _digests(desktop, but=(alpha,))
    offered = _offered(lee)
    assert [(c["file"], c["current"]) for c in offered["companies"]] == [
        (alpha, True),
        (bravo, False),
    ]
    assert offered["left_out"] == []
    data = lee.get(f"/api/reports/combined-profit-loss?{YEAR}").json()
    assert [c["file"] for c in data["companies"]] == [alpha, bravo]
    assert data["companies"][1]["totals"]["net_income"] == 125.0
    assert (
        lee.get(f"/api/reports/combined-balance-sheet/csv?{AS_OF}").status_code == 200
    )
    for named in (cedar, dune, "nobody.db"):
        r = lee.get(_named(f"/api/reports/combined-balance-sheet?{AS_OF}", named))
        assert (r.status_code, r.json()) == (
            403,
            {"detail": combined_reports.NOT_YOURS},
        ), named
    # taken out of Bravo: not offered from the next request
    assert _digests(desktop, but=(alpha,)) == before
    _row(desktop, bravo, "lee", is_active=False)
    assert _files(lee) == [alpha]


@pytest.fixture
def window(tmp_path, monkeypatch):
    """The same firm in the app's own window as it is on a firm's install
    now: its server started on the firm's home file, serving all four."""
    with firm_1961.host(tmp_path, monkeypatch, companies=FOUR, window=True) as made:
        monkeypatch.setattr(firm_users, "GRANTS_KEPT_SECONDS", 3600.0)
        yield made


def test_the_window_on_a_firms_install_combines_as_a_served_install_does(window):
    from app.services import firm_window, served_companies

    alpha, bravo, cedar, dune = window.files
    assert firm_window.on() and served_companies.enabled()
    _row(window, dune, "lee", is_active=False)
    lee = _firm(window)
    assert [(c["file"], c["current"]) for c in _offered(lee)["companies"]] == [
        (alpha, True),
        (bravo, False),
        (cedar, False),
    ]
    data = lee.get(f"/api/reports/combined-profit-loss?{YEAR}")
    assert data.status_code == 200, data.text
    assert [c["file"] for c in data.json()["companies"]] == [alpha, bravo, cedar]
    # the company they are not in, a name that is no company's, and the file
    # the window's server starts on, which is no company: one answer
    for named in (dune, "nobody.db", firm_window.HOME_FILE):
        r = lee.get(_named(f"/api/reports/combined-balance-sheet?{AS_OF}", named))
        assert (r.status_code, r.json()) == (
            403,
            {"detail": combined_reports.NOT_YOURS},
        ), named
    assert firm_window.HOME_FILE not in lee.get(OFFERED).text
    assert _files(_firm(window, "morgan")) == [alpha, bravo, cedar, dune]
    # taken out of Bravo: not offered from the next request
    _row(window, bravo, "lee", is_active=False)
    assert _files(lee) == [alpha, cedar]


# ---- a company's own user, and a token: where they were ---------------------


def test_a_companys_own_user_on_the_firms_install_is_where_they_were(install):
    """A company's own user works in that company and no other: the firm's
    rows, and a firm person by the same name, add nothing."""
    from app.services.auth import hash_password

    alpha, bravo, cedar, dune = install.files
    password = firm_1961.add_local_user(install, bravo, "client", role="admin")
    # the same username and password in another company of the firm
    with firm_1961.company(install, cedar) as db:
        db.add(
            User(
                username="client",
                display_name="Client",
                password_hash=hash_password(password),
                role="admin",
                is_active=True,
            )
        )
        db.commit()
    link = firm_store.make_link("morgan", bravo)
    client = TestClient(app)
    r = client.post(
        "/api/auth/firm/company-login",
        json={"link": link, "username": "client", "password": password},
    )
    assert r.status_code == 200, r.text
    assert [(c["file"], c["current"]) for c in _offered(client)["companies"]] == [
        (bravo, True)
    ]
    for named in (alpha, cedar, dune):
        r = client.get(_named(f"/api/reports/combined-profit-loss?{YEAR}", named))
        assert (r.status_code, r.json()) == (
            403,
            {"detail": combined_reports.NOT_YOURS},
        ), named


def test_a_session_that_is_not_a_firm_sign_in_keeps_its_own_test(install):
    assert combined_reports._firm_person({"authenticated": True}) is None
    assert combined_reports._firm_person({"username": "lee", "role": "admin"}) is None
    held = combined_reports._firm_person(
        {"authenticated": True, firm_users.SESSION_USER_KEY: "lee"}
    )
    # a firm sign-in never falls back to it, good or not
    assert held is not None and held.username is None


def test_a_token_on_the_firms_install_is_refused_as_before(install):
    import app.database as db_module
    from app.routes.api_tokens import issue_token

    with db_module.SessionLocal() as db:
        _, secret = issue_token(
            db, label="office script", role="bookkeeper", created_by="morgan"
        )
    bot = TestClient(app)
    bot.headers["Authorization"] = f"Bearer {secret}"
    bot.headers["X-SlowBooks-Company"] = install.files[0]
    own = bot.get(f"/api/reports/profit-loss?{YEAR}")
    assert own.status_code == 200, own.text
    for path in (OFFERED, *EVERY_PATH):
        r = bot.get(path)
        assert r.status_code == 403, (path, r.text)
        assert r.json() == {"detail": COMBINED_REPORTS_TOKEN_REFUSAL}


def test_the_password_is_not_asked_of_a_firm_person(install, monkeypatch):
    """A firm row has no password: nothing in a combined report compares
    one for a firm person."""
    from app.routes import auth as auth_routes

    def never(*args, **kwargs):
        raise AssertionError("a firm person was put to the password test")

    lee = _firm(install)
    monkeypatch.setattr(auth_routes, "same_sign_in_there", never)
    assert len(_files(lee)) == 4
    assert made_up.password() not in lee.get(OFFERED).text
