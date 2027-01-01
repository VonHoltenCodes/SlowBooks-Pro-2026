"""Many companies from a spreadsheet (#1961, stage 3).

The sheet is SlowBooks Pro's own: the blank one the page hands out defines
its columns. It is read and shown first, every problem in plain words, and
nothing is made until the person confirms; then each row in order is made
by the request + New Company sends, one at a time, so a row that fails
leaves the others made and leaves nothing half-made behind.
"""

# ruff: noqa: F811  (the `install` fixture is imported, then asked for by name)

import csv
import io
import json
from pathlib import Path

import pytest

from app.services import company_bulk as bulk
from app.services import company_service
from app.services import company_template as ct
from tests.test_company_template_1961 import (  # noqa: F401  (the fixture)
    ALL_RULES_SENTENCE,
    MEMORIZED_SENTENCE,
    _add_extras,
    _make,
    _rows,
    _setting,
    install,
)

ROOT = Path(__file__).resolve().parents[1]

USABLE = [
    {
        "file": "firm-standard.db",
        "name": "Firm Standard",
        "company_type": "business",
        "fiscal_calendar": "months",
        "current": True,
    },
    {
        "file": "firm-builders.db",
        "name": "Firm Standard Builders",
        "company_type": "construction",
        "fiscal_calendar": "445",
        "current": False,
    },
]
LISTED = [
    {"file": "firm-standard.db", "name": "Firm Standard"},
    {"file": "firm-builders.db", "name": "Firm Standard Builders"},
    {"file": "someone-elses.db", "name": "Someone Else's Books"},
]


def _sheet(*rows, headings=bulk.HEADINGS):
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(headings)
    for row in rows:
        writer.writerow(row)
    return out.getvalue()


def _read(*rows, **kw):
    return bulk.read_sheet(_sheet(*rows, **kw), usable=USABLE, listed=LISTED)


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(tmp_path))
    return tmp_path


# ---------------------------------------------------------------------------
# The blank sheet
# ---------------------------------------------------------------------------


def test_the_blank_sheet_has_the_exact_headings_and_one_made_up_row():
    rows = list(csv.reader(io.StringIO(bulk.blank_sheet_csv())))
    assert rows[0] == [
        "Company Name",
        "Legal Entity",
        "Company Type",
        "First Month of Fiscal Year",
        "Start From",
    ]
    assert len(rows) == 2
    assert "made up" in rows[1][0]

    import openpyxl

    book = openpyxl.load_workbook(io.BytesIO(bulk.blank_sheet_xlsx()))
    sheet = book.active
    assert [c.value for c in sheet[1]] == rows[0]
    assert [c.value or "" for c in sheet[2]] == rows[1]


def test_the_blank_sheet_sent_back_as_it_is_makes_nothing(data_dir):
    with pytest.raises(ValueError, match="no rows"):
        bulk.read_sheet(bulk.blank_sheet_csv(), usable=USABLE, listed=LISTED)


# ---------------------------------------------------------------------------
# Reading a sheet
# ---------------------------------------------------------------------------


def test_a_row_is_shown_as_it_was_understood(data_dir):
    seen = _read(
        ("Juniper Row Bakery", "s corp", "business", "July", "firm standard"),
        ("Lantern Hill Arts", "Nonprofit corporation", "", "", ""),
        ("Alder Street Toys", "", "Real Estate", "10", ""),
        ("Cedar Point Builders", "LLC", "", "", "Firm Standard Builders"),
    )
    assert seen["ready"] == 4 and seen["refused"] == 0
    first, second, third, fourth = seen["rows"]
    assert first["row"] == 2
    assert (first["entity_type"], first["entity_label"]) == ("s_corp", "S corporation")
    assert (first["month"], first["month_label"]) == ("7", "July")
    assert (first["template"], first["template_name"]) == (
        "firm-standard.db",
        "Firm Standard",
    )
    assert first["file"] == "juniper-row-bakery.db"
    # a nonprofit corporation with no type is a Nonprofit company
    assert second["company_type"] == ""
    assert second["company_type_label"] == "Nonprofit"
    assert (third["company_type"], third["month"]) == ("real_estate", "10")
    # the type shown is the template's
    assert fourth["company_type_label"] == "Construction"


def test_headings_match_whatever_their_case_and_extra_columns_are_said(data_dir):
    seen = _read(
        ("x", "Juniper Row Bakery", "MAY"),
        headings=("Notes", "company name", "FIRST MONTH OF FISCAL YEAR"),
    )
    assert seen["unknown_columns"] == ["Notes"]
    assert seen["rows"][0]["name"] == "Juniper Row Bakery"
    assert seen["rows"][0]["month"] == "5"


@pytest.mark.parametrize(
    "row, words",
    [
        (("", "LLC", "", "", ""), "no company name"),
        (("???", "", "", "", ""), "no letter or number"),
        (("Firm Standard", "", "", "", ""), "already exists"),
        (("firm standard", "", "", "", ""), "already exists"),
        (("Juniper Row Bakery", "guild", "", "", ""), "is not a legal entity"),
        (("Juniper Row Bakery", "", "bakery", "", ""), "is not a company type"),
        (("Juniper Row Bakery", "", "", "Smarch", ""), "is not a month"),
        (("Juniper Row Bakery", "", "", "13", ""), "is not a month"),
        (("Juniper Row Bakery", "", "", "", "No Such Firm"), "No company in this"),
        (
            ("Juniper Row Bakery", "", "", "", "Someone Else's Books"),
            "administrator of",
        ),
        (
            ("Juniper Row Bakery", "", "Nonprofit", "", "Firm Standard"),
            "as the template is",
        ),
        (
            ("Juniper Row Bakery", "", "", "March", "Firm Standard Builders"),
            "calendar of weeks",
        ),
    ],
)
def test_every_problem_is_said_in_plain_words(data_dir, row, words):
    seen = _read(row)
    assert seen["ready"] == 0 and seen["refused"] == 1
    only = seen["rows"][0]
    assert not only["ok"]
    assert any(words in p for p in only["problems"]), only["problems"]


def test_a_name_repeated_in_the_sheet_is_said_on_the_later_row(data_dir):
    seen = _read(
        ("Juniper Row Bakery", "", "", "", ""),
        ("JUNIPER ROW BAKERY", "", "", "", ""),
        ("Juniper Row: Bakery", "", "", "", ""),
    )
    first, second, third = seen["rows"]
    assert first["ok"]
    assert second["problems"] == ["This name is also on row 2 of the sheet."]
    assert "same file name as row 2" in third["problems"][0]


def test_a_file_already_in_the_company_folder_is_a_problem(data_dir):
    folder = data_dir / "companies"
    folder.mkdir()
    (folder / "juniper-row-bakery.db").write_bytes(b"")
    seen = _read(("Juniper Row Bakery", "", "", "", ""))
    assert "already exists" in seen["rows"][0]["problems"][0]


def test_blank_rows_are_passed_over_and_row_numbers_are_the_sheets(data_dir):
    seen = _read(
        ("", "", "", "", ""),
        ("Juniper Row Bakery", "", "", "", ""),
        ("", "", "", "", ""),
        ("Alder Street Toys", "", "", "", ""),
    )
    assert [r["row"] for r in seen["rows"]] == [3, 5]


def test_a_sheet_with_no_name_column_or_too_many_rows_is_refused_whole(data_dir):
    with pytest.raises(ValueError, match='no "Company Name" column'):
        bulk.read_sheet("Client,Type\nA,Business\n", usable=[], listed=[])
    too_many = _sheet(
        *[(f"Example Client {n}", "", "", "", "") for n in range(bulk.MAX_ROWS + 1)]
    )
    with pytest.raises(ValueError, match="at most 500"):
        bulk.read_sheet(too_many, usable=[], listed=[])
    at_the_limit = _sheet(
        *[(f"Example Client {n}", "", "", "", "") for n in range(bulk.MAX_ROWS)]
    )
    assert bulk.read_sheet(at_the_limit, usable=[], listed=[])["ready"] == 500


def test_the_report_says_what_happened_and_is_safe_to_open():
    text = bulk.report_csv(
        [
            {"row": 2, "name": "Juniper Row Bakery", "result": "made", "file": "j.db"},
            {
                "row": 3,
                "name": "=cmd|' /C calc'!A0",
                "result": "refused",
                "details": "This name has no letter.",
            },
            {"row": 4, "name": "Alder Street Toys", "result": "skipped"},
        ]
    )
    rows = list(csv.reader(io.StringIO(text)))
    assert rows[0] == ["Row", "Company Name", "Result", "File", "Details"]
    assert rows[1] == ["2", "Juniper Row Bakery", "Made", "j.db", ""]
    assert rows[2][2:] == ["Refused", "", "This name has no letter."]
    assert not rows[2][1].startswith("=")
    assert rows[3][2] == "Not made"


# ---------------------------------------------------------------------------
# Through the app
# ---------------------------------------------------------------------------


def _upload(client, text, name="companies.csv"):
    return client.post(
        "/api/companies/bulk/preview",
        files={"file": (name, text.encode("utf-8"), "text/csv")},
    )


def _files(box):
    return sorted(p.name for p in (box.data / "companies").iterdir())


def test_the_preview_makes_nothing(install):
    client = install.sign_in("pat", install.password)
    before = _files(install)
    manifest = (install.data / "companies.json").read_text()
    r = _upload(
        client,
        _sheet(
            ("Juniper Row Bakery", "LLC", "", "July", "Firm Standard"),
            ("Firm Standard", "", "", "", ""),
        ),
    )
    assert r.status_code == 200, r.text
    seen = r.json()
    assert (seen["ready"], seen["refused"], seen["limit"]) == (1, 1, 500)
    assert seen["rows"][0]["template"] == install.template
    assert _files(install) == before
    assert (install.data / "companies.json").read_text() == manifest


def test_an_excel_sheet_is_read_the_same(install):
    import openpyxl

    book = openpyxl.load_workbook(io.BytesIO(bulk.blank_sheet_xlsx()))
    sheet = book.active
    sheet.append(["Juniper Row Bakery", "LLC", "Business", "July", ""])
    buf = io.BytesIO()
    book.save(buf)
    client = install.sign_in("pat", install.password)
    r = client.post(
        "/api/companies/bulk/preview",
        files={"file": ("companies.xlsx", buf.getvalue(), "application/zip")},
    )
    assert r.status_code == 200, r.text
    rows = r.json()["rows"]
    # the example row is passed over
    assert [(x["row"], x["name"], x["month"]) for x in rows] == [
        (3, "Juniper Row Bakery", "7")
    ]


def test_the_run_makes_each_row_and_a_failure_leaves_the_others(install, monkeypatch):
    """What the page does after the confirm: one POST a row, in order."""
    client = install.sign_in("pat", install.password)
    seen = _upload(
        client,
        _sheet(
            ("Juniper Row Bakery", "S corporation", "", "July", "Firm Standard"),
            ("Alder Street Toys", "", "", "", "Firm Standard"),
            ("Cedar Point Arts", "Nonprofit corporation", "", "April", ""),
        ),
    ).json()
    assert seen["ready"] == 3

    real = ct.apply_snapshot

    def fails_for_the_second(session, snap):
        name = session.execute(
            ct._tables()["settings"]
            .select()
            .where(ct._tables()["settings"].c.key == "company_name")
        ).first()
        if name and name.value == "Alder Street Toys":
            raise RuntimeError("the disk is full")
        return real(session, snap)

    monkeypatch.setattr(ct, "apply_snapshot", fails_for_the_second)
    results = []
    for row in seen["rows"]:
        body = {"name": row["name"]}
        if row["template"]:
            body["template"] = row["template"]
        elif row["company_type"]:
            body["company_type"] = row["company_type"]
        if row["month"]:
            body["fiscal_year_start_month"] = int(row["month"])
        if row["entity_type"]:
            body["entity_type"] = row["entity_type"]
        results.append(client.post("/api/companies", json=body))
    assert [r.status_code for r in results] == [201, 400, 201]
    assert results[1].json()["detail"] == ct.COPY_FAILED

    names = [
        c["name"]
        for c in json.loads((install.data / "companies.json").read_text())["companies"]
    ]
    assert names == ["Firm Standard", "Juniper Row Bakery", "Cedar Point Arts"]
    assert not list((install.data / "companies").glob("alder-street-toys.db*"))

    first = results[0].json()["file"]
    assert _setting(install.data, first, "fiscal_year_start_month") == "7"
    assert _setting(install.data, first, "entity_type") == "s_corp"
    assert _setting(install.data, first, "default_terms") == "Net 21"
    third = results[2].json()["file"]
    assert _setting(install.data, third, "company_type") == "nonprofit"
    assert _setting(install.data, third, "fiscal_year_start_month") == "4"
    assert _setting(install.data, third, "entity_type") == "nonprofit_corp"
    # the normal starter, not the template's chart
    assert _rows(
        install.data, third, "SELECT COUNT(*) FROM accounts WHERE account_number='4110'"
    ) == [(0,)]

    # the same sheet again: every name is now in use, or free to make
    again = _upload(
        client,
        _sheet(
            ("Juniper Row Bakery", "", "", "", ""),
            ("Alder Street Toys", "", "", "", ""),
        ),
    ).json()
    assert [r["ok"] for r in again["rows"]] == [False, True]


def test_the_runs_two_choices_reach_every_row_that_starts_from_a_company(install):
    """What the page sends when both boxes are ticked: the two choices on
    each row that starts from a company, and on no other row. Each answer
    says what came, which the page puts in the row's details."""
    _add_extras(install.data, install.template, install.ids)
    client = install.sign_in("pat", install.password)
    seen = _upload(
        client,
        _sheet(
            ("Juniper Row Bakery", "", "", "", "Firm Standard"),
            ("Cedar Point Arts", "", "", "", ""),
            ("Alder Street Toys", "", "", "", "Firm Standard"),
        ),
    ).json()
    assert seen["ready"] == 3
    # the sheet has no column for either choice
    assert seen["columns"] == list(bulk.HEADINGS)
    assert not [h for h in bulk.HEADINGS if "rule" in h.lower() or "memor" in h.lower()]
    made = []
    for row in seen["rows"]:
        body = {"name": row["name"]}
        if row["template"]:
            body["template"] = row["template"]
            body["copy_bank_rules"] = True
            body["copy_memorized_transactions"] = True
        r = client.post("/api/companies", json=body)
        assert r.status_code == 201, r.text
        made.append(r.json())
    both = ALL_RULES_SENTENCE + " " + MEMORIZED_SENTENCE
    assert [m.get("summary") for m in made] == [both, None, both]
    for m, rules, memorized in zip(made, (4, 0, 4), (1, 0, 1)):
        assert _rows(install.data, m["file"], "SELECT COUNT(*) FROM bank_rules") == [
            (rules,)
        ]
        assert _rows(
            install.data, m["file"], "SELECT COUNT(*) FROM memorized_transactions"
        ) == [(memorized,)]
        assert _rows(install.data, m["file"], "SELECT COUNT(*) FROM transactions") == [
            (0,)
        ]
    # the report takes the row's details as the page writes them
    details = f"Started from Firm Standard. {both}"
    report = client.post(
        "/api/companies/bulk/report",
        json={
            "rows": [
                {
                    "row": 2,
                    "name": "Juniper Row Bakery",
                    "result": "made",
                    "file": made[0]["file"],
                    "details": details,
                }
            ]
        },
    )
    assert report.status_code == 200, report.text
    assert list(csv.reader(io.StringIO(report.text)))[1][4] == details


def test_the_report_comes_back_as_a_csv_file(install):
    client = install.sign_in("pat", install.password)
    r = client.post(
        "/api/companies/bulk/report",
        json={
            "rows": [
                {
                    "row": 2,
                    "name": "Juniper Row Bakery",
                    "result": "made",
                    "file": "j.db",
                }
            ]
        },
    )
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/csv")
    assert "new-companies-report.csv" in r.headers["content-disposition"]
    assert "Juniper Row Bakery,Made,j.db" in r.text


def test_the_blank_sheets_download(install):
    client = install.sign_in("pat", install.password)
    r = client.get("/api/companies/bulk/blank.csv")
    assert r.status_code == 200
    assert r.text.lstrip("\ufeff").splitlines()[0] == ",".join(bulk.HEADINGS)
    r = client.get("/api/companies/bulk/blank.xlsx")
    assert r.status_code == 200
    assert r.content[:4] == b"PK\x03\x04"


def test_only_an_administrator_previews_or_saves_a_report(install):
    client = install.sign_in("lee", install.password)
    r = _upload(client, _sheet(("Juniper Row Bakery", "", "", "", "")))
    assert r.status_code == 403, r.text
    r = client.post("/api/companies/bulk/report", json={"rows": []})
    assert r.status_code == 403, r.text


def test_a_server_that_keeps_databases_refuses_the_sheet(install, monkeypatch):
    client = install.sign_in("pat", install.password)
    monkeypatch.setattr(company_service, "_is_sqlite", lambda: False)
    r = _upload(client, _sheet(("Juniper Row Bakery", "", "", "", "")))
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == ct.NOT_ON_DATABASES


def test_a_sheet_that_cannot_be_used_is_refused_in_a_sentence(install):
    client = install.sign_in("pat", install.password)
    r = _upload(client, "Client,Type\nA,Business\n")
    assert r.status_code == 400
    assert r.json()["detail"] == bulk.NO_NAME_COLUMN
    r = _upload(client, ",".join(bulk.HEADINGS) + "\n")
    assert r.status_code == 400
    assert r.json()["detail"] == bulk.EMPTY_SHEET
    r = client.post(
        "/api/companies/bulk/preview",
        files={"file": ("old.xls", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1", "x")},
    )
    assert r.status_code == 400
    assert ".xlsx" in r.json()["detail"]


def test_the_upload_is_held_to_the_import_size_limit(install, monkeypatch):
    from app.services import upload_limits

    # read_limited's own default is the import limit; a body over it is 413
    client = install.sign_in("pat", install.password)
    big = "Company Name\n" + ("x" * 1024 + "\n") * (
        upload_limits.MAX_IMPORT_BYTES // 1024 + 2
    )
    r = _upload(client, big)
    assert r.status_code == 413, r.text[:200]


# ---------------------------------------------------------------------------
# The page
# ---------------------------------------------------------------------------


def test_the_page_is_wired_and_says_its_limit():
    js = ROOT / "app" / "static" / "js"
    app_js = (js / "app.js").read_text(encoding="utf-8")
    assert "'/companies/bulk'" in app_js
    assert "CompanyBulkPage.render()" in app_js
    src = (js / "companies.js").read_text(encoding="utf-8")
    page = src.split("const CompanyBulkPage = {", 1)[1]
    assert f"at most {bulk.MAX_ROWS} companies" in page
    assert "Nothing has been made yet." in page
    assert "/api/companies/bulk/blank.xlsx" in page
    assert "/api/companies/bulk/blank.csv" in page
    assert "askConfirm(" in page.split("async make()", 1)[1].split("const run", 1)[0]
    assert "Save report (CSV)" in page
    # the button on Company Files
    assert 'href="#/companies/bulk"' in src.split("const CompanyBulkPage", 1)[0]
    # every heading of the blank sheet is named on the page
    for heading in bulk.HEADINGS:
        assert heading in page, heading


def test_the_page_asks_the_two_choices_once_for_the_whole_run():
    src = (ROOT / "app" / "static" / "js" / "companies.js").read_text(encoding="utf-8")
    page = src.split("const CompanyBulkPage = {", 1)[1]
    render = page.split("render() {", 1)[1].split("async preview(", 1)[0]
    # the same two boxes as the New Company form, shown from the start
    assert "CompaniesPage._extrasHTML('bulk-companies')" in render
    assert '<div class="form-group" id="bulk-companies-extras">' in render
    assert "every row that starts from a company" in render
    make = page.split("async make()", 1)[1].split("async saveReport()", 1)[0]
    assert "bulk-companies-bank-rules" in make and "bulk-companies-memorized" in make
    # sent only on a row that starts from a company
    sent = make.split("if (r.template) {", 1)[1].split("} else if", 1)[0]
    assert "body.copy_bank_rules = true" in sent
    assert "body.copy_memorized_transactions = true" in sent
    assert "copy_" not in make.split("} else if (r.company_type)", 1)[1]
    assert "made.summary" in make
