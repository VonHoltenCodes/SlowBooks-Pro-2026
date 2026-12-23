"""#597: the Trial Balance reads as QuickBooks does: balance-sheet accounts
at their balance as of the end date, income and expense accounts for the
period, with a derived row for earlier periods' net income so it foots."""

from decimal import Decimal

import pytest

from app.services.ledger_exports import rows_of

PERIOD = "start_date=2026-01-01&end_date=2026-12-31"


def _je(client, accts, when, dr, cr, amount):
    r = client.post(
        "/api/journal",
        json={
            "date": when,
            "description": "tb",
            "lines": [
                {"account_id": accts[dr].id, "debit": amount},
                {"account_id": accts[cr].id, "credit": amount},
            ],
        },
    )
    assert r.status_code == 201, r.text


@pytest.fixture
def books(client, seed_accounts):
    _je(client, seed_accounts, "2025-12-15", "1000", "4000", "500.00")
    _je(client, seed_accounts, "2025-12-20", "6000", "1000", "100.00")
    _je(client, seed_accounts, "2026-02-01", "1000", "4000", "1200.00")
    _je(client, seed_accounts, "2026-03-05", "6000", "1000", "345.50")
    return seed_accounts


def _by_number(tb):
    return {i["account_number"]: i for i in tb["items"]}


def test_bank_at_its_balance_and_expense_for_the_period(client, books):
    tb = client.get(f"/api/reports/trial-balance?{PERIOD}").json()
    rows = _by_number(tb)
    assert rows["1000"]["total_debit"] == 1254.50  # 500 - 100 + 1200 - 345.50
    assert rows["1000"]["total_credit"] == 0
    assert rows["6000"]["total_debit"] == 345.50  # this year only
    assert rows["4000"]["total_credit"] == 1200.00


def test_it_foots_with_the_prior_periods_net_income_row(client, books):
    tb = client.get(f"/api/reports/trial-balance?{PERIOD}").json()
    prior = [i for i in tb["items"] if i["account_id"] is None]
    assert len(prior) == 1 and prior[0]["account_name"].endswith("(prior periods)")
    assert prior[0]["total_credit"] == 400.00  # 500 income - 100 expense
    assert tb["total_debit"] == tb["total_credit"] == 1600.00
    assert tb["difference"] == 0


def test_no_prior_activity_adds_no_row(client, seed_accounts):
    _je(client, seed_accounts, "2026-02-01", "1000", "4000", "75.00")
    tb = client.get(f"/api/reports/trial-balance?{PERIOD}").json()
    assert all(i["account_id"] for i in tb["items"])
    assert tb["total_debit"] == tb["total_credit"] == 75.00


def test_the_pdf_and_csv_carry_the_same_figures(client, books):
    tb = client.get(f"/api/reports/trial-balance?{PERIOD}").json()
    assert client.get(f"/api/reports/trial-balance/pdf?{PERIOD}").status_code == 200
    r = client.get(f"/api/reports/trial-balance/csv?{PERIOD}")
    assert r.status_code == 200
    rows = rows_of(r.text)
    body, total = rows[1:-1], rows[-1]
    assert len(body) == len(tb["items"])
    bank = next(row for row in body if row[0] == "1000")
    assert Decimal(bank[3]) == Decimal("1254.50")
    assert total[3] == total[4] == "1600.00"


def test_an_end_date_alone_foots(client, books):
    # the start defaulted to today's fiscal year, so an end date in the year
    # before put the whole of 2025 into the prior-periods row (debits 500
    # against credits 400); the start now follows the end date's year and
    # the prior figures stop at the end date
    tb = client.get("/api/reports/trial-balance?end_date=2025-12-16").json()
    assert tb["start_date"] == "2025-01-01"
    rows = _by_number(tb)
    assert rows["1000"]["total_debit"] == 500.00
    assert rows["4000"]["total_credit"] == 500.00
    assert "6000" not in rows  # the 12-20 expense is after the end date
    assert all(i["account_id"] for i in tb["items"])
    assert tb["total_debit"] == tb["total_credit"] == 500.00
    assert tb["difference"] == 0


def test_a_start_after_the_end_is_refused(client, books):
    r = client.get(
        "/api/reports/trial-balance?start_date=2026-01-01&end_date=2025-12-16"
    )
    assert r.status_code == 400
    assert r.json()["detail"] == "The start date is after the end date."
    for path in ("trial-balance/pdf", "trial-balance/csv"):
        r = client.get(f"/api/reports/{path}?start_date=2026-01-01&end_date=2025-12-16")
        assert r.status_code == 400, path


def test_the_default_start_is_the_end_dates_fiscal_year(client, books):
    r = client.put("/api/settings", json={"fiscal_year_start_month": "7"})
    assert r.status_code == 200, r.text
    tb = client.get("/api/reports/trial-balance?end_date=2026-03-31").json()
    assert tb["start_date"] == "2025-07-01"
    rows = _by_number(tb)
    # both 2025 entries fall inside FY2026, so no prior-periods row
    assert rows["4000"]["total_credit"] == 1700.00  # 500 + 1200
    assert rows["6000"]["total_debit"] == 445.50  # 100 + 345.50
    assert all(i["account_id"] for i in tb["items"])
    assert tb["total_debit"] == tb["total_credit"]
    # the fiscal year before: the 2025 entries alone, nothing earlier
    tb = client.get("/api/reports/trial-balance?end_date=2025-06-30").json()
    assert tb["start_date"] == "2024-07-01"
    assert tb["items"] == [] and tb["total_debit"] == tb["total_credit"] == 0


def test_an_expense_entered_and_taken_back_shows_its_net_in_one_column(client, books):
    """An income or expense account has one figure, like any other. It showed
    the period's whole debits and whole credits, so a fee voided and entered
    again was counted in both columns and both totals (the 2.33.3 gate)."""
    before = client.get(f"/api/reports/trial-balance?{PERIOD}").json()
    # a 15.00 fee, taken back, then entered as 7.50
    _je(client, books, "2026-04-01", "6000", "1000", "15.00")
    _je(client, books, "2026-04-01", "1000", "6000", "15.00")
    _je(client, books, "2026-04-01", "6000", "1000", "7.50")
    tb = client.get(f"/api/reports/trial-balance?{PERIOD}").json()
    rows = _by_number(tb)
    assert rows["6000"]["total_debit"] == 353.00  # 345.50 + 7.50
    assert rows["6000"]["total_credit"] == 0
    assert rows["6000"]["net_balance"] == 353.00
    assert rows["1000"]["total_debit"] == 1247.00  # 1254.50 - 7.50
    # the totals count the fee once: 7.50 moved from the bank to the expense
    assert tb["total_debit"] == before["total_debit"] == 1600.00
    assert tb["total_credit"] == before["total_credit"] == 1600.00
    assert tb["difference"] == 0
    # every row has a figure in one column only
    for item in tb["items"]:
        assert not (item["total_debit"] and item["total_credit"]), item


def test_an_income_account_with_more_taken_back_than_earned_sits_in_debit(
    client, seed_accounts
):
    _je(client, seed_accounts, "2026-02-01", "1000", "4000", "100.00")
    _je(client, seed_accounts, "2026-02-02", "4000", "1000", "130.00")
    tb = client.get(f"/api/reports/trial-balance?{PERIOD}").json()
    rows = _by_number(tb)
    assert (rows["4000"]["total_debit"], rows["4000"]["total_credit"]) == (30.00, 0)
    assert (rows["1000"]["total_debit"], rows["1000"]["total_credit"]) == (0, 30.00)
    assert tb["total_debit"] == tb["total_credit"] == 30.00


def test_hide_zero_leaves_out_an_expense_whose_entries_offset(client, books):
    _je(client, books, "2026-04-01", "6100", "1000", "15.00")
    _je(client, books, "2026-04-02", "1000", "6100", "15.00")
    shown = client.get(f"/api/reports/trial-balance?{PERIOD}").json()
    assert (
        _by_number(shown)["6100"]["total_debit"],
        _by_number(shown)["6100"]["total_credit"],
    ) == (0, 0)
    hidden = client.get(f"/api/reports/trial-balance?{PERIOD}&hide_zero=true").json()
    assert "6100" not in _by_number(hidden)
    assert hidden["total_debit"] == shown["total_debit"] == hidden["total_credit"]
