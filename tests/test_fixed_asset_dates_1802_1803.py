"""Depreciation adds up the same however often it is run (#1802), and a
disposal can't be dated before the purchase or before depreciation already
posted (#1803).

#1802. A run posts whole months and then set the asset's date to the run
date, so the days past the last whole month were dropped. An asset bought
January 1 and run on February 28 and again on April 15 had two months
posted; run once on April 15 it had three. The date now moves on by the
months posted.

#1803. A disposal takes off all the depreciation the asset has. Dated
before some of it, it reversed depreciation from after the day of the sale.
Dated before the purchase, it sold an asset the books did not yet have."""

from datetime import date

import pytest

from app.models.fixed_assets import FixedAsset
from app.models.transactions import Transaction
from app.services.fixed_assets import (
    _full_months_between,
    _months_after,
    depreciated_through,
)
from tests.test_fixed_assets import computer_type, fa_accounts  # noqa: F401


@pytest.fixture
def machine(client, computer_type):  # noqa: F811
    """$12,000 over the type's five years with nothing left at the end:
    $200.00 a month."""

    def _make(purchased="2026-01-01", name="Lathe"):
        r = client.post(
            "/api/fixed-assets",
            json={
                "name": name,
                "asset_type_id": computer_type["id"],
                "purchase_date": purchased,
                "purchase_price": 12000,
                "salvage_value": 0,
            },
        )
        assert r.status_code == 201, r.text
        return r.json()["id"]

    return _make


def _run(client, day):
    r = client.post("/api/fixed-assets/run-depreciation", json={"run_date": day})
    assert r.status_code == 200, r.text
    return r.json()["total"]


def _asset(client, asset_id):
    return client.get(f"/api/fixed-assets/{asset_id}").json()


# ── #1802 ────────────────────────────────────────────────────────────────


def test_two_runs_add_up_to_what_one_run_does(client, machine):
    asset = machine()
    assert _run(client, "2026-02-28") == 200.0  # one whole month
    assert _run(client, "2026-04-15") == 400.0  # February and March, not one
    after = _asset(client, asset)
    assert after["accumulated_depreciation"] == 600.0
    # depreciated through April 1, though it was run on the 15th
    assert after["last_depreciation_date"] == "2026-04-01"


def test_one_run_to_the_same_day_is_the_same(client, machine):
    asset = machine()
    assert _run(client, "2026-04-15") == 600.0
    assert _asset(client, asset)["last_depreciation_date"] == "2026-04-01"


def test_run_every_month_end_a_year_is_twelve_months(client, machine):
    asset = machine("2026-01-15")
    ends = "01-31 02-28 03-31 04-30 05-31 06-30 07-31 08-31 09-30 10-31 11-30 12-31"
    posted = [_run(client, f"2026-{day}") for day in ends.split()]
    # nothing in January (not yet a month), then a month at every month end
    assert posted == [0] + [200.0] * 11
    assert _run(client, "2027-01-15") == 200.0
    assert _asset(client, asset)["accumulated_depreciation"] == 2400.0


def test_running_twice_the_same_day_posts_once(client, machine):
    machine("2026-01-31")
    assert _run(client, "2026-03-30") == 200.0
    assert _run(client, "2026-03-30") == 0
    assert _run(client, "2026-03-31") == 0  # the 1st of April is the next
    assert _run(client, "2026-04-01") == 200.0


def test_the_entry_is_still_dated_the_run_date(client, db_session, machine):
    machine()
    _run(client, "2026-04-15")
    entry = db_session.query(Transaction).filter_by(source_type="depreciation").one()
    assert entry.date == date(2026, 4, 15)


@pytest.mark.parametrize(
    "start,months,day",
    [
        (date(2026, 1, 1), 3, date(2026, 4, 1)),
        (date(2026, 1, 15), 0, date(2026, 1, 15)),
        (date(2026, 11, 20), 3, date(2027, 2, 20)),
        (date(2026, 1, 31), 1, date(2026, 3, 1)),  # no February 31
        (date(2026, 1, 31), 2, date(2026, 3, 31)),
        (date(2027, 12, 30), 2, date(2028, 3, 1)),  # 2028 has a February 29 only
        (date(2026, 12, 31), 12, date(2027, 12, 31)),
    ],
)
def test_months_after_agrees_with_the_month_count(start, months, day):
    assert _months_after(start, months) == day
    assert _full_months_between(start, day) == months
    # and it is the first day that is that many months on
    if months:
        before = date.fromordinal(day.toordinal() - 1)
        assert _full_months_between(start, before) == months - 1


def test_depreciated_through_never_passes_the_run_date():
    asset = FixedAsset(purchase_date=date(2026, 1, 31))
    for ordinal in range(date(2026, 1, 31).toordinal(), date(2027, 3, 2).toordinal()):
        run = date.fromordinal(ordinal)
        through = depreciated_through(asset, run)
        assert asset.purchase_date <= through <= run
        # what is left over is less than a month
        assert _full_months_between(through, run) == 0


# ── #1803 ────────────────────────────────────────────────────────────────


def _dispose(client, seed_accounts, asset_id, day, proceeds=9000):
    return client.post(
        f"/api/fixed-assets/{asset_id}/dispose",
        json={
            "disposal_date": day,
            "proceeds": proceeds,
            "deposit_account_id": seed_accounts["1000"].id,
        },
    )


def _untouched(client, db_session, asset_id):
    db_session.expire_all()
    assert _asset(client, asset_id)["status"] == "registered"
    assert (
        db_session.query(Transaction).filter_by(source_type="asset_disposal").all()
        == []
    )


def test_a_disposal_before_the_purchase_is_refused(
    client, db_session, seed_accounts, machine
):
    asset = machine("2026-12-15")
    r = _dispose(client, seed_accounts, asset, "2026-12-01")
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == (
        "The disposal date can't be before the purchase date, December 15, 2026."
    )
    _untouched(client, db_session, asset)
    # the day it was bought is allowed
    assert _dispose(client, seed_accounts, asset, "2026-12-15").status_code == 200


def test_a_disposal_before_posted_depreciation_is_refused(
    client, db_session, seed_accounts, machine
):
    asset = machine()
    assert _run(client, "2026-11-01") == 2000.0
    r = _dispose(client, seed_accounts, asset, "2026-06-01", proceeds=5000)
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == (
        "This asset is depreciated through November 1, 2026. "
        "Use that date or a later one."
    )
    _untouched(client, db_session, asset)
    assert _asset(client, asset)["accumulated_depreciation"] == 2000.0
    ok = _dispose(client, seed_accounts, asset, "2026-11-01", proceeds=5000)
    assert ok.status_code == 200, ok.text
    assert ok.json()["gain_loss"] == -5000.0  # 5,000 + 2,000 - 12,000


def test_the_entrys_own_date_counts_when_it_is_later(
    client, db_session, seed_accounts, machine
):
    # run on the 15th: depreciated through the 1st, the entry dated the 15th
    asset = machine()
    _run(client, "2026-04-15")
    r = _dispose(client, seed_accounts, asset, "2026-04-10")
    assert r.status_code == 400, r.text
    # and the message does not call the 15th the day depreciated through
    assert r.json()["detail"] == (
        "This asset's last depreciation entry is dated April 15, 2026. "
        "Use that date or a later one."
    )
    _untouched(client, db_session, asset)
    assert _dispose(client, seed_accounts, asset, "2026-04-15").status_code == 200


def test_a_disposal_with_no_depreciation_yet_reads_as_before(
    client, seed_accounts, machine
):
    asset = machine()
    r = _dispose(client, seed_accounts, asset, "2026-01-20")
    assert r.status_code == 200, r.text
    assert r.json()["gain_loss"] == -3000.0


def test_the_reconciliation_reads_the_ledger_to_the_runs_entry(client, machine):
    machine()
    _run(client, "2026-04-15")
    gl = client.get("/api/fixed-assets/reports/reconciliation").json()[
        "gl_reconciliation"
    ]
    assert gl["register_last_depreciation_date"] == "2026-04-01"
    [accumulated] = [a for a in gl["accounts"] if a["kind"].startswith("Accumulated")]
    assert accumulated["register_amount"] == 600.0
    assert accumulated["gl_balance"] == 600.0 and accumulated["variance"] == 0
    # the entry is dated the 15th, after the day depreciated through
    assert accumulated["gl_at_last_depr"] == 600.0
