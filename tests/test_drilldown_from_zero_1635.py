"""An income or expense account's drill-down runs from zero (#1635).

The lines behind one account used the bank register's layout whatever the
account: a balance brought forward, a running balance and a cleared mark.
On an income or expense account the balance brought forward was every year
since the books began, so the running column ended on a lifetime figure.
Now such an account brings nothing forward, its running total ends on the
Profit & Loss figure for the dates, and a balance-sheet account reads as it
did, on the screen's data, the CSV and the PDF's rows.
"""

from tests.test_cash_basis import _account_id, _invoice, _item

Y2026 = "start_date=2026-01-01&end_date=2026-12-31"


def _books(client, customer_id):
    item = _item(client, "Consulting", "4000")
    _invoice(client, customer_id, "2025-06-01", [{"item_id": item["id"], "rate": 500}])
    _invoice(client, customer_id, "2026-03-01", [{"item_id": item["id"], "rate": 200}])
    _invoice(client, customer_id, "2026-09-01", [{"item_id": item["id"], "rate": 100}])
    return _account_id(client, "4000"), _account_id(client, "1100")


def _drill(client, account_id, tail=""):
    r = client.get(
        f"/api/reports/account-transactions{tail}?account_id={account_id}&{Y2026}"
    )
    assert r.status_code == 200, r.text
    return r


def test_an_income_account_brings_nothing_forward_and_ends_on_the_statement(
    client, seed_accounts, seed_customer
):
    income, _ = _books(client, seed_customer.id)
    data = _drill(client, income).json()
    assert data["from_zero"] is True
    assert data["opening_balance"] == 0
    assert [e["running_balance"] for e in data["entries"]] == [200.0, 300.0]
    assert data["period_net"] == 300.0
    pl = client.get(f"/api/reports/profit-loss?{Y2026}").json()
    assert pl["total_income"] == data["entries"][-1]["running_balance"]


def test_a_balance_sheet_account_keeps_its_balance_brought_forward(
    client, seed_accounts, seed_customer
):
    _, receivable = _books(client, seed_customer.id)
    data = _drill(client, receivable).json()
    assert data["from_zero"] is False
    assert data["opening_balance"] == 500.0
    assert data["entries"][-1]["running_balance"] == 800.0


def test_the_csv_follows_the_screen(client, seed_accounts, seed_customer):
    income, receivable = _books(client, seed_customer.id)
    text = _drill(client, income, "/csv").text
    assert "Balance brought forward" not in text
    assert "Cleared" not in text
    header = next(ln for ln in text.splitlines() if ln.startswith("Date,"))
    assert header.split(",")[-1] == "Running total"
    total = next(ln for ln in text.splitlines() if "Period total" in ln)
    assert len(total.split(",")) == len(header.split(","))
    kept = _drill(client, receivable, "/csv").text
    assert "Balance brought forward" in kept
    assert "Running balance,Cleared" in kept


def test_the_pdf_rows_follow_the_screen(client, seed_accounts, seed_customer):
    from app.routes.reports.financial import _account_transactions_section

    income, receivable = _books(client, seed_customer.id)

    def words(data):
        section = _account_transactions_section(data, lambda s: s)
        return [row["cells"][2] for row in section["rows"]]

    assert "Balance brought forward" not in words(_drill(client, income).json())
    assert words(_drill(client, receivable).json())[0] == "Balance brought forward"
