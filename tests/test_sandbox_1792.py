"""The developer sandbox (#1792): a made-up company to build a program
against. Its books are the same at every build, the answers the docs carry
are the ones a fresh build gives, the app's forms agree with figures worked
out apart from the app wherever KNOWN_DIFFERENCES does not say otherwise, and
the reset rebuilds a sandbox and refuses every other company.

Two builds for the whole file: one a module's fixture makes, one the reset."""

import json
import shutil
import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.main import app
from app.models.settings import Settings
from app.models.transactions import Transaction, TransactionLine
from app.seed import sandbox_answers, sandbox_books
from app.services import company_service, sandbox_company

ROOT = Path(__file__).resolve().parents[1]
FILE = "developer-sandbox-example-property-services.db"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A data folder with one sandbox in it, as the Companies page makes it."""
    folder = tmp_path_factory.mktemp("sandbox")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SLOWBOOKS_DATA_DIR", str(folder))
        made = sandbox_company.create_sandbox_company(None)
    assert made["success"], made
    return folder, made


@pytest.fixture(scope="module")
def answers(built):
    folder, made = built
    engine = create_engine(f"sqlite:///{folder / 'companies' / made['file']}")
    with Session(engine) as session:
        yield sandbox_answers.check(session)
    engine.dispose()


@pytest.fixture
def data_dir(built, tmp_path, monkeypatch):
    """The same folder, copied, for a test that changes it."""
    copy = tmp_path / "data"
    shutil.copytree(built[0], copy)
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(copy))
    return copy


def _ledger(path: Path) -> list:
    """Every posting, and what it posted for, in the order entered."""
    with closing(sqlite3.connect(path)) as conn:
        return conn.execute(
            "SELECT t.id, t.date, t.description, t.reference, t.source_type, "
            "t.source_id, l.id, l.account_id, l.debit, l.credit, l.class_id, "
            "l.job_id, l.cost_code_id FROM transactions t "
            "JOIN transaction_lines l ON l.transaction_id = t.id "
            "ORDER BY t.id, l.id"
        ).fetchall()


def _company_in_hand(session) -> tuple:
    return (
        session.query(Transaction).count(),
        session.query(TransactionLine).count(),
        sorted((s.key, s.value) for s in session.query(Settings).all()),
    )


def test_it_is_a_company_of_its_own_marked_a_sandbox(built, data_dir, client):
    _folder, made = built
    assert made["name"] == sandbox_company.SANDBOX_NAME
    assert made["file"] == FILE
    assert made["made"]["employees"] == 5
    manifest = json.loads((data_dir / "companies.json").read_text())
    assert manifest["companies"] == [
        {"name": made["name"], "file": FILE, "sandbox": True}
    ]
    (listed,) = client.get("/api/companies").json()
    assert listed["sandbox"] is True
    assert listed["sample"] is False


def test_the_books_balance_and_stay_inside_the_year(built):
    folder, made = built
    rows = _ledger(folder / "companies" / made["file"])
    assert sum(r[8] for r in rows) == pytest.approx(sum(r[9] for r in rows))
    # but for the van's opening balance, the day before the books began
    days = sorted({r[1] for r in rows})
    assert days[0] == "2025-12-31" and days[1] == "2026-01-01"
    assert days[-1] == "2026-12-31"


def test_nothing_in_it_could_be_a_real_persons_or_companys(built):
    folder, made = built
    with closing(sqlite3.connect(folder / "companies" / made["file"])) as conn:
        ids = [v for (v,) in conn.execute("SELECT tax_id FROM vendors") if v]
        full = conn.execute("SELECT * FROM employees").fetchall()
        ein = conn.execute(
            "SELECT value FROM settings WHERE key = 'company_tax_id'"
        ).fetchone()[0]
    assert ids and all(v.startswith("00-") for v in [*ids, ein])
    assert len(full) == 5
    assert all(p.ssn_last_four.startswith("000") for p in sandbox_books.PEOPLE)


def test_the_answers_in_the_docs_are_what_a_fresh_build_gives(answers):
    docs = ROOT / "docs" / "sandbox"
    again = "run scripts/build_sandbox.py with --answers docs/sandbox"
    assert (docs / "expected-answers.json").read_text(
        encoding="utf-8"
    ) == sandbox_answers.as_json(answers), again
    assert (docs / "expected-answers.md").read_text(
        encoding="utf-8"
    ) == sandbox_answers.as_markdown(answers), again


def test_the_app_and_the_answers_differ_nowhere(answers):
    """check() refuses a difference nobody listed; none is listed (941 line
    2, 940 lines 3 and 4 and the 1099 threshold for one tax ID were, until
    the app was corrected), so one that comes back is seen here."""
    assert sandbox_answers.KNOWN_DIFFERENCES == ()
    assert answers["differences"] == []


def test_a_difference_nobody_knew_of_stops_the_answers(built, monkeypatch):
    folder, made = built
    figures = sandbox_answers.app_figures

    def a_dollar_out(db):
        got = figures(db)
        got["form_941"]["quarter_1"]["total_wages"] += 1
        return got

    monkeypatch.setattr(sandbox_answers, "app_figures", a_dollar_out)
    engine = create_engine(f"sqlite:///{folder / 'companies' / made['file']}")
    with Session(engine) as session:
        with pytest.raises(sandbox_answers.SandboxMismatch, match="quarter_1"):
            sandbox_answers.check(session)
    engine.dispose()


def test_each_awkward_case_is_there(answers):
    """The cases by their own figures, typed here from the published rates."""
    want = answers["expected"]
    w2 = {name: form for name, form in want["w2"].items()}

    def money(value):
        return f"{value:.2f}"

    olive = w2["Olive Overbase"]
    assert money(olive["box3_ss_wages"]) == "184500.00"
    assert money(olive["box4_ss_tax_withheld"]) == "11439.00"
    assert money(olive["box5_medicare_wages"]) == "240000.00"
    # 1.45% of it all and 0.9% of what is over $200,000
    assert money(olive["box6_medicare_tax_withheld"]) == "3840.00"
    # 240,000 less the 12,000 deferred, and the 7,200 premium
    assert money(olive["box1_federal_wages"]) == "235200.00"
    assert set(w2["Tess Twostates"]["states"]) == {"IL", "IN"}
    assert w2["Lee Leftinmay"]["box1_federal_wages"] < 7000
    assert [q["line_1_employees"] for q in want["form_941"].values()] == [4, 3, 4, 4]
    # four at $7,000 and Lee's whole pay
    assert money(want["form_940"]["futa_taxable_wages"]) == "33899.50"
    nec = {
        n: (money(v["total_paid"]), v["reportable"])
        for n, v in want["form_1099_nec"].items()
    }
    assert nec["Partly By Card Repairs"] == ("3000.00", True)
    assert nec["Entered As Expense Cleaning"] == ("2450.00", True)
    assert nec["Just Under Landscaping"] == ("1999.99", False)
    assert nec["Exactly At Painting"] == ("2000.00", True)
    assert nec["Just Over Plumbing"] == ("2000.01", True)
    assert nec["No Form On File Roofing"] == ("2600.00", True)
    assert "Incorporated Insurance Corp" not in nec
    misc = want["form_1099_misc"]["Office Landlord Holdings"]
    assert money(misc["total_paid"]) == "18000.00"
    classes = want["profit_and_loss_by_class"]
    assert money(classes["Cedar Lane"]["net_income"]) == "-2888.86"
    assert money(want["trial_balance"]["accounts"]["6810"]) == "6810.00"


def test_a_reset_puts_it_back_and_touches_nothing_else(
    built, data_dir, client, seed_accounts, db_session
):
    path = data_dir / "companies" / FILE
    start = _ledger(path)
    other = data_dir / "companies" / "kept.db"
    other.write_bytes(b"not looked at")
    before = _company_in_hand(db_session)
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("DELETE FROM transaction_lines WHERE id > 100")
        conn.execute("UPDATE vendors SET name = 'Changed ' || id")
        conn.commit()
    assert _ledger(path) != start

    r = client.post("/api/companies/sandbox/reset", json={"company": FILE})
    assert r.status_code == 200, r.text
    # the second build of this file: the same ledger, id for id
    assert _ledger(path) == start
    with closing(sqlite3.connect(path)) as conn:
        names = {n for (n,) in conn.execute("SELECT name FROM vendors")}
        assert names == {v.name for v in sandbox_books.VENDORS}
        assert conn.execute(
            "SELECT value FROM settings WHERE key = 'company_name'"
        ).fetchone() == (sandbox_company.SANDBOX_NAME,)
    assert other.read_bytes() == b"not looked at"
    assert sorted(p.name for p in (data_dir / "companies").iterdir()) == [
        FILE,
        "kept.db",
    ]
    db_session.expire_all()
    assert _company_in_hand(db_session) == before


def _refuse_reset(client, company) -> str:
    r = client.post("/api/companies/sandbox/reset", json={"company": company})
    assert r.status_code == 400, r.text
    return r.json()["detail"]


def test_a_reset_refuses_a_company_that_is_not_a_sandbox(data_dir, client, monkeypatch):
    def never(*_args, **_kwargs):
        raise AssertionError("nothing is built for a refused reset")

    monkeypatch.setattr(company_service, "_init_company_db", never)
    # a company whose books have no mark, though the list calls it a sandbox
    path = data_dir / "companies" / FILE
    real = data_dir / "companies" / "real.db"
    shutil.copy(path, real)
    with closing(sqlite3.connect(real)) as conn:
        conn.execute("DELETE FROM settings WHERE key = ?", (sandbox_books.SANDBOX_KEY,))
        conn.commit()
    manifest = json.loads((data_dir / "companies.json").read_text())
    manifest["companies"].append({"name": "Real", "file": "real.db", "sandbox": True})
    (data_dir / "companies.json").write_text(json.dumps(manifest))
    was = real.read_bytes()
    assert _refuse_reset(client, "real.db") == sandbox_company.NOT_A_SANDBOX
    assert real.read_bytes() == was

    # one that cannot be read, as a sandbox encrypted since it was made is:
    # it is not reset, and the sentence says why
    real.write_bytes(b"x" * 4096)
    was = real.read_bytes()
    assert _refuse_reset(client, "real.db") == sandbox_company.ENCRYPTED
    assert "encrypted" in sandbox_company.ENCRYPTED
    # it names only steps the app has: there is no removing a company
    assert "Turn its encryption off" in sandbox_company.ENCRYPTED
    assert "Remove" not in sandbox_company.ENCRYPTED
    assert real.read_bytes() == was
    # the same file where the list does not call it a sandbox
    manifest["companies"][-1].pop("sandbox")
    (data_dir / "companies.json").write_text(json.dumps(manifest))
    assert _refuse_reset(client, "real.db") == sandbox_company.NOT_A_SANDBOX
    assert real.read_bytes() == was
    # one not in the list, and a path
    for name in ("elsewhere.db", f"../companies/{FILE}", ""):
        assert _refuse_reset(client, name) == sandbox_company.NOT_LISTED

    # the sandbox itself, while it is the company open
    monkeypatch.setattr(company_service, "_current_company_file", lambda: FILE)
    was = path.read_bytes()
    assert _refuse_reset(client, FILE) == sandbox_company.IS_OPEN
    assert path.read_bytes() == was


def test_a_build_that_fails_leaves_the_sandbox_as_it_was(data_dir, client, monkeypatch):
    def broken(*_args, **_kwargs):
        raise RuntimeError("no")

    monkeypatch.setattr(company_service, "_init_company_db", broken)
    path = data_dir / "companies" / FILE
    was = path.read_bytes()
    assert _refuse_reset(client, FILE) == sandbox_company.NOT_BUILT
    assert path.read_bytes() == was
    assert [p.name for p in path.parent.iterdir()] == [FILE]


def test_only_an_administrator_makes_or_resets_one(client, monkeypatch):
    calls = []

    def stub(*args):
        calls.append(args)
        return {"success": True}

    monkeypatch.setattr("app.routes.companies.create_sandbox_company", stub)
    monkeypatch.setattr("app.routes.companies.reset_sandbox_company", stub)
    asks = (
        ("/api/companies/sandbox", {}),
        ("/api/companies/sandbox/reset", {"company": FILE}),
    )
    for role in ("bookkeeper", "accountant", "readonly"):
        made = client.post("/api/tokens", json={"label": f"as-{role}", "role": role})
        assert made.status_code == 201, made.text
        other = TestClient(app)
        other.headers["Authorization"] = f"Bearer {made.json()['token']}"
        for path, body in asks:
            assert other.post(path, json=body).status_code == 403, (role, path)
    assert not calls
    assert client.post(asks[0][0], json={}).status_code == 201
    assert client.post(asks[1][0], json=asks[1][1]).status_code == 200
    assert len(calls) == 2


def test_the_sign_in_status_says_sandbox_only_in_one(client, db_session):
    assert "sandbox" not in client.get("/api/auth/status").json()
    # no setting a person saves can make a company a sandbox
    client.put("/api/settings", json={sandbox_books.SANDBOX_KEY: "yes"})
    assert "sandbox" not in client.get("/api/auth/status").json()
    db_session.add(Settings(key=sandbox_books.SANDBOX_KEY, value="1"))
    db_session.commit()
    assert client.get("/api/auth/status").json()["sandbox"] is True


def test_it_is_built_only_into_an_empty_company(db_session, seed_accounts):
    db_session.add(Transaction(date=date(2026, 1, 1), description="a real one"))
    db_session.commit()
    with pytest.raises(ValueError, match="new, empty company"):
        sandbox_books.build(db_session)
    assert not sandbox_books.is_sandbox(db_session)
