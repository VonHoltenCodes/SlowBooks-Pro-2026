"""An employee with no local tax jurisdictions prints as before #1691.

The three pages below (a pay stub with the flat local tax rate, the same
employee's W-2, and the W-3) were rendered by the 2.33.1 code, before any of
#1691 was written, and saved under tests/fixtures/local_tax_1691. The HTML
must stay the same byte for byte: nothing on an ordinary printed page moves
because the company could set up local taxes. (The W-2's and W-3's content
hashes, which their footers print, are pinned the same way.)"""

import json
from pathlib import Path

import pytest

from app.services import paystub_pdf
from app.services.document_audit import form_content_hash
from app.services.tax_forms import w2_w3

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "local_tax_1691"
COMPANY = {
    "name": "Test Trades LLC",
    "address": "1 Test Way",
    "city": "Testville",
    "state": "PA",
    "zip": "17000",
    "ein": "00-0000000",
}


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


def ordinary_pages(client, db_session, monkeypatch) -> dict:
    """The stub (second of the year, so its year to date has two), the W-2,
    the W-3 and the two forms' hashes, for a Pennsylvania employee on the
    flat local rate."""
    emp = _ok(
        client.post(
            "/api/employees",
            json={
                "first_name": "Avery",
                "last_name": "Sample",
                "pay_type": "hourly",
                "pay_rate": 25,
                "pay_frequency": "biweekly",
                "work_state": "PA",
                "local_tax_rate": 1.5,
                "ssn_last_four": "0000",
                "address1": "2 Test Way",
                "city": "Testville",
                "state": "PA",
                "zip": "17000",
            },
        )
    )
    stub = None
    for start, end, pay in (
        ("2026-06-01", "2026-06-14", "2026-06-19"),
        ("2026-06-15", "2026-06-28", "2026-07-03"),
    ):
        run = _ok(
            client.post(
                "/api/payroll",
                json={
                    "period_start": start,
                    "period_end": end,
                    "pay_date": pay,
                    "stubs": [
                        {
                            "employee_id": emp["id"],
                            "hours": 80,
                            "pretax_deductions": 50,
                            "posttax_deductions": 10,
                        }
                    ],
                },
            )
        )
        _ok(client.post(f"/api/payroll/{run['id']}/process"))
        stub = (run["id"], run["stubs"][0]["id"])
    seen = {}

    def keep(html, *a, **k):
        seen["html"] = html
        return b"%PDF-"

    monkeypatch.setattr(paystub_pdf, "render_pdf", keep)
    monkeypatch.setattr(w2_w3, "render_pdf", keep)
    r = client.get(f"/api/payroll/{stub[0]}/paystub/{stub[1]}")
    assert r.status_code == 200, r.text
    pages = {"stub.html": seen["html"]}
    pages["w2.html"] = w2_w3.render_w2_html(db_session, 2026, emp["id"], COMPANY)
    w2_w3.generate_w3_pdf(db_session, 2026, COMPANY)
    pages["w3.html"] = seen["html"]
    pages["hashes.json"] = json.dumps(
        {
            "w2": form_content_hash(
                COMPANY, w2_w3.compute_w2(db_session, 2026, emp["id"])
            ),
            "w3": form_content_hash(COMPANY, w2_w3.compute_w3(db_session, 2026)),
        },
        indent=1,
    )
    return pages


@pytest.fixture
def pages(client, seed_accounts, db_session, monkeypatch):
    return ordinary_pages(client, db_session, monkeypatch)


@pytest.mark.parametrize("name", ["stub.html", "w2.html", "w3.html", "hashes.json"])
def test_the_page_is_the_same_as_before(pages, name):
    assert pages[name] == (FIXTURES / name).read_text(encoding="utf-8")
