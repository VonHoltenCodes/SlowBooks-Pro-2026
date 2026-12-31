"""#1960: the pay run's Hours box took whole and half hours only, so hours
from a time clock (86.75, 88.33) were refused by the browser. The box now
takes any figure (the browser's own limit is gone), and the server
figures the pay from them as it always could."""

import re
from pathlib import Path

JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "payroll.js"


def test_the_hours_box_takes_hundredths():
    """step="any", as the app's amount boxes have it (#1442): the browser
    stops no figure, and the server figures the pay from what it is given."""
    box = re.search(
        r'<input type="number" step="([^"]+)" class="pr-hours"', JS.read_text()
    )
    assert box and box.group(1) == "any"


def test_a_pay_run_figures_hundredths_of_an_hour(client, seed_accounts):
    r = client.post(
        "/api/employees",
        json={
            "first_name": "Ines",
            "last_name": "Moreno",
            "pay_type": "hourly",
            "pay_rate": 20,
            "pay_frequency": "semi_monthly",
            "filing_status": "single",
        },
    )
    assert r.status_code == 201, r.text
    r = client.post(
        "/api/payroll",
        json={
            "period_start": "2026-03-01",
            "period_end": "2026-03-15",
            "pay_date": "2026-03-20",
            "stubs": [{"employee_id": r.json()["id"], "hours": 86.75}],
        },
    )
    assert r.status_code == 201, r.text
    stub = r.json()["stubs"][0]
    assert float(stub["hours"]) == 86.75
    assert float(stub["gross_pay"]) == 1735.00
