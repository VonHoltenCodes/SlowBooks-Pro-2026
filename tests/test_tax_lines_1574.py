"""A company's own tax lines (#1574).

The tax report totalled the books by lines fixed in the software (Schedule
C, or page 1 of Form 1065, 1120 or 1120-S as the entity type chose), with
one free-text mapping per account to move it. Each worksheet is now the
company's: rename, add, remove and reorder its lines, put each income, cost
and expense account on a line or on none, start it over from a starting set
taken from the IRS form, and choose which worksheet the Tax Reports page
draws. A worksheet nobody has changed is exactly what the report drew
before, and the upgrade changes no company's figures.
"""

from datetime import date
from decimal import Decimal
from pathlib import Path

from unittest.mock import patch

import pytest
from sqlalchemy import func as sqlfunc

from app.models.accounts import Account, AccountType
from app.models.tax import (
    TaxCategoryMapping,
    TaxLine,
    TaxLineAssignment,
    TaxWorksheet,
)
from app.models.transactions import Transaction, TransactionLine
from app.seed.chart_of_accounts import CHART_OF_ACCOUNTS
from app.services.accounting import _q, create_journal_entry
from app.services.tax_export import (
    TAX_FORMS,
    get_tax_form_data,
    get_worksheet_data,
    tax_line_id,
)
from app.services.tax_lines import (
    KINDS,
    STARTING_SETS,
    WORKSHEETS,
    load,
)
from tests.test_api_tokens import _bearer, _mint
from tests.test_tax_rate_not_null_1366 import postgres_url  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
REVISION = "a7d4e2c9b315"
BELOW = "f3c8a2d6b190"
YEAR = "start_date=2026-01-01&end_date=2026-12-31"
PL = {"income", "cogs", "expense"}
EXPENSES = [
    a["account_number"] for a in CHART_OF_ACCOUNTS if a["account_type"] == "expense"
]


def _post(db, accts, debit, credit, amount, day=date(2026, 5, 1)):
    create_journal_entry(
        db,
        day,
        "x",
        [
            {"account_id": accts[debit].id, "debit": amount, "credit": 0},
            {"account_id": accts[credit].id, "debit": 0, "credit": amount},
        ],
    )


def _books(db, accts):
    """Sales, a return, materials, other income and a distinct amount on
    every seeded expense account."""
    _post(db, accts, "1000", "4000", Decimal("1000.00"))
    _post(db, accts, "1000", "4100", Decimal("500.00"))
    _post(db, accts, "4100", "1000", Decimal("50.00"))
    _post(db, accts, "5100", "1000", Decimal("200.00"))
    _post(db, accts, "1000", "4900", Decimal("25.00"))
    spent = {}
    for i, number in enumerate(EXPENSES):
        amount = Decimal("10.00") + Decimal(i)
        _post(db, accts, number, "1000", amount)
        spent[number] = amount
    db.commit()
    return spent


@pytest.fixture
def year_of_books(db_session, seed_accounts):
    return _books(db_session, seed_accounts)


def _report(client, path="/api/tax/schedule-c"):
    r = client.get(f"{path}?{YEAR}")
    assert r.status_code == 200, r.text
    return r.json()


def _line_of(data, number):
    for line in data["lines"]:
        for acct in line["accounts"]:
            if acct["account_number"] == number:
                return line
    return None


def _net_income(client):
    return client.get(f"/api/reports/profit-loss?{YEAR}").json()["net_income"]


def _sheet(client, slug="schedule_c"):
    r = client.get(f"/api/tax/worksheets/{slug}")
    assert r.status_code == 200, r.text
    return r.json()


def _tables(db):
    return (
        db.query(TaxWorksheet).count(),
        db.query(TaxLine).count(),
        db.query(TaxLineAssignment).count(),
    )


# ---------------------------------------------------------------------------
# The starting sets
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("key", [k for k in STARTING_SETS if k != "empty"])
def test_every_seeded_account_has_a_default_line_of_its_own_part(key):
    spec = STARTING_SETS[key]
    kind = {code: k for code, _l, k in spec["lines"]}
    part_of_type = {"income": "income", "cogs": "deduction", "expense": "expense"}
    for entry in CHART_OF_ACCOUNTS:
        if entry["account_type"] not in PL:
            continue
        code = spec["defaults"][entry["account_number"]]
        assert KINDS[kind[code]][1] == part_of_type[entry["account_type"]], (key, code)
    for code in spec["type_default"].values():
        assert code in kind
    assert spec["source"] and spec["name"]
    codes = [c for c, _l, _k in spec["lines"]]
    assert len(codes) == len(set(codes))


def test_the_entity_sets_are_the_reports_tables_and_name_their_revision():
    for key, form in (
        ("schedule_c", "Schedule C"),
        ("form_1065", "Form 1065"),
        ("form_1120", "Form 1120"),
        ("form_1120s", "Form 1120-S"),
    ):
        spec = STARTING_SETS[key]
        assert [c for c, _l, _k in spec["lines"]] == [
            c for c, _l, _p in TAX_FORMS[form]["lines"]
        ]
        assert spec["defaults"] is TAX_FORMS[form]["defaults"]
    assert "2026" in STARTING_SETS["form_1065"]["name"]
    assert "2025" in STARTING_SETS["form_1120"]["name"]
    assert "2026" in STARTING_SETS["form_1120s"]["name"]
    assert "original" in STARTING_SETS["schedule_c"]["name"]


def test_the_2026_schedule_c_has_the_forms_new_lines():
    spec = STARTING_SETS["schedule_c_2026"]
    lines = {c: label for c, label, _k in spec["lines"]}
    assert lines["16a"].startswith("Interest - mortgage")
    assert lines["16b"] == "Interest - vehicle loan"
    assert lines["16c"] == "Interest - other"
    assert lines["27a"] == "Energy efficient commercial buildings deduction"
    assert lines["27b"] == "Other expenses"
    # what landed on "other expenses" lands on the 2026 form's 27b
    assert spec["defaults"]["6950"] == "27b"
    assert spec["type_default"][AccountType.EXPENSE] == "27b"
    assert "Schedule C (Form 1040), 2026" in spec["source"]


def test_each_worksheet_starts_over_only_from_its_own_forms_sets():
    assert WORKSHEETS["schedule_c"][2] == ("schedule_c", "schedule_c_2026")
    assert WORKSHEETS["form_1120s"][2] == ("form_1120s",)
    assert set(WORKSHEETS["own"][2]) == set(STARTING_SETS)


# ---------------------------------------------------------------------------
# Reads write nothing; a worksheet nobody changed is the report as before
# ---------------------------------------------------------------------------


def test_reads_write_nothing_and_answer_the_shipped_worksheet(
    client, db_session, year_of_books
):
    reader = _bearer(_mint(client, "reader", "readonly")["token"])
    before = _tables(db_session)
    overview = reader.get("/api/tax/worksheets").json()
    assert overview["chosen"] is None and overview["draws"] == "schedule_c"
    for slug in WORKSHEETS:
        sheet = reader.get(f"/api/tax/worksheets/{slug}").json()
        assert sheet["saved"] is False
    assert reader.get(f"/api/tax/schedule-c?{YEAR}").status_code == 200
    assert _tables(db_session) == before == (0, 0, 0)
    sheet = _sheet(client)
    assert [ln["key"] for ln in sheet["lines"]][:4] == ["1", "2", "4", "6"]
    office = next(a for a in sheet["accounts"] if a["account_number"] == "6400")
    assert office["line"] == office["default_line"] == "18"
    assert office["placed"] is False
    own = _sheet(client, "own")
    assert own["lines"] == [] and own["starting_set"] == "empty"
    assert all(a["line"] is None for a in own["accounts"])


def test_a_read_only_sign_in_cannot_change_lines(client, year_of_books):
    reader = _bearer(_mint(client, "reader", "readonly")["token"])
    r = reader.put(
        "/api/tax/worksheets/schedule_c/lines/18", json={"label": "Office costs"}
    )
    assert r.status_code == 403
    r = reader.put("/api/tax/report-worksheet", json={"worksheet": "own"})
    assert r.status_code == 403


def test_a_bookkeeper_can_change_lines(client, year_of_books):
    keeper = _bearer(_mint(client, "keeper", "bookkeeper")["token"])
    r = keeper.put(
        "/api/tax/worksheets/schedule_c/lines/18", json={"label": "Office costs"}
    )
    assert r.status_code == 200, r.text
    assert _line_of(_report(client), "6400")["line"] == "Line 18 - Office costs"


# ---------------------------------------------------------------------------
# Editing lines
# ---------------------------------------------------------------------------


def test_renaming_and_renumbering_keep_the_accounts_and_the_figures(
    client, db_session, year_of_books
):
    before = _report(client)
    r = client.put(
        "/api/tax/worksheets/schedule_c/lines/18",
        json={"code": "18x", "label": "Office and software"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["saved"] is True
    after = _report(client)
    line = _line_of(after, "6400")
    assert line["line"] == "Line 18x - Office and software"
    assert line["line_id"] == "18x" and line["key"] == "18"
    for key in ("gross_income", "total_expenses", "net_profit"):
        assert after[key] == before[key]
    assert after["net_profit"] == pytest.approx(_net_income(client))
    # the saved worksheet has every shipped line
    assert db_session.query(TaxLine).count() == len(
        STARTING_SETS["schedule_c"]["lines"]
    )


def test_a_line_number_is_used_once_and_a_line_needs_a_name(client, year_of_books):
    r = client.put("/api/tax/worksheets/schedule_c/lines/18", json={"code": "22"})
    assert r.status_code == 409
    assert r.json()["detail"] == "Line 22 is already on this worksheet: Supplies."
    r = client.put("/api/tax/worksheets/schedule_c/lines/18", json={"label": "  "})
    assert r.status_code == 422
    r = client.post(
        "/api/tax/worksheets/schedule_c/lines", json={"label": "x", "kind": "gift"}
    )
    assert r.status_code == 422
    r = client.put("/api/tax/worksheets/schedule_c/lines/99", json={"label": "x"})
    assert r.status_code == 404
    assert client.get("/api/tax/worksheets/form_990").status_code == 404


def test_an_added_line_takes_accounts_and_the_totals_follow(
    client, year_of_books, seed_accounts
):
    r = client.post(
        "/api/tax/worksheets/schedule_c/lines",
        json={"code": "", "label": "Software subscriptions", "kind": "expense"},
    )
    assert r.status_code == 201, r.text
    key = r.json()["added"]
    assert key == "u1"
    r = client.put(
        "/api/tax/worksheets/schedule_c/accounts",
        json={"accounts": [{"account_id": seed_accounts["6700"].id, "line": key}]},
    )
    assert r.status_code == 200, r.text
    data = _report(client)
    line = _line_of(data, "6700")
    assert line["line"] == "Software subscriptions" and line["line_id"] is None
    assert line["total"] == float(year_of_books["6700"])
    assert Decimal(str(data["total_expenses"])) == sum(year_of_books.values())
    # last, after the shipped lines
    assert data["lines"][-1]["key"] == "u1"


def test_a_line_with_accounts_cannot_be_removed_and_an_empty_one_can(
    client, year_of_books
):
    r = client.delete("/api/tax/worksheets/schedule_c/lines/18")
    assert r.status_code == 409
    assert r.json()["detail"] == (
        "Line 18 - Office expense is in use: Office Supplies. Move that "
        "account to another line first."
    )
    # no seeded account lands on depletion
    r = client.delete("/api/tax/worksheets/schedule_c/lines/12")
    assert r.status_code == 200, r.text
    assert "12" not in [ln["key"] for ln in r.json()["lines"]]


def test_the_lines_take_a_new_order(client, year_of_books):
    keys = [ln["key"] for ln in _sheet(client)["lines"]]
    new = keys[::-1]
    r = client.put("/api/tax/worksheets/schedule_c/order", json={"keys": new})
    assert r.status_code == 200, r.text
    shown = [ln["key"] for ln in _report(client)["lines"]]
    assert shown == [k for k in new if k in shown]
    r = client.put("/api/tax/worksheets/schedule_c/order", json={"keys": new[1:]})
    assert r.status_code == 422


# ---------------------------------------------------------------------------
# Accounts on no line: listed, never dropped
# ---------------------------------------------------------------------------


def test_an_account_on_no_line_is_listed_and_the_gap_is_said(
    client, year_of_books, seed_accounts
):
    r = client.put(
        "/api/tax/worksheets/schedule_c/accounts",
        json={
            "accounts": [
                {"account_id": seed_accounts["6960"].id, "line": None},
                {"account_id": seed_accounts["4900"].id, "line": None},
            ]
        },
    )
    assert r.status_code == 200, r.text
    data = _report(client)
    assert _line_of(data, "6960") is None
    left = {a["account_number"]: a for a in data["unassigned"]}
    assert set(left) == {"6960", "4900"}
    assert left["6960"]["amount"] == float(year_of_books["6960"])
    assert left["4900"]["amount"] == 25.0
    assert data["unassigned_net"] == pytest.approx(25.0 - float(year_of_books["6960"]))
    assert data["net_profit"] + data["unassigned_net"] == pytest.approx(
        _net_income(client)
    )
    text = client.get(f"/api/tax/schedule-c/csv?{YEAR}").text
    assert "ON NO TAX LINE (NOT IN THE TOTALS ABOVE)" in text
    assert "On no tax line,6960,Bad Debt Expense" in text
    assert "not a filed form and not tax advice" in text
    # and back to the default
    client.put(
        "/api/tax/worksheets/schedule_c/accounts",
        json={
            "accounts": [{"account_id": seed_accounts["6960"].id, "use_default": True}]
        },
    )
    assert _line_of(_report(client), "6960")["line_id"] == "27a"


def test_only_pl_accounts_go_on_a_line_and_the_change_is_all_or_nothing(
    client, db_session, year_of_books, seed_accounts
):
    r = client.put(
        "/api/tax/worksheets/schedule_c/accounts",
        json={
            "accounts": [
                {"account_id": seed_accounts["6400"].id, "line": "22"},
                {"account_id": seed_accounts["1000"].id, "line": "22"},
            ]
        },
    )
    assert r.status_code == 422
    assert "only those go on a tax line" in r.json()["detail"]
    r = client.put(
        "/api/tax/worksheets/schedule_c/accounts",
        json={"accounts": [{"account_id": seed_accounts["6400"].id, "line": "99"}]},
    )
    assert r.status_code == 422
    assert _line_of(_report(client), "6400")["line_id"] == "18"


# ---------------------------------------------------------------------------
# Starting over, and the worksheet the report draws
# ---------------------------------------------------------------------------


def test_starting_over_says_what_happens_first_and_then_does_it(
    client, db_session, year_of_books, seed_accounts
):
    client.put(
        "/api/tax/worksheets/schedule_c/accounts",
        json={"accounts": [{"account_id": seed_accounts["6400"].id, "line": "22"}]},
    )
    saved = _tables(db_session)
    r = client.post(
        "/api/tax/worksheets/schedule_c/start-over",
        json={"starting_set": "schedule_c_2026"},
    )
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["done"] is False
    assert plan["message"] == (
        "The Schedule C worksheet's 28 lines are replaced by the 29 of "
        "Schedule C (Form 1040), 2026; the 1 account placed by hand goes back "
        "to the default line. Every other worksheet keeps its lines. This "
        "cannot be undone."
    )
    assert _tables(db_session) == saved
    r = client.post(
        "/api/tax/worksheets/schedule_c/start-over",
        json={"starting_set": "schedule_c_2026", "confirm": True},
    )
    assert r.status_code == 200, r.text
    data = _report(client)
    assert _line_of(data, "6950")["line"] == "Line 27b - Other expenses"
    assert _line_of(data, "6400")["line_id"] == "18"  # placed by hand no more
    assert data["net_profit"] == pytest.approx(_net_income(client))
    r = client.post(
        "/api/tax/worksheets/schedule_c/start-over",
        json={"starting_set": "form_1120", "confirm": True},
    )
    assert r.status_code == 422


def test_a_nonprofit_totals_its_books_by_lines_of_its_own(
    client, year_of_books, seed_accounts
):
    client.put("/api/settings", json={"company_type": "nonprofit"})
    assert client.get(f"/api/tax/return?{YEAR}").status_code == 409
    assert client.get("/api/tax/worksheets").json()["draws"] is None
    r = client.post(
        "/api/tax/worksheets/own/start-over",
        json={"starting_set": "empty", "confirm": True},
    )
    assert r.status_code == 200, r.text
    r = client.post(
        "/api/tax/worksheets/own/lines",
        json={"code": "1", "label": "Program service revenue", "kind": "receipts"},
    )
    program = r.json()["added"]
    r = client.post(
        "/api/tax/worksheets/own/lines",
        json={"code": "13", "label": "Other expenses", "kind": "expense"},
    )
    other = r.json()["added"]
    placed = [
        {"account_id": seed_accounts[n].id, "line": program} for n in ("4000", "4100")
    ] + [{"account_id": seed_accounts[n].id, "line": other} for n in EXPENSES]
    r = client.put("/api/tax/worksheets/own/accounts", json={"accounts": placed})
    assert r.status_code == 200, r.text
    r = client.put("/api/tax/report-worksheet", json={"worksheet": "own"})
    assert r.status_code == 200 and r.json()["draws"] == "own"
    data = _report(client, "/api/tax/return")
    assert data["form"] == "Own tax lines" and data["title"] == "Own tax lines"
    assert data["gross_receipts"] == 1450.0
    assert data["total_expenses"] == float(sum(year_of_books.values()))
    # materials and other income are on no line of this worksheet
    assert {a["account_number"] for a in data["unassigned"]} == {"5100", "4900"}
    assert [s["line"] for s in data["summary"]] == [""] * 8
    r = client.get(f"/api/tax/return/csv?{YEAR}")
    assert "own_tax_lines_2026-01-01_2026-12-31.csv" in r.headers["content-disposition"]
    assert "\nGROSS RECEIPTS,," in r.text.replace("\r\n", "\n")
    # Schedule C was never touched, and following the entity type again
    # is refused as before
    assert _sheet(client)["saved"] is False
    client.put("/api/tax/report-worksheet", json={"worksheet": None})
    assert client.get(f"/api/tax/return?{YEAR}").status_code == 409


def test_a_report_from_a_worksheet_with_no_lines_says_it_has_none(
    client, year_of_books
):
    """Round 13: the page says how to add a line instead of drawing an
    empty table, from the count of the worksheet's lines."""
    client.put("/api/tax/report-worksheet", json={"worksheet": "own"})
    data = _report(client, "/api/tax/return")
    assert data["lines"] == [] and data["worksheet_lines"] == 0
    assert data["unassigned_net"] == pytest.approx(_net_income(client))
    client.post(
        "/api/tax/worksheets/own/lines",
        json={"code": "", "label": "Program staff wages", "kind": "expense"},
    )
    data = _report(client, "/api/tax/return")
    assert data["lines"] == [] and data["worksheet_lines"] == 1
    assert _report(client)["worksheet_lines"] == 28  # Schedule C as shipped


def test_choosing_a_worksheet_keeps_every_worksheets_lines(client, year_of_books):
    client.put("/api/tax/worksheets/schedule_c/lines/18", json={"label": "Office"})
    client.put("/api/tax/report-worksheet", json={"worksheet": "form_1120s"})
    assert _report(client, "/api/tax/return")["form"] == "Form 1120-S"
    client.put("/api/tax/report-worksheet", json={"worksheet": "schedule_c"})
    assert _line_of(_report(client, "/api/tax/return"), "6400")["line"] == (
        "Line 18 - Office"
    )
    r = client.put("/api/tax/report-worksheet", json={"worksheet": "form_990"})
    assert r.status_code == 404


# ---------------------------------------------------------------------------
# The mappings from before 2.33.0
# ---------------------------------------------------------------------------


def test_a_mapping_reaches_a_saved_worksheet_the_way_it_reads_on_a_new_one(
    client, db_session, year_of_books, seed_accounts
):
    client.put("/api/tax/worksheets/schedule_c/lines/18", json={"label": "Office"})
    for number, text in (("6950", "Line 18"), ("6960", "Charitable (review)")):
        r = client.post(
            "/api/tax/mappings",
            json={"account_id": seed_accounts[number].id, "tax_line": text},
        )
        assert r.status_code == 201, r.text
    data = _report(client)
    assert _line_of(data, "6950")["line"] == "Line 18 - Office"
    assert _line_of(data, "6960")["line"] == "Charitable (review)"
    assert _line_of(data, "6960")["part"] == "expense"
    # Form 1120-S is not saved: it reads the mappings itself
    client.put("/api/settings", json={"entity_type": "s_corp"})
    data = _report(client, "/api/tax/return")
    assert _line_of(data, "6950")["line"] == "Line 18 - Employee benefit programs"
    assert _line_of(data, "6960")["line"] == "Charitable (review)"
    assert Decimal(str(data["total_expenses"])) == sum(year_of_books.values())


def _figures(data):
    return [
        data[k]
        for k in (
            "gross_receipts",
            "returns_and_allowances",
            "cost_of_goods_sold",
            "other_income",
            "gross_income",
            "total_expenses",
            "net_profit",
        )
    ]


def test_a_schedule_c_mapping_on_form_1065_reads_as_2_32_drew_it(
    client, db_session, year_of_books, seed_accounts
):
    """Round 13: QA's numberless line. A mapping saved while the company
    was on Schedule C ("Line 22 - Supplies") names no line Form 1065 has
    (its 22 is the Total deductions row, not a line an account goes on), so
    on Form 1065 it is a line of its own words, counted with the
    deductions, exactly as the 2.32 report drew it. Not moved: listing it
    under "On no tax line" would take it out of Total deductions, a figure
    2.32 produced for this company."""
    office = seed_accounts["6400"]
    r = client.post(
        "/api/tax/mappings",
        json={"account_id": office.id, "tax_line": "Line 22 - Supplies"},
    )
    assert r.status_code == 201, r.text
    assert _line_of(_report(client), "6400")["line"] == "Line 22 - Supplies"
    client.put("/api/settings", json={"entity_type": "general_partnership"})
    data = _report(client, "/api/tax/return")
    assert data["form"] == "Form 1065"
    line = _line_of(data, "6400")
    assert line["line"] == "Line 22 - Supplies" and line["line_id"] is None
    assert line["part"] == "expense"
    assert data["unassigned"] == []
    # the figures and every line are 2.32's, to the cent
    old = _old_report(db_session, "Form 1065", date(2026, 1, 1), date(2026, 12, 31))
    assert _figures(data) == old["figures"]
    assert [(ln["line"], ln["line_id"], ln["total"]) for ln in data["lines"]] == [
        (ln[0], ln[1], ln[4]) for ln in old["lines"]
    ]
    # the Tax Lines page shows the same line, numberless, after line 21
    sheet = _sheet(client, "form_1065")
    keys = [ln["key"] for ln in sheet["lines"]]
    own = next(ln for ln in sheet["lines"] if ln["label"] == "Line 22 - Supplies")
    assert own["code"] == "" and keys.index(own["key"]) == keys.index("21") + 1
    assert _tables(db_session) == (0, 0, 0)


def test_starting_over_removes_the_older_mappings_and_names_them_first(
    client, db_session, year_of_books, seed_accounts
):
    """Round 13: after Start Over no mapping saved before tax lines lingers
    (/api/tax/mappings and the page agree), the preview names each one, and
    every other worksheet keeps what the mapping gave it, figure for
    figure."""
    for number, text in (("6400", "Line 22 - Supplies"), ("6950", "Line 18")):
        r = client.post(
            "/api/tax/mappings",
            json={"account_id": seed_accounts[number].id, "tax_line": text},
        )
        assert r.status_code == 201, r.text
    others = {
        slug: _figures(_report_of(db_session, slug))
        for slug in ("form_1065", "form_1120", "form_1120s")
    }
    others_lines = {
        slug: [ln["line"] for ln in _report_of(db_session, slug)["lines"]]
        for slug in others
    }
    saved = _tables(db_session)
    r = client.post(
        "/api/tax/worksheets/schedule_c/start-over",
        json={"starting_set": "schedule_c"},
    )
    assert r.status_code == 200, r.text
    plan = r.json()
    assert plan["done"] is False
    assert plan["mappings_now"] == 2
    assert plan["message"] == (
        "The Schedule C worksheet's 28 lines are replaced by the 28 of "
        "Schedule C, SlowBooks Pro's original lines; the 2 accounts placed by "
        "hand go back to the default line. The 2 tax mappings saved before "
        "tax lines existed are removed too: 6400 Office Supplies, “Line 22 - "
        "Supplies”; 6950 "
        + seed_accounts["6950"].name
        + ", “Line 18”. Every other worksheet keeps its lines and the accounts "
        "those mappings placed. This cannot be undone."
    )
    assert _tables(db_session) == saved  # the preview changes nothing
    assert len(client.get("/api/tax/mappings").json()) == 2
    r = client.post(
        "/api/tax/worksheets/schedule_c/start-over",
        json={"starting_set": "schedule_c", "confirm": True},
    )
    assert r.status_code == 200, r.text
    assert client.get("/api/tax/mappings").json() == []
    assert db_session.query(TaxCategoryMapping).count() == 0
    sheet = _sheet(client)
    for number in ("6400", "6950"):
        acct = next(a for a in sheet["accounts"] if a["account_number"] == number)
        assert acct["placed"] is False and acct["line"] == acct["default_line"]
    assert all(ln["code"] for ln in sheet["lines"])
    data = _report(client)
    assert _line_of(data, "6400")["line"] == "Line 18 - Office expense"
    assert data["net_profit"] == pytest.approx(_net_income(client))
    # the other worksheets: the same lines and figures as before
    for slug, figures in others.items():
        assert _figures(_report_of(db_session, slug)) == figures
        assert [ln["line"] for ln in _report_of(db_session, slug)["lines"]] == (
            others_lines[slug]
        )
    # starting Form 1065 over then clears the line the mapping gave it
    client.post(
        "/api/tax/worksheets/form_1065/start-over",
        json={"starting_set": "form_1065", "confirm": True},
    )
    sheet = _sheet(client, "form_1065")
    assert all(ln["code"] for ln in sheet["lines"])
    assert _figures(_report_of(db_session, "form_1065")) == others["form_1065"]


def test_starting_over_own_lines_leaves_the_older_mappings_alone(
    client, year_of_books, seed_accounts
):
    client.post(
        "/api/tax/mappings",
        json={"account_id": seed_accounts["6400"].id, "tax_line": "Line 22"},
    )
    r = client.post(
        "/api/tax/worksheets/own/start-over",
        json={"starting_set": "empty", "confirm": True},
    )
    assert r.status_code == 200, r.text
    assert r.json()["mappings_now"] == 0
    assert "mapping" not in r.json()["message"]
    assert len(client.get("/api/tax/mappings").json()) == 1


def _report_of(db, slug):
    """A worksheet's report for the year, read without choosing it (which
    would save it)."""
    db.expire_all()
    return get_worksheet_data(db, slug, date(2026, 1, 1), date(2026, 12, 31))


def test_deleting_an_unused_account_takes_its_tax_choices_with_it(
    client, db_session, seed_accounts
):
    acct = client.post(
        "/api/accounts",
        json={"name": "Software", "account_number": "6710", "account_type": "expense"},
    ).json()
    client.put(
        "/api/tax/worksheets/schedule_c/accounts",
        json={"accounts": [{"account_id": acct["id"], "line": "18"}]},
    )
    client.post(
        "/api/tax/mappings", json={"account_id": acct["id"], "tax_line": "Line 22"}
    )
    r = client.delete(f"/api/accounts/{acct['id']}")
    assert r.status_code == 200, r.text
    assert db_session.query(TaxLineAssignment).count() == 0
    assert db_session.query(TaxCategoryMapping).count() == 0


# ---------------------------------------------------------------------------
# The upgrade: the same figures before and after, until something changes
# ---------------------------------------------------------------------------


def _old_report(db, form, start, end):
    """The report as SlowBooks Pro 2.32 drew it (app/services/tax_export.py
    before #1574), kept here verbatim in substance: what a company saw
    before the upgrade."""
    spec = TAX_FORMS[form]
    by_id, order = spec["by_id"], spec["order"]
    type_default, defaults = spec["type_default"], spec["defaults"]
    custom_mappings = {
        m.account_id: m.tax_line for m in db.query(TaxCategoryMapping).all()
    }
    results = (
        db.query(
            Account,
            sqlfunc.coalesce(sqlfunc.sum(TransactionLine.debit), 0),
            sqlfunc.coalesce(sqlfunc.sum(TransactionLine.credit), 0),
        )
        .join(TransactionLine, TransactionLine.account_id == Account.id)
        .join(Transaction, TransactionLine.transaction_id == Transaction.id)
        .filter(
            Account.account_type.in_(
                [AccountType.INCOME, AccountType.EXPENSE, AccountType.COGS]
            )
        )
        .filter(Transaction.date >= start, Transaction.date <= end)
        .group_by(Account.id)
        .all()
    )
    lines = {}
    for acct, total_debit, total_credit in results:
        custom = custom_mappings.get(acct.id)
        line_id = tax_line_id(custom, form)
        if line_id is None and not custom:
            line_id = defaults.get(acct.account_number or "")
            type_part = by_id[type_default[acct.account_type]][1]
            if line_id is not None and by_id[line_id][1] != type_part:
                line_id = None
        if line_id is None and not custom:
            line_id = type_default[acct.account_type]
        if line_id is not None:
            key, label, part = (
                line_id,
                f"Line {line_id} - {by_id[line_id][0]}",
                by_id[line_id][1],
            )
            sort_key = (order[line_id], "")
        else:
            fallback = type_default[acct.account_type]
            part = by_id[fallback][1]
            key, label = f"custom:{custom}:{part}", custom
            sort_key = (order[fallback], custom)
        debit = Decimal(str(total_debit or 0))
        credit = Decimal(str(total_credit or 0))
        amount = _q(credit - debit) if part == "income" else _q(debit - credit)
        entry = lines.setdefault(
            key,
            {
                "line": label,
                "line_id": line_id,
                "part": part,
                "accounts": [],
                "total": Decimal("0"),
                "_order": sort_key,
            },
        )
        entry["accounts"].append((acct.account_number, acct.name, float(amount)))
        entry["total"] += amount
    out = sorted(lines.values(), key=lambda ln: ln.pop("_order"))

    def _sum(pred):
        return sum((ln["total"] for ln in out if pred(ln)), Decimal("0"))

    rl, tl = spec["receipts_line"], spec["returns_line"]
    gross = _sum(lambda ln: ln["line_id"] == rl)
    returns = _sum(lambda ln: ln["line_id"] == tl)
    cogs = _sum(lambda ln: ln["part"] == "deduction" and ln["line_id"] != tl)
    other = _sum(lambda ln: ln["part"] == "income" and ln["line_id"] != rl)
    expenses = _sum(lambda ln: ln["part"] == "expense")
    gross_income = gross - returns - cogs + other
    return {
        "lines": [
            (
                ln["line"],
                ln["line_id"],
                ln["part"],
                sorted(ln["accounts"]),
                float(ln["total"]),
            )
            for ln in out
        ],
        "figures": [
            float(x)
            for x in (
                gross,
                returns,
                cogs,
                other,
                gross_income,
                expenses,
                gross_income - expenses,
            )
        ],
    }


def _new_report(db, form, start, end):
    data = get_tax_form_data(db, form, start, end)
    assert data["unassigned"] == []
    return {
        "lines": [
            (
                ln["line"],
                ln["line_id"],
                ln["part"],
                sorted(
                    (a["account_number"], a["account_name"], a["amount"])
                    for a in ln["accounts"]
                ),
                ln["total"],
            )
            for ln in data["lines"]
        ],
        "figures": [
            data[k]
            for k in (
                "gross_receipts",
                "returns_and_allowances",
                "cost_of_goods_sold",
                "other_income",
                "gross_income",
                "total_expenses",
                "net_profit",
            )
        ],
    }


def _cfg(url):
    from alembic.config import Config

    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    cfg.attributes["database_url"] = url
    return cfg


def test_the_migration_is_the_head():
    from alembic.script import ScriptDirectory

    script = ScriptDirectory.from_config(_cfg("sqlite://"))
    assert len(script.get_heads()) == 1  # one chain; test_migration_chain_770 walks it
    assert script.get_revision(REVISION).down_revision == BELOW


FORMS = ("Schedule C", "Form 1065", "Form 1120", "Form 1120-S")


def _tables_and_mappings(url):
    import sqlalchemy as sa

    engine = sa.create_engine(url)
    try:
        names = set(sa.inspect(engine).get_table_names())
        with engine.connect() as conn:
            n = conn.execute(sa.text("SELECT count(*) FROM tax_category_mappings"))
            return names, n.scalar()
    finally:
        engine.dispose()


def _columns_of_later_steps(engine, *models):
    """The models carry columns that steps after this one add (a journal
    line's equipment, #1568), and the ORM names every column when it
    writes a row. The books at the step below are given those columns,
    empty, so their entries can be written: none is this step's, and the
    steps that add them leave a column that is already there alone."""
    from sqlalchemy import inspect, text

    with engine.begin() as conn:
        for model in models:
            table = model.__table__
            have = {c["name"] for c in inspect(conn).get_columns(table.name)}
            for col in table.columns:
                if col.name in have:
                    continue
                assert col.nullable, (table.name, col.name)
                kind = col.type.compile(engine.dialect)
                conn.execute(
                    text(f'ALTER TABLE {table.name} ADD COLUMN "{col.name}" {kind}')
                )


# These books are kept at steps from before a company could have a trust
# account (#1696), so the question every posting asks, whether an account
# is one, is answered here: none is.
@patch("app.services.trust.trust_account_ids", lambda db: set())
def _walk(url):
    """Books with activity and mappings made at the step below; the report
    before (as 2.32 drew it) and after the upgrade, the same on all four
    forms; the first change saves each worksheet and changes nothing; down
    and up again."""
    from alembic import command
    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    cfg = _cfg(url)
    command.upgrade(cfg, BELOW)
    engine = create_engine(url)
    _columns_of_later_steps(engine, Account, Transaction, TransactionLine)
    start, end = date(2026, 1, 1), date(2026, 12, 31)
    with Session(engine) as db:
        accts = {}
        for entry in CHART_OF_ACCOUNTS:
            a = Account(
                account_number=entry["account_number"],
                name=entry["name"],
                account_type=AccountType(entry["account_type"]),
            )
            db.add(a)
            accts[entry["account_number"]] = a
        odd = Account(
            account_number="6999", name="Odd", account_type=AccountType.EXPENSE
        )
        db.add(odd)
        accts["6999"] = odd
        db.flush()
        _books(db, accts)
        _post(db, accts, "6999", "1000", Decimal("7.00"))
        _post(db, accts, "1000", "4300", Decimal("300.00"))
        _post(db, accts, "5300", "1000", Decimal("80.00"))
        _post(db, accts, "6400", "1000", Decimal("99.00"), day=date(2025, 12, 31))
        # the mappings a company saved before: lines named on some forms,
        # labels of their own, an alias, a blank
        for number, text in (
            ("6950", "Line 18"),
            ("6200", "Schedule C, Line 10"),
            ("6960", "Charitable (review)"),
            ("6300", "Charitable (review)"),
            ("6110", "Line 7"),
            ("4900", "Line 1"),
            ("5300", "Subcontractors"),
            ("4300", "Grants"),
            ("6810", "Line 27"),
            ("6700", ""),
            # round 13: a Schedule C line's words; on the other forms a
            # line of its own, as 2.32 drew it (Form 1065's 22 is a total)
            ("6400", "Line 22 - Supplies"),
        ):
            db.add(TaxCategoryMapping(account_id=accts[number].id, tax_line=text))
        db.commit()
        before = {form: _old_report(db, form, start, end) for form in FORMS}
    engine.dispose()

    command.upgrade(cfg, REVISION)
    names, mappings = _tables_and_mappings(url)
    assert {"tax_worksheets", "tax_lines", "tax_line_assignments"} <= names
    assert mappings == 11
    engine = create_engine(url)
    with Session(engine) as db:
        after = {form: _new_report(db, form, start, end) for form in FORMS}
        assert after == before
        # the first change saves each worksheet, and the saved copy draws
        # the same figures: an order of the same lines changes nothing
        from app.services import tax_lines

        for form in FORMS:
            slug = tax_lines.FORM_WORKSHEET[form]
            keys = [ln.key for ln in load(db, slug).lines]
            tax_lines.reorder(db, slug, keys)
        db.commit()
        assert db.query(TaxWorksheet).count() == 4
        assert {form: _new_report(db, form, start, end) for form in FORMS} == before
    engine.dispose()

    command.upgrade(cfg, REVISION)  # already there: nothing to do
    command.downgrade(cfg, BELOW)
    names, mappings = _tables_and_mappings(url)
    assert not {"tax_worksheets", "tax_lines", "tax_line_assignments"} & names
    assert mappings == 11
    command.upgrade(cfg, REVISION)
    # books that already have the tables (stamped back, as create_all books
    # are): a no-op, not an error
    command.stamp(cfg, BELOW)
    command.upgrade(cfg, REVISION)


def test_the_upgrade_keeps_every_figure_on_a_sqlite_file(tmp_path):
    _walk("sqlite:///" + (tmp_path / "books.db").as_posix())


def test_the_upgrade_keeps_every_figure_on_postgresql(postgres_url):  # noqa: F811
    _walk(postgres_url)


# ---------------------------------------------------------------------------
# The docs
# ---------------------------------------------------------------------------


def test_the_docs_and_the_changelog_describe_it():
    features = (ROOT / "docs" / "features.md").read_text(encoding="utf-8")
    assert "**Tax lines**" in features
    assert "| `/api/tax/worksheets/{worksheet}/accounts` |" in features
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    section = changelog[
        changelog.index("### v2.33.0") : changelog.index("\n### v2.32.4")
    ]
    ours = [p for p in section.strip().split("\n\n") if "(#1574)" in p]
    assert len(ours) == 1
    notes = (ROOT / "docs" / "release-notes" / "2.33.0.md").read_text(encoding="utf-8")
    assert "Tax Lines" in notes
    for text in (features, ours[0], notes):
        assert "MCP" not in text
