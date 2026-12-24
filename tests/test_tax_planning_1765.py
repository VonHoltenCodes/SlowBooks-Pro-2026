"""Issue #1765: projections, scenario timing, eligibility and read-only API."""

from copy import deepcopy
from decimal import Decimal as D

import pytest
from pydantic import ValidationError

from app.schemas.tax_planning import TaxPlan
from app.services.tax_planning import calculate, ordinary_tax, PlanningError

PREFIX = "/api/tax/planning"


def payload():
    return {
        "filing_status": "single",
        "business": "farm",
        "accounting_method": "cash",
        "opening_cash": 10000,
        "years": [
            dict(
                year=2026,
                gross_receipts=200000,
                deductible_expenses=80000,
                cash_before_tax=120000,
            ),
            dict(
                year=2027,
                gross_receipts=120000,
                deductible_expenses=80000,
                cash_before_tax=40000,
            ),
        ],
    }


def change(kind, amount, year=2026, confirmed=True):
    return dict(
        kind=kind, amount=amount, from_year=year, eligibility_confirmed=confirmed
    )


def scenario(data, *changes, overrides=None, name="Alternative"):
    data.setdefault("scenarios", []).append(
        dict(name=name, changes=changes, overrides=overrides or [])
    )
    return data


def run(data):
    return calculate(TaxPlan.model_validate(data))["scenarios"]


@pytest.mark.parametrize(
    "year,status,limit,tax",
    [
        (2026, "single", 50400, "5800"),
        (2026, "joint", 100800, "11600"),
        (2026, "head", 67450, "7740"),
        (2026, "separate", 384350, "103291.75"),
        (2027, "single", 52025, "5987"),
        (2027, "joint", 104050, "11974"),
        (2027, "head", 69650, "7993"),
        (2027, "separate", 396825, "106645.25"),
    ],
)
def test_brackets(year, status, limit, tax):
    actual, rate, room = ordinary_tax(D(limit), year, status)
    assert actual == D(tax)
    assert ordinary_tax(D(limit + 1), year, status)[0] - actual == rate
    assert room is None or room > 0
    assert ordinary_tax(D(-100), year, status)[0] == 0


def test_two_independent_timing_scenarios_and_cash_conservation():
    data = payload()
    scenario(data, change("commodity", 40000), name="Defer grain")
    scenario(data, change("expense", 20000, 2027), name="Pay early")
    before = deepcopy(data)
    base, grain, expense = run(data)
    assert data == before
    assert grain["timing"]["income_carried_forward"] == 40000
    assert grain["years"][0]["gross_receipts"] == 160000
    assert grain["years"][1]["gross_receipts"] == 160000
    assert grain["years"][0]["cash_before_tax"] == 80000
    assert grain["years"][1]["cash_before_tax"] == 80000
    assert grain["total_federal_tax"] < base["total_federal_tax"]
    assert grain["cash_difference_vs_baseline"] == grain["tax_savings_vs_baseline"]
    assert expense["years"][0]["gross_receipts"] == 200000
    assert expense["years"][0]["deductible_expenses"] == 100000
    assert expense["timing"]["expenses_accelerated"] == 20000
    assert expense["years"][1]["deductible_expenses"] == 60000


@pytest.mark.parametrize("kind", ["crop_insurance", "weather_livestock"])
def test_election_changes_tax_year_not_cash_year(kind):
    base, other = run(scenario(payload(), change(kind, 25000)))
    assert other["years"][0]["gross_receipts"] == 175000
    assert other["years"][1]["gross_receipts"] == 145000
    assert other["timing"]["income_carried_forward"] == 25000
    assert [x["cash_before_tax"] for x in other["years"]] == [
        x["cash_before_tax"] for x in base["years"]
    ]


def test_prepaid_supplies_applies_aggregate_cap_and_cash_timing():
    base, alt = run(
        scenario(
            payload(),
            change("prepaid_supplies", 30000, 2027),
            change("prepaid_supplies", 20000, 2027),
        )
    )
    y1, y2 = alt["years"]
    assert y1["prepaid_supplies_deduction"] == 40000
    assert y2["prepaid_supplies_deduction"] == 10000
    assert alt["timing"]["expenses_accelerated"] == 40000
    assert alt["timing"]["prepaid_expenses_deducted_next_year"] == 10000
    assert y1["cash_before_tax"] == 70000
    assert y2["cash_before_tax"] == 90000
    assert y1["deductible_expenses"] + y2["deductible_expenses"] == 160000
    assert any("50%" in w for w in y1["warnings"])


@pytest.mark.parametrize(
    "kind",
    [
        "income",
        "expense",
        "commodity",
        "crop_insurance",
        "weather_livestock",
        "prepaid_supplies",
    ],
)
def test_unconfirmed_timing_rejected(kind):
    with pytest.raises(PlanningError, match="confirmation"):
        run(scenario(payload(), change(kind, 1000, confirmed=False)))


def test_eligibility_and_gross_source_limits():
    data = payload()
    data["business"] = "sole_proprietor"
    with pytest.raises(PlanningError, match="only for farm"):
        run(scenario(data, change("commodity", 1000)))
    data = payload()
    data["accounting_method"] = "accrual"
    with pytest.raises(PlanningError, match="cash method"):
        run(scenario(data, change("income", 1000)))
    with pytest.raises(PlanningError, match="exceed"):
        run(
            scenario(payload(), change("income", 210000), change("income", 20000, 2027))
        )
    with pytest.raises(PlanningError, match="next year"):
        run(scenario(payload(), change("crop_insurance", 1000, 2027)))


def test_section179_and_bonus_no_double_deduction_and_carryover():
    data = payload()
    data["years"][0]["assets"] = {
        "basis": 100000,
        "section179_election": 60000,
        "section179_income_limit": 20000,
        "bonus": True,
        "eligibility_confirmed": True,
    }
    data["years"][1]["assets"] = {"section179_income_limit": 40000}
    y1, y2 = run(data)[0]["years"]
    assert y1["section179"] == 20000
    assert y1["section179_carryforward"] == 40000
    assert y1["bonus_depreciation"] == 40000
    assert y1["cash_before_tax"] == 20000
    assert y2["section179"] == 40000
    assert y2["section179_carryforward"] == 0
    assert y1["section179"] + y2["section179"] + y1["bonus_depreciation"] == 100000


def test_section179_phaseout_and_override():
    data = payload()
    data["years"][0]["assets"] = {
        "basis": 100000,
        "section179_election": 100000,
        "other_section179_property": 6600000,
        "section179_income_limit": 100000,
        "eligibility_confirmed": True,
    }
    original, alt = run(
        scenario(
            data,
            overrides=[
                {
                    "year": 2026,
                    "assets": {
                        "basis": 100000,
                        "bonus": True,
                        "eligibility_confirmed": True,
                    },
                }
            ],
        )
    )
    assert original["years"][0]["section179"] == 0
    assert alt["years"][0]["bonus_depreciation"] == 100000
    assert alt["years"][0]["cash_before_tax"] == original["years"][0]["cash_before_tax"]


def test_se_and_qbi_limits():
    data = payload()
    data["years"][0].update(
        own_wages=184500, gross_receipts=100000, deductible_expenses=0
    )
    y = run(data)[0]["years"][0]
    assert y["self_employment_tax"] == D("2678.15")
    assert y["additional_medicare_tax"] == D("691.65")
    assert y["incomplete"] and y["qbi_deduction"] == 0
    data["years"][0]["reviewed_qbi_deduction"] = 10000
    y = run(data)[0]["years"][0]
    assert not y["incomplete"] and y["qbi_deduction"] == 10000


def test_qbi_and_se_loss_carryforward():
    data = payload()
    data["years"][0].update(gross_receipts=70000, deductible_expenses=80000)
    y1, y2 = run(data)[0]["years"]
    assert y1["self_employment_tax"] == y1["qbi_deduction"] == 0
    assert y1["qbi_loss_carryforward"] == 10000
    assert y2["qbi_loss_carryforward"] == 0
    assert y2["qbi_deduction"] <= D("6000")


def test_schedule_j_base_rates_and_second_year_rollover():
    data = payload()
    data["prior_years"] = [
        dict(year=y, filing_status="single", taxable_income=0)
        for y in (2023, 2024, 2025)
    ]
    data["years"][0].update(schedule_j_election=30000, schedule_j_confirmed=True)
    data["years"][1].update(schedule_j_election=12000, schedule_j_confirmed=True)
    y1, y2 = run(data)[0]["years"]
    assert y1["schedule_j_income_tax"] == (
        ordinary_tax(y1["taxable_income"] - 30000, 2026, "single")[0] + 3000
    ).quantize(D(".01"))
    expected = ordinary_tax(y2["taxable_income"] - 12000, 2027, "single")[0]
    for year in (2024, 2025):
        expected += (
            ordinary_tax(D(14000), year, "single")[0]
            - ordinary_tax(D(10000), year, "single")[0]
        )
    base = y1["taxable_income"] - 30000
    expected += (
        ordinary_tax(base + 4000, 2026, "single")[0]
        - ordinary_tax(base, 2026, "single")[0]
    )
    assert y2["schedule_j_income_tax"] == expected.quantize(D(".01"))
    assert y1["schedule_j_tax_savings"] > 0


def test_invalid_schedule_j_and_years():
    data = payload()
    data["years"][0].update(schedule_j_election=1000, schedule_j_confirmed=True)
    with pytest.raises(PlanningError, match="three adjusted base years"):
        run(data)
    data = payload()
    data["years"][1]["year"] = 2028
    with pytest.raises(ValidationError):
        run(data)
    data = payload()
    data["years"][0]["gross_receipts"] = "NaN"
    with pytest.raises(ValidationError):
        run(data)


def test_api_and_report_are_read_only(client, db_session, seed_accounts):
    from app.models.transactions import Transaction, TransactionLine

    before = (
        db_session.query(Transaction).count(),
        db_session.query(TransactionLine).count(),
    )
    data = scenario(payload(), change("expense", 1000), name="=2+2")
    response = client.post(PREFIX + "/calculate", json=data)
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    assert D(str(result["scenarios"][1]["timing"]["expenses_carried_forward"])) == 1000
    csv = client.post(PREFIX + "/report", json=data)
    assert csv.status_code == 200, csv.text
    assert "CPA review" in csv.text
    assert "'=2+2" in csv.text
    assert "US-federal-2027.2" in csv.text
    assert "irs.gov" in csv.text
    assert (
        db_session.query(Transaction).count(),
        db_session.query(TransactionLine).count(),
    ) == before
    rules = client.get(PREFIX + "/rules")
    assert rules.status_code == 200
    assert rules.json()["years"]["2026"]["ss_base"] == 184500
    invalid = client.post(
        PREFIX + "/calculate",
        json=scenario(payload(), change("income", 1000, confirmed=False)),
    )
    assert invalid.status_code == 422


def test_book_baseline_agrees_to_profit_loss(client, seed_accounts):
    for basis in ("cash", "accrual"):
        res = client.get(PREFIX + f"/book-baseline?year=2026&basis={basis}")
        pl = client.get(
            f"/api/reports/profit-loss?start_date=2026-01-01&end_date=2026-12-31&basis={basis}"
        )
        assert res.status_code == 200, res.text
        assert res.json()["gross_receipts"] == pl.json()["total_income"]
        assert res.json()["book_net_income"] == pl.json()["net_income"]


def test_exact_post_read_permissions():
    from app.main import _role_allows
    from app.services.accountants_copy import copy_gate

    for path in (PREFIX + "/calculate", PREFIX + "/report"):
        assert _role_allows("readonly", "POST", path)
        assert _role_allows("accountant", "POST", path)
        assert copy_gate("POST", path)
    assert not _role_allows("readonly", "POST", PREFIX + "/calculate/mutate")
    assert not copy_gate("POST", PREFIX + "/report/mutate")


def test_qbi_wage_property_limit_and_phasein():
    # High-income business with no SE tax (owner allocated S-corp income).
    data = payload()
    data["business"] = "pass_through"
    data["years"][0].update(
        gross_receipts=350000,
        deductible_expenses=0,
        qbi_w2_wages=20000,
        qbi_ubia=800000,
    )
    y = run(data)[0]["years"][0]
    # Full wage/property limit = max(10k, 5k+20k) = 25k.
    assert y["qbi_deduction"] == 25000
    assert not y["incomplete"]
    data["years"][0].update(
        gross_receipts=255350
    )  # taxable before QBI 239250, half phase-in
    y = run(data)[0]["years"][0]
    assert y["qbi_deduction"] == D("38035")
    data["qbi_sstb"] = True
    data["years"][0].update(gross_receipts=350000)
    assert run(data)[0]["years"][0]["qbi_deduction"] == 0


def test_cpa_qbi_must_be_recomputed_for_alt():
    data = payload()
    data["cooperative_patron"] = True
    data["years"][0]["reviewed_qbi_deduction"] = 10000
    data["years"][1]["reviewed_qbi_deduction"] = 5000
    base, alt = run(scenario(data, change("income", 1000)))
    assert not base["incomplete"]
    assert alt["incomplete"]
    assert alt["tax_savings_vs_baseline"] is None


def test_frontend_renders_real_results_and_escapes_scenario_names(client):
    import json
    import shutil
    import subprocess
    from pathlib import Path

    if not shutil.which("node"):
        pytest.skip("node not installed")
    data = scenario(
        payload(), change("commodity", 40000), name="<script>unsafe</script>"
    )
    scenario(data, change("expense", 10000), name="Delay expense")
    result = client.post(PREFIX + "/calculate", json=data).json()
    rules = client.get(PREFIX + "/rules").json()
    root = Path(__file__).resolve().parents[1]
    script = """
const fs=require('fs'), vm=require('vm');
const input=JSON.parse(fs.readFileSync(0,'utf8'));
const ctx={API:{get:async()=>input.rules},formatCurrency:n=>new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'}).format(n),escapeHtml:s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/tax_planning.js','utf8')+'\\nglobalThis.planner=TaxPlanningPage;',ctx);
(async()=>console.log(JSON.stringify({form:await ctx.planner.render(),result:ctx.planner.results(input.result)})))();
"""
    process = subprocess.run(
        ["node", "-e", script],
        cwd=root,
        input=json.dumps({"rules": rules, "result": result}),
        text=True,
        capture_output=True,
        timeout=20,
    )
    assert process.returncode == 0, process.stderr
    html = json.loads(process.stdout)
    assert "data-readonly-ok" in html["form"]
    assert "Federal tax by year" in html["result"]
    assert "Timing into 2027" in html["result"]
    assert "$40,000.00" in html["result"]
    assert "$10,000.00" in html["result"]
    assert "<script>unsafe</script>" not in html["result"]
    assert "&lt;script&gt;unsafe&lt;/script&gt;" in html["result"]

    # Verify the rendered chart values and each bar's shared-scale width,
    # independently of the JavaScript plotting function. The expected
    # dollars come from the hand-derived reference case below.
    import re

    tax, timing = html["result"].split("Timing into 2027", 1)
    timing = timing.split("Two-year totals and carryforwards", 1)[0]
    groups = [
        (
            tax,
            [
                28461.78,
                7370.93,
                35832.71,
                16647.46,
                16591.46,
                33238.92,
                31510.40,
                5141.32,
                36651.72,
            ],
        ),
        (timing, [0, 0, 0, 0, 40000, 0, 0, 0, 0, 10000, 0, 0]),
    ]
    for markup, expected in groups:
        labels = re.findall(r'class="tp-value">([^<]+)', markup)
        widths = re.findall(r'class="tp-bar" style="width:([\d.]+)%', markup)
        assert labels == [f"${value:,.2f}" for value in expected]
        assert list(map(float, widths)) == pytest.approx(
            [100 * value / max(expected) for value in expected]
        )


def test_independent_farm_reference_calculations():
    """Hand-derived from IRS 2026/27 rate schedules, SE and 199A rules.

    No calls to calculator helpers for expected values. The 2026 baseline
    has $120k net farm profit, $16,955.46 SE tax, $16,100 standard
    deduction and 20% of $95,422.27 taxable income before QBI.
    """
    data = scenario(payload(), change("commodity", 40000), name="Defer grain")
    scenario(data, change("expense", 10000), name="Delay expense")
    scenario(data, change("crop_insurance", 40000), name="Defer claim")
    base, grain, expense, claim = run(data)
    expected = [
        (base, ("28461.78", "7370.93"), "35832.71"),
        (grain, ("16647.46", "16591.46"), "33238.92"),
        (expense, ("31510.40", "5141.32"), "36651.72"),
        (claim, ("16647.46", "16591.46"), "33238.92"),
    ]
    for result, annual, total in expected:
        assert [y["federal_tax"] for y in result["years"]] == list(map(D, annual))
        assert result["total_federal_tax"] == D(total)
        assert not result["incomplete"]
    assert grain["tax_savings_vs_baseline"] == D("2593.79")
    assert expense["tax_savings_vs_baseline"] == D("-819.01")
    assert base["years"][0]["qbi_deduction"] == D("19084.45")
    assert base["years"][0]["taxable_income"] == D("76337.82")
    assert grain["years"][0]["cash_before_tax"] == 80000
    assert claim["years"][0]["cash_before_tax"] == 120000


def test_2027_social_security_published_wage_base():
    # SSA's 2027 COLA fact sheet: $192,300 maximum taxable earnings.
    # $250,000 net farm profit -> $230,875 SE earnings; SS capped at
    # $192,300 * 12.4%, plus $230,875 * 2.9% Medicare.
    data = payload()
    data["years"][1].update(gross_receipts=250000, deductible_expenses=0)
    y = run(data)[0]["years"][1]
    assert y["self_employment_tax"] == D("30540.58")
    assert y["additional_medicare_tax"] == D("277.88")
    # Covered wages already consume $192,000 of the 2027 limit.
    data["years"][1].update(own_wages=192000)
    y = run(data)[0]["years"][1]
    assert y["self_employment_tax"] == D("6732.58")


def test_zero_qbi_needs_no_wage_or_property_inputs():
    data = payload()
    data["years"][0].update(gross_receipts=80000, own_wages=350000)
    year = run(data)[0]["years"][0]
    assert year["qbi_deduction"] == 0
    assert not year["incomplete"]


def test_schedule_j_changed_election_requires_own_confirmation():
    data = payload()
    data["prior_years"] = [
        dict(year=y, filing_status="single", taxable_income=0)
        for y in (2023, 2024, 2025)
    ]
    data["years"][0].update(schedule_j_election=30000, schedule_j_confirmed=True)
    data["years"][1].update(schedule_j_election=12000, schedule_j_confirmed=True)
    y1, y2 = run(data)[0]["years"]
    assert y1["schedule_j_income_tax"] == D("8312.54")
    assert y2["schedule_j_income_tax"] == D("1815.43")
    scenario(data, overrides=[dict(year=2026, schedule_j_election=31000)])
    with pytest.raises(PlanningError, match="confirmation"):
        run(data)
    data["scenarios"][0]["overrides"][0]["schedule_j_confirmed"] = True
    assert run(data)[1]["years"][0]["schedule_j_elected_income"] == 31000
