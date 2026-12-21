"""A second-tier party's joint check (#1569, 2.33.1).

A preliminary notice from a supplier or sub-subcontractor of one of the
contractor's Subs names the Sub it stands behind and may ask to be paid by
joint check. While the notice keeps that mark, an open bill of that Sub on
that job gets the paperwork fact "a joint check with <party> was asked for
on this job": a suggestion, or a hold SlowBooks Pro places when Hold bills
for missing paperwork is on, through the same facts, release and recheck as
the other paperwork reasons. Never a new hard block, and no date is worked
out from any law.
"""

from datetime import timedelta
from pathlib import Path

from app.models.lien_waivers import LienNotice
from tests.test_incoming_lien_waivers_1569 import (
    TODAY,
    _bill,
    _holds_on,
    _job,
    _ok,
    _pay,
    _sub,
)
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
SENTENCE = "a joint check with Valley Electric Supply was asked for on this job"


def _notice(client, job_id, sub_id, **extra):
    body = {
        "job_id": job_id,
        "sender_name": "Valley Electric Supply",
        "notice_kind": "preliminary",
        "notice_date": (TODAY - timedelta(days=30)).isoformat(),
        "subcontractor_id": sub_id,
        "joint_check": True,
    }
    body.update(extra)
    return client.post("/api/lien-notices", json=body)


def _setup(client, seed_accounts, customer_id):
    sub = _sub(client)
    job = _job(client, customer_id)
    bill = _ok(_bill(client, seed_accounts, sub["id"], job["id"], "E-1"))
    return sub, job, bill


def test_the_notice_keeps_the_sub_and_the_mark(client, seed_accounts, seed_customer):
    sub, job, _ = _setup(client, seed_accounts, seed_customer.id)
    n = _ok(_notice(client, job["id"], sub["id"]), 201)
    assert (n["subcontractor_id"], n["subcontractor_name"], n["joint_check"]) == (
        sub["id"],
        "Ridgeline Framing",
        True,
    )
    listed = _ok(client.get(f"/api/lien-notices?job_id={job['id']}"))
    assert [x["joint_check"] for x in listed] == [True]
    # the Sub's notices include the ones from the parties behind it
    by_sub = _ok(client.get(f"/api/lien-notices?vendor_id={sub['id']}"))
    assert [x["id"] for x in by_sub] == [n["id"]]
    # no date is worked out
    assert not any("deadline" in k for k in n)


def test_the_mark_needs_a_sub_and_not_the_sender_itself(
    client, seed_accounts, seed_customer
):
    sub, job, _ = _setup(client, seed_accounts, seed_customer.id)
    r = _notice(client, job["id"], None)
    assert r.status_code == 422
    assert "pick the Sub the sender works for" in r.json()["detail"]
    plain = _ok(client.post("/api/vendors", json={"name": "City Water"}))
    r = _notice(client, job["id"], plain["id"])
    assert r.status_code == 422
    assert "City Water is not marked as a Sub" in r.json()["detail"]
    r = _notice(client, job["id"], sub["id"], vendor_id=sub["id"], sender_name=None)
    assert r.status_code == 422
    assert "The notice is from the Sub itself" in r.json()["detail"]
    # a notice with no second tier at all is as before
    _ok(_notice(client, job["id"], None, joint_check=False), 201)


def test_off_the_bill_shows_it_as_a_suggestion_only(
    client, seed_accounts, seed_customer
):
    sub, job, bill = _setup(client, seed_accounts, seed_customer.id)
    other_job = _job(client, seed_customer.id, "Pier 9 fit-out")
    elsewhere = _ok(_bill(client, seed_accounts, sub["id"], other_job["id"], "E-2"))
    other_sub = _sub(client, "Northside Drywall")
    neighbor = _ok(_bill(client, seed_accounts, other_sub["id"], job["id"], "N-1"))
    _ok(_notice(client, job["id"], sub["id"]), 201)
    got = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert got["on_hold"] is False
    assert got["hold_suggestions"] == [{"kind": "joint_check", "text": SENTENCE}]
    # another job of the Sub's, and another Sub on the job: nothing
    assert _ok(client.get(f"/api/bills/{elsewhere['id']}"))["hold_suggestions"] == []
    assert _ok(client.get(f"/api/bills/{neighbor['id']}"))["hold_suggestions"] == []
    # never a hard block: it pays as before
    _ok(_pay(client, seed_accounts, sub["id"], bill["id"]), 201)


def test_on_the_program_holds_and_lifts_it_with_the_mark(
    client, seed_accounts, seed_customer, db_session
):
    _holds_on(client)
    sub, job, bill = _setup(client, seed_accounts, seed_customer.id)
    n = _ok(_notice(client, job["id"], sub["id"]), 201)
    held = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert held["on_hold"] is True and held["hold_placed_by"] == "program"
    assert held["hold_reason"] == (
        "Placed by SlowBooks Pro: A joint check with Valley Electric Supply was "
        "asked for on this job."
    )
    from app.models.bills import Bill

    stored = db_session.get(Bill, bill["id"])
    db_session.refresh(stored)
    assert stored.hold_facts == f"joint_check:{n['id']}"
    # the arrangement made: the mark cleared, SlowBooks Pro lifts its hold
    _ok(client.put(f"/api/lien-notices/{n['id']}", json={"joint_check": False}))
    lifted = _ok(client.get(f"/api/bills/{bill['id']}"))
    assert (lifted["on_hold"], lifted["hold_placed_by"]) == (False, None)
    # marked again, held again; the notice deleted, lifted
    _ok(client.put(f"/api/lien-notices/{n['id']}", json={"joint_check": True}))
    assert _ok(client.get(f"/api/bills/{bill['id']}"))["on_hold"] is True
    _ok(client.delete(f"/api/lien-notices/{n['id']}"))
    assert _ok(client.get(f"/api/bills/{bill['id']}"))["on_hold"] is False
    assert db_session.query(LienNotice).count() == 0


def test_a_person_releases_it_and_it_stays_released(
    client, seed_accounts, seed_customer
):
    _holds_on(client)
    sub, job, bill = _setup(client, seed_accounts, seed_customer.id)
    _ok(_notice(client, job["id"], sub["id"]), 201)
    rel = _ok(client.post(f"/api/bills/{bill['id']}/release-hold"))
    assert rel["on_hold"] is False and rel["hold_suggestions"] == []
    assert _ok(client.post("/api/bills/apply-program-holds"))["placed"] == 0


def test_a_new_bill_of_the_sub_on_the_job_is_held_as_it_is_entered(
    client, seed_accounts, seed_customer
):
    _holds_on(client)
    sub, job, _ = _setup(client, seed_accounts, seed_customer.id)
    _ok(_notice(client, job["id"], sub["id"]), 201)
    later = _ok(_bill(client, seed_accounts, sub["id"], job["id"], "E-3"))
    assert later["on_hold"] is True
    assert later["hold_reason"].endswith("was asked for on this job.")


# ── the screen and the words ─────────────────────────────────────────────


def test_the_lien_papers_tab_shows_and_takes_it():
    src = (ROOT / "app/static/js/lien_papers.js").read_text(encoding="utf-8")
    assert '<th scope="col">Joint check</th>' in src
    assert '<label for="ln-sub">Works for (your Sub)' in src
    assert 'id="ln-sub" name="subcontractor_id"' in src
    assert '<label for="ln-joint"' in src and 'id="ln-joint" type="checkbox"' in src
    assert "subcontractor_id: v('subcontractor_id')" in src
    settings = (ROOT / "app/static/js/settings.js").read_text(encoding="utf-8")
    assert "asked for a joint check on the job in a lien notice" in settings


def test_the_docs_say_it_and_work_out_no_deadline():
    contractor = " ".join(
        (ROOT / "docs/contractor-mode.md").read_text(encoding="utf-8").split()
    )
    assert "Joint check asked for" in contractor
    assert "works out no deadline" in contractor


# ── the migration ────────────────────────────────────────────────────────

REVISION = "c2331c3d9e03"
BELOW = "c2331b2a7c02"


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
                    "INSERT INTO jobs (id, customer_id, name, status)"
                    " VALUES (1, 1, 'J', 'active')"
                )
            )
            conn.execute(
                sa.text(
                    "INSERT INTO lien_notices (id, job_id, sender_name, notice_kind,"
                    " received_date) VALUES (1, 1, 'S', 'preliminary', '2026-10-01')"
                )
            )
        command.upgrade(cfg, REVISION)  # its own step (#770)
        insp = sa.inspect(engine)
        cols = {c["name"] for c in insp.get_columns("lien_notices")}
        assert {"subcontractor_id", "joint_check"} <= cols
        fks = [
            f
            for f in insp.get_foreign_keys("lien_notices")
            if f["constrained_columns"] == ["subcontractor_id"]
        ]
        assert [f["referred_table"] for f in fks] == ["vendors"]
        with engine.begin() as conn:
            # a notice already there asks for no joint check
            assert conn.execute(
                sa.text("SELECT subcontractor_id, joint_check FROM lien_notices")
            ).fetchall() == [(None, False)]
        command.upgrade(cfg, REVISION)  # already there: nothing to do
        command.downgrade(cfg, BELOW)
        cols = {c["name"] for c in sa.inspect(engine).get_columns("lien_notices")}
        assert not {"subcontractor_id", "joint_check"} & cols
        with engine.begin() as conn:
            assert conn.execute(
                sa.text("SELECT sender_name FROM lien_notices")
            ).fetchall() == [("S",)]
        command.upgrade(cfg, REVISION)  # and up again
    finally:
        engine.dispose()


def test_the_migration_sits_on_the_attention_step():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert script.get_revision(REVISION).down_revision == BELOW


def test_the_migration_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "notices.db").as_posix())


def test_the_migration_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
