# ============================================================================
# Unbilled Job Costs (#1206): the costs marked billable to a job and not yet
# on an invoice, per customer and job. Every company type that uses jobs.
# ============================================================================

import io
import re
from datetime import date
from typing import Annotated, Optional

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._helpers import refuse_unknown_filters
from app.routes.reports._router import router
from app.routes.reports.financial import _company_name, _csv_download, _pdf_response
from app.schemas.common import BIGINT_MAX, BIGINT_MIN
from app.services import job_cost_billing
from app.services.csv_export import _SafeWriter
from app.services.ledger_exports import _money, _pdf_money, _preamble
from app.services.terminology import Terms, terms_from_db

_JOB_Q = Annotated[
    Optional[int], Query(description="Only this job", ge=BIGINT_MIN, le=BIGINT_MAX)
]
_CUST_Q = Annotated[
    Optional[int],
    Query(description="Only this customer's jobs", ge=BIGINT_MIN, le=BIGINT_MAX),
]
_AS_OF_Q = Annotated[
    Optional[date],
    Query(
        description="Costs dated on or before this day, against the "
        "invoices dated on or before it. Left out: every cost, against "
        "every invoice."
    ),
]
_INVOICE_Q = Annotated[
    Optional[int],
    Query(
        description="Count what this invoice bills as not yet billed: the "
        "reading its own editor needs.",
        ge=BIGINT_MIN,
        le=BIGINT_MAX,
    ),
]

TITLE = "Unbilled Job Costs"
COLUMNS = [
    "Date",
    "Vendor",
    "Document",
    "Account",
    "Memo",
    "Cost",
    "Billed",
    "Unbilled",
]


def _period(data: dict) -> str:
    return f"As of {data['as_of']}" if data["as_of"] else "All dates"


def _document(cost: dict) -> str:
    paid = job_cost_billing.PAID_KINDS.get(cost["source"])
    kind = paid.word if paid is not None else "Bill"
    return f"{kind} {cost['number']}".strip()


def _job_heading(job: dict) -> str:
    return f"{job['customer_name']}: {job['job_name']}"


def _sections(data: dict, t: Terms) -> list[dict]:
    rows = []
    for job in data["jobs"]:
        heading = _job_heading(job)
        rows.append(
            {"cells": [heading] + [""] * (len(COLUMNS) - 1), "style": "subtotal"}
        )
        for c in job["costs"]:
            rows.append(
                {
                    "cells": [
                        c["date"].isoformat(),
                        c["vendor_name"],
                        _document(c),
                        c["account_name"],
                        c["description"],
                        _pdf_money(c["amount"]),
                        _pdf_money(c["billed"]),
                        _pdf_money(c["unbilled"]),
                    ]
                }
            )
        rows.append(
            {
                "cells": [f"Total {heading}", "", "", "", ""]
                + [_pdf_money(job[k]) for k in ("amount", "billed", "unbilled")],
                "style": "subtotal",
            }
        )
    rows.append(
        {
            "cells": ["Grand total", "", "", "", ""]
            + [
                _pdf_money(data[k])
                for k in ("total_amount", "total_billed", "total_unbilled")
            ],
            "style": "grand-total",
        }
    )
    return [
        {
            "title": t.text(TITLE),
            "period": _period(data),
            "columns": COLUMNS,
            "text_columns": 5,
            "rows": rows,
        }
    ]


def _csv(data: dict, company: str, t: Terms) -> str:
    out = io.StringIO()
    w = _SafeWriter(out)
    _preamble(w, company, t.text(TITLE), _period(data))
    w.writerow([t.text("Customer"), t.text("Job")] + COLUMNS)
    for job in data["jobs"]:
        for c in job["costs"]:
            w.writerow(
                [
                    job["customer_name"],
                    job["job_name"],
                    c["date"].isoformat(),
                    c["vendor_name"],
                    _document(c),
                    c["account_name"],
                    c["description"],
                    _money(c["amount"]),
                    _money(c["billed"]),
                    _money(c["unbilled"]),
                ]
            )
        w.writerow(
            [job["customer_name"], job["job_name"], f"Total {_job_heading(job)}"]
            + [""] * 4
            + [_money(job[k]) for k in ("amount", "billed", "unbilled")]
        )
    w.writerow(
        ["", "", "Grand total"]
        + [""] * 4
        + [_money(data[k]) for k in ("total_amount", "total_billed", "total_unbilled")]
    )
    return out.getvalue()


def _filename(data: dict, ext: str, t: Terms) -> str:
    """unbilled-job-costs_… for a business, unbilled-grant-costs_… for a
    nonprofit: the report's name in the company's words."""
    slug = re.sub(r"[^a-z0-9]+", "-", t.text(TITLE).lower()).strip("-")
    return f"{slug}_{data['as_of'] or 'all'}.{ext}"


@router.get("/unbilled-job-costs", dependencies=[Depends(refuse_unknown_filters)])
def unbilled_job_costs(
    db: Session = Depends(get_db),
    as_of: _AS_OF_Q = None,
    customer_id: _CUST_Q = None,
    job_id: _JOB_Q = None,
    invoice_id: _INVOICE_Q = None,
):
    """Unbilled Job Costs (#1206): per customer and job, the bill lines,
    expense lines and card charges marked billable that still have something to bill, each
    with its cost, what is billed and what is left, with a total per job
    and a grand total. A job with nothing waiting is left out. Each cost
    carries the id an invoice line names it by (`bill_line_id` or
    `transaction_line_id`)."""
    return job_cost_billing.unbilled_report(
        db,
        customer_id=customer_id,
        job_id=job_id,
        as_of=as_of,
        exclude_invoice_id=invoice_id,
    )


@router.get("/unbilled-job-costs/pdf", dependencies=[Depends(refuse_unknown_filters)])
def unbilled_job_costs_pdf(
    db: Session = Depends(get_db),
    as_of: _AS_OF_Q = None,
    customer_id: _CUST_Q = None,
    job_id: _JOB_Q = None,
):
    data = job_cost_billing.unbilled_report(
        db, customer_id=customer_id, job_id=job_id, as_of=as_of
    )
    t = terms_from_db(db)
    return _pdf_response(
        _sections(data, t), db, _filename(data, "pdf", t), landscape=True
    )


@router.get("/unbilled-job-costs/csv", dependencies=[Depends(refuse_unknown_filters)])
def unbilled_job_costs_csv(
    request: Request,
    db: Session = Depends(get_db),
    as_of: _AS_OF_Q = None,
    customer_id: _CUST_Q = None,
    job_id: _JOB_Q = None,
):
    data = job_cost_billing.unbilled_report(
        db, customer_id=customer_id, job_id=job_id, as_of=as_of
    )
    t = terms_from_db(db)
    return _csv_download(
        _csv(data, _company_name(db), t), _filename(data, "csv", t), request
    )
