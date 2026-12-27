#!/usr/bin/env python3
"""Write app/services/state_tax/pa_local_register_<year>.py from the state's file.

Pennsylvania's Department of Community and Economic Development publishes the
Earned Income Tax / Local Services Tax register for every municipality as one
spreadsheet ("EIT / PIT / LST Tax Registers (Official)" on its Municipal
Statistics site; the official register carries the rates effective January 1
and is published each December 15). This script reads that file as the state
serves it and writes the data module the app looks municipalities up in
(#1691), so the figures are the state's and are never typed by hand.

    python3 scripts/gen_pa_local_register.py <the state's .xls> [retrieved YYYY-MM-DD]

It needs xlrd (the state's file is the old Excel format), which is a tool for
this script only and not a dependency of the app. tests/test_pa_local_register.py
checks the committed module.
"""

from __future__ import annotations

import hashlib
import sys
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCE_URL = (
    "https://apps.dced.pa.gov/munstats-public/ReportToPdf.aspx"
    "?report=EitWithCollector_Dyn_Excel&paramList=O;{year}"
)
# the state's column headings, in its order; the script stops if they change
HEADINGS = {
    0: "Reporting Year",
    1: "County",
    3: "Municipality",
    5: "School District Name",
    6: "Municipal Nonresident EIT (percent)",
    8: "Municipal Resident EIT (percent)",
    10: "School District EIT (percent)",
    12: "School District PIT (percent)",
    13: "Total Resident Income Tax (percent)",
    14: "Municipal EIT LIE (dollars)",
    15: "School District EIT LIE (dollars)",
    16: "Municipal LST (dollars)",
    18: "School District LST (dollars)",
    20: "Total LST (dollars)",
    21: "Municipal LST LIE (dollars)",
    22: "School District LST LIE (dollars)",
    23: "EIT Collector",
    37: "Municipal LST Collector",
    51: "School District LST Collector",
    65: "PSD Code",
    66: "Tax Collection District Name",
}
# a collector's columns, name first: three address lines, city, state, ZIP,
# ZIP extension, phone, phone extension, toll free, fax, email, web site
COLLECTOR_WIDTH = 14


def _num(value) -> str:
    """A rate or an amount as the state wrote it, without float noise."""
    if value in ("", None):
        return "0"
    d = Decimal(repr(float(value))).normalize()
    return format(d, "f")


def _text(value) -> str:
    return " ".join(str(value).replace("\t", " ").split())


def main(argv: list[str]) -> int:
    import xlrd

    src = Path(argv[1])
    retrieved = argv[2] if len(argv) > 2 else date.today().isoformat()
    raw = src.read_bytes()
    sheet = xlrd.open_workbook(
        file_contents=raw, logfile=open("/dev/null", "w")
    ).sheet_by_index(0)
    head = [_text(c.value) for c in sheet.row(1)]
    for at, name in HEADINGS.items():
        if head[at] != name:
            raise SystemExit(f"column {at} is {head[at]!r}, expected {name!r}")
    rows = [[c.value for c in sheet.row(r)] for r in range(2, sheet.nrows)]
    years = {_text(r[0]) for r in rows}
    if len(years) != 1:
        raise SystemExit(f"more than one reporting year: {sorted(years)}")
    year = int(years.pop())

    collectors: list[tuple[str, ...]] = []
    index: dict[tuple[str, ...], int] = {}

    def collector(row, at) -> str:
        if not _text(row[at]):
            return ""
        c = tuple(_text(v) for v in row[at : at + COLLECTOR_WIDTH])
        key = (c[0], c[1], c[2], c[3], c[4], c[5], c[6])
        if key not in index:
            index[key] = len(collectors)
            # name, mailing address and web site: what an employer needs to
            # pay the collector. The state's file also lists phone, fax and
            # email, and many collectors are one person; those are left out.
            zip_code = c[6] + ("-" + c[7] if c[7] else "")
            collectors.append((c[0], c[1], c[2], c[3], c[4], c[5], zip_code, c[13]))
        return str(index[key])

    by_psd: dict[str, list[str]] = {}
    for r in rows:
        psd = _text(r[65])
        if len(psd) != 6 or not psd.isdigit():
            raise SystemExit(f"not a PSD code: {psd!r} ({_text(r[3])})")
        if _num(r[12]) != "0":
            raise SystemExit(
                f"a school district PIT appears ({psd}); the app does not carry one"
            )
        total = Decimal(_num(r[8])) + Decimal(_num(r[10]))
        if total != Decimal(_num(r[13])):
            raise SystemExit(
                f"{psd}: the resident total is not municipal + school district"
            )
        line = [
            psd,
            _text(r[1]),
            _text(r[3]),
            _text(r[5]),
            _num(r[6]),
            _num(r[8]),
            _num(r[10]),
            _num(r[14]),
            _num(r[15]),
            _num(r[16]),
            _num(r[18]),
            _num(r[21]),
            _num(r[22]),
            collector(r, 23),
            collector(r, 37),
            collector(r, 51),
            _text(r[66]),
        ]
        if Decimal(_num(r[16])) + Decimal(_num(r[18])) != Decimal(_num(r[20])):
            raise SystemExit(f"{psd}: the LST total is not municipal + school district")
        seen = by_psd.get(psd)
        if seen is None:
            by_psd[psd] = line
        elif seen[2:13] == line[2:13] and seen[16] == line[16]:
            # one borough in two counties, listed once for each; the first
            # listing's collectors are kept (the state spells one collector's
            # name two ways across such a pair)
            seen[1] = " / ".join(sorted(set(seen[1].split(" / ")) | {line[1]}))
        else:
            raise SystemExit(f"{psd} is listed twice with different figures")

    out = ROOT / "app" / "services" / "state_tax" / f"pa_local_register_{year}.py"
    lines = [
        '"""Pennsylvania\'s Earned Income Tax and Local Services Tax register (#1691).',
        "",
        "WRITTEN BY scripts/gen_pa_local_register.py FROM THE STATE'S OWN FILE. Do not",
        "edit it by hand: get the state's file again and run the script.",
        "",
        "One line per PSD code, tab-separated, in COLUMNS' order; the three collector",
        "columns are positions in COLLECTORS, or blank. Read it through",
        'app.services.local_tax_register."""',
        "",
        "SOURCE = {",
        '    "state": "PA",',
        '    "title": "EIT / PIT / LST Tax Registers (Official)",',
        '    "publisher": "Pennsylvania Department of Community and Economic Development",',
        f'    "url": "{SOURCE_URL.format(year=year)}",',
        f'    "year": {year},',
        f'    "effective": "{year}-01-01",',
        f'    "retrieved": "{retrieved}",',
        f'    "sha256": "{hashlib.sha256(raw).hexdigest()}",',
        f'    "rows": {len(rows)},',
        "}",
        "",
        "COLUMNS = (",
        '    "psd",',
        '    "county",',
        '    "municipality",',
        '    "school_district",',
        '    "nonresident_eit",',
        '    "municipal_resident_eit",',
        '    "school_district_eit",',
        '    "municipal_eit_exempt_under",',
        '    "school_district_eit_exempt_under",',
        '    "municipal_lst",',
        '    "school_district_lst",',
        '    "municipal_lst_exempt_under",',
        '    "school_district_lst_exempt_under",',
        '    "eit_collector",',
        '    "municipal_lst_collector",',
        '    "school_district_lst_collector",',
        '    "tax_collection_district",',
        ")",
        "",
        "COLLECTOR_COLUMNS = (",
        '    "name",',
        '    "address1",',
        '    "address2",',
        '    "address3",',
        '    "city",',
        '    "state",',
        '    "zip",',
        '    "web",',
        ")",
        "",
        "# fmt: off",
        "COLLECTORS = (",
    ]
    for c in collectors:
        lines.append("    " + repr(c) + ",")
    lines += [")", "# fmt: on", "", 'ROWS = """\\']
    for psd in sorted(by_psd):
        row = "\t".join(by_psd[psd])
        if '"""' in row or "\\" in row:
            raise SystemExit(f"{psd}: a character the module cannot hold")
        lines.append(row)
    lines += ['"""', ""]
    out.write_text("\n".join(lines), encoding="utf-8")
    print(
        f"{out.relative_to(ROOT)}: {len(by_psd)} PSD codes from {len(rows)} rows, {len(collectors)} collectors"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
