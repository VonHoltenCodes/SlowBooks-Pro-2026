"""A bank entry put on a job can say where on the job its cost belongs
(#1501): its own cost type and cost code, on the register's + Entry and
Edit, on each split line, on a statement line added from the feed, and in
Reclassify. They are checked the way a bill line's are (a code on the
chart, a type the company has, a blank type is the code's own), they only
go with a job, and they win over the account's cost type that the job cost
tree falls back to for a line with neither."""

from datetime import date
from decimal import Decimal

import pytest

from app.models.banking import BankTransaction
from app.models.job_costing import CostType
from app.models.transactions import Transaction, TransactionLine
from app.services.job_costing import ensure_default_cost_types
from app.services.ofx_import import import_transactions


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


@pytest.fixture
def job(client, seed_customer):
    return _ok(
        client.post("/api/jobs", json={"customer_id": seed_customer.id, "name": "Deck"})
    )


@pytest.fixture
def types(client, db_session, seed_accounts):
    # Settings > Cost Types: Material's default account is Materials Cost
    ensure_default_cost_types(db_session)
    material = db_session.query(CostType).filter(CostType.code == "material").one()
    material.default_account_id = seed_accounts["5100"].id
    db_session.commit()


@pytest.fixture
def framing(client, types):
    return _ok(
        client.post(
            "/api/cost-codes",
            json={"code": "06-100", "name": "Framing labor", "cost_type": "labor"},
        )
    )


@pytest.fixture
def lumber(client, types):
    return _ok(
        client.post(
            "/api/cost-codes",
            json={"code": "06-200", "name": "Lumber", "cost_type": "material"},
        )
    )


def _entry(client, seed_accounts, **extra):
    body = {
        "account_id": seed_accounts["1000"].id,
        "date": "2026-09-03",
        "amount": "-200.00",
        "category_account_id": seed_accounts["5100"].id,
        "payee": "Yard Supply",
        **extra,
    }
    return client.post("/api/banking/transactions", json=body)


def _cost_lines(db, txn_id, bank_account_id):
    db.expire_all()
    txn = db.get(Transaction, txn_id)
    return [ln for ln in txn.lines if ln.account_id != bank_account_id]


def _tree(client, job):
    return _ok(client.get(f"/api/jobs/{job['id']}/cost-tree"))


def _type(tree, code):
    return next((t for t in tree["types"] if t["cost_type"] == code), None)


def _actual(node):
    return node["figures"]["actual"] if node else 0


# ---- + Entry ---------------------------------------------------------------


def test_an_entry_carries_its_own_cost_type_and_code(
    client, db_session, seed_accounts, job, framing
):
    posted = _ok(
        _entry(
            client,
            seed_accounts,
            job_id=job["id"],
            cost_code_id=framing["id"],
            cost_type="labor",
        )
    )
    (line,) = _cost_lines(db_session, posted["id"], seed_accounts["1000"].id)
    assert (line.job_id, line.cost_code_id, line.cost_type) == (
        job["id"],
        framing["id"],
        "labor",
    )
    # the bank side carries none
    db_session.expire_all()
    bank = next(
        ln
        for ln in db_session.get(Transaction, posted["id"]).lines
        if ln.account_id == seed_accounts["1000"].id
    )
    assert bank.cost_code_id is None and bank.cost_type is None

    detail = _ok(client.get(f"/api/banking/entries/{posted['id']}"))
    assert detail["cost_code_id"] == framing["id"]
    assert detail["cost_type"] == "labor"

    tree = _tree(client, job)
    labor = _type(tree, "labor")
    (code,) = labor["codes"]
    assert code["id"] == framing["id"]
    assert code["figures"]["actual"] == 200.0


def test_the_chosen_type_beats_the_account_fallback(
    client, db_session, seed_accounts, job, types
):
    # Materials Cost is Material's default account; the entry says Equipment
    _ok(_entry(client, seed_accounts, job_id=job["id"], cost_type="equipment"))
    tree = _tree(client, job)
    assert _type(tree, "equipment")["uncoded"]["figures"]["actual"] == 200.0
    assert _actual(_type(tree, "material")) == 0


def test_an_entry_with_neither_still_reads_by_its_account(
    client, db_session, seed_accounts, job, types
):
    posted = _ok(_entry(client, seed_accounts, job_id=job["id"]))
    (line,) = _cost_lines(db_session, posted["id"], seed_accounts["1000"].id)
    assert line.cost_type is None and line.cost_code_id is None
    tree = _tree(client, job)
    assert _type(tree, "material")["uncoded"]["figures"]["actual"] == 200.0


def test_a_code_alone_brings_its_own_type(
    client, db_session, seed_accounts, job, lumber
):
    posted = _ok(
        _entry(client, seed_accounts, job_id=job["id"], cost_code_id=lumber["id"])
    )
    (line,) = _cost_lines(db_session, posted["id"], seed_accounts["1000"].id)
    assert line.cost_type == "material"
    detail = _ok(client.get(f"/api/banking/entries/{posted['id']}"))
    assert detail["cost_type"] == "material"


def test_refusals_say_what_is_wrong(client, seed_accounts, job, types):
    r = _entry(client, seed_accounts, job_id=job["id"], cost_type="masonry")
    assert r.status_code == 422
    assert "Unknown cost type 'masonry'" in r.json()["detail"]
    assert "Settings" in r.json()["detail"]

    r = _entry(client, seed_accounts, job_id=job["id"], cost_code_id=987654)
    assert r.status_code == 422
    assert r.json()["detail"] == "Cost code 987654 was not found"


def test_no_job_refuses_them(client, db_session, seed_accounts, framing):
    for extra in ({"cost_type": "labor"}, {"cost_code_id": framing["id"]}):
        r = _entry(client, seed_accounts, **extra)
        assert r.status_code == 422, r.text
        detail = r.json()["detail"]
        assert "needs a job" in detail
        assert "Choose the job" in detail
    # and nothing posted
    assert db_session.query(Transaction).count() == 0


def test_a_transfer_takes_none(client, seed_accounts, job, types):
    r = _entry(
        client,
        seed_accounts,
        job_id=job["id"],
        cost_type="labor",
        category_account_id=seed_accounts["1010"].id,
    )
    assert r.status_code == 422, r.text
    assert "transfer" in r.json()["detail"]


# ---- Edit ------------------------------------------------------------------


def test_edit_sets_changes_keeps_and_clears(
    client, db_session, seed_accounts, job, framing, lumber
):
    posted = _ok(_entry(client, seed_accounts, job_id=job["id"]))
    eid = posted["id"]
    bank_id = seed_accounts["1000"].id

    # set them
    saved = _ok(
        client.put(
            f"/api/banking/entries/{eid}",
            json={"cost_code_id": framing["id"], "cost_type": "labor"},
        )
    )
    assert (saved["cost_code_id"], saved["cost_type"]) == (framing["id"], "labor")
    (line,) = _cost_lines(db_session, eid, bank_id)
    assert (line.cost_code_id, line.cost_type) == (framing["id"], "labor")

    # a payee fix leaves them as they are
    saved = _ok(client.put(f"/api/banking/entries/{eid}", json={"payee": "Yard Co"}))
    assert (saved["cost_code_id"], saved["cost_type"]) == (framing["id"], "labor")

    # a new amount re-posts the lines and they stay
    saved = _ok(client.put(f"/api/banking/entries/{eid}", json={"amount": "-240.00"}))
    assert (saved["cost_code_id"], saved["cost_type"]) == (framing["id"], "labor")
    assert _type(_tree(client, job), "labor")["figures"]["actual"] == 240.0

    # a code alone sets both: the type is the new code's own
    saved = _ok(
        client.put(f"/api/banking/entries/{eid}", json={"cost_code_id": lumber["id"]})
    )
    assert (saved["cost_code_id"], saved["cost_type"]) == (lumber["id"], "material")

    # cleared: the line reads by its account again
    saved = _ok(
        client.put(
            f"/api/banking/entries/{eid}",
            json={"cost_code_id": None, "cost_type": None},
        )
    )
    assert saved["cost_code_id"] is None and saved["cost_type"] is None
    (line,) = _cost_lines(db_session, eid, bank_id)
    assert line.cost_code_id is None and line.cost_type is None


def test_edit_refuses_them_without_a_job_and_drops_them_with_the_job(
    client, db_session, seed_accounts, job, framing
):
    posted = _ok(_entry(client, seed_accounts))
    r = client.put(f"/api/banking/entries/{posted['id']}", json={"cost_type": "labor"})
    assert r.status_code == 422
    assert "needs a job" in r.json()["detail"]

    on_job = _ok(
        _entry(
            client,
            seed_accounts,
            job_id=job["id"],
            cost_code_id=framing["id"],
        )
    )
    # taking the entry off its job takes its cost code and type off too
    saved = _ok(
        client.put(f"/api/banking/entries/{on_job['id']}", json={"job_id": None})
    )
    assert saved["job_id"] is None
    assert saved["cost_code_id"] is None and saved["cost_type"] is None


# ---- Split -----------------------------------------------------------------


def test_split_lines_carry_their_own(
    client, db_session, seed_accounts, job, framing, lumber
):
    posted = _ok(
        _entry(
            client,
            seed_accounts,
            job_id=job["id"],
            splits=[
                {
                    "category_account_id": seed_accounts["5100"].id,
                    "amount": "-150.00",
                    "cost_code_id": lumber["id"],
                },
                {
                    "category_account_id": seed_accounts["5200"].id,
                    "amount": "-50.00",
                    "cost_code_id": framing["id"],
                    "cost_type": "labor",
                },
            ],
        )
    )
    by_account = {
        ln.account_id: ln
        for ln in _cost_lines(db_session, posted["id"], seed_accounts["1000"].id)
    }
    assert by_account[seed_accounts["5100"].id].cost_code_id == lumber["id"]
    assert by_account[seed_accounts["5100"].id].cost_type == "material"
    assert by_account[seed_accounts["5200"].id].cost_code_id == framing["id"]
    assert by_account[seed_accounts["5200"].id].cost_type == "labor"

    detail = _ok(client.get(f"/api/banking/entries/{posted['id']}"))
    assert detail["cost_code_id"] is None  # a split's lines say their own
    got = {
        sp["category_account_id"]: (sp["cost_code_id"], sp["cost_type"])
        for sp in detail["splits"]
    }
    assert got[seed_accounts["5100"].id] == (lumber["id"], "material")
    assert got[seed_accounts["5200"].id] == (framing["id"], "labor")

    tree = _tree(client, job)
    assert _type(tree, "labor")["figures"]["actual"] == 50.0
    assert _type(tree, "material")["figures"]["actual"] == 150.0

    # an edit that leaves the lines out keeps each line's own
    _ok(client.put(f"/api/banking/entries/{posted['id']}", json={"payee": "Yard Co"}))
    again = _ok(client.get(f"/api/banking/entries/{posted['id']}"))
    assert {
        sp["category_account_id"]: (sp["cost_code_id"], sp["cost_type"])
        for sp in again["splits"]
    } == got

    # an edit that sends the lines sets them per line
    _ok(
        client.put(
            f"/api/banking/entries/{posted['id']}",
            json={
                "splits": [
                    {
                        "category_account_id": seed_accounts["5100"].id,
                        "amount": "-150.00",
                    },
                    {
                        "category_account_id": seed_accounts["5200"].id,
                        "amount": "-50.00",
                        "cost_type": "equipment",
                    },
                ]
            },
        )
    )
    again = _ok(client.get(f"/api/banking/entries/{posted['id']}"))
    assert {
        sp["category_account_id"]: (sp["cost_code_id"], sp["cost_type"])
        for sp in again["splits"]
    } == {
        seed_accounts["5100"].id: (None, None),
        seed_accounts["5200"].id: (None, "equipment"),
    }


def test_a_split_line_on_no_job_refuses_them(client, seed_accounts, types):
    r = _entry(
        client,
        seed_accounts,
        splits=[
            {"category_account_id": seed_accounts["5100"].id, "amount": "-150.00"},
            {
                "category_account_id": seed_accounts["5200"].id,
                "amount": "-50.00",
                "cost_type": "labor",
            },
        ],
    )
    assert r.status_code == 422
    assert r.json()["detail"].startswith("Split line 2: ")
    assert "needs a job" in r.json()["detail"]


def test_a_split_line_on_its_own_job(client, db_session, seed_accounts, job, types):
    posted = _ok(
        _entry(
            client,
            seed_accounts,
            splits=[
                {"category_account_id": seed_accounts["5100"].id, "amount": "-150.00"},
                {
                    "category_account_id": seed_accounts["5200"].id,
                    "amount": "-50.00",
                    "job_id": job["id"],
                    "cost_type": "labor",
                },
            ],
        )
    )
    lines = _cost_lines(db_session, posted["id"], seed_accounts["1000"].id)
    on_job = next(ln for ln in lines if ln.job_id == job["id"])
    assert on_job.cost_type == "labor"


# ---- Add from the feed -----------------------------------------------------


@pytest.fixture
def feed(client, seed_accounts):
    return _ok(
        client.post(
            "/api/banking/accounts",
            json={"name": "Checking feed", "account_id": seed_accounts["1000"].id},
        )
    )


def _feed_line(db, feed, payee, amount="-80.00"):
    import_transactions(
        db,
        feed["id"],
        [
            {
                "fitid": f"C1501-{payee}",
                "date": date(2026, 9, 4),
                "amount": Decimal(amount),
                "payee": payee,
                "memo": "",
            }
        ],
    )
    return db.query(BankTransaction).filter(BankTransaction.payee == payee).one()


def test_add_from_the_feed_takes_them(
    client, db_session, seed_accounts, feed, job, framing
):
    bt = _feed_line(db_session, feed, "SAWMILL")
    _ok(
        client.post(
            f"/api/banking/transactions/{bt.id}/add",
            json={
                "category_account_id": seed_accounts["5100"].id,
                "job_id": job["id"],
                "cost_code_id": framing["id"],
                "cost_type": "labor",
            },
        )
    )
    db_session.expire_all()
    bt = db_session.get(BankTransaction, bt.id)
    bank_line = db_session.get(TransactionLine, bt.transaction_line_id)
    (line,) = _cost_lines(db_session, bank_line.transaction_id, bank_line.account_id)
    assert (line.cost_code_id, line.cost_type) == (framing["id"], "labor")
    detail = _ok(client.get(f"/api/banking/entries/{bank_line.transaction_id}"))
    assert (detail["cost_code_id"], detail["cost_type"]) == (framing["id"], "labor")


def test_add_from_the_feed_without_a_job_refuses_them(
    client, db_session, seed_accounts, feed, types
):
    bt = _feed_line(db_session, feed, "HARDWARE")
    r = client.post(
        f"/api/banking/transactions/{bt.id}/add",
        json={"category_account_id": seed_accounts["5100"].id, "cost_type": "labor"},
    )
    assert r.status_code == 422
    assert "needs a job" in r.json()["detail"]
    db_session.expire_all()
    assert db_session.get(BankTransaction, bt.id).transaction_line_id is None


# ---- Void and Reclassify ---------------------------------------------------


def test_a_void_carries_them_and_nets_to_nothing(
    client, db_session, seed_accounts, job, framing
):
    posted = _ok(
        _entry(
            client,
            seed_accounts,
            job_id=job["id"],
            cost_code_id=framing["id"],
            cost_type="labor",
        )
    )
    _ok(client.post(f"/api/banking/entries/{posted['id']}/void"))
    db_session.expire_all()
    void = (
        db_session.query(Transaction)
        .filter(
            Transaction.source_type == "bank_entry_void",
            Transaction.source_id == posted["id"],
        )
        .one()
    )
    (line,) = [ln for ln in void.lines if ln.account_id == seed_accounts["5100"].id]
    assert (line.cost_code_id, line.cost_type) == (framing["id"], "labor")
    assert _actual(_type(_tree(client, job), "labor")) == 0


def test_reclassify_sets_them_on_lines_on_a_job(
    client, db_session, seed_accounts, job, framing
):
    on_job = _ok(_entry(client, seed_accounts, job_id=job["id"]))
    off_job = _ok(_entry(client, seed_accounts, amount="-30.00"))
    bank_id = seed_accounts["1000"].id
    (a,) = _cost_lines(db_session, on_job["id"], bank_id)
    (b,) = _cost_lines(db_session, off_job["id"], bank_id)
    plan = _ok(
        client.post(
            "/api/reclassify",
            json={
                "line_ids": [a.id, b.id],
                "cost_code_id": framing["id"],
                "dry_run": False,
            },
        )
    )
    assert plan["count"] == 1
    assert plan["to_cost"] == {"cost_code_id": framing["id"], "cost_type": "labor"}
    (skipped,) = plan["skipped"]
    assert skipped["line_id"] == b.id
    assert "no job" in skipped["reason"]
    db_session.expire_all()
    a = db_session.get(TransactionLine, a.id)
    assert (a.cost_code_id, a.cost_type) == (framing["id"], "labor")

    r = client.post(
        "/api/reclassify",
        json={"line_ids": [a.id], "cost_type": "masonry", "dry_run": True},
    )
    assert r.status_code == 422
    assert "Unknown cost type 'masonry'" in r.json()["detail"]


def test_an_archived_code_reads_by_its_code_and_name_on_edit(
    client, seed_accounts, job, framing, lumber
):
    # the Edit dialog's box and its split lines name a code made inactive
    # since, which the cost code list leaves out, by its code and name: the
    # form never shows its id
    plain = _ok(
        _entry(client, seed_accounts, job_id=job["id"], cost_code_id=framing["id"])
    )
    split = _ok(
        _entry(
            client,
            seed_accounts,
            job_id=job["id"],
            splits=[
                {
                    "category_account_id": seed_accounts["5100"].id,
                    "amount": "-150.00",
                    "cost_code_id": lumber["id"],
                },
                {"category_account_id": seed_accounts["5200"].id, "amount": "-50.00"},
            ],
        )
    )
    for code in (framing, lumber):
        _ok(client.put(f"/api/cost-codes/{code['id']}", json={"is_active": False}))
    listed = {c["id"] for c in _ok(client.get("/api/cost-codes"))}
    assert framing["id"] not in listed and lumber["id"] not in listed

    got = _ok(client.get(f"/api/banking/entries/{plain['id']}"))
    assert got["cost_code_id"] == framing["id"]
    assert got["cost_code_names"] == {str(framing["id"]): "06-100 Framing labor"}
    got = _ok(client.get(f"/api/banking/entries/{split['id']}"))
    assert [s["cost_code_id"] for s in got["splits"]] == [lumber["id"], None]
    assert got["cost_code_names"] == {str(lumber["id"]): "06-200 Lumber"}
