"""The QuickBooks IIF address reading departs from the old one only where
the old one is certainly wrong (#1273).

The import always read a list row's ADDR1-5 by position: ADDR1 a vendor's
company (a customer's name line), ADDR2-3 the street, ADDR4 split at its
comma into city, state and ZIP. Guessing at free-text lines cannot be made
safe everywhere, so the import keeps that reading and departs from it only
under four narrow triggers:

- T1 street-first: ADDR1 is certainly a street (a house number, a street
  name and a street type, or a P.O. box), is not the row's name, and the
  next line (or the one after a unit line) is a strict city line;
- T2 ADDR4 empty and the last of ADDR2, ADDR3 and ADDR5 the row's only
  strict city line;
- T3 ADDR4 a strict city line, split by the pattern;
- TC a vendor's company name column, when ADDR1 is empty or the same name
  in another spelling, gives the company's spelling (the old reading took
  ADDR1); nothing else changes.

This file holds a frozen copy of the old reading (``_main_reading``,
exactly origin/main's, vendor company included), every VEND and CUST row of
the QuickBooks sample file and a table of hand-built rows, and checks for
each row: with no trigger, the import reads exactly what the old code read;
with one, no word the reading takes is lost, every city, state or ZIP the
old code found is still found, and one it found in full is the same unless
it split a postal code at its space. A customer's
bill-to and ship-to lines (BADDR1-5, SADDR1-5), which the old code never
read, lose no word but a first line that is the customer's name. Every name
and address below is made up, apart from the QuickBooks sample file's."""

import re
from collections import Counter
from pathlib import Path

import pytest

from app.services.iif_import import (
    _STREET,
    _customer_fields,
    _row_names,
    _plain,
    _street_first,
    _strict_city_line,
    _vendor_fields,
    parse_iif,
)

FIELDS = ("company", "address1", "address2", "city", "state", "zip")


# ── the old reading, frozen (origin/main before #1273) ────────────────────


def _main_split(s: str) -> tuple:
    city, state, zipcode = "", "", ""
    if not s:
        return city, state, zipcode
    if "," in s:
        parts = s.split(",", 1)
        city = parts[0].strip()
        remainder = parts[1].strip()
        rparts = remainder.rsplit(" ", 1)
        if len(rparts) == 2:
            state = rparts[0].strip()
            zipcode = rparts[1].strip()
        else:
            state = remainder
    else:
        city = s.strip()
    return city, state, zipcode


def _main_reading(kind: str, row: dict) -> dict:
    """What the import read from a row's ADDR1-5 before #1273."""
    addr4 = row.get("ADDR4", "").strip()
    city, state, zipcode = "", "", ""
    if addr4:
        city, state, zipcode = _main_split(addr4)
    company = row.get("COMPANYNAME" if kind == "C" else "ADDR1", "").strip()
    return {
        "company": company or None,
        "address1": row.get("ADDR2", "").strip() or None,
        "address2": row.get("ADDR3", "").strip() or None,
        "city": city or None,
        "state": state or None,
        "zip": zipcode or None,
    }


# ── what the import reads now ─────────────────────────────────────────────


def _read(kind: str, row: dict) -> dict:
    if kind == "V":
        f = _vendor_fields(dict(row))
        return {k: f[k] for k in FIELDS}
    f = _customer_fields(dict(row))
    return {
        "company": f["company"],
        **{k: f[f"bill_{k}"] for k in FIELDS[1:]},
    }


def _ship(row: dict) -> dict:
    f = _customer_fields(dict(row))
    return {k: f.get(f"ship_{k}") for k in FIELDS[1:]}


def _lines(row: dict, prefix: str = "ADDR") -> list:
    return [row.get(f"{prefix}{i}", "").strip() for i in range(1, 6)]


def _company_name_rule(kind: str, row: dict) -> bool:
    """TC: a vendor whose company name column is filled and whose ADDR1 is
    empty or the same name in another spelling takes the column's spelling;
    the old reading took ADDR1 (None when empty)."""
    named = row.get("COMPANYNAME", "").strip()
    first = row.get("ADDR1", "").strip()
    return (
        kind == "V"
        and bool(named)
        and (not first or first.lower() == named.lower())
        and first != named
    )


def _expected_company(kind: str, row: dict, ref: dict):
    if _company_name_rule(kind, row):
        return row["COMPANYNAME"].strip()
    return ref["company"]


def _triggers(kind: str, row: dict) -> set:
    lines = _lines(row)
    found = set()
    if _company_name_rule(kind, row):
        found.add("TC")
    if _street_first(row, lines, kind == "V"):
        found.add("T1")
    elif _strict_city_line(lines[3]):
        found.add("T3")
    elif not lines[3]:
        filled = [i for i in (1, 2, 4) if lines[i]]
        cities = [i for i in range(5) if _strict_city_line(lines[i])]
        if filled and cities == filled[-1:]:
            found.add("T2")
    return found


def _words(*texts) -> Counter:
    """The words of the texts, ignoring case, counted."""
    return Counter(w.lower() for t in texts if t for w in re.findall(r"\w+", t))


def _starts_like_a_street(line: str) -> bool:
    """A house number and a word, or a P.O. box, written here apart from the
    import's own patterns: such a first line is never dropped."""
    words = line.lower().replace(".", "").split()
    # a house number: digits, maybe a letter, maybe "-" and more ("12",
    # "12B", "21-15"); "1st" and "Third" are not one
    parts = words[0].split("-") if words else []
    if len(words) >= 2 and 0 < len(parts) <= 2:
        if all(p[:-1].isdigit() if p[-1:].isalpha() else p.isdigit() for p in parts):
            return True
    return words[:2] == ["po", "box"] or words[:3] == ["post", "office", "box"]


def _named_after_its_street(row: dict, lines: list) -> bool:
    """The first line starts like a street and no other line does: it is the
    block's only street line, so it is kept even when it is the row's name
    (a job or a property named after its street). With a street on a later
    line ("84 Lumber", then "5 Fern Ln") the first line is the name."""
    return _starts_like_a_street(lines[0]) and not any(
        _starts_like_a_street(ln) for ln in lines[1:]
    )


def _drops_first(row: dict, lines: list) -> bool:
    return (
        bool(lines)
        and not _named_after_its_street(row, lines)
        and _plain(lines[0]) in _row_names(row)
    )


def _bill_lines_used(row: dict) -> bool:
    """The row's bill-to lines hold more than a first line that is its name."""
    lines = [ln for ln in _lines(row, "BADDR") if ln]
    return len(lines) > int(_drops_first(row, lines))


# rows from the four earlier rounds of checking and every row their findings quoted
# fmt: off
ROUNDS = [
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply Inc', 'ADDR2': '100 Main St', 'ADDR3': 'Suite 200', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Inc'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704-1234'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': 'PO Box 55', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': 'P.O. Box 55', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': 'Attn: Bob Jones', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': 'c/o Jane Doe', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': '100 Main St', 'ADDR2': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Bob Smith', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Smith, John', 'ADDR1': 'John Smith', 'ADDR2': '5 Elm Rd', 'ADDR4': 'Joliet, IL 60431', 'FIRSTNAME': 'John', 'LASTNAME': 'Smith'}),
    ('C', {'NAME': 'Smith, John', 'ADDR1': 'Mr. John Q. Smith', 'ADDR2': '5 Elm Rd', 'ADDR4': 'Joliet, IL 60431', 'FIRSTNAME': 'John', 'LASTNAME': 'Smith', 'MIDINIT': 'Q', 'SALUTATION': 'Mr.'}),
    ('C', {'NAME': 'Smith, John', 'ADDR1': 'John Smith', 'ADDR2': '5 Elm Rd', 'ADDR3': 'Apt 2', 'ADDR4': 'Joliet, IL 60431', 'ADDR5': 'USA', 'FIRSTNAME': 'John', 'LASTNAME': 'Smith'}),
    ('C', {'NAME': 'Maple St:Unit 4B', 'ADDR1': 'Maple St', 'ADDR2': 'Unit 4B', 'ADDR3': '12 Maple St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Maple St:Unit 4B', 'ADDR1': 'Unit 4B', 'ADDR2': '12 Maple St', 'ADDR3': 'Apt 4B', 'ADDR4': 'Springfield'}),
    ('C', {'NAME': 'Maple St:Unit 4B', 'ADDR1': 'Pat Tenant', 'ADDR2': '12 Maple St', 'ADDR3': 'Apt 4B', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Jones:Kitchen Remodel', 'ADDR1': 'Jones', 'ADDR2': '44 Oak Ave', 'ADDR4': 'Lockport, IL 60441'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St'}),
    ('C', {'NAME': 'Acme Supply'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'San Juan, PR 00901'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': 'Unit 2050 Box 4190', 'ADDR4': 'APO, AP 96278'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': 'PSC 1234 Box 5678', 'ADDR4': 'APO AE 09012'}),
    ('C', {'NAME': 'Maple Leaf', 'ADDR1': 'Maple Leaf', 'ADDR2': '1 Yonge St', 'ADDR4': 'Toronto, ON M5E 1E5', 'ADDR5': 'Canada'}),
    ('C', {'NAME': 'Maple Leaf', 'ADDR1': 'Maple Leaf', 'ADDR2': '1 Yonge St', 'ADDR4': 'Toronto, Ontario M5E1E5'}),
    ('C', {'NAME': 'Island Co', 'ADDR1': 'Island Co', 'ADDR2': '1 Bay St', 'ADDR4': 'Bridgetown, Barbados'}),
    ('C', {'NAME': 'Island Co', 'ADDR1': 'Island Co', 'ADDR2': '1 Bay St', 'ADDR3': 'Wildey, St Michael, Barbados', 'ADDR4': 'BB11000'}),
    ('C', {'NAME': 'Full Five', 'ADDR1': 'Full Five', 'ADDR2': '100 Main St', 'ADDR3': 'Suite 9', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Attn: AP Dept'}),
    ('C', {'NAME': 'Full Five', 'ADDR1': 'Full Five', 'ADDR2': 'Bldg 3', 'ADDR3': '100 Main St', 'ADDR4': 'Floor 2', 'ADDR5': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Long One', 'ADDR1': 'Long One', 'ADDR2': 'XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX', 'ADDR3': 'XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Long One', 'ADDR1': 'Long One', 'ADDR2': '1 Main St', 'ADDR4': 'XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX, IL 62704'}),
    ('C', {'NAME': "O'Brien & Sons, LLC", 'ADDR1': "O'Brien & Sons, LLC", 'ADDR2': '9 Shamrock Ln', 'ADDR4': 'Chicago, IL 60601'}),
    ('C', {'NAME': 'Café Ünïcode', 'ADDR1': 'Café Ünïcode', 'ADDR2': '12 Rue de Paix', 'ADDR4': 'Québec, QC G1R 4P5'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Albany, New York, 12207'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Illinois 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': 'One Main Street', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 6270'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'London SW1A 1AA', 'ADDR5': 'United Kingdom'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Berlin 10115, Germany'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply - Sam Lee', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'BADDR1': 'Acme Supply', 'BADDR2': '200 Bill St', 'BADDR4': 'Joliet, IL 60431', 'SADDR1': 'Acme Supply', 'SADDR2': '9 Ship Rd', 'SADDR3': 'Dock 4', 'SADDR4': 'Lockport, IL 60441'}),
    ('C', {'NAME': 'Acme Supply', 'BADDR1': 'Acme Supply', 'BADDR2': '200 Bill St', 'BADDR3': 'Joliet, IL 60431'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'SADDR1': 'Acme Supply', 'SADDR2': '9 Ship Rd', 'SADDR3': 'Lockport, IL 60441'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Washington, DC 20001'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Kansas City, MO 64105'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Washington'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Building, 3', 'ADDR4': 'Springfield'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'St. Louis'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': 'Rural Route 2', 'ADDR4': 'Peoria, IL 61602'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR5': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Il. 62704'}),
    ('C', {'NAME': '1st Choice', 'ADDR1': '1st Choice', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': '1st Choice'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Ste 5', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Canada'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Attn Bob'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield,IL 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL, 62704'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '2000 Route 66 Building 12345', 'ADDR4': 'Springfield'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Unit 12345', 'ADDR4': 'Joliet'}),
    ('V', {'NAME': 'Lakeshore', 'ADDR1': 'Lakeshore Hardware', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Lakeshore', 'ADDR1': 'Lakeshore Hardware', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Lakeshore Hardware'}),
    ('V', {'NAME': 'Lakeshore', 'ADDR1': '1200 Lakeshore Road', 'ADDR2': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Lakeshore', 'ADDR1': 'Lakeshore', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': '24 Hour Fitness', 'ADDR1': '24 Hour Fitness', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Fit', 'ADDR1': '24 Hour Fitness', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Fit', 'ADDR1': '24 Hour Fitness', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'PO Box 7', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'PO Box 7', 'ADDR2': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply'}),
    ('V', {'NAME': 'Acme'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Suite 4', 'ADDR4': 'Springfield, IL'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Toronto, ON M5E 1E5'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'Attn: Sue', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'USA'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Co'}),
    ('V', {'NAME': 'Acme', 'ADDR1': "Bob's Plumbing", 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Co'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Canada', 'ADDR2': '100 Main St'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Springfield', 'ADDR2': '100 Main St'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Texas Roadhouse', 'ADDR2': '100 Main St', 'ADDR4': 'Austin, TX 78701'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Georgia Pacific', 'ADDR2': '100 Main St', 'ADDR4': 'Atlanta, GA 30303'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Washington Mutual', 'ADDR2': '100 Main St', 'ADDR4': 'Seattle, WA 98101'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Box Office Inc', 'ADDR2': '100 Main St', 'ADDR4': 'Seattle, WA 98101'}),
    ('V', {'NAME': 'Acme', 'ADDR1': '3M Company', 'ADDR2': '3M Center', 'ADDR4': 'St Paul, MN 55144'}),
    ('V', {'NAME': 'Acme', 'ADDR1': '7-Eleven', 'ADDR2': '100 Main St', 'ADDR4': 'Dallas, TX 75201'}),
    ('V', {'NAME': 'Acme', 'ADDR1': '7-Eleven Inc', 'ADDR2': '100 Main St'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'XXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXXX', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': '   '}),
    ('V', {'NAME': 'Acme', 'ADDR1': '"Acme Supply"', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Wildey, St Michael, Barbados'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Jamaica Imports', 'ADDR2': '88 Jamaica Ave', 'ADDR4': 'Queens, NY 11432'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '88 Jamaica', 'ADDR4': 'Queens, NY 11432'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR5': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR2': 'Acme Supply', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Bogus, ZZ 12345'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704 USA'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Building, 3', 'ADDR4': 'Springfield'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Nova Scotia Fisheries', 'ADDR2': '100 Main St', 'ADDR4': 'Halifax, NS B3H 1A1'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'New York Life', 'ADDR2': '100 Main St', 'ADDR4': 'New York, NY 10001'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Main Street Bakery 12345', 'ADDR2': '100 Main St'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Apt 3', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Suite 100', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': '100 Main St', 'ADDR2': 'Suite 100', 'ADDR3': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Mexico'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'US Foods', 'ADDR2': '100 Main St', 'ADDR4': 'Rosemont, IL 60018'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'USA Bank', 'ADDR2': '100 Main St', 'ADDR4': 'Rosemont, IL 60018'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'CA Technologies', 'ADDR2': '100 Main St', 'ADDR4': 'Rosemont, IL 60018'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Ohio Valley Electric, OH 45601', 'ADDR2': '100 Main St', 'ADDR4': 'Rosemont, IL 60018'}),
    ('C', {'NAME': 'Riverside', 'ADDR1': 'Riverside', 'ADDR2': 'Riverside Plaza', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': '3M', 'ADDR1': '3M Company', 'ADDR2': '3M Center', 'ADDR4': 'St Paul, MN 55144', 'COMPANYNAME': '3M Company'}),
    ('C', {'NAME': 'Hilton', 'ADDR1': 'Hilton', 'ADDR2': 'Hilton Garden Inn - 100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Westfield', 'ADDR1': 'Westfield Group', 'ADDR2': 'Westfield Mall Suite 4', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Westfield', 'ADDR1': 'Westfield Group', 'ADDR2': 'Westfield Mall Suite 4', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Westfield Group'}),
    ('C', {'NAME': 'Maple St:Unit 4B', 'ADDR1': 'Maple St', 'ADDR2': 'Maple St Apartments', 'ADDR3': 'Unit 4B', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Oak Park:Smith', 'ADDR1': 'Oak Park', 'ADDR2': 'Oak Park Ave 12', 'ADDR4': 'Oak Park, IL 60302'}),
    ('C', {'NAME': 'Smith, John', 'ADDR1': 'John Smith', 'ADDR2': 'John Smith Building', 'ADDR4': 'Joliet, IL 60431', 'FIRSTNAME': 'John', 'LASTNAME': 'Smith'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Mon-Fri 8-5'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'U.S.'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'Gate code 4411'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'U.S.'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'www.acme.example'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'Rear entrance'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Illinois', 'ADDR5': 'bob@acme.example'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Phone: 217-555-0100'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'Attn Bob'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': '62704-1234'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Acct, 44556'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Account No, 10234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Customer ID, 55012'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Lower Level, 60601', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': 'Riverside Plaza, 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield,62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'St. Louis, 63101'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': 'Bldg 2', 'ADDR4': 'Main Plaza, Tower 1200'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Corporate Center, Ste. 1200'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Oak Court, N.E.'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': 'Oak Court', 'ADDR4': 'Rear, Bldg. 12345'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704 1234'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704, USA'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Boston, MA 2108'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 627041234'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Washington, D.C.'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Washington, D.C. 20001'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Ill.'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Ill. 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, Ill. 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Boston, MA 2108', 'ADDR5': 'Attn Bob'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': 'Acme', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'Acme Supply', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': 'Acme - Attn Bob', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': 'Acme', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': 'Acme', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': 'Acme', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme'}),
    ('C', {'NAME': 'Smith, John', 'ADDR1': 'John Smith', 'ADDR2': 'John Smith', 'ADDR3': '5 Elm Rd', 'ADDR4': 'Joliet, IL 60431', 'FIRSTNAME': 'John', 'LASTNAME': 'Smith'}),
    ('C', {'NAME': 'Acme', 'ADDR2': 'Acme', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Suite 4', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR2': 'Acme', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Suite 4', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Suite 4', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Inc'}),
    ('V', {'NAME': 'Acme', 'ADDR2': 'Acme Inc', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Inc'}),
    ('C', {'NAME': 'Acme', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR4': 'Springfield'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Remit: Acme Lockbox', 'ADDR2': 'PO Box 900', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ABC Plumbing', 'ADDR1': 'A.B.C. Plumbing, Inc.', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'ABC Plumbing Inc'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Bob Jones', 'ADDR2': 'Acme Supply', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Acme', 'ADDR1': '100 Main St', 'ADDR2': 'Suite 4', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Acme', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('C', {'NAME': 'Acme', 'BADDR1': 'Acme', 'BADDR2': '200 Bill St', 'BADDR4': 'Joliet, IL', 'BADDR5': 'Mon-Fri', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Mon-Fri'}),
    ('C', {'NAME': 'Acme', 'BADDR1': 'Acme', 'BADDR2': '200 Bill St', 'BADDR4': 'Joliet', 'BADDR5': 'Dock 2'}),
    ('C', {'NAME': 'Acme', 'BADDR1': 'Acme', 'BADDR2': '200 Bill St', 'BADDR4': 'Joliet, 60431'}),
    ('C', {'NAME': 'Acme', 'BADDR2': 'Acme', 'BADDR3': '200 Bill St', 'BADDR4': 'Joliet, IL 60431'}),
    ('C', {'NAME': 'Acme', 'ADDR2': 'Acme', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'SADDR1': 'Acme', 'SADDR2': '9 Ship', 'SADDR4': 'Lockport, IL', 'SADDR5': 'Dock 4'}),
    ('C', {'NAME': '12 Oak Ave:Kitchen', 'ADDR1': '12 Oak Ave', 'ADDR2': 'Springfield, IL 62704'}),
    ('C', {'NAME': '12 Oak Ave:Kitchen', 'ADDR1': 'Jones', 'ADDR2': '12 Oak Ave', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Jones:12 Oak Ave', 'ADDR1': 'Jones', 'ADDR2': '12 Oak Ave', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Jones:12 Oak Ave', 'ADDR1': '12 Oak Ave', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Jones:12 Oak Ave', 'ADDR1': '12 Oak Ave', 'ADDR2': 'Unit 3', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': '101 Holdings:Unit 4', 'ADDR1': '101 Holdings', 'ADDR2': '50 Pine St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': '101 Holdings', 'ADDR1': '101 Holdings', 'ADDR2': '50 Pine St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': '21st Century Supply', 'ADDR1': '21 Century Supply', 'ADDR2': '50 Pine St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': 'Oak Court', 'ADDR4': 'Springfield', 'ADDR5': '1200 Main St'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR4': 'Springfield', 'ADDR5': 'PO Box 1234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR4': 'Springfield, IL', 'ADDR5': '100 Main St'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': '555-0100 x12'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Fax 217.555.0101'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'c/o Kim'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Ship via UPS'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'PO Box 9', 'ADDR4': 'Springfield', 'ADDR5': 'Mon-Fri 8-5'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Acct 4471'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Rear dock', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL', 'ADDR4': 'Rear dock'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Store ID 55012'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Tax ID 36-1234567'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Member ID 10234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR4': 'Acct, 44556'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Lockbox, 60690'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704 U.S.A.'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704-1234 USA'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704, USA'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '1 Yonge St', 'ADDR4': 'Toronto, ON M5E 1E5 Canada'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL. 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield IL'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Saint Paul, Minn. 55101'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield,  IL  62704'}),
    ('V', {'NAME': 'Ohio Valley', 'ADDR1': 'Ohio Valley Electric, OH 45601', 'ADDR2': '100 Main St', 'ADDR4': 'Chillicothe, OH 45601'}),
    ('V', {'NAME': 'Ohio Valley', 'ADDR1': 'Chillicothe, OH 45601', 'ADDR2': '100 Main St', 'ADDR5': 'Lockbox, 60690'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Springfield, IL 62704', 'ADDR5': 'Acct, 44556'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Building C, 10234', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Suite 200, IL 62704', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'One Main Plaza, Springfield IL 62704', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme Supply, IL 62704', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Chicago, IL 60601', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'Springfield, IL 62704', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704 US'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Los Angeles, CA 90001 CA'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704 United States'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Albuquerque, New Mexico 87101 Mexico'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Toronto, ON M5E 1E5, Canada', 'COMPANYNAME': 'Acme Supply'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704 U.S.'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR4': 'USA'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Paris 75001, France'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'PO Box 12345 6789', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704  1234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'Route 9 Box 12345 1234', 'ADDR4': 'Springfield, IL'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Store 10234 5678', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'Attn: AP', 'ADDR3': '100 Main St', 'ADDR4': 'Lockbox, 60690', 'ADDR5': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Suite 400', 'ADDR5': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR4': 'Building C, 10234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR4': 'Rear dock'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR4': 'Springfield, IL'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR4': 'Dept, 55012'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Joliet, IL 60431', 'ADDR5': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Suite 4'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Springfield'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL', 'ADDR4': 'Rear Entrance'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL', 'ADDR4': 'Building B', 'ADDR5': 'Gate 4'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Main Plaza, Suite 1200', 'ADDR5': 'Springfield, IL'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Rear Building', 'ADDR5': 'Springfield, IL'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Loading Dock', 'ADDR5': 'Joliet'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'Oak Court', 'ADDR4': 'Springfield', 'ADDR5': '1200 Main St'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'Joliet, IL'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Rear Entrance', 'ADDR5': 'Joliet, IL'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Ill.', 'ADDR5': 'Mon-Fri'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Washington, D.C.', 'ADDR5': 'Rear'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Boston, MA 2108', 'ADDR5': 'Rear'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Paris, TX', 'ADDR5': 'Ring bell'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Astoria, 97103'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Astoria, 97103', 'ADDR5': 'Oregon'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Astoria, 97103', 'ADDR4': 'Rear dock'}),
    ('V', {'NAME': 'Acme', 'ADDR2': 'Acme Supply', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Smith, John', 'ADDR1': 'John Smith', 'ADDR2': 'John Smith', 'ADDR3': '5 Elm Rd', 'ADDR4': 'Joliet, IL 60431', 'FIRSTNAME': 'John', 'LASTNAME': 'Smith'}),
    ('V', {'NAME': 'Smith, John', 'ADDR1': 'Smith Plumbing', 'ADDR2': 'John Smith', 'ADDR3': '5 Elm Rd', 'ADDR4': 'Joliet, IL 60431', 'FIRSTNAME': 'John', 'LASTNAME': 'Smith'}),
    ('V', {'NAME': 'Smith, John', 'ADDR1': 'Smith Plumbing', 'ADDR2': 'John Smith', 'ADDR3': '5 Elm Rd', 'ADDR4': 'Joliet, IL 60431', 'COMPANYNAME': 'Smith Plumbing', 'FIRSTNAME': 'John', 'LASTNAME': 'Smith'}),
    ('C', {'NAME': 'Smith, John', 'ADDR1': 'Acme Supply', 'ADDR2': 'John Smith', 'ADDR3': '5 Elm Rd', 'ADDR4': 'Joliet, IL 60431', 'COMPANYNAME': 'Acme Supply', 'FIRSTNAME': 'John', 'LASTNAME': 'Smith'}),
    ('C', {'NAME': 'Jones:Kitchen', 'ADDR1': 'Jones', 'ADDR2': 'Kitchen', 'ADDR3': '44 Oak Ave', 'ADDR4': 'Lockport, IL 60441'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply, Inc.', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Inc'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'ACME SUPPLY INC', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Inc'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply Inc', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Inc.'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'The Acme Supply Co', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Co'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply Inc', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'ASI', 'ADDR1': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Inc'}),
    ('V', {'NAME': 'ASI', 'ADDR1': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'PO Box 9', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply Inc', 'COMPANYNAME': 'Acme Supply Inc'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply Inc', 'ADDR2': '100 Main St', 'ADDR3': 'Suite 2', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Attn: AP', 'COMPANYNAME': 'Acme Supply Inc'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply Inc', 'ADDR2': '100 Main St', 'ADDR3': 'Suite 2', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Attn: AP'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'BADDR5': 'USA'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'BADDR1': 'Bob Jones'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'BADDR1': 'Acme'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'SADDR1': 'Acme', 'SADDR2': '9 Ship Rd', 'SADDR4': 'Lockport, IL 60441'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'BADDR1': 'Acme', 'BADDR2': '1 Bill St', 'BADDR4': 'Joliet, IL 60431', 'BADDR5': 'Ring bell'}),
    ('C', {'NAME': 'Acme', 'BADDR2': 'Acme', 'BADDR3': '1 Bill St', 'BADDR4': 'Joliet, IL 60431'}),
    ('C', {'NAME': 'Acme', 'BADDR1': 'Acme', 'BADDR2': '1 Bill St', 'BADDR3': 'Joliet, IL', 'BADDR4': 'Rear', 'SADDR1': 'Acme', 'SADDR2': '9 Ship Rd', 'SADDR3': 'Lockport, IL 60441 USA'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Acct, 44556'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Member ID 10234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Store ID 55012'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'Lockbox, 60690'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'Vendor ID 77001'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Acct, 44556'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Illinois', 'ADDR5': 'Customer ID 55012'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Ref PA 19103'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield,  IL  62704-1234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL  62704 - 1234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL\t62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 627041234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704-'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704  1234'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Toronto, ON  M5E  1E5'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply, IL 62704', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Acct, 44556'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme Supply, IL 62704', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR4': 'Joliet, IL'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': 'PO Box 4', 'ADDR3': 'Lockbox, 60690', 'ADDR4': 'Springfield, IL'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'PO Box 4', 'ADDR3': 'Dept 4471, 60690', 'ADDR4': 'Springfield, IL'}),
    ('V', {'NAME': 'ASI', 'ADDR1': "Bob's Plumbing", 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Co'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Remit: Acme Lockbox', 'ADDR2': 'PO Box 900', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ABC', 'ADDR1': 'A.B.C. Plumbing, Inc.', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'ABC Plumbing Inc'}),
    ('C', {'NAME': 'ASI', 'ADDR1': 'Acme Supply Inc', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Inc.'}),
    ('C', {'NAME': 'ASI', 'ADDR1': "Bob's Plumbing", 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Co'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'Joliet, IL'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704-1234'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704-1234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Toronto M5E 1E5'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Lockbox 60690'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'PMB 12345'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main Street', 'ADDR3': 'Suite 4', 'ADDR4': 'Highway 12345'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704', 'ADDR5': 'Attn: AP'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704', 'ADDR5': 'Joliet, IL 60431'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'St. Louis 63101'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield  62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': 'Springfield 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 6270'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 H St', 'ADDR4': 'Washington, NE', 'ADDR5': 'Washington, DC 20002'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR4': 'Attn: Jane Roe, MD'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR4': 'Smith, Al'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': '62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Co'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Net 30, 2% 10'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Ill.', 'ADDR5': 'Store 12345'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Bldg 4, Ste 200', 'ADDR4': 'Springfield, IL'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply Co.', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Company'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Smith & Sons', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Smith and Sons'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Inc'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'RR 2', 'ADDR2': 'Box 45', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'One Main Plaza', 'ADDR2': 'PO Box 55', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Suite 200', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Attn: Accounts Payable', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Bob Jones', 'ADDR2': 'Acme Supply Inc', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Bob Jones', 'ADDR2': 'The Acme Supply', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Bob Jones', 'ADDR2': 'Acme Supply', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply', 'ADDR2': 'Bob Jones', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Hilton Garden Inn - 100 Main St', 'ADDR2': '200 Oak Ave', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR2': 'Bob Jones', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Bob Jones', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Bob Jones', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Rear Entrance', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Dock 4', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply', 'ADDR2': 'Acme Supply', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('C', {'NAME': 'ASI', 'ADDR1': 'Bob Jones', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('C', {'NAME': 'ASI', 'BADDR1': 'Bob Jones', 'BADDR2': 'Acme Supply', 'BADDR3': '100 Main St', 'BADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('C', {'NAME': 'ASI', 'BADDR1': 'Building C', 'BADDR2': '100 Main St', 'BADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'BADDR1': 'Acme', 'BADDR2': '200 Bill St'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'BADDR1': 'Acme', 'BADDR2': '200 Bill St'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'BADDR1': 'Acme', 'BADDR2': '200 Bill St', 'BADDR3': 'Joliet IL'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'BADDR4': 'Joliet, IL 60431'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'BADDR5': 'Canada'}),
    ('C', {'NAME': 'Acme', 'SADDR1': 'Acme', 'SADDR2': '9 Ship Rd', 'SADDR4': 'Lockport, IL 60441'}),
    ('C', {'NAME': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Fax 555-0100'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR3': 'Suite 4', 'ADDR4': 'Springfield, IL 62704', 'ADDR5': 'Rear door'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'Rear door'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield', 'ADDR5': 'Bldg 5, Ste 2'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield,62704-1234'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield , 62704'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, 62704', 'ADDR5': 'USA'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704 -'}),
    ('V', {'NAME': 'Acme', 'ADDR1': '1200 Lakeshore Road', 'ADDR2': 'Springfield,  IL  62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': '1200 Lakeshore Road', 'ADDR2': 'Springfield, IL 62704-'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '1 K St', 'ADDR4': 'Boston 2108'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '1 K St', 'ADDR4': 'Boston 2108'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '1 K St', 'ADDR4': 'Springfield 627041234'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '1 Yonge St', 'ADDR4': 'Toronto M5E1E5'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704', 'ADDR5': 'USA'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704 USA'}),
    ('V', {'NAME': 'Acme', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704-1234', 'ADDR5': 'Attn: AP'}),
    ('C', {'NAME': 'Crider', 'BADDR1': 'Critters Inc', 'BADDR2': '300 Main Street', 'BADDR3': 'Bayshore, CA 94326', 'COMPANYNAME': 'Critters, Inc'}),
    ('C', {'NAME': 'Crider', 'BADDR1': 'Criders Critters', 'BADDR2': '300 Main Street', 'BADDR3': 'Bayshore, CA 94326', 'COMPANYNAME': "Crider's Critters"}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply & Co'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'Acme Supply Corp', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Corporation'}),
    ('V', {'NAME': 'ASI', 'ADDR1': 'ACME', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704-1234'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Boston 2108'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 627041234'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704 USA'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 6270'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Toronto M5E 1E5'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Toronto M5E1E5'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Lockbox 60690'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'PMB 12345'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Highway 12345'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704'}),
    ('V', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704-1234', 'ADDR5': 'Attn: AP'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield 62704-1234'}),
    ('C', {'NAME': 'Acme Supply', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Boston 2108'}),
    ('C', {'NAME': 'Acme', 'ADDR1': 'Acme', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'BADDR1': 'Acme', 'BADDR2': '1 Bill St', 'BADDR3': 'Joliet, IL 60431', 'BADDR4': 'Ring bell'}),
    ('C', {'NAME': 'Acme', 'BADDR1': 'Acme', 'BADDR2': '1 Bill St', 'BADDR4': 'Joliet, IL 60431'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'Acme Supply Co.', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Company'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Inc'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'Smith & Sons', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Smith and Sons'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'Acme Supply Corp', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply Corporation'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'Acme Supply', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply & Co'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'ACME', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'Suite 200', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'RR 2', 'ADDR2': 'Box 45', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'Attn: Accounts Payable', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'Bob Jones', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'Bob Jones', 'ADDR2': 'Acme Supply', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
    ('V', {'NAME': 'Vend1', 'ADDR1': 'Bob Jones', 'ADDR2': 'Acme Supply Inc', 'ADDR3': '100 Main St', 'ADDR4': 'Springfield, IL 62704', 'COMPANYNAME': 'Acme Supply'}),
]
# fmt: on


# rows for each trigger, each place it stops, and the bill-to and ship-to reading
# fmt: off
MORE = [
    ("C", {"NAME": "Lo, Dana:4631 W Indian Trail", "FIRSTNAME": "Dana", "LASTNAME": "Lo", "BADDR1": "Dana Lo", "BADDR2": "1 Elm St", "BADDR3": "Middlefield, CA 98731", "SADDR1": "4631 W Indian Trail", "SADDR2": "Middlefield, CA 98731"}),
    ("C", {"NAME": "100 Main St", "BADDR1": "100 Main St", "BADDR2": "Springfield, IL 62704"}),
    ('V', {'NAME': 'Harbor Freight Lines', 'ADDR1': '4410 Dock St', 'ADDR2': 'Suite 12', 'ADDR3': 'Tacoma, WA 98421'}),
    ('V', {'NAME': 'Harbor Freight Lines', 'ADDR1': '4410 Dock St', 'ADDR2': 'Ste. 12', 'ADDR3': 'Tacoma WA 98421-1234', 'ADDR5': 'USA'}),
    ('V', {'NAME': 'Harbor Freight Lines', 'ADDR1': '4410 Dock St', 'ADDR2': '# 7', 'ADDR3': 'Tacoma, WA 98421'}),
    ('V', {'NAME': 'Harbor Freight Lines', 'ADDR1': '4410 Dock St', 'ADDR2': 'Apt 4B', 'ADDR3': 'Tacoma, WA 98421', 'ADDR4': 'Attn: AP'}),
    ('V', {'NAME': 'Harbor Freight Lines', 'COMPANYNAME': 'Harbor Freight Lines Inc', 'ADDR1': '4410 Dock St', 'ADDR2': 'Tacoma, WA 98421'}),
    ('V', {'NAME': 'Dayton Paper', 'ADDR1': 'P.O. Box 77', 'ADDR2': 'Dayton, OH 45401'}),
    ('V', {'NAME': 'Dayton Paper', 'ADDR1': 'PO Box 77', 'ADDR2': 'Dayton OH 45401', 'ADDR3': 'Rear dock'}),
    ('V', {'NAME': 'Dayton Paper', 'ADDR1': 'Post Office Box 77', 'ADDR2': 'Dayton, OH 45401', 'ADDR4': 'Ship via UPS'}),
    ('V', {'NAME': 'Dayton Paper', 'ADDR1': '12B Mill Rd', 'ADDR2': 'Dayton, OH 45401'}),
    ('V', {'NAME': 'Dayton Paper', 'ADDR1': '10-12 Mill Rd', 'ADDR2': 'Dayton, OH 45401', 'ADDR5': 'Canada'}),
    ('V', {'NAME': 'Maple Leaf Co', 'ADDR1': '1 Yonge St', 'ADDR2': 'Toronto, ON M5E 1E5'}),
    ('V', {'NAME': 'Maple Leaf Co', 'ADDR1': '1 Yonge St', 'ADDR2': 'Unit 9', 'ADDR3': 'Toronto ON M5E1E5'}),
    ('C', {'NAME': 'Diaz, Rosa', 'FIRSTNAME': 'Rosa', 'LASTNAME': 'Diaz', 'ADDR1': '77 Elm Ct', 'ADDR2': 'Ottawa, ON K1A 0B1'}),
    ('C', {'NAME': 'Diaz, Rosa', 'FIRSTNAME': 'Rosa', 'LASTNAME': 'Diaz', 'ADDR1': '77 Elm Ct', 'ADDR2': 'Apt 2', 'ADDR3': 'Joliet, IL 60431'}),
    ('C', {'NAME': 'Diaz, Rosa', 'FIRSTNAME': 'Rosa', 'LASTNAME': 'Diaz', 'COMPANYNAME': 'Diaz Design', 'ADDR1': '77 Elm Ct', 'ADDR2': 'Joliet IL 60431'}),
    ('V', {'NAME': '1200 Club', 'ADDR1': '1200 Club', 'ADDR2': 'Tacoma, WA 98421'}),
    ('V', {'NAME': 'Club', 'COMPANYNAME': '1200 Club', 'ADDR1': '1200 club', 'ADDR2': 'Tacoma, WA 98421'}),
    ('V', {'NAME': 'Club', 'PRINTAS': '1200 Club', 'ADDR1': ' 1200 Club ', 'ADDR2': 'Tacoma, WA 98421'}),
    ('V', {'NAME': 'Club', 'ADDR1': '1200 Club', 'ADDR2': '', 'ADDR3': 'Tacoma, WA 98421'}),
    ('V', {'NAME': 'Club', 'ADDR1': '4410 Dock St', 'ADDR2': 'Suite 12 North', 'ADDR3': 'Tacoma, WA 98421'}),
    ('V', {'NAME': 'Club', 'ADDR1': '4410 Dock St', 'ADDR2': 'Tacoma, WA 98421', 'ADDR4': 'Seattle, WA 98101'}),
    ('V', {'NAME': 'Club', 'ADDR1': '4410 Dock St', 'ADDR2': 'Tacoma, Washington 98421'}),
    ('V', {'NAME': 'Club', 'ADDR1': 'Box 12', 'ADDR2': 'Tacoma, WA 98421'}),
    ('V', {'NAME': 'Club', 'ADDR1': 'One Dock St', 'ADDR2': 'Tacoma, WA 98421'}),
    ('C', {'NAME': 'Club', 'ADDR1': '4410 Dock St', 'ADDR2': 'Tacoma, WA'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR3': 'Suite 4', 'ADDR5': 'Springfield IL 62704-1234'}),
    ('V', {'NAME': 'Pine Co', 'COMPANYNAME': 'Pine Supply LLC', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR3': 'Halifax, NS B3H 1A1'}),
    ('C', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield IL 62704'}),
    ('C', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '', 'ADDR3': '100 Main St', 'ADDR5': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': 'Springfield, IL 62704', 'ADDR3': '100 Main St'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR4': 'Rear dock'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704', 'ADDR5': 'Attn: AP'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Ottawa, ON  K1A 0B1'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Ottawa ON K1A0B1'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield IL 62704-1234'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Il 62704'}),
    ('C', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'East Bayshore CA 94327', 'ADDR5': 'USA'}),
    ('C', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': "Coeur d'Alene, ID 83814"}),
    ('C', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Winston-Salem NC 27101'}),
    ('C', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'FPO AP 96601'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Toronto, ON 12345'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, ZZ 62704'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Illinois 62704'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 6270'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL 62704 USA'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'OR 97000'}),
    ('V', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Astoria, 97103'}),
    ('C', {'NAME': 'Pine Co', 'ADDR1': 'Pine Co', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, IL', 'ADDR5': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Diaz, Rosa', 'FIRSTNAME': 'Rosa', 'LASTNAME': 'Diaz', 'BADDR1': 'Rosa Diaz', 'BADDR2': '77 Elm Ct', 'BADDR3': 'Joliet, IL 60431'}),
    ('C', {'NAME': 'Diaz, Rosa', 'FIRSTNAME': 'Rosa', 'LASTNAME': 'Diaz', 'BADDR1': 'Diaz, Rosa', 'BADDR2': '77 Elm Ct', 'BADDR3': 'Joliet IL 60431'}),
    ('C', {'NAME': 'Diaz, Rosa', 'FIRSTNAME': 'Rosa', 'LASTNAME': 'Diaz', 'MIDINIT': 'M', 'BADDR1': 'Rosa M. Diaz', 'BADDR2': '77 Elm Ct', 'BADDR3': 'Joliet, IL 60431'}),
    ('C', {'NAME': 'Diaz, Rosa', 'FIRSTNAME': 'Rosa', 'LASTNAME': 'Diaz', 'BADDR1': 'Ms. Rosa Diaz', 'BADDR2': '77 Elm Ct', 'BADDR3': 'Joliet, IL 60431'}),
    ('C', {'NAME': 'Diaz, Rosa:Kitchen', 'FIRSTNAME': 'Rosa', 'LASTNAME': 'Diaz', 'BADDR1': 'Rosa Diaz', 'BADDR2': '77 Elm Ct', 'BADDR3': 'Joliet, IL 60431', 'SADDR1': 'Kitchen', 'SADDR2': '9 Oak Ln', 'SADDR3': 'Lockport, IL 60441'}),
    ('C', {'NAME': 'Oak Props:Unit 4B', 'BADDR1': 'Oak Props', 'BADDR2': '12 Oak St', 'BADDR3': 'Apt 4B', 'BADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Oak Props', 'COMPANYNAME': 'Oak Properties, LLC', 'BADDR1': 'OAK PROPERTIES LLC', 'BADDR2': '12 Oak St', 'BADDR3': 'Springfield, IL 62704', 'BADDR4': 'Attn: Lee Park'}),
    ('C', {'NAME': 'Oak Props', 'PRINTAS': 'Oak Properties', 'BADDR1': 'Oak Properties', 'BADDR2': '12 Oak St', 'BADDR3': 'Springfield IL 62704'}),
    ('C', {'NAME': 'Oak Props', 'BADDR1': 'Lee Park', 'BADDR2': '12 Oak St', 'BADDR3': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Oak Props', 'BADDR1': 'Oak Props', 'BADDR2': '12 Oak St', 'BADDR3': 'Springfield, IL'}),
    ('C', {'NAME': 'Oak Props', 'BADDR1': 'Oak Props', 'BADDR2': 'Joliet, IL 60431', 'BADDR3': '12 Oak St', 'BADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Oak Props', 'BADDR1': 'Oak Props', 'BADDR2': '12 Oak St', 'BADDR3': 'Springfield, IL 62704', 'BADDR4': 'Gate code 4411'}),
    ('C', {'NAME': 'Oak Props', 'BADDR1': '12 Oak St', 'BADDR2': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Oak Props', 'BADDR1': 'Oak Props', 'BADDR2': '1 Yonge St', 'BADDR3': 'Toronto, ON M5E 1E5', 'BADDR4': 'Canada'}),
    ('C', {'NAME': 'Oak Props', 'BADDR1': 'Oak Props', 'BADDR2': '12 Oak St', 'BADDR3': 'Springfield, IL 62704', 'SADDR2': '9 Ship Rd', 'SADDR3': 'Dock 4', 'SADDR4': 'Lockport IL 60441'}),
    ('C', {'NAME': 'Oak Props', 'ADDR1': 'Oak Props', 'ADDR2': '1 Old Rd', 'ADDR4': 'Peoria, IL 61602', 'SADDR1': 'Oak Props', 'SADDR2': '9 Ship Rd', 'SADDR3': 'Lockport, IL 60441'}),
    ('C', {'NAME': 'Oak Props', 'ADDR1': 'Oak Props', 'ADDR2': '1 Old Rd', 'ADDR4': 'Peoria, IL 61602', 'BADDR1': 'Oak Props', 'BADDR2': '12 Oak St', 'BADDR3': 'Springfield, IL 62704'}),
    # round five: a vendor's ADDR1 that is not its company name stays
    ('V', {'NAME': 'Birch Supply', 'COMPANYNAME': 'Birch Supply', 'ADDR1': '500 Industrial Pkwy', 'ADDR2': 'Building C', 'ADDR3': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Birch Supply', 'COMPANYNAME': 'Birch Supply', 'ADDR1': 'PO Box 12', 'ADDR2': 'Dept 44', 'ADDR3': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Birch Supply', 'COMPANYNAME': 'Birch Supply', 'ADDR1': 'PO Box 12', 'ADDR2': 'Dept 44', 'ADDR4': 'Joliet, Illinois 60435'}),
    ('V', {'NAME': 'Birch Supply', 'COMPANYNAME': 'Birch Supply', 'ADDR1': 'Attn: Accounts Payable', 'ADDR2': '500 Industrial Pkwy', 'ADDR3': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Birch Supply', 'COMPANYNAME': 'Birch Supply', 'ADDR1': 'Lena Park', 'ADDR2': '500 Industrial Pkwy', 'ADDR4': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Birch Supply', 'COMPANYNAME': 'Birch Supply', 'ADDR1': 'BIRCH SUPPLY', 'ADDR2': '500 Industrial Pkwy', 'ADDR4': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Birch Supply', 'COMPANYNAME': 'Birch Supply', 'ADDR2': '500 Industrial Pkwy', 'ADDR3': 'Joliet, IL 60435'}),
    # an ID or reference note shaped like a city line
    ('V', {'NAME': 'Acme Tool', 'ADDR1': 'Acme Tool', 'ADDR2': '12 Main St', 'ADDR3': 'Joliet, IL 60435', 'ADDR5': 'Customer ID 10442'}),
    ('C', {'NAME': 'Rosa Diaz', 'ADDR1': 'Rosa Diaz', 'ADDR2': '12 Main St', 'ADDR3': 'Joliet, IL 60435', 'ADDR5': 'Store ID 55012'}),
    ('V', {'NAME': '84 Lumber Co', 'ADDR1': '84 Lumber', 'ADDR2': 'Joliet, IL 60435', 'ADDR5': 'Store ID 55012'}),
    ('V', {'NAME': 'Acme Tool', 'ADDR2': '12 Main St', 'ADDR3': 'Ref PA 19103'}),
    ('V', {'NAME': 'Acme Tool', 'ADDR1': 'Acme Tool', 'ADDR2': '12 Main St', 'ADDR4': 'Member ID 55012'}),
    ('V', {'NAME': 'Acme Tool', 'ADDR1': 'Acme Tool', 'ADDR2': 'Joliet, IL 60435', 'ADDR3': 'Lockport, IL 60441'}),
    ('C', {'NAME': 'Kim Lee', 'BADDR1': 'Kim Lee', 'BADDR2': '9 Oak Ave', 'BADDR3': 'Lockport, IL 60441', 'BADDR4': 'Customer ID 10442'}),
    ('C', {'NAME': 'Kim Lee', 'BADDR1': 'Kim Lee', 'BADDR2': '9 Oak Ave', 'BADDR3': 'Lockport, IL 60441', 'BADDR4': 'Joliet, IL 60435'}),
    ('C', {'NAME': 'Kim Lee', 'SADDR1': '9 Oak Ave', 'SADDR2': 'Lockport, IL 60441', 'SADDR3': 'Ref PA 19103'}),
    # a vendor company that starts with a number
    ('V', {'NAME': '84 Lumber Co', 'ADDR1': '84 Lumber', 'ADDR2': 'Joliet, IL 60435'}),
    ('V', {'NAME': '3M Company Co', 'ADDR1': '3M Company', 'ADDR2': 'Suite 5', 'ADDR3': 'Joliet, IL 60435'}),
    ('V', {'NAME': '84 Lumber Inc', 'COMPANYNAME': '84 Lumber Inc', 'ADDR1': '84 Lumber', 'ADDR2': 'Joliet, IL 60435'}),
    ('V', {'NAME': '84 Lumber', 'ADDR1': '84 Lumber Company', 'ADDR2': 'Bayshore, CA 94326'}),
    ('V', {'NAME': 'Three M', 'ADDR1': '3M Company', 'ADDR2': 'Saint Paul, MN 55144-1000'}),
    ('V', {'NAME': 'Flowers', 'ADDR1': '1-800 Flowers Inc', 'ADDR2': 'Carle Place, NY 11514'}),
    ('V', {'NAME': '84 Lumber', 'ADDR1': '84 Lumber Company', 'ADDR2': 'Ste 5', 'ADDR3': 'Eighty Four, PA 15330'}),
    ('V', {'NAME': '84 Lumber - Joliet', 'ADDR1': '84 Lumber', 'ADDR2': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Deli', 'ADDR1': '100 Main St Deli', 'ADDR2': 'Joliet, IL 60435'}),
    ('V', {'NAME': '100 Main St Deli', 'ADDR1': '100 Main St', 'ADDR2': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Gym', 'ADDR1': '24 Hour Fitness', 'ADDR2': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Corner', 'ADDR1': '7 Eleven Store 44', 'ADDR2': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Signs', 'ADDR1': '360 Signs', 'ADDR2': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Trail Co', 'ADDR1': '4631 W Indian Trail', 'ADDR2': 'Aurora, IL 60506'}),
    ('V', {'NAME': 'Oak Co', 'ADDR1': '12 Oak St NW', 'ADDR2': 'Unit 4', 'ADDR3': 'Aurora, IL 60506'}),
    # a bill-to that is only the name line: the ADDR lines give the bill-to
    ('C', {'NAME': 'Lo, Dana', 'FIRSTNAME': 'Dana', 'LASTNAME': 'Lo', 'BADDR1': 'Dana Lo', 'ADDR1': 'Dana Lo', 'ADDR2': '12 Maple St', 'ADDR4': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Acme', 'COMPANYNAME': 'Acme Corp', 'BADDR1': 'Acme Corp', 'BADDR2': 'Attn: Payables', 'BADDR3': '12 Maple St', 'BADDR4': 'Springfield, IL 62704', 'BADDR5': 'USA'}),
    # round six: a reference note ending in a state code that is also a word
    ('V', {'NAME': 'Acme Tool', 'ADDR1': 'Acme Tool', 'ADDR2': '12 Main St', 'ADDR3': 'Vendor ID 55012'}),
    ('C', {'NAME': 'Acme Tool', 'ADDR1': 'Acme Tool', 'ADDR2': '12 Main St', 'ADDR5': 'Client ID 10442'}),
    ('V', {'NAME': 'Acme Tool', 'ADDR1': '12 Main St', 'ADDR2': 'Supplier ID 83702'}),
    ('C', {'NAME': 'Acme Tool', 'BADDR1': 'Acme Tool', 'BADDR2': '12 Main St', 'BADDR3': 'Vendor ID 55012'}),
    ('C', {'NAME': 'Acme Tool', 'BADDR1': 'Acme Tool', 'BADDR2': '12 Main St', 'BADDR3': 'Vendor ID 55012', 'BADDR4': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Acme Tool', 'ADDR1': 'Acme Tool', 'ADDR2': '12 Main St', 'ADDR4': 'Job ID 12345'}),
    ('V', {'NAME': 'Acme Tool', 'ADDR1': 'Acme Tool', 'ADDR2': '12 Main St', 'ADDR3': 'Due IN 46204'}),
    ('V', {'NAME': 'Acme Tool', 'ADDR1': 'Acme Tool', 'ADDR2': '12 Main St', 'ADDR5': 'Call ME 04101'}),
    ('C', {'NAME': 'Acme Tool', 'ADDR1': 'Acme Tool', 'ADDR2': '12 Main St', 'ADDR3': 'Rep TX 75201'}),
    ('C', {'NAME': 'Acme Tool', 'ADDR1': 'Acme Tool', 'ADDR2': '12 Main St', 'ADDR3': 'Route MN 55012'}),
    ('V', {'NAME': 'Spud Farm', 'ADDR1': 'Spud Farm', 'ADDR2': '9 Field Rd', 'ADDR3': 'Boise, ID 83702'}),
    ('V', {'NAME': 'Spud Farm', 'ADDR1': 'Spud Farm', 'ADDR2': '9 Field Rd', 'ADDR4': 'Boise ID 83702'}),
    # round six: the old reading found a city, state and ZIP on ADDR4
    ('V', {'NAME': 'Acme', 'ADDR1': '100 Main St', 'ADDR2': 'Joliet, IL 60435', 'ADDR4': 'Springfield, Illinois 62704'}),
    ('V', {'NAME': 'Acme', 'ADDR1': '100 Main St', 'ADDR2': 'Joliet, IL 60435', 'ADDR4': 'Attn, Bob Jones'}),
    ('V', {'NAME': 'Acme', 'ADDR1': '100 Main St', 'ADDR2': 'Joliet, IL 60435', 'ADDR4': 'USA'}),
    # round six: the company name column against the old ADDR1 company
    ('V', {'NAME': 'Acme', 'COMPANYNAME': 'Acme Inc', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield, Illinois 62704'}),
    ('V', {'NAME': 'ASI', 'COMPANYNAME': 'Acme Supply Inc', 'ADDR1': 'ACME SUPPLY INC', 'ADDR2': '100 Main St', 'ADDR4': 'Springfield'}),
    ('V', {'NAME': 'ASI', 'COMPANYNAME': 'Acme Supply Inc', 'ADDR1': 'acme supply inc', 'ADDR2': '100 Main St', 'ADDR3': 'Springfield, IL 62704'}),
    ('V', {'NAME': 'ASI', 'COMPANYNAME': 'Acme Supply Inc', 'ADDR2': '100 Main St', 'ADDR4': 'Ottawa, ON  K1A 0B1'}),
    # round six: a numbered company ending in a street type (a known limit)
    ('V', {'NAME': 'Vend 21 J', 'ADDR1': '21 Jump Street', 'ADDR2': 'Joliet, IL 60435'}),
    ('V', {'NAME': 'Vend 5 St', 'ADDR1': '5 Star Drive', 'ADDR2': 'Suite 5', 'ADDR3': 'Joliet, IL 60435'}),
    # round six: a job or sub-customer named after a street with no street type
    ('C', {'NAME': 'Rummens, Susie:2877 S Rosebush', 'SADDR1': '2877 S Rosebush', 'SADDR2': 'Middlefield, CA 98731'}),
    ('C', {'NAME': 'Molotsi, Hugh:6856 Ocean View', 'BADDR1': '6856 Ocean View', 'BADDR2': 'Bayshore CA 94326'}),
    ('C', {'NAME': 'Maple Court:14 Maple Ct Unit 4B', 'BADDR1': '14 Maple Ct Unit 4B', 'BADDR2': 'Springfield, IL 62704'}),
    ('C', {'NAME': 'Hill Homes:7521 W. Vista Del Mar', 'SADDR1': '7521 W. Vista Del Mar', 'SADDR2': 'Bayshore, CA 94326'}),
    ('C', {'NAME': 'Box Co:PO Box 12', 'BADDR1': 'PO Box 12', 'BADDR2': 'Joliet, IL 60435'}),
    ('C', {'NAME': '1st Choice', 'BADDR1': '1st Choice', 'BADDR2': '12 Oak St', 'BADDR3': 'Joliet, IL 60435'}),
    # round seven: a number-led customer name is the name, not a street
    ('C', {'NAME': '3 Rivers Plumbing', 'BADDR1': '3 Rivers Plumbing', 'BADDR2': 'Dale Ortiz', 'BADDR3': '5 Fern Ln', 'BADDR4': 'Joliet, IL 60435'}),
    ('C', {'NAME': '84 Lumber', 'BADDR1': '84 Lumber', 'BADDR2': '5 Fern Ln', 'BADDR3': 'Joliet, IL 60435', 'SADDR1': '84 Lumber', 'SADDR2': '5 Fern Ln', 'SADDR3': 'Joliet, IL 60435'}),
    ('C', {'NAME': '84 Lumber', 'COMPANYNAME': '84 Lumber', 'ADDR1': '84 Lumber', 'ADDR2': '5 Fern Ln', 'ADDR4': 'Joliet, IL 60435', 'BADDR1': '84 Lumber', 'BADDR2': '5 Fern Ln', 'BADDR3': 'Joliet, IL 60435'}),
    ('C', {'NAME': 'Pine Co', 'COMPANYNAME': '24 Hour Fitness', 'BADDR1': '24 Hour Fitness', 'BADDR2': '5 Fern Ln', 'BADDR3': 'Joliet, IL 60435'}),
    ('C', {'NAME': '3M Company:Plant 2', 'BADDR1': '3M Company', 'BADDR2': '5 Fern Ln', 'BADDR3': 'Joliet, IL 60435'}),
    ('C', {'NAME': '9 Elm Homes:9 Elm Homes', 'BADDR1': '9 Elm Homes', 'BADDR2': '5 Fern Ln', 'BADDR3': 'Joliet, IL 60435'}),
    # round six: a real city with a label word (a known limit: no city read)
    ('C', {'NAME': 'Quill, Pat', 'FIRSTNAME': 'Pat', 'LASTNAME': 'Quill', 'BADDR1': 'Pat Quill', 'BADDR2': '12 Oak St', 'BADDR3': 'Ste. Genevieve, MO 63670'}),
]
# fmt: on


def _sample_rows() -> list:
    path = Path(__file__).parent / "fixtures" / "sample_qbmac_opening_balances.iif"
    parsed = parse_iif(path.read_text(encoding="utf-8", errors="replace"))
    return [("V", r) for r in parsed["VEND"]] + [("C", r) for r in parsed["CUST"]]


SAMPLE = _sample_rows()
ALL = SAMPLE + ROUNDS + MORE
# the rows read by ADDR1-5: every vendor, and a customer with no bill-to lines
ADDR_ROWS = [(k, r) for k, r in ALL if k == "V" or not _bill_lines_used(r)]
LIST_ROWS = [
    r
    for k, r in ALL
    if k == "C" and (any(_lines(r, "BADDR")) or any(_lines(r, "SADDR")))
]


def _ids(rows):
    return [f"{i}-{k}-{r['NAME'][:20]}" for i, (k, r) in enumerate(rows)]


def test_the_table_is_large_and_every_trigger_is_in_it():
    assert len(SAMPLE) == 37 + 65
    assert len(ALL) >= 500
    counts = {"T1": 0, "T2": 0, "T3": 0, "TC": 0, "none": 0}
    for _kind, row in ADDR_ROWS:
        for t in _triggers(_kind, row) or {"none"}:
            counts[t] += 1
    assert counts["T1"] >= 15, counts
    assert counts["T2"] >= 30, counts
    assert counts["T3"] >= 40, counts
    assert counts["TC"] >= 3, counts
    assert counts["none"] >= 150, counts
    assert len(LIST_ROWS) >= 60


@pytest.mark.parametrize("kind, row", ADDR_ROWS, ids=_ids(ADDR_ROWS))
def test_the_addr_lines_read_as_before_unless_a_trigger_holds(kind, row):
    ref = _main_reading(kind, row)
    company = row.get("COMPANYNAME", "").strip()
    got = _read(kind, row)
    triggers = _triggers(kind, row)
    if not triggers:
        assert got == ref
        return
    if triggers == {"TC"}:
        # only the company's spelling (or an empty ADDR1) departs
        assert got == {**ref, "company": company}
        return

    lines = _lines(row)
    # the lines the old reading took (ADDR1 is a customer's name line and a
    # vendor's company), and the lines a trigger reads: ADDR1 street-first,
    # ADDR5 as the last line; every word of them survives, as often as it
    # was there
    taken = lines[1:4]
    if "T1" in triggers or kind == "V":
        taken.append(lines[0])
    if triggers & {"T1", "T2"}:
        taken.append(lines[4])
    out = _words(*got.values())
    assert not _words(*taken) - out, (_words(*taken) - out, got)
    # nothing made up
    assert not out - _words(*lines, company), (out - _words(*lines, company), got)
    # whatever city, state and ZIP the old reading found is still found
    for k in ("city", "state", "zip"):
        if ref[k]:
            assert got[k], (k, got)
    old = (ref["city"], ref["state"], ref["zip"])
    new = (got["city"], got["state"], got["zip"])
    if all(old) and new != old:
        # the old reading split a two-word postal code at its space; nothing
        # else it found in full is read differently
        assert "T3" in triggers and not re.fullmatch(r"[A-Za-z]{2}", old[1]), got
    if "T3" in triggers:
        # only the city line is read differently
        assert got["company"] == _expected_company(kind, row, ref)
        assert {k: got[k] for k in FIELDS[1:3]} == {k: ref[k] for k in FIELDS[1:3]}
        assert (got["city"], got["state"], got["zip"]) == _strict_city_line(lines[3])
    if "T2" in triggers:
        at = max(i for i in (1, 2, 4) if lines[i])
        assert lines[at] not in (got["address1"], got["address2"])
        # no other line could have been the city line
        assert [i for i in range(5) if _strict_city_line(lines[i])] == [at]
        assert got["company"] == _expected_company(kind, row, ref)
        for k in ("address1", "address2"):
            assert got[k] in (ref[k], None)
        assert not (ref["city"] or ref["state"] or ref["zip"])
        assert got["city"] and got["state"] and got["zip"]
    if "T1" in triggers:
        assert got["address1"] == lines[0]
        assert not _strict_city_line(got["address2"] or "")
        assert got["company"] == (company or None)
        assert got["city"] and got["state"] and got["zip"]


@pytest.mark.parametrize("row", LIST_ROWS, ids=[r["NAME"][:20] for r in LIST_ROWS])
def test_the_bill_to_and_ship_to_lines_lose_nothing_but_the_name(row):
    f = _customer_fields(dict(row))
    for prefix, part in (("BADDR", "bill"), ("SADDR", "ship")):
        lines = [ln for ln in _lines(row, prefix) if ln]
        if prefix == "BADDR" and lines and not _bill_lines_used(row):
            # nothing but the name: the bill-to is read from ADDR1-5, and the
            # row is in ADDR_ROWS
            continue
        if not lines:
            if prefix == "SADDR":
                assert "ship_address1" not in f
            continue
        got = {k: f[f"{part}_{k}"] for k in FIELDS[1:]}
        kept = lines[1:] if _drops_first(row, lines) else lines
        out = _words(*got.values())
        assert not _words(*kept) - out, (prefix, got)
        assert not out - _words(*lines), (prefix, got)
        cities = [ln for ln in kept if _strict_city_line(ln)]
        if len(cities) == 1:
            assert (got["city"], got["state"], got["zip"]) == _strict_city_line(
                cities[0]
            )
        else:
            # no city line, or two to choose between: none is read
            assert (got["city"], got["state"], got["zip"]) == (None, None, None)
            cities = []
        streets = [ln for ln in kept if ln not in cities]
        assert got["address1"] == (streets[0] if streets else None)
        assert got["address2"] == (", ".join(streets[1:]) or None)


# Lines that are not city lines and vendor companies that start with a
# number, written down here rather than sorted by the import's own patterns:
# a row built from any of them fires no trigger and reads exactly as before.
NOT_CITY_LINES = [
    "Vendor ID 55012",
    "Client ID 10442",
    "Supplier ID 83702",
    "Cust ID 55012",
    "Job ID 12345",
    "Order ID 60435",
    "Site ID 12345",
    "Branch ID 12345",
    "Employee ID 12345",
    "Route MN 55012",
    "Rep TX 75201",
    "Due IN 46204",
    "Call ME 04101",
    "Box CO 80202",
    "Hours OK 73101",
    "Open OR 97201",
    "Bin PA 19103",
    "Store ID 55012",
    "Customer ID 10442",
    "Member ID 55012",
    "Ref PA 19103",
    "Dept MA 02110",
    "Attn AL 35203",
    "Net CA 90210",
    "Acct NY 10001",
    "Account TX 75201",
    "Lockbox IL 60690",
    "Tax ID 36-1234567",
    "Invoice OH 45401",
]
# with a comma the line reads as "City, ST": a note is refused there only by
# its label word
COMMA_NOTES = [
    "Store, ID 55012",
    "Vendor, ID 55012",
    "Client, ID 10442",
    "Customer, ID 10442",
    "Member, ID 55012",
    "Ref, PA 19103",
    "Dept, MA 02110",
    "Acct, NY 10001",
    "Rep, TX 75201",
    "Route, MN 55012",
]
# real city lines, as written, and what they give
CITY_LINES = [
    ("Springfield, IL 62704", ("Springfield", "IL", "62704")),
    ("Springfield IL 62704", ("Springfield", "IL", "62704")),
    ("Springfield,IL 62704-1234", ("Springfield", "IL", "62704-1234")),
    ("Bayshore CA 94326", ("Bayshore", "CA", "94326")),
    ("Boulder CO 80302", ("Boulder", "CO", "80302")),
    ("Scranton PA 18503", ("Scranton", "PA", "18503")),
    ("Boston MA 02108", ("Boston", "MA", "02108")),
    ("Dayton OH 45402", ("Dayton", "OH", "45402")),
    ("Dover DE 19901", ("Dover", "DE", "19901")),
    ("Kansas City, MO 64105", ("Kansas City", "MO", "64105")),
    ("St. Louis, MO 63101", ("St. Louis", "MO", "63101")),
    ("Boise, ID 83702", ("Boise", "ID", "83702")),
    ("Indianapolis, IN 46204", ("Indianapolis", "IN", "46204")),
    ("Portland, ME 04101", ("Portland", "ME", "04101")),
    ("Denver, CO 80202", ("Denver", "CO", "80202")),
    ("Tulsa, OK 74103", ("Tulsa", "OK", "74103")),
    ("Honolulu, HI 96813", ("Honolulu", "HI", "96813")),
    ("Columbus, OH 43215", ("Columbus", "OH", "43215")),
    ("Pago Pago, AS 96799", ("Pago Pago", "AS", "96799")),
    ("San Juan, PR 00901", ("San Juan", "PR", "00901")),
    ("APO AE 09012", ("APO", "AE", "09012")),
    ("Ottawa, ON  K1A 0B1", ("Ottawa", "ON", "K1A 0B1")),
    ("Toronto ON M5E1E5", ("Toronto", "ON", "M5E1E5")),
    ("Québec, QC G1R 4P5", ("Québec", "QC", "G1R 4P5")),
]
# real city lines not read, so the old reading stands: a state code that is
# also a word with no comma before it, and a city holding a label word
UNREAD_CITY_LINES = [
    "Boise ID 83702",
    "Indianapolis IN 46204",
    "Portland OR 97201",
    "Tulsa OK 74103",
    "Honolulu HI 96813",
    "Ste. Genevieve, MO 63670",
    "Ste. Anne, MB R5H 1C1",
]
NUMBERED_COMPANIES = [
    "84 Lumber",
    "84 Lumber Company",
    "3M Company",
    "24 Hour Fitness",
    "1 Stop Shop",
    "7 Eleven Store 44",
    "1-800 Flowers",
    "1-800 Flowers Inc",
    "360 Signs",
    "1200 Club",
    "21 Century Supply",
    "100 Main St Deli",
]


def _note_rows():
    rows = []
    for note in NOT_CITY_LINES:
        for kind in ("V", "C"):
            base = {"NAME": "Acme Tool", "ADDR1": "Acme Tool", "ADDR2": "12 Main St"}
            rows += [
                (kind, {**base, "ADDR3": note}),
                (kind, {**base, "ADDR4": note}),
                (kind, {**base, "ADDR3": "Joliet, IL 60435", "ADDR5": note}),
                (kind, {"NAME": "Acme Tool", "ADDR1": "12 Main St", "ADDR2": note}),
            ]
    return rows


def _numbered_rows():
    rows = []
    for company in NUMBERED_COMPANIES:
        for name in (company + " Co", "Vendor 9", company + " - Joliet"):
            rows += [
                {"NAME": name, "ADDR1": company, "ADDR2": "Joliet, IL 60435"},
                {"NAME": name, "ADDR1": company, "ADDR3": "Joliet, IL 60435"},
                {
                    "NAME": name,
                    "ADDR1": company,
                    "ADDR2": "Suite 5",
                    "ADDR3": "Joliet, IL 60435",
                },
                {
                    "NAME": name,
                    "ADDR1": company,
                    "ADDR2": "Suite 5",
                    "ADDR4": "Joliet, IL 60435",
                },
            ]
    return rows


NOTES = _note_rows()
NUMBERED = _numbered_rows()


@pytest.mark.parametrize("kind, row", NOTES, ids=_ids(NOTES))
def test_a_note_shaped_like_a_city_line_reads_as_before(kind, row):
    assert not _triggers(kind, row)
    assert _read(kind, row) == _main_reading(kind, row)


@pytest.mark.parametrize("note", NOT_CITY_LINES)
def test_a_note_above_the_real_city_line_stays_a_street_line(note):
    row = {
        "NAME": "Acme Tool",
        "ADDR1": "Acme Tool",
        "ADDR2": "12 Main St",
        "ADDR3": note,
        "ADDR5": "Joliet, IL 60435",
    }
    assert _read("V", row) == {
        "company": "Acme Tool",
        "address1": "12 Main St",
        "address2": note,
        "city": "Joliet",
        "state": "IL",
        "zip": "60435",
    }


@pytest.mark.parametrize("row", NUMBERED, ids=[r["NAME"][:20] for r in NUMBERED])
def test_a_vendor_company_that_starts_with_a_number_stays_the_company(row):
    assert "T1" not in _triggers("V", row)
    got, ref = _read("V", row), _main_reading("V", row)
    assert got["company"] == row["ADDR1"] == ref["company"]
    for k in ("address1", "address2"):
        assert got[k] in (ref[k], None)


def test_neither_is_read_as_a_city_line_or_a_street():
    for line in NOT_CITY_LINES:
        assert _strict_city_line(line) is None, line
    for line in COMMA_NOTES:
        assert _strict_city_line(line) is None, line
    for company in NUMBERED_COMPANIES:
        assert not _STREET.match(company), company


def test_the_city_line_table():
    """Written by hand, apart from the import's patterns."""
    for line, parts in CITY_LINES:
        assert _strict_city_line(line) == parts, line
    for line in UNREAD_CITY_LINES:
        assert _strict_city_line(line) is None, line


# companies named with a number that end in a street type: with a city line
# under them and a NAME that is not the same, they read as a street-first
# address. A known limit: the company is left empty, every word is kept.
STREET_NAMED_COMPANIES = [
    "21 Jump Street",
    "4 Seasons Way",
    "5 Star Drive",
    "180 Degrees Lane",
    "2 Guys Pizza Pl",
    "1 Hotel Way",
]


def test_a_numbered_company_ending_in_a_street_type():
    for company in STREET_NAMED_COMPANIES:
        row = {"NAME": "Vendor 9", "ADDR1": company, "ADDR2": "Joliet, IL 60435"}
        assert _read("V", row) == {
            "company": None,
            "address1": company,
            "address2": None,
            "city": "Joliet",
            "state": "IL",
            "zip": "60435",
        }
        # named the same, it stays the company, as it always did
        row["NAME"] = company
        assert _read("V", row)["company"] == company
        assert _read("V", row)["address1"] is None


def test_a_bill_to_first_line_named_after_its_street_is_kept():
    for name, line in [
        ("Rummens, Susie:2877 S Rosebush", "2877 S Rosebush"),
        ("Molotsi, Hugh:6856 Ocean View", "6856 Ocean View"),
        ("Maple Court:14 Maple Ct Unit 4B", "14 Maple Ct Unit 4B"),
        ("Hill Homes:7521 W. Vista Del Mar", "7521 W. Vista Del Mar"),
        ("Box Co:PO Box 12", "PO Box 12"),
    ]:
        row = {"NAME": name, "BADDR1": line, "BADDR2": "Bayshore CA 94326"}
        row.update(SADDR1=line, SADDR2="Bayshore, CA 94326")
        f = _customer_fields(row)
        for part in ("bill", "ship"):
            got = [f[f"{part}_{k}"] for k in FIELDS[1:]]
            assert got == [line, None, "Bayshore", "CA", "94326"], (part, got)


def test_a_property_named_by_its_street_keeps_the_street():
    """The name is the block's only street line, so it stays: a property with
    a unit under it, and a customer whose whole name is its address."""
    for name in ["12 Larkspur Ln:Unit 2", "12 Larkspur Ln", "100 Main St"]:
        line = name.split(":")[0]
        row = {"NAME": name, "BADDR1": line, "BADDR2": "Unit 2"}
        row.update(BADDR3="Joliet, IL 60435")
        row.update(SADDR1=line, SADDR2="Unit 2", SADDR3="Joliet, IL 60435")
        f = _customer_fields(row)
        for part in ("bill", "ship"):
            got = [f[f"{part}_{k}"] for k in FIELDS[1:]]
            assert got == [line, "Unit 2", "Joliet", "IL", "60435"], (name, part, got)


def test_a_bill_to_first_line_that_is_a_number_led_name_is_left_off():
    rows = [
        {"NAME": "3 Rivers Plumbing", "BADDR1": "3 Rivers Plumbing"},
        {"NAME": "84 Lumber", "BADDR1": "84 Lumber"},
        {
            "NAME": "Pine Co",
            "COMPANYNAME": "24 Hour Fitness",
            "BADDR1": "24 Hour Fitness",
        },
        {"NAME": "Pine Co", "PRINTAS": "1-800 Flowers", "BADDR1": "1-800 Flowers"},
        {"NAME": "3M Company:Plant 2", "BADDR1": "3M Company"},
        {"NAME": "9 Elm Homes:9 Elm Homes", "BADDR1": "9 Elm Homes"},
    ]
    for row in rows:
        row.update(BADDR2="Dale Ortiz", BADDR3="5 Fern Ln", BADDR4="Joliet, IL 60435")
        for i in (1, 2, 3, 4):
            row[f"SADDR{i}"] = row[f"BADDR{i}"]
        f = _customer_fields(row)
        for part in ("bill", "ship"):
            got = [f[f"{part}_{k}"] for k in FIELDS[1:]]
            assert got == ["Dale Ortiz", "5 Fern Ln", "Joliet", "IL", "60435"], (
                row["NAME"],
                part,
                got,
            )
    row = {
        "NAME": "84 Lumber",
        "COMPANYNAME": "84 Lumber",
        "ADDR1": "84 Lumber",
        "ADDR2": "5 Fern Ln",
        "ADDR4": "Joliet, IL 60435",
        "BADDR1": "84 Lumber",
        "BADDR2": "5 Fern Ln",
        "BADDR3": "Joliet, IL 60435",
    }
    f = _customer_fields(row)
    got = [f[f"bill_{k}"] for k in FIELDS[1:]]
    assert got == ["5 Fern Ln", None, "Joliet", "IL", "60435"]


def test_a_numbered_company_with_the_city_on_the_next_line():
    """It stays the company; the city line under it gives the city."""
    for company in NUMBERED_COMPANIES:
        row = {"NAME": "Vendor 9", "ADDR1": company, "ADDR2": "Joliet, IL 60435"}
        assert not _street_first(row, _lines(row), True)
        assert _read("V", row) == {
            "company": company,
            "address1": None,
            "address2": None,
            "city": "Joliet",
            "state": "IL",
            "zip": "60435",
        }


def test_a_vendors_first_line_is_kept_beside_its_company_name():
    row = {
        "NAME": "Birch Supply",
        "COMPANYNAME": "Birch Supply",
        "ADDR1": "500 Industrial Pkwy",
        "ADDR2": "Building C",
        "ADDR3": "Joliet, IL 60435",
    }
    assert _read("V", row) == {
        "company": "500 Industrial Pkwy",
        "address1": "Building C",
        "address2": None,
        "city": "Joliet",
        "state": "IL",
        "zip": "60435",
    }
    row["ADDR1"] = "birch supply"
    assert _read("V", row)["company"] == "Birch Supply"


def test_a_bill_to_of_only_the_name_leaves_the_addr_lines_in_charge():
    row = {
        "NAME": "Lo, Dana",
        "FIRSTNAME": "Dana",
        "LASTNAME": "Lo",
        "BADDR1": "Dana Lo",
        "ADDR1": "Dana Lo",
        "ADDR2": "12 Maple St",
        "ADDR4": "Springfield, IL 62704",
    }
    assert _read("C", row) == _main_reading("C", row)


def test_a_dropped_first_line_is_one_of_the_rows_names():
    """The bill-to's first line comes off only when it is the row's name,
    company, print-as name or First [M] Last / Last, First, whatever its
    case and punctuation."""
    row = {
        "NAME": "Diaz, Rosa:Kitchen",
        "COMPANYNAME": "Diaz Design, Inc.",
        "PRINTAS": "R. Diaz",
        "FIRSTNAME": "Rosa",
        "MIDINIT": "M",
        "LASTNAME": "Diaz",
    }
    for line in [
        "Diaz, Rosa:Kitchen",
        "diaz rosa",
        "Kitchen",
        "Diaz Design Inc",
        "R Diaz",
        "Rosa Diaz",
        "Rosa M. Diaz",
        "Diaz, Rosa",
    ]:
        assert _plain(line) in _row_names(row), line
    for line in ["Ms. Rosa Diaz", "Rosa Diaz Design", "Diaz Kitchen", "Rosa"]:
        assert _plain(line) not in _row_names(row), line


# ── SlowBooks' own export, imported again, reads as it always did ─────────


def _export(client, kind):
    r = client.get(f"/api/iif/export/{kind}")
    assert r.status_code == 200, r.text
    return parse_iif(r.content.decode("cp1252"))


ADDRESSES = [
    dict(
        address1="12 Elm St", address2="Suite 4", city="Joliet", state="IL", zip="60435"
    ),
    dict(address1="12 Elm St", city="Joliet", state="IL"),  # no ZIP
    dict(address1="12 Elm St", state="OR", zip="97000"),  # no city
    dict(address1="12 Elm St", city="Joliet"),  # a city alone
    dict(address1="12 Elm St"),  # no city line
]


def test_vendors_exported_and_imported_again_read_as_before(
    client, db_session, seed_accounts
):
    from app.models.contacts import Vendor
    from app.services.iif_import import import_vendors

    made = []
    for i, a in enumerate(ADDRESSES):
        for company in (None, f"Vendor {i}", f"Vendor {i} Supply LLC"):
            name = f"Vendor {i}" + ("" if company is None else f" {len(made)}")
            db_session.add(Vendor(name=name, company=company, is_active=True, **a))
            made.append((name, company, a))
    db_session.commit()
    rows = _export(client, "vendors")["VEND"]
    for row in rows:
        assert _read("V", row) == _main_reading("V", row), row
    db_session.query(Vendor).delete()
    db_session.commit()
    assert import_vendors(db_session, rows)["imported"] == len(made)
    for name, company, a in made:
        v = db_session.query(Vendor).filter_by(name=name).one()
        row = next(r for r in rows if r["NAME"] == name)
        assert {k: getattr(v, k) for k in FIELDS} == _main_reading("V", row)
        assert v.company == (company or name)
        assert (v.address1, v.address2) == (a["address1"], a.get("address2"))
        if a.get("city") and (a.get("state") or not a.get("zip")):
            assert (v.city, v.state, v.zip) == (a["city"], a.get("state"), a.get("zip"))


def test_customers_and_sub_customers_exported_and_imported_again_read_as_before(
    client, db_session, seed_accounts
):
    from app.models.contacts import Customer
    from app.services.iif_import import import_customers

    made = []
    for i, a in enumerate(ADDRESSES):
        for company in (None, f"Customer {i}", f"Customer {i} Holdings LLC"):
            name = f"Customer {i}" + ("" if company is None else f" {len(made)}")
            c = Customer(
                name=name,
                company=company,
                is_active=True,
                **{f"bill_{k}": v for k, v in a.items()},
            )
            db_session.add(c)
            db_session.flush()
            made.append((name, company, a))
            sub = Customer(
                name=f"Unit {len(made)}",
                parent_customer_id=c.id,
                is_active=True,
                **{f"bill_{k}": v for k, v in a.items()},
            )
            db_session.add(sub)
            made.append((sub.name, None, a))
    db_session.commit()
    rows = _export(client, "customers")["CUST"]
    assert len(rows) == len(made)
    for row in rows:
        assert _read("C", row) == _main_reading("C", row), row
    db_session.query(Customer).filter(Customer.parent_customer_id.isnot(None)).delete()
    db_session.query(Customer).delete()
    db_session.commit()
    assert import_customers(db_session, rows, sub_customers=True)["imported"] == len(
        made
    )
    for name, company, a in made:
        c = db_session.query(Customer).filter_by(name=name).one()
        row = next(r for r in rows if r["NAME"].split(":")[-1] == name)
        got = {"company": c.company}
        got.update({k: getattr(c, f"bill_{k}") for k in FIELDS[1:]})
        assert got == _main_reading("C", row)
        assert c.company == company
        assert (c.bill_address1, c.bill_address2) == (a["address1"], a.get("address2"))
        assert c.ship_address1 is None
