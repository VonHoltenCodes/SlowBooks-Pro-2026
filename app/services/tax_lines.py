# ============================================================================
# Tax lines (#1574) — a company's own lines on each tax worksheet, and which
# line each income, cost of goods sold and expense account lands on.
#
# A worksheet is one of Schedule C, Form 1065, Form 1120, Form 1120-S (the
# returns the entity type picks, #488) or the company's own lines. Until a
# company changes one, a worksheet is its starting set exactly as SlowBooks
# Pro ships it, read from the tables below and never written by a read
# (#662): the same lines, the same defaults by account number and type, and
# the mappings saved before 2.33.0 (tax_category_mappings) read as they always
# were. The first change saves the worksheet (tax_worksheets, tax_lines,
# tax_line_assignments) and from then on the saved copy is the worksheet: the
# company renames, adds, removes and reorders lines and moves accounts
# between them, and the software never has to change for a new form.
#
# An account placed by hand keeps its line; any other account takes its
# default line: the starting set's line for its account number (the seeded
# chart), else the set's line for its type. A line is named for good by its
# `key` (the starting set's line number, or u1, u2… for a line the company
# added), so renaming or renumbering a line never moves an account.
#
# A worksheet for preparing a return, not the return and not tax advice.
# ============================================================================

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy.orm import Session

from app.models.accounts import Account, AccountType
from app.models.tax import (
    TaxCategoryMapping,
    TaxLine,
    TaxLineAssignment,
    TaxWorksheet,
)
from app.services.tax_export import TAX_FORMS

# Which total a line adds to. The report keeps its three old parts
# (income, deduction, expense) for every reader from before.
KINDS = {
    "receipts": ("Gross receipts", "income"),
    "returns": ("Returns and allowances", "deduction"),
    "cost": ("Cost of goods sold", "deduction"),
    "income": ("Other income", "income"),
    "expense": ("Expense or deduction", "expense"),
}
PL_TYPES = (AccountType.INCOME, AccountType.COGS, AccountType.EXPENSE)


class TaxLineError(Exception):
    """A change the worksheet refuses: the status and the sentence."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


# ---------------------------------------------------------------------------
# The starting sets. Each names the form and revision its lines were taken
# from. The four entity sets are the tables the report has drawn since
# #488 (app/services/tax_export.py), checked line by line against the
# current IRS forms on 2026-12-17: Form 1065 (2026), Form 1120 (2025, the
# current revision) and Form 1120-S (2026), page 1 of each. Schedule C keeps
# SlowBooks Pro's original lines, so a company's figures never move under it;
# the 2026 Schedule C renumbered lines 16 and 27, and is its own set.
# ---------------------------------------------------------------------------


def _kinded(lines, receipts, returns):
    out = []
    for code, label, part in lines:
        if part == "income":
            kind = "receipts" if code == receipts else "income"
        elif part == "deduction":
            kind = "returns" if code == returns else "cost"
        else:
            kind = "expense"
        out.append((code, label, kind))
    return out


def _from_form(key, form, name, source):
    spec = TAX_FORMS[form]
    return {
        "key": key,
        "name": name,
        "source": source,
        "form": form,
        "title": spec["title"],
        "lines": _kinded(spec["lines"], spec["receipts_line"], spec["returns_line"]),
        "defaults": spec["defaults"],
        "type_default": spec["type_default"],
        "aliases": spec["aliases"],
        "summary": spec["summary"],
    }


# Schedule C (Form 1040), 2026, Part I and Part II, as printed on the form
# (irs.gov/pub/irs-pdf/f1040sc.pdf, "Schedule C (Form 1040) 2026"): interest
# is 16a mortgage, 16b vehicle loan and 16c other, and other expenses moved
# to 27b, with 27a the energy efficient commercial buildings deduction.
SCHEDULE_C_2026_LINES = [
    ("1", "Gross receipts or sales", "receipts"),
    ("2", "Returns and allowances", "returns"),
    ("4", "Cost of goods sold", "cost"),
    ("6", "Other income", "income"),
    ("8", "Advertising", "expense"),
    ("9", "Car and truck expenses", "expense"),
    ("10", "Commissions and fees", "expense"),
    ("11", "Contract labor", "expense"),
    ("12", "Depletion", "expense"),
    ("13", "Depreciation and section 179 expense deduction", "expense"),
    ("14", "Employee benefit programs", "expense"),
    ("15", "Insurance (other than health)", "expense"),
    ("16a", "Interest - mortgage (paid to banks, etc.)", "expense"),
    ("16b", "Interest - vehicle loan", "expense"),
    ("16c", "Interest - other", "expense"),
    ("17", "Legal and professional services", "expense"),
    ("18", "Office expense", "expense"),
    ("19", "Pension and profit-sharing plans", "expense"),
    ("20a", "Rent or lease - vehicles, machinery, and equipment", "expense"),
    ("20b", "Rent or lease - other business property", "expense"),
    ("21", "Repairs and maintenance", "expense"),
    ("22", "Supplies", "expense"),
    ("23", "Taxes and licenses", "expense"),
    ("24a", "Travel", "expense"),
    ("24b", "Deductible meals", "expense"),
    ("25", "Utilities", "expense"),
    ("26", "Wages", "expense"),
    ("27a", "Energy efficient commercial buildings deduction", "expense"),
    ("27b", "Other expenses", "expense"),
]
_SC_ORIGINAL = TAX_FORMS["Schedule C"]
SCHEDULE_C_2026_DEFAULTS = {
    number: ("27b" if line == "27a" else line)
    for number, line in _SC_ORIGINAL["defaults"].items()
}

# Rows under the lines for a set with no form behind it.
_OWN_SUMMARY = [
    ("gross_receipts", "Gross receipts", ""),
    ("returns_and_allowances", "Returns and allowances", ""),
    ("cost_of_goods_sold", "Cost of goods sold", ""),
    ("gross_profit", "Gross profit", ""),
    ("other_income", "Other income", ""),
    ("gross_income", "Total income", ""),
    ("total_expenses", "Total expenses and deductions", ""),
    ("net_profit", "Net income (loss)", ""),
]

STARTING_SETS = {
    "schedule_c": _from_form(
        "schedule_c",
        "Schedule C",
        "Schedule C, SlowBooks Pro's original lines",
        "The Schedule C lines SlowBooks Pro has always drawn. Lines 16 "
        "and 27 follow an earlier revision of the form; the 2026 Schedule C "
        "is its own starting set.",
    ),
    "schedule_c_2026": {
        "key": "schedule_c_2026",
        "name": "Schedule C (Form 1040), 2026",
        "source": "IRS Schedule C (Form 1040), 2026, Parts I and II.",
        "form": "Schedule C",
        "title": "Schedule C - Profit or Loss from Business",
        "lines": SCHEDULE_C_2026_LINES,
        "defaults": SCHEDULE_C_2026_DEFAULTS,
        "type_default": {
            AccountType.INCOME: "1",
            AccountType.COGS: "4",
            AccountType.EXPENSE: "27b",
        },
        "aliases": {"27": "27b", "16": "16c"},
        "summary": _SC_ORIGINAL["summary"],
    },
    "form_1065": _from_form(
        "form_1065",
        "Form 1065",
        "Form 1065, 2026, page 1",
        "IRS Form 1065, U.S. Return of Partnership Income, 2026, page 1.",
    ),
    "form_1120": _from_form(
        "form_1120",
        "Form 1120",
        "Form 1120, 2025, page 1",
        "IRS Form 1120, U.S. Corporation Income Tax Return, 2025 (the "
        "current revision), page 1.",
    ),
    "form_1120s": _from_form(
        "form_1120s",
        "Form 1120-S",
        "Form 1120-S, 2026, page 1",
        "IRS Form 1120-S, U.S. Income Tax Return for an S Corporation, "
        "2026, page 1.",
    ),
    "empty": {
        "key": "empty",
        "name": "No lines: build your own",
        "source": "Lines the company adds itself.",
        "form": "",
        "title": "Own tax lines",
        "lines": [],
        "defaults": {},
        "type_default": {},
        "aliases": {},
        "summary": _OWN_SUMMARY,
    },
}

# The worksheets: (name the report prints as its form, starting set, the
# starting sets it may start over from).
WORKSHEETS = {
    "schedule_c": ("Schedule C", "schedule_c", ("schedule_c", "schedule_c_2026")),
    "form_1065": ("Form 1065", "form_1065", ("form_1065",)),
    "form_1120": ("Form 1120", "form_1120", ("form_1120",)),
    "form_1120s": ("Form 1120-S", "form_1120s", ("form_1120s",)),
    "own": ("Own tax lines", "empty", tuple(STARTING_SETS)),
}
FORM_WORKSHEET = {form: slug for slug, (form, _s, _a) in WORKSHEETS.items()}
_ENTITY_SLUGS = ("schedule_c", "form_1065", "form_1120", "form_1120s")


# ---------------------------------------------------------------------------
# A worksheet in memory, saved or not
# ---------------------------------------------------------------------------


@dataclass
class Line:
    key: str
    code: str
    label: str
    kind: str

    @property
    def text(self) -> str:
        """What the report prints: "Line 18 - Office expense", or the bare
        label of a line with no number."""
        return f"Line {self.code} - {self.label}" if self.code else self.label


@dataclass
class Sheet:
    slug: str
    starting_set: str
    saved: bool
    draws_report: bool
    lines: list[Line] = field(default_factory=list)
    # account id -> line key, or None for "no tax line": the accounts placed
    # by hand
    placed: dict[int, Optional[str]] = field(default_factory=dict)

    @property
    def form(self) -> str:
        return WORKSHEETS[self.slug][0]

    @property
    def spec(self) -> dict:
        return STARTING_SETS[self.starting_set]

    def line(self, key: Optional[str]) -> Optional[Line]:
        if key is None:
            return None
        for ln in self.lines:
            if ln.key == key:
                return ln
        return None

    def default_key(self, acct: Account) -> Optional[str]:
        """The starting set's line for the account: its number's line in
        the seeded chart when the account is of the seeded kind (an
        imported chart's 5000 may be Advertising, not COGS), else its
        type's line. None when the worksheet has no such line."""
        spec = self.spec
        by_code = {code: kind for code, _label, kind in spec["lines"]}
        fallback = spec["type_default"].get(acct.account_type)
        code = spec["defaults"].get(acct.account_number or "")
        if code is not None and fallback is not None:
            if KINDS[by_code[code]][1] != KINDS[by_code[fallback]][1]:
                code = None
        if code is None:
            code = fallback
        return code if self.line(code) is not None else None

    def key_of(self, acct: Account) -> Optional[str]:
        """The line the account lands on, or None for no line."""
        if acct.id in self.placed:
            key = self.placed[acct.id]
            return key if self.line(key) is not None else None
        return self.default_key(acct)


def tax_line_id(tax_line: Optional[str], spec: dict) -> Optional[str]:
    """The line of a starting set a pre-2.33.0 mapping names ("Line 18",
    "Schedule C, Line 20b", "Line 27 - Other"), or None."""
    if not tax_line:
        return None
    m = re.search(r"\bline\s*(\d{1,2}[abc]?)\b", tax_line, re.IGNORECASE)
    if not m:
        return None
    lid = m.group(1).lower()
    lid = spec["aliases"].get(lid, lid)
    codes = {code for code, _l, _k in spec["lines"]}
    return lid if lid in codes else None


# The kind of the line a mapping's own label makes: where the account's
# type counted it before 2.33.0.
_LABEL_KIND = {
    AccountType.INCOME: "income",
    AccountType.COGS: "cost",
    AccountType.EXPENSE: "expense",
}


def _shipped(slug: str, db: Session) -> Sheet:
    """The worksheet as shipped: its starting set's lines, with the
    pre-2.33.0 mappings read the way the report always read them. A mapping
    that names one of the form's lines puts the account there; one that
    names none keeps its own label as a line of its own, after the line of
    the account's type, in label order."""
    start = WORKSHEETS[slug][1]
    spec = STARTING_SETS[start]
    lines = [Line(code, code, label, kind) for code, label, kind in spec["lines"]]
    sheet = Sheet(slug, start, saved=False, draws_report=False, lines=lines)
    if slug not in _ENTITY_SLUGS:
        return sheet
    rows = (
        db.query(TaxCategoryMapping, Account)
        .join(Account, Account.id == TaxCategoryMapping.account_id)
        .all()
    )
    own: dict[tuple[str, str], list[int]] = {}  # (label, kind) -> accounts
    for mapping, acct in rows:
        if acct.account_type not in PL_TYPES or not mapping.tax_line:
            continue
        key = tax_line_id(mapping.tax_line, spec)
        if key is not None:
            sheet.placed[acct.id] = key
        else:
            own.setdefault(
                (mapping.tax_line, _LABEL_KIND[acct.account_type]), []
            ).append(acct.id)
    if not own:
        return sheet
    order = {code: i for i, (code, _l, _k) in enumerate(spec["lines"])}
    # the line of each kind's type, which the label lines follow
    after = {
        _LABEL_KIND[t]: spec["type_default"][t]
        for t in PL_TYPES
        if t in spec["type_default"]
    }
    added = sorted(own, key=lambda lk: (order[after[lk[1]]], lk[0], lk[1]))
    for n, (label, kind) in enumerate(added, start=1):
        line = Line(f"u{n}", "", label[:120], kind)
        for acct_id in own[(label, kind)]:
            sheet.placed[acct_id] = line.key
        # after the type's line and the label lines before it
        at = max(
            i
            for i, ln in enumerate(sheet.lines)
            if ln.key == after[kind] or (ln.key.startswith("u") and ln.kind == kind)
        )
        sheet.lines.insert(at + 1, line)
    return sheet


def load(db: Session, slug: str) -> Sheet:
    """A worksheet: the saved copy, or the shipped one. Never writes."""
    if slug not in WORKSHEETS:
        raise TaxLineError(404, f"There is no tax worksheet named {slug!r}.")
    row = db.query(TaxWorksheet).filter(TaxWorksheet.slug == slug).first()
    if row is None:
        return _shipped(slug, db)
    start = row.starting_set if row.starting_set in STARTING_SETS else "empty"
    sheet = Sheet(slug, start, saved=True, draws_report=bool(row.draws_report))
    sheet.lines = [
        Line(ln.key, ln.code or "", ln.label, ln.kind)
        for ln in sorted(row.lines, key=lambda r: (r.position, r.id))
    ]
    for a in (
        db.query(TaxLineAssignment)
        .filter(TaxLineAssignment.worksheet_id == row.id)
        .all()
    ):
        sheet.placed[a.account_id] = a.line_key
    return sheet


def chosen_worksheet(db: Session) -> Optional[str]:
    """The worksheet the company chose for the Tax Reports page, or None to
    follow the entity type (as before 2.33.0)."""
    row = db.query(TaxWorksheet).filter(TaxWorksheet.draws_report.is_(True)).first()
    return row.slug if row is not None else None


def entity_worksheet(return_form: str) -> Optional[str]:
    """The worksheet an entity type's return draws: Schedule C for an unset
    entity type (as before), none for Form 990."""
    if not return_form:
        return "schedule_c"
    return FORM_WORKSHEET.get(return_form)


# ---------------------------------------------------------------------------
# Saving
# ---------------------------------------------------------------------------


def _row(db: Session, slug: str) -> TaxWorksheet:
    """The saved worksheet, saved now from the shipped one when it has no
    row yet (the first change). Flushes; the caller commits."""
    row = db.query(TaxWorksheet).filter(TaxWorksheet.slug == slug).first()
    if row is not None:
        return row
    sheet = load(db, slug)
    row = TaxWorksheet(slug=slug, starting_set=sheet.starting_set, draws_report=False)
    db.add(row)
    db.flush()
    _write_lines(db, row, sheet.lines)
    for acct_id, key in sheet.placed.items():
        db.add(TaxLineAssignment(worksheet_id=row.id, account_id=acct_id, line_key=key))
    db.flush()
    return row


def _write_lines(db: Session, row: TaxWorksheet, lines: list[Line]) -> None:
    for i, ln in enumerate(lines):
        row.lines.append(
            TaxLine(
                key=ln.key,
                code=ln.code,
                label=ln.label,
                kind=ln.kind,
                position=(i + 1) * 10,
            )
        )
    db.flush()


def _clean(text: Optional[str], limit: int) -> str:
    return " ".join((text or "").split())[:limit]


def _check_line(sheet: Sheet, code: str, label: str, kind: str, key=None) -> None:
    if not label:
        raise TaxLineError(422, "A tax line needs a name.")
    if kind not in KINDS:
        raise TaxLineError(
            422,
            "A tax line adds to one of: "
            + ", ".join(k for k in KINDS)
            + f"; not {kind!r}.",
        )
    for ln in sheet.lines:
        if ln.key == key:
            continue
        if code and ln.code.lower() == code.lower():
            raise TaxLineError(
                409, f"Line {code} is already on this worksheet: {ln.label}."
            )
        if not code and not ln.code and ln.label.lower() == label.lower():
            raise TaxLineError(
                409, f"A line named {label!r} is already on this worksheet."
            )


def add_line(db: Session, slug: str, code, label, kind) -> str:
    sheet = load(db, slug)
    code, label = _clean(code, 10), _clean(label, 120)
    _check_line(sheet, code, label, kind)
    row = _row(db, slug)
    used = [int(ln.key[1:]) for ln in row.lines if re.fullmatch(r"u\d+", ln.key)]
    key = f"u{max(used, default=0) + 1}"
    last = max((ln.position for ln in row.lines), default=0)
    row.lines.append(
        TaxLine(
            key=key,
            code=code,
            label=label,
            kind=kind,
            position=last + 10,
        )
    )
    db.flush()
    return key


def _saved_line(db: Session, slug: str, key: str) -> TaxLine:
    row = _row(db, slug)
    for ln in row.lines:
        if ln.key == key:
            return ln
    raise TaxLineError(404, "That tax line is not on this worksheet.")


def update_line(db: Session, slug: str, key: str, code=None, label=None, kind=None):
    sheet = load(db, slug)
    current = sheet.line(key)
    if current is None:
        raise TaxLineError(404, "That tax line is not on this worksheet.")
    new_code = current.code if code is None else _clean(code, 10)
    new_label = current.label if label is None else _clean(label, 120)
    new_kind = current.kind if kind is None else kind
    _check_line(sheet, new_code, new_label, new_kind, key=key)
    ln = _saved_line(db, slug, key)
    ln.code, ln.label, ln.kind = new_code, new_label, new_kind
    db.flush()


def accounts_on(db: Session, sheet: Sheet) -> dict[str, list[Account]]:
    """line key -> the accounts that land on it (placed or by default)."""
    out: dict[str, list[Account]] = {}
    for acct in db.query(Account).filter(Account.account_type.in_(PL_TYPES)).all():
        key = sheet.key_of(acct)
        if key is not None:
            out.setdefault(key, []).append(acct)
    return out


def remove_line(db: Session, slug: str, key: str) -> None:
    sheet = load(db, slug)
    line = sheet.line(key)
    if line is None:
        raise TaxLineError(404, "That tax line is not on this worksheet.")
    on = accounts_on(db, sheet).get(key, [])
    if on:
        names = sorted(a.name for a in on)
        listed = ", ".join(names[:3]) + (
            f" and {len(names) - 3} more" if len(names) > 3 else ""
        )
        raise TaxLineError(
            409,
            f"{line.text} is in use: {listed}. Move "
            f"{'that account' if len(on) == 1 else 'those accounts'} to another "
            "line first.",
        )
    row = _row(db, slug)
    row.lines.remove(_saved_line(db, slug, key))
    db.flush()


def reorder(db: Session, slug: str, keys: list[str]) -> None:
    sheet = load(db, slug)
    if sorted(keys) != sorted(ln.key for ln in sheet.lines):
        raise TaxLineError(
            422, "The new order must list every line of the worksheet once."
        )
    row = _row(db, slug)
    by_key = {ln.key: ln for ln in row.lines}
    for i, key in enumerate(keys):
        by_key[key].position = (i + 1) * 10
    db.flush()


def place_accounts(db: Session, slug: str, changes: list[dict]) -> int:
    """Each change: {account_id, line (a key, or None for no tax line),
    use_default}. Refused whole when one is wrong. Returns how many."""
    sheet = load(db, slug)
    accts = {}
    for ch in changes:
        acct = db.get(Account, ch["account_id"])
        if acct is None:
            raise TaxLineError(404, f"There is no account {ch['account_id']}.")
        if acct.account_type not in PL_TYPES:
            raise TaxLineError(
                422,
                f"{acct.name} is not an income, cost of goods sold or expense "
                "account; only those go on a tax line.",
            )
        if not ch.get("use_default") and ch.get("line") is not None:
            if sheet.line(ch["line"]) is None:
                raise TaxLineError(
                    422, f"There is no line {ch['line']!r} on this worksheet."
                )
        accts[acct.id] = ch
    row = _row(db, slug)
    rows = {
        a.account_id: a
        for a in db.query(TaxLineAssignment)
        .filter(TaxLineAssignment.worksheet_id == row.id)
        .all()
    }
    for acct_id, ch in accts.items():
        have = rows.get(acct_id)
        if ch.get("use_default"):
            if have is not None:
                db.delete(have)
        elif have is not None:
            have.line_key = ch.get("line")
        else:
            db.add(
                TaxLineAssignment(
                    worksheet_id=row.id, account_id=acct_id, line_key=ch.get("line")
                )
            )
    db.flush()
    return len(accts)


def choose_report(db: Session, slug: Optional[str]) -> None:
    """The worksheet the Tax Reports page draws; None follows the entity
    type again. Only the flag moves: every worksheet keeps its lines."""
    if slug is not None and slug not in WORKSHEETS:
        raise TaxLineError(404, f"There is no tax worksheet named {slug!r}.")
    for row in db.query(TaxWorksheet).filter(TaxWorksheet.draws_report.is_(True)):
        row.draws_report = False
    if slug is not None:
        _row(db, slug).draws_report = True
    db.flush()


def start_over_plan(db: Session, slug: str, starting_set: str) -> dict:
    """What starting the worksheet over from a set does, before it does it."""
    if slug not in WORKSHEETS:
        raise TaxLineError(404, f"There is no tax worksheet named {slug!r}.")
    allowed = WORKSHEETS[slug][2]
    if starting_set not in allowed:
        names = ", ".join(STARTING_SETS[s]["name"] for s in allowed)
        raise TaxLineError(
            422, f"The {WORKSHEETS[slug][0]} worksheet starts over from: {names}."
        )
    sheet = load(db, slug)
    spec = STARTING_SETS[starting_set]
    placed = len(sheet.placed)
    own = sum(
        1 for ln in sheet.lines if not any(ln.key == c for c, _l, _k in spec["lines"])
    )
    parts = [
        f"The {sheet.form} worksheet's {len(sheet.lines)} line"
        f"{'' if len(sheet.lines) == 1 else 's'} are replaced by the "
        f"{len(spec['lines'])} of {spec['name']}"
    ]
    if placed:
        parts.append(
            f"the {placed} account{'' if placed == 1 else 's'} placed by hand "
            f"go{'es' if placed == 1 else ''} back to the default line"
        )
    if own:
        parts.append(
            f"{own} line{'' if own == 1 else 's'} not in that set "
            f"{'is' if own == 1 else 'are'} removed"
        )
    message = "; ".join(parts) + "."
    mappings = _older_mappings(db) if slug in _ENTITY_SLUGS else []
    if mappings:
        n = len(mappings)
        named = "; ".join(
            " ".join(p for p in (acct.account_number, acct.name) if p)
            + f", “{m.tax_line or ''}”"
            for m, acct in mappings[:5]
        ) + (f"; and {n - 5} more" if n > 5 else "")
        message += (
            f" The {n} tax mapping{'' if n == 1 else 's'} saved before tax "
            f"lines existed {'is' if n == 1 else 'are'} removed too: {named}. "
            "Every other worksheet keeps its lines and the accounts "
            f"{'that mapping' if n == 1 else 'those mappings'} placed."
        )
    else:
        message += " Every other worksheet keeps its lines."
    message += " This cannot be undone."
    return {
        "worksheet": slug,
        "starting_set": starting_set,
        "lines_now": len(sheet.lines),
        "lines_after": len(spec["lines"]),
        "placed_now": placed,
        "mappings_now": len(mappings),
        "message": message,
    }


def _older_mappings(db: Session) -> list:
    """The mappings saved before tax lines (tax_category_mappings), each
    with its account, in account order."""
    return (
        db.query(TaxCategoryMapping, Account)
        .join(Account, Account.id == TaxCategoryMapping.account_id)
        .order_by(Account.account_number, Account.name, TaxCategoryMapping.id)
        .all()
    )


def start_over(db: Session, slug: str, starting_set: str) -> None:
    """Replace the worksheet's lines with the set's. Starting an entity
    worksheet over also removes the mappings saved before tax lines, which
    every entity worksheet not yet saved reads: those are saved first, from
    the mappings as they read them, so no other worksheet changes."""
    start_over_plan(db, slug, starting_set)  # the same refusals
    if slug in _ENTITY_SLUGS:
        mappings = _older_mappings(db)
        if mappings:
            for other in _ENTITY_SLUGS:
                _row(db, other)
            for m, _acct in mappings:
                db.delete(m)
            db.flush()
    row = _row(db, slug)
    row.lines.clear()
    db.query(TaxLineAssignment).filter(
        TaxLineAssignment.worksheet_id == row.id
    ).delete()
    db.flush()
    row.starting_set = starting_set
    spec = STARTING_SETS[starting_set]
    _write_lines(db, row, [Line(c, c, label, kind) for c, label, kind in spec["lines"]])


def place_from_mapping(db: Session, account_id: int, tax_line: str) -> None:
    """A pre-2.33.0 mapping written now (POST /api/tax/mappings) reaches
    every saved entity worksheet the way the shipped ones read it: the line
    it names, else a line of its own label. A worksheet not saved yet reads
    the mapping itself."""
    acct = db.get(Account, account_id)
    if acct is None or acct.account_type not in PL_TYPES:
        return
    for row in (
        db.query(TaxWorksheet).filter(TaxWorksheet.slug.in_(_ENTITY_SLUGS)).all()
    ):
        sheet = load(db, row.slug)
        if not tax_line:
            key = None
            use_default = True
        else:
            use_default = False
            key = tax_line_id(tax_line, sheet.spec)
            if key is None or sheet.line(key) is None:
                label = _clean(tax_line, 120)
                kind = _LABEL_KIND[acct.account_type]
                match = next(
                    (
                        ln
                        for ln in sheet.lines
                        if not ln.code and ln.label == label and ln.kind == kind
                    ),
                    None,
                )
                key = match.key if match else add_line(db, row.slug, "", label, kind)
        place_accounts(
            db,
            row.slug,
            [{"account_id": account_id, "line": key, "use_default": use_default}],
        )


def forget_account(db: Session, account_id: int) -> None:
    """An account being deleted takes its tax line choices with it: they
    are settings about it, not records that refer to it."""
    db.query(TaxLineAssignment).filter(
        TaxLineAssignment.account_id == account_id
    ).delete()
    db.query(TaxCategoryMapping).filter(
        TaxCategoryMapping.account_id == account_id
    ).delete()


# ---------------------------------------------------------------------------
# Reading out
# ---------------------------------------------------------------------------


def describe(db: Session, slug: str) -> dict:
    """The worksheet for the Tax Lines page: its lines, each with the
    accounts on it, and every income, cost and expense account with its
    line and its default line."""
    sheet = load(db, slug)
    accts = (
        db.query(Account)
        .filter(Account.account_type.in_(PL_TYPES))
        .order_by(Account.account_number, Account.name)
        .all()
    )
    on: dict[str, int] = {}
    accounts = []
    for a in accts:
        key = sheet.key_of(a)
        if key is not None:
            on[key] = on.get(key, 0) + 1
        default = sheet.default_key(a)
        accounts.append(
            {
                "id": a.id,
                "account_number": a.account_number,
                "name": a.name,
                "account_type": a.account_type.value,
                "is_active": a.is_active is not False,
                "line": key,
                "default_line": default,
                "placed": a.id in sheet.placed,
            }
        )
    spec = sheet.spec
    shipped_codes = {c for c, _l, _k in spec["lines"]}
    return {
        "worksheet": slug,
        "form": sheet.form,
        "title": spec["title"] if slug != "own" else "Own tax lines",
        "starting_set": sheet.starting_set,
        "starting_set_name": spec["name"],
        "source": spec["source"],
        "saved": sheet.saved,
        "draws_report": sheet.draws_report,
        "starting_sets": [
            {
                "key": s,
                "name": STARTING_SETS[s]["name"],
                "source": STARTING_SETS[s]["source"],
            }
            for s in WORKSHEETS[slug][2]
        ],
        "kinds": [{"value": k, "label": v[0]} for k, v in KINDS.items()],
        "lines": [
            {
                "key": ln.key,
                "code": ln.code,
                "label": ln.label,
                "kind": ln.kind,
                "text": ln.text,
                "from_set": ln.key in shipped_codes,
                "accounts": on.get(ln.key, 0),
            }
            for ln in sheet.lines
        ],
        "accounts": accounts,
    }


def overview(db: Session, return_form: str, entity_label: str) -> dict:
    """Every worksheet, the one the report draws and why."""
    chosen = chosen_worksheet(db)
    by_entity = entity_worksheet(return_form)
    draws = chosen or by_entity
    rows = {r.slug: r for r in db.query(TaxWorksheet).all()}
    return {
        "chosen": chosen,
        "entity_worksheet": by_entity,
        "entity_return_form": return_form,
        "entity_label": entity_label,
        "draws": draws,
        "worksheets": [
            {
                "worksheet": slug,
                "form": form,
                "starting_set": (rows[slug].starting_set if slug in rows else start),
                "starting_set_name": STARTING_SETS[
                    (
                        rows[slug].starting_set
                        if slug in rows and rows[slug].starting_set in STARTING_SETS
                        else start
                    )
                ]["name"],
                "saved": slug in rows,
            }
            for slug, (form, start, _a) in WORKSHEETS.items()
        ],
    }
