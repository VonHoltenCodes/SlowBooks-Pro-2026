# ============================================================================
# Books Check (#893): every subledger beside its control account, as of a
# date, on screen (JSON), as a PDF on the report theme and as a spreadsheet.
# The figures are app/services/books_check.py's.
# ============================================================================

import io
from datetime import date

from fastapi import Depends, Query, Request
from sqlalchemy.orm import Session

from app.database import get_db
from app.routes._helpers import refuse_unknown_filters
from app.routes.reports._router import router
from app.services.books_check import books_check

_AS_OF = Query(default=None, description="The date the books are checked as of")

RESULT_WORDS = {
    "pass": "PASS",
    "difference": "Difference",
    "not_checked": "Not checked",
}
# a problem row with no money in it (#1456: an account of the wrong type)
NEEDS_A_LOOK = "Needs a look"


def _result_words(row: dict) -> str:
    if row["status"] == "difference" and row["difference"] is None:
        return NEEDS_A_LOOK
    return RESULT_WORDS[row["status"]]


def _figure(value) -> str:
    from app.routes.reports.financial import _money

    return "" if value is None else _money(value)


def _document_words(doc: dict) -> str:
    # the window's words for the document (#928), never its code
    from app.services.books_check import document_words

    kind = doc.get("type_label") or document_words(doc["type"])
    number = f" {doc['number']}" if doc.get("number") else ""
    return f"{kind}{number}: {doc['why']}"


@router.get("/books-check", dependencies=[Depends(refuse_unknown_filters)])
def books_check_report(as_of: date = _AS_OF, db: Session = Depends(get_db)):
    """Books Check (#893): a row per subledger and its control account as of
    `as_of` (today when omitted) — the subledger's figure, the ledger's, the
    difference, PASS or a difference, a sentence, and the documents behind a
    difference — then the journal's own checks. Accrual basis."""
    return books_check(db, as_of)


# ── what the update from an older version corrected (#1843) ──────────────


@router.get("/books-check/update")
def books_check_update(request: Request, db: Session = Depends(get_db)):
    """What the update from an older version corrected in these books:
    `version`, `at`, `changed` (how many documents, accounts and items) and
    `paid_with_nothing_behind`, those of them stored as paid with no payment
    or credit on record; `items` is how many are items. `changed` is 0 when
    nothing was out of step. `starting_quantities` is how many items had a
    starting quantity from before 2.27.0 recorded as a stock movement, with no
    change to their count, and `counts_put_back` how many items had a count
    that 2.34.0 lowered put back; `about_items` says both in sentences.
    `notice` is true until an administrator has read it."""
    from app.routes.backups import _signed_in_admin
    from app.services import realign

    found = realign.record(db) or {}
    return {
        "version": found.get("version"),
        "at": found.get("at"),
        "changed": found.get("changed", 0),
        "paid_with_nothing_behind": found.get("paid_with_nothing_behind", 0),
        "items": found.get("items", 0),
        "starting_quantities": found.get(realign.RECORDED, 0),
        "counts_put_back": found.get(realign.PUT_BACK, 0),
        "about_items": [
            said
            for said in (
                *realign.about_items(found),
                realign.about_starting_quantities(found),
            )
            if said
        ],
        "notice": bool(found) and not found["seen"] and _signed_in_admin(request),
    }


@router.get("/books-check/update/changes")
def books_check_update_changes(
    paid_with_nothing_behind: bool = Query(
        default=False, description="Those stored as paid with no payment on record"
    ),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=200, ge=1, le=1000),
    db: Session = Depends(get_db),
):
    """The documents, accounts and items the update corrected, each with the
    figures that moved: what it said (`was`) and what it says (`now`). An
    item's count that a later update put back carries a `note` saying so."""
    from app.services import realign

    found = realign.record(db)
    if found is None:
        return []
    return realign.changes(db, found, paid_with_nothing_behind, skip, limit)


@router.post("/books-check/update/seen")
def books_check_update_seen(request: Request, db: Session = Depends(get_db)):
    """An administrator has read the notice: it is not shown again. The list
    stays on Books Check."""
    from app.routes.backups import _require_signed_in_admin
    from app.services import realign

    _require_signed_in_admin(request)
    realign.seen(db)
    return {"notice": False}


def _sections(data: dict, company_type_terms=None) -> list[dict]:
    # the rows arrive in the company's words already (#933, #944, #950)
    rows = []
    for r in data["rows"]:
        rows.append(
            {
                "cells": [
                    r["name"],
                    _result_words(r),
                    _figure(r["subledger"]),
                    _figure(r["control"]),
                    "" if r["status"] != "difference" else _figure(r["difference"]),
                ],
                "style": "subtotal",
            }
        )
        rows.append(
            {"cells": [r["sentence"], "", "", "", ""], "indent": 1, "style": "detail"}
        )
        for doc in r["documents"]:
            rows.append(
                {
                    "cells": [
                        _document_words(doc),  # already in the company's words (#950)
                        "",
                        "",
                        "",
                        _figure(doc["amount"]),
                    ],
                    "indent": 2,
                }
            )
        if r["more_documents"]:
            rows.append(
                {
                    "cells": [f"… and {r['more_documents']} more", "", "", "", ""],
                    "indent": 2,
                }
            )
    return [
        {
            "title": "Books Check",
            "period": f"As of {data['as_of']} (accrual basis)",
            "columns": [
                "Check",
                "Result",
                "Subledger",
                "Control account",
                "Difference",
            ],
            "text_columns": 2,
            "rows": rows,
            "note": data["summary"],
        }
    ]


@router.get("/books-check/pdf", dependencies=[Depends(refuse_unknown_filters)])
def books_check_pdf(as_of: date = _AS_OF, db: Session = Depends(get_db)):
    """Books Check as a PDF on the report theme: every row, its sentence and
    the documents behind a difference."""
    from app.routes.reports.financial import _pdf_response
    from app.services.terminology import terms_from_db

    data = books_check(db, as_of)
    return _pdf_response(
        _sections(data, terms_from_db(db)), db, f"books-check_{data['as_of']}.pdf"
    )


def books_check_csv(data: dict, company: str) -> str:
    """Check | Result | Subledger | Control account | Difference | Sentence,
    a row per check, then a row per document behind a difference (Document
    | Number | Amount | Why)."""
    from app.services.csv_export import _SafeWriter
    from app.services.ledger_exports import _money, _preamble

    out = io.StringIO()
    w = _SafeWriter(out)
    _preamble(w, company, "Books Check", f"As of {data['as_of']} (accrual basis)")
    w.writerow(
        ["Check", "Result", "Subledger", "Control account", "Difference", "Sentence"]
    )
    for r in data["rows"]:
        w.writerow(
            [
                r["name"],
                _result_words(r),
                "" if r["subledger"] is None else _money(r["subledger"]),
                "" if r["control"] is None else _money(r["control"]),
                "" if r["difference"] is None else _money(r["difference"]),
                r["sentence"],
            ]
        )
    from app.services.books_check import document_words

    documents = [(r, d) for r in data["rows"] for d in r["documents"]]
    if documents:
        w.writerow([])
        w.writerow(["Check", "Document", "Number", "Amount", "Why"])
        for r, d in documents:
            w.writerow(
                [
                    r["name"],
                    d.get("type_label") or document_words(d["type"]),
                    d["number"],
                    "" if d["amount"] is None else _money(d["amount"]),
                    d["why"],
                ]
            )
    w.writerow([])
    w.writerow([data["summary"]])
    return out.getvalue()


@router.get("/books-check/csv", dependencies=[Depends(refuse_unknown_filters)])
def books_check_csv_route(
    request: Request, as_of: date = _AS_OF, db: Session = Depends(get_db)
):
    """Books Check as a spreadsheet: a row per check, then the documents."""
    from app.routes.reports.financial import _company_name, _csv_download

    data = books_check(db, as_of)
    return _csv_download(
        books_check_csv(data, _company_name(db)),
        f"books-check_{data['as_of']}.csv",
        request,
    )
