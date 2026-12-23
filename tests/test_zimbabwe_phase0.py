"""Zimbabwe localisation, Phase 0 (audit 2026-12-23):

- Zimbabwe benefit codes ship in the standard seed (NSSA/POBS configured
  with the USD 700/month ceiling encoded as a per-period cap + employer
  match; pension/medical/NEC/ZIMDEF/SDF/APWCS as editable templates).
- reduces_paye is a real fourth wage base in the benefits engine.
- Editing a foreign invoice's currency/rate rebuilds the home-currency
  journal (previously the GL kept the stale booked amounts).
- AR/AP agings convert foreign balances at booked rates and report in
  home currency instead of summing mixed currencies raw.
"""

from datetime import date
from decimal import Decimal

from app.models.accounts import Account
from app.models.benefits import BenefitCode
from app.models.payroll import Employee
from app.models.transactions import Transaction, TransactionLine
from app.services.benefits_engine import compute, seed_standard_codes


def _employee(client):
    r = client.post(
        "/api/employees",
        json={
            "first_name": "Tendai",
            "last_name": "Moyo",
            "pay_type": "hourly",
            "pay_rate": 50,
            "pay_frequency": "monthly",
            "filing_status": "single",
            "work_state": "WA",
        },
    )
    assert r.status_code in (200, 201), r.text
    return r.json()


def _eur_invoice(client, seed_customer):
    resp = client.post(
        "/api/invoices",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-07-01",
            "currency": "EUR",
            "exchange_rate": "1.10",
            "lines": [{"description": "consulting", "quantity": 1, "rate": 100}],
        },
    )
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


# --- Zimbabwe seed codes ----------------------------------------------------


def test_zimbabwe_codes_seeded_with_nssa_configuration(client, db_session, seed_accounts):
    seed_standard_codes(db_session)
    db_session.commit()

    nssa = db_session.query(BenefitCode).filter_by(code="NSSA").one()
    assert nssa.reduces_paye is True
    assert nssa.reduces_federal is False and nssa.reduces_fica is False
    assert nssa.employer_calc_method == "match_percent"
    rate = nssa.rates[0]
    assert rate.employee_rate == Decimal("4.5")
    assert rate.per_period_cap == Decimal("31.50")  # 4.5% x USD 700 ceiling
    assert rate.employer_rate == Decimal("100")  # 100% of capped employee amt

    for code in ("PENSION", "MEDICAL", "NEC_DUES", "ZIMDEF", "SDF", "APWCS"):
        db_session.query(BenefitCode).filter_by(code=code).one()


def test_nssa_compute_caps_at_ceiling_and_reduces_paye_base(
    client, db_session, seed_accounts
):
    from app.services.benefits_engine import compute as engine_compute

    seed_standard_codes(db_session)
    db_session.commit()
    nssa = db_session.query(BenefitCode).filter_by(code="NSSA").one()
    emp = _employee(client)
    r = client.post(
        "/api/benefits/enrollments",
        json={"employee_id": emp["id"], "benefit_code_id": nssa.id},
    )
    assert r.status_code in (200, 201), r.text
    db_session.expire_all()
    employee = db_session.query(Employee).filter_by(id=emp["id"]).one()

    # $1,500/month: capped at the $700 ceiling -> $31.50 per side.
    result = engine_compute(
        db_session,
        employee,
        Decimal("1500"),
        Decimal("0"),
        date(2026, 1, 1),
        date(2026, 1, 31),
        2026,
    )
    line = next(ln for ln in result.lines if ln.code.code == "NSSA")
    assert line.employee_amount == Decimal("31.50")
    assert line.employer_amount == Decimal("31.50")
    assert result.paye_base == Decimal("1468.50")
    assert result.federal_base == Decimal("1500.00")  # PAYE flag != US bases

    # $500/month: below the ceiling -> straight 4.5% per side.
    result = engine_compute(
        db_session,
        employee,
        Decimal("500"),
        Decimal("0"),
        date(2026, 2, 1),
        date(2026, 2, 28),
        2026,
    )
    line = next(ln for ln in result.lines if ln.code.code == "NSSA")
    assert line.employee_amount == Decimal("22.50")
    assert line.employer_amount == Decimal("22.50")
    assert result.paye_base == Decimal("477.50")


def test_zimdef_and_sdf_are_employer_only(client, db_session, seed_accounts):
    seed_standard_codes(db_session)
    db_session.commit()
    for code, expected_er in (("ZIMDEF", Decimal("1")), ("SDF", Decimal("0.5"))):
        bc = db_session.query(BenefitCode).filter_by(code=code).one()
        assert bc.kind == "benefit"
        assert bc.rates[0].employer_rate == expected_er
        assert bc.rates[0].employee_rate == Decimal("0")


# --- Invoice edit FX rebuild -------------------------------------------------


def test_invoice_rate_edit_rebuilds_home_journal(
    client, db_session, seed_accounts, seed_customer
):
    inv = _eur_invoice(client, seed_customer)
    resp = client.put(f"/api/invoices/{inv['id']}", json={"exchange_rate": "1.20"})
    assert resp.status_code == 200, resp.text
    assert Decimal(str(resp.json()["total"])) == Decimal("100.00")  # doc ccy

    txn = (
        db_session.query(Transaction)
        .filter(Transaction.source_type == "invoice", Transaction.source_id == inv["id"])
        .one()
    )
    lines = db_session.query(TransactionLine).filter_by(transaction_id=txn.id).all()
    # GL rebooked at the new rate: 100 EUR x 1.20 = 120.00 home (was 110.00).
    assert sum(ln.debit or 0 for ln in lines) == Decimal("120.00")
    assert sum(ln.credit or 0 for ln in lines) == Decimal("120.00")


# --- Aging conversion --------------------------------------------------------


def test_ar_aging_converts_foreign_balances(
    client, db_session, seed_accounts, seed_customer
):
    _eur_invoice(client, seed_customer)
    resp = client.get("/api/reports/ar-aging", params={"as_of_date": "2026-07-01"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["currency"] == "USD"  # home currency
    item = next(i for i in body["items"] if i["customer_id"] == seed_customer.id)
    assert item["total"] == 110.0  # 100 EUR x booked 1.10, not raw 100


def test_ap_aging_converts_foreign_balances(client, db_session, seed_accounts):
    from app.models.contacts import Vendor

    vendor = Vendor(name="Euro Supplier", is_active=True)
    db_session.add(vendor)
    db_session.commit()
    expense = (
        db_session.query(Account).filter(Account.name == "Office Supplies").first()
    ) or db_session.query(Account).first()
    resp = client.post(
        "/api/bills",
        json={
            "vendor_id": vendor.id,
            "bill_number": "EUR-AGE-1",
            "date": "2026-07-01",
            "currency": "EUR",
            "exchange_rate": "1.10",
            "lines": [
                {
                    "account_id": expense.id,
                    "description": "supplies",
                    "quantity": 1,
                    "rate": 200,
                }
            ],
        },
    )
    assert resp.status_code in (200, 201), resp.text

    resp = client.get("/api/reports/ap-aging", params={"as_of_date": "2026-07-01"})
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["currency"] == "USD"
    item = next(i for i in body["items"] if i["vendor_id"] == vendor.id)
    assert item["total"] == 220.0  # 200 EUR x booked 1.10, not raw 200
