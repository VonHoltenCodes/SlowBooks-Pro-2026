"""The Statement of Financial Position lists net assets by fund.

Beneath each restriction's line, a row per fund (class) with its balance from
the start of the books through the as-of date. The rows follow the statement's
own split: 3400 and restricted funds' income are "with"; everything else, all
expenses included, is "without". So each list adds up to its total. The rows
are only inserted: every row and figure the statement had stays as it was."""

import csv
import io
import json
import re
import shutil
import subprocess
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.accounts import Account, AccountType
from app.services.accounting import create_journal_entry, find_nonprofit_account

AS_OF = "2026-12-31"
SOFP = "/api/reports/statement-of-financial-position"
WITHOUT = "Net Assets Without Donor Restrictions"
WITH = "Net Assets With Donor Restrictions"
YOUTH_WITHOUT = "Youth (restricted fund: part without restrictions)"


def _sofp(client, as_of=AS_OF, **params):
    r = client.get(SOFP, params={"as_of_date": as_of, **params})
    assert r.status_code == 200, r.text
    return r.json()


def _lines(d, side):
    return {f["label"]: f["amount"] for f in d["net_assets_by_fund"][side]}


def _adds_up(d):
    for side in ("without", "with"):
        total = sum(
            (Decimal(str(f["amount"])) for f in d["net_assets_by_fund"][side]),
            Decimal("0"),
        )
        assert total == Decimal(str(d[f"net_assets_{side}"])), side
    assert d["total_assets"] == d["total_liabilities_and_net_assets"]


@pytest.fixture(name="books")
def books_fixture(client, db_session, seed_accounts):
    """An empty nonprofit with four funds, and a `post` for its entries."""
    client.put("/api/settings", json={"company_type": "nonprofit"})
    client.post("/api/nonprofit/setup-accounts")

    def fund(name, restriction="unrestricted"):
        r = client.post("/api/classes", json={"name": name, "restriction": restriction})
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def account(name, number, kind, detail=None):
        row = Account(
            name=name, account_number=number, account_type=kind, detail_type=detail
        )
        db_session.add(row)
        db_session.flush()
        return row.id

    b = {
        "general": fund("General"),
        "building": fund("Building"),
        "missions": fund("Missions"),
        "youth": fund("Youth", "temporarily_restricted"),
        "bank": seed_accounts["1010"].id,
        "income": seed_accounts["4000"].id,
        "expense": seed_accounts["6000"].id,
        "3300": find_nonprofit_account(db_session, "3300").id,
        "3400": find_nonprofit_account(db_session, "3400").id,
        "opening": account("Opening Balances", "3955", AccountType.EQUITY),
        "interest": account(
            "Interest Earned", "7955", AccountType.INCOME, "other_income"
        ),
        "loan": account("Building Loan", "2955", AccountType.LIABILITY),
        "loss": account("Storm Loss", "8955", AccountType.EXPENSE, "other_expense"),
    }

    def post(debit, credit, amount, fund=None, day=date(2026, 3, 1), **classes):
        """DR `debit` / CR `credit`. `fund` goes on the transaction; a
        debit_fund / credit_fund on its own line."""

        def line(acct, side, other):
            out = {"account_id": b[acct], side: Decimal(amount), other: Decimal("0")}
            if classes.get(f"{side}_fund"):
                out["class_id"] = b[classes[f"{side}_fund"]]
            return out

        create_journal_entry(
            db_session,
            day,
            "test entry",
            [line(debit, "debit", "credit"), line(credit, "credit", "debit")],
            class_id=b[fund] if fund else None,
        )
        db_session.commit()

    b["post"] = post
    return b


def test_unrestricted_funds_with_every_kind_of_activity(client, books):
    post = books["post"]
    post("bank", "opening", "1000", "general", day=date(2024, 12, 31))
    post("bank", "3300", "500", "building", day=date(2024, 12, 31))
    post("bank", "income", "300", "general", day=date(2025, 6, 1))
    post("expense", "bank", "120.25", "general")
    post("bank", "interest", "7.50", "building")
    post("loss", "bank", "40", "building")
    # after the date: not counted
    post("bank", "income", "9999", "general", day=date(2027, 1, 1))
    d = _sofp(client)
    # Missions has no activity and is listed at zero; nothing is Unassigned
    assert d["net_assets_by_fund"]["without"] == [
        {
            "class_id": books["building"],
            "class_name": "Building",
            "label": "Building",
            "amount": 467.5,
        },
        {
            "class_id": books["general"],
            "class_name": "General",
            "label": "General",
            "amount": 1179.75,
        },
        {
            "class_id": books["missions"],
            "class_name": "Missions",
            "label": "Missions",
            "amount": 0.0,
        },
    ]
    assert _lines(d, "with") == {"Youth": 0.0}
    _adds_up(d)
    # as of an earlier date, the balances of that date
    assert _lines(_sofp(client, "2024-12-31"), "without") == {
        "Building": 500.0,
        "General": 1000.0,
        "Missions": 0.0,
    }


def test_the_lines_own_fund_wins_and_a_transfer_moves_only_the_funds(client, books):
    post = books["post"]
    post("bank", "income", "800", "general", credit_fund="building")
    before = _sofp(client)
    assert _lines(before, "without")["Building"] == 800.0
    post("3300", "3300", "250", debit_fund="building", credit_fund="general")
    after = _sofp(client)
    assert _lines(after, "without") == {
        "Building": 550.0,
        "General": 250.0,
        "Missions": 0.0,
    }
    _adds_up(after)
    for d in (before, after):
        d.pop("net_assets_by_fund")
    assert after == before


def test_activity_with_no_fund_is_unassigned_on_its_own_side(client, books):
    post = books["post"]
    post("bank", "income", "100", "general")
    post("bank", "income", "60")
    post("bank", "opening", "15")
    post("bank", "3400", "30")
    # 3400 under an unrestricted fund: Unassigned, as on Fund Balances
    post("bank", "3400", "5", "general")
    d = _sofp(client)
    assert list(_lines(d, "without").items()) == [
        ("Building", 0.0),
        ("General", 100.0),
        ("Missions", 0.0),
        ("Unassigned", 75.0),
    ]
    assert _lines(d, "with") == {"Youth": 0.0, "Unassigned": 35.0}
    _adds_up(d)


def test_a_restricted_fund_through_spending_and_release(client, books):
    post = books["post"]
    post("bank", "3400", "200", "youth", day=date(2025, 12, 31))  # opening
    post("bank", "income", "1000", "youth")
    post("expense", "bank", "300", "youth")
    d = _sofp(client)
    # spending does not reduce the restricted balance until it is released:
    # it is on the "without" side, in the restricted fund's name
    assert _lines(d, "with") == {"Youth": 1200.0}
    assert _lines(d, "without")[YOUTH_WITHOUT] == -300.0
    _adds_up(d)
    r = client.post(
        "/api/nonprofit/releases",
        json={"date": "2026-06-30", "class_id": books["youth"], "amount": "300"},
    )
    assert r.status_code == 201, r.text
    d = _sofp(client)
    assert _lines(d, "with") == {"Youth": 900.0}
    assert YOUTH_WITHOUT not in _lines(d, "without")
    _adds_up(d)
    funds = client.get(
        f"/api/reports/fund-balances?start_date=2026-01-01&end_date={AS_OF}"
    ).json()
    assert {f["class_name"]: f["ending"] for f in funds["funds"]} == _lines(d, "with")


def _mixed(books):
    post = books["post"]
    post("bank", "opening", "1000", "general")
    post("bank", "income", "400", "youth")
    post("expense", "bank", "150", "youth")
    post("expense", "bank", "25", "missions")
    post("bank", "income", "60")


def test_the_totals_are_the_balance_sheets_and_do_not_move(client, books):
    _mixed(books)
    d = _sofp(client)
    _adds_up(d)
    bs = client.get(f"/api/reports/balance-sheet?as_of_date={AS_OF}").json()
    assert d["total_net_assets"] == bs["total_equity"] == 1285.0
    assert d["net_assets_without"] == 885.0 and d["net_assets_with"] == 400.0
    # the account lines are as they were
    assert [(r["account_name"], r["amount"]) for r in d["net_assets"]] == [
        ("Opening Balances", 1000.0),
        (WITHOUT, -115.0),
        (WITH, 400.0),
    ]


def test_cash_basis_lines_add_up_too(client, books, seed_customer):
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-03-01",
            "class_id": books["general"],
            "lines": [{"description": "Pledge", "quantity": 1, "rate": 90}],
        },
    )
    assert r.status_code == 201, r.text
    accrual, cash = _sofp(client, basis="accrual"), _sofp(client, basis="cash")
    assert _lines(accrual, "without")["General"] == 90.0
    assert _lines(cash, "without")["General"] == 0.0
    _adds_up(accrual)
    _adds_up(cash)


def test_the_csv_lists_the_funds(client, books):
    _mixed(books)
    text = client.get(f"{SOFP}/csv?as_of_date={AS_OF}").content.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text)))
    start = rows.index(["Net Assets", ""])
    assert rows[start:] == [
        ["Net Assets", ""],
        ["  Opening Balances", "1000.00"],
        [f"  {WITHOUT}", "-115.00"],
        ["    Building", "0.00"],
        ["    General", "1000.00"],
        ["    Missions", "-25.00"],
        [f"    {YOUTH_WITHOUT}", "-150.00"],
        ["    Unassigned", "60.00"],
        [f"  {WITH}", "400.00"],
        ["    Youth", "400.00"],
        ["Total Net Assets", "1285.00"],
        ["Liabilities + Net Assets", "1285.00"],
    ]


@pytest.fixture(name="pdf_sections")
def pdf_sections_fixture(monkeypatch):
    seen = []

    def fake(sections, *args, **kwargs):
        seen.extend(sections)
        return b"%PDF-1.4 test"

    monkeypatch.setattr("app.services.pdf_service.generate_report_pdf", fake)
    return seen


def _position_rows(sections):
    (section,) = [
        s for s in sections if s["title"].startswith("Statement of Financial Position")
    ]
    return section["rows"]


def test_the_pdf_lists_the_funds(client, books, pdf_sections):
    _mixed(books)
    assert client.get(f"{SOFP}/pdf?as_of_date={AS_OF}").status_code == 200
    rows = _position_rows(pdf_sections)
    at = next(i for i, r in enumerate(rows) if r["cells"][0] == "Net Assets") + 1
    assert [r["cells"] for r in rows[at:]] == [
        ["  Opening Balances", "$1,000.00"],
        [f"  {WITHOUT}", "-$115.00"],
        ["  Building", "$0.00"],
        ["  General", "$1,000.00"],
        ["  Missions", "-$25.00"],
        [f"  {YOUTH_WITHOUT}", "-$150.00"],
        ["  Unassigned", "$60.00"],
        [f"  {WITH}", "$400.00"],
        ["  Youth", "$400.00"],
        ["Total Net Assets", "$1,285.00"],
        ["Liabilities + Net Assets", "$1,285.00"],
    ]
    assert [r.get("indent") for r in rows[at : at + 3]] == [1, 1, 2]


def test_the_statements_pack_lists_them_beside_the_prior_date(
    client, books, pdf_sections
):
    books["post"]("bank", "income", "70", "building", day=date(2025, 5, 1))
    books["post"]("bank", "income", "11", day=date(2025, 5, 1))
    books["post"]("bank", "income", "30", "building")
    books["post"]("income", "bank", "11")  # Unassigned only on the prior date
    books["post"]("bank", "opening", "5", "general")
    r = client.get(
        "/api/reports/financial-statements/pdf"
        f"?start_date=2026-01-01&end_date={AS_OF}&compare=prior_year"
    )
    assert r.status_code == 200, r.text
    cells = [r["cells"] for r in _position_rows(pdf_sections)]
    assert cells[cells.index(["Net Assets", "", ""]) + 1 : -1] == [
        ["  Opening Balances", "$5.00", "$0.00"],
        [f"  {WITHOUT}", "$100.00", "$81.00"],
        ["  Building", "$100.00", "$70.00"],
        ["  General", "$5.00", "$0.00"],
        ["  Missions", "$0.00", "$0.00"],
        ["  Unassigned", "$0.00", "$11.00"],
        [f"  {WITH}", "$0.00", "$0.00"],
        ["  Youth", "$0.00", "$0.00"],
        ["Total Net Assets", "$105.00", "$81.00"],
    ]


def test_renamed_accounts_print_once_under_their_own_names(
    client, db_session, books, pdf_sections
):
    books["post"]("bank", "3300", "50", "general")
    db_session.get(Account, books["3300"]).name = "Undesignated"
    db_session.get(Account, books["3400"]).name = "Designated"
    db_session.commit()
    text = client.get(f"{SOFP}/csv?as_of_date={AS_OF}").content.decode("utf-8-sig")
    client.get(f"{SOFP}/pdf?as_of_date={AS_OF}")
    for labels in (
        [r[0].strip() for r in csv.reader(io.StringIO(text))],
        [r["cells"][0].strip() for r in _position_rows(pdf_sections)],
    ):
        assert labels[labels.index("Net Assets") + 1 :] == [
            "Undesignated",
            "Building",
            "General",
            "Missions",
            "Designated",
            "Youth",
            "Total Net Assets",
            "Liabilities + Net Assets",
        ]


def test_a_business_has_no_fund_lines(client, books, pdf_sections):
    _mixed(books)
    url = f"/api/reports/balance-sheet?as_of_date={AS_OF}"
    sheet = client.get(url).json()
    position = _sofp(client)
    client.put("/api/settings", json={"company_type": "business"})
    business = client.get(url).json()
    assert "net_assets_by_fund" not in business
    assert business["total_equity"] == sheet["total_equity"]
    assert [e["amount"] for e in business["equity"]] == [
        e["amount"] for e in sheet["equity"]
    ]
    pdf = client.get(f"/api/reports/balance-sheet/pdf?as_of_date={AS_OF}")
    assert pdf.status_code == 200
    printed = [r["cells"][0].strip() for s in pdf_sections for r in s["rows"]]
    assert printed and not {"Building", "Missions", "Youth", "Unassigned"} & set(
        printed
    )
    # the nonprofit statement's own address, asked of a business: as before
    plain = _sofp(client)
    assert "net_assets_by_fund" not in plain
    position.pop("net_assets_by_fund")
    assert plain == position
    assert "Missions" not in client.get(f"{SOFP}/csv?as_of_date={AS_OF}").text


# reports.js's own function, with the page around it stubbed: it prints the
# table it drew from the statement given on stdin
_SCREEN = r"""
const fs = require("fs");
const escapeHtml = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
const formatCurrency = (v) => Number(v).toFixed(2);
const formatDate = (s) => s;
const API = { get: async () => JSON.parse(fs.readFileSync(0, "utf8")) };
const ReportsPage = {
    _viewReturn: {}, _basisOpts: () => ({}), _basisQs: () => "", _basisKeep: () => ({}),
    _basisWords: () => "", _basisNote: () => "", _exportButtons: () => "",
    defaultPeriod: () => "",
    openPeriodModal: async (_title, _period, draw) =>
        console.log(await draw("", { as_of_date: "2026-12-31" }, {})),
};
const src = fs.readFileSync("app/static/js/reports.js", "utf8");
const start = src.indexOf("ReportsPage.statementOfFinancialPosition = ");
eval(src.slice(start, src.indexOf("ReportsPage.fundBalances = ", start)));
ReportsPage.statementOfFinancialPosition();
"""


def _screen(data):
    out = subprocess.run(
        ["node", "-e", _SCREEN],
        input=json.dumps(data),
        cwd=Path(__file__).resolve().parents[1],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr
    return out.stdout


def _screen_rows(html):
    return [
        [
            re.sub("<[^>]+>", "", cell).strip()
            for cell in re.findall(r"<td.*?</td>", row, re.S)
        ]
        for row in re.findall(r"<tr.*?</tr>", html, re.S)
    ]


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
def test_the_screen_lists_the_funds(client, books):
    _mixed(books)
    client.put(f"/api/classes/{books['missions']}", json={"name": "Missions <b>"})
    data = _sofp(client)
    html = _screen(data)
    rows = _screen_rows(html)
    at = rows.index(["Net Assets", ""]) + 1
    assert rows[at:] == [
        ["Opening Balances", "1000.00"],
        [WITHOUT, "-115.00"],
        [WITH, "400.00"],
        [WITHOUT, "885.00"],
        ["Building", "0.00"],
        ["General", "1000.00"],
        ["Missions &lt;b>", "-25.00"],
        [YOUTH_WITHOUT, "-150.00"],
        ["Unassigned", "60.00"],
        [WITH, "400.00"],
        ["Youth", "400.00"],
        ["Total Net Assets", "1285.00"],
        ["Liabilities + Net Assets", "1285.00"],
    ]
    # the accounts still open their transactions
    for key in ("opening", "3300", "3400"):
        assert html.count(f"openDrillDown({books[key]},") == 1


_SECTION_ROWS = {
    "Assets",
    "Liabilities",
    "Net Assets",
    "Total Assets",
    "Total Liabilities",
    "Total Net Assets",
    "Liabilities + Net Assets",
}


def _every_kind(client, books, seed_customer):
    """Assets, a liability, other equity, both kinds of fund, Unassigned
    activity, and an open invoice, which only accrual counts; some of it
    the year before."""
    post = books["post"]
    post("bank", "opening", "1000", "general", day=date(2025, 2, 1))
    post("bank", "3400", "200", "youth", day=date(2025, 2, 1))
    post("bank", "income", "45", day=date(2025, 2, 1))
    post("bank", "loan", "700", "building")
    post("bank", "opening", "15")
    post("bank", "3300", "80", "building")
    post("bank", "income", "400", "youth")
    post("expense", "bank", "150", "youth")
    post("expense", "bank", "25", "missions")
    post("bank", "income", "60")
    r = client.post(
        "/api/invoices",
        json={
            "customer_id": seed_customer.id,
            "date": "2026-03-01",
            "class_id": books["general"],
            "lines": [{"description": "Pledge", "quantity": 1, "rate": 90}],
        },
    )
    assert r.status_code == 201, r.text


def _no_funds(monkeypatch):
    monkeypatch.setattr(
        "app.services.nonprofit_reports._net_assets_by_fund",
        lambda *args, **kwargs: {"without": [], "with": []},
    )


@pytest.mark.parametrize("basis", ["accrual", "cash"])
def test_every_existing_figure_is_the_same_with_the_fund_lines(
    client, books, seed_customer, monkeypatch, basis
):
    _every_kind(client, books, seed_customer)
    d = _sofp(client, basis=basis)
    _adds_up(d)
    lines = d.pop("net_assets_by_fund")
    assert {"Building", "General", "Missions", YOUTH_WITHOUT, "Unassigned"} == {
        f["label"] for f in lines["without"]
    }
    assert [f["label"] for f in lines["with"]] == ["Youth"]

    _no_funds(monkeypatch)
    before = _sofp(client, basis=basis)
    assert before.pop("net_assets_by_fund") == {"without": [], "with": []}
    for key in (
        "assets",
        "liabilities",
        "net_assets",
        "net_assets_without",
        "net_assets_with",
        "total_assets",
        "total_liabilities",
        "total_net_assets",
        "total_liabilities_and_net_assets",
    ):
        assert d[key] == before[key], key
    assert d == before  # and every other field
    # the figures themselves: the invoice is income on the accrual basis only
    invoice = 90.0 if basis == "accrual" else 0.0
    assert d["total_liabilities"] == 700.0
    assert [(r["account_name"], r["amount"]) for r in d["net_assets"]] == [
        ("Opening Balances", 1015.0),
        (WITHOUT, 10.0 + invoice),
        (WITH, 600.0),
    ]
    assert d["net_assets_without"] == 1025.0 + invoice
    assert d["net_assets_with"] == 600.0
    assert d["total_net_assets"] == 1625.0 + invoice
    assert d["total_assets"] == 2325.0 + invoice


def _csv_rows(client, basis):
    r = client.get(f"{SOFP}/csv?as_of_date={AS_OF}&basis={basis}")
    assert r.status_code == 200, r.text
    return list(csv.reader(io.StringIO(r.content.decode("utf-8-sig"))))


def _check_inserted(rows, plain, label, anchors, lines):
    """`rows` is `plain` with each side's funds inserted in one block,
    directly beneath that side's anchor row, and nothing else."""
    funds = {f["label"] for side in lines.values() for f in side}
    assert not funds & {label(r) for r in plain}
    assert [r for r in rows if label(r) not in funds] == plain
    labels = [label(r) for r in rows]
    for side, anchor in anchors.items():
        at = max(i for i, name in enumerate(labels) if name == anchor) + 1
        want = [f["label"] for f in lines[side]]
        assert labels[at : at + len(want)] == want
    assert len(rows) == len(plain) + sum(len(side) for side in lines.values())


@pytest.mark.parametrize("basis", ["accrual", "cash"])
@pytest.mark.parametrize("output", ["pdf", "pack", "csv", "screen"])
def test_the_fund_rows_are_only_inserted(
    client, books, seed_customer, pdf_sections, monkeypatch, output, basis
):
    if output == "screen" and shutil.which("node") is None:
        pytest.skip("node is not installed")
    _every_kind(client, books, seed_customer)
    lines = _sofp(client, basis=basis)["net_assets_by_fund"]

    def draw():
        if output == "csv":
            return _csv_rows(client, basis)
        if output == "screen":
            return _screen_rows(_screen(_sofp(client, basis=basis)))
        pdf_sections.clear()
        url = f"{SOFP}/pdf?as_of_date={AS_OF}&basis={basis}"
        if output == "pack":
            url = (
                "/api/reports/financial-statements/pdf?start_date=2026-01-01"
                f"&end_date={AS_OF}&compare=prior_year&basis={basis}"
            )
        r = client.get(url)
        assert r.status_code == 200, r.text
        return _position_rows(pdf_sections)

    def label(row):
        cells = row["cells"] if isinstance(row, dict) else row
        return cells[0].strip() if cells else ""  # the screen's <th> row

    rows = draw()
    _no_funds(monkeypatch)
    plain = draw()
    _check_inserted(rows, plain, label, {"without": WITHOUT, "with": WITH}, lines)
    assert _SECTION_ROWS <= {label(r) for r in plain}
    assert "Opening Balances" in [label(r) for r in plain]
