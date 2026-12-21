"""Pending Change Order Log (#1570): potential and owner change orders priced
but not yet approved, per job and across jobs, with who each went to and
when, its status, cost estimate and proposed price, and each job's pending
total with the contract if all were approved. JSON, PDF (and Print) and CSV
like the other construction reports; construction mode only.

The figures are in app/services/pending_co_log.py."""

import io
from datetime import date

from fastapi import Depends, HTTPException, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._helpers import refuse_unknown_filters
from app.routes.reports._router import router
from app.routes.reports.construction import (
    _CLOSED_Q,
    _CUST_Q,
    _JOB_Q,
    _STATUS_Q,
    _check_job_status,
    _construction_only,
    _csv_cell,
    _pdf_cell,
    _text_columns,
)
from app.routes.reports.financial import _company_name, _csv_download, _pdf_response
from app.services.csv_export import _SafeWriter
from app.services.ledger_exports import _money, _pdf_money, _preamble
from app.services.pending_co_log import LOG_STATUSES, pending_change_order_log

TITLE = "Pending Change Order Log"

_DEPS = [Depends(refuse_unknown_filters), Depends(_construction_only)]


def _log(db, as_of, job_id, customer_id, status, include_closed, log_status) -> dict:
    _check_job_status(status)
    if log_status not in LOG_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=f"log_status must be one of {', '.join(LOG_STATUSES)}.",
        )
    return pending_change_order_log(
        db, as_of, job_id, customer_id, status, include_closed, log_status
    )


_LOG_STATUS_Q = Query(
    "open",
    description="open (draft or pending, the default), one status, or all",
)


@router.get("/pending-change-order-log", dependencies=_DEPS)
def pending_change_order_log_route(
    as_of: date = Query(default=None),
    db: Session = Depends(get_db),
    job_id: _JOB_Q = None,
    customer_id: _CUST_Q = None,
    status: _STATUS_Q = None,
    include_closed: _CLOSED_Q = False,
    log_status: str = _LOG_STATUS_Q,
):
    """Per job, the potential and owner change orders dated by `as_of` whose
    status today is `log_status`: number, date, kind, title, sent to and on,
    status, the change order a promoted one became, notes, cost estimate and
    proposed price; the job's pending count, cost and price and the contract
    if all were approved. Pending items post nothing."""
    return _log(db, as_of, job_id, customer_id, status, include_closed, log_status)


def _period(data: dict) -> str:
    shown = (
        "open (draft or pending)"
        if data["log_status"] == "open"
        else data["log_status"]
    )
    return f"As of {data['as_of']} · {shown}"


def _job_line(job: dict) -> str:
    p = job["pending"]
    words = f"{job['job_name']} — pending {p['count']}, {_pdf_money(p['price'])}"
    if p["contract"] is not None:
        words += (
            f" · contract {_pdf_money(p['contract'])}, if all approved "
            f"{_pdf_money(p['contract_if_all_approved'])}"
        )
    return words


def _sections(data: dict) -> list[dict]:
    cols = data["columns"]
    rows = []
    for job in data["jobs"]:
        rows.append(
            {"cells": [_job_line(job)] + [""] * (len(cols) - 1), "style": "subtotal"}
        )
        for r in job["rows"]:
            rows.append({"cells": [_pdf_cell(r[c["key"]], c["kind"]) for c in cols]})
    t = data["totals"]
    rows.append(
        {
            "cells": [
                f"Pending {t['pending_count']}: cost {_pdf_money(t['pending_cost'])},"
                f" proposed {_pdf_money(t['pending_price'])}"
            ]
            + [""] * (len(cols) - 1),
            "style": "grand-total",
        }
    )
    return [
        {
            "title": TITLE,
            "period": _period(data),
            "columns": [c["label"] for c in cols],
            "text_columns": _text_columns(cols),
            "rows": rows,
        }
    ]


def _csv(data: dict, company: str) -> str:
    """Every row under one header (job first), then each job's pending
    figures under a header of their own, then each row's lines (cost code,
    cost type, cost and price), so no figure sits under another column's
    name."""
    cols = data["export_columns"]
    out = io.StringIO()
    w = _SafeWriter(out)
    _preamble(w, company, TITLE, _period(data))
    w.writerow(["Job"] + [c["label"] for c in cols])
    for job in data["jobs"]:
        for r in job["rows"]:
            w.writerow(
                [job["job_name"]] + [_csv_cell(r[c["key"]], c["kind"]) for c in cols]
            )
    w.writerow([])
    w.writerow(
        [
            "Job",
            "Pending",
            "Pending cost estimate",
            "Pending proposed",
            "Contract",
            "Contract if all approved",
        ]
    )
    for job in data["jobs"]:
        p = job["pending"]
        w.writerow(
            [
                job["job_name"],
                p["count"],
                _money(p["cost"]),
                _money(p["price"]),
                _money(p["contract"]) if p["contract"] is not None else "",
                (
                    _money(p["contract_if_all_approved"])
                    if p["contract_if_all_approved"] is not None
                    else ""
                ),
            ]
        )
    w.writerow([])
    w.writerow(
        ["Job", "Number", "Cost code", "Cost type", "Line", "Cost estimate", "Proposed"]
    )
    for job in data["jobs"]:
        for r in job["rows"]:
            for ln in r["lines"]:
                w.writerow(
                    [
                        job["job_name"],
                        r["number"],
                        ln["cost_code"],
                        ln["cost_type"],
                        ln["description"],
                        _money(ln["cost"]),
                        _money(ln["price"]),
                    ]
                )
    t = data["totals"]
    w.writerow([])
    w.writerow(["Pending count", t["pending_count"]])
    w.writerow(["Pending cost estimate", _money(t["pending_cost"])])
    w.writerow(["Pending proposed", _money(t["pending_price"])])
    return out.getvalue()


@router.get("/pending-change-order-log/pdf", dependencies=_DEPS)
def pending_change_order_log_pdf(
    as_of: date = Query(default=None),
    db: Session = Depends(get_db),
    job_id: _JOB_Q = None,
    customer_id: _CUST_Q = None,
    status: _STATUS_Q = None,
    include_closed: _CLOSED_Q = False,
    log_status: str = _LOG_STATUS_Q,
):
    data = _log(db, as_of, job_id, customer_id, status, include_closed, log_status)
    return _pdf_response(
        _sections(data), db, "pending-change-order-log.pdf", landscape=True
    )


@router.get("/pending-change-order-log/csv", dependencies=_DEPS)
def pending_change_order_log_csv(
    request: Request,
    as_of: date = Query(default=None),
    db: Session = Depends(get_db),
    job_id: _JOB_Q = None,
    customer_id: _CUST_Q = None,
    status: _STATUS_Q = None,
    include_closed: _CLOSED_Q = False,
    log_status: str = _LOG_STATUS_Q,
):
    data = _log(db, as_of, job_id, customer_id, status, include_closed, log_status)
    return _csv_download(
        _csv(data, _company_name(db)), "pending-change-order-log.csv", request
    )
