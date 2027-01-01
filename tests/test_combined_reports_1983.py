"""Combined Profit & Loss and Combined Balance Sheet (#1983, first stage).

A column for each company file an install keeps, and a Total column. These
tests build real company files in a temporary data folder, the way the
served-companies tests do, and prove:

- each column is the company's own statement, to the cent, on both bases;
- an account only one company has is a row of its own, blank in the others;
- a company the signed-in person has no user in is refused on the server,
  named directly or not;
- running the report writes nothing to any company file;
- the report says on its face that nothing is eliminated: in the JSON, the
  CSV and the page the PDF is made from;
- a server that serves one company, and an API token, are refused with a
  sentence.

No PDF is rendered here: the PDF's text is read from the page the PDF is
drawn from (the report's print page), and where the PDF route itself is
asked, the PDF writer is stood in for.
"""

import hashlib
import json
from datetime import date
from decimal import Decimal
from html import escape

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import sessionmaker

import app.database as db_module
from app.database import Base, CompanySession
from app.main import COMBINED_REPORTS_TOKEN_REFUSAL, app
from app.models.accounts import Account, AccountType
from app.models.transactions import Transaction, TransactionLine
from app.services import auth as auth_service
from app.services import combined_reports, company_reading, served_companies
from tests import made_up

PW = made_up.password()  # pat's and lee's, in every company they are in
OTHER_PW = made_up.password()  # sam's

YEAR = "start_date=2026-01-01&end_date=2026-12-31"
AS_OF = "as_of_date=2026-12-31"
A, L, Q, I, E = (
    AccountType.ASSET,
    AccountType.LIABILITY,
    AccountType.EQUITY,
    AccountType.INCOME,
    AccountType.EXPENSE,
)

# (number, name, type) and the year's entries: (day, {number: debit - credit})
ALPHA = (
    [
        ("1000", "Checking", A),
        ("1500", "Loan to Bravo", A),
        ("3000", "Owner Equity", Q),
        ("4000", "Sales", I),
        ("6000", "Rent", E),
    ],
    [
        (date(2026, 1, 5), {"1000": "9000.00", "3000": "-9000.00"}),
        (date(2026, 3, 9), {"1000": "4321.10", "4000": "-4321.10"}),
        (date(2026, 4, 1), {"6000": "1200.00", "1000": "-1200.00"}),
        (date(2026, 5, 2), {"1500": "2500.00", "1000": "-2500.00"}),
    ],
)
BRAVO = (
    [
        ("1000", "Checking", A),
        ("2500", "Loan from Alpha", L),
        ("4000", "Sales", I),
        ("6100", "Repairs", E),
    ],
    [
        (date(2026, 5, 2), {"1000": "2500.00", "2500": "-2500.00"}),
        (date(2026, 6, 15), {"1000": "777.40", "4000": "-777.40"}),
        (date(2026, 7, 20), {"6100": "310.25", "1000": "-310.25"}),
    ],
)
CAROL = (
    [("1000", "Checking", A), ("4000", "Sales", I)],
    [(date(2026, 2, 2), {"1000": "55.00", "4000": "-55.00"})],
)


def _make_company(path, name, books, users=()):
    """A company file built by create_all: its name, its accounts and
    entries, and its sign-ins [(username, password, role)]; with no users
    the company has no sign-in set up."""
    from app.models.users import User
    from app.services.auth import hash_password, set_password
    from app.services.settings_service import set_setting

    accounts, entries = books
    engine = db_module.create_engine("sqlite:///" + path.as_posix())
    Base.metadata.create_all(bind=engine)
    with sessionmaker(bind=engine)() as db:
        set_setting(db, "company_name", name)
        ids = {}
        for number, label, kind in accounts:
            row = Account(name=label, account_number=number, account_type=kind)
            db.add(row)
            db.flush()
            ids[number] = row.id
        for day, lines in entries:
            txn = Transaction(date=day, description="test entry")
            db.add(txn)
            db.flush()
            for number, net in lines.items():
                net = Decimal(net)
                db.add(
                    TransactionLine(
                        transaction_id=txn.id,
                        account_id=ids[number],
                        debit=max(net, Decimal(0)),
                        credit=max(-net, Decimal(0)),
                    )
                )
        if users:
            set_password(db, users[0][1])
        for username, password, role in users:
            db.add(
                User(
                    username=username,
                    display_name=username.title(),
                    password_hash=hash_password(password),
                    role=role,
                    is_active=True,
                )
            )
        db.commit()
    engine.dispose()


def _install(tmp_path, monkeypatch, companies, server):
    """An install that keeps ``companies`` ([(file, name)]), started for the
    first of them: a Server Edition host serving them all, or a desktop,
    which opens one at a time."""
    (tmp_path / "companies.json").write_text(
        json.dumps(
            {
                "companies": [{"name": n, "file": f} for f, n in companies],
                "last_opened": companies[0][0],
            }
        ),
        encoding="utf-8",
    )
    url = "sqlite:///" + (tmp_path / "companies" / companies[0][0]).as_posix()
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    if server:
        monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", "1")
    else:
        monkeypatch.delenv("SLOWBOOKS_SERVER_MODE", raising=False)
    for module in ("app.database", "app.services.served_companies"):
        monkeypatch.setattr(f"{module}.DATABASE_URL", url)
    from app.services import backup_service, company_service
    from app.services.audit import register_audit_hooks

    monkeypatch.setattr(company_service, "DATABASE_URL", url)
    monkeypatch.setattr(backup_service, "DATABASE_URL", url)
    monkeypatch.setattr(backup_service, "BACKUP_DIR", tmp_path / "backups")
    (tmp_path / "backups").mkdir()

    engine = db_module.create_engine(url)
    db_module.enable_sqlite_tuning(engine)
    factory = sessionmaker(
        class_=CompanySession, autocommit=False, autoflush=False, bind=engine
    )
    register_audit_hooks(factory)
    monkeypatch.setattr(db_module, "engine", engine)
    monkeypatch.setattr(db_module, "SessionLocal", factory)
    app.dependency_overrides.clear()
    auth_service.forget_company_ids()
    served_companies._manifest_cache.update(stamp=None, rows=[])
    return engine


def _close(engine):
    db_module.forget_company_engines()
    engine.dispose()
    auth_service.forget_company_ids()
    served_companies._manifest_cache.update(stamp=None, rows=[])


@pytest.fixture
def server(tmp_path, monkeypatch):
    """Server Edition with three companies. pat: an administrator in Alpha
    and read-only in Bravo, with one password; lee: Alpha only; sam: Bravo
    and Carol, with another password. Nobody but sam is in Carol."""
    folder = tmp_path / "companies"
    folder.mkdir()
    _make_company(
        folder / "alpha.db",
        "Alpha Hardware",
        ALPHA,
        [("pat", PW, "admin"), ("lee", PW, "bookkeeper")],
    )
    _make_company(
        folder / "bravo.db",
        "Bravo Rentals",
        BRAVO,
        [("sam", OTHER_PW, "admin"), ("pat", PW, "readonly")],
    )
    _make_company(
        folder / "carol.db", "Carol Holdings", CAROL, [("sam", OTHER_PW, "admin")]
    )
    engine = _install(
        tmp_path,
        monkeypatch,
        [
            ("alpha.db", "Alpha Hardware"),
            ("bravo.db", "Bravo Rentals"),
            ("carol.db", "Carol Holdings"),
        ],
        server=True,
    )
    try:
        yield folder
    finally:
        _close(engine)


@pytest.fixture
def desktop(tmp_path, monkeypatch):
    """A desktop install, open in Alpha. Bravo takes pat's sign-in, Carol
    has a sign-in pat is not in, Delta has no sign-in set up, and Echo was
    last opened by an older version."""
    from app.services import migration_floor

    folder = tmp_path / "companies"
    folder.mkdir()
    _make_company(folder / "alpha.db", "Alpha Hardware", ALPHA, [("pat", PW, "admin")])
    _make_company(folder / "bravo.db", "Bravo Rentals", BRAVO, [("pat", PW, "admin")])
    _make_company(
        folder / "carol.db", "Carol Holdings", CAROL, [("sam", OTHER_PW, "admin")]
    )
    _make_company(folder / "delta.db", "Delta Farms", CAROL)
    _make_company(folder / "echo.db", "Echo Works", CAROL)
    old = db_module.create_engine("sqlite:///" + (folder / "echo.db").as_posix())
    with old.begin() as conn:
        conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32))"))
        conn.execute(
            text("INSERT INTO alembic_version VALUES (:r)"),
            {"r": migration_floor.MIGRATION_FLOOR},
        )
    old.dispose()
    before = _bytes(folder)
    engine = _install(
        tmp_path,
        monkeypatch,
        [
            ("alpha.db", "Alpha Hardware"),
            ("bravo.db", "Bravo Rentals"),
            ("carol.db", "Carol Holdings"),
            ("delta.db", "Delta Farms"),
            ("echo.db", "Echo Works"),
        ],
        server=False,
    )
    try:
        yield folder, before
    finally:
        _close(engine)


def _bytes(folder, names=None):
    """A digest of each company file, and of its write-ahead log when it
    has one: what "nothing was written" is judged by."""
    out = {}
    for path in sorted(folder.iterdir()):
        if path.name.endswith("-shm"):  # SQLite's own lock index, not the books
            continue
        if names is None or path.name.split(".db")[0] + ".db" in names:
            out[path.name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return out


def _sign_in(client, username, password, company=None):
    if company:
        assert (
            client.post("/api/auth/company", json={"file": company}).status_code == 200
        )
    r = client.post(
        "/api/auth/login", json={"username": username, "password": password}
    )
    assert r.status_code == 200, r.text
    return client


def _pat(company=None):
    return _sign_in(TestClient(app), "pat", PW, company)


def _switch(client, company):
    r = client.post("/api/auth/company", json={"file": company})
    assert r.json().get("authenticated") is True, r.text


def _own(client, company, path):
    """A company's own statement, asked for in that company."""
    _switch(client, company)
    r = client.get(path)
    assert r.status_code == 200, r.text
    return r.json()


def _combined(client, path, files=("alpha.db", "bravo.db")):
    joiner = "&" if "?" in path else "?"
    r = client.get(path + joiner + "&".join(f"companies={f}" for f in files))
    assert r.status_code == 200, r.text
    return r.json()


def _rows(data, kind="account"):
    return {
        (r.get("account_number"), r.get("account_name") or r["label"]): r
        for r in data["rows"]
        if r["kind"] == kind
    }


PL_KEYS = (
    "total_income",
    "total_cogs",
    "gross_profit",
    "total_expenses",
    "net_operating_income",
    "net_income",
)


@pytest.mark.parametrize("basis", ["accrual", "cash"])
def test_each_column_is_the_companys_own_profit_and_loss(server, basis):
    client = _pat()
    query = f"{YEAR}&basis={basis}"
    data = _combined(client, f"/api/reports/combined-profit-loss?{query}")
    assert data["title"] == "Combined Profit & Loss"
    assert data["basis"] == basis
    assert [c["name"] for c in data["companies"]] == ["Alpha Hardware", "Bravo Rentals"]
    assert [c["current"] for c in data["companies"]] == [True, False]
    rows = _rows(data)
    for i, company in enumerate(("alpha.db", "bravo.db")):
        own = _own(client, company, f"/api/reports/profit-loss?{query}")
        assert own["basis"] == basis
        for key in PL_KEYS:
            assert data["companies"][i]["totals"][key] == own[key], (company, key)
        # every line of the company's statement is in its column, and the
        # column holds nothing else
        lines = {
            (line["account_number"], line["account_path"]): line["amount"]
            for section in (
                "income",
                "cogs",
                "expenses",
                "other_income",
                "other_expense",
            )
            for line in own[section]
        }
        column = {
            k: r["amounts"][i] for k, r in rows.items() if r["amounts"][i] is not None
        }
        assert column == lines, company
    net = next(r for r in data["rows"] if r["kind"] == "grand-total")
    assert net["label"] == "Net Income"
    assert net["amounts"] == [3121.10, 467.15]
    assert net["total"] == 3588.25
    # the Total column adds the companies up and takes nothing out
    assert rows[("4000", "Sales")]["amounts"] == [4321.10, 777.40]
    assert rows[("4000", "Sales")]["total"] == 5098.50


@pytest.mark.parametrize("basis", ["accrual", "cash"])
def test_each_column_is_the_companys_own_balance_sheet(server, basis):
    client = _pat()
    query = f"{AS_OF}&basis={basis}"
    data = _combined(client, f"/api/reports/combined-balance-sheet?{query}")
    assert data["title"] == "Combined Balance Sheet"
    rows = _rows(data)
    for i, company in enumerate(("alpha.db", "bravo.db")):
        own = _own(client, company, f"/api/reports/balance-sheet?{query}")
        totals = data["companies"][i]["totals"]
        for key in (
            "total_assets",
            "total_liabilities",
            "total_equity",
            "total_current_assets",
            "total_current_liabilities",
            "total_long_term_liabilities",
        ):
            assert totals[key] == own[key], (company, key)
        lines = {
            (line["account_number"] or "", line["account_path"]): line["amount"]
            for side in ("assets", "liabilities", "equity")
            for line in own[side]
        }
        column = {
            k: r["amounts"][i] for k, r in rows.items() if r["amounts"][i] is not None
        }
        assert column == lines, company
        assert (
            round(own["total_liabilities"] + own["total_equity"], 2)
            == own["total_assets"]
        )
    both = next(r for r in data["rows"] if r["kind"] == "grand-total")
    assets = next(r for r in data["rows"] if r["label"] == "Total Assets")
    assert both["label"] == "Liabilities + Equity"
    assert both["amounts"] == assets["amounts"] == [12121.10, 2967.15]
    # the loan between the two is on both sides: nothing is eliminated
    assert rows[("1500", "Loan to Bravo")]["amounts"] == [2500.0, None]
    assert rows[("2500", "Loan from Alpha")]["amounts"] == [None, 2500.0]
    assert assets["total"] == 15088.25


def test_an_account_one_company_has_is_a_row_of_its_own_with_blanks(server):
    client = _pat()
    data = _combined(client, f"/api/reports/combined-profit-loss?{YEAR}")
    rows = _rows(data)
    assert rows[("6000", "Rent")]["amounts"] == [1200.0, None]
    assert rows[("6000", "Rent")]["total"] == 1200.0
    assert rows[("6100", "Repairs")]["amounts"] == [None, 310.25]
    # lined up by number and name, in the chart's order
    assert [k for k in rows] == [
        ("4000", "Sales"),
        ("6000", "Rent"),
        ("6100", "Repairs"),
    ]
    r = client.get(
        f"/api/reports/combined-profit-loss/csv?{YEAR}&companies=alpha.db&companies=bravo.db"
    )
    assert r.status_code == 200, r.text
    lines = [line.split(",") for line in r.text.splitlines()]
    header = next(line for line in lines if line[:1] == ["Section"])
    assert header == [
        "Section",
        "Account number",
        "Account name",
        "Alpha Hardware",
        "Bravo Rentals",
        "Total",
    ]
    assert ["Expenses", "6000", "Rent", "1200.00", "", "1200.00"] in lines
    assert ["Expenses", "6100", "Repairs", "", "310.25", "310.25"] in lines
    assert ["Income", "4000", "Sales", "4321.10", "777.40", "5098.50"] in lines
    assert ["", "", "Net Income", "3121.10", "467.15", "3588.25"] in lines


def test_the_same_name_under_another_number_is_not_folded_in():
    rows = combined_reports.line_up(
        [
            [
                {"account_number": "6000", "account_path": "Rent", "amount": 10},
                {"account_number": "", "account_path": "Rent", "amount": 1},
            ],
            [
                {"account_number": "6010", "account_path": "Rent", "amount": 20},
                {"account_number": "6000", "account_path": "Rent Expense", "amount": 5},
            ],
            None,
        ]
    )
    assert [(r["account_number"], r["account_name"], r["amounts"]) for r in rows] == [
        ("6000", "Rent", [10.0, None, None]),
        ("6000", "Rent Expense", [None, 5.0, None]),
        ("6010", "Rent", [None, 20.0, None]),
        ("", "Rent", [1.0, None, None]),
    ]


def test_only_the_companies_the_person_may_open_are_offered(server):
    client = _pat()
    offered = client.get("/api/reports/combined-companies").json()
    assert offered["available"] is True
    assert [(c["file"], c["current"]) for c in offered["companies"]] == [
        ("alpha.db", True),
        ("bravo.db", False),
    ]
    assert offered["left_out"] == []
    assert "Carol" not in json.dumps(offered)
    # nothing named: every company the person may open, and no other
    data = client.get(f"/api/reports/combined-profit-loss?{YEAR}").json()
    assert [c["file"] for c in data["companies"]] == ["alpha.db", "bravo.db"]
    # lee's password opens Alpha only
    lee = _sign_in(TestClient(app), "lee", PW)
    offered = lee.get("/api/reports/combined-companies").json()
    assert [c["file"] for c in offered["companies"]] == ["alpha.db"]


@pytest.mark.parametrize(
    "path",
    [
        f"/api/reports/combined-profit-loss?{YEAR}",
        f"/api/reports/combined-profit-loss/csv?{YEAR}",
        f"/api/reports/combined-profit-loss/pdf?{YEAR}",
        f"/api/reports/combined-profit-loss/print?{YEAR}",
        f"/api/reports/combined-balance-sheet?{AS_OF}",
        f"/api/reports/combined-balance-sheet/csv?{AS_OF}",
        f"/api/reports/combined-balance-sheet/pdf?{AS_OF}",
        f"/api/reports/combined-balance-sheet/print?{AS_OF}",
    ],
)
def test_a_company_the_person_has_no_user_in_is_refused_when_named(server, path):
    client = _pat()
    for named in ("carol.db", "nobody.db", "..%2Fcarol.db", "alpha.db,carol.db"):
        r = client.get(f"{path}&companies=alpha.db&companies={named}")
        assert r.status_code == 403, (named, r.text)
        assert r.json() == {"detail": combined_reports.NOT_YOURS}
    # lee is in Alpha only: Bravo is as closed to lee as Carol is to pat
    lee = _sign_in(TestClient(app), "lee", PW)
    r = lee.get(f"{path}&companies=alpha.db&companies=bravo.db")
    assert r.status_code == 403, r.text


def test_a_password_changed_there_since_the_sign_in_closes_the_column(server):
    from app.models.users import User
    from app.services.auth import hash_password

    client = _pat()
    path = f"/api/reports/combined-profit-loss?{YEAR}&companies=alpha.db&companies=bravo.db"
    assert client.get(path).status_code == 200
    with db_module.use_company("bravo.db"):
        with db_module.SessionLocal() as db:
            db.query(User).filter(User.username == "pat").update(
                {"password_hash": hash_password(made_up.password())}
            )
            db.commit()
    r = client.get(path)
    assert r.status_code == 403, r.text
    assert r.json() == {"detail": combined_reports.NOT_YOURS}
    offered = client.get("/api/reports/combined-companies").json()
    assert [c["file"] for c in offered["companies"]] == ["alpha.db"]


def _run_every_report(client, files):
    picked = "&".join(f"companies={f}" for f in files)
    for basis in ("accrual", "cash"):
        for path in (
            f"/api/reports/combined-profit-loss?{YEAR}",
            f"/api/reports/combined-profit-loss/csv?{YEAR}",
            f"/api/reports/combined-profit-loss/print?{YEAR}",
            f"/api/reports/combined-balance-sheet?{AS_OF}",
            f"/api/reports/combined-balance-sheet/csv?{AS_OF}",
            f"/api/reports/combined-balance-sheet/print?{AS_OF}",
        ):
            r = client.get(f"{path}&basis={basis}&{picked}")
            assert r.status_code == 200, (path, r.text)
    assert client.get("/api/reports/combined-companies").status_code == 200


def test_running_the_reports_writes_nothing_on_a_server(server):
    client = _pat()
    before = _bytes(server)
    _run_every_report(client, ("alpha.db", "bravo.db"))
    # a refused company is not written to either
    assert (
        client.get(
            f"/api/reports/combined-profit-loss?{YEAR}&companies=carol.db"
        ).status_code
        == 403
    )
    assert _bytes(server, names=set(before)) == before


def test_the_other_files_are_never_written_on_a_desktop(desktop):
    """From before the app started to after every report: the sign-in, the
    list of companies and the reports read the other files and leave every
    byte of them as it was. Echo, from an older version, is not upgraded."""
    folder, before = desktop
    client = _pat()
    _run_every_report(client, ("alpha.db", "bravo.db", "delta.db", "echo.db"))
    others = {"bravo.db", "carol.db", "delta.db", "echo.db"}
    after = _bytes(folder, names=others)
    assert {k: v for k, v in after.items() if k.endswith(".db")} == {
        k: v for k, v in before.items() if k in others
    }
    # and no write-ahead log of theirs holds anything
    assert all(
        (folder / name).stat().st_size == 0 for name in after if name.endswith("-wal")
    )
    with company_reading.read_only("bravo.db") as db:
        with pytest.raises(Exception, match="readonly"):
            db.execute(text("UPDATE accounts SET name = 'changed'"))


def test_a_desktop_offers_what_the_picker_and_the_sign_in_open(desktop):
    from app.services import migration_floor

    client = _pat()
    offered = client.get("/api/reports/combined-companies").json()
    # Bravo takes the same sign-in; Delta asks for none; Carol has a sign-in
    # pat is not in; Echo is from an older version, named and left out
    assert [c["file"] for c in offered["companies"]] == [
        "alpha.db",
        "bravo.db",
        "delta.db",
    ]
    assert offered["left_out"] == [
        {
            "file": "echo.db",
            "name": "Echo Works",
            "reason": company_reading.NOT_THIS_VERSION,
        }
    ]
    assert migration_floor.MIGRATION_FLOOR not in migration_floor.heads()
    r = client.get(f"/api/reports/combined-balance-sheet?{AS_OF}&companies=carol.db")
    assert r.status_code == 403, r.text
    assert r.json() == {"detail": combined_reports.NOT_YOURS}
    data = client.get(f"/api/reports/combined-balance-sheet?{AS_OF}").json()
    assert [c["name"] for c in data["companies"]] == [
        "Alpha Hardware",
        "Bravo Rentals",
        "Delta Farms",
    ]
    assert [c["name"] for c in data["left_out"]] == ["Echo Works"]
    assert data["companies"][2]["totals"]["total_assets"] == 55.0
    text_ = client.get(f"/api/reports/combined-balance-sheet/csv?{AS_OF}").text
    assert f"Left out: Echo Works. {company_reading.NOT_THIS_VERSION}" in text_


def test_nothing_is_eliminated_and_the_report_says_so(server):
    client = _pat()
    sentence = "Amounts between these companies are not eliminated."
    assert combined_reports.NOT_ELIMINATED == sentence
    picked = "companies=alpha.db&companies=bravo.db"
    for name, dates in (("profit-loss", YEAR), ("balance-sheet", AS_OF)):
        base = f"/api/reports/combined-{name}"
        data = client.get(f"{base}?{dates}&{picked}").json()
        assert data["not_eliminated"] == sentence
        csv_text = client.get(f"{base}/csv?{dates}&{picked}").text.lstrip("\ufeff")
        assert f"Note,{sentence}" in csv_text.splitlines()
        assert "Company,Alpha Hardware; Bravo Rentals" in csv_text.splitlines()
        # the page the PDF is drawn from
        page = client.get(f"{base}/print?{dates}&{picked}")
        assert page.status_code == 200, page.text
        assert sentence in page.text
        assert escape(data["title"]) in page.text  # "&" as the page writes it
        assert "Alpha Hardware, Bravo Rentals" in page.text
        for section in combined_reports.sections(data):
            assert sentence in section["period"] and sentence in section["note"]
            assert section["columns"] == [
                "Account",
                "Alpha Hardware",
                "Bravo Rentals",
                "Total",
            ]
    assert (
        client.get("/api/reports/combined-companies").json()["not_eliminated"]
        == sentence
    )


def test_the_print_page_is_the_page_the_pdf_is_made_from(server, monkeypatch):
    """Save PDF and Print, as tests/test_report_print.py proves them for the
    other reports: one rendering, landscape, headed with the companies. The
    PDF writer is stood in for, so no PDF is made here."""
    from app.routes._print import PRINT_SCRIPT, print_html
    from app.services import pdf_service

    rendered = []

    def write(html_str):
        rendered.append(html_str)
        return b"%PDF-1.7 stand-in"

    monkeypatch.setattr(pdf_service, "_write_pdf", write)
    client = _pat()
    picked = "companies=alpha.db&companies=bravo.db"
    for name, dates, title in (
        ("profit-loss", YEAR, "Combined Profit & Loss"),
        ("balance-sheet", AS_OF, "Combined Balance Sheet"),
    ):
        rendered.clear()
        base = f"/api/reports/combined-{name}"
        pdf = client.get(f"{base}/pdf?{dates}&{picked}")
        assert pdf.status_code == 200, pdf.text
        assert pdf.headers["content-type"] == "application/pdf"
        assert f"combined-{name}_2026" in pdf.headers["content-disposition"]
        assert len(rendered) == 1
        page = client.get(f"{base}/print?{dates}&{picked}")
        assert page.status_code == 200, page.text
        assert PRINT_SCRIPT in page.text
        assert page.text == print_html(rendered[0])
        assert len(rendered) == 1  # the print page renders no PDF
        for words in (escape(title), combined_reports.NOT_ELIMINATED, "Bravo Rentals"):
            assert words in rendered[0], words
        assert "landscape" in rendered[0]


def test_the_statements_are_named_in_the_words_of_the_company_in_hand(server):
    """A nonprofit's own statements are a Statement of Activities and a
    Statement of Financial Position; its combined ones are named to match."""
    from app.services.settings_service import set_setting

    with db_module.use_company("alpha.db"):
        with db_module.SessionLocal() as db:
            set_setting(db, "company_type", "nonprofit")
            db.commit()
    client = _pat()
    pl = _combined(client, f"/api/reports/combined-profit-loss?{YEAR}")
    assert pl["title"] == "Combined Statement of Activities"
    bs = _combined(client, f"/api/reports/combined-balance-sheet?{AS_OF}")
    assert bs["title"] == "Combined Statement of Financial Position"


def test_companies_in_different_currencies_are_refused(server):
    from app.services.settings_service import set_setting

    with db_module.use_company("bravo.db"):
        with db_module.SessionLocal() as db:
            set_setting(db, "home_currency", "CAD")
            db.commit()
    client = _pat()
    r = client.get(
        f"/api/reports/combined-profit-loss?{YEAR}&companies=alpha.db&companies=bravo.db"
    )
    assert r.status_code == 400, r.text
    assert r.json()["detail"].startswith(
        "These companies do not keep their books in one currency (CAD, USD)."
    )
    assert (
        client.get(
            f"/api/reports/combined-profit-loss?{YEAR}&companies=alpha.db"
        ).status_code
        == 200
    )


def test_a_server_that_serves_one_company_is_refused(server, monkeypatch):
    from app.services import company_service

    client = _pat()
    # a PostgreSQL or Docker server: one database, no company files
    monkeypatch.setattr(company_service, "DATABASE_URL", "postgresql://books/one")
    for path in (
        f"/api/reports/combined-profit-loss?{YEAR}",
        f"/api/reports/combined-profit-loss/csv?{YEAR}",
        f"/api/reports/combined-balance-sheet?{AS_OF}",
        f"/api/reports/combined-balance-sheet/print?{AS_OF}",
    ):
        r = client.get(path)
        assert r.status_code == 409, r.text
        assert r.json() == {"detail": combined_reports.ONE_COMPANY_SERVER}
    assert combined_reports.ONE_COMPANY_SERVER.startswith(
        "This server serves one company"
    )
    offered = client.get("/api/reports/combined-companies").json()
    assert offered == {
        "available": False,
        "sentence": combined_reports.ONE_COMPANY_SERVER,
        "companies": [],
        "left_out": [],
    }


def test_an_install_with_one_company_file_has_nothing_to_combine(client):
    r = client.get(f"/api/reports/combined-profit-loss?{YEAR}")
    assert r.status_code == 409, r.text
    assert r.json() == {"detail": combined_reports.ONE_COMPANY_FILE}
    assert client.get("/api/reports/combined-companies").json()["available"] is False


def test_a_token_is_refused(server):
    from app.routes.api_tokens import issue_token

    with db_module.use_company("alpha.db"):
        with db_module.SessionLocal() as db:
            _, secret = issue_token(
                db, label="office script", role="bookkeeper", created_by="pat"
            )
    bot = TestClient(app)
    bot.headers["Authorization"] = f"Bearer {secret}"
    bot.headers["X-SlowBooks-Company"] = "alpha.db"
    # the token works, and reads its own company's statement
    assert bot.get(f"/api/reports/profit-loss?{YEAR}").status_code == 200
    for path in (
        "/api/reports/combined-companies",
        f"/api/reports/combined-profit-loss?{YEAR}",
        f"/api/reports/combined-profit-loss/csv?{YEAR}",
        f"/api/reports/combined-profit-loss/pdf?{YEAR}",
        f"/api/reports/combined-profit-loss/print?{YEAR}",
        f"/api/reports/combined-balance-sheet?{AS_OF}&companies=alpha.db",
        f"/api/reports/combined-balance-sheet/csv?{AS_OF}",
        f"/api/reports/combined-balance-sheet/pdf?{AS_OF}",
        f"/api/reports/combined-balance-sheet/print?{AS_OF}",
    ):
        r = bot.get(path)
        assert r.status_code == 403, (path, r.text)
        assert r.json() == {"detail": COMBINED_REPORTS_TOKEN_REFUSAL}
    assert "AI assistant" in COMBINED_REPORTS_TOKEN_REFUSAL


def test_no_pack_of_operations_may_hold_a_combined_report():
    import re

    from app.services.api_packs import NEVER_IN_A_PACK

    for path in (
        "/api/reports/combined-companies",
        "/api/reports/combined-profit-loss/pdf",
    ):
        assert any(re.search(never, path) for never in NEVER_IN_A_PACK), path
    assert not any(
        re.search(never, "/api/reports/profit-loss") for never in NEVER_IN_A_PACK
    )
