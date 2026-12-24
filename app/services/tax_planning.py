"""Deterministic, read-only US federal tax scenario projections (#1765).

The estimate is deliberately limited to ordinary income. Inputs and output
are independent of the ledger; not a tax return or an election generator.
"""

from dataclasses import asdict
from decimal import Decimal as D, ROUND_HALF_UP

from app.schemas.tax_planning import TaxPlan, Scenario, PlanningYear
from app.services.tax_planning_rules import (
    BRACKETS,
    BRACKET_SOURCES,
    RATES,
    RULES,
    SOURCES,
)

ZERO = D(0)
CENT = D(".01")
YEARS = (2026, 2027)
FARM_ONLY = {"commodity", "prepaid_supplies", "crop_insurance", "weather_livestock"}
TAX_ONLY = {"crop_insurance", "weather_livestock"}
INCOME_KINDS = {"income", "commodity", *TAX_ONLY}
LIMITATIONS = [
    "Planning estimates, not returns or tax advice. Review eligibility and elections with a CPA.",
    "US federal ordinary income only. Excludes state/local tax, credits, AMT, capital gains, "
    "employee payroll tax, NIIT, special deductions and estimated-payment penalties.",
    "No NOL, excess business loss, passive loss, at-risk, basis or other loss limitation calculation. "
    "Losses may be restricted; do not rely on loss-year estimates without review.",
    "Cash estimates assume modeled federal taxes are paid in the same year; "
    "enter starting cash and pre-tax cash movement separately from taxable income.",
    "Schedule F/C amounts are projections, not filed forms. Pass-through inputs must be the "
    "owner's share of income and expenses. C corporation/entity-level returns are not modeled.",
    "Schedule J uses ordinary income and CPA-adjusted prior-year taxable income. "
    "It excludes preferential-rate gains, prior-year special tax computations and AMT.",
    "Asset estimates are for eligible non-vehicle equipment acquired and placed in service "
    "after January 19, 2025. Regular MACRS, recapture, financing and later depreciation are not calculated.",
    "Section 199A estimate assumes one eligible active business, no net capital gain "
    "or REIT/PTP income. For above-threshold income enter qualified business wages and UBIA. Cooperative and other complex cases require CPA-reviewed deductions.",
]

ELIGIBILITY = {
    "income": "Cash method; no actual or constructive receipt before the selected year.",
    "expense": "Cash method; ordinary deductible payment (not a deposit or capital purchase); timing legally permitted.",
    "commodity": "Cash-method farm; bona fide arm's-length deferred-payment contract, no access to proceeds in earlier year.",
    "prepaid_supplies": "Cash-method farm; bona fide supply purchase (not deposit), business purpose and no material income distortion; consumed next year. 50% cap applied; confirm no other prepaid supplies in baseline, exceptions not modeled.",
    "crop_insurance": "Cash-method farm; income from physical damage/yield loss only, received in damage year; normal practice reports over 50% of affected crops in later years; eligible section 451(f) election for all qualifying proceeds.",
    "weather_livestock": "Section 451(g): cash-method farmer with farming as principal business; qualifying disaster declaration, excess normal sales due to weather; only eligible ordinary gain on livestock held for sale. Breeding/dairy/draft livestock section 1033 replacement is outside this model.",
}


class PlanningError(ValueError):
    pass


def money(value):
    return D(value).quantize(CENT, rounding=ROUND_HALF_UP)


def rule_info():
    return {
        "years": {
            year: {
                **asdict(rule),
                "brackets": BRACKETS[year],
                "source": BRACKET_SOURCES[year],
            }
            for year, rule in RULES.items()
        },
        "historical_bracket_sources": BRACKET_SOURCES,
        "sources": SOURCES,
        "eligibility": ELIGIBILITY,
        "limitations": LIMITATIONS,
    }


def ordinary_tax(value, year, status):
    """Progressive tax and rate on the *next* dollar, not a bracket cliff."""
    value = max(ZERO, value)
    lower, tax = ZERO, ZERO
    for upper, rate in zip(BRACKETS[year][status], RATES):
        upper = D(upper)
        tax += max(ZERO, min(value, upper) - lower) * rate
        if value < upper:
            return tax, rate, upper - value
        lower = upper
    return tax + (value - lower) * RATES[-1], RATES[-1], None


def employment_tax(net, year: PlanningYear, status, covered):
    earnings = max(ZERO, net * D(".9235")) if covered else ZERO
    if earnings < 400:
        earnings = ZERO
    ss_wages = year.own_ss_wages if year.own_ss_wages is not None else year.own_wages
    medicare_wages = (
        year.household_medicare_wages
        if year.household_medicare_wages is not None
        else year.own_wages + year.spouse_wages
    )
    ss = min(earnings, max(ZERO, RULES[year.year].ss_base - ss_wages)) * D(".124")
    medicare = earnings * D(".029")
    threshold = {"joint": 250000, "separate": 125000, "single": 200000, "head": 200000}[
        status
    ]
    additional = max(ZERO, earnings + medicare_wages - threshold) * D(".009")
    return money(ss + medicare), money(additional)


def qbi_estimate(taxable, qbi_income, yr, plan, rules, warnings):
    """Single active trade: ordinary 199A limit and wage/UBIA phase-in."""
    if yr.reviewed_qbi_deduction is not None:
        reviewed = yr.reviewed_qbi_deduction
        if reviewed > max(taxable, D(rules.qbi_minimum_deduction)):
            raise PlanningError(
                f"{yr.year}: reviewed QBI deduction exceeds modeled limits."
            )
        warnings.append(
            "QBI uses a user-supplied CPA-reviewed deduction for this scenario."
        )
        return reviewed, False
    if not plan.qbi_eligible:
        return ZERO, False
    if plan.cooperative_patron:
        warnings.append(
            "Cooperative patron QBI not calculated. Supply a CPA-reviewed 8995-A deduction; estimates are incomplete."
        )
        return ZERO, True

    eligible = max(ZERO, qbi_income)
    # No positive QBI means no deduction regardless of wage/property limits.
    if not eligible:
        return ZERO, False
    phase = min(
        D(1),
        max(ZERO, taxable - rules.qbi_threshold[plan.filing_status])
        / (150000 if plan.filing_status == "joint" else 75000),
    )
    if plan.qbi_sstb and phase == 1:
        return ZERO, False
    if phase and (yr.qbi_w2_wages is None or yr.qbi_ubia is None):
        warnings.append(
            "Above-threshold QBI omitted. Provide qualified business W-2 wages and UBIA (zero if none), or a CPA-reviewed deduction."
        )
        return ZERO, True
    applicable = 1 - phase if plan.qbi_sstb else D(1)
    eligible *= applicable
    component = eligible * D(".20")
    if phase:
        wages, ubia = yr.qbi_w2_wages * applicable, yr.qbi_ubia * applicable
        wage_limit = max(wages * D(".50"), wages * D(".25") + ubia * D(".025"))
        component -= max(ZERO, component - wage_limit) * phase
    result = min(component, taxable * D(".20"))
    if eligible >= rules.active_qbi_minimum:
        result = max(result, D(rules.qbi_minimum_deduction))
    return result, False


def depreciation(assets, rules, prior_carry, warnings):
    # A taxpayer must supply the active-business taxable income limit, including
    # the other businesses and wages that count. Bonus is applied only to basis
    # not elected under section 179, not to an income-limited carryover.
    cap = max(
        ZERO,
        rules.section179_limit
        - max(
            ZERO,
            assets.basis + assets.other_section179_property - rules.section179_phaseout,
        ),
    )
    election = min(assets.section179_election, cap)
    if election < assets.section179_election:
        warnings.append(
            "Section 179 election reduced by the annual dollar/phaseout limit."
        )
    available = election + prior_carry
    allowed = min(available, cap, assets.section179_income_limit)
    carry = available - allowed
    if carry:
        warnings.append(
            "Section 179 income/dollar limit leaves a carryforward; confirm with CPA."
        )
    bonus = assets.basis - election if assets.bonus else ZERO
    remaining_basis = assets.basis - election - bonus
    if remaining_basis:
        warnings.append(
            "Remaining equipment basis requires separate MACRS depreciation; not estimated."
        )
    return allowed, bonus, carry, remaining_basis


def _apply_changes(plan, scenario, years):
    """Changes are relative to immutable baseline, never chained to alternatives."""
    received = {y: ZERO for y in YEARS}
    spent = {y: ZERO for y in YEARS}
    cash = {y: ZERO for y in YEARS}
    prepaid = ZERO
    income_forward = expense_forward = income_back = expense_back = ZERO
    for ch in scenario.changes:
        if not ch.eligibility_confirmed:
            raise PlanningError(
                f"{ch.kind}: confirmation required. {ELIGIBILITY[ch.kind]}"
            )
        if plan.accounting_method != "cash":
            raise PlanningError("Timing changes in this model require the cash method.")
        if ch.kind in FARM_ONLY and plan.business != "farm":
            raise PlanningError(f"{ch.kind} is available only for farm projections.")
        src, dest = ch.from_year, sum(YEARS) - ch.from_year
        amt = ch.amount
        if ch.kind in TAX_ONLY | {"commodity"} and src != YEARS[0]:
            raise PlanningError(f"{ch.kind} only defers income into the next year.")
        if ch.kind == "prepaid_supplies":
            if src != YEARS[1]:
                raise PlanningError(
                    "Prepaid supplies move a next-year expense into this year."
                )
            prepaid += amt
            cash[src] += amt
            cash[dest] -= amt
            continue
        if ch.kind in INCOME_KINDS:
            received[src] -= amt
            received[dest] += amt
            if src == YEARS[0]:
                income_forward += amt
            else:
                income_back += amt
            if ch.kind not in TAX_ONLY:
                cash[src] -= amt
                cash[dest] += amt
        else:
            spent[src] -= amt
            spent[dest] += amt
            cash[src] += amt
            cash[dest] -= amt
            if src == YEARS[0]:
                expense_forward += amt
            else:
                expense_back += amt
    # Check gross amounts removed from baseline, even if offset by other moves.
    for y in YEARS:
        moved_income = sum(
            c.amount
            for c in scenario.changes
            if c.from_year == y and c.kind in INCOME_KINDS
        )
        moved_expense = sum(
            c.amount
            for c in scenario.changes
            if c.from_year == y and c.kind not in INCOME_KINDS
        )
        if (
            moved_income > years[y].gross_receipts
            or moved_expense > years[y].deductible_expenses
        ):
            raise PlanningError(
                f"{y}: shifted amounts exceed the baseline receipts or expenses."
            )
    return (
        received,
        spent,
        cash,
        prepaid,
        {
            "income_carried_forward": income_forward,
            "expenses_carried_forward": expense_forward,
            "income_accelerated": income_back,
            "expenses_accelerated": expense_back,
        },
    )


def _projection(plan, scenario):
    years = {year.year: year for year in plan.years}
    received, spent, cash, prepaid, shifts = _apply_changes(plan, scenario, years)
    overrides = {o.year: o for o in scenario.overrides}
    prior = {p.year: (p.filing_status, p.taxable_income) for p in plan.prior_years}
    opening_cash = plan.opening_cash
    carry179 = ZERO
    qbi_loss = plan.qbi_loss_carryforward
    prepaid_deducted = ZERO
    results = []
    for y in YEARS:
        yr = years[y]
        if scenario.name != "Baseline" and yr.reviewed_qbi_deduction is not None:
            yr = yr.model_copy(update={"reviewed_qbi_deduction": None})
        if y in overrides:
            override = overrides[y]
            changes = override.model_dump(exclude_unset=True, exclude={"year"})
            changes = {k: v for k, v in changes.items() if v is not None}
            # Changing an election requires confirmation for that scenario.
            # An omitted confirmation must not inherit approval of a different amount.
            if override.schedule_j_election is not None:
                changes["schedule_j_confirmed"] = override.schedule_j_confirmed
            if override.assets is not None:
                changes["assets"] = override.assets
            yr = yr.model_copy(update=changes)
        rules = RULES[y]
        warnings = []
        income = yr.gross_receipts + received[y]
        expenses = yr.deductible_expenses + spent[y]
        sec179, bonus, carry179, remaining = depreciation(
            yr.assets, rules, carry179, warnings
        )
        if y == YEARS[0]:
            prepaid_deducted = min(
                prepaid, money((expenses + sec179 + bonus) * D(".50"))
            )
            expenses += prepaid_deducted
            shifts["expenses_accelerated"] += prepaid_deducted
            shifts["prepaid_expenses_deducted_next_year"] = prepaid - prepaid_deducted
            if prepaid_deducted < prepaid:
                warnings.append(
                    "Prepaid farm supplies exceed the modeled 50% cap; excess remains deductible next year when consumed. Exceptions and any other prepaid amounts require CPA review."
                )
        else:
            expenses -= prepaid_deducted
        net = income - expenses - sec179 - bonus
        if net < 0:
            warnings.append(
                "Business loss: loss limitations and carrybacks/carryforwards require review."
            )
        covered = plan.business != "pass_through" or plan.pass_through_se
        se, add_medicare = employment_tax(net, yr, plan.filing_status, covered)
        half_se = money(se / 2)
        household = net + yr.other_income + yr.own_wages + yr.spouse_wages
        agi = household - half_se - yr.other_adjustments
        deduction = (
            yr.itemized_deduction
            if yr.itemized_deduction is not None
            else D(rules.standard[plan.filing_status])
        )
        taxable_before_qbi = max(ZERO, agi - deduction)
        qbi_net = net - half_se - yr.other_adjustments
        qbi_after_loss = qbi_net - qbi_loss
        qbi_loss = max(ZERO, -qbi_after_loss) if plan.qbi_eligible else ZERO
        qbi, qbi_incomplete = qbi_estimate(
            taxable_before_qbi, qbi_after_loss, yr, plan, rules, warnings
        )
        incomplete = qbi_incomplete or net < 0 or remaining > 0
        qbi = money(qbi)
        taxable = max(ZERO, taxable_before_qbi - qbi)
        regular, marginal, room = ordinary_tax(taxable, y, plan.filing_status)
        averaged = None
        election = yr.schedule_j_election
        if election:
            if plan.business != "farm" or not yr.schedule_j_confirmed:
                raise PlanningError(
                    "Schedule J requires an eligible farm and confirmation of eligible elected taxable farm income."
                )
            if not all(b in prior for b in range(y - 3, y)):
                raise PlanningError(
                    f"{y}: Schedule J needs all three adjusted base years."
                )
            if election > min(taxable, max(ZERO, qbi_net - qbi)):
                raise PlanningError(
                    f"{y}: Schedule J election exceeds available modeled taxable farm income."
                )
            averaged = ordinary_tax(taxable - election, y, plan.filing_status)[0]
            for b in range(y - 3, y):
                status, old = prior[b]
                new = old + election / 3
                averaged += (
                    ordinary_tax(new, b, status)[0] - ordinary_tax(old, b, status)[0]
                )
                prior[b] = (status, new)
            if averaged > regular:
                warnings.append(
                    "The selected Schedule J election increases this year's estimated regular tax."
                )
        prior[y] = (plan.filing_status, agi - deduction - qbi - election)
        federal = money(
            (averaged if averaged is not None else regular) + se + add_medicare
        )
        before_tax_cash = yr.cash_before_tax + cash[y] - yr.assets.basis
        after_tax_cash = before_tax_cash - federal
        closing_cash = opening_cash + after_tax_cash
        if closing_cash < 0:
            warnings.append(
                "Projected closing cash is negative; review financing and other liquidity needs."
            )
        results.append(
            {
                "year": y,
                "rule_version": rules.version,
                "gross_receipts": income,
                "deductible_expenses": expenses,
                "net_business_income": net,
                "schedule_f_net": net if plan.business == "farm" else None,
                "schedule_f_projection": (
                    {
                        "gross_farm_income": income,
                        "ordinary_farm_expenses": expenses,
                        "equipment_expensing_and_bonus": sec179 + bonus,
                        "total_deductions": expenses + sec179 + bonus,
                        "net_farm_profit_or_loss": net,
                    }
                    if plan.business == "farm"
                    else None
                ),
                "section179": sec179,
                "section179_carryforward": carry179,
                "bonus_depreciation": bonus,
                "remaining_asset_basis": remaining,
                "prepaid_supplies_deduction": (
                    prepaid_deducted if y == YEARS[0] else prepaid - prepaid_deducted
                ),
                "qbi_deduction": qbi,
                "qbi_loss_carryforward": qbi_loss,
                "agi": agi,
                "deduction": deduction,
                "taxable_income": taxable,
                "ordinary_income_tax": money(regular),
                "schedule_j_elected_income": election,
                "schedule_j_income_tax": (
                    money(averaged) if averaged is not None else None
                ),
                "schedule_j_tax_savings": (
                    money(regular - averaged) if averaged is not None else ZERO
                ),
                "self_employment_tax": se,
                "additional_medicare_tax": add_medicare,
                "federal_tax": federal,
                "marginal_bracket_rate": marginal,
                "taxable_income_to_next_bracket": room,
                "effective_tax_rate": (
                    money(federal * 100 / household) / 100 if household > 0 else None
                ),
                "cash_before_tax": before_tax_cash,
                "cash_after_tax": after_tax_cash,
                "opening_cash": opening_cash,
                "closing_cash": closing_cash,
                "warnings": warnings,
                "incomplete": incomplete,
            }
        )
        opening_cash = closing_cash
    shifts["section179_carryforward"] = results[0]["section179_carryforward"]
    shifts["qbi_loss_carryforward"] = results[0]["qbi_loss_carryforward"]
    return {
        "name": scenario.name,
        "years": results,
        "timing": shifts,
        "total_federal_tax": sum(r["federal_tax"] for r in results),
        "closing_cash": opening_cash,
        "incomplete": any(r["incomplete"] for r in results),
    }


def calculate(plan: TaxPlan):
    baseline = _projection(plan, Scenario(name="Baseline"))
    scenarios = [baseline]
    for scenario in plan.scenarios:
        alternative = _projection(plan, scenario)
        alternative["tax_savings_vs_baseline"] = (
            baseline["total_federal_tax"] - alternative["total_federal_tax"]
            if not baseline["incomplete"] and not alternative["incomplete"]
            else None
        )
        alternative["cash_difference_vs_baseline"] = (
            alternative["closing_cash"] - baseline["closing_cash"]
        )
        scenarios.append(alternative)
    return {
        "assumptions": plan.model_dump(mode="json"),
        "scenarios": scenarios,
        "rule_versions": {year: RULES[year].version for year in YEARS},
        "sources": {
            **SOURCES,
            **{str(year): url for year, url in BRACKET_SOURCES.items()},
        },
        "limitations": LIMITATIONS,
    }
