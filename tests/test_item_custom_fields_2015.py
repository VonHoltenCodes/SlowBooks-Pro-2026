"""Custom fields on items, and the item's Code, on purchase orders and bills
(#2015).

An item carries up to five plain-text values of the company's own (custom1
to custom5, 200 characters each): a warehouse bin, a shelf. The company names
the ones it uses in Settings (item_custom1_name ..., 40 characters), and a
field with no name shows nowhere. For each named field, and for the item's
Code, two boxes say whether it prints under the lines of a purchase order
and of a bill. Every box starts unticked, and with all of them unticked both
documents are, to the byte, what the templates drew before any of this
existed: the comparison here is of the whole document, against the same
templates with the new markup taken out.

The item form and the Settings section are tests/js/item_custom_fields_2015.test.cjs;
the migration is tests/test_migration_item_custom_fields_2015.py; the copy
into a company started from another is tests/test_company_template_1961.py.
"""

import csv
import io
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.settings import DEFAULT_SETTINGS
from app.services import item_custom_fields as icf
from app.services import pdf_service

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "app" / "templates"
KEYS = ("custom1", "custom2", "custom3", "custom4", "custom5")
LONG = "B" * 200  # the longest value a field takes, with no place to break


def _ok(r, status=200):
    assert r.status_code == status, r.text
    return r.json()


def _settings(client, **values):
    return client.put("/api/settings", json=values)


def _item(client, name="Widget", **more):
    body = {"name": name, "item_type": "product", "rate": "25.00", "cost": "4.00"}
    return _ok(client.post("/api/items", json={**body, **more}), 201)


def _token_client(client, role):
    tok = _ok(client.post("/api/tokens", json={"label": role, "role": role}), 201)
    api = TestClient(app)
    api.headers["Authorization"] = f"Bearer {tok['token']}"
    return api


# ---------------------------------------------------------------------------
# the names and the print boxes: settings
# ---------------------------------------------------------------------------


def test_the_keys_are_the_ones_documented():
    assert icf.KEYS == KEYS
    assert sorted(icf.SETTING_DEFAULTS) == sorted(
        [f"item_custom{n}_name" for n in range(1, 6)]
        + [f"item_custom{n}_print_{d}" for n in range(1, 6) for d in ("po", "bill")]
        + ["item_code_print_po", "item_code_print_bill"]
    )
    for key, value in icf.SETTING_DEFAULTS.items():
        assert DEFAULT_SETTINGS[key] == value


def test_a_company_starts_with_no_field_named_and_nothing_printed(client):
    settings = _ok(client.get("/api/settings"))
    for n in range(1, 6):
        assert settings[f"item_custom{n}_name"] == ""
    for key in icf.PRINT_SETTINGS:
        assert settings[key] == "false", key
    assert icf.names(settings) == {}
    assert icf.printed(settings, "po") == [] and icf.printed(settings, "bill") == []


def test_names_and_boxes_are_saved_and_read_back(client):
    saved = _ok(
        _settings(
            client,
            item_custom1_name="  Bin  ",
            item_custom3_name="Supplier   part no.",
            item_custom1_print_po="true",
            item_custom3_print_bill="true",
            item_code_print_po="true",
        )
    )
    # trimmed, runs of spaces as one
    assert saved["item_custom1_name"] == "Bin"
    assert saved["item_custom3_name"] == "Supplier part no."
    settings = _ok(client.get("/api/settings"))
    assert icf.names(settings) == {"custom1": "Bin", "custom3": "Supplier part no."}
    assert icf.printed(settings, "po") == [("code", "Code"), ("custom1", "Bin")]
    assert icf.printed(settings, "bill") == [("custom3", "Supplier part no.")]
    # a name taken away: the field is not in use, whatever its box says
    _ok(_settings(client, item_custom1_name=""))
    settings = _ok(client.get("/api/settings"))
    assert "custom1" not in icf.names(settings)
    assert settings["item_custom1_print_po"] == "true"
    assert icf.printed(settings, "po") == [("code", "Code")]


def test_a_name_is_forty_characters_at_most(client):
    _ok(_settings(client, item_custom2_name="N" * 40))
    r = _settings(client, item_custom2_name="N" * 41, item_custom4_name="Shelf")
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert "item custom field 2 is at most 40 characters; this one is 41" in detail
    assert detail.endswith("Nothing was saved.")
    settings = _ok(client.get("/api/settings"))
    assert settings["item_custom2_name"] == "N" * 40
    assert settings["item_custom4_name"] == ""  # the save was refused whole


@pytest.mark.parametrize("key", ["item_custom1_print_po", "item_code_print_bill"])
def test_a_box_is_on_or_off_and_nothing_else(client, key):
    r = _settings(client, **{key: "yes"})
    assert r.status_code == 422, r.text
    assert key in r.json()["detail"]
    assert _ok(client.get("/api/settings"))[key] == "false"


@pytest.mark.parametrize("role", ["bookkeeper", "readonly"])
def test_the_names_and_boxes_are_an_administrators(client, role):
    api = _token_client(client, role)
    r = api.put(
        "/api/settings",
        json={"item_custom1_name": "Bin", "item_custom1_print_po": "true"},
    )
    assert r.status_code == 403, r.text
    settings = _ok(client.get("/api/settings"))
    assert settings["item_custom1_name"] == ""
    assert settings["item_custom1_print_po"] == "false"


# ---------------------------------------------------------------------------
# the values: the item's own operations
# ---------------------------------------------------------------------------


def test_an_item_carries_its_fields_under_keys_that_do_not_change(client):
    made = _item(client, custom1="  A-14-3  ", custom5="Top shelf")
    assert made["custom1"] == "A-14-3"  # trimmed
    assert [made[k] for k in KEYS] == ["A-14-3", None, None, None, "Top shelf"]
    # no field is named yet: the values are kept, and the names say so
    assert made["custom_field_names"] == {}

    _ok(_settings(client, item_custom1_name="Bin"))
    read = _ok(client.get(f"/api/items/{made['id']}"))
    assert read["custom1"] == "A-14-3"
    assert read["custom_field_names"] == {"custom1": "Bin"}
    [listed] = [i for i in _ok(client.get("/api/items")) if i["id"] == made["id"]]
    assert listed["custom1"] == "A-14-3" and listed["custom5"] == "Top shelf"
    assert listed["custom_field_names"] == {"custom1": "Bin"}

    # renamed: the key and the value stay
    _ok(_settings(client, item_custom1_name="Location"))
    read = _ok(client.get(f"/api/items/{made['id']}"))
    assert read["custom1"] == "A-14-3"
    assert read["custom_field_names"] == {"custom1": "Location"}


def test_a_field_is_changed_and_cleared_through_the_items_edit(client):
    made = _item(client, custom1="A-14-3", custom2="Aisle 4")
    url = f"/api/items/{made['id']}"
    changed = _ok(client.put(url, json={"custom1": "B-02-1"}))
    assert (changed["custom1"], changed["custom2"]) == ("B-02-1", "Aisle 4")
    # an edit that leaves the fields out leaves them alone
    kept = _ok(client.put(url, json={"description": "Blue"}))
    assert (kept["custom1"], kept["custom2"]) == ("B-02-1", "Aisle 4")
    # a blank clears one, and so does null
    cleared = _ok(client.put(url, json={"custom1": "   ", "custom2": None}))
    assert (cleared["custom1"], cleared["custom2"]) == (None, None)


def test_a_value_is_two_hundred_characters_at_most(client):
    made = _item(client, custom3="V" * 200)
    assert made["custom3"] == "V" * 200
    r = client.post(
        "/api/items",
        json={"name": "Too long", "item_type": "product", "custom3": "V" * 201},
    )
    assert r.status_code == 422, r.text
    r = client.put(f"/api/items/{made['id']}", json={"custom4": "V" * 201})
    assert r.status_code == 422, r.text
    assert _ok(client.get(f"/api/items/{made['id']}"))["custom4"] is None
    assert "Too long" not in [i["name"] for i in _ok(client.get("/api/items"))]


def test_who_may_edit_items_edits_the_fields_and_who_may_read_reads_them(client):
    made = _item(client, custom1="A-14-3")
    _ok(_settings(client, item_custom1_name="Bin"))
    url = f"/api/items/{made['id']}"
    reader = _token_client(client, "readonly")
    read = _ok(reader.get(url))
    assert read["custom1"] == "A-14-3"
    assert read["custom_field_names"] == {"custom1": "Bin"}
    assert reader.put(url, json={"custom1": "Z-9"}).status_code == 403
    writer = _token_client(client, "bookkeeper")
    assert _ok(writer.put(url, json={"custom1": "Z-9"}))["custom1"] == "Z-9"
    assert (
        _ok(
            writer.post(
                "/api/items",
                json={"name": "Gadget", "item_type": "product", "custom2": "Rack 2"},
            ),
            201,
        )["custom2"]
        == "Rack 2"
    )


def test_a_save_over_someone_elses_change_is_still_refused(client):
    made = _item(client, custom1="A-14-3")
    url = f"/api/items/{made['id']}"
    opened = made["version"]
    theirs = _ok(client.put(url, json={"custom1": "B-02-1"}))
    assert theirs["version"] != opened  # a field's change moves the version
    r = client.put(url, json={"custom1": "C-77"}, headers={"If-Match": f'"{opened}"'})
    assert r.status_code in (409, 412), r.text
    assert _ok(client.get(url))["custom1"] == "B-02-1"
    mine = client.put(
        url, json={"custom1": "C-77"}, headers={"If-Match": f'"{theirs["version"]}"'}
    )
    assert _ok(mine)["custom1"] == "C-77"


def test_the_search_finds_what_is_in_a_field_in_use(client):
    _item(client, "Widget", custom1="A-14-3", custom2="Mezzanine")
    _item(client, "Gadget", custom1="B-02-1")

    def found(term):
        return sorted(
            i["name"] for i in _ok(client.get("/api/items", params={"q": term}))
        )

    # no field is named: the search is name or code, as before
    assert found("a-14") == [] and found("widg") == ["Widget"]
    _ok(_settings(client, item_custom1_name="Bin"))
    assert found("a-14") == ["Widget"]
    assert found("-0") == ["Gadget"]
    assert found("mezz") == []  # custom2 has no name
    # a typed % is that character, as in a name
    assert found("%") == []


# ---------------------------------------------------------------------------
# the items CSV
# ---------------------------------------------------------------------------


def _export(client):
    r = client.get("/api/csv/export/items")
    assert r.status_code == 200, r.text
    return list(csv.reader(io.StringIO(r.text.lstrip("\ufeff"))))


def _import(client, text):
    r = client.post(
        "/api/csv/import/items",
        files={"file": ("items.csv", text.encode("utf-8"), "text/csv")},
    )
    return _ok(r)


def test_the_export_of_a_company_with_no_named_field_is_the_file_it_always_was(client):
    _item(client, custom1="A-14-3")
    assert _export(client)[0] == [
        "ID",
        "Name",
        "Code",
        "Type",
        "Description",
        "Rate",
        "Cost",
        "Taxable",
        "Negative Price",
    ]


def test_the_export_and_import_carry_the_fields_in_use(client, db_session):
    from app.models.items import Item

    _ok(_settings(client, item_custom1_name="Bin", item_custom4_name="Shelf"))
    _item(
        client, "Widget", code="WID-100", custom1="A-14-3", custom4="Top", custom2="x"
    )
    _item(client, "Gadget", custom4="Low")
    rows = _export(client)
    # headed by the stable keys, not the company's names; custom2 has no name
    assert rows[0][-2:] == ["Custom 1", "Custom 4"]
    by_name = {r[1]: r for r in rows[1:]}
    assert by_name["Widget"][-2:] == ["A-14-3", "Top"]
    assert by_name["Gadget"][-2:] == ["", "Low"]

    # the same file into books that have none of the items: the round trip
    text = io.StringIO()
    out = csv.writer(text)
    out.writerow(rows[0])
    for row in rows[1:]:
        out.writerow([row[0], "Second " + row[1], ""] + row[3:])
    result = _import(client, text.getvalue())
    assert result["created"] == 2 and result["errors"] == [], result
    db_session.expire_all()
    copy = db_session.query(Item).filter(Item.name == "Second Widget").one()
    assert (copy.custom1, copy.custom2, copy.custom4) == ("A-14-3", None, "Top")
    copy = db_session.query(Item).filter(Item.name == "Second Gadget").one()
    assert (copy.custom1, copy.custom4) == (None, "Low")


def test_the_import_reads_a_column_headed_with_the_companys_name_for_the_field(
    client, db_session
):
    from app.models.items import Item

    _ok(_settings(client, item_custom2_name="Bin"))
    result = _import(
        client,
        "Name,Rate,Bin,Custom Field 5\nWidget,2.50,A-14-3,Rack 2\nGadget,1,,\n",
    )
    assert result["created"] == 2 and result["errors"] == [], result
    widget = db_session.query(Item).filter(Item.name == "Widget").one()
    assert (widget.custom2, widget.custom5) == ("A-14-3", "Rack 2")
    gadget = db_session.query(Item).filter(Item.name == "Gadget").one()
    assert [getattr(gadget, k) for k in KEYS] == [None] * 5


def test_the_import_refuses_a_row_whose_value_is_too_long(client, db_session):
    from app.models.items import Item

    result = _import(client, f"Name,Custom 1\nWidget,{'V' * 201}\nGadget,{'V' * 200}\n")
    assert result["created"] == 1, result
    assert result["errors"] == [
        "Row 2: Custom 1 is at most 200 characters; this one is 201. "
        "Widget was not imported."
    ]
    assert [i.name for i in db_session.query(Item)] == ["Gadget"]


# ---------------------------------------------------------------------------
# on paper: a purchase order and a bill
# ---------------------------------------------------------------------------

# What #2015 added to each of the two templates. Taken out, the template is
# the one that printed before (checked against the repository's history when
# this was written); each is there exactly once.
_ADDED = (
    "{% if line_item_fields %}\n"
    "    /* an item's Code and custom fields under a line's description (#2015): "
    "smaller, and a long value wraps in the description's own column */\n"
    "    .item-field { font-size: 8pt; color: #4a4a6a; }{% endif %}",
    "{% set item_fields %}{% if line_item_fields %}"
    "{% for f in line_item_fields.get(line.id, ()) %}"
    '<div class="item-field">{{ f.label }}: {{ f.value }}</div>'
    "{% endfor %}{% endif %}{% endset %}",
    "{% if not d_end %}{{ item_fields }}{% endif %}",
    "{% if d_end %}{{ item_fields }}{% endif %}",
)
_DOCS = {"po": "purchase_order_pdf.html", "bill": "bill_pdf.html"}


def _unmodified(name):
    source = (TEMPLATES / name).read_text(encoding="utf-8")
    for piece in _ADDED:
        assert source.count(piece) == 1, (name, piece)
        source = source.replace(piece, "")
    assert "item_field" not in source and "2015" not in source
    return source


@pytest.fixture
def before(monkeypatch):
    """use(): from here on the two documents are drawn by the templates as
    they were before #2015, through the same renderer."""
    env = pdf_service._jinja_env
    real = env.get_template

    def use():
        old = {name: env.from_string(_unmodified(name)) for name in _DOCS.values()}
        monkeypatch.setattr(
            env,
            "get_template",
            lambda name, *a, **k: old[name] if name in old else real(name, *a, **k),
        )

    return use


def _vendor(client):
    return _ok(
        client.post("/api/vendors?force=true", json={"name": "Harbor Supply"}), 201
    )


DESCRIPTIONS = (
    "Blue widgets, boxed",
    "Freight",
    "Gadget with a long description that runs on for a while so that it wraps "
    "onto a second line of the page the way a real one does, and then some more",
    "Sprocket",
)


def _documents(client, seed_accounts, **item_more):
    """A purchase order and a bill of the same four lines: an item with a
    Code and fields, a line with no item, an item with nothing in any field,
    and an item with a Code only."""
    widget = _item(
        client,
        "Widget",
        code="WID-100",
        custom1="A-14-3",
        custom2="Top shelf",
        **item_more,
    )
    gadget = _item(client, "Gadget")
    sprocket = _item(client, "Sprocket", code="SPR-7")
    vendor = _vendor(client)
    lines = [
        {
            "item_id": widget["id"],
            "description": DESCRIPTIONS[0],
            "quantity": 3,
            "rate": "4.00",
        },
        {"description": DESCRIPTIONS[1], "quantity": 1, "rate": "18.50"},
        {
            "item_id": gadget["id"],
            "description": DESCRIPTIONS[2],
            "quantity": 2,
            "rate": "7.25",
        },
        {
            "item_id": sprocket["id"],
            "description": DESCRIPTIONS[3],
            "quantity": 5,
            "rate": "1.10",
        },
    ]
    po = _ok(
        client.post(
            "/api/purchase-orders",
            json={
                "vendor_id": vendor["id"],
                "date": "2026-06-01",
                "notes": "Dock 2",
                "lines": lines,
            },
        ),
        201,
    )
    expense = seed_accounts["6000"].id
    bill = _ok(
        client.post(
            "/api/bills",
            json={
                "vendor_id": vendor["id"],
                "bill_number": "B-1001",
                "date": "2026-06-02",
                "notes": "Received in full",
                "lines": [ln | {"account_id": expense} for ln in lines],
            },
        ),
        201,
    )
    return {"po": po["id"], "bill": bill["id"]}


def _html(db_session, doc, doc_id):
    from app.routes.bills import _bill_html
    from app.routes.purchase_orders import _po_html

    db_session.expire_all()
    return (_po_html if doc == "po" else _bill_html)(db_session, doc_id)[1]


class _Lines(HTMLParser):
    """The description cell of each row of the line table: its own text,
    and the text of each .item-field under it."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.rows = []  # [description, [field, ...]]
        self.in_body = self.cell = self.field = False
        self.column = self.tables = 0
        self.fields_anywhere = 0
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        classes = (a.get("class") or "").split()
        if tag == "div" and "item-field" in classes:
            self.fields_anywhere += 1
            if self.cell:
                self.field = True
                self.rows[-1][1].append("")
        elif tag == "table":
            self.tables += 1  # the totals are a table inside the last row
        elif tag == "tbody" and self.tables == 1:
            self.in_body = True
        elif tag == "tr" and self.in_body and self.tables == 1:
            self.column = 0
        elif tag == "td" and self.in_body and self.tables == 1:
            self.column += 1
            if self.column == 1 and "colspan" not in a:
                self.cell = True
                self.rows.append(["", []])

    def handle_endtag(self, tag):
        if tag == "td" and self.tables == 1:
            self.cell = False
        elif tag == "div" and self.field:
            self.field = False
        elif tag == "table":
            self.tables -= 1
            if not self.tables:
                self.in_body = False

    def handle_data(self, data):
        if self.field:
            self.rows[-1][1][-1] += data
        elif self.cell:
            self.rows[-1][0] += data


def _lines(html):
    parsed = _Lines(html)
    rows = [(" ".join(d.split()), f) for d, f in parsed.rows if d.strip() or f]
    # every printed field is under a line's description, and nowhere else
    assert parsed.fields_anywhere == sum(len(f) for _d, f in rows)
    return rows


ALL_ON = {key: "true" for key in icf.PRINT_SETTINGS}


@pytest.mark.parametrize("doc", ["po", "bill"])
def test_with_every_box_off_the_document_is_what_it_was_to_the_byte(
    client, seed_accounts, db_session, before, doc
):
    ids = _documents(client, seed_accounts)
    untouched = _html(db_session, doc, ids[doc])
    # the fields named, and still nothing ticked: named is not printed
    _ok(_settings(client, item_custom1_name="Bin", item_custom2_name="Shelf"))
    named = _html(db_session, doc, ids[doc])
    before()
    was = _html(db_session, doc, ids[doc])
    assert "<!DOCTYPE html>" in was and was.rstrip().endswith("</html>")
    for text in DESCRIPTIONS:
        assert text.split(",")[0] in was
    assert untouched.encode("utf-8") == was.encode("utf-8")
    assert named.encode("utf-8") == was.encode("utf-8")
    for absent in ("item-field", "A-14-3", "WID-100", "Top shelf", "Bin:", "Code:"):
        assert absent not in was, absent


@pytest.mark.parametrize("doc", ["po", "bill"])
def test_the_template_without_the_new_markup_draws_the_same_with_boxes_on(
    client, seed_accounts, db_session, before, doc
):
    """The other half of the proof: what is compared above really is a
    template that prints none of it, whatever the settings say."""
    ids = _documents(client, seed_accounts)
    off = _html(db_session, doc, ids[doc])
    _ok(_settings(client, item_custom1_name="Bin", **ALL_ON))
    assert _html(db_session, doc, ids[doc]) != off
    before()
    assert _html(db_session, doc, ids[doc]) == off


@pytest.mark.parametrize("doc", ["po", "bill"])
def test_a_ticked_field_prints_under_its_line_and_nowhere_else(
    client, seed_accounts, db_session, doc
):
    ids = _documents(client, seed_accounts)
    off = _html(db_session, doc, ids[doc])
    _ok(
        _settings(
            client,
            item_custom1_name="Bin",
            item_custom2_name="Shelf",
            item_custom3_name="Aisle",
            **ALL_ON,
        )
    )
    on = _html(db_session, doc, ids[doc])
    rows = _lines(on)
    assert [d for d, _f in rows] == [" ".join(d.split()) for d in DESCRIPTIONS]
    assert [f for _d, f in rows] == [
        # the Code first, then the fields in order; Aisle has no value
        ["Code: WID-100", "Bin: A-14-3", "Shelf: Top shelf"],
        [],  # a line with no item
        [],  # an item with nothing in any field
        ["Code: SPR-7"],
    ]
    # the same four columns, and the rest of the page as it was
    heads = (
        r"<thead><tr><th>Description</th><th class=\"r\" style=\"width:60px;\">Qty</th>"
    )
    assert len(re.findall(heads, on)) == len(re.findall(heads, off)) == 1
    strip = re.compile(r'<div class="item-field">[^<]*</div>')
    css = re.compile(r"\n    /\* an item's Code[^\n]*\n    \.item-field \{[^}]*\}")
    assert css.sub("", strip.sub("", on)) == off

    # each box is its own: the Code on this document only, one field on the other
    other = "bill" if doc == "po" else "po"
    only = {key: "false" for key in icf.PRINT_SETTINGS}
    only[f"item_code_print_{doc}"] = "true"
    only[f"item_custom2_print_{other}"] = "true"
    _ok(_settings(client, **only))
    assert [f for _d, f in _lines(_html(db_session, doc, ids[doc]))] == [
        ["Code: WID-100"],
        [],
        [],
        ["Code: SPR-7"],
    ]
    assert [f for _d, f in _lines(_html(db_session, other, ids[other]))] == [
        ["Shelf: Top shelf"],
        [],
        [],
        [],
    ]


@pytest.mark.parametrize("doc", ["po", "bill"])
def test_a_value_is_printed_as_text_never_as_markup(
    client, seed_accounts, db_session, doc
):
    ids = _documents(client, seed_accounts)
    item = next(i for i in _ok(client.get("/api/items")) if i["name"] == "Widget")
    _ok(client.put(f"/api/items/{item['id']}", json={"custom1": "<b>A&B</b>"}))
    _ok(
        _settings(
            client,
            item_custom1_name="Bin <1>",
            item_custom1_print_po="true",
            item_custom1_print_bill="true",
        )
    )
    html = _html(db_session, doc, ids[doc])
    assert (
        '<div class="item-field">Bin &lt;1&gt;: &lt;b&gt;A&amp;B&lt;/b&gt;</div>'
        in html
    )
    assert "<b>A&B</b>" not in html


def _columns(html):
    """Each row of the line table as WeasyPrint lays it out: where its four
    cells start and how wide they are; with the page's right edge and the
    farthest right any text of the table reaches."""
    from weasyprint.formatting_structure import boxes as wb

    document = pdf_service._layout(html)
    assert document is not None
    rows, reach, edge = [], 0.0, 0.0
    for page in document.pages:
        box = page._page_box
        edge = box.content_box_x() + box.width
        for row in box.descendants():
            if not isinstance(row, wb.TableRowBox):
                continue
            cells = [c for c in row.children if isinstance(c, wb.TableCellBox)]
            if len(cells) != 4:
                continue
            rows.append(
                tuple((round(c.position_x, 2), round(c.width, 2)) for c in cells)
            )
            for text in row.descendants():
                if isinstance(text, wb.TextBox):
                    reach = max(reach, text.position_x + text.width)
    return rows, reach, edge


@pytest.mark.parametrize("doc", ["po", "bill"])
def test_a_two_hundred_character_value_wraps_and_does_not_widen_the_table(
    client, seed_accounts, db_session, doc
):
    """The value is set in the element every printed page sets a long word
    in, which may break at any character (_print_text.html), inside the
    description's own cell. Where WeasyPrint is installed the page is laid
    out too: the four columns are where they are with every box off, and no
    text passes the right margin."""
    ids = _documents(client, seed_accounts, custom3=LONG, custom4="word " * 39 + "end")
    off = _html(db_session, doc, ids[doc])
    names = {f"item_custom{n}_name": f"Field {n}" for n in range(1, 5)}
    _ok(_settings(client, **names, **ALL_ON))
    on = _html(db_session, doc, ids[doc])
    fields = _lines(on)[0][1]
    assert fields[3] == "Field 3: " + LONG
    assert fields[4] == "Field 4: " + "word " * 39 + "end"
    assert pdf_service._PRINT_RULE in on
    broken = re.search(
        r'<div class="item-field">Field 3: <span class="long-word">(.*?)</span></div>',
        on,
    )
    assert broken, "the long value is not set to break"
    assert re.sub(r"<[^>]+>", "", broken.group(1)) == LONG

    try:
        import weasyprint  # noqa: F401
    except (ImportError, OSError):
        return  # no layout engine here (the Windows test job): the markup is the proof
    was, _reach, edge = _columns(off)
    now, reach, now_edge = _columns(on)
    assert len(was) == len(now) == 5  # the heading row and the four lines
    assert now == was, "a column moved or changed width"
    assert now_edge == edge and reach <= edge + 0.01
