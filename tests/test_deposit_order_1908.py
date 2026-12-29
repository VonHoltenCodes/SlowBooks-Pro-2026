"""A deposit lists its payments in the order Make Deposits was sorted in
(#1908).

Make Deposits listed the payments waiting newest first and its headings did
not sort; a deposit listed the payments it took oldest first. The waiting
list's headings sort now, as every list's do (one press on Method puts the
cash together), and once a heading has sorted the list the form asks the
deposit to keep the order sent (`keep_order`): its view, its edit form and
its slip all list the payments that way. A deposit made from a list nobody
sorted, over the API without `keep_order`, or before 2.34.1 lists oldest
first, as it always did, so no slip changes unless a heading was pressed.

Migration a7d3f1c9e2b4 adds the place each payment holds
(transaction_lines.deposit_position); walked up, down and up again on a
SQLite file, and on PostgreSQL where SLOWBOOKS_TEST_POSTGRES_URL names a
server.
"""

from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic import command

from app import db_definitions
from app.models.transactions import TransactionLine
from app.services import pdf_service
from tests.test_migration_w2_box12_1728 import _cfg
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parent.parent
JS = (ROOT / "app/static/js/deposits.js").read_text(encoding="utf-8")
PREV = "e5a8c1d7b3f2"
REVISION = "a7d3f1c9e2b4"
COLUMN = "deposit_position"


@pytest.fixture
def diner(client):
    return client.post("/api/customers", json={"name": "Acme Diner"}).json()["id"]


def _receive(client, cid, amount, date, check=None, method="Check"):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": cid,
            "date": date,
            "amount": amount,
            "method": method,
            "check_number": check,
            "allocations": [],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture
def waiting(client, seed_accounts, diner):
    """Two checks with some cash between them, by the name each goes by
    here: its Make Deposits line id."""
    ids = {
        "check_4420": _receive(client, diner, "332.30", "2026-09-10", check="4420"),
        "cash": _receive(client, diner, "25.00", "2026-09-11", method="Cash"),
        "check_4421": _receive(client, diner, "100.00", "2026-09-12", check="4421"),
    }
    pending = client.get("/api/deposits/pending").json()
    by_payment = {p["payment_id"]: p["transaction_line_id"] for p in pending}
    return {name: by_payment[pid] for name, pid in ids.items()}


def _deposit(client, seed_accounts, line_ids, keep_order=True):
    body = {
        "deposit_to_account_id": seed_accounts["1000"].id,
        "date": "2026-09-14",
        "line_ids": line_ids,
    }
    if keep_order is not None:
        body["keep_order"] = keep_order
    r = client.post("/api/deposits", json=body)
    assert r.status_code in (200, 201), r.text
    return r.json()["transaction_id"]


def _order(client, deposit_id):
    d = client.get(f"/api/deposits/{deposit_id}")
    assert d.status_code == 200, d.text
    return [p["transaction_line_id"] for p in d.json()["payments"]]


def _oldest_first(waiting):
    return [waiting["check_4420"], waiting["cash"], waiting["check_4421"]]


def test_asked_to_the_deposit_keeps_the_order_sent(client, seed_accounts, waiting):
    # the cash first, then the checks, newest first: no date order gives it
    sent = [waiting["cash"], waiting["check_4421"], waiting["check_4420"]]
    dep = _deposit(client, seed_accounts, sent)
    assert _order(client, dep) == sent


@pytest.mark.parametrize("keep_order", [None, False])
def test_not_asked_it_lists_oldest_first_as_before(
    client, seed_accounts, waiting, db_session, keep_order
):
    sent = [waiting["cash"], waiting["check_4421"], waiting["check_4420"]]
    dep = _deposit(client, seed_accounts, sent, keep_order=keep_order)
    assert _order(client, dep) == _oldest_first(waiting)
    # and holds no places, as a deposit made before 2.34.1 holds none
    places = [
        ln.deposit_position
        for ln in db_session.query(TransactionLine).filter(
            TransactionLine.deposit_transaction_id == dep
        )
    ]
    assert places == [None, None, None]


def test_the_slip_of_a_list_nobody_sorted_is_as_it_was(
    client, seed_accounts, waiting, monkeypatch
):
    monkeypatch.setattr(pdf_service, "render_pdf", lambda html, **kw: html.encode())
    # Make Deposits' own order, newest first, sent without keep_order
    sent = [waiting["check_4421"], waiting["cash"], waiting["check_4420"]]
    dep = _deposit(client, seed_accounts, sent, keep_order=None)
    html = client.get(f"/api/deposits/{dep}/pdf").text
    rows = html[html.index("<tbody") :]
    assert rows.index("$332.30") < rows.index("$25.00") < rows.index("$100.00")


def test_the_slip_lists_them_in_that_order(client, seed_accounts, waiting, monkeypatch):
    monkeypatch.setattr(pdf_service, "render_pdf", lambda html, **kw: html.encode())
    sent = [waiting["cash"], waiting["check_4421"], waiting["check_4420"]]
    dep = _deposit(client, seed_accounts, sent)
    html = client.get(f"/api/deposits/{dep}/pdf").text
    rows = html[html.index("<tbody") :]
    assert rows.index("$25.00") < rows.index("$100.00") < rows.index("$332.30")
    # and the other way about, the slip follows
    client.post(f"/api/deposits/{dep}/void")
    again = _deposit(client, seed_accounts, list(reversed(sent)))
    html = client.get(f"/api/deposits/{again}/pdf").text
    rows = html[html.index("<tbody") :]
    assert rows.index("$332.30") < rows.index("$100.00") < rows.index("$25.00")


def test_an_edit_of_a_deposit_that_keeps_an_order_takes_the_order_sent(
    client, seed_accounts, waiting
):
    sent = [waiting["cash"], waiting["check_4420"]]
    dep = _deposit(client, seed_accounts, sent)
    # as its form sends them: the payments it holds, in their order, then
    # the one added
    new = [waiting["cash"], waiting["check_4420"], waiting["check_4421"]]
    r = client.put(f"/api/deposits/{dep}", json={"line_ids": new})
    assert r.status_code == 200, r.text
    assert [p["transaction_line_id"] for p in r.json()["payments"]] == new
    assert _order(client, dep) == new


def test_an_edit_of_a_deposit_that_keeps_none_stays_oldest_first(
    client, seed_accounts, waiting
):
    dep = _deposit(
        client, seed_accounts, [waiting["cash"], waiting["check_4420"]], keep_order=None
    )
    new = [waiting["check_4421"], waiting["cash"], waiting["check_4420"]]
    r = client.put(f"/api/deposits/{dep}", json={"line_ids": new})
    assert r.status_code == 200, r.text
    assert _order(client, dep) == _oldest_first(waiting)


def test_an_edit_can_set_the_order_or_take_it_off(client, seed_accounts, waiting):
    dep = _deposit(
        client, seed_accounts, [waiting["cash"], waiting["check_4420"]], keep_order=None
    )
    new = [waiting["check_4421"], waiting["cash"], waiting["check_4420"]]
    r = client.put(f"/api/deposits/{dep}", json={"line_ids": new, "keep_order": True})
    assert r.status_code == 200, r.text
    assert _order(client, dep) == new
    r = client.put(f"/api/deposits/{dep}", json={"line_ids": new, "keep_order": False})
    assert r.status_code == 200, r.text
    assert _order(client, dep) == _oldest_first(waiting)


def test_an_edit_that_names_no_payments_keeps_their_order(
    client, seed_accounts, waiting
):
    sent = [waiting["check_4421"], waiting["cash"], waiting["check_4420"]]
    dep = _deposit(client, seed_accounts, sent)
    r = client.put(f"/api/deposits/{dep}", json={"reference": "SLIP-12"})
    assert r.status_code == 200, r.text
    assert _order(client, dep) == sent


def test_a_payment_taken_off_leaves_the_rest_in_order(
    client, seed_accounts, waiting, db_session
):
    sent = [waiting["check_4421"], waiting["cash"], waiting["check_4420"]]
    dep = _deposit(client, seed_accounts, sent)
    kept = [waiting["check_4421"], waiting["check_4420"]]
    r = client.put(f"/api/deposits/{dep}", json={"line_ids": kept})
    assert r.status_code == 200, r.text
    assert _order(client, dep) == kept
    # the one taken off waits again, and holds no place
    db_session.expire_all()
    off = db_session.get(TransactionLine, waiting["cash"])
    assert off.deposit_transaction_id is None and off.deposit_position is None


def test_a_void_gives_the_places_back(client, seed_accounts, waiting, db_session):
    sent = [waiting["cash"], waiting["check_4420"]]
    dep = _deposit(client, seed_accounts, sent)
    assert client.post(f"/api/deposits/{dep}/void").status_code == 200
    db_session.expire_all()
    for line_id in sent:
        line = db_session.get(TransactionLine, line_id)
        assert line.deposit_transaction_id is None and line.deposit_position is None


def test_the_place_is_not_a_change_a_history_reads_out():
    from app.services import activity

    assert COLUMN in activity._QUIET_FIELDS
    assert COLUMN in activity._COPY_LINE_SKIP


def test_the_waiting_list_is_the_shared_list_and_sends_its_order():
    drawn = JS[JS.index("    _pendingHtml(pending) {") :]
    drawn = drawn[: drawn.index("\n    },")]
    # the shared record list, so the headings sort, say how (aria-sort) and
    # take the keyboard as every list's do
    assert "return listViewHtml({" in drawn
    assert "sort: { id: DepositsPage._LIST }," in drawn
    for key in ("date", "received_from", "ref_sort", "method", "amount"):
        assert f"key: '{key}' }}" in drawn, key
    # a tick is kept by the page, so a sort (which draws the rows again)
    # and another page of a long list both keep it
    assert "DepositsPage._ticked.has(p.id) ? ' checked' : ''" in drawn
    send = JS[JS.index("    async makeDeposit() {") :]
    send = send[: send.index("\n    },")]
    assert "DepositsPage._tickedRows().forEach(p => {" in send
    assert "lineIds.push(p.id);" in send
    # the order is kept only once a heading has sorted the list
    assert "const sorted = !!ListView.chosen(DepositsPage._LIST).column;" in send
    assert "...(sorted && lineIds.length ? { keep_order: true } : {})," in send
    rows = JS[JS.index("    _tickedRows() {") :]
    rows = rows[: rows.index("\n    },")]
    # the whole list as sorted, every page of it
    assert "ListView.rows(DepositsPage._LIST)" in rows


def _columns(engine):
    return {c["name"]: c for c in sa.inspect(engine).get_columns("transaction_lines")}


def _walk(url):
    cfg = _cfg(url)
    command.upgrade(cfg, PREV)
    engine = sa.create_engine(url)
    try:
        assert COLUMN not in _columns(engine)
        command.upgrade(cfg, REVISION)
        col = _columns(engine)[COLUMN]
        assert col["nullable"] is True
        assert set(_columns(engine)) == set(TransactionLine.__table__.columns.keys())
        command.downgrade(cfg, PREV)
        assert COLUMN not in _columns(engine)
        command.upgrade(cfg, "head")
        assert COLUMN in _columns(engine)
        with engine.begin() as conn:
            # the views and triggers came back with it
            assert set(db_definitions._installed(conn)) == set(
                db_definitions._statements(engine.dialect.name)
            )
    finally:
        engine.dispose()


def test_up_down_and_up_again(tmp_path):
    _walk("sqlite:///" + (tmp_path / "books.db").as_posix())


def test_the_step_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)
