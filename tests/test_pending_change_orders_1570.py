"""The pending change order log (#1570): scope priced but not yet approved,
kept on the app's own potential and owner change orders (sent to, sent on,
notes, a withdrawn status), shown as exposure beside the job's contract and
budget, listed per job and across jobs, and turned into a change order once.

Pending items are exposure, not contract: they post nothing and move no
contract or budget figure."""

from pathlib import Path

from sqlalchemy import func

from app.models.accounts import Account
from app.models.change_orders import ChangeOrder
from app.models.job_costing import JobBudget
from app.models.jobs import Job
from app.models.transactions import Transaction, TransactionLine
from tests.test_change_orders import LABOR, MATERIAL, _co, _contract, _job
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]


def _construction(client):
    r = client.put("/api/settings", json={"company_type": "construction"})
    assert r.status_code == 200, r.text


def _contract_job(client, customer_id, name="Tower"):
    job = _job(client, customer_id, name=name)
    _contract(
        client,
        job["id"],
        contract_type="lump_sum",
        contract_amount=100000,
    )
    return job


def _books(db) -> tuple:
    """Every figure a pending change order must leave alone: the ledger
    (entries, lines, each account's balance), each job's contract sum and
    the budget rows."""
    db.expire_all()
    return (
        db.query(func.count(Transaction.id)).scalar(),
        db.query(func.count(TransactionLine.id)).scalar(),
        sorted((a.id, str(a.balance)) for a in db.query(Account).all()),
        sorted((j.id, str(j.contract_amount)) for j in db.query(Job).all()),
        db.query(func.count(JobBudget.id)).scalar(),
        str(db.query(func.coalesce(func.sum(JobBudget.amount), 0)).scalar()),
        str(db.query(func.coalesce(func.sum(JobBudget.revenue_amount), 0)).scalar()),
    )


# ── Exposure, not contract ────────────────────────────────────────────────


def test_a_pending_item_posts_nothing_and_moves_no_contract_or_budget(
    client, db_session, seed_accounts, seed_customer
):
    _construction(client)
    job = _contract_job(client, seed_customer.id)
    tree_before = client.get(f"/api/jobs/{job['id']}/cost-tree").json()["totals"]
    before = _books(db_session)

    pco = _co(
        client,
        job["id"],
        [LABOR, MATERIAL],
        kind="pco",
        sent_to="Owner's rep",
        notes="Priced from the field walk",
    )
    r = client.post(
        f"/api/change-orders/{pco['id']}/submit",
        json={"sent_to": "Owner's rep", "sent_on": "2026-10-05"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending"
    assert r.json()["sent_on"] == "2026-10-05"
    owner = _co(client, job["id"], [MATERIAL])
    assert client.post(f"/api/change-orders/{owner['id']}/submit").status_code == 200

    assert _books(db_session) == before
    assert client.get(f"/api/jobs/{job['id']}/cost-tree").json()["totals"] == (
        tree_before
    )
    contract = client.get(f"/api/jobs/{job['id']}/contract").json()["contract"]
    assert contract["contract_amount"] == 100000.0
    assert contract["changes"] == 0.0

    # labor 10 × 50 at 15% = 575, material 1,000 at 10% = 1,100: the PCO
    # proposes 1,675 at a cost of 1,500; the owner CO 1,100 at 1,000
    p = client.get(f"/api/change-orders/pending-summary?job_id={job['id']}").json()
    assert p == {
        "count": 2,
        "cost": 2500.0,
        "price": 2775.0,
        "contract_price": 2775.0,
        "contract": 100000.0,
        "contract_if_all_approved": 102775.0,
    }
    assert contract["change_orders"]["pending_exposure"] == p


def test_contingency_funded_pending_work_is_counted_but_does_not_move_the_contract(
    client, seed_accounts, seed_customer
):
    _construction(client)
    job = _contract_job(client, seed_customer.id)
    _contract(client, job["id"], contingency_amount=5000)
    _co(client, job["id"], [MATERIAL], kind="pco", funding="contingency")
    p = client.get(f"/api/change-orders/pending-summary?job_id={job['id']}").json()
    assert p["count"] == 1
    assert p["price"] == 1000.0  # no markup on contingency work by default
    assert p["contract_price"] == 0.0
    assert p["contract_if_all_approved"] == 100000.0


def test_withdrawn_rejected_and_superseded_items_leave_the_exposure(
    client, seed_accounts, seed_customer
):
    _construction(client)
    job = _contract_job(client, seed_customer.id)
    a = _co(client, job["id"], [MATERIAL], kind="pco")
    b = _co(client, job["id"], [LABOR], kind="pco")
    c = _co(client, job["id"], [LABOR], kind="pco")
    r = client.post(f"/api/change-orders/{a['id']}/withdraw")
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "withdrawn"
    assert client.post(f"/api/change-orders/{b['id']}/reject").status_code == 200
    rev = client.post(f"/api/change-orders/{c['id']}/revise")
    assert rev.status_code == 201, rev.text
    p = client.get(f"/api/change-orders/pending-summary?job_id={job['id']}").json()
    assert p["count"] == 1  # the revision; the revised one is history
    assert p["price"] == 575.0

    # a withdrawn one cannot be promoted, withdrawn again or edited
    for verb in ("promote", "withdraw", "submit"):
        assert client.post(f"/api/change-orders/{a['id']}/{verb}").status_code == 409
    assert (
        client.put(f"/api/change-orders/{a['id']}", json={"title": "x"}).status_code
        == 409
    )


def test_a_sub_change_order_is_rejected_not_withdrawn(
    client, seed_accounts, seed_customer
):
    from tests.test_change_orders import _sent_commitment, _vendor

    _construction(client)
    job = _contract_job(client, seed_customer.id)
    vendor = _vendor(client)
    po = _sent_commitment(
        client,
        vendor["id"],
        job["id"],
        [{"description": "Framing", "quantity": 1, "rate": 5000}],
    )
    sub = _co(
        client,
        job["id"],
        [{**LABOR, "cost_type": "subcontract"}],
        kind="sub",
        commitment_id=po["id"],
    )
    r = client.post(f"/api/change-orders/{sub['id']}/withdraw")
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "co_not_withdrawable"


def test_sent_to_is_kept_short_and_trimmed(client, seed_accounts, seed_customer):
    _construction(client)
    job = _contract_job(client, seed_customer.id)
    co = _co(client, job["id"], [MATERIAL], kind="pco", sent_to="  Architect  ")
    assert co["sent_to"] == "Architect"
    r = client.post(
        "/api/change-orders",
        json={"job_id": job["id"], "kind": "pco", "sent_to": "x" * 201, "lines": []},
    )
    assert r.status_code == 422


# ── Approval: one change order, once ──────────────────────────────────────


def test_approving_makes_exactly_one_change_order_and_cannot_be_done_twice(
    client, db_session, seed_accounts, seed_customer
):
    _construction(client)
    job = _contract_job(client, seed_customer.id)
    pco = _co(client, job["id"], [LABOR, MATERIAL], kind="pco")
    count = db_session.query(func.count(ChangeOrder.id)).scalar()

    r = client.post(f"/api/change-orders/{pco['id']}/promote")
    assert r.status_code == 200, r.text
    owner = r.json()
    assert owner["kind"] == "owner" and owner["source_pco_id"] == pco["id"]
    assert [ln["description"] for ln in owner["lines"]] == ["Crew", "Steel"]
    assert owner["sell_total"] == 1675.0
    db_session.expire_all()
    assert db_session.query(func.count(ChangeOrder.id)).scalar() == count + 1
    promoted = client.get(f"/api/change-orders/{pco['id']}").json()
    assert promoted["status"] == "promoted"
    assert promoted["promoted_to_id"] == owner["id"]

    again = client.post(f"/api/change-orders/{pco['id']}/promote")
    assert again.status_code == 409
    db_session.expire_all()
    assert db_session.query(func.count(ChangeOrder.id)).scalar() == count + 1

    # the owner change order is the exposure now, once (the PCO is not
    # counted beside it), until it is approved and moves the contract
    p = client.get(f"/api/change-orders/pending-summary?job_id={job['id']}").json()
    assert (p["count"], p["price"]) == (1, 1675.0)
    assert client.post(f"/api/change-orders/{owner['id']}/submit").status_code == 200
    r = client.post(
        f"/api/change-orders/{owner['id']}/approve", json={"approved_on": "2026-10-01"}
    )
    assert r.status_code == 200, r.text
    p = client.get(f"/api/change-orders/pending-summary?job_id={job['id']}").json()
    assert p["count"] == 0
    assert p["contract"] == p["contract_if_all_approved"] == 101675.0


def test_a_promote_that_loses_the_race_makes_no_change_order(
    client, db_session, seed_accounts, seed_customer, monkeypatch
):
    """Two promotes that both read the PCO open: the one that writes second
    changes no row, keeps no change order and is refused."""
    import sqlalchemy as sa

    from app.routes import change_orders as routes

    _construction(client)
    job = _contract_job(client, seed_customer.id)
    pco = _co(client, job["id"], [MATERIAL], kind="pco")
    count = db_session.query(func.count(ChangeOrder.id)).scalar()
    real = routes._create_numbered

    def other_promote_first(db, job, number=None, **fields):
        made = real(db, job, number=number, **fields)
        db.execute(
            sa.text("UPDATE change_orders SET status = 'promoted' WHERE id = :i"),
            {"i": pco["id"]},
        )
        return made

    monkeypatch.setattr(routes, "_create_numbered", other_promote_first)
    r = client.post(f"/api/change-orders/{pco['id']}/promote")
    assert r.status_code == 409
    assert r.json()["detail"]["code"] == "co_not_promotable"
    db_session.expire_all()
    assert db_session.query(func.count(ChangeOrder.id)).scalar() == count


# ── The log ──────────────────────────────────────────────────────────────


def _log_books(client, seed_customer):
    _construction(client)
    tower = _contract_job(client, seed_customer.id, "Tower")
    annex = _contract_job(client, seed_customer.id, "Annex")
    a = _co(
        client,
        tower["id"],
        [LABOR],
        kind="pco",
        date="2026-10-01",
        title="Extra crew",
        notes="Weekend work",
    )
    client.post(
        f"/api/change-orders/{a['id']}/submit",
        json={"sent_to": "Owner's rep", "sent_on": "2026-10-02"},
    )
    b = _co(client, tower["id"], [MATERIAL], kind="pco", date="2026-10-03")
    client.post(f"/api/change-orders/{b['id']}/withdraw")
    c = _co(client, annex["id"], [MATERIAL], kind="pco", date="2026-10-04")
    owner = client.post(f"/api/change-orders/{c['id']}/promote").json()
    return tower, annex, a, b, c, owner


def test_the_log_lists_open_items_per_job_with_the_pending_figures(
    client, seed_accounts, seed_customer
):
    tower, annex, a, b, c, owner = _log_books(client, seed_customer)
    data = client.get("/api/reports/pending-change-order-log").json()
    assert data["log_status"] == "open"
    by_job = {j["job_name"]: j for j in data["jobs"]}
    assert [r["number"] for r in by_job["Tower"]["rows"]] == [a["number"]]
    row = by_job["Tower"]["rows"][0]
    assert row["sent_to"] == "Owner's rep" and row["sent_on"] == "2026-10-02"
    assert row["status_label"] == "Pending" and row["notes"] == "Weekend work"
    assert (row["cost"], row["price"]) == (500.0, 575.0)
    assert by_job["Tower"]["pending"]["contract_if_all_approved"] == 100575.0
    # the promoted PCO is no longer open; its owner change order is, from it
    assert [r["number"] for r in by_job["Annex"]["rows"]] == [owner["number"]]
    assert by_job["Annex"]["rows"][0]["linked"] == f"from {c['number']}"
    assert data["totals"]["pending_count"] == 2
    assert data["totals"]["pending_price"] == 575.0 + 1100.0
    # the job's line on the log is the job screen's figure
    for job in (tower, annex):
        screen = client.get(
            f"/api/change-orders/pending-summary?job_id={job['id']}"
        ).json()
        logged = by_job[job["name"]]["pending"]
        assert logged == screen


def test_the_log_filters_by_status_and_job(client, seed_accounts, seed_customer):
    tower, annex, a, b, c, owner = _log_books(client, seed_customer)

    def numbers(qs):
        r = client.get(f"/api/reports/pending-change-order-log?{qs}")
        assert r.status_code == 200, r.text
        return sorted(row["number"] for j in r.json()["jobs"] for row in j["rows"])

    assert numbers("log_status=withdrawn") == [b["number"]]
    assert numbers("log_status=promoted") == [c["number"]]
    assert numbers(f"log_status=all&job_id={tower['id']}") == sorted(
        [a["number"], b["number"]]
    )
    assert numbers("log_status=all") == sorted(
        [a["number"], b["number"], c["number"], owner["number"]]
    )
    # dated after the day: not on that day's log
    assert numbers("log_status=all&as_of=2026-10-02") == [a["number"]]
    promoted = client.get(
        "/api/reports/pending-change-order-log?log_status=promoted"
    ).json()
    assert promoted["jobs"][0]["rows"][0]["linked"] == f"{owner['number']} (draft)"
    # the Tower's pending figure is its open item whatever the filter shows
    assert promoted["totals"]["pending_count"] == 1  # Annex's owner CO only
    r = client.get("/api/reports/pending-change-order-log?log_status=maybe")
    assert r.status_code == 422
    assert "open, draft, pending" in r.json()["detail"]


def test_the_log_exports_csv_and_pdf(client, seed_accounts, seed_customer):
    tower, annex, a, b, c, owner = _log_books(client, seed_customer)
    csv = client.get("/api/reports/pending-change-order-log/csv?log_status=all")
    assert csv.status_code == 200, csv.text
    text = csv.text
    assert "Pending Change Order Log" in text
    assert "Sent to" in text and "Owner's rep" in text and "Weekend work" in text
    assert "Contract if all approved" in text
    assert "Cost code" in text  # the lines section
    pdf = client.get("/api/reports/pending-change-order-log/pdf")
    assert pdf.status_code == 200, pdf.text
    page = client.get("/api/reports/pending-change-order-log/print")
    assert page.status_code == 200, page.text
    assert "Pending Change Order Log" in page.text


def test_the_log_is_construction_modes(client, seed_accounts):
    for mode in ("business", "nonprofit"):
        client.put("/api/settings", json={"company_type": mode})
        for suffix in ("", "/csv", "/pdf", "/print"):
            r = client.get(f"/api/reports/pending-change-order-log{suffix}")
            assert r.status_code == 409, (mode, suffix)


def test_the_log_refuses_a_misspelled_filter(client, seed_accounts):
    _construction(client)
    r = client.get("/api/reports/pending-change-order-log?jobid=1")
    assert r.status_code == 422
    r = client.get("/api/change-orders/pending-summary?job_id=1&asof=2026-01-01")
    assert r.status_code == 422


# ── The screens ───────────────────────────────────────────────────────────


def test_the_job_screens_show_the_pending_line():
    js = (ROOT / "app/static/js/jobs.js").read_text(encoding="utf-8")
    assert "/change-orders/pending-summary" in js
    assert "Pending change orders" in js
    assert "Contract if all approved" in js
    reports = (ROOT / "app/static/js/reports.js").read_text(encoding="utf-8")
    line = next(
        ln for ln in reports.splitlines() if "'pending-change-order-log':" in ln
    )
    assert "construction: true" in line


# ── Migration ─────────────────────────────────────────────────────────────

REVISION = "c1570e4a8b2d"
BELOW = "a1569c3e7d2b"


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def _walk(url):
    import sqlalchemy as sa
    from alembic import command

    cfg = _cfg(url)
    engine = sa.create_engine(url)
    try:
        command.upgrade(cfg, BELOW)
        with engine.begin() as conn:
            conn.execute(
                sa.text(
                    "INSERT INTO customers (id, name, is_active) VALUES (1, 'C', true)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO jobs (id, customer_id, name, status, is_active,"
                    " is_taxable) VALUES (1, 1, 'J', 'in_progress', true, true)"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO change_orders (id, job_id, number, kind, status,"
                    " funding, apply_markup, revision, allowance_return,"
                    " allowance_draw_written) VALUES (1, 1, 'J-PCO-001', 'pco',"
                    " 'pending', 'contract', true, 1, false, false)"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        assert {"sent_to", "sent_on", "notes"} <= {
            c["name"] for c in insp.get_columns("change_orders")
        }
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT status, sent_to, sent_on, notes FROM change_orders")
            ).fetchall() == [("pending", None, None, None)]
            conn.execute(
                sa.text(
                    "UPDATE change_orders SET status = 'withdrawn', sent_to = 'Owner'"
                )
            )
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, BELOW)
        insp = sa.inspect(engine)
        assert not {"sent_to", "sent_on", "notes"} & {
            c["name"] for c in insp.get_columns("change_orders")
        }
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT number, status FROM change_orders")
            ).fetchall() == [("J-PCO-001", "rejected")]
        command.upgrade(cfg, REVISION)  # and up again
    finally:
        engine.dispose()


def test_the_migration_follows_the_lien_waiver_one():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == BELOW


def test_the_migration_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "pending.db").as_posix())


def test_the_migration_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
