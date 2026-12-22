"""The Brokerage reports (#1696), each as JSON, a PDF (and its Print page) and
a CSV. A real estate company's, and an administrator's:
app.main's role gate covers /api/reports/brokerage-*, as it does /api/brokerage.

The figures are in app/services/brokerage_reports.py, every report in one
shape, so the three outputs are made here once for all of them."""

import functools
import inspect
import io
from datetime import date
from typing import Annotated, Callable, Literal, Optional

from fastapi import Depends, HTTPException, Query, Request
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app import PRODUCT_NAME
from app.database import get_db
from app.routes._helpers import refuse_unknown_filters
from app.routes.reports._router import router
from app.routes.reports.construction import _csv_cell, _pdf_cell
from app.routes.reports.financial import (
    _company_name,
    _csv_download,
    _period,
)
from app.schemas.common import BIGINT_MAX
from app.services import brokerage_reports as reports
from app.services import trust_rules
from app.services.bank_register import date_text
from app.services.csv_export import _SafeWriter
from app.services.ledger_exports import _preamble
from app.services.payroll_documents import employer_block
from app.services.pdf_service import _render, render_pdf
from app.services.settings_service import get_all_settings
from app.services.trust_rules.records import Ask


def _brokerage_only(db: Session = Depends(get_db)) -> None:
    """These reports are a real estate company's. With Brokerage turned off
    they leave the window and still answer, as any area's records do."""
    from app.services.terminology import terms_from_db

    if not terms_from_db(db).is_real_estate:
        raise HTTPException(
            status_code=409,
            detail="This report is for real estate companies. Set Company Type to "
            "Real Estate under Settings → Company to use it.",
        )


_DEPS = [Depends(refuse_unknown_filters), Depends(_brokerage_only)]
_ID = functools.partial(Query, ge=1, le=BIGINT_MAX)
_ACCOUNT_Q = Annotated[
    Optional[int], _ID(description="The trust account; omit for the first by name")
]


# ── the three outputs ──────────────────────────────────────────────────────


def _cells(row: dict, columns: list[dict], cell: Callable) -> list:
    return [cell(row.get(c["key"]), c["kind"]) for c in columns]


def _printed(value, kind: str) -> str:
    if kind == "date":
        try:
            return date_text(date.fromisoformat(value)) if value else ""
        except ValueError:
            return value  # "Total", in a date column
    return _pdf_cell(value, kind)


def _grid(section: dict) -> list[dict]:
    """A section's rows as printed, its total last."""
    cols = section["columns"]
    rows = [
        {"cells": _cells(r, cols, _printed), "style": r.get("style") or ""}
        for r in section["rows"]
    ]
    if section["total"] and section["rows"]:
        rows.append(
            {"cells": _cells(section["total"], cols, _printed), "style": "total"}
        )
    return rows


_FIGURES = ("money", "int", "num")


def _widths(columns: list[dict], landscape: bool) -> list[float]:
    """Fixed shares of the sheet, so a long name never moves a figure: each
    figure and date the same, the words the rest."""
    fixed = {"money": 15.0, "date": 14.0, "int": 8.0, "num": 8.0}
    if landscape:
        fixed = {"money": 10.5, "date": 8.5, "int": 6.0, "num": 6.0}
    left = 100 - sum(fixed.get(c["kind"], 0) for c in columns)
    words = sum(1 for c in columns if c["kind"] not in fixed) or 1
    return [round(fixed.get(c["kind"], left / words), 2) for c in columns]


def _pdf(db: Session, data: dict, name: str) -> Response:
    heading, _, subject = data["title"].partition(": ")
    landscape = max(len(s["columns"]) for s in data["sections"]) > 7
    html = _render(
        "brokerage_report.html",
        get_all_settings(db),
        data=data,
        heading=heading,
        subject=subject,
        landscape=landscape,
        tables=[
            {
                "title": s["title"],
                "columns": [
                    {**c, "right": c["kind"] in _FIGURES} for c in s["columns"]
                ],
                "widths": _widths(s["columns"], landscape),
                "rows": _grid(s),
                "empty": s["empty"],
                # a heading over the tables of one kind, where it changes
                "group": s.get("group") if s.get("group") != before else None,
                "notes": s.get("notes", []),
            }
            for before, s in zip(
                [None, *(s.get("group") for s in data["sections"])], data["sections"]
            )
        ],
        employer=employer_block(db),
        prepared=date.today(),
        product_name=PRODUCT_NAME,
    )
    return Response(
        content=render_pdf(html),
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{name}.pdf"'},
    )


def _csv(db: Session, data: dict) -> str:
    out = io.StringIO()
    w = _SafeWriter(out)
    _preamble(w, _company_name(db), data["title"], data["period"])
    for note in data.get("notes", []):
        w.writerow([note])
    group = None
    for n, s in enumerate(data["sections"]):
        if n:
            w.writerow([])
        if s.get("group") not in (None, group):
            group = s["group"]
            w.writerow([group])
        if len(data["sections"]) > 1:
            w.writerow([s["title"]])
        for note in s.get("notes", []):
            w.writerow([note])
        w.writerow([c["label"] for c in s["columns"]])
        for row in s["rows"]:
            w.writerow(_cells(row, s["columns"], _csv_cell))
        if s["total"] and s["rows"]:
            w.writerow(_cells(s["total"], s["columns"], _csv_cell))
    return out.getvalue()


def _name(slug: str, data: dict) -> str:
    days = [data.get("start_date"), data.get("end_date"), data.get("as_of")]
    return "_".join([slug, *(d for d in days if d)])


def _report(slug: str, printed: Optional[Callable] = None):
    """Register a report at /{slug}, with /pdf and /csv beside it that take
    the same query and print the same figures. ``printed`` makes the PDF's
    own when it says something the screen does not."""

    def add(fn):
        path = f"/{slug}"
        router.add_api_route(path, fn, methods=["GET"], dependencies=_DEPS)

        @functools.wraps(fn)
        def pdf(**query):
            data = (printed or fn)(**query)
            return _pdf(query["db"], data, _name(slug, data))

        def csv(request: Request, **query):
            data = fn(**query)
            return _csv_download(
                _csv(query["db"], data), f"{_name(slug, data)}.csv", request
            )

        asked = inspect.signature(fn).parameters.values()
        csv.__signature__ = inspect.Signature(
            [
                inspect.Parameter(
                    "request",
                    inspect.Parameter.POSITIONAL_OR_KEYWORD,
                    annotation=Request,
                ),
                *asked,
            ]
        )
        pdf.__doc__ = csv.__doc__ = fn.__doc__
        for kind, endpoint in (("pdf", pdf), ("csv", csv)):
            endpoint.__name__ = f"{fn.__name__}_{kind}"
            router.add_api_route(
                f"{path}/{kind}",
                endpoint,
                methods=["GET"],
                name=endpoint.__name__,
                dependencies=_DEPS,
            )
        return fn

    return add


# ── the reports ────────────────────────────────────────────────────────────


@_report("brokerage-agents")
def brokerage_agents(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    """Agent production: each agent's sides, volume and commission earned on
    the deals closed in the period, the company's share of them, and where the
    agent stands toward the plan's cap on the last day."""
    return reports.production(db, *_period(db, start_date, end_date))


@_report("brokerage-pending")
def brokerage_pending(db: Session = Depends(get_db)):
    """Pending closings by the day they are expected, with the commission and
    the company's share each would bring."""
    return reports.pending(db)


@_report("brokerage-sources")
def brokerage_sources(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    by: Annotated[
        Literal["lead_source", "office"],
        Query(description="lead_source or office"),
    ] = "lead_source",
    db: Session = Depends(get_db),
):
    """Commission on the deals closed in the period, by lead source or by
    office."""
    return reports.by_source(db, *_period(db, start_date, end_date), by)


@_report("brokerage-agent-statement")
def brokerage_agent_statement(
    agent_id: Annotated[int, _ID(description="The agent")],
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    """One agent's commissions, charges and payments for a period, and what
    each still owes the other at the end of it."""
    return reports.agent_statement(db, agent_id, *_period(db, start_date, end_date))


@_report("brokerage-earnest-money")
def brokerage_earnest_money(
    as_of: date = Query(default=None), db: Session = Depends(get_db)
):
    """Earnest money held on a day, holder by holder: this brokerage's trust
    accounts and everyone else who holds some."""
    return reports.earnest_money(db, as_of or date.today())


@_report("brokerage-trust-balances")
def brokerage_trust_balances(
    as_of: date = Query(default=None),
    account_id: _ACCOUNT_Q = None,
    include_zero: Annotated[
        bool, Query(description="List deals whose ledger is back to zero too")
    ] = False,
    db: Session = Depends(get_db),
):
    """Every deal's balance in a trust account on a day."""
    return reports.trust_balances(db, as_of or date.today(), account_id, include_zero)


@_report("brokerage-trust-ledger")
def brokerage_trust_ledger(
    deal_id: Annotated[int, _ID(description="The deal")],
    db: Session = Depends(get_db),
):
    """One deal's trust ledger: every receipt and payment, with a running
    balance."""
    return reports.trust_ledger(db, deal_id)


@_report("brokerage-trust-reconciliation")
def brokerage_trust_reconciliation(
    account_id: _ACCOUNT_Q = None,
    as_of: date = Query(default=None),
    db: Session = Depends(get_db),
):
    """The three-way reconciliation of a trust account: the bank statement
    from its last completed bank reconciliation, the books and the total of
    the deals' ledgers on that day, with each difference explained row by
    row."""
    return reports.three_way(db, account_id, as_of)


def _state_record(query: dict, full_numbers: bool = False) -> dict:
    db = query["db"]
    rule = trust_rules.rule_for(db)
    if rule is None:
        raise HTTPException(status_code=409, detail=trust_rules.not_added(db))
    record = next((r for r in rule.records if r.key == query["record"]), None)
    if record is None:
        raise HTTPException(
            status_code=404, detail=f"{rule.name}'s rule has no such record here."
        )
    start, end = None, None
    if "period" in record.takes:
        start, end = _period(db, query["start_date"], query["end_date"])
    data = record.build(
        db,
        Ask(
            account_id=query["account_id"],
            start=start,
            end=end,
            as_of=query["as_of"] or date.today(),
            full_numbers=full_numbers,
            context=trust_rules.context(db),
        ),
    )
    return {
        **data,
        "notes": [f"{rule.heading}: {record.cite}", *data.get("notes", [])],
    }


def _printed_record(**query) -> dict:
    return _state_record(query, query["full_numbers"])


@_report("brokerage-state-record", printed=_printed_record)
def brokerage_state_record(
    record: Annotated[
        Literal["journal", "ledgers", "reconciliation", "log"],
        Query(description="journal, ledgers, reconciliation or log"),
    ],
    account_id: _ACCOUNT_Q = None,
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    as_of: date = Query(default=None),
    full_numbers: Annotated[
        bool,
        Query(description="Print whole account numbers; the PDF only"),
    ] = False,
    db: Session = Depends(get_db),
):
    """A record the state's trust account rule requires, for the states whose
    rule is here: the journal and the ledgers of an account for a period, the
    reconciliation of its last statement, or the log of every account. Account
    numbers read as their last four; the PDF prints them whole when asked."""
    return _state_record(
        {
            "db": db,
            "record": record,
            "account_id": account_id,
            "start_date": start_date,
            "end_date": end_date,
            "as_of": as_of,
        }
    )
