"""Many companies from a spreadsheet (#1961, stage 3).

A firm taking on its clients makes a company for each from one sheet: a row
per client with its name, legal entity, company type, the first month of
its fiscal year and the template company to start from. This is SlowBooks
Pro's own sheet, defined by the blank one it hands out (``blank_sheet_csv``);
it is not an import of any other product's file.

This module reads the sheet and says what it understood and what is wrong
with each row. It makes nothing: the page shows the preview, the person
confirms, and each row that is in order is then made by the same operation
+ New Company uses (POST /api/companies), one at a time, so a row that
fails leaves the others as they are.
"""

from __future__ import annotations

import calendar
import csv
import io
import re

from app.services import company_service
from app.services import company_template as templates
from app.services.company_type import COMPANY_TYPES, DEFAULT_COMPANY_TYPE
from app.services.terminology import said

# The most companies one run makes. The first an install makes builds a
# company file and brings it to the current version, which takes the time
# it always did; the rest start as copies of that one and are quick
# (app/services/blank_company.py). A longer sheet is split.
MAX_ROWS = 500

# The sheet's columns, in order, by the exact headings of the blank sheet.
COLUMNS = (
    ("name", "Company Name"),
    ("entity_type", "Legal Entity"),
    ("company_type", "Company Type"),
    ("month", "First Month of Fiscal Year"),
    ("template", "Start From"),
)
HEADINGS = tuple(heading for _key, heading in COLUMNS)

# The blank sheet's one example row. A sheet sent back with it still in is
# not asked to make it.
EXAMPLE_NAME = "Example Client Company (made up, delete this row)"
EXAMPLE_ROW = (EXAMPLE_NAME, "LLC", "Business", "January", "")

ENTITY_LABELS = {
    "sole_proprietor": "Sole proprietor",
    "general_partnership": "General partnership",
    "limited_partnership": "Limited partnership",
    "llp": "LLP",
    "llc": "LLC",
    "c_corp": "C corporation",
    "s_corp": "S corporation",
    "nonprofit_corp": "Nonprofit corporation",
}
# Other ways a person writes one, as _key() reads them.
_ENTITY_WORDS = {
    "soleproprietorship": "sole_proprietor",
    "soleprop": "sole_proprietor",
    "partnership": "general_partnership",
    "lp": "limited_partnership",
    "limitedliabilitypartnership": "llp",
    "limitedliabilitycompany": "llc",
    "ccorp": "c_corp",
    "corporation": "c_corp",
    "scorp": "s_corp",
    "nonprofit": "nonprofit_corp",
    "nonprofitcorp": "nonprofit_corp",
}

NO_NAME_COLUMN = (
    'The sheet has no "Company Name" column. Download the blank sheet and '
    "keep its headings as they are."
)
EMPTY_SHEET = "The sheet has no rows under its headings."


def _key(text) -> str:
    """A heading or a word as it is matched: case, spaces and punctuation
    aside."""
    return re.sub(r"[^a-z0-9]+", "", str(text or "").lower())


def blank_sheet_csv() -> str:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(HEADINGS)
    writer.writerow(EXAMPLE_ROW)
    return out.getvalue()


def blank_sheet_xlsx() -> bytes:
    """The same sheet as a workbook, every cell text."""
    import openpyxl
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    book = openpyxl.Workbook()
    sheet = book.active
    sheet.title = "Companies"
    for col, heading in enumerate(HEADINGS, start=1):
        cell = sheet.cell(row=1, column=col, value=heading)
        cell.font = Font(bold=True)
        example = sheet.cell(row=2, column=col, value=EXAMPLE_ROW[col - 1])
        example.number_format = "@"
        width = max(len(heading), len(EXAMPLE_ROW[col - 1]))
        sheet.column_dimensions[get_column_letter(col)].width = max(14, width + 4)
    sheet.freeze_panes = "A2"
    buf = io.BytesIO()
    book.save(buf)
    book.close()
    return buf.getvalue()


def _entity(text: str) -> str | None:
    """The entity type a cell names, "" for blank, None when it names none."""
    wanted = _key(text)
    if not wanted:
        return ""
    for value, label in ENTITY_LABELS.items():
        if wanted in (_key(value), _key(label)):
            return value
    return _ENTITY_WORDS.get(wanted)


def _company_type(text: str) -> str | None:
    wanted = _key(text)
    if not wanted:
        return ""
    for value, label in COMPANY_TYPES.items():
        if wanted in (_key(value), _key(label)):
            return value
    return None


def _month(text: str) -> str | None:
    """ "1".."12" from a number, a month's name or its first three letters;
    "" for blank; None when it is not a month."""
    raw = str(text or "").strip()
    if not raw:
        return ""
    cleaned = templates.clean_month(raw)
    if cleaned:
        return cleaned
    wanted = _key(raw)
    for number in range(1, 13):
        if wanted in (
            calendar.month_name[number].lower(),
            calendar.month_abbr[number].lower(),
        ):
            return str(number)
    return None


def month_label(month: str) -> str:
    return calendar.month_name[int(month)] if month else ""


def _find_template(text: str, usable: list[dict], listed: list[dict]):
    """(template, problem) for a Start From cell: one of the companies this
    person may start from, by its name or its file's name."""
    wanted = str(text or "").strip()
    if not wanted:
        return None, None
    lowered = wanted.casefold()

    def matches(company):
        file = company.get("file") or ""
        return lowered in (
            (company.get("name") or "").strip().casefold(),
            file.casefold(),
            file.removesuffix(".db").casefold(),
        )

    for company in usable:
        if matches(company):
            return company, None
    if any(matches(c) for c in listed):
        return None, templates.TEMPLATE_NOT_YOURS
    return None, said("No company in this install is named '{}'.", wanted)


def read_sheet(csv_text: str, *, usable: list[dict], listed: list[dict]) -> dict:
    """What the sheet says, row by row, and every problem in plain words.

    ``usable`` are the companies this person may start a company from:
    [{"file", "name", "company_type", "fiscal_calendar"}]. ``listed`` is
    every company of the install: [{"file", "name"}]. Raises ValueError
    with a sentence when the sheet as a whole cannot be used."""
    reader = csv.reader(io.StringIO(csv_text))
    table = [row for row in reader]
    while table and not any(cell.strip() for cell in table[0]):
        table.pop(0)
    if not table:
        raise ValueError(EMPTY_SHEET)
    by_key = {_key(heading): key for key, heading in COLUMNS}
    by_key.update({"name": "name", "company": "name", "template": "template"})
    positions: dict[str, int] = {}
    unknown: list[str] = []
    for index, heading in enumerate(table[0]):
        key = by_key.get(_key(heading))
        if key is None:
            if heading.strip():
                unknown.append(heading.strip())
        elif key not in positions:
            positions[key] = index
    if "name" not in positions:
        raise ValueError(NO_NAME_COLUMN)

    def cell(row, key):
        index = positions.get(key)
        if index is None or index >= len(row):
            return ""
        return row[index].strip()

    taken_names = {
        (c.get("name") or "").strip().casefold(): c.get("file") or "" for c in listed
    }
    taken_files = {c.get("file") or "" for c in listed}
    folder = company_service.companies_dir()

    rows: list[dict] = []
    seen_names: dict[str, int] = {}
    seen_files: dict[str, int] = {}
    for number, raw in enumerate(table[1:], start=2):
        if not any(c.strip() for c in raw):
            continue
        name = cell(raw, "name")
        if name == EXAMPLE_NAME:
            continue  # the blank sheet's own example
        problems: list[str] = []
        entity = _entity(cell(raw, "entity_type"))
        kind = _company_type(cell(raw, "company_type"))
        month = _month(cell(raw, "month"))
        template, template_problem = _find_template(
            cell(raw, "template"), usable, listed
        )

        filename = company_service.company_filename_for(name) if name else None
        if not name:
            problems.append("This row has no company name.")
        elif filename is None:
            problems.append(
                "A company's file is named from its name, and this name has "
                "no letter or number to make one from."
            )
        else:
            lowered = name.casefold()
            if lowered in taken_names:
                problems.append(
                    said("A company named '{}' already exists.", name),
                )
            elif filename in taken_files or (folder / filename).exists():
                problems.append(
                    said(
                        "A company file named '{}' already exists. Give this "
                        "company a different name.",
                        filename,
                    )
                )
            if lowered in seen_names:
                problems.append(
                    f"This name is also on row {seen_names[lowered]} of the sheet."
                )
            elif filename in seen_files:
                problems.append(
                    f"This name makes the same file name as row "
                    f"{seen_files[filename]} of the sheet ({filename})."
                )
            seen_names.setdefault(lowered, number)
            seen_files.setdefault(filename, number)

        if entity is None:
            problems.append(
                said(
                    "'{}' is not a legal entity. Use one of: "
                    + ", ".join(ENTITY_LABELS.values())
                    + ".",
                    cell(raw, "entity_type"),
                )
            )
        if kind is None:
            problems.append(
                said(
                    "'{}' is not a company type. Use one of: "
                    + ", ".join(COMPANY_TYPES.values())
                    + ".",
                    cell(raw, "company_type"),
                )
            )
        if month is None:
            problems.append(
                said(
                    "'{}' is not a month. Use a month's name or a number "
                    "from 1 to 12.",
                    cell(raw, "month"),
                )
            )
        if template_problem:
            problems.append(template_problem)
        if template is not None:
            if kind and kind != template["company_type"]:
                problems.append(
                    templates.type_differs(template["name"], template["company_type"])
                )
            if month and (template.get("fiscal_calendar") or "months") != "months":
                problems.append(templates.MONTH_ON_PERIOD_CALENDAR)

        if template is not None:
            shown_type = template["company_type"]
        elif kind:
            shown_type = kind
        elif entity == "nonprofit_corp":
            shown_type = "nonprofit"
        else:
            shown_type = DEFAULT_COMPANY_TYPE
        rows.append(
            {
                "row": number,
                "name": name,
                "file": filename or "",
                "entity_type": entity or "",
                "entity_label": ENTITY_LABELS.get(entity or "", ""),
                # what is sent when the row is made: blank follows the
                # template, or the normal starter
                "company_type": kind or "",
                "company_type_label": COMPANY_TYPES.get(shown_type, shown_type),
                "month": month or "",
                "month_label": month_label(month or ""),
                "template": template["file"] if template else "",
                "template_name": template["name"] if template else "",
                "problems": problems,
                "ok": not problems,
            }
        )

    if not rows:
        raise ValueError(EMPTY_SHEET)
    if len(rows) > MAX_ROWS:
        raise ValueError(
            f"The sheet has {len(rows)} companies. One run makes at most "
            f"{MAX_ROWS}: split the sheet and send each part."
        )
    ready = sum(1 for r in rows if r["ok"])
    return {
        "columns": list(HEADINGS),
        "unknown_columns": unknown,
        "rows": rows,
        "ready": ready,
        "refused": len(rows) - ready,
        "limit": MAX_ROWS,
    }


REPORT_HEADINGS = ("Row", "Company Name", "Result", "File", "Details")
RESULT_WORDS = {
    "made": "Made",
    "refused": "Refused",
    "skipped": "Not made",
}


def report_csv(rows: list[dict]) -> str:
    """The run's report as a CSV: what was made, what was refused and why."""
    from app.services.csv_export import _SafeWriter

    out = io.StringIO()
    writer = _SafeWriter(out)
    writer.writerow(REPORT_HEADINGS)
    for row in rows:
        writer.writerow(
            [
                row.get("row") or "",
                str(row.get("name") or ""),
                RESULT_WORDS.get(row.get("result") or "", "Not made"),
                str(row.get("file") or ""),
                str(row.get("details") or ""),
            ]
        )
    return out.getvalue()
