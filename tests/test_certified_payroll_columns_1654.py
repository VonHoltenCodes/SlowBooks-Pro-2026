"""Union payroll (#1654), 2.33.1 gate NEW-316: on the certified payroll
page the ID no. stays in its column.

The column was 4.5% of the landscape table and its number is kept on one
line, so "XXX-XX-1234" ran on into Work classification ("...1234Journeyman").
It is wider now, and so are the day columns, whose "OT 2.00" ran into the
next day the same way; the width came from columns with room to spare. The
PDF and the print page are drawn from the same template.

Laid out by the PDF engine: every cell's text on the employee's rows is
inside its cell, the masked number and the full one (as an administrator
prints it) alike, with room before the next column. The person, job and
week are tests/test_prevailing_wage_1654.py's made-up book; the full number
is the long-retired specimen 078-05-1120, which belongs to no one. Skipped
without WeasyPrint, like every other layout test here.
"""

import pytest

from tests.test_certified_payroll_1654 import WEEK, _processed
from tests.test_prevailing_wage_1654 import _ok, book, ned_time, person

SPECIMEN = "078-05-1120"
MASKED = "XXX-XX-1120"


def _walk(box):
    yield box
    for child in getattr(box, "children", None) or ():
        yield from _walk(child)


def _texts(box):
    return [b for b in _walk(box) if type(b).__name__ == "TextBox"]


def _rows(doc):
    """The table's rows on the first page, each as its cells."""
    page = doc.pages[0]._page_box
    return [list(r.children) for r in _walk(page) if type(r).__name__ == "TableRowBox"]


def _edges(cell):
    left = cell.border_box_x()
    return left, left + cell.border_width()


@pytest.fixture
def week(client, seed_accounts):
    """A person with an ordinary name in an ordinary classification, with
    overtime on a day: Washington, Christopher, Journeyman."""
    b = book(client)
    _ok(
        client.put(
            f"/api/union/classifications/{b['lab']}", json={"name": "Journeyman"}
        )
    )
    who = person(client, "Christopher", last_name="Washington", ssn=SPECIMEN)
    ned_time(client, b, who["id"])
    _processed(client, who["id"])
    return {"job_id": b["school"], "week_ending": WEEK}


@pytest.mark.parametrize("full, shown", [(False, MASKED), (True, SPECIMEN)])
def test_the_id_number_and_every_cell_stay_inside_their_column(
    client, week, full, shown
):
    weasyprint = pytest.importorskip("weasyprint")
    html = client.get(
        "/api/union/certified/report/print", params={**week, "full_ssn": full}
    ).text
    assert shown in html and "Washington, Christopher" in html
    assert "Journeyman" in html
    doc = weasyprint.HTML(string=html).render()
    rows = _rows(doc)
    (row,) = [r for r in rows if any(t.text == shown for c in r for t in _texts(c))]
    # the ID no.: its text ends inside its cell, with room before the next
    # column's text
    (id_cell,) = [c for c in row if any(t.text == shown for t in _texts(c))]
    (text,) = _texts(id_cell)
    left, right = _edges(id_cell)
    assert text.position_x >= left
    assert text.position_x + text.width <= right - 2, (text.width, right - left)
    nxt = row[row.index(id_cell) + 1]
    (cls,) = _texts(nxt)
    assert cls.text == "Journeyman"
    assert cls.position_x - (text.position_x + text.width) >= 4
    # no text on the employee's rows, or in the headings, runs past its cell
    for r in rows:
        for cell in r:
            lo, hi = _edges(cell)
            for t in _texts(cell):
                assert t.position_x >= lo - 0.01, t.text
                assert t.position_x + t.width <= hi + 0.01, (t.text, t.width, hi - lo)
    # the overtime on Tuesday is on the row, inside its day
    assert any(t.text == "OT 2.00" for c in row for t in _texts(c))


def test_the_columns_add_up_to_the_page():
    import re
    from pathlib import Path

    text = (
        Path(__file__).resolve().parents[1] / "app/templates/certified_payroll.html"
    ).read_text(encoding="utf-8")
    widths = dict(re.findall(r"col\.(c-[a-z]+) \{ width: ([\d.]+)%; \}", text))
    uses = re.findall(r'<col class="(c-[a-z]+)">', text)
    # the seven days are one <col> in a loop
    total = sum(float(widths[c]) * (7 if c == "c-day" else 1) for c in uses)
    assert total == pytest.approx(100)
