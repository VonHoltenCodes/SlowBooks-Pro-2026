"""Nonprofit statements: Financial Position, Activities, Fund Balances,
Functional Expenses — each as JSON, PDF (the shared report renderer) and
CSV (Form 990 Part IX column order for functional expenses)."""

from datetime import date
from decimal import Decimal

from fastapi import Depends, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes.reports._router import router
from app.routes.reports.financial import _BASIS_QUERY, _money, _pdf_response
from app.services.account_label import account_label
from app.services import cash_basis
from app.services import nonprofit_reports as svc
from app.services.fiscal_year import fiscal_year_start
from app.services.settings_service import use_account_numbers


def _basis(db, requested) -> str:
    """The basis the statement reads (#483): the parameter, else the
    company's default."""
    return cash_basis.resolve_basis(
        db, requested if isinstance(requested, str) else None
    )


def _basis_words(data: dict) -> str:
    return cash_basis.basis_words(data.get("basis"))


def _period(db, start_date, end_date):
    if not start_date:
        start_date = fiscal_year_start(db, date.today())
    if not end_date:
        end_date = date.today()
    return start_date, end_date


def _csv_response(text: str, filename: str) -> Response:
    # The shared CSV helper: it adds the byte-order mark Excel needs to read
    # the file as UTF-8.
    from app.routes.csv import _csv_response as csv_download

    return csv_download(text, filename)


# ── Statement of Financial Position ──────────────────────────────────────


@router.get("/statement-of-financial-position")
def statement_of_financial_position(
    as_of_date: date = Query(default=None),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
):
    return svc.statement_of_financial_position(
        db, as_of_date or date.today(), _basis(db, basis)
    )


def _line_key(item: dict):
    if "class_id" in item:  # a fund's line
        return ("fund", item["class_id"])
    return item.get("account_id") or ("name", item.get("account_name"))


def _paired(current: list, prior: list) -> list:
    """(line, its amount, the prior date's amount) for every line of either
    date: one with a balance on only one date prints with 0 on the other."""
    before = {_line_key(i): i for i in prior}
    out = [
        (i, i["amount"], before.pop(_line_key(i), {}).get("amount", 0)) for i in current
    ]
    return out + [(i, 0, i["amount"]) for i in before.values()]


def _sofp_section(data: dict, prior: dict | None = None, label: str = "") -> dict:
    """The Statement of Financial Position for the PDF; with `prior` (the
    statement on an earlier date: the Financial Statements Pack's
    comparison, #1459) a column of that date's figures beside, headed
    `label`."""
    p = prior or {}

    def money(cur, before):
        return [_money(cur)] + ([_money(before)] if prior else [])

    blank = [""] * (2 if prior else 1)
    funds = data.get("net_assets_by_fund") or {}
    prior_funds = p.get("net_assets_by_fund") or {}
    rows = []
    for title, key, total_key in (
        ("Assets", "assets", "total_assets"),
        ("Liabilities", "liabilities", "total_liabilities"),
        ("Net Assets", "net_assets", "total_net_assets"),
    ):
        rows.append({"cells": [title] + blank, "style": "subtotal"})
        groups = (data.get("groups") or {}).get(key)
        if groups is None:
            for item, cur, before in _paired(data[key], p.get(key) or []):
                rows.append(
                    {
                        "cells": [f"  {item['account_name']}"] + money(cur, before),
                        "indent": 1,
                    }
                )
                # a nonprofit's funds, beneath the 3300 and 3400 lines
                side = svc.net_assets_side(data, item)
                for fund, cur, before in _paired(
                    funds.get(side, []), prior_funds.get(side, [])
                ):
                    rows.append(
                        {
                            "cells": [f"  {fund['label']}"] + money(cur, before),
                            "indent": 2,
                        }
                    )
        # Current / Fixed / Other Assets, Current / Long Term Liabilities
        # (#390); a group only the prior date has prints too
        prior_groups = {g["heading"]: g for g in (p.get("groups") or {}).get(key) or ()}
        shown = [g["heading"] for g in groups or ()]
        shown += [h for h in prior_groups if h not in shown]
        own = {g["heading"]: g for g in groups or ()}
        for heading in shown:
            g = own.get(heading) or prior_groups[heading]
            rows.append({"cells": [heading] + blank, "style": "group", "indent": 1})
            lines = (own.get(heading) or {}).get("lines") or []
            before_lines = (prior_groups.get(heading) or {}).get("lines") or []
            for item, cur, before in _paired(lines, before_lines):
                rows.append(
                    {
                        "cells": [f"  {item['account_name']}"] + money(cur, before),
                        "indent": 2,
                    }
                )
            rows.append(
                {
                    "cells": [f"Total {heading}"]
                    + money(data.get(g["total_key"], 0), p.get(g["total_key"], 0)),
                    "style": "subtotal",
                    "indent": 1,
                }
            )
        rows.append(
            {
                "cells": [f"Total {title}"]
                + money(data[total_key], p.get(total_key, 0)),
                "style": "subtotal",
            }
        )
    rows.append(
        {
            "cells": ["Liabilities + Net Assets"]
            + money(
                data["total_liabilities_and_net_assets"],
                p.get("total_liabilities_and_net_assets", 0),
            ),
            "style": "grand-total",
        }
    )
    period = f"As of {data['as_of_date']}"
    if prior:
        period += f" · compared with {prior['as_of_date']}"
    return {
        "title": "Statement of Financial Position",
        "period": period + _basis_words(data),
        "columns": ["", "Current", label] if prior else ["", "Amount"],
        "rows": rows,
        "note": data.get("basis_note"),
    }


@router.get("/statement-of-financial-position/pdf")
def statement_of_financial_position_pdf(
    as_of_date: date = Query(default=None),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
):
    data = svc.statement_of_financial_position(
        db, as_of_date or date.today(), _basis(db, basis)
    )
    return _pdf_response(
        [_sofp_section(data)],
        db,
        f"statement-of-financial-position_{data['as_of_date']}.pdf",
    )


@router.get("/statement-of-financial-position/csv")
def statement_of_financial_position_csv(
    as_of_date: date = Query(default=None),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
):
    data = svc.statement_of_financial_position(
        db, as_of_date or date.today(), _basis(db, basis)
    )
    return _csv_response(
        svc.financial_position_csv(data),
        f"statement-of-financial-position_{data['as_of_date']}.csv",
    )


# ── Statement of Activities ──────────────────────────────────────────────


def _soa(db, start_date, end_date, compare, basis=None):
    basis = _basis(db, basis)
    if compare == "prior_year":
        return svc.statement_of_activities_compared(db, start_date, end_date, basis)
    return svc.statement_of_activities(db, start_date, end_date, basis)


def _sfe(db, start_date, end_date, compare, basis=None):
    basis = _basis(db, basis)
    if compare == "prior_year":
        return svc.functional_expenses_compared(db, start_date, end_date, basis)
    return svc.functional_expenses(db, start_date, end_date, basis)


@router.get("/statement-of-activities")
def statement_of_activities(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    compare: str = Query(
        default=None, description="prior_year adds last year's column"
    ),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
):
    start_date, end_date = _period(db, start_date, end_date)
    return _soa(db, start_date, end_date, compare, basis)


def _soa_section(data: dict, show_changes: bool = True) -> dict:
    """The Statement of Activities for the PDF; compared, a column of the
    prior figures and, unless `show_changes` is off (the Financial
    Statements Pack's comparison, #1459), the change."""
    t = data["totals"]
    cmp = data.get("compare") == "prior_year"
    pt = data.get("prior", {}).get("totals", {}) if cmp else {}

    def line(label, without, with_, total, prior=None, style=None):
        cells = [label, _money(without), _money(with_), _money(total)]
        if cmp:
            cells.append(_money(prior or 0))
        if cmp and show_changes:
            cells.append(_money(Decimal(str(total or 0)) - Decimal(str(prior or 0))))
        row = {"cells": cells}
        if style:
            row["style"] = style
        return row

    def head(label):
        width = 3 + (1 if cmp else 0) + (1 if cmp and show_changes else 0)
        return {"cells": [label] + [""] * width, "style": "subtotal"}

    tree = data.get("tree") or {}

    def accounts(key, with_column: bool):
        """The section's rows, sub-accounts beneath their parents with a
        total per family (#416), else its flat lines."""
        out = []
        for r in tree.get(key) or [
            dict(i, kind="account", depth=0, label=i["account_name"]) for i in data[key]
        ]:
            indent = r["depth"] + 1
            if r["kind"] == "heading":
                row = head(f"  {r['label']}")
                row.update(style="group", indent=indent)
            else:
                row = line(
                    f"  {r['label']}",
                    r["without"],
                    r["with"] if with_column else 0,
                    r["total"],
                    r.get("prior_total"),
                    "subtotal" if r["kind"] == "total" else None,
                )
                row["indent"] = indent
            out.append(row)
        return out

    rows = [head("Revenue & Support")]
    rows.extend(accounts("revenue", True))
    rows.append(
        line(
            "Total Revenue & Support",
            t["revenue_without"],
            t["revenue_with"],
            t["revenue"],
            pt.get("revenue"),
            "subtotal",
        )
    )
    rl = data["releases"]
    rows.append(
        line("Net assets released from restrictions", rl["without"], rl["with"], 0, 0)
    )
    rows.append(head("Expenses"))
    rows.extend(accounts("expenses", False))
    rows.append(
        line(
            "Total Expenses",
            t["expenses"],
            0,
            t["expenses"],
            pt.get("expenses"),
            "subtotal",
        )
    )
    rows.append(
        line(
            "Change in Net Assets",
            t["change_without"],
            t["change_with"],
            t["change_total"],
            pt.get("change_total"),
            "grand-total",
        )
    )
    columns = ["", "Without Donor Restrictions", "With Donor Restrictions", "Total"]
    if cmp:
        columns.append(
            data["prior"].get("label")
            or f"Prior year ({data['prior']['start_date'][:4]})"
        )
    if cmp and show_changes:
        columns.append("Change")
    period = f"{data['start_date']} — {data['end_date']}"
    if cmp and data["prior"].get("label"):
        period += (
            f" · compared with {data['prior']['start_date']} — "
            f"{data['prior']['end_date']}"
        )
    return {
        "title": "Statement of Activities",
        "period": period + _basis_words(data),
        "columns": columns,
        "rows": rows,
        "note": data.get("basis_note"),
    }


@router.get("/statement-of-activities/pdf")
def statement_of_activities_pdf(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    compare: str = Query(default=None),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
):
    start_date, end_date = _period(db, start_date, end_date)
    data = _soa(db, start_date, end_date, compare, basis)
    return _pdf_response(
        [_soa_section(data)],
        db,
        f"statement-of-activities_{start_date}_{end_date}.pdf",
    )


@router.get("/statement-of-activities/csv")
def statement_of_activities_csv(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    compare: str = Query(default=None),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
):
    start_date, end_date = _period(db, start_date, end_date)
    data = _soa(db, start_date, end_date, compare, basis)
    return _csv_response(
        svc.activities_csv(data),
        f"statement-of-activities_{start_date}_{end_date}.csv",
    )


# ── Fund balances ────────────────────────────────────────────────────────


@router.get("/fund-balances")
def fund_balances(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    start_date, end_date = _period(db, start_date, end_date)
    return svc.fund_balances(db, start_date, end_date)


def _funds_section(data: dict) -> dict:
    keys = (
        "beginning",
        "contributions",
        "expenses",
        "releases",
        "ending",
        "unreleased",
    )
    rows = [
        {"cells": [f["class_name"]] + [_money(f[k]) for k in keys]}
        for f in data["funds"]
    ]
    if data["unassigned"]:
        u = data["unassigned"]
        rows.append({"cells": [u["class_name"]] + [_money(u[k]) for k in keys]})
    rows.append(
        {
            "cells": ["Total"] + [_money(data["totals"][k]) for k in keys],
            "style": "grand-total",
        }
    )
    return {
        "title": "Fund Balances (With Donor Restrictions)",
        "period": f"{data['start_date']} — {data['end_date']}",
        "columns": [
            "Fund",
            "Beginning",
            "Contributions",
            "Spent",
            "Released",
            "Ending",
            "Unreleased",
        ],
        "rows": rows,
    }


@router.get("/fund-balances/pdf")
def fund_balances_pdf(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    start_date, end_date = _period(db, start_date, end_date)
    data = svc.fund_balances(db, start_date, end_date)
    return _pdf_response(
        [_funds_section(data)], db, f"fund-balances_{start_date}_{end_date}.pdf"
    )


@router.get("/fund-balances/csv")
def fund_balances_csv(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    start_date, end_date = _period(db, start_date, end_date)
    data = svc.fund_balances(db, start_date, end_date)
    return _csv_response(
        svc.fund_balances_csv(data), f"fund-balances_{start_date}_{end_date}.csv"
    )


# ── Statement of Functional Expenses ─────────────────────────────────────


@router.get("/functional-expenses")
def functional_expenses(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    compare: str = Query(
        default=None, description="prior_year adds last year's column"
    ),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
):
    start_date, end_date = _period(db, start_date, end_date)
    return _sfe(db, start_date, end_date, compare, basis)


def _sfe_section(data: dict, numbered: bool = True) -> dict:
    keys = ("total", "program", "management", "fundraising", "unassigned")
    cmp = data.get("compare") == "prior_year"

    def extra(r):
        if not cmp:
            return []
        return [_money(r.get("prior_total", 0)), _money(r.get("change", 0))]

    rows = [
        {
            "cells": [
                account_label(r["account_number"], r["account_name"], numbered, " ")
            ]
            + [_money(r[k]) for k in keys]
            + extra(r)
        }
        for r in data["rows"]
    ]
    pt = data.get("prior", {}).get("totals", {}) if cmp else {}
    total_extra = (
        [
            _money(pt.get("total", 0)),
            _money(
                Decimal(str(data["totals"]["total"])) - Decimal(str(pt.get("total", 0)))
            ),
        ]
        if cmp
        else []
    )
    rows.append(
        {
            "cells": ["Total"]
            + [_money(data["totals"][k]) for k in keys]
            + total_extra,
            "style": "grand-total",
        }
    )
    if data["programs"]:
        rows.append(
            {
                "cells": ["Program services by program", "", "", "", "", ""],
                "style": "subtotal",
            }
        )
        for p in data["programs"]:
            rows.append(
                {"cells": [f"  {p['class_name']}", "", _money(p["amount"]), "", "", ""]}
            )
    columns = ["Expense", "Total", "Program", "Management", "Fundraising", "Unassigned"]
    if cmp:
        columns += [f"Prior year ({data['prior']['start_date'][:4]})", "Change"]
    return {
        "title": "Statement of Functional Expenses",
        "period": f"{data['start_date']} — {data['end_date']}" + _basis_words(data),
        "columns": columns,
        "rows": rows,
        "note": data.get("basis_note"),
    }


@router.get("/functional-expenses/pdf")
def functional_expenses_pdf(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    compare: str = Query(default=None),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
):
    start_date, end_date = _period(db, start_date, end_date)
    data = _sfe(db, start_date, end_date, compare, basis)
    return _pdf_response(
        [_sfe_section(data, use_account_numbers(db))],
        db,
        f"functional-expenses_{start_date}_{end_date}.pdf",
    )


@router.get("/functional-expenses/csv")
def functional_expenses_csv(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    compare: str = Query(default=None),
    db: Session = Depends(get_db),
    basis: str = _BASIS_QUERY,
):
    start_date, end_date = _period(db, start_date, end_date)
    data = _sfe(db, start_date, end_date, compare, basis)
    return _csv_response(
        svc.functional_expenses_csv(data),
        f"functional-expenses_{start_date}_{end_date}.csv",
    )


def nonprofit_statement_sections(
    db: Session,
    start: date,
    end: date,
    basis: str = "accrual",
    prior: tuple[date, date] | None = None,
    label: str = "",
) -> list[dict]:
    """The statements pack in nonprofit words: Activities + Financial
    Position (used by the pack endpoint when company_type is nonprofit).
    With `prior` (the Financial Statements Pack's comparison, #1459) the
    Activities beside that period's and the Financial Position beside its
    end date's, the column headed `label`."""
    if prior is None:
        return [
            _soa_section(svc.statement_of_activities(db, start, end, basis)),
            _sofp_section(svc.statement_of_financial_position(db, end, basis)),
        ]
    activities = svc.statement_of_activities_compared(db, start, end, basis, prior)
    activities["prior"]["label"] = label
    return [
        _soa_section(activities, show_changes=False),
        _sofp_section(
            svc.statement_of_financial_position(db, end, basis),
            svc.statement_of_financial_position(db, prior[1], basis),
            label,
        ),
    ]
