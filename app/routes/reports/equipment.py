"""Equipment Earnings and Cost (#1568): per piece of equipment over a date
range, the hours charged to jobs, what it earned (its charge-out), what it
cost (bill lines coded to the unit, and its fixed asset's depreciation),
cost per hour and net; and, per unit, the lines behind its row. JSON, PDF
(and Print) and CSV like the other construction reports; construction mode
only.

The figures are in app/services/equipment_report.py."""

import io
from datetime import date
from typing import Annotated, Optional

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._helpers import refuse_unknown_filters
from app.routes.reports._router import router
from app.routes.reports.construction import (
    _construction_only,
    _csv_cell,
    _pdf_cell,
    _text_columns,
)
from app.routes.reports.financial import (
    _company_name,
    _csv_download,
    _pdf_response,
    _period,
)
from app.services.csv_export import _SafeWriter
from app.services.equipment_report import (
    DETAIL_COLUMNS,
    equipment_detail,
    equipment_report,
)
from app.services.ledger_exports import _preamble

TITLE = "Equipment Earnings and Cost"

_DEPS = [Depends(refuse_unknown_filters), Depends(_construction_only)]
_EQ_Q = Annotated[
    Optional[int],
    Query(ge=1, description="One piece of equipment; omit for every unit"),
]
_INACTIVE_Q = Annotated[
    bool, Query(description="List inactive units with nothing in the range too")
]


def _report(db, start_date, end_date, equipment_id, include_inactive) -> dict:
    start_date, end_date = _period(db, start_date, end_date)
    return equipment_report(db, start_date, end_date, equipment_id, include_inactive)


@router.get("/equipment-earnings", dependencies=_DEPS)
def equipment_earnings_route(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
    equipment_id: _EQ_Q = None,
    include_inactive: _INACTIVE_Q = False,
):
    """Per unit: hours charged to jobs and what they earned (posted Job Cost
    Entry lines naming the unit), costs (journal lines coded to the unit on
    an expense or cost account), depreciation (its fixed asset's), total
    cost, cost per hour and net, for the range."""
    return _report(db, start_date, end_date, equipment_id, include_inactive)


@router.get("/equipment-earnings/detail", dependencies=_DEPS)
def equipment_earnings_detail_route(
    equipment_id: Annotated[int, Query(ge=1)],
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
):
    """The lines behind one unit's row, each with a link to its document:
    they add up to the row's hours, earned and total cost."""
    start_date, end_date = _period(db, start_date, end_date)
    return equipment_detail(db, equipment_id, start_date, end_date)


def _range(data: dict) -> str:
    return f"{data['start_date']} — {data['end_date']}"


def _sections(data: dict, detail: dict | None = None) -> list[dict]:
    cols = data["columns"]
    rows = [
        {"cells": [_pdf_cell(r[c["key"]], c["kind"]) for c in cols]}
        for r in data["rows"]
    ]
    t = data["totals"]
    rows.append(
        {
            "cells": ["", "Total", ""]
            + [_pdf_cell(t.get(c["key"]), c["kind"]) for c in cols[3:]],
            "style": "grand-total",
        }
    )
    sections = [
        {
            "title": TITLE,
            "period": _range(data),
            "columns": [c["label"] for c in cols],
            "text_columns": _text_columns(cols),
            "rows": rows,
        }
    ]
    if detail is not None:
        # one unit's report carries the lines behind its row
        u = detail["equipment"]
        lines = [
            {"cells": [_pdf_cell(ln[c["key"]], c["kind"]) for c in DETAIL_COLUMNS]}
            for ln in detail["lines"]
        ]
        lines.append(
            {
                "cells": [f"Total {u['name']}"]
                + [""] * (len(DETAIL_COLUMNS) - 4)
                + [
                    _pdf_cell(u["hours"], "num"),
                    _pdf_cell(u["earned"], "money"),
                    _pdf_cell(u["total_cost"], "money"),
                ],
                "style": "grand-total",
            }
        )
        sections.append(
            {
                "title": f"{u['name']}: the lines behind its row",
                "period": _range(data),
                "columns": [c["label"] for c in DETAIL_COLUMNS],
                "text_columns": _text_columns(DETAIL_COLUMNS),
                "rows": lines,
            }
        )
    return sections


def _csv(db, data: dict) -> str:
    """The units under one header, the total, then every line behind them
    under a header of its own (the unit first), so each figure can be traced
    to its document."""
    cols = data["columns"]
    out = io.StringIO()
    w = _SafeWriter(out)
    _preamble(w, _company_name(db), TITLE, _range(data))
    w.writerow([c["label"] for c in cols])
    for r in data["rows"]:
        w.writerow([_csv_cell(r[c["key"]], c["kind"]) for c in cols])
    t = data["totals"]
    w.writerow(
        ["", "Total", ""] + [_csv_cell(t.get(c["key"]), c["kind"]) for c in cols[3:]]
    )
    w.writerow([])
    w.writerow(["Equipment"] + [c["label"] for c in DETAIL_COLUMNS])
    start, end = date.fromisoformat(data["start_date"]), date.fromisoformat(
        data["end_date"]
    )
    for r in data["rows"]:
        detail = equipment_detail(db, r["equipment_id"], start, end)
        for ln in detail["lines"]:
            w.writerow(
                [r["name"]]
                + [_csv_cell(ln[c["key"]], c["kind"]) for c in DETAIL_COLUMNS]
            )
    return out.getvalue()


@router.get("/equipment-earnings/pdf", dependencies=_DEPS)
def equipment_earnings_pdf(
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
    equipment_id: _EQ_Q = None,
    include_inactive: _INACTIVE_Q = False,
):
    data = _report(db, start_date, end_date, equipment_id, include_inactive)
    detail = None
    if equipment_id is not None:
        detail = equipment_detail(
            db,
            equipment_id,
            date.fromisoformat(data["start_date"]),
            date.fromisoformat(data["end_date"]),
        )
    return _pdf_response(
        _sections(data, detail),
        db,
        f"equipment-earnings_{data['start_date']}_{data['end_date']}.pdf",
        landscape=True,
    )


@router.get("/equipment-earnings/csv", dependencies=_DEPS)
def equipment_earnings_csv(
    request: Request,
    start_date: date = Query(default=None),
    end_date: date = Query(default=None),
    db: Session = Depends(get_db),
    equipment_id: _EQ_Q = None,
    include_inactive: _INACTIVE_Q = False,
):
    data = _report(db, start_date, end_date, equipment_id, include_inactive)
    return _csv_download(
        _csv(db, data),
        f"equipment-earnings_{data['start_date']}_{data['end_date']}.csv",
        request,
    )
