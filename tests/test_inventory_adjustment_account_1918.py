"""#1918: choosing the account inventory adjustments post to.

An adjustment's other side went to the account numbered 5900 when the chart
had one, else to the item's own cost of goods account, and a company that
keeps its accountant's numbers in account names had no visible way to choose
it. Settings → Connections → Inventory has "Inventory adjustments post to"
(inventory_adjustment_account_id, a remembered account id): an active
expense or cost of goods sold account. With none chosen nothing changes.
Chosen, every adjustment posts there: the one-item route and the adjustment
of several items, which ask the one rule
(inventory_service.adjustment_offset_account_id). A choice that no longer
stands (inactive, deleted, retyped) falls back to the rule that was always
there and never fails an adjustment.
"""

import secrets
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.accounts import Account, AccountType
from app.models.settings import DEFAULT_SETTINGS
from app.models.transactions import TransactionLine
from app.models.users import ROLE_ACCOUNTANT, ROLE_BOOKKEEPER, ROLE_READONLY
from app.services import company_template, inventory_service
from app.services.settings_service import set_setting
from tests import made_up
from tests.test_rbac_users import _mk_user

KEY = "inventory_adjustment_account_id"
ROOT = Path(__file__).resolve().parent.parent
D = Decimal


def _put(client, value, **more):
    return client.put("/api/settings", json={KEY: value, **more})


def _saved(client):
    return client.get("/api/settings").json()[KEY]


def _account(db_session, name, kind=AccountType.EXPENSE, number=None, active=True):
    acct = Account(
        account_number=number,
        name=name,
        account_type=kind,
        is_active=active,
        balance=D("0"),
    )
    db_session.add(acct)
    db_session.commit()
    return acct


@pytest.fixture(name="shrink")
def shrink_fixture(db_session, seed_accounts):
    """The company's own account, its accountant's number in the name."""
    return _account(db_session, "6xxx · Inventory Shrinkage")


@pytest.fixture(name="widget")
def widget_fixture(client, seed_accounts):
    """10 Widgets at 4.00 on 1300 Inventory."""
    r = client.post(
        "/api/items",
        json={
            "name": "Widget",
            "item_type": "product",
            "rate": "25.00",
            "cost": "4.00",
            "track_inventory": True,
            "quantity_on_hand": "10",
            "asset_account_id": seed_accounts["1300"].id,
            "is_taxable": False,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


def _adjust_one(client, item, delta):
    r = client.post(f"/api/items/{item['id']}/adjust", json={"quantity_delta": delta})
    assert r.status_code == 200, r.text
    return r.json()["transaction_id"]


def _adjust_several(client, item, delta):
    r = client.post(
        "/api/inventory/adjustments",
        json={
            "memo": "Count",
            "lines": [{"item_id": item["id"], "quantity_delta": delta}],
        },
    )
    assert r.status_code == 201, r.text
    return r.json()["transaction_id"]


ROUTES = {"one item": _adjust_one, "several items": _adjust_several}


def _sides(db_session, txn_id):
    """{account id: (debit, credit)} of the entry, which must foot."""
    rows = db_session.query(TransactionLine).filter_by(transaction_id=txn_id).all()
    assert rows and sum(r.debit for r in rows) == sum(r.credit for r in rows)
    out = {}
    for r in rows:
        debit, credit = out.get(r.account_id, (D("0"), D("0")))
        out[r.account_id] = (debit + r.debit, credit + r.credit)
    return out


# ---------------------------------------------------------------------------
# Not chosen: the rule that was always there
# ---------------------------------------------------------------------------


def test_it_is_not_chosen_until_someone_chooses(client, seed_accounts):
    assert DEFAULT_SETTINGS[KEY] == ""
    assert _saved(client) == ""


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_not_chosen_with_no_5900_it_posts_to_the_items_cost_of_goods(
    client, db_session, seed_accounts, widget, route
):
    assert db_session.query(Account).filter_by(account_number="5900").count() == 0
    txn = ROUTES[route](client, widget, -2)
    assert _sides(db_session, txn) == {
        seed_accounts["5000"].id: (D("8.00"), D("0")),
        seed_accounts["1300"].id: (D("0"), D("8.00")),
    }


@pytest.mark.parametrize("route", sorted(ROUTES))
def test_not_chosen_with_a_5900_it_posts_there(
    client, db_session, seed_accounts, widget, route
):
    usual = _account(db_session, "Inventory Adjustments", number="5900")
    txn = ROUTES[route](client, widget, -2)
    assert _sides(db_session, txn) == {
        usual.id: (D("8.00"), D("0")),
        seed_accounts["1300"].id: (D("0"), D("8.00")),
    }


# ---------------------------------------------------------------------------
# Chosen
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("route", sorted(ROUTES))
@pytest.mark.parametrize("with_5900", [False, True])
def test_chosen_every_adjustment_posts_there_and_foots(
    client, db_session, seed_accounts, widget, shrink, route, with_5900
):
    if with_5900:
        _account(db_session, "Inventory Adjustments", number="5900")
    assert _put(client, str(shrink.id)).status_code == 200
    assert _saved(client) == str(shrink.id)
    down = ROUTES[route](client, widget, -2)
    assert _sides(db_session, down) == {
        shrink.id: (D("8.00"), D("0")),
        seed_accounts["1300"].id: (D("0"), D("8.00")),
    }
    up = ROUTES[route](client, widget, 3)
    assert _sides(db_session, up) == {
        seed_accounts["1300"].id: (D("12.00"), D("0")),
        shrink.id: (D("0"), D("12.00")),
    }


def test_a_cost_of_goods_sold_account_can_be_chosen(
    client, db_session, seed_accounts, widget
):
    own = _account(db_session, "Shrinkage (cost of goods)", AccountType.COGS)
    assert _put(client, own.id).status_code == 200
    txn = _adjust_one(client, widget, -1)
    assert own.id in _sides(db_session, txn)


def test_an_adjustment_already_saved_is_not_moved(
    client, db_session, seed_accounts, widget, shrink
):
    before = _adjust_one(client, widget, -2)
    was = _sides(db_session, before)
    assert _put(client, str(shrink.id)).status_code == 200
    db_session.expire_all()
    assert _sides(db_session, before) == was
    assert shrink.id not in was


def test_blank_clears_the_choice(client, db_session, seed_accounts, widget, shrink):
    assert _put(client, str(shrink.id)).status_code == 200
    assert _put(client, "").status_code == 200
    assert _saved(client) == ""
    txn = _adjust_one(client, widget, -1)
    assert seed_accounts["5000"].id in _sides(db_session, txn)


def test_one_place_answers_which_account():
    """No second copy of the rule: only adjustment_offset_account_id looks
    for 5900, and both postings ask it."""
    source = (ROOT / "app/services/inventory_service.py").read_text(encoding="utf-8")
    assert source.count('Account.account_number == "5900"') == 1
    assert source.count("offset_id = adjustment_offset_account_id(db, item)") == 2
    for path in (ROOT / "app").rglob("*.py"):
        if path.name != "inventory_service.py":
            text = path.read_text(encoding="utf-8")
            assert 'account_number == "5900"' not in text, path


# ---------------------------------------------------------------------------
# Refused choices
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "number",
    [
        "1100",  # Accounts Receivable
        "2000",  # Accounts Payable
        "1200",  # Undeposited Funds
        "1300",  # the inventory asset account itself
        "1000",  # a bank account
        "4000",  # income
        "3000",  # equity
    ],
)
def test_an_account_that_is_not_expense_or_cost_of_goods_is_refused(
    client, seed_accounts, shrink, number
):
    assert _put(client, str(shrink.id)).status_code == 200
    acct = seed_accounts[number]
    r = _put(client, str(acct.id))
    assert r.status_code == 422, r.text
    said = r.json()["detail"]
    assert "Inventory adjustments post to" in said and acct.name in said
    assert "expense or cost of goods sold account" in said
    assert "Nothing was saved" in said
    assert _saved(client) == str(shrink.id)


def test_an_inactive_account_is_refused(client, db_session, seed_accounts):
    idle = _account(db_session, "Old Shrinkage", active=False)
    r = _put(client, str(idle.id))
    assert r.status_code == 422, r.text
    assert "Old Shrinkage is inactive" in r.json()["detail"]
    assert _saved(client) == ""


@pytest.mark.parametrize("bad", ["999999", "abc", "-4", "1.5"])
def test_an_id_not_in_the_chart_is_refused(client, seed_accounts, bad):
    r = _put(client, bad)
    assert r.status_code == 422, r.text
    assert "in the chart" in r.json()["detail"]
    assert _saved(client) == ""


def test_a_refused_choice_saves_nothing_else(client, seed_accounts):
    before = client.get("/api/settings").json()["company_phone"]
    r = _put(client, str(seed_accounts["1100"].id), company_phone="555-0100")
    assert r.status_code == 422, r.text
    assert client.get("/api/settings").json()["company_phone"] == before


# ---------------------------------------------------------------------------
# A choice that no longer stands
# ---------------------------------------------------------------------------


def _unmake(db_session, acct, how):
    if how == "inactive":
        acct.is_active = False
    elif how == "retyped":
        acct.account_type = AccountType.ASSET
    else:
        db_session.delete(acct)
    db_session.commit()


@pytest.mark.parametrize("route", sorted(ROUTES))
@pytest.mark.parametrize("how", ["inactive", "retyped", "deleted"])
@pytest.mark.parametrize("with_5900", [False, True])
def test_a_choice_that_no_longer_stands_falls_back_and_nothing_fails(
    client, db_session, seed_accounts, widget, shrink, route, how, with_5900
):
    usual = seed_accounts["5000"]
    if with_5900:
        usual = _account(db_session, "Inventory Adjustments", number="5900")
    assert _put(client, str(shrink.id)).status_code == 200
    gone_id = shrink.id
    _unmake(db_session, shrink, how)
    txn = ROUTES[route](client, widget, -2)
    sides = _sides(db_session, txn)
    assert gone_id not in sides
    assert sides[usual.id] == (D("8.00"), D("0"))
    # the choice is still what was saved: the page says it no longer stands
    assert _saved(client) == str(gone_id)
    assert inventory_service.chosen_adjustment_account(db_session) is None


@pytest.mark.parametrize("how", ["inactive", "retyped", "deleted"])
def test_sent_back_unchanged_it_is_left_as_it_was_and_the_rest_is_saved(
    client, db_session, seed_accounts, shrink, how
):
    assert _put(client, str(shrink.id)).status_code == 200
    gone_id = str(shrink.id)
    _unmake(db_session, shrink, how)
    r = _put(client, gone_id, company_phone="555-0100")
    assert r.status_code == 200, r.text
    [note] = r.json()["account_notes"]
    assert note.startswith("Inventory adjustments post to: ")
    assert "left as it was" in note and "as if no account were chosen" in note
    assert _saved(client) == gone_id
    assert client.get("/api/settings").json()["company_phone"] == "555-0100"
    # and another account, or none, replaces it
    other = _account(db_session, "Spoilage")
    assert _put(client, str(other.id)).status_code == 200
    assert _saved(client) == str(other.id)
    assert _put(client, "").status_code == 200


def test_made_active_again_the_choice_stands_again(
    client, db_session, seed_accounts, widget, shrink
):
    assert _put(client, str(shrink.id)).status_code == 200
    _unmake(db_session, shrink, "inactive")
    assert seed_accounts["5000"].id in _sides(
        db_session, _adjust_one(client, widget, -1)
    )
    shrink.is_active = True
    db_session.commit()
    assert shrink.id in _sides(db_session, _adjust_one(client, widget, -1))


def test_a_stored_value_that_is_not_an_id_is_no_choice(
    client, db_session, seed_accounts, widget
):
    set_setting(db_session, KEY, "not-a-number")
    db_session.commit()
    txn = _adjust_one(client, widget, -1)
    assert seed_accounts["5000"].id in _sides(db_session, txn)


# ---------------------------------------------------------------------------
# Who may, and a company started from another
# ---------------------------------------------------------------------------


def _signed_in(db_session, role):
    password = made_up.password() + made_up.password()
    name = f"u-{role}-{secrets.token_hex(3)}"
    _mk_user(db_session, name, password, role)
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return c


@pytest.mark.parametrize("role", [ROLE_BOOKKEEPER, ROLE_ACCOUNTANT, ROLE_READONLY])
def test_only_an_administrator_changes_it(
    client, db_session, seed_accounts, shrink, role
):
    other = _signed_in(db_session, role)
    assert _put(other, str(shrink.id)).status_code == 403
    assert _saved(client) == ""


def test_a_company_started_from_another_keeps_it_as_the_payroll_accounts_are():
    """The chart is copied with its ids, so a remembered account id still
    names the same account in the new company."""
    assert KEY in company_template.COPIED_SETTINGS
    assert "payroll_wages_account_id" in company_template.COPIED_SETTINGS
    assert KEY not in company_template.NEVER_COPIED_SETTINGS


def test_the_settings_page_draws_the_picker_in_its_own_section():
    js = (ROOT / "app/static/js/settings.js").read_text(encoding="utf-8")
    section = js[js.index('id="settings-inventory"') :]
    section = section[: section.index('<div class="settings-section"')]
    assert 'data-group="connections"' in js[js.index('id="settings-inventory"') - 80 :]
    assert "SettingsPage._inventoryAdjustmentAccountHtml(s, accounts)" in section
    assert "settings-inventory-adjustment-account-help" in section
