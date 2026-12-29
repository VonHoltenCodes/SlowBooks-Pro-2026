"""The lines behind an item report's row say which row they are (#1790).

The view of an item's lines has an address with only the item's id in it
(#/reports/item-lines?kind=sales&item_id=3&…), so a reload has to learn the
name from the server: each lines answer carries `item_name`, worded as the
report's own row is.
"""

from tests.test_reports_by_item import PERIOD, data  # noqa: F401  (the fixture)


def _lines(client, report, item_id, extra=""):
    r = client.get(f"/api/reports/{report}/lines?item_id={item_id}&{PERIOD}{extra}")
    assert r.status_code == 200, r.text
    return r.json()


def _row_names(client, report):
    rows = client.get(f"/api/reports/{report}?{PERIOD}").json()["items"]
    return {row["item_id"]: row["item_name"] for row in rows}


def test_an_items_lines_carry_the_name_its_row_has(client, data):  # noqa: F811
    for report in ("sales-by-item", "purchases-by-item"):
        names = _row_names(client, report)
        assert data["tracked"] in names, report
        answer = _lines(client, report, data["tracked"])
        assert answer["item_name"] == names[data["tracked"]] == "Gadget"
        assert answer["lines"], report


def test_the_no_item_row_and_an_unknown_item_are_named_too(client, data):  # noqa: F811
    assert _lines(client, "sales-by-item", "none")["item_name"] == "No item"
    assert _lines(client, "purchases-by-item", "none")["item_name"] == "No item"
    # an id no item has: no lines, and a name that says which id was asked
    gone = _lines(client, "sales-by-item", 987654)
    assert gone["lines"] == [] and gone["item_name"] == "Item 987654"


def test_the_unapplied_payments_row_is_named_on_both_bases(client, data):  # noqa: F811
    label = "Payments received, not yet applied"
    for basis in ("cash", "accrual"):
        answer = _lines(client, "sales-by-item", "unapplied", f"&basis={basis}")
        assert answer["item_name"] == label, basis
