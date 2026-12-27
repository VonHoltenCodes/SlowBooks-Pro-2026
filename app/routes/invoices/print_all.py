# ============================================================================
# Print all (#1007): the invoices the list shows, in one print preview.
#
# GET /api/invoices/print-preview?ids=1,2,3 draws each invoice with the same
# renderer as its own Print (render_invoice_html, the PDF's face) and puts
# them in one page, in the order asked, each starting on a page of its own.
# GET /api/invoices/pdf?ids=1,2,3 is the same run as one PDF: what a Mac
# prints for Print all, since a document's Print prints its PDF there
# (#1030), and a file to keep. Printing marks nothing as sent, so every
# reading role may print, as with one invoice's preview.
#
# Registered before crud's GET /{invoice_id}, which would otherwise take
# "print-preview" and "pdf" for an invoice id.
# ============================================================================

import re

from fastapi import Depends, HTTPException, Query
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.invoices import Invoice
from app.routes._print import print_html
from app.routes.invoices._router import router
from app.services.pdf_service import (
    GuardedPage,
    drop_guards,
    insert_guard,
    is_guarded,
    render_invoice_html,
    render_pdf,
)
from app.services.request_utils import content_disposition
from app.services.settings_service import get_all_settings as get_settings

MAX_INVOICES = 200

NONE_CHOSEN = "Choose at least one invoice to print."
NOT_IDS = "The invoices to print are given as their ids, separated by commas."
TOO_MANY = (
    f"Print all prints up to {MAX_INVOICES} invoices at a time. "
    "Narrow the list and print it in parts."
)

# Each invoice in a section of its own; every section after the first starts
# a new page. The totals box floats right; the footer, last in each section
# with clear: both, closes its floats, so no clearing block of the section's
# own can trail onto an empty sheet (#1030). The run has one head, the first
# invoice's, so a page header naming that invoice (#1035) would name it on
# every invoice's pages. The run's pages carry no header at all: a count of
# the run ("Page 2 of 3") headed the second customer's one-page invoice
# (the 2.33.3 gate), and an invoice printed with others is not a page of
# them. An invoice that runs past one page is headed with its number and
# page only when printed on its own.
_PAGE_STYLE = (
    "<style>.sb-print-doc+.sb-print-doc{page-break-before:always;break-before:page}"
    "@page{@top-center{content:none}}"
    "</style>"
)

_BODY_OPEN = re.compile(r"<body", re.I)
_BODY_CLOSE = re.compile(r"</body>", re.I)


def _body_inner(page: str) -> str | None:
    """What lies between the page's first <body ...> tag and its last
    </body>, or None when it has no such pair. Found with plain literal
    searches, so a page full of <body tags with no end costs one pass, not
    one pass per tag (the page may be a local template's, #1235)."""
    m = _BODY_OPEN.search(page)
    if m is None:
        return None
    start = page.find(">", m.end())
    if start < 0:
        return None
    end = None
    for close in _BODY_CLOSE.finditer(page, start + 1):
        end = close.start()
    return None if end is None else page[start + 1 : end]


def _parse_ids(ids: str) -> list[int]:
    parts = [p.strip() for p in (ids or "").split(",") if p.strip()]
    if not parts:
        raise HTTPException(status_code=400, detail=NONE_CHOSEN)
    if not all(p.isdigit() for p in parts):
        raise HTTPException(status_code=400, detail=NOT_IDS)
    seen: list[int] = []
    for p in parts:
        n = int(p)
        if n not in seen:
            seen.append(n)
    if len(seen) > MAX_INVOICES:
        raise HTTPException(status_code=400, detail=TOO_MANY)
    return seen


def combine_documents(pages: list[str]) -> str:
    """Several full HTML documents drawn from one template as one page: the
    first one's head, then each one's body in a section of its own."""
    # A page drawn by a local template carries our script policy (#1235,
    # pdf_service.guard_meta). It holds only in the head, so it is taken out
    # of every page and put once at the top of the combined one: any local
    # page in the run guards the whole run. Whether one is needed is the
    # renderer's own record (pdf_service.is_guarded), never the pages' text,
    # which a template's author or a document's data could forge either way;
    # and the tag put in is always ours, never one found in a page.
    guarded = any(map(is_guarded, pages))
    if guarded:
        pages = [drop_guards(page) for page in pages]
    first = pages[0]
    head_end = first.lower().find("<body")
    head = first[:head_end] if head_end >= 0 else ""
    if "</head>" in head:
        head = head.replace("</head>", _PAGE_STYLE + "</head>", 1)
    else:
        head += _PAGE_STYLE
    sections = []
    for page in pages:
        inner = _body_inner(page)
        if inner is None:
            inner = page
        sections.append(f'<section class="sb-print-doc">{inner}</section>')
    page = head + "<body>" + "".join(sections) + "</body></html>"
    if not guarded:
        return page
    # right after the run's doctype, which lies in the first page's head
    return GuardedPage(insert_guard(head) + page[len(head) :])


def _run(ids: str, db: Session) -> tuple[list, str]:
    """The invoices named in ``ids``, in that order, and the one page that
    draws them all."""
    wanted = _parse_ids(ids)
    found = {
        inv.id: inv for inv in db.query(Invoice).filter(Invoice.id.in_(wanted)).all()
    }
    if len(found) != len(wanted):
        raise HTTPException(status_code=404, detail="Invoice not found")
    company = get_settings(db)
    invoices = [found[i] for i in wanted]
    return invoices, combine_documents(
        [render_invoice_html(inv, company) for inv in invoices]
    )


@router.get("/print-preview")
def invoices_print_preview(ids: str = Query(default=""), db: Session = Depends(get_db)):
    """The invoices named in ``ids`` as one page for the print dialog, each
    on its own page(s), in the order given (#1007)."""
    _, page = _run(ids, db)
    return HTMLResponse(content=print_html(page))


@router.get("/pdf")
def invoices_pdf(ids: str = Query(default=""), db: Session = Depends(get_db)):
    """The invoices named in ``ids`` as one PDF, each on its own page(s), in
    the order given: Print all's PDF, which a Mac prints (#1030)."""
    invoices, page = _run(ids, db)
    numbers = [inv.invoice_number for inv in invoices]
    name = (
        f"Invoices_{numbers[0]}.pdf"
        if len(numbers) == 1
        else f"Invoices_{numbers[0]}_to_{numbers[-1]}.pdf"
    )
    return Response(
        content=render_pdf(page),
        media_type="application/pdf",
        headers={"Content-Disposition": content_disposition(name)},
    )
