"""The construction developer sandbox (#1897): a second sandbox, a
Construction company of its own beside the first (#1792). Asked for by kind;
with no kind named the first sandbox is made, as it always was. Its answers
in the docs are the ones a fresh build gives, every one of them is the figure
the API answers over HTTP, Books Check finds nothing wrong in it, and a reset
rebuilds it as the kind it is and leaves the other sandbox alone.

Three builds for the whole file: one of each kind a module's fixture makes,
and the reset's."""

import json
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, close_all_sessions

import app.database as db_module
from app.main import app
from app.seed import (
    sandbox_answers,
    sandbox_books,
    sandbox_construction,
    sandbox_construction_answers,
)
from app.services import company_service, sandbox_company
from tests import made_up
from tests.conftest import _shared_factory, _test_engine, _wire_app
from tests.test_sandbox_1792 import FILE as FIRST_FILE
from tests.test_sandbox_1792 import _ledger, _refuse_reset

ROOT = Path(__file__).resolve().parents[1]
FILE = "developer-sandbox-example-builders.db"
AS_OF = "2026-12-31"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """A data folder with both sandboxes in it, as the Companies page makes
    them: the first with no kind named, then the construction one."""
    folder = tmp_path_factory.mktemp("sandboxes")
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("SLOWBOOKS_DATA_DIR", str(folder))
        first = sandbox_company.create_sandbox_company(None)
        construction = sandbox_company.create_sandbox_company(None, "construction")
    assert first["success"], first
    assert construction["success"], construction
    return folder, first, construction


@pytest.fixture(scope="module")
def answers(built):
    folder, _first, made = built
    engine = create_engine(f"sqlite:///{folder / 'companies' / made['file']}")
    with Session(engine) as session:
        yield sandbox_construction_answers.check(session)
    engine.dispose()


@pytest.fixture
def data_dir(built, tmp_path, monkeypatch):
    """The same folder, copied, for a test that changes it."""
    copy = tmp_path / "data"
    shutil.copytree(built[0], copy)
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(copy))
    return copy


@pytest.fixture
def api(data_dir):
    """The construction sandbox as the company the server has open: a
    signed-in administrator's client over a copy of its file. The app's own
    sessions are pointed at it too, as conftest's db_engine points them at
    the suite's database, and put back afterward."""
    engine = _test_engine(f"sqlite:///{(data_dir / 'companies' / FILE).as_posix()}")
    connection = engine.connect()
    outer = connection.begin()
    was = db_module.engine, db_module.SessionLocal
    db_module.engine = engine
    db_module.SessionLocal = _shared_factory(connection)
    _wire_app(db_module.SessionLocal)
    client = TestClient(app)
    try:
        r = client.post("/api/auth/setup", json={"password": made_up.password()})
        assert r.status_code == 200, r.text
        yield client
    finally:
        app.dependency_overrides.clear()
        close_all_sessions()
        outer.rollback()
        connection.close()
        db_module.engine, db_module.SessionLocal = was
        engine.dispose()


def _published() -> dict:
    path = ROOT / "docs" / "sandbox" / "construction-expected-answers.json"
    return json.loads(path.read_text(encoding="utf-8"))


# -- two sandboxes, each a company of its own ---------------------------------


def test_both_are_there_each_a_company_of_its_own(built, data_dir, client):
    _folder, first, construction = built
    assert construction["name"] == sandbox_company.CONSTRUCTION_NAME
    assert construction["file"] == FILE
    assert construction["kind"] == "construction"
    assert construction["made"]["jobs"] == 2
    manifest = json.loads((data_dir / "companies.json").read_text())
    assert manifest["companies"] == [
        {"name": first["name"], "file": FIRST_FILE, "sandbox": True},
        {"name": construction["name"], "file": FILE, "sandbox": True},
    ]
    listed = {c["file"]: c for c in client.get("/api/companies").json()}
    assert set(listed) == {FIRST_FILE, FILE}
    assert all(c["sandbox"] is True and c["sample"] is False for c in listed.values())


def test_with_no_kind_named_it_is_the_first_sandbox_as_before(built):
    """The answer has no kind in it, the company is the one 2.34.0 made, and
    its published answers still hold for it."""
    folder, first, _construction = built
    assert first["name"] == sandbox_company.SANDBOX_NAME
    assert first["file"] == FIRST_FILE
    assert set(first) == {"success", "name", "file", "sandbox", "made"}
    assert first["made"]["employees"] == len(sandbox_books.PEOPLE)
    engine = create_engine(f"sqlite:///{folder / 'companies' / FIRST_FILE}")
    with Session(engine) as session:
        still = sandbox_answers.check(session)
    engine.dispose()
    docs = ROOT / "docs" / "sandbox"
    assert (docs / "expected-answers.json").read_text(
        encoding="utf-8"
    ) == sandbox_answers.as_json(still)
    assert (docs / "expected-answers.md").read_text(
        encoding="utf-8"
    ) == sandbox_answers.as_markdown(still)
    assert still["differences"] == []
    with closing(sqlite3.connect(folder / "companies" / FIRST_FILE)) as conn:
        settings = dict(conn.execute("SELECT key, value FROM settings"))
    assert settings[sandbox_books.SANDBOX_KEY] == sandbox_books.SANDBOX_VERSION
    assert settings.get("company_type", "business") == "business"


def test_a_kind_that_is_not_one_is_refused(client, monkeypatch, tmp_path):
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))

    def never(*_args, **_kwargs):
        raise AssertionError("nothing is made for a kind that is not one")

    monkeypatch.setattr(company_service, "_init_company_db", never)
    r = client.post("/api/companies/sandbox", json={"kind": "restaurant"})
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == "kind must be one of: construction, general"
    r = client.post(
        "/api/companies/sandbox/reset", json={"company": FILE, "kind": "restaurant"}
    )
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == "kind must be one of: construction, general"
    assert not (tmp_path / "companies.json").exists()


# -- the books ----------------------------------------------------------------


def test_it_is_a_construction_company_marked_a_sandbox(built):
    folder, _first, made = built
    with closing(sqlite3.connect(folder / "companies" / made["file"])) as conn:
        settings = dict(conn.execute("SELECT key, value FROM settings"))
    assert settings["company_type"] == "construction"
    assert settings["company_name"] == sandbox_company.CONSTRUCTION_NAME
    mark = settings[sandbox_books.SANDBOX_KEY]
    assert mark == sandbox_construction.SANDBOX_VERSION
    assert sandbox_company.kind_of(mark) == "construction"
    assert sandbox_company.kind_of(sandbox_books.SANDBOX_VERSION) == "general"


def test_the_books_balance_and_every_date_is_written_down(built):
    folder, _first, made = built
    rows = _ledger(folder / "companies" / made["file"])
    assert sum(r[8] for r in rows) == pytest.approx(sum(r[9] for r in rows))
    days = sorted({r[1] for r in rows})
    assert days[0] == sandbox_construction.BOOKS_BEGAN.isoformat()
    assert days[-1] <= sandbox_construction.YEAR_END.isoformat()
    # no document took today's date for its own
    with closing(sqlite3.connect(folder / "companies" / made["file"])) as conn:
        dated = [
            day
            for table, column in (
                ("invoices", "date"),
                ("bills", "date"),
                ("pay_applications", "date"),
                ("change_orders", "date"),
                ("purchase_orders", "date"),
                ("estimates", "date"),
                ("time_entries", "date"),
                ("incoming_lien_waivers", "received_date"),
            )
            for (day,) in conn.execute(f"SELECT {column} FROM {table}")  # noqa: S608
        ]
    assert dated and all(
        sandbox_construction.BOOKS_BEGAN.isoformat() <= str(day)[:10] <= AS_OF
        for day in dated
    )


def test_nothing_in_it_could_be_a_real_persons_or_companys(built):
    folder, _first, made = built
    with closing(sqlite3.connect(folder / "companies" / made["file"])) as conn:
        ids = [v for (v,) in conn.execute("SELECT tax_id FROM vendors") if v]
        people = conn.execute("SELECT ssn_last_four FROM employees").fetchall()
        ein = conn.execute(
            "SELECT value FROM settings WHERE key = 'company_tax_id'"
        ).fetchone()[0]
    assert ids and all(v.startswith("00-") for v in [*ids, ein])
    assert sorted(p for (p,) in people) == ["0011", "0012"]
    assert all(p.ssn_last_four.startswith("00") for p in sandbox_construction.PEOPLE)


def test_the_answers_in_the_docs_are_what_a_fresh_build_gives(answers):
    docs = ROOT / "docs" / "sandbox"
    again = (
        "run scripts/build_sandbox.py with --kind construction --answers docs/sandbox"
    )
    assert (docs / "construction-expected-answers.json").read_text(
        encoding="utf-8"
    ) == sandbox_construction_answers.as_json(answers), again
    assert (docs / "construction-expected-answers.md").read_text(
        encoding="utf-8"
    ) == sandbox_construction_answers.as_markdown(answers), again


def test_the_app_and_the_answers_differ_nowhere(answers):
    assert sandbox_construction_answers.KNOWN_DIFFERENCES == ()
    assert answers["differences"] == []


def test_a_difference_nobody_knew_of_stops_the_answers(built, monkeypatch):
    folder, _first, made = built
    figures = sandbox_construction_answers.app_figures

    def a_dollar_out(db):
        got = figures(db)
        got["pay_applications"]["application_1"]["net_due"] += 1
        return got

    monkeypatch.setattr(sandbox_construction_answers, "app_figures", a_dollar_out)
    engine = create_engine(f"sqlite:///{folder / 'companies' / made['file']}")
    with Session(engine) as session:
        with pytest.raises(sandbox_answers.SandboxMismatch, match="application_1"):
            sandbox_construction_answers.check(session)
    engine.dispose()


def test_each_case_is_there_by_figures_typed_here(answers):
    """The cases by their own figures, worked by hand."""
    want = sandbox_construction_answers._flat(answers["expected"])

    def money(path):
        return f"{want[path]:.2f}"

    library, clinic = "jobs.Library addition", "jobs.Clinic remodel"
    assert money(f"{library}.original_contract_sum") == "240000.00"
    # 5,000.00 of cost marked up 10%
    assert money(f"{library}.approved_change_orders") == "5500.00"
    assert money(f"{library}.contract_sum_to_date") == "245500.00"
    assert money(f"{library}.pending_change_orders.price") == "4400.00"
    assert money(f"{library}.billed_to_date") == "73000.00"
    assert money(f"{library}.retainage_held") == "7300.00"
    # 30,000 and 18,000 on the commitments, 12,000 with none, 2,312 of hours
    assert money(f"{library}.cost_to_date") == "62312.00"
    assert money(f"{library}.profitability.gross_profit") == "10688.00"
    assert want[f"{clinic}.original_contract_sum"] is None
    assert money(f"{clinic}.cost_to_date") == "7006.00"
    assert money(f"{clinic}.fee") == "700.60"
    assert money("pay_applications.application_1.net_due") == "65700.00"
    assert want["pay_applications.application_2.status"] == "draft"
    assert money("pay_applications.application_2.net_due") == "88650.00"
    # 65,700.00 invoiced on September 30, 40,000.00 of it paid
    assert money("receivables_aging.Made-Up Library District.over_90") == "25700.00"
    assert money("payables_aging.Placeholder Lumber Supply.over_60") == "18000.00"
    assert money("retainage_payable") == "3000.00"
    lapsed = "subcontractors.Lapsed Certificate Electric"
    assert want[f"{lapsed}.insurance_lapsed_by_the_years_end"] is True
    assert want[f"{lapsed}.w9_on_file"] is True
    week = "certified_payroll.weeks.2026-10-10"
    # 40 hours at 36.00, 2 at 54.00, and 12.00 of fringes for each of the 42
    assert money(f"{week}.lines.Laborer, Lars.gross_on_this_project") == "2052.00"
    assert money(f"{week}.total_gross_on_this_project") == "3972.00"
    assert want["estimate.status"] == "pending"


# -- the same figures, read through the API over HTTP -------------------------


def _get(api, path, **params):
    r = api.get(path, params=params)
    assert r.status_code == 200, (path, r.text)
    return r.json()


def _aging(report, name) -> dict:
    columns = ("current", "over_30", "over_60", "over_90", "total")
    return {row[name]: {c: row[c] for c in columns} for row in report["items"]}


def _over_http(api) -> dict:
    """Every published figure as a program would read it: one GET each, in
    the shape of the published answers."""
    jobs = {j["name"]: j["id"] for j in _get(api, "/api/jobs")}
    library = jobs["Library addition"]
    profit = {
        r["job_id"]: r for r in _get(api, "/api/jobs/profitability", end_date=AS_OF)
    }
    budget = {
        r["job_id"]: r for r in _get(api, "/api/jobs/budget-vs-actual", end_date=AS_OF)
    }
    out = {"jobs": {}, "pay_applications": {}, "commitments": {}}
    for name, job_id in jobs.items():
        contract = _get(api, f"/api/jobs/{job_id}/contract")["contract"]
        pending = _get(api, "/api/change-orders/pending-summary", job_id=job_id)
        out["jobs"][name] = {
            "contract_type": contract["contract_type"],
            "original_contract_sum": contract["original_contract_amount"],
            "approved_change_orders": contract["changes"],
            "contract_sum_to_date": contract["contract_amount"],
            "pending_change_orders": {
                key: pending[key]
                for key in ("count", "cost", "price", "contract_if_all_approved")
            },
            "billed_to_date": contract["billed_to_date"],
            "retainage_held": contract["retainage"]["outstanding"],
            "cost_to_date": contract["cost_to_date"],
            "fee": contract["fee"],
            "budget": {
                "original": budget[job_id]["original"],
                "approved_changes": budget[job_id]["changes"],
                "revised": budget[job_id]["revised"],
                "committed_open": budget[job_id]["committed"],
                "actual": budget[job_id]["actual"],
            },
            "profitability": {
                key: profit[job_id][key]
                for key in ("income", "total_costs", "gross_profit")
            },
        }
    for a in _get(api, "/api/pay-applications", job_id=library):
        out["pay_applications"][f"application_{a['application_no']}"] = {
            "status": a["status"],
            "date": a["date"],
            **{
                key: a["totals"][key]
                for key in (
                    "scheduled_total",
                    "previous_total",
                    "this_period_total",
                    "completed_to_date",
                    "retainage_to_date",
                    "retainage_this_period",
                    "total_earned_less_retainage",
                    "previous_applications",
                    "net_due",
                    "balance_to_finish_total",
                )
            },
        }
    held = 0
    for po in sorted(_get(api, "/api/purchase-orders"), key=lambda po: po["id"]):
        billing = _get(api, f"/api/purchase-orders/{po['id']}/pay-app")
        out["commitments"][po["vendor_name"]] = {
            "kind": po["commitment_type"],
            "status": po["status"],
            "total": billing["scheduled_total"],
            "billed": billing["billed_total"],
            "remaining": sum(line["remaining"] for line in billing["lines"]),
            "retainage_held": billing["retainage_outstanding"],
        }
        held += billing["retainage_outstanding"]
    out["receivables_aging"] = _aging(
        _get(api, "/api/reports/ar-aging", as_of_date=AS_OF), "customer_name"
    )
    out["payables_aging"] = _aging(
        _get(api, "/api/reports/ap-aging", as_of_date=AS_OF), "vendor_name"
    )
    out["retainage_payable"] = held
    out["subcontractors"] = {
        v["name"]: {
            "w9_on_file": v["w9_on_file"],
            "insured_until": v["coi_expires"],
            "insurance_lapsed_by_the_years_end": v["coi_expires"] < AS_OF,
        }
        for v in _get(api, "/api/vendors")
        if v["vendor_type"] == "sub"
    }
    out["lien_waivers_received"] = {
        w["vendor_name"]: {
            "kind": w["waiver_type"],
            "amount": w["amount"],
            "through": w["through_date"],
            "received": w["received_date"],
        }
        for w in _get(api, "/api/incoming-lien-waivers")
    }
    certified = _get(api, f"/api/union/certified/jobs/{library}")
    weeks = {}
    for ending in sorted(w["week_ending"] for w in certified["weeks"]):
        report = _get(
            api, "/api/union/certified/report", job_id=library, week_ending=ending
        )
        weeks[ending] = {
            "payroll_number": report["payroll_number"],
            "lines": {
                line["name"]: {
                    "classification": line["classification"],
                    "straight_time_hours": line["total_st"],
                    "overtime_hours": line["total_ot"],
                    "straight_time_rate": line["rate_st"],
                    "overtime_rate": line["rate_ot"],
                    "cash_fringe_an_hour": line["cash_fringe"],
                    "gross_on_this_project": line["gross_project"],
                    "gross_for_all_work_in_the_pay_period": line["money"][
                        "gross_all_work"
                    ],
                }
                for line in report["lines"]
            },
            "total_gross_on_this_project": report["total_gross_project"],
        }
    (run,) = _get(api, "/api/payroll")
    out["certified_payroll"] = {
        "pay_period": {"start": run["period_start"], "end": run["period_end"]},
        "weeks": weeks,
    }
    (listed,) = _get(api, "/api/estimates")
    estimate = _get(api, f"/api/estimates/{listed['id']}")
    out["estimate"] = {
        "customer": estimate["customer_name"],
        "status": estimate["status"],
        "cost": estimate["totals"]["cost_total"],
        "total": estimate["total"],
    }
    return out


def test_every_published_answer_is_the_figure_the_api_answers(api):
    published = _published()
    assert published["sandbox"] == sandbox_construction.SANDBOX_VERSION
    assert published["as_of"] == AS_OF
    assert published["differences"] == []
    # money as the answers file writes it: dollars and cents, as text
    read = json.loads(sandbox_construction_answers.as_json(_over_http(api)))
    assert read == published["expected"]
    # and each case points at figures that are in them
    flat = sandbox_construction_answers._flat(published["expected"])
    for case in published["cases"]:
        for path, value in case["figures"].items():
            assert flat[path] == value, path


def test_books_check_finds_nothing_wrong_in_it(api):
    for as_of in (AS_OF, None):  # the year's end, and today
        params = {"as_of": as_of} if as_of else {}
        report = _get(api, "/api/reports/books-check", **params)
        by_status = {}
        for row in report["rows"]:
            by_status.setdefault(row["status"], []).append(row["key"])
        assert set(by_status) <= {"pass", "not_checked"}, by_status
        assert {
            "ar_aging",
            "ap_aging",
            "payroll_liabilities",
            "retainage_receivable",
            "retainage_payable",
        } <= set(by_status["pass"])
        assert all(row["ok"] is not False for row in report["rows"])


def test_the_sign_in_status_says_sandbox_in_it(api):
    assert api.get("/api/auth/status").json()["sandbox"] is True


# -- the reset ----------------------------------------------------------------


def test_a_reset_rebuilds_it_and_leaves_the_first_sandbox_alone(
    built, data_dir, client
):
    path = data_dir / "companies" / FILE
    first = data_dir / "companies" / FIRST_FILE
    start, first_was = _ledger(path), first.read_bytes()
    with closing(sqlite3.connect(path)) as conn:
        conn.execute("DELETE FROM transaction_lines WHERE id > 10")
        conn.execute("UPDATE vendors SET name = 'Changed ' || id")
        conn.execute("DELETE FROM pay_applications")
        conn.commit()
    assert _ledger(path) != start

    # named as the wrong kind, either sandbox is refused and left as it is
    was = path.read_bytes()
    r = client.post(
        "/api/companies/sandbox/reset", json={"company": FILE, "kind": "general"}
    )
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == sandbox_company.NOT_THAT_KIND
    r = client.post(
        "/api/companies/sandbox/reset",
        json={"company": FIRST_FILE, "kind": "construction"},
    )
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == sandbox_company.NOT_THAT_KIND
    assert path.read_bytes() == was and first.read_bytes() == first_was

    # with no kind named it is rebuilt as the kind its own books say
    r = client.post("/api/companies/sandbox/reset", json={"company": FILE})
    assert r.status_code == 200, r.text
    assert r.json()["kind"] == "construction"
    assert r.json()["name"] == sandbox_company.CONSTRUCTION_NAME
    # the second build of this file: the same ledger, id for id
    assert _ledger(path) == start
    with closing(sqlite3.connect(path)) as conn:
        names = {n for (n,) in conn.execute("SELECT name FROM vendors")}
        assert names == {v.name for v in sandbox_construction.VENDORS}
        settings = dict(conn.execute("SELECT key, value FROM settings"))
        assert conn.execute("SELECT COUNT(*) FROM pay_applications").fetchone() == (2,)
    assert settings["company_name"] == sandbox_company.CONSTRUCTION_NAME
    assert settings["company_type"] == "construction"
    assert settings[sandbox_books.SANDBOX_KEY] == sandbox_construction.SANDBOX_VERSION
    assert first.read_bytes() == first_was
    assert sorted(p.name for p in (data_dir / "companies").iterdir()) == sorted(
        [FILE, FIRST_FILE]
    )


def test_the_reset_keeps_its_guard_rails_for_this_kind(data_dir, client, monkeypatch):
    def never(*_args, **_kwargs):
        raise AssertionError("nothing is built for a refused reset")

    monkeypatch.setattr(company_service, "_init_company_db", never)
    path = data_dir / "companies" / FILE
    # a copy whose books have no mark, though the list calls it a sandbox
    real = data_dir / "companies" / "real.db"
    shutil.copy(path, real)
    with closing(sqlite3.connect(real)) as conn:
        conn.execute("DELETE FROM settings WHERE key = ?", (sandbox_books.SANDBOX_KEY,))
        conn.commit()
    manifest = json.loads((data_dir / "companies.json").read_text())
    manifest["companies"].append({"name": "Real", "file": "real.db", "sandbox": True})
    (data_dir / "companies.json").write_text(json.dumps(manifest))
    was = real.read_bytes()
    for body in ({}, {"kind": "construction"}):
        r = client.post(
            "/api/companies/sandbox/reset", json={"company": "real.db", **body}
        )
        assert r.status_code == 400, r.text
        assert r.json()["detail"] == sandbox_company.NOT_A_SANDBOX
    assert real.read_bytes() == was
    # one that cannot be read, as a sandbox encrypted since it was made is
    real.write_bytes(b"x" * 4096)
    assert _refuse_reset(client, "real.db") == sandbox_company.ENCRYPTED
    # the construction sandbox itself, while it is the company open
    monkeypatch.setattr(company_service, "_current_company_file", lambda: FILE)
    was = path.read_bytes()
    assert _refuse_reset(client, FILE) == sandbox_company.IS_OPEN
    assert path.read_bytes() == was


def test_only_an_administrator_makes_or_resets_this_kind(client, monkeypatch):
    calls = []

    def stub(*args):
        calls.append(args[1:])
        return {"success": True}

    monkeypatch.setattr("app.routes.companies.create_sandbox_company", stub)
    monkeypatch.setattr("app.routes.companies.reset_sandbox_company", stub)
    asks = (
        ("/api/companies/sandbox", {"kind": "construction"}),
        ("/api/companies/sandbox/reset", {"company": FILE, "kind": "construction"}),
    )
    for role in ("bookkeeper", "accountant", "readonly"):
        made = client.post("/api/tokens", json={"label": f"as-{role}", "role": role})
        assert made.status_code == 201, made.text
        other = TestClient(app)
        other.headers["Authorization"] = f"Bearer {made.json()['token']}"
        for path, body in asks:
            assert other.post(path, json=body).status_code == 403, (role, path)
    # and no token is an administrator: both stay with a sign-in
    made = client.post("/api/tokens", json={"label": "as-admin", "role": "admin"})
    assert made.status_code == 400, made.text
    assert not calls
    assert client.post(asks[0][0], json=asks[0][1]).status_code == 201
    assert client.post(asks[1][0], json=asks[1][1]).status_code == 200
    # the kind is handed on as it was named; none named is none handed on
    assert client.post(asks[0][0], json={}).status_code == 201
    assert client.post(asks[0][0]).status_code == 201
    assert client.post(asks[1][0], json={"company": FILE}).status_code == 200
    assert calls == [
        ("construction",),
        (FILE, "construction"),
        (None,),
        (None,),
        (FILE, None),
    ]
