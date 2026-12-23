"""The 941 figures name the employer the form is for (#1753), as the PDF
does: whoever fills in the form from the JSON had to type the company's name,
address and EIN in again."""

import pytest

from app.services.payroll_documents import employer_block
from app.services.tax_forms.form_941 import compute_941

URL = "/api/tax-forms/941?year=2026&quarter=1"
MAPLE = {
    "company_name": "Maple Street Rentals Inc",
    "company_address1": "12 Maple St",
    "company_city": "Springfield",
    "company_state": "ID",
    "company_zip": "83800",
    "company_tax_id": "00-0000000",
}


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


def test_the_941_figures_carry_the_company(client):
    assert client.put("/api/settings", json=MAPLE).status_code == 200
    r = client.get(URL)
    assert r.status_code == 200, r.text
    assert r.json()["company"] == {
        "name": "Maple Street Rentals Inc",
        "address": "12 Maple St",
        "city": "Springfield",
        "state": "ID",
        "zip": "83800",
        "ein": "00-0000000",
    }


def test_it_is_the_company_the_pdf_prints(client, db_session):
    client.put("/api/settings", json=MAPLE)
    printed = employer_block(db_session)
    company = client.get(URL).json()["company"]
    assert company == {field: printed[field] for field in company}


def test_a_company_with_no_ein_has_a_blank_one(client):
    client.put("/api/settings", json={**MAPLE, "company_tax_id": ""})
    assert client.get(URL).json()["company"]["ein"] == ""


def test_the_figures_stay_figures_only(client, db_session):
    """compute_941's figures are hashed beside the employer block; a company
    inside them would change every 941's hash."""
    figures = compute_941(db_session, 2026, 1)
    assert "company" not in figures
    assert set(client.get(URL).json()) == {*figures, "company"}
