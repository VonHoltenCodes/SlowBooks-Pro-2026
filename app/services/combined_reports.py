# ============================================================================
# Combined Profit & Loss and Combined Balance Sheet (#1983, first stage).
#
# One column for each company file an install keeps, and a Total column.
#
# - Reports only. The other company files are opened to read
#   (app/services/company_reading.py); nothing is written to any of them and
#   nothing is kept between them.
# - Each column is that company's own statement: the Profit and Loss or the
#   Balance Sheet the company's own report gives (app/routes/reports/
#   financial.py), run on that company's file with the same dates and basis.
#   Nothing is worked out again here; the columns are only lined up.
# - Accounts line up by number and name. An account only some companies
#   have is a row of its own, blank in the other columns.
# - No eliminations: the report says so wherever it is shown.
# - Only the companies the signed-in person may open, by the test a switch
#   to another company already puts (app/routes/auth.py,
#   same_sign_in_there), made for every company a request names.
# - A person signed in through a firm profile (#1961) has no password in a
#   company to put to that test: for them it is their own row in each
#   company that is asked, every time (_firm_row_there). The two kinds of
#   sign-in never borrow each other's test.
#
# For the desktop apps and Server Edition, where one install holds the
# company files. A PostgreSQL or Docker server serves one company.
# ============================================================================

import logging
from contextlib import ExitStack

logger = logging.getLogger(__name__)

PL_TITLE = "Combined Profit & Loss"
BS_TITLE = "Combined Balance Sheet"


def _title(db, words: str) -> str:
    """The statement's name in the words of the company in hand, as its own
    statements are named (a nonprofit's Statement of Activities)."""
    from app.services.terminology import terms_from_db

    return terms_from_db(db).text(words)


NOT_ELIMINATED = "Amounts between these companies are not eliminated."

ONE_COMPANY_SERVER = (
    "This server serves one company, so there is nothing to combine. "
    "Combined reports are for the desktop apps and Server Edition, where one "
    "install holds several company files."
)
ONE_COMPANY_FILE = (
    "This install holds one company file, so there is nothing to combine. "
    "Combined reports put two or more company files side by side."
)
NOT_YOURS = (
    "A combined report reads only the companies you can open with the "
    "sign-in you used. Choose from the companies the report lists."
)
NO_TOKENS = (
    "A combined report reads several company files, so it is for a signed-in "
    "person. An API token or an AI assistant works in one company only."
)
NONE_READ = "None of the companies chosen could be read."
# the statements a person must be able to read in a company to see its column
_STATEMENT_PATHS = ("/api/reports/profit-loss", "/api/reports/balance-sheet")
# more columns than anyone reads across, and each one opens a file
MAX_COMPANIES = 24


class Refused(Exception):
    """The report is not given. ``status`` and ``sentence`` are the answer."""

    def __init__(self, status: int, sentence: str):
        super().__init__(sentence)
        self.status = status
        self.sentence = sentence


def unavailable() -> str | None:
    """The sentence when this install has no combined reports: it serves one
    database (PostgreSQL, Docker), or keeps one company file. None when it
    keeps several company files."""
    from app.services import company_service, served_companies

    if not company_service._is_sqlite():
        return ONE_COMPANY_SERVER
    here = served_companies.current_file()
    files = [c["file"] for c in served_companies.listed()]
    if not here or here not in files or len(files) < 2:
        return ONE_COMPANY_FILE
    return None


def _names() -> dict:
    from app.services import served_companies

    return {
        c["file"]: c["name"] or c["file"].removesuffix(".db")
        for c in served_companies.listed()
    }


def _reads_statements(role: str | None) -> bool:
    from app.main import _role_allows

    return all(_role_allows(role or "admin", "GET", p) for p in _STATEMENT_PATHS)


def _may_read(session, other, filename: str) -> bool:
    """Whether the person behind ``session``, a company's own sign-in, may
    see the column of another company, ``other`` being a read-only session
    on its file. (A firm person's sign-in is never asked this: see
    _firm_row_there.)

    On a server that serves several companies: the test a switch to that
    company puts (same_sign_in_there), and the role the company gives them
    there reads the two statements. On a desktop, where the company picker
    opens any file on the list and the company then asks for its own
    sign-in: a company with no sign-in set up is open, as it is from the
    picker; one with a sign-in takes the same test."""
    from app.routes.auth import same_sign_in_there
    from app.services import served_companies
    from app.services.auth import password_is_set

    if not served_companies.enabled() and not password_is_set(other):
        return True
    user = same_sign_in_there(session, other, filename)
    return user is not None and _reads_statements(user.role)


class _FirmPerson:
    """The firm person (#1961) a request's session is signed in as, and the
    firm directory as it is at this request. ``username`` is None when the
    firm sign-in is not good now: then no other company is read."""

    def __init__(self, username, directory):
        self.username = username
        self.directory = directory


def _firm_person(session) -> _FirmPerson | None:
    """None for a session that is not a firm sign-in (a company's own user,
    or a desktop session with no user): it keeps the tests it always had.

    A session that carries a firm sign-in is a firm person's and nothing
    else: it is never put to the password test, whatever else it carries.
    The person is named only when the sign-in is good against the directory
    as it is now (firm_users.identity: the same firm profile, the person in
    it with their sign-in on, nothing that ends sessions since, not idle),
    the session is signed in to a company, and no one-time password waits
    to be replaced. Worked out on every request; nothing is kept."""
    from app.services import firm_store, firm_users

    if not isinstance(session, dict) or firm_users.SESSION_USER_KEY not in session:
        return None
    nobody = _FirmPerson(None, None)
    if (
        session.get("authenticated") is not True
        or session.get(firm_users.SESSION_MUST_CHANGE_KEY)
        or session.get("must_change_password")
    ):
        return nobody
    username = firm_users.identity(session)
    # the row the session is signed in as, in the company in hand, is theirs
    if username is None or session.get("username") != username:
        return nobody
    try:
        directory = firm_store.load()
    except firm_store.FirmError:
        return nobody
    # the directory the rows are checked against is this one: the person is
    # in it, with their sign-in on, and it is the firm the session names
    record = ((directory or {}).get("people") or {}).get(username)
    if (
        not record
        or not record.get("is_active")
        or directory.get("firm_id") != session.get(firm_users.SESSION_FIRM_KEY)
    ):
        return nobody
    return _FirmPerson(username, directory)


def _firm_row_there(person: _FirmPerson, other):
    """A firm person's own row in another company, when it lets them see
    that company's column; else None. ``other`` is a read-only session on
    the company's file, read now.

    The row is firm_users.firm_row's: the company belongs to this firm, the
    row is a firm row by this person's username, turned on, and not past an
    end date: the test entering the company puts. And the role THAT row
    gives, in that company, reads the two statements; a row with no role
    this version knows is given nothing."""
    from app.models.users import is_known_role
    from app.services import firm_users

    if person.username is None:
        return None
    row = firm_users.firm_row(other, person.username, person.directory)
    if row is None or not is_known_role(row.role) or not _reads_statements(row.role):
        return None
    return row


def _hides_donors(row) -> bool:
    """Hide donor identity (#1969) on a person's row in a company, as the
    gate reads it for the company a session is in (donor_privacy.
    user_hides): the box counts on a Read-only row only."""
    from app.models.users import ROLE_READONLY

    return bool(row.role == ROLE_READONLY and row.hide_donor_identity)


class _Opened:
    """The companies of one request: each a session to read, the one in hand
    first come, the others read-only and closed with the request."""

    def __init__(self, session, db, stack: ExitStack):
        from app.services import served_companies

        self.session = session
        self.here = served_companies.current_file()
        self.db = db
        self.stack = stack
        self.names = _names()
        # a firm person's sign-in (#1961), or None for a company's own
        self.firm = _firm_person(session)
        # the other companies whose donors this reader is not shown
        self.numbered: set = set()

    def open(self, filename: str):
        """('ok', session) | ('no', None) | ('left_out', sentence)."""
        from app.services import company_reading

        if filename == self.here:
            return "ok", self.db
        if filename not in self.names:
            return "no", None
        reader = company_reading.read_only(filename)
        try:
            other = self.stack.enter_context(reader)
        except company_reading.LeftOut as exc:
            # whether the person may open it cannot be asked of a file that
            # cannot be read. One their sign-in opened is named and left
            # out; any other is not theirs to hear about.
            return self._unread(filename, exc.sentence)
        try:
            if self.firm is not None:
                row = _firm_row_there(self.firm, other)
                allowed = row is not None
                if allowed and _hides_donors(row):
                    self.numbered.add(filename)
            else:
                allowed = _may_read(self.session, other, filename)
        except Exception as exc:
            logger.warning(
                "could not check who may read %s: %s", filename, type(exc).__name__
            )
            return self._unread(filename, company_reading.UNREADABLE)
        return ("ok", other) if allowed else ("no", None)

    def _unread(self, filename: str, sentence: str):
        from app.services import served_companies

        if self.firm is not None:
            # a firm person's company is one their row in it grants, and the
            # row of a file that cannot be read cannot be asked: it is not
            # theirs to hear about, on a server or at the desktop window
            return "no", None
        opens = self.session.get(served_companies.SESSION_OPENS_KEY) or []
        if filename in opens or not served_companies.enabled():
            return "left_out", sentence
        return "no", None


def offered(session, db) -> dict:
    """What the report's screen asks first: whether this install has
    combined reports, the companies this person may put in one, and the ones
    their sign-in opens that cannot be read now, each with its sentence."""
    from app.services.company_service import by_name

    sentence = unavailable()
    if sentence:
        return {
            "available": False,
            "sentence": sentence,
            "companies": [],
            "left_out": [],
        }
    companies, left_out = [], []
    with ExitStack() as stack:
        opened = _Opened(session, db, stack)
        for filename, name in opened.names.items():
            state, found = opened.open(filename)
            row = {"file": filename, "name": name}
            if state == "ok":
                companies.append({**row, "current": filename == opened.here})
            elif state == "left_out":
                left_out.append({**row, "reason": found})
    return {
        "available": True,
        "sentence": "",
        "not_eliminated": NOT_ELIMINATED,
        "companies": by_name(companies),
        "left_out": by_name(left_out),
    }


def _chosen(opened: _Opened, files) -> list[str]:
    """The company files a request names, each checked to be a file name and
    named once; none named means every company on the list the person may
    open."""
    from app.services.company_service import by_name, safe_company_filename

    if not files:
        rows = [{"file": f, "name": n} for f, n in opened.names.items()]
        return [r["file"] for r in by_name(rows)]
    out = []
    for given in files:
        for part in str(given).split(","):
            part = part.strip()
            if not part:
                continue
            if safe_company_filename(part) != part:
                raise Refused(403, NOT_YOURS)
            if part not in out:
                out.append(part)
    if len(out) > MAX_COMPANIES:
        raise Refused(400, f"Choose {MAX_COMPANIES} companies or fewer.")
    rows = [{"file": f, "name": opened.names.get(f, f)} for f in out]
    return [r["file"] for r in by_name(rows)]


def _columns(session, db, files, run) -> tuple[list, list]:
    """(columns, left out) for the companies a request names. ``run(db)``
    is the company's own statement; a column is {"file", "name", "current",
    "data"}. A company the person may not open refuses the whole request."""
    from app.services.currency import home_currency

    sentence = unavailable()
    if sentence:
        raise Refused(409, sentence)
    columns, left_out = [], []
    with ExitStack() as stack:
        opened = _Opened(session, db, stack)
        named = bool(files)
        for filename in _chosen(opened, files):
            state, found = opened.open(filename)
            row = {"file": filename, "name": opened.names.get(filename, filename)}
            if state == "no":
                if named:
                    raise Refused(403, NOT_YOURS)
                continue
            if state == "left_out":
                left_out.append({**row, "reason": found})
                continue
            try:
                currency = home_currency(found)
                data = run(found)
                if filename in opened.numbered:
                    # their row in this company hides donor identity: the
                    # column is numbered with this company's own names, as
                    # the company's own statement is for them
                    from app.services import donor_privacy

                    data = donor_privacy.Masker(found).json(data)
            except Refused:
                raise
            except Exception as exc:
                if filename == opened.here:
                    raise
                from app.services import company_reading

                logger.warning(
                    "could not run a statement on %s: %s",
                    filename,
                    type(exc).__name__,
                )
                left_out.append({**row, "reason": company_reading.UNREADABLE})
                continue
            columns.append(
                {
                    **row,
                    "current": filename == opened.here,
                    "currency": currency,
                    "data": data,
                }
            )
    if not columns:
        raise Refused(409, NONE_READ)
    currencies = sorted({c["currency"] for c in columns})
    if len(currencies) > 1:
        raise Refused(
            400,
            "These companies do not keep their books in one currency ("
            + ", ".join(currencies)
            + "). A combined report does not translate currencies, so choose "
            "companies that share a home currency.",
        )
    return columns, left_out


# ── lining the accounts up ──────────────────────────────────────────────


def _key(line: dict, seen: dict) -> tuple:
    """What a line is lined up by: its account's number and its name with
    its parents' ("Automobile: Insurance"), exactly as the company keeps
    them. A company with two accounts of one number and name keeps two
    rows: the second is never added into the first."""
    number = (line.get("account_number") or "").strip()
    name = (line.get("account_path") or line.get("account_name") or "").strip()
    base = (number, name, line.get("line") or "")
    seen[base] = seen.get(base, 0) + 1
    return (*base, seen[base])


def _order(key: tuple) -> tuple:
    number, name, line, nth = key
    if line:  # a Balance Sheet's computed lines, last, as each sheet has them
        return (2, 0 if line == "retained_earnings" else 1, name, nth)
    if number:
        return (0, number, name.lower(), nth)
    return (1, "", name.lower(), nth)


def line_up(lists: list) -> list[dict]:
    """One row for each account in any of the companies' lists (one list a
    company, None for a company with no such list), by number and name:
    {"account_number", "account_name", "account_label", "amounts", "total"}.
    ``amounts`` has the company's own figure, or None where the company has
    no such account."""
    rows: dict = {}
    for i, lines in enumerate(lists):
        seen: dict = {}
        for line in lines or ():
            key = _key(line, seen)
            row = rows.get(key)
            if row is None:
                row = rows[key] = {
                    "kind": "account",
                    "account_number": key[0],
                    "account_name": key[1],
                    "label": line.get("account_label") or key[1],
                    "amounts": [None] * len(lists),
                }
            row["amounts"][i] = round(float(line.get("amount") or 0), 2)
    out = [rows[key] for key in sorted(rows, key=_order)]
    for row in out:
        row["total"] = round(sum(a or 0 for a in row["amounts"]), 2)
    return out


def _summary(kind: str, label: str, amounts: list) -> dict:
    amounts = [round(float(a or 0), 2) for a in amounts]
    return {
        "kind": kind,
        "label": label,
        "amounts": amounts,
        "total": round(sum(amounts), 2),
    }


def _heading(kind: str, label: str, n: int) -> dict:
    return {"kind": kind, "label": label, "amounts": [None] * n, "total": None}


def _notes(columns: list) -> list[str]:
    """Each company's own note on its statement (a cash-basis report whose
    receivables or payables are not zero), under the company's name."""
    return [
        f"{c['name']}: {c['data']['basis_note']}"
        for c in columns
        if c["data"].get("basis_note")
    ]


def _answer(columns: list, left_out: list, rows: list, totals: tuple) -> dict:
    return {
        "not_eliminated": NOT_ELIMINATED,
        "companies": [
            {
                "file": c["file"],
                "name": c["name"],
                "current": c["current"],
                "totals": {k: c["data"].get(k) for k in totals},
            }
            for c in columns
        ],
        "left_out": left_out,
        "rows": rows,
        "notes": _notes(columns),
    }


# ── the two statements ──────────────────────────────────────────────────

_PL_TOTALS = (
    "total_income",
    "total_operating_income",
    "total_cogs",
    "gross_profit",
    "operating_gross_profit",
    "total_expenses",
    "total_operating_expenses",
    "net_operating_income",
    "total_other_income",
    "total_other_expense",
    "net_other_income",
    "net_income",
)


def profit_loss(session, db, files, start_date, end_date, basis) -> dict:
    """The Combined Profit & Loss: each company's own Profit and Loss for
    the same dates and basis, side by side. The dates and the basis left
    out are the ones of the company in hand."""
    from datetime import date

    from app.routes.reports import financial
    from app.services import cash_basis
    from app.services.fiscal_year import fiscal_year_start

    basis = cash_basis.resolve_basis(db, basis)
    end_date = end_date or date.today()
    start_date = start_date or fiscal_year_start(db, end_date)

    def run(company_db):
        return financial.profit_loss(
            start_date,
            end_date,
            company_db,
            class_id=None,
            sort="number",
            exclude_adjusting=False,
            compare=None,
            columns=None,
            basis=basis,
            hide_zero=False,
        )

    columns, left_out = _columns(session, db, files, run)
    datas = [c["data"] for c in columns]
    n = len(columns)

    def section(heading, key):
        lines = line_up([d.get(key) for d in datas])
        return lines and [_heading("section", heading, n), *lines]

    def total(label, key, kind="subtotal"):
        return _summary(kind, label, [d.get(key) for d in datas])

    rows = [
        *section("Income", "income"),
        total("Total Income", "total_operating_income"),
        *section("Cost of Goods Sold", "cogs"),
        total("Gross Profit", "operating_gross_profit"),
        *section("Expenses", "expenses"),
        total("Total Expenses", "total_operating_expenses"),
    ]
    if any(d.get("has_other") for d in datas):
        rows.append(total("Net Operating Income", "net_operating_income", "net"))
        other_income = section("Other Income", "other_income")
        if other_income:
            rows += [*other_income, total("Total Other Income", "total_other_income")]
        other_expense = section("Other Expense", "other_expense")
        if other_expense:
            rows += [
                *other_expense,
                total("Total Other Expense", "total_other_expense"),
            ]
        rows.append(total("Net Other Income", "net_other_income", "net"))
    rows.append(total("Net Income", "net_income", "grand-total"))
    return {
        "report": "combined-profit-loss",
        "title": _title(db, PL_TITLE),
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "basis": basis,
        **_answer(columns, left_out, rows, _PL_TOTALS),
    }


def balance_sheet(session, db, files, as_of_date, basis) -> dict:
    """The Combined Balance Sheet: each company's own Balance Sheet on the
    same date and basis, side by side."""
    from datetime import date

    from app.routes.reports import financial
    from app.services import cash_basis
    from app.services.statement_layout import BS_GROUP_TOTALS, BS_GROUPS

    basis = cash_basis.resolve_basis(db, basis)
    as_of_date = as_of_date or date.today()

    def run(company_db):
        return financial.balance_sheet(
            as_of_date,
            company_db,
            sort="number",
            compare=None,
            basis=basis,
            hide_zero=False,
        )

    columns, left_out = _columns(session, db, files, run)
    datas = [c["data"] for c in columns]
    n = len(columns)

    def total(label, key, kind="subtotal"):
        return _summary(kind, label, [d.get(key) for d in datas])

    rows = []
    for side, label in (("assets", "Assets"), ("liabilities", "Liabilities")):
        rows.append(_heading("section", label, n))
        for heading, key, _details in BS_GROUPS[side]:
            lines = line_up(
                [
                    next(
                        (
                            g["lines"]
                            for g in d["groups"][side]
                            if g["heading"] == heading
                        ),
                        None,
                    )
                    for d in datas
                ]
            )
            if not lines:
                continue
            rows += [
                _heading("group", heading, n),
                *lines,
                total(f"Total {heading}", key, "group-total"),
            ]
        rows.append(total(f"Total {label}", f"total_{side}"))
    equity = line_up([d.get("equity") for d in datas])
    rows += [
        _heading("section", "Equity", n),
        *equity,
        total("Total Equity", "total_equity"),
        _summary(
            "grand-total",
            "Liabilities + Equity",
            [
                (d.get("total_liabilities") or 0) + (d.get("total_equity") or 0)
                for d in datas
            ],
        ),
    ]
    return {
        "report": "combined-balance-sheet",
        "title": _title(db, BS_TITLE),
        "as_of_date": as_of_date.isoformat(),
        "basis": basis,
        **_answer(
            columns,
            left_out,
            rows,
            ("total_assets", "total_liabilities", "total_equity", *BS_GROUP_TOTALS),
        ),
    }


# ── the PDF and the CSV ─────────────────────────────────────────────────


def period_words(data: dict) -> str:
    from app.services.cash_basis import basis_words

    if data.get("as_of_date"):
        period = f"As of {data['as_of_date']}"
    else:
        period = f"{data['start_date']} — {data['end_date']}"
    return period + basis_words(data.get("basis"))


def left_out_words(data: dict) -> list[str]:
    return [f"Left out: {c['name']}. {c['reason']}" for c in data["left_out"]]


_PDF_STYLES = {
    "section": "subtotal",
    "group": "group",
    "subtotal": "subtotal",
    "net": "subtotal",
    "group-total": "subtotal",
    "grand-total": "grand-total",
}


def sections(data: dict) -> list[dict]:
    """The report as sections for the report PDF (pdf_service.
    generate_report_pdf): Account, a column for each company, Total. More
    companies than a landscape page holds go over several pages, each with
    the Account and Total columns, as the Profit and Loss by Class does."""
    from app.routes.reports.financial import GRID_COLUMNS_PER_PAGE, _money

    companies = data["companies"]
    pages = [
        list(range(i, min(i + GRID_COLUMNS_PER_PAGE, len(companies))))
        for i in range(0, len(companies), GRID_COLUMNS_PER_PAGE)
    ] or [[]]
    note = " ".join([NOT_ELIMINATED, *left_out_words(data), *data["notes"]])
    out = []
    for page_no, idx in enumerate(pages, start=1):
        rows = []
        for r in data["rows"]:
            kind = r["kind"]
            if kind in ("section", "group"):
                cells = [""] * (len(idx) + 1)
            elif kind == "account":
                cells = [
                    "" if r["amounts"][i] is None else _money(r["amounts"][i])
                    for i in idx
                ] + [_money(r["total"])]
            else:
                cells = [_money(r["amounts"][i]) for i in idx] + [_money(r["total"])]
            row = {"cells": [r["label"], *cells]}
            if kind in _PDF_STYLES:
                row["style"] = _PDF_STYLES[kind]
            if kind in ("account", "group", "group-total"):
                row["indent"] = 2 if kind == "account" else 1
            rows.append(row)
        period = f"{period_words(data)} · {NOT_ELIMINATED}"
        if len(pages) > 1:
            period += (
                f" · columns {idx[0] + 1}–{idx[-1] + 1} of {len(companies)}"
                f" (page {page_no} of {len(pages)}; Total is across every column)"
            )
        out.append(
            {
                "title": data["title"],
                "period": period,
                "columns": ["Account", *[companies[i]["name"] for i in idx], "Total"],
                "rows": rows,
                "note": note,
            }
        )
    return out


def csv_text(data: dict) -> str:
    """The report as a spreadsheet: the statements' own preamble (the
    companies, the report, the period), the line saying nothing is
    eliminated, then Section | Account number | Account name | a column for
    each company | Total. A company with no such account has an empty cell."""
    import io

    from app.services.csv_export import _SafeWriter
    from app.services.ledger_exports import _money, _preamble

    out = io.StringIO()
    w = _SafeWriter(out)
    companies = data["companies"]
    period = period_words(data).replace(" — ", " to ")
    _preamble(w, "; ".join(c["name"] for c in companies), data["title"], period)
    w.writerow(["Note", NOT_ELIMINATED])
    for words in (*left_out_words(data), *data["notes"]):
        w.writerow(["Note", words])
    w.writerow([])
    w.writerow(
        ["Section", "Account number", "Account name"]
        + [c["name"] for c in companies]
        + ["Total"]
    )
    # Section is the heading a row is under: a Balance Sheet group's for its
    # accounts and its total, the side's for the side's total, and none for
    # the lines that sum several sections
    side = section = ""
    for r in data["rows"]:
        kind = r["kind"]
        if kind == "section":
            side = section = r["label"]
            continue
        if kind == "group":
            section = r["label"]
            continue
        if kind == "account":
            w.writerow(
                [section, r["account_number"], r["account_name"]]
                + ["" if a is None else _money(a) for a in r["amounts"]]
                + [_money(r["total"])]
            )
            continue
        under = {"group-total": section, "subtotal": side}.get(kind, "")
        w.writerow(
            [under, "", r["label"]]
            + [_money(a) for a in r["amounts"]]
            + [_money(r["total"])]
        )
    return out.getvalue()


def file_name(data: dict, ext: str) -> str:
    dates = data.get("as_of_date") or f"{data['start_date']}_{data['end_date']}"
    return f"{data['report']}_{dates}.{ext}"
