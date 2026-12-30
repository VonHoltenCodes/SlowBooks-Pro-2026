# ============================================================================
# CSV Import/Export Routes — unified import/export center
# Feature 14: Combined with IIF into Import/Export Center
# ============================================================================

import csv as csv_mod
import io
import re
from datetime import date, datetime, time, timedelta
from pathlib import Path

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.responses import Response
from sqlalchemy.orm import Session

from app.database import get_db
from app.services import csv_export
from app.services.csv_export import (
    export_customers,
    export_vendors,
    export_items,
    export_invoices,
    export_accounts,
)
from app.services.csv_import import import_customers, import_vendors, import_items
from app.services.chart_import import import_chart
from app.services.column_fit import add_notes, fit_to_columns
from app.services.upload_limits import (
    MAX_IMPORT_BYTES,
    bounded_rows,
    open_workbook,
    read_in_worker,
    read_limited,
)
from app.services.request_utils import content_disposition
from app.services.terminology import said

router = APIRouter(prefix="/api/csv", tags=["csv"])

# Set by desktop_shim.js on every fetch() it makes on behalf of a same-origin
# link click. text/csv is browser-renderable, so a normal browser install
# (Docker/LAN, multiple users) keeps getting Content-Disposition: attachment
# for a direct download. The desktop shell needs the opposite: WebView2 (with
# ALLOW_DOWNLOADS on) intercepts an "attachment" response at the network
# layer as a native download even when the request came from the page's own
# fetch() rather than a real click -- the response never reaches the page's
# fetch() promise, which surfaces as a "Failed to fetch" error even though
# the server logs a normal 200. Serving "inline" instead lets that fetch()
# complete normally; the shim's own JS handles the actual save from there.
_DESKTOP_HEADER = "X-Slowbooks-Desktop"

# Excel on Windows reads a CSV in the machine's ANSI code page unless the
# file opens with a UTF-8 byte-order mark: "Bäckerei Müller & Söhne" came
# out as "BÃ¤ckerei MÃ¼ller & SÃ¶hne" (2.17.3 exploratory test, W-M14).
# Every CSV the app hands out — lists, ledger reports, nonprofit statements,
# analytics — goes through this one helper, so the mark is added here once.
# Our own importers read utf-8-sig, so a file exported here re-imports as is.
UTF8_BOM = "\ufeff"


def _csv_response(
    csv_data: str, filename: str, request: Request | None = None
) -> Response:
    desktop = request is not None and request.headers.get(_DESKTOP_HEADER)
    disposition = "inline" if desktop else "attachment"
    if not csv_data.startswith(UTF8_BOM):
        csv_data = UTF8_BOM + csv_data
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": content_disposition(filename, disposition)},
    )


@router.get("/export/customers")
def csv_export_customers(request: Request, db: Session = Depends(get_db)):
    csv_data = export_customers(db)
    return _csv_response(csv_data, "customers.csv", request)


@router.get("/export/classes")
def csv_export_classes(request: Request, db: Session = Depends(get_db)):
    return _csv_response(csv_export.export_classes(db), "classes.csv", request)


@router.get("/export/jobs")
def csv_export_jobs(request: Request, db: Session = Depends(get_db)):
    from app.services.terminology import terms_from_db

    # "grants.csv" on a nonprofit, as its Export Grants button reads
    filename = f"{terms_from_db(db).slug('Jobs')}.csv"
    return _csv_response(csv_export.export_jobs(db), filename, request)


@router.get("/export/bills")
def csv_export_bills(request: Request, db: Session = Depends(get_db)):
    return _csv_response(csv_export.export_bills(db), "bills.csv", request)


@router.get("/export/deposits")
def csv_export_deposits(request: Request, db: Session = Depends(get_db)):
    return _csv_response(csv_export.export_deposits(db), "deposits.csv", request)


@router.get("/export/sales-receipts")
def csv_export_sales_receipts(request: Request, db: Session = Depends(get_db)):
    return _csv_response(
        csv_export.export_sales_receipts(db), "sales_receipts.csv", request
    )


@router.get("/export/vendors")
def csv_export_vendors(request: Request, db: Session = Depends(get_db)):
    csv_data = export_vendors(db)
    return _csv_response(csv_data, "vendors.csv", request)


@router.get("/export/items")
def csv_export_items(request: Request, db: Session = Depends(get_db)):
    csv_data = export_items(db)
    return _csv_response(csv_data, "items.csv", request)


@router.get("/export/invoices")
def csv_export_invoices(
    request: Request,
    date_from: date = Query(default=None),
    date_to: date = Query(default=None),
    db: Session = Depends(get_db),
):
    csv_data = export_invoices(db, date_from, date_to)
    return _csv_response(csv_data, "invoices.csv", request)


@router.get("/export/employees")
def csv_export_employees(request: Request, db: Session = Depends(get_db)):
    """The Employees list as CSV (2.33.1), with each employee number. An
    administrator's, or a token allowed to run payroll: the list is HR's."""
    from app.routes._roles import may_run_payroll

    if not may_run_payroll(request):
        raise HTTPException(status_code=403, detail="Admin role required")
    return _csv_response(csv_export.export_employees(db), "employees.csv", request)


@router.get("/export/accounts")
def csv_export_accounts(request: Request, db: Session = Depends(get_db)):
    csv_data = export_accounts(db)
    return _csv_response(csv_data, "chart_of_accounts.csv", request)


def _decode_csv_upload(raw: bytes) -> str:
    """Decode an uploaded CSV: UTF-8 (BOM-tolerant) first, then
    Windows-1252 — QB Desktop's Print -> Save as CSV frequently writes
    ANSI, and a payee like "José" previously 500'd (#62 review)."""
    try:
        return raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            return raw.decode("cp1252")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=400,
                detail="Could not read the file as text. Re-export it as a "
                "UTF-8 / standard CSV and try again.",
            )


_XLSX_MAGIC = b"PK\x03\x04"
_XLS_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_XLSX_MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_DOWNLOADS_DIR = Path(__file__).resolve().parents[1] / "static" / "downloads"

_XLSX_TEMPLATE_SPECS: dict[
    str, tuple[str | None, str, str, frozenset[str], frozenset[str]]
] = {
    "customers": (
        "customers-template.csv",
        "Customers",
        "customers-template.xlsx",
        frozenset(),
        frozenset(),
    ),
    "vendors": (
        "vendors-template.csv",
        "Vendors",
        "vendors-template.xlsx",
        frozenset(),
        frozenset(),
    ),
    "items": (
        "items-template.csv",
        "Items",
        "items-template.xlsx",
        frozenset({"Rate", "Cost"}),
        frozenset(),
    ),
    "accounts": (
        "chart-of-accounts-template.csv",
        "Chart of Accounts",
        "chart-of-accounts-template.xlsx",
        frozenset(),
        frozenset(),
    ),
    "invoices": (
        None,
        "Invoices",
        "invoices-template.xlsx",
        frozenset({"rate"}),
        frozenset({"quantity"}),
    ),
}


def _unquoted_text(line: str) -> str:
    """Return ``line`` with double-quoted segments removed so commas,
    semicolons, or tabs inside a quoted heading are not counted as
    delimiters."""
    out: list[str] = []
    in_quotes = False
    i = 0
    n = len(line)
    while i < n:
        ch = line[i]
        if ch == '"':
            if in_quotes and i + 1 < n and line[i + 1] == '"':
                i += 2
                continue
            in_quotes = not in_quotes
        elif not in_quotes:
            out.append(ch)
        i += 1
    return "".join(out)


def _parse_sep_directive(line: str) -> str | None:
    """Parse an Excel ``sep=<char>`` preamble line if present.

    Returns the single-character delimiter, or ``None`` if ``line`` is not a
    ``sep=`` directive. Raises 400 when ``sep=`` names an unsupported
    delimiter.
    """
    raw = line.rstrip("\r\n")
    trimmed = raw.lstrip(" ")
    candidate: str | None = None
    stripped = trimmed.strip()
    if (
        len(stripped) >= 6
        and stripped.startswith('"')
        and stripped.endswith('"')
        and stripped[1:5].lower() == "sep="
    ):
        candidate = stripped[5:-1]
    elif trimmed[:4].lower() == "sep=":
        rest = trimmed[4:]
        candidate = rest if rest == "\t" else rest.rstrip(" ")

    if candidate is None:
        return None
    if len(candidate) != 1 or candidate not in (",", ";", "\t"):
        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported delimiter in 'sep=' line; save the file with "
                "comma (,), semicolon (;), or tab delimiters."
            ),
        )
    return candidate


def _looks_like_hledger_accounts(lines: list[str], start_idx: int) -> bool:
    """True when ``lines`` begins with an hledger account list rather than a
    delimited header row, so ``; type: A`` tags are not mistaken for
    semicolon-delimited CSV."""
    from app.services.chart_import import _TYPE_TAG_RE

    for ln in lines[start_idx:]:
        s = ln.strip()
        if not s or s.startswith((";", "#")):
            continue
        if s.lower().startswith("account ") or _TYPE_TAG_RE.match(s):
            return True
        if ":" in s and not any(d in s for d in (",", ";", "\t")):
            return True
        return False
    return True


def _normalize_delimited_text(text: str, *, allow_hledger: bool = False) -> str:
    """Normalize comma-, semicolon-, or tab-delimited text (with optional
    UTF-8 BOM and ``sep=`` line) to standard comma-separated CSV.

    Refuses with HTTP 400 instead of guessing when the delimiter cannot be
    determined unambiguously from the header row.
    """
    text = text.lstrip(UTF8_BOM)
    if not text or not text.strip():
        return text

    lines = text.splitlines()
    first_idx = 0
    while first_idx < len(lines) and not lines[first_idx].strip():
        first_idx += 1
    if first_idx >= len(lines):
        return text

    forced_delim = _parse_sep_directive(lines[first_idx])
    if forced_delim is not None:
        body = "\n".join(lines[first_idx + 1 :])
        if forced_delim == ",":
            return body
        out = io.StringIO()
        writer = csv_mod.writer(out, lineterminator="\n")
        for row in csv_mod.reader(io.StringIO(body), delimiter=forced_delim):
            writer.writerow(row)
        return out.getvalue()

    if allow_hledger and _looks_like_hledger_accounts(lines, first_idx):
        return text

    header_sample = _unquoted_text(lines[first_idx])
    commas = header_sample.count(",")
    semis = header_sample.count(";")
    tabs = header_sample.count("\t")
    pipes = header_sample.count("|")
    present = [
        delim
        for delim, count in ((",", commas), (";", semis), ("\t", tabs))
        if count > 0
    ]

    if len(present) > 1:
        raise HTTPException(
            status_code=400,
            detail=(
                "Could not determine the column delimiter from the header row "
                "(mixed delimiters found). Save the file with a single "
                "delimiter (comma, semicolon, or tab) or add a 'sep=' line."
            ),
        )

    if not present:
        next_sample = ""
        for ln in lines[first_idx + 1 :]:
            if ln.strip():
                next_sample = _unquoted_text(ln)
                break
        if (
            pipes > 0
            or re.search(r"\S\s{2,}\S", header_sample.strip())
            or any(d in next_sample for d in (";", "\t", "|"))
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    "Could not determine the column delimiter from the header "
                    "row. Save the file with comma (,), semicolon (;), or tab "
                    "delimiters, or upload an Excel (.xlsx) workbook."
                ),
            )
        return text

    delim = present[0]
    if delim == ",":
        return text

    out = io.StringIO()
    writer = csv_mod.writer(out, lineterminator="\n")
    for row in csv_mod.reader(io.StringIO(text), delimiter=delim):
        writer.writerow(row)
    return out.getvalue()


def _xlsx_first_sheet_as_csv(raw: bytes) -> str:
    """Read an ``.xlsx`` workbook's first worksheet values (no formulas) into
    CSV text using ``openpyxl``, enforcing ``MAX_IMPORT_BYTES`` on expansion
    and the workbook limits of ``upload_limits`` on what is read."""
    try:
        book = open_workbook(raw, data_only=True)
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(
            status_code=400,
            detail="Could not read the .xlsx file as an Excel workbook.",
        )

    rows_buffer: list[list[str]] = []
    approx_bytes = 0
    try:
        if not book.worksheets:
            return ""
        sheet = book.worksheets[0]
        for row in bounded_rows(sheet):
            cells: list[str] = []
            for cell in row:
                if cell is None:
                    cells.append("")
                elif isinstance(cell, bool):
                    cells.append("true" if cell else "false")
                elif isinstance(cell, datetime):
                    cells.append(cell.strftime("%Y-%m-%d"))
                elif isinstance(cell, date):
                    cells.append(cell.strftime("%Y-%m-%d"))
                elif isinstance(cell, time):
                    cells.append(f"{cell.hour}:{cell.minute:02d}")
                elif isinstance(cell, timedelta):
                    minutes = int(round(cell.total_seconds() / 60))
                    cells.append(f"{minutes // 60}:{minutes % 60:02d}")
                elif isinstance(cell, float) and cell.is_integer():
                    cells.append(str(int(cell)))
                else:
                    cells.append(str(cell))
            # Trim trailing empty cells beyond the row's last populated column.
            while cells and cells[-1] == "":
                cells.pop()
            approx_bytes += sum(len(c) + 1 for c in cells) + 2
            if approx_bytes > MAX_IMPORT_BYTES:
                raise HTTPException(
                    status_code=413,
                    detail=(
                        f"Spreadsheet is too large "
                        f"(limit {MAX_IMPORT_BYTES // (1024 * 1024)} MB)."
                    ),
                )
            rows_buffer.append(cells)
    finally:
        book.close()

    # Drop leading and trailing completely blank rows while preserving interior
    # blank rows so row numbers in validation messages match the worksheet.
    while rows_buffer and not any(rows_buffer[0]):
        rows_buffer.pop(0)
    while rows_buffer and not any(rows_buffer[-1]):
        rows_buffer.pop()
    if not rows_buffer:
        return ""

    width = max(len(r) for r in rows_buffer)
    out = io.StringIO()
    writer = csv_mod.writer(out, lineterminator="\n")
    for r in rows_buffer:
        if len(r) < width:
            r = r + [""] * (width - len(r))
        writer.writerow(r)
    return out.getvalue()


def _read_tabular_upload(
    raw: bytes, filename: str | None, *, allow_hledger: bool = False
) -> str:
    """Read an uploaded ``.xlsx`` workbook or comma/semicolon/tab-delimited
    text file into normalized CSV text."""
    lower = (filename or "").lower()
    if lower.endswith(".xls") or raw[:8] == _XLS_MAGIC:
        raise HTTPException(
            status_code=400,
            detail=(
                "Legacy .xls files are not supported. Save the workbook as "
                ".xlsx or .csv and try again."
            ),
        )
    if lower.endswith(".xlsx") or raw[:4] == _XLSX_MAGIC:
        return _xlsx_first_sheet_as_csv(raw)
    return _normalize_delimited_text(
        _decode_csv_upload(raw), allow_hledger=allow_hledger
    )


def _build_xlsx_template(entity: str) -> tuple[bytes, str]:
    """Build a styled ``.xlsx`` import template from the canonical CSV
    template for ``entity`` using ``openpyxl``."""
    spec = _XLSX_TEMPLATE_SPECS.get(entity)
    if spec is None:
        raise HTTPException(
            status_code=404, detail=said("Unknown template '{}'.", entity)
        )

    csv_file, sheet_title, download_name, money_cols, qty_cols = spec
    if csv_file is None:
        from app.services.csv_invoice_import import invoice_template_csv

        csv_text = invoice_template_csv()
    else:
        csv_text = (_DOWNLOADS_DIR / csv_file).read_text(encoding="utf-8-sig")

    parsed_rows = list(csv_mod.reader(io.StringIO(csv_text)))
    if not parsed_rows:
        raise HTTPException(status_code=500, detail="Template source is empty.")

    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = sheet_title

    header_fill = PatternFill("solid", fgColor="1E293B")
    header_font = Font(bold=True, color="FFFFFF")
    thin = Side(border_style="thin", color="CBD5E1")
    cell_border = Border(left=thin, right=thin, top=thin, bottom=thin)

    headers = parsed_rows[0]
    col_widths = [len(h) for h in headers]

    for col_idx, heading in enumerate(headers, start=1):
        cell = ws.cell(row=1, column=col_idx, value=heading)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(vertical="center")
        cell.border = cell_border

    for row_idx, row_vals in enumerate(parsed_rows[1:], start=2):
        for col_idx, heading in enumerate(headers, start=1):
            raw_val = row_vals[col_idx - 1] if col_idx - 1 < len(row_vals) else ""
            col_widths[col_idx - 1] = max(col_widths[col_idx - 1], len(raw_val))
            if raw_val != "" and heading in money_cols:
                cell = ws.cell(row=row_idx, column=col_idx, value=float(raw_val))
                cell.number_format = "0.00"
            elif raw_val != "" and heading in qty_cols:
                num = float(raw_val)
                cell = ws.cell(
                    row=row_idx,
                    column=col_idx,
                    value=int(num) if num.is_integer() else num,
                )
            else:
                cell = ws.cell(row=row_idx, column=col_idx, value=raw_val)
                if raw_val != "":
                    cell.number_format = "@"
            cell.border = cell_border

    ws.freeze_panes = "A2"
    for col_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = max(
            12, min(42, width + 4)
        )

    buf = io.BytesIO()
    wb.save(buf)
    wb.close()
    return buf.getvalue(), download_name


@router.get("/templates/{entity}.xlsx")
def csv_xlsx_template(entity: str, request: Request):
    """Download an ``.xlsx`` import template matching the entity's CSV
    template layout (#1860)."""
    payload, filename = _build_xlsx_template(entity)
    desktop = request.headers.get(_DESKTOP_HEADER)
    disposition = "inline" if desktop else "attachment"
    return Response(
        content=payload,
        media_type=_XLSX_MEDIA_TYPE,
        headers={"Content-Disposition": content_disposition(filename, disposition)},
    )


def _fitted(db: Session, run):
    """An import whose values longer than their column are cut to fit and
    said in its warnings (column_fit), not refused by PostgreSQL."""
    cut: list[str] = []
    with fit_to_columns(db, cut):
        result = run()
    return add_notes(result, cut)


@router.post("/import/customers")
async def csv_import_customers(
    file: UploadFile = File(...), db: Session = Depends(get_db)
):
    raw = await read_limited(file, label="CSV file")
    content = await read_in_worker(_read_tabular_upload, raw, file.filename)
    result = _fitted(db, lambda: import_customers(db, content))
    return result


@router.post("/import/vendors")
async def csv_import_vendors(
    file: UploadFile = File(...), db: Session = Depends(get_db)
):
    raw = await read_limited(file, label="CSV file")
    content = await read_in_worker(_read_tabular_upload, raw, file.filename)
    result = _fitted(db, lambda: import_vendors(db, content))
    return result


@router.post("/import/items")
async def csv_import_items(file: UploadFile = File(...), db: Session = Depends(get_db)):
    raw = await read_limited(file, label="CSV file")
    content = await read_in_worker(_read_tabular_upload, raw, file.filename)
    result = _fitted(db, lambda: import_items(db, content))
    return result


@router.post("/import/accounts")
async def csv_import_accounts(
    file: UploadFile = File(...),
    dry_run: bool = Query(True),
    replace: bool = Query(False),
    db: Session = Depends(get_db),
):
    """Import a chart of accounts (#139 / #161): SlowBooks' own export
    columns, any CSV with Number/Name/Type headers, or hledger's account
    list (`hledger accounts`, `accounts --types`, `balance -O csv`).

    `dry_run=true` (the default) returns the plan and writes nothing; the
    page shows it and posts again with `dry_run=false` to apply exactly that
    plan. `replace=true` also deactivates every account the file does not
    name that has never been posted to — control accounts and accounts with
    history are kept either way."""
    raw = await read_limited(file, label="chart file")
    content = await read_in_worker(
        _read_tabular_upload, raw, file.filename, allow_hledger=True
    )
    if not content.strip():
        raise HTTPException(status_code=400, detail="The file is empty.")
    return _fitted(
        db, lambda: import_chart(db, content, replace=replace, dry_run=dry_run)
    )


@router.get("/import/invoices/template")
def csv_invoice_template(request: Request):
    """The invoice import's layout (#882): the header row and an example
    of two invoices, the first of two lines."""
    from app.services.csv_invoice_import import invoice_template_csv

    return _csv_response(invoice_template_csv(), "invoices-template.csv", request)


@router.post("/import/invoices")
async def csv_import_invoices(
    file: UploadFile = File(...),
    dry_run: bool = Query(True),
    db: Session = Depends(get_db),
):
    """Import invoices in SlowBooks' own layout (#882; the template above):
    one row per invoice line, rows sharing an invoice_number one invoice.
    Each is made by the invoice form's own path. `dry_run=true` (the
    default) makes them and rolls them back, answering with what would
    post; `dry_run=false` posts them, and only when no row is refused."""
    from app.services.csv_invoice_import import import_invoices

    raw = await read_limited(file, label="CSV file")
    content = await read_in_worker(_read_tabular_upload, raw, file.filename)
    if not content.strip():
        raise HTTPException(status_code=400, detail="The file is empty.")
    return _fitted(db, lambda: import_invoices(db, content, dry_run=dry_run))


@router.post("/import/qb-report")
async def csv_import_qb_report(
    request: Request,
    file: UploadFile = File(...),
    adjusting_only: bool = Form(False),
    add_employees: bool | None = Form(None),
    outflow_positive: bool = Form(False),
    answers: UploadFile | str | None = Form(None),
    dry_run: bool = Query(False),
    db: Session = Depends(get_db),
):
    """Import a QuickBooks Desktop report CSV — the documented fallback
    for Desktop, which can't export transactions to IIF. Auto-detects the
    report by its columns: Transaction Detail filtered to Sales Receipt,
    Deposit Detail, or Check Detail.

    `dry_run=true` runs the import and rolls it back (#1707): the answer
    has the same fields, counting what would come in, and nothing is
    written. The page sends it first. Left out, the report is imported.

    A Transaction Detail by Account file with problems posts nothing and
    answers with them and the file's sha256 (#663); ``answers``, a JSON
    object, is the person's answers to them, sent with the same file again
    and carrying that sha256: a text field, or a part of its own, as the
    page sends it (a text field holds 1 MB, and thousands of ticked
    transactions can be more). Answers made for another file are refused.

    ``add_employees`` (W-138): whether a time report's people who are not
    on the Employees list are added from their names. Adding employees is
    an administrator's, or a token's let run payroll: left out of the
    request, it is yes for those and no for anyone else, whose entries for
    those people are left out and named; ``true`` from anyone else is
    refused before the file is read."""
    from app.routes._roles import may_run_payroll
    from app.services.qb_ledger_import import (
        check_answers_file,
        file_sha256,
        read_answers,
    )
    from app.services.qb_report_import import import_qb_report, planned_words
    from app.services.safe_errors import DataProblem

    may_add = may_run_payroll(request)
    if add_employees and not may_add:
        raise HTTPException(
            status_code=403,
            detail=(
                "Adding people to the Employees list needs an administrator, or "
                "a token that may also run payroll. Leave add_employees out, or "
                "send it false, to import the time of the people already on the "
                "list. Nothing was imported."
            ),
        )
    if answers is not None and not isinstance(answers, str):
        answers = (await read_limited(answers, label="The answers")).decode(
            "utf-8", "replace"
        )
    try:
        answered = read_answers(answers)
    except DataProblem as e:
        raise HTTPException(status_code=400, detail=e.user_text)
    raw = await read_limited(file, label="CSV file")
    sha = file_sha256(raw)
    try:
        check_answers_file(answered, sha)
    except DataProblem as e:
        raise HTTPException(status_code=400, detail=e.user_text)
    if (file.filename or "").lower().endswith(".xlsx"):
        # a report saved as Excel (the timesheet reports usually are, #323):
        # its first sheet, cells as they read
        from app.routes.migration import _sheet_as_csv

        content = await read_in_worker(_sheet_as_csv, raw, computed=True)
    else:
        content = _decode_csv_upload(raw)
    # ``adjusting_only`` (#344): the report is an accountant's General
    # Journal entries; anything else in it is refused whole, and what posts
    # is marked adjusting in the sign-in's name
    # ``outflow_positive`` (#328): a categorized bank sheet whose amounts
    # read money out as positive
    try:
        result = _fitted(
            db,
            lambda: import_qb_report(
                db,
                content,
                dry_run=dry_run,
                adjusting_only=adjusting_only,
                posted_by=db.info.get("acting_username"),
                outflow_positive=outflow_positive,
                answers=answered,
                file_sha=sha,
                add_employees=may_add if add_employees is None else add_employees,
                may_add_employees=may_add,
            ),
        )
        return planned_words(result) if dry_run else result
    except DataProblem as e:
        # an answer the chart's rules refuse (an account made with a type
        # its parent does not take, #663): nothing is kept
        db.rollback()
        raise HTTPException(status_code=400, detail=e.user_text)
