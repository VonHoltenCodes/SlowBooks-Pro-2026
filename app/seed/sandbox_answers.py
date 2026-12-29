"""The developer sandbox's expected answers (#1792): what an outside program
that reads those books should arrive at.

expected() works every figure out from the plan in sandbox_books.py and the
published 2026 rates written below. It reads nothing from the app, on
purpose: app_figures() then asks the app's own form and report endpoints for
the same figures, and check() holds the two against each other. A figure they
do not agree on is a mistake in one of them. The ones already found, and not
yet settled in the app, are in KNOWN_DIFFERENCES, each with its reason;
any other stops the build.

scripts/build_sandbox.py writes the answers; the copy in docs/sandbox/ is
held to a fresh build by tests/test_sandbox_1792.py.
"""

from __future__ import annotations

import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from app.seed import sandbox_books as books
from app.seed.sandbox_books import YEAR, ZERO, cents

# ---------------------------------------------------------------------------
# The published figures for 2026, written here a second time rather than
# taken from the app's tables
# ---------------------------------------------------------------------------

SS_WAGE_BASE = Decimal("184500")
SS_RATE = Decimal("0.062")
MEDICARE_RATE = Decimal("0.0145")
ADDITIONAL_MEDICARE_RATE = Decimal("0.009")
ADDITIONAL_MEDICARE_OVER = Decimal("200000")
FUTA_WAGE_BASE = Decimal("7000")
FUTA_RATE = Decimal("0.006")
# Publication 15-T, percentage method, single or married filing separately,
# a 2020 or later Form W-4 with nothing entered in steps 2 to 4
FEDERAL_ALLOWANCE = Decimal("8600")
FEDERAL_BRACKETS = (
    (Decimal("7500"), Decimal("0.10")),
    (Decimal("19900"), Decimal("0.12")),
    (Decimal("57900"), Decimal("0.22")),
    (Decimal("113200"), Decimal("0.24")),
    (Decimal("209275"), Decimal("0.32")),
    (Decimal("263725"), Decimal("0.35")),
    (Decimal("648100"), Decimal("0.37")),
)
STATE_RATE = {"IL": Decimal("0.0495"), "IN": Decimal("0.0295")}
SUTA_WAGE_BASE = {"IL": Decimal("14250"), "IN": Decimal("9500")}
# the rate SlowBooks Pro uses unless the server's SUTA_RATE says another
SUTA_RATE = Decimal("0.012")
NEC_THRESHOLD = MISC_RENT_THRESHOLD = Decimal("2000")

PERIODS = {"monthly": 12, "biweekly": 26}


@dataclass(frozen=True)
class Stub:
    """One paycheck with its taxes worked out."""

    check: books.Paycheck
    federal_wages: Decimal
    ss_wages: Decimal
    medicare_wages: Decimal
    additional_wages: Decimal
    futa_wages: Decimal
    federal: Decimal
    state: Decimal
    ss: Decimal  # each side
    medicare: Decimal  # the employee's, Additional Medicare Tax included
    medicare_company: Decimal
    futa: Decimal
    suta: Decimal

    @property
    def quarter(self) -> int:
        return (self.check.payday.month + 2) // 3

    @property
    def liability(self) -> Decimal:
        return self.federal + 2 * self.ss + self.medicare + self.medicare_company

    @property
    def net(self) -> Decimal:
        c = self.check
        taxes = self.federal + self.state + self.ss + self.medicare
        return c.gross - taxes - c.deferral


def _federal(wages: Decimal, periods: int) -> Decimal:
    year = max(wages * periods - FEDERAL_ALLOWANCE, ZERO)
    tax = ZERO
    for n, (floor, rate) in enumerate(FEDERAL_BRACKETS):
        top = FEDERAL_BRACKETS[n + 1][0] if n + 1 < len(FEDERAL_BRACKETS) else year
        tax += max(min(year, top) - floor, ZERO) * rate
    return cents(tax / periods)


def stubs() -> list[Stub]:
    """Every paycheck of the year in the order paid, with its taxes."""
    out = []
    paid: dict = defaultdict(Decimal)  # wages so far, by (person, base)
    for run in books.paychecks():
        for c in run:

            def under(base, limit, amount=c.gross, who=c.person.key):
                before = paid[who, base]
                paid[who, base] += amount
                return min(before + amount, limit) - min(before, limit)

            # the 401(k) deferral comes off income tax wages only; the
            # shareholder's premium is added to them only
            income = c.gross - c.deferral + c.premium
            before = paid[c.person.key, "medicare"]
            paid[c.person.key, "medicare"] += c.gross
            over = max(before + c.gross - ADDITIONAL_MEDICARE_OVER, ZERO)
            additional = min(over, c.gross)
            ss_wages = under("ss", SS_WAGE_BASE)
            futa_wages = under("futa", FUTA_WAGE_BASE)
            suta_wages = under(f"suta {c.state}", SUTA_WAGE_BASE[c.state])
            medicare = c.gross * MEDICARE_RATE
            out.append(
                Stub(
                    check=c,
                    federal_wages=income,
                    ss_wages=ss_wages,
                    medicare_wages=c.gross,
                    additional_wages=additional,
                    futa_wages=futa_wages,
                    federal=_federal(income, PERIODS[c.person.pay_frequency]),
                    state=cents(income * STATE_RATE[c.state]),
                    ss=cents(ss_wages * SS_RATE),
                    medicare=cents(medicare + additional * ADDITIONAL_MEDICARE_RATE),
                    medicare_company=cents(medicare),
                    futa=cents(futa_wages * FUTA_RATE),
                    suta=cents(suta_wages * SUTA_RATE),
                )
            )
    return out


def _sum(rows, get) -> Decimal:
    return sum((get(row) for row in rows), ZERO)


# ---------------------------------------------------------------------------
# The forms
# ---------------------------------------------------------------------------


def _form_941(every: list[Stub], quarter: int) -> dict:
    rows = [s for s in every if s.quarter == quarter]
    twelfth = date(YEAR, 3 * quarter, 12)
    ss_wages = _sum(rows, lambda s: s.ss_wages)
    medicare_wages = _sum(rows, lambda s: s.medicare_wages)
    additional = _sum(rows, lambda s: s.additional_wages)
    federal = _sum(rows, lambda s: s.federal)
    line_5a = cents(ss_wages * SS_RATE * 2)
    line_5c = cents(medicare_wages * MEDICARE_RATE * 2)
    line_5d = cents(additional * ADDITIONAL_MEDICARE_RATE)
    line_5e = line_5a + line_5c + line_5d
    line_12 = _sum(rows, lambda s: s.liability)
    return {
        "line_1_employees": len(
            {
                s.check.person.key
                for s in every
                if s.check.start <= twelfth <= s.check.end
            }
        ),
        "total_wages": _sum(rows, lambda s: s.federal_wages),
        "federal_income_tax_withheld": federal,
        "social_security_wages": ss_wages,
        "social_security_tax": line_5a,
        "medicare_wages": medicare_wages,
        "medicare_tax": line_5c,
        "additional_medicare_wages": additional,
        "additional_medicare_tax": line_5d,
        "total_fica_tax": line_5e,
        "total_tax_before_adjustments": federal + line_5e,
        "fractions_of_cents": line_12 - federal - line_5e,
        "total_tax_liability": line_12,
        "month_liability": [
            _sum(
                [s for s in rows if s.check.payday.month == month],
                lambda s: s.liability,
            )
            for month in range(3 * quarter - 2, 3 * quarter + 1)
        ],
    }


def _form_940(every: list[Stub]) -> dict:
    # line 3 is every payment, the exempt ones too: the shareholder's
    # premium and the company's 401(k) match, which line 4 takes off again
    # (box 4a, a health benefit, and box 4c, a retirement contribution)
    premium = _sum(every, lambda s: s.check.premium)
    match = _sum(every, lambda s: s.check.match)
    gross = _sum(every, lambda s: s.check.gross)
    paid = gross + premium + match
    taxable = _sum(every, lambda s: s.futa_wages)
    return {
        "total_payments": paid,
        "exempt_payments": paid - taxable,
        "line_4_exempt_payments": premium + match,
        "line_4_boxes": {"4a": premium, "4c": match},
        "line_5_over_wage_base": gross - taxable,
        "line_6_subtotal": premium + match + gross - taxable,
        "futa_taxable_wages": taxable,
        # line 8 is the form's arithmetic, line 7 times 0.006, rounded once
        "total_futa_tax": cents(taxable * FUTA_RATE),
        # what the paychecks put in FUTA payable, each rounded to the cent
        "futa_tax_accrued": _sum(every, lambda s: s.futa),
    }


def _w2(rows: list[Stub]) -> dict:
    person = rows[0].check.person
    out = {
        "box1_federal_wages": _sum(rows, lambda s: s.federal_wages),
        "box2_federal_tax_withheld": _sum(rows, lambda s: s.federal),
        "box3_ss_wages": _sum(rows, lambda s: s.ss_wages),
        "box4_ss_tax_withheld": _sum(rows, lambda s: s.ss),
        "box5_medicare_wages": _sum(rows, lambda s: s.medicare_wages),
        "box6_medicare_tax_withheld": _sum(rows, lambda s: s.medicare),
        "box12": {},
        "box13_retirement_plan": bool(person.deferral_pct),
        "box14": {},
        "states": {},
    }
    if person.deferral_pct:
        out["box12"]["D"] = _sum(rows, lambda s: s.check.deferral)
    if person.shareholder_premium:
        out["box14"]["S CORP HEALTH"] = _sum(rows, lambda s: s.check.premium)
    for state in sorted({s.check.state for s in rows}):
        there = [s for s in rows if s.check.state == state]
        out["states"][state] = {
            "box16_state_wages": _sum(there, lambda s: s.federal_wages),
            "box17_state_income_tax": _sum(there, lambda s: s.state),
        }
    return out


W3_BOXES = (
    "box1_federal_wages",
    "box2_federal_tax_withheld",
    "box3_ss_wages",
    "box4_ss_tax_withheld",
    "box5_medicare_wages",
    "box6_medicare_tax_withheld",
)


def _w3(w2s: dict) -> dict:
    forms = list(w2s.values())
    out = {"num_w2": len(forms)}
    for box in W3_BOXES:
        out[box] = _sum(forms, lambda w: w[box])
    out["box12a_deferred_compensation"] = _sum(
        forms, lambda w: w["box12"].get("D", ZERO)
    )
    for box in ("box16_state_wages", "box17_state_income_tax"):
        out[box] = _sum(
            [line for w in forms for line in w["states"].values()], lambda ln: ln[box]
        )
    return out


def _forms_1099(kind: str, threshold: Decimal) -> tuple[dict, dict]:
    """({vendor: amount and whether it is reportable}, the 1096). The
    threshold is a payee's, so vendors with one tax ID are taken together;
    each vendor record that was paid then has a form of its own, which the
    General Instructions for Certain Information Returns allow for one
    recipient."""
    vendors = [v for v in books.VENDORS if v.form == kind]
    paid = {
        v.name: _sum(
            [p for p in books.VENDOR_PAYMENTS if p.vendor == v.key and not p.by_card],
            lambda p: p.amount,
        )
        for v in vendors
    }
    payees = defaultdict(list)
    for v in vendors:
        payees[v.tax_id or v.name].append(v.name)
    out, forms = {}, []
    for names in payees.values():
        together = _sum(names, lambda name: paid[name])
        reportable = together >= threshold
        if reportable:
            forms.extend(paid[name] for name in names if paid[name])
        for name in names:
            out[name] = {"total_paid": paid[name], "reportable": reportable}
    return out, {"form_count": len(forms), "total_amount": sum(forms, ZERO)}


# ---------------------------------------------------------------------------
# The reports
# ---------------------------------------------------------------------------

UNCATEGORIZED = "Uncategorized"


def _postings(every: list[Stub]) -> list[tuple[str, str, Decimal]]:
    """The year as (account number, class, debit or -credit)."""
    checking, card = books.CHECKING, books.CARD
    out = []

    def post(*lines):
        out.extend(
            (number, klass or UNCATEGORIZED, amt) for number, klass, amt in lines
        )

    put_in = books.OWNER_PUT_IN
    post((checking, None, put_in), ("3000", None, -put_in))
    for klass, (rent, months) in books.RENTS.items():
        for _month in months:
            post((checking, None, rent), ("4050", klass, -rent))
    for _day, _job, fee, paid in books.FEES:
        post((checking if paid else "1100", None, fee), ("4000", None, -fee))
    for p in books.VENDOR_PAYMENTS:
        post((p.paid_from, None, -p.amount), *p.lines)
    for _day, klass, amount in books.PROPERTY_TAXES:
        post((checking, None, -amount), ("6310", klass, amount))
    material = books.JOB_RECEIPT[3]
    post((card, None, -material), ("5100", None, material))
    for a in books.ASSETS:
        number = "1600" if a.type_name == "Vehicles" else "1500"
        paid_by = "3900" if a.taken_before else checking
        post(
            (number, None, a.cost),
            ("1510", None, -a.taken_before),
            (paid_by, None, a.taken_before - a.cost),
        )
        year = cents((a.cost - a.salvage) / (12 * a.life_years) * a.months)
        post(("6810", None, year), ("1510", None, -year))
    for s in every:
        c = s.check
        company = s.ss + s.medicare_company + s.futa + s.suta
        post(
            ("6110", None, c.gross),
            ("6120", None, company),
            ("6150", None, c.match),
            ("2310", None, -s.federal),
            ("2320", None, -s.state),
            ("2330", None, -2 * s.ss),
            ("2340", None, -s.medicare - s.medicare_company),
            ("2350", None, -s.futa),
            ("2360", None, -s.suta),
            ("2380", None, -c.deferral - c.match),
            (checking, None, -s.net),
        )
    return out


def _reports(every: list[Stub]) -> tuple[dict, dict]:
    accounts: dict = defaultdict(Decimal)
    classes: dict = {
        name: {"income": ZERO, "cogs": ZERO, "expenses": ZERO}
        for name in (*books.CLASSES, UNCATEGORIZED)
    }
    for number, klass, amount in _postings(every):
        accounts[number] += amount
        column = {"4": "income", "5": "cogs", "6": "expenses"}.get(number[0])
        if column:
            classes[klass][column] += -amount if column == "income" else amount
    for row in classes.values():
        row["net_income"] = row["income"] - row["cogs"] - row["expenses"]
    balances = {n: accounts[n] for n in sorted(accounts) if accounts[n]}
    trial = {
        "accounts": balances,
        "total_debit": sum((b for b in balances.values() if b > 0), ZERO),
        "total_credit": -sum((b for b in balances.values() if b < 0), ZERO),
    }
    return trial, classes


def expected() -> dict:
    """Every figure, from the plan and the published rates alone."""
    every = stubs()
    by_person = defaultdict(list)
    for s in every:
        by_person[s.check.person.name].append(s)
    w2s = {p.name: _w2(by_person[p.name]) for p in books.PEOPLE}
    nec, nec_1096 = _forms_1099("NEC", NEC_THRESHOLD)
    misc, misc_1096 = _forms_1099("MISC", MISC_RENT_THRESHOLD)
    trial, classes = _reports(every)
    return {
        "form_941": {f"quarter_{q}": _form_941(every, q) for q in (1, 2, 3, 4)},
        "form_940": _form_940(every),
        "w2": w2s,
        "w3": _w3(w2s),
        "form_1099_nec": nec,
        "form_1096_for_1099_nec": nec_1096,
        "form_1099_misc": misc,
        "form_1096_for_1099_misc": misc_1096,
        "trial_balance": trial,
        "profit_and_loss_by_class": classes,
    }


# ---------------------------------------------------------------------------
# The app's own figures, from the endpoints a program would call
# ---------------------------------------------------------------------------


def app_figures(db) -> dict:
    """The same figures as the app's endpoints answer them, in the shape of
    expected()."""
    from app.routes import tax_forms
    from app.routes.reports.financial import profit_loss_by_class, trial_balance
    from app.seed.sandbox_books import call

    year = {"start_date": date(YEAR, 1, 1), "end_date": date(YEAR, 12, 31)}
    nec = call(tax_forms.get_1099, db, year=YEAR)
    misc = call(tax_forms.get_1099_misc, db, year=YEAR)
    trial = call(trial_balance, db, **year)
    by_class = call(profit_loss_by_class, db, **year)
    w2s = call(tax_forms.get_all_w2, db, year=YEAR)
    f940 = call(tax_forms.get_940, db, year=YEAR)

    def w2(form: dict) -> dict:
        one_state = {
            "state": form["employee"]["work_state"],
            "box16_state_wages": form["box16_state_wages"],
            "box17_state_income_tax": form["box17_state_income_tax"],
        }
        return {
            **form,
            "box12": {ln["code"]: ln["amount"] for ln in form.get("box12") or []},
            "box13_retirement_plan": form.get("box13_retirement_plan", False),
            "box14": {ln["label"]: ln["amount"] for ln in form.get("box14") or []},
            "states": {ln["state"]: ln for ln in form.get("states") or [one_state]},
        }

    return {
        "form_941": {
            f"quarter_{q}": call(tax_forms.get_941, db, year=YEAR, quarter=q)
            for q in (1, 2, 3, 4)
        },
        "form_940": {
            **f940,
            "line_4_boxes": {b["box"]: b["amount"] for b in f940["line_4_boxes"]},
        },
        "w2": {form["employee"]["name"]: w2(form) for form in w2s["w2"]},
        "w3": w2s["w3"],
        "form_1099_nec": {v["name"]: v for v in nec["vendors"]},
        "form_1096_for_1099_nec": nec["transmittal"],
        "form_1099_misc": {v["name"]: v for v in misc["vendors"]},
        "form_1096_for_1099_misc": misc["transmittal"],
        "trial_balance": {
            "accounts": {
                row["account_number"]: row["net_balance"]
                for row in trial["items"]
                if row["net_balance"]
            },
            "total_debit": trial["total_debit"],
            "total_credit": trial["total_credit"],
        },
        "profit_and_loss_by_class": {
            row["class_name"]: row for row in by_class["classes"]
        },
    }


# ---------------------------------------------------------------------------
# One against the other
# ---------------------------------------------------------------------------

# Where the app's figure is not the expected one, and why. Each is waiting
# for the app to be looked at; when one is settled its line comes off here
# (check() says so) and the answers are written again.
KNOWN_DIFFERENCES = ()


class SandboxMismatch(Exception):
    """The app and the expected answers differ where nobody said they do."""


def _flat(value, path="") -> dict:
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            out.update(_flat(item, f"{path}.{key}" if path else str(key)))
        return out
    if isinstance(value, list):
        return _flat(dict(enumerate(value, 1)), path)
    return {path: value}


def _number(value):
    if value is None or isinstance(value, bool):
        return value
    return Decimal(str(value))


def differences(want: dict, got: dict) -> list[dict]:
    """Every expected figure the app has otherwise, or does not have, and
    every trial balance account, vendor, W-2 or class only the app has."""
    app = _flat(got)
    out = [
        {"figure": path, "expected": value, "slowbooks_pro": app.get(path)}
        for path, value in _flat(want).items()
        if _number(app.get(path)) != _number(value)
    ]
    for name in ("w2", "form_1099_nec", "form_1099_misc", "profit_and_loss_by_class"):
        out += _only_in_app(name, want[name], got[name])
    name = "trial_balance.accounts"
    out += _only_in_app(
        name, want["trial_balance"]["accounts"], got["trial_balance"]["accounts"]
    )
    return out


def _only_in_app(name: str, want: dict, got: dict) -> list[dict]:
    return [
        {"figure": f"{name}.{key}", "expected": None, "slowbooks_pro": "present"}
        for key in sorted(got.keys() - want.keys())
    ]


def check(db) -> dict:
    """The answers for the sandbox in ``db``, after holding the app's own
    figures to them. Raises SandboxMismatch for a difference that is not in
    KNOWN_DIFFERENCES, or one listed there that is no longer so."""
    want = expected()
    found = differences(want, app_figures(db))
    why = {path: text for paths, text in KNOWN_DIFFERENCES for path in paths}
    new = [d for d in found if d["figure"] not in why]
    gone = why.keys() - {d["figure"] for d in found}
    if new or gone:
        lines = [
            f"{d['figure']}: expected {d['expected']}, "
            f"SlowBooks Pro has {d['slowbooks_pro']}"
            for d in new
        ]
        lines += [f"{path}: listed as a difference, and is none" for path in gone]
        raise SandboxMismatch("\n".join(sorted(lines)))
    return {
        "sandbox": books.SANDBOX_VERSION,
        "tax_year": YEAR,
        "about": "What a program should arrive at from the developer "
        "sandbox's books. Made-up company, people and vendors. Money is in "
        "dollars, as text. Written by scripts/build_sandbox.py; "
        "docs/sandbox.md explains it.",
        "cases": _cases(want),
        "expected": want,
        "differences": [{**d, "why": why[d["figure"]]} for d in found],
    }


# ---------------------------------------------------------------------------
# The cases, and the two files
# ---------------------------------------------------------------------------


def _cases(want: dict) -> list[dict]:
    """Each awkward case, and the figures in `expected` it turns on."""
    out = []

    def case(who, text, *paths):
        flat = _flat(want)
        out.append(
            {"who": who, "case": text, "figures": {path: flat[path] for path in paths}}
        )

    w2_boxes = {
        "overbase": (
            "box1_federal_wages",
            "box3_ss_wages",
            "box5_medicare_wages",
            "box6_medicare_tax_withheld",
            "box12.D",
            "box14.S CORP HEALTH",
        ),
        "midyear": ("box1_federal_wages", "box5_medicare_wages", "box12.D"),
        "twostates": (
            "states.IL.box16_state_wages",
            "states.IL.box17_state_income_tax",
            "states.IN.box16_state_wages",
            "states.IN.box17_state_income_tax",
        ),
    }
    for p in books.PEOPLE:
        boxes = w2_boxes.get(p.key, ("box1_federal_wages",))
        case(p.name, p.case, *(f"w2.{p.name}.{box}" for box in boxes))
    case(
        "Form 941",
        "Line 1 counts who is on the payroll for the pay period with the 12th "
        "of the quarter's last month. The monthly employee's March is paid in "
        "April and still counts for the first quarter. The one who left in "
        "May is not on the second quarter's.",
        *(f"form_941.quarter_{q}.line_1_employees" for q in (1, 2, 3, 4)),
    )
    case(
        "Form 940",
        "Four employees over the $7,000 wage base and one under it. Line 8 is "
        "line 7 times 0.006, rounded once. The paychecks accrued a few cents "
        "more, each one's tax being rounded to the cent, and FUTA payable has "
        "what they accrued.",
        "form_940.futa_taxable_wages",
        "form_940.total_futa_tax",
        "form_940.futa_tax_accrued",
    )
    for v in books.VENDORS:
        if v.form is None:
            out.append({"who": v.name, "case": v.case, "figures": {}})
            continue
        base = f"form_1099_{v.form.lower()}.{v.name}"
        case(v.name, v.case, f"{base}.total_paid", f"{base}.reportable")
    case(
        books.CEDAR,
        "A class that ends the year at a loss, beside two that do not. Pay, "
        "office rent and depreciation carry no class.",
        *(
            f"profit_and_loss_by_class.{name}.net_income"
            for name in (*books.CLASSES, UNCATEGORIZED)
        ),
    )
    for a in books.ASSETS:
        year = cents((a.cost - a.salvage) / (12 * a.life_years) * a.months)
        out.append({"who": a.name, "case": a.case, "figures": {"depreciation": year}})
    return out


def as_json(answers: dict) -> str:
    def plain(value):
        if isinstance(value, dict):
            return {str(k): plain(v) for k, v in value.items()}
        if isinstance(value, list):
            return [plain(v) for v in value]
        if isinstance(value, (Decimal, float)):
            return str(cents(str(value)))
        return value

    return json.dumps(plain(answers), indent=2) + "\n"


LINES_941 = (
    ("line_1_employees", "Line 1, employees"),
    ("total_wages", "Line 2, wages"),
    ("federal_income_tax_withheld", "Line 3, federal income tax withheld"),
    ("social_security_wages", "Line 5a, Social Security wages"),
    ("social_security_tax", "Line 5a, tax"),
    ("medicare_wages", "Line 5c, Medicare wages"),
    ("medicare_tax", "Line 5c, tax"),
    ("additional_medicare_wages", "Line 5d, Additional Medicare wages"),
    ("additional_medicare_tax", "Line 5d, tax"),
    ("total_fica_tax", "Line 5e, total"),
    ("total_tax_before_adjustments", "Line 6, before adjustments"),
    ("fractions_of_cents", "Line 7, fractions of cents"),
    ("total_tax_liability", "Line 12, total taxes"),
)
LINES_940 = (
    ("total_payments", "Line 3, total payments"),
    ("line_4_exempt_payments", "Line 4, exempt payments (boxes 4a and 4c)"),
    ("line_5_over_wage_base", "Line 5, over $7,000 to each employee"),
    ("line_6_subtotal", "Line 6, lines 4 and 5"),
    ("futa_taxable_wages", "Line 7, taxable FUTA wages"),
    ("total_futa_tax", "Line 8, FUTA tax (line 7 times 0.006)"),
    ("futa_tax_accrued", "FUTA tax the paychecks accrued, not a line of the form"),
)


def _said(value) -> str:
    if value is None:
        return "none"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return f"{value:,}" if isinstance(value, int) else f"{cents(str(value)):,}"


def _table(heads, rows) -> list[str]:
    right = ["---"] + ["---:"] * (len(heads) - 1)
    lines = [heads, right, *rows]
    return ["| " + " | ".join(str(c) for c in row) + " |" for row in lines] + [""]


def as_markdown(answers: dict) -> str:
    """The same answers as tables, for reading."""
    want = answers["expected"]
    out = [
        f"# Developer sandbox: expected answers for {answers['tax_year']}",
        "",
        "Written by `scripts/build_sandbox.py` with `expected-answers.json`; "
        "do not edit either by hand. [About the sandbox](../sandbox.md).",
        "",
        "## Where SlowBooks Pro's own figure differs",
        "",
    ]
    if answers["differences"]:
        out += [
            "The tables below have the expected figure. For these, SlowBooks Pro "
            "answers another, and a program that copies it will be off by the "
            "same amount.",
            "",
        ]
        out += _table(
            ("Figure", "Expected", "SlowBooks Pro"),
            [
                (f"`{d['figure']}`", _said(d["expected"]), _said(d["slowbooks_pro"]))
                for d in answers["differences"]
            ],
        )
        for reason in dict.fromkeys(d["why"] for d in answers["differences"]):
            out.append(f"- {reason}")
        out.append("")
    else:
        out += ["Nowhere.", ""]
    out += ["## Cases", ""]
    for c in answers["cases"]:
        out.append(f"- **{c['who']}.** {c['case']}")
        out += [f"  - `{path}`: {_said(v)}" for path, v in c["figures"].items()]
    quarters = want["form_941"]
    out += ["", "## Form 941", ""]
    rows = [
        (label, *(_said(form[key]) for form in quarters.values()))
        for key, label in LINES_941
    ]
    rows += [
        (
            f"Line 16, month {n + 1}",
            *(_said(form["month_liability"][n]) for form in quarters.values()),
        )
        for n in range(3)
    ]
    out += _table(("Line", "Quarter 1", "Quarter 2", "Quarter 3", "Quarter 4"), rows)
    out += ["## Form 940", ""]
    form = want["form_940"]
    out += _table(
        ("Line", "Amount"), [(label, _said(form[key])) for key, label in LINES_940]
    )
    w3 = want["w3"]
    out += ["## W-2 and W-3", ""]
    boxes = [
        (
            f"Box {box[3]}",
            *(_said(form[box]) for form in want["w2"].values()),
            _said(w3[box]),
        )
        for box in W3_BOXES
    ]
    boxes.append(
        (
            "Box 12, code D",
            *(_said(form["box12"].get("D", ZERO)) for form in want["w2"].values()),
            _said(w3["box12a_deferred_compensation"]),
        )
    )
    for state in sorted({s for form in want["w2"].values() for s in form["states"]}):
        for n, box in ((16, "box16_state_wages"), (17, "box17_state_income_tax")):
            row = [
                form["states"].get(state, {}).get(box, ZERO)
                for form in want["w2"].values()
            ]
            boxes.append((f"Box {n}, {state}", *map(_said, row), _said(sum(row, ZERO))))
    out += _table(("Box", *want["w2"], "W-3"), boxes)
    for kind, title in (("nec", "1099-NEC"), ("misc", "1099-MISC, box 1")):
        out += [f"## {title}", ""]
        out += _table(
            ("Vendor", "Paid, card payments left out", "Reportable"),
            [
                (name, _said(v["total_paid"]), _said(v["reportable"]))
                for name, v in want[f"form_1099_{kind}"].items()
            ],
        )
        total = want[f"form_1096_for_1099_{kind}"]
        out += [
            (
                f"Form 1096: {total['form_count']} forms, "
                f"{_said(total['total_amount'])} in all."
                if total["form_count"] != 1
                else f"Form 1096: 1 form, {_said(total['total_amount'])}."
            ),
            "",
        ]
    trial = want["trial_balance"]
    out += [f"## Trial balance, December 31, {answers['tax_year']}", ""]
    out += _table(
        ("Account", "Debit", "Credit"),
        [
            (n, _said(b) if b > 0 else "", _said(-b) if b < 0 else "")
            for n, b in trial["accounts"].items()
        ]
        + [("Total", _said(trial["total_debit"]), _said(trial["total_credit"]))],
    )
    out += ["## Profit and loss by class", ""]
    out += _table(
        ("Class", "Income", "Cost of goods sold", "Expenses", "Net income"),
        [
            (name, *(_said(v) for v in row.values()))
            for name, row in want["profit_and_loss_by_class"].items()
        ],
    )
    return "\n".join(out).rstrip() + "\n"
