"""The To review row and bank rules take a cost code and a cost type (#1501).

#1507 let a bank entry on a job name where on the job its cost belongs, on
the register's forms and in the API. A feed line still had to be added and
then edited: the row's picks and a rule's settings had no place for them.
Now the row keeps a cost code and cost type beside its job, posted when the
line is added (Add, Add selected, Add all categorised), and a rule that sets
a job can set them too, applied wherever the rule's job is. The row's own
pick wins over the rule's, as it does for the job. Each is checked through
job_line_costs, as an entry's are. A kept pick that no longer stands when
the line is added is passed over, as a kept job that is gone is. The
migration adds the four columns and walks back."""

import sqlite3
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.banking import BankTransaction
from app.models.jobs import Job
from app.models.job_costing import CostType
from app.models.transactions import TransactionLine
from app.services.job_costing import ensure_default_cost_types
from app.services.ofx_import import import_transactions

ROOT = Path(__file__).resolve().parent.parent
REVISION = "c1501d7a4e2b"
BELOW = "7e2a47052486"


def _ok(r, code=(200, 201)):
    assert r.status_code in code, r.text
    return r.json()


@pytest.fixture
def feed(client, seed_accounts):
    return _ok(
        client.post(
            "/api/banking/accounts",
            json={"name": "Checking feed", "account_id": seed_accounts["1000"].id},
        )
    )


@pytest.fixture
def types(db_session, seed_accounts):
    # Settings > Cost Types: Material's default account is Materials Cost
    ensure_default_cost_types(db_session)
    material = db_session.query(CostType).filter(CostType.code == "material").one()
    material.default_account_id = seed_accounts["5100"].id
    db_session.commit()


@pytest.fixture
def jobs(client, seed_customer):
    return {
        name: _ok(
            client.post(
                "/api/jobs", json={"customer_id": seed_customer.id, "name": name}
            )
        )
        for name in ("Deck", "Porch")
    }


@pytest.fixture
def codes(client, types):
    return {
        key: _ok(
            client.post(
                "/api/cost-codes",
                json={"code": code, "name": name, "cost_type": kind},
            )
        )
        for key, code, name, kind in (
            ("framing", "06-100", "Framing labor", "labor"),
            ("lumber", "06-200", "Lumber", "material"),
        )
    }


def _import(db, feed, *lines):
    import_transactions(
        db,
        feed["id"],
        [
            {
                "fitid": f"R1501-{payee}",
                "date": date(2026, 9, 4),
                "amount": Decimal(amount),
                "payee": payee,
                "memo": "",
            }
            for payee, amount in lines
        ],
    )
    db.commit()


def _review(client, feed):
    rows = _ok(
        client.get(
            f"/api/banking/transactions?bank_account_id={feed['id']}&status=unmatched"
        )
    )
    return {r["payee"]: r for r in rows}


def _patch(client, line, **body):
    return client.patch(f"/api/banking/transactions/{line['id']}", json=body)


def _add(client, line, **body):
    return client.post(f"/api/banking/transactions/{line['id']}/add", json=body)


def _cost_line(db, line_id):
    """The posted entry's category line for a feed line added."""
    db.expire_all()
    bt = db.get(BankTransaction, line_id)
    assert bt.transaction_line_id, "the line was not added"
    bank = db.get(TransactionLine, bt.transaction_line_id)
    (line,) = [
        ln
        for ln in db.query(TransactionLine).filter(
            TransactionLine.transaction_id == bank.transaction_id
        )
        if ln.account_id != bank.account_id
    ]
    return line


def _costs(db, line_id):
    ln = _cost_line(db, line_id)
    return ln.job_id, ln.cost_code_id, ln.cost_type


def _tree(client, job):
    return _ok(client.get(f"/api/jobs/{job['id']}/cost-tree"))


def _type(tree, code):
    return next((t for t in tree["types"] if t["cost_type"] == code), None)


# ---- the row's picks -------------------------------------------------------


def test_the_row_keeps_its_cost_code_and_type_and_add_posts_them(
    client, db_session, seed_accounts, feed, jobs, codes
):
    _import(db_session, feed, ("SAWMILL", "-80.00"))
    line = _review(client, feed)["SAWMILL"]
    assert line["pick_cost_code_id"] is None and line["pick_cost_type"] is None
    saved = _ok(
        _patch(
            client,
            line,
            category_account_id=seed_accounts["5100"].id,
            job_id=jobs["Deck"]["id"],
            cost_code_id=codes["framing"]["id"],
            cost_type="Labor",
        )
    )
    assert saved["pick_cost_code_id"] == codes["framing"]["id"]
    assert saved["pick_cost_type"] == "labor"  # the key form, as on any line
    # a reload draws the row with them
    again = _review(client, feed)["SAWMILL"]
    assert (again["pick_cost_code_id"], again["pick_cost_type"]) == (
        codes["framing"]["id"],
        "labor",
    )

    _ok(_add(client, line))
    assert _costs(db_session, line["id"]) == (
        jobs["Deck"]["id"],
        codes["framing"]["id"],
        "labor",
    )
    # the picks are cleared once the entry has them
    db_session.expire_all()
    bt = db_session.get(BankTransaction, line["id"])
    assert bt.pick_cost_code_id is None and bt.pick_cost_type is None
    # the job's Cost Detail shows it under the type and code chosen, not
    # under Material, whose default account the line posted to
    tree = _tree(client, jobs["Deck"])
    (code,) = _type(tree, "labor")["codes"]
    assert code["id"] == codes["framing"]["id"]
    assert code["figures"]["actual"] == 80.0
    material = _type(tree, "material")
    assert not material or material["figures"]["actual"] == 0


def test_a_blank_type_is_the_codes_own(
    client, db_session, seed_accounts, feed, jobs, codes
):
    _import(db_session, feed, ("LUMBER YARD", "-45.00"))
    line = _review(client, feed)["LUMBER YARD"]
    _ok(
        _patch(
            client,
            line,
            job_id=jobs["Deck"]["id"],
            cost_code_id=codes["lumber"]["id"],
        )
    )
    _ok(_add(client, line, category_account_id=seed_accounts["5100"].id))
    assert _costs(db_session, line["id"])[1:] == (codes["lumber"]["id"], "material")


def test_with_neither_the_account_fallback_applies(
    client, db_session, seed_accounts, feed, jobs, codes
):
    _import(db_session, feed, ("PLAIN", "-30.00"))
    line = _review(client, feed)["PLAIN"]
    _ok(_patch(client, line, job_id=jobs["Deck"]["id"]))
    _ok(_add(client, line, category_account_id=seed_accounts["5100"].id))
    assert _costs(db_session, line["id"]) == (jobs["Deck"]["id"], None, None)
    tree = _tree(client, jobs["Deck"])
    assert _type(tree, "material")["uncoded"]["figures"]["actual"] == 30.0


def test_add_all_categorised_and_add_selected_post_each_rows_pair(
    client, db_session, seed_accounts, feed, jobs, codes
):
    _import(
        db_session,
        feed,
        ("ONE", "-10.00"),
        ("TWO", "-20.00"),
        ("THREE", "-30.00"),
    )
    rows = _review(client, feed)
    cat = seed_accounts["5100"].id
    for payee in rows:
        _ok(_patch(client, rows[payee], category_account_id=cat))
    # ONE: kept on the row; TWO: sent with the call
    _ok(
        _patch(
            client,
            rows["ONE"],
            job_id=jobs["Deck"]["id"],
            cost_code_id=codes["framing"]["id"],
            cost_type="equipment",
        )
    )
    # Add selected: ONE alone, with its kept pair
    got = _ok(
        client.post(
            f"/api/banking/accounts/{feed['id']}/feed/add-all",
            json={"line_ids": [rows["ONE"]["id"]]},
        )
    )
    assert got["added"] == 1, got
    assert _costs(db_session, rows["ONE"]["id"]) == (
        jobs["Deck"]["id"],
        codes["framing"]["id"],
        "equipment",
    )
    # Add all categorised, TWO's pair in the call
    got = _ok(
        client.post(
            f"/api/banking/accounts/{feed['id']}/feed/add-all",
            json={
                "lines": [
                    {
                        "id": rows["TWO"]["id"],
                        "job_id": jobs["Porch"]["id"],
                        "cost_code_id": codes["lumber"]["id"],
                        "cost_type": "subcontract",
                    }
                ]
            },
        )
    )
    assert got["added"] == 2, got
    assert _costs(db_session, rows["TWO"]["id"]) == (
        jobs["Porch"]["id"],
        codes["lumber"]["id"],
        "subcontract",
    )
    assert _costs(db_session, rows["THREE"]["id"]) == (None, None, None)


def test_add_all_reports_a_line_whose_pair_has_no_job(
    client, db_session, seed_accounts, feed, codes
):
    _import(db_session, feed, ("NOJOB", "-12.00"))
    line = _review(client, feed)["NOJOB"]
    _ok(_patch(client, line, category_account_id=seed_accounts["5100"].id))
    got = _ok(
        client.post(
            f"/api/banking/accounts/{feed['id']}/feed/add-all",
            json={"lines": [{"id": line["id"], "cost_type": "labor"}]},
        )
    )
    assert got["added"] == 0
    (skip,) = got["skipped"]
    assert "needs a job" in skip["reason"]


def test_add_all_refuses_an_unknown_code_before_anything_posts(
    client, db_session, seed_accounts, feed, jobs, codes
):
    _import(db_session, feed, ("FIRST", "-5.00"), ("SECOND", "-6.00"))
    rows = _review(client, feed)
    for payee in rows:
        _ok(_patch(client, rows[payee], category_account_id=seed_accounts["5100"].id))
    r = client.post(
        f"/api/banking/accounts/{feed['id']}/feed/add-all",
        json={
            "lines": [
                {
                    "id": rows["SECOND"]["id"],
                    "job_id": jobs["Deck"]["id"],
                    "cost_code_id": 999999,
                }
            ]
        },
    )
    assert r.status_code == 422
    assert "999999" in r.json()["detail"]
    db_session.expire_all()
    assert all(
        db_session.get(BankTransaction, r_["id"]).transaction_line_id is None
        for r_ in rows.values()
    )


def test_the_row_refuses_what_an_entry_refuses(client, db_session, feed, jobs, codes):
    _import(db_session, feed, ("REFUSE", "-9.00"))
    line = _review(client, feed)["REFUSE"]
    # no job on the row and no rule's job behind it
    r = _patch(client, line, cost_code_id=codes["framing"]["id"])
    assert r.status_code == 422 and "needs a job" in r.json()["detail"]
    # a code not on the chart, a type the company does not have
    r = _patch(client, line, job_id=jobs["Deck"]["id"], cost_code_id=999999)
    assert r.status_code == 422 and "999999" in r.json()["detail"]
    r = _patch(client, line, job_id=jobs["Deck"]["id"], cost_type="widgets")
    assert r.status_code == 422 and "widgets" in r.json()["detail"]
    db_session.expire_all()
    bt = db_session.get(BankTransaction, line["id"])
    assert bt.pick_cost_code_id is None and bt.pick_cost_type is None


def test_taking_the_row_off_its_job_takes_them_off(
    client, db_session, feed, jobs, codes
):
    _import(db_session, feed, ("OFFJOB", "-9.00"))
    line = _review(client, feed)["OFFJOB"]
    _ok(
        _patch(
            client,
            line,
            job_id=jobs["Deck"]["id"],
            cost_code_id=codes["framing"]["id"],
            cost_type="labor",
        )
    )
    saved = _ok(_patch(client, line, job_id=None))
    assert saved["pick_job_id"] is None
    assert saved["pick_cost_code_id"] is None and saved["pick_cost_type"] is None


def test_a_kept_pair_whose_job_is_gone_is_passed_over(
    client, db_session, seed_accounts, feed, jobs, codes
):
    _import(db_session, feed, ("GONEJOB", "-14.00"))
    line = _review(client, feed)["GONEJOB"]
    _ok(
        _patch(
            client,
            line,
            category_account_id=seed_accounts["5100"].id,
            job_id=jobs["Porch"]["id"],
            cost_code_id=codes["framing"]["id"],
            cost_type="labor",
        )
    )
    # the job is deleted since: the kept job is passed over, and the pair
    # with it, as a kept job that is gone always was
    db_session.delete(db_session.get(Job, jobs["Porch"]["id"]))
    db_session.commit()
    _ok(_add(client, line))
    assert _costs(db_session, line["id"]) == (None, None, None)


def test_a_kept_code_deleted_since_is_passed_over_and_an_archived_one_posts(
    client, db_session, seed_accounts, feed, jobs, codes
):
    _import(db_session, feed, ("DELCODE", "-15.00"), ("OLDCODE", "-16.00"))
    rows = _review(client, feed)
    spare = _ok(
        client.post(
            "/api/cost-codes",
            json={"code": "06-900", "name": "Spare", "cost_type": "other"},
        )
    )
    for payee, code in (("DELCODE", spare), ("OLDCODE", codes["lumber"])):
        _ok(
            _patch(
                client,
                rows[payee],
                category_account_id=seed_accounts["5100"].id,
                job_id=jobs["Deck"]["id"],
                cost_code_id=code["id"],
            )
        )
    _ok(client.delete(f"/api/cost-codes/{spare['id']}"))
    _ok(
        client.put(
            f"/api/cost-codes/{codes['lumber']['id']}", json={"is_active": False}
        )
    )
    _ok(_add(client, rows["DELCODE"]))
    assert _costs(db_session, rows["DELCODE"]["id"]) == (jobs["Deck"]["id"], None, None)
    _ok(_add(client, rows["OLDCODE"]))
    assert _costs(db_session, rows["OLDCODE"]["id"]) == (
        jobs["Deck"]["id"],
        codes["lumber"]["id"],
        "material",
    )


# ---- bank rules ------------------------------------------------------------


def _rule(client, seed_accounts, **extra):
    body = {
        "name": "Sawmill",
        "pattern": "SAWMILL",
        "account_id": seed_accounts["5100"].id,
        **extra,
    }
    return client.post("/api/bank-rules", json=body)


def test_an_archived_code_on_the_row_reads_by_its_code_and_name(
    client, db_session, seed_accounts, feed, jobs, codes
):
    # the To review row names its picked code, and its rule's, made inactive
    # since (the cost code list leaves it out) by its code and name, never
    # its id
    _ok(
        _rule(
            client,
            seed_accounts,
            job_id=jobs["Deck"]["id"],
            cost_code_id=codes["framing"]["id"],
        )
    )
    _import(db_session, feed, ("SAWMILL 1", "-40.00"), ("PICKED", "-16.00"))
    rows = _review(client, feed)
    _ok(
        _patch(
            client,
            rows["PICKED"],
            category_account_id=seed_accounts["5100"].id,
            job_id=jobs["Deck"]["id"],
            cost_code_id=codes["lumber"]["id"],
        )
    )
    for code in codes.values():
        _ok(client.put(f"/api/cost-codes/{code['id']}", json={"is_active": False}))
    rows = _review(client, feed)
    assert rows["PICKED"]["pick_cost_code_id"] == codes["lumber"]["id"]
    assert rows["PICKED"]["pick_cost_code_name"] == "06-200 Lumber"
    ruled = rows["SAWMILL 1"]
    assert ruled["rule_cost_code_id"] == codes["framing"]["id"]
    assert ruled["rule_cost_code_name"] == "06-100 Framing labor"
    assert ruled["pick_cost_code_name"] is None


def test_a_rule_sets_them_with_its_job_and_the_row_shows_and_posts_them(
    client, db_session, seed_accounts, feed, jobs, codes
):
    rule = _ok(
        _rule(
            client,
            seed_accounts,
            job_id=jobs["Deck"]["id"],
            cost_code_id=codes["framing"]["id"],
            cost_type="Equipment",
        )
    )
    assert rule["cost_code_id"] == codes["framing"]["id"]
    assert rule["cost_type"] == "equipment"
    assert rule["cost_code_name"] == "06-100 Framing labor"
    assert _ok(client.get(f"/api/bank-rules/{rule['id']}"))["cost_type"] == "equipment"

    _import(db_session, feed, ("SAWMILL 1", "-40.00"), ("SAWMILL 2", "-50.00"))
    rows = _review(client, feed)
    one = rows["SAWMILL 1"]
    assert one["rule_job_id"] == jobs["Deck"]["id"]
    assert (one["rule_cost_code_id"], one["rule_cost_type"]) == (
        codes["framing"]["id"],
        "equipment",
    )
    # Add with nothing picked: the rule's job, code and type
    _ok(_add(client, one))
    assert _costs(db_session, one["id"]) == (
        jobs["Deck"]["id"],
        codes["framing"]["id"],
        "equipment",
    )
    # Add all categorised does the same
    got = _ok(client.post(f"/api/banking/accounts/{feed['id']}/feed/add-all", json={}))
    assert got["added"] == 1
    assert _costs(db_session, rows["SAWMILL 2"]["id"])[1:] == (
        codes["framing"]["id"],
        "equipment",
    )


def test_the_rows_pick_beats_the_rules(
    client, db_session, seed_accounts, feed, jobs, codes
):
    _ok(
        _rule(
            client,
            seed_accounts,
            job_id=jobs["Deck"]["id"],
            cost_code_id=codes["framing"]["id"],
            cost_type="labor",
        )
    )
    _import(db_session, feed, ("SAWMILL A", "-11.00"), ("SAWMILL B", "-12.00"))
    rows = _review(client, feed)
    # A: the rule's job, the row's own code and type
    _ok(
        _patch(
            client,
            rows["SAWMILL A"],
            job_id=jobs["Deck"]["id"],
            cost_code_id=codes["lumber"]["id"],
            cost_type="subcontract",
        )
    )
    # B: another job picked on the row takes none of the rule's
    _ok(_patch(client, rows["SAWMILL B"], job_id=jobs["Porch"]["id"]))
    _ok(_add(client, rows["SAWMILL A"]))
    _ok(_add(client, rows["SAWMILL B"]))
    assert _costs(db_session, rows["SAWMILL A"]["id"]) == (
        jobs["Deck"]["id"],
        codes["lumber"]["id"],
        "subcontract",
    )
    assert _costs(db_session, rows["SAWMILL B"]["id"]) == (
        jobs["Porch"]["id"],
        None,
        None,
    )


def test_a_rows_pair_may_lean_on_the_rules_job(
    client, db_session, seed_accounts, feed, jobs, codes
):
    _ok(_rule(client, seed_accounts, job_id=jobs["Deck"]["id"]))
    _import(db_session, feed, ("SAWMILL C", "-13.00"))
    line = _review(client, feed)["SAWMILL C"]
    # no job picked on the row: the rule's job is the one it goes on
    _ok(_patch(client, line, cost_code_id=codes["lumber"]["id"]))
    _ok(_add(client, line))
    assert _costs(db_session, line["id"]) == (
        jobs["Deck"]["id"],
        codes["lumber"]["id"],
        "material",
    )


def test_a_rule_is_checked_as_an_entry_is(
    client, db_session, seed_accounts, jobs, codes
):
    r = _rule(client, seed_accounts, cost_code_id=codes["framing"]["id"])
    assert r.status_code == 422 and "needs a job" in r.json()["detail"]
    r = _rule(client, seed_accounts, job_id=jobs["Deck"]["id"], cost_code_id=999999)
    assert r.status_code == 422 and "999999" in r.json()["detail"]
    r = _rule(client, seed_accounts, job_id=jobs["Deck"]["id"], cost_type="widgets")
    assert r.status_code == 422 and "widgets" in r.json()["detail"]
    rule = _ok(
        _rule(
            client,
            seed_accounts,
            job_id=jobs["Deck"]["id"],
            cost_code_id=codes["framing"]["id"],
        )
    )
    # an edit that names a cost type alone keeps the rule's job and code
    edited = _ok(
        client.put(f"/api/bank-rules/{rule['id']}", json={"cost_type": "labor"})
    )
    assert (edited["cost_code_id"], edited["cost_type"]) == (
        codes["framing"]["id"],
        "labor",
    )
    # a cost code a rule names cannot be deleted
    r = client.delete(f"/api/cost-codes/{codes['framing']['id']}")
    assert r.status_code == 400 and "Sawmill" in r.json()["detail"]
    # taking the rule off its job takes them off too
    edited = _ok(client.put(f"/api/bank-rules/{rule['id']}", json={"job_id": None}))
    assert edited["job_id"] is None
    assert edited["cost_code_id"] is None and edited["cost_type"] is None
    # with the job gone and a code sent, it is refused
    r = client.put(
        f"/api/bank-rules/{rule['id']}", json={"cost_code_id": codes["lumber"]["id"]}
    )
    assert r.status_code == 422


# ---- the migration ---------------------------------------------------------


def test_the_migration_adds_the_columns_and_walks_back(tmp_path):
    from alembic import command
    from alembic.config import Config
    from alembic.script import ScriptDirectory

    db = tmp_path / "costs.db"
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = "sqlite:///" + db.as_posix()
    script = ScriptDirectory.from_config(cfg)
    assert script.get_revision(REVISION).down_revision == BELOW
    assert script.get_heads() == [
        "ef0e37ee346e"
    ]  # an employee's full Social Security number
    command.upgrade(cfg, BELOW)  # the step below it
    with sqlite3.connect(db) as conn:
        conn.execute(
            "INSERT INTO bank_accounts (id, name, is_active) VALUES (1, 'Feed', 1)"
        )
        conn.execute(
            "INSERT INTO bank_transactions (id, bank_account_id, date, amount)"
            " VALUES (1, 1, '2026-09-03', -12.5)"
        )
        conn.execute(
            "INSERT INTO bank_rules (id, name, pattern, rule_type, priority,"
            " is_active) VALUES (1, 'Old', 'OLD', 'contains', 0, 1)"
        )
    command.upgrade(cfg, REVISION)  # its own step (#770)
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(bank_transactions)")}
        assert {"pick_cost_code_id", "pick_cost_type"} <= cols
        # the row's picks keep no foreign key, as the others
        fks = {r[3] for r in conn.execute("PRAGMA foreign_key_list(bank_transactions)")}
        assert "pick_cost_code_id" not in fks
        cols = {r[1] for r in conn.execute("PRAGMA table_info(bank_rules)")}
        assert {"cost_code_id", "cost_type"} <= cols
        fks = {
            (r[2], r[3]) for r in conn.execute("PRAGMA foreign_key_list(bank_rules)")
        }
        assert ("cost_codes", "cost_code_id") in fks
        assert conn.execute(
            "SELECT amount, pick_cost_code_id, pick_cost_type FROM bank_transactions"
        ).fetchone() == (-12.5, None, None)
        assert conn.execute(
            "SELECT name, cost_code_id, cost_type FROM bank_rules"
        ).fetchone() == ("Old", None, None)
    command.downgrade(cfg, BELOW)
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(bank_transactions)")}
        assert not {"pick_cost_code_id", "pick_cost_type"} & cols
        cols = {r[1] for r in conn.execute("PRAGMA table_info(bank_rules)")}
        assert not {"cost_code_id", "cost_type"} & cols
        assert conn.execute("SELECT count(*) FROM bank_rules").fetchone() == (1,)
        assert conn.execute("SELECT count(*) FROM bank_transactions").fetchone() == (1,)
