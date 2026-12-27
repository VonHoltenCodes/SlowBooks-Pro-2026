"""Bill Quick Entry's line Job box tells a customer's jobs apart (round 14,
NEW-309), in playwright's Chromium on the bakery's books of
tests/test_theme_contrast.py.

At a 1280-wide window the box is 110 to 131px (round 13), and a job reads
"Customer: Job": "Riverfront Arcade: O1 Job A" read "Riverfront Arca…" on
every one of the customer's jobs, with no tooltip. Closed, the box now
cuts the customer and keeps the job ("Riverfr…: O1 Job A"), drawn over the
box for the eye alone: the box's value, which a screen reader reads, stays
the whole name, and so does its tooltip. With the keyboard in the box the
cut goes and the box reads as before. Round 13's points hold: the box is
"Job, line N", at least 110px, the Amount in view and the row not
scrolling sideways, with a Class column on the line and without. The open
list shows each name whole, and the saved bill's lines carry the jobs
chosen.

Round 15 (NEW-312): with a Class column the box stayed 110px at every
window width, too narrow for "R…: O1 Job A" in the Windows and Mac fonts,
and a job of fifteen characters overflowed the wider box too; either way
the cut fell back to the end cut, the customer alone on every line. The
cut now drops the customer before the job ("…: Job", then the job alone,
then the job cut at its end), and the line table takes the wide page, so
the Job box grows with the window past 1280.

Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_bill_quick_entry import JOB_BOX, _pick  # noqa: E402
from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

ROW1 = "#bqe-lines tr:nth-child(1)"
ROW2 = "#bqe-lines tr:nth-child(2)"
CUSTOMER = "Riverfront Arcade"


def _ok(resp):
    assert resp.status_code in (200, 201), resp.text
    return resp.json()


@pytest.fixture
def two_jobs(company):
    """A customer with two jobs whose names differ only at their ends."""
    customer = _ok(company.post("/api/customers", json={"name": CUSTOMER}))
    return [
        _ok(
            company.post(
                "/api/jobs", json={"customer_id": customer["id"], "name": name}
            )
        )
        for name in ("O1 Job A", "O1 Job B")
    ]


# Each line's Job box as drawn: its value, tooltip and name, and the cut
# over it (whether it shows, and what it reads).
JOB_READS = """() => [...document.querySelectorAll('#bqe-lines tr')].map(r => {
    const wrap = r.querySelector('.cbx--line-job');
    const box = wrap.querySelector('.cbx-input');
    const short = wrap.querySelector('.cbx-short');
    const shown = !!short && getComputedStyle(short).display !== 'none';
    return {
        value: box.value,
        title: box.getAttribute('title'),
        name: box.getAttribute('aria-label'),
        job_id: r.querySelector('select.line-job').value,
        cut: shown ? short.textContent : null,
        cut_hidden_from_at: !!short && short.getAttribute('aria-hidden') === 'true',
        box_color: getComputedStyle(box).color,
        focused: document.activeElement === box,
    };
})"""


def _frames(page):
    """Two animation frames: the cut is measured in the next one."""
    page.evaluate(
        "() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))"
    )


@pytest.mark.parametrize("with_class", [False, True], ids=["no-class", "class"])
def test_a_customers_jobs_read_apart_in_the_closed_box(
    browser, company, books, two_jobs, with_class
):
    if with_class:
        _ok(company.post("/api/classes", json={"name": "Round Fourteen Division"}))
    before = {b["id"] for b in _ok(company.get("/api/bills"))}
    page, handled = _open_at(browser, company, "#/bill-entry", width=1280)
    page.wait_for_selector("#bqe-form")
    settle(page, handled)
    try:
        page.evaluate("() => BillQuickEntry.addLine()")
        settle(page, handled)
        _pick(
            page,
            page.get_by_role("combobox", name="Vendor", exact=True),
            "cascade",
            "Cascade Flour Mill",
        )
        for row, job, amount in ((ROW1, "Job A", "40"), (ROW2, "Job B", "60")):
            _pick(
                page,
                page.locator(f"{row} .cbx--line-account .cbx-input"),
                "6400",
                "6400 - Office Supplies",
            )
            # the open list shows each name whole, not cut at the box's width
            box = page.locator(f"{row} .cbx--line-job .cbx-input")
            box.click()
            page.keyboard.type(job)
            page.wait_for_function(
                "(name) => { const l = document.querySelectorAll('#cbx-listbox [role=option]');"
                " return l.length > 0 && l[0].textContent.trim() === name"
                " && l[0].getAttribute('aria-selected') === 'true'; }",
                arg=f"{CUSTOMER}: O1 {job}",
            )
            option = page.evaluate(
                """() => { const li = document.querySelector('#cbx-listbox [role=option]');
                    return { whole: li.scrollWidth <= li.clientWidth,
                        width: Math.round(li.getBoundingClientRect().width),
                        right: Math.round(li.getBoundingClientRect().right),
                        view: window.innerWidth }; }"""
            )
            assert option["whole"] and option["right"] <= option["view"], option
            page.keyboard.press("Enter")
            page.fill(f"{row} .line-amt", amount)
        page.locator("#bqe-number").click()
        _frames(page)
        closed = page.evaluate(JOB_READS)
        fit = page.evaluate(JOB_BOX)
        # the keyboard in the first line's box: the whole name, as before
        page.locator(f"{ROW1} .cbx--line-job .cbx-input").focus()
        _frames(page)
        focused = page.evaluate(JOB_READS)
        # and the window narrower still: the cut follows the box's width
        page.set_viewport_size({"width": 1100, "height": 800})
        page.locator("#bqe-number").focus()
        _frames(page)
        settle(page, handled)
        narrower = page.evaluate(JOB_READS)
        page.set_viewport_size({"width": 1280, "height": 800})
        _frames(page)
        # saved from the box: the keyboard in the Job box, then Save & Next
        page.locator(f"{ROW1} .cbx--line-job .cbx-input").focus()
        page.click("#bqe-form button[type=submit]")
        page.wait_for_selector("#bqe-log tbody tr")
        settle(page, handled)
    finally:
        page.close()

    a, b = closed
    full = [f"{CUSTOMER}: O1 Job A", f"{CUSTOMER}: O1 Job B"]
    # the value (what a screen reader reads) and the tooltip are the whole name
    assert [a["value"], b["value"]] == full, closed
    assert [a["title"], b["title"]] == full, closed
    assert [a["job_id"], b["job_id"]] == [str(j["id"]) for j in two_jobs]
    # the closed boxes read apart: the customer cut, the job kept
    assert a["cut"] and b["cut"] and a["cut"] != b["cut"], closed
    assert a["cut"].endswith(": O1 Job A") and b["cut"].endswith(": O1 Job B"), closed
    # (the customer's start where the font leaves room for it: in the
    # Windows and Mac fonts the class column's box reads "…: O1 Job A")
    assert "…" in a["cut"] or a["cut"] == "O1 Job A", closed
    assert a["cut_hidden_from_at"] and a["box_color"] == "rgba(0, 0, 0, 0)", closed
    # round 13's points hold
    assert [a["name"], b["name"]] == ["Job, line 1", "Job, line 2"], closed
    assert fit["has_class"] == with_class, fit
    assert fit["job"] >= 110, fit
    assert fit["amt_right"] <= fit["view"], fit
    assert not fit["scrolls"], fit

    one = focused[0]
    assert one["focused"] and one["cut"] is None, focused
    assert one["value"] == full[0] and one["box_color"] != "rgba(0, 0, 0, 0)", focused
    # no tooltip while the box has the keyboard (its value is the name)
    assert one["title"] is None, focused
    # the line that is not focused keeps its cut
    assert focused[1]["cut"] == b["cut"], focused

    assert all(
        r["cut"] and r["cut"].endswith(r["value"][-8:]) for r in narrower
    ), narrower

    made = [bill for bill in _ok(company.get("/api/bills")) if bill["id"] not in before]
    assert len(made) == 1, made
    lines = sorted(
        _ok(company.get(f"/api/bills/{made[0]['id']}"))["lines"],
        key=lambda ln: ln["line_order"],
    )
    assert [(ln["job_id"], float(ln["amount"])) for ln in lines] == [
        (two_jobs[0]["id"], 40.0),
        (two_jobs[1]["id"], 60.0),
    ]


LONG_CUSTOMER = "Harlow Construction"
LONG_JOBS = ("Ridgeway Kitchen Remodel", "Ashfield Mudroom")


@pytest.mark.parametrize("with_class", [False, True], ids=["no-class", "class"])
def test_long_job_names_read_their_jobs_not_the_customer(
    browser, company, books, with_class
):
    """Round 15, NEW-312: "Harlow Construction: Ridgeway Kitchen" and
    "…: Ashfield Mudroom" both read "Harlow Constr…" in the 110px box of a
    company with classes, and a job of fifteen characters read the customer
    alone without one. Each line now reads its own job; at a wider window
    the box is wider, the row still whole."""
    if with_class:
        _ok(company.post("/api/classes", json={"name": "Round Fifteen Division"}))
    customer = _ok(company.post("/api/customers", json={"name": LONG_CUSTOMER}))
    for name in LONG_JOBS:
        _ok(
            company.post(
                "/api/jobs", json={"customer_id": customer["id"], "name": name}
            )
        )
    page, handled = _open_at(browser, company, "#/bill-entry", width=1280)
    page.wait_for_selector("#bqe-form")
    settle(page, handled)
    try:
        page.evaluate("() => BillQuickEntry.addLine()")
        settle(page, handled)
        for row, job in zip((ROW1, ROW2), LONG_JOBS):
            box = page.locator(f"{row} .cbx--line-job .cbx-input")
            box.click()
            page.keyboard.type(job)
            page.wait_for_function(
                "(name) => { const l = document.querySelectorAll('#cbx-listbox [role=option]');"
                " return l.length > 0 && l[0].textContent.trim() === name"
                " && l[0].getAttribute('aria-selected') === 'true'; }",
                arg=f"{LONG_CUSTOMER}: {job}",
            )
            page.keyboard.press("Enter")
        page.locator("#bqe-number").click()
        _frames(page)
        at_1280 = page.evaluate(JOB_READS)
        fit_1280 = page.evaluate(JOB_BOX)
        page.set_viewport_size({"width": 1600, "height": 800})
        settle(page, handled)
        _frames(page)
        at_1600 = page.evaluate(JOB_READS)
        fit_1600 = page.evaluate(JOB_BOX)
    finally:
        page.close()

    full = [f"{LONG_CUSTOMER}: {job}" for job in LONG_JOBS]
    for reads, fit in ((at_1280, fit_1280), (at_1600, fit_1600)):
        seen = (reads, fit)
        assert [r["value"] for r in reads] == full, seen
        assert [r["title"] for r in reads] == full, seen
        assert [r["name"] for r in reads] == ["Job, line 1", "Job, line 2"], seen
        cuts = [r["cut"] or r["value"] for r in reads]
        # the lines read apart, each by its own job, never the customer alone
        assert cuts[0] != cuts[1], seen
        for cut, job in zip(cuts, LONG_JOBS):
            assert job[:5] in cut, seen
        assert fit["has_class"] == with_class, seen
        assert fit["amt_right"] <= fit["view"] and not fit["scrolls"], seen
    # at 1280 the box is as round 13 left it; at 1600 it takes a share of
    # the window's room (it stayed 110px with a Class column)
    assert fit_1280["job"] >= 110, fit_1280
    assert fit_1600["job"] > fit_1280["job"] and fit_1600["job"] >= 150, fit_1600
    assert fit_1600["account_w"] >= fit_1280["account_w"], fit_1600
    assert fit_1600["desc_w"] >= fit_1280["desc_w"], fit_1600


# The bill's own boxes above the lines, and the line table under them.
HEADER_BOXES = """() => {
    const w = sel => Math.round(document.querySelector(sel).getBoundingClientRect().width);
    return { date: w('#bqe-date'), number: w('#bqe-number'), grid: w('#bqe-form > .form-grid'),
             table: w('#bqe-form .bill-lines-table') };
}"""

ALIKE_CUSTOMER = "Seawall Partners"
ALIKE_JOBS = ("Harbor Street Phase 1", "Harbor Street Phase 2")


@pytest.mark.parametrize("with_class", [False, True], ids=["no-class", "class"])
def test_jobs_that_start_alike_read_apart(browser, company, books, with_class):
    """Round 16, NEW-314: "Harbor Street Phase 1" and "Harbor Street Phase
    2" both read "Harbor Street…" at 1280 and 1366 wide, cut at the end. A
    job too long for the box is now cut in its middle, so each line shows
    its job's start and its end."""
    if with_class:
        _ok(company.post("/api/classes", json={"name": "Round Sixteen Division"}))
    customer = _ok(company.post("/api/customers", json={"name": ALIKE_CUSTOMER}))
    for name in ALIKE_JOBS:
        _ok(
            company.post(
                "/api/jobs", json={"customer_id": customer["id"], "name": name}
            )
        )
    page, handled = _open_at(browser, company, "#/bill-entry", width=1280)
    page.wait_for_selector("#bqe-form")
    settle(page, handled)
    seen, header = {}, {}
    try:
        page.evaluate("() => BillQuickEntry.addLine()")
        settle(page, handled)
        for row, job in zip((ROW1, ROW2), ALIKE_JOBS):
            box = page.locator(f"{row} .cbx--line-job .cbx-input")
            box.click()
            page.keyboard.type(job)
            page.wait_for_function(
                "(name) => { const l = document.querySelectorAll('#cbx-listbox [role=option]');"
                " return l.length > 0 && l[0].textContent.trim() === name"
                " && l[0].getAttribute('aria-selected') === 'true'; }",
                arg=f"{ALIKE_CUSTOMER}: {job}",
            )
            page.keyboard.press("Enter")
        page.locator("#bqe-number").click()
        for width in (1280, 1366, 1600):
            page.set_viewport_size({"width": width, "height": 800})
            settle(page, handled)
            _frames(page)
            seen[width] = page.evaluate(JOB_READS)
            header[width] = page.evaluate(HEADER_BOXES)
    finally:
        page.close()

    full = [f"{ALIKE_CUSTOMER}: {job}" for job in ALIKE_JOBS]
    for width, reads in seen.items():
        assert [r["value"] for r in reads] == full, (width, reads)
        assert [r["title"] for r in reads] == full, (width, reads)
        cuts = [r["cut"] or r["value"] for r in reads]
        assert cuts[0] != cuts[1], (width, reads)
        # each reads its own number at the end, and neither the customer alone
        assert cuts[0].endswith("1") and cuts[1].endswith("2"), (width, reads)
        assert not any(c.startswith("Seawall Partners…") for c in cuts), (width, reads)
    # the wide page is the line table's: the bill's own boxes above it stay
    # the usual page's width (a date box ran to 790px at 1920)
    assert header[1600]["table"] > header[1280]["table"], header
    assert header[1600]["grid"] <= 1098, header
    assert header[1600]["date"] <= header[1366]["date"] + 2, header


MIDDLE_CUSTOMER = "Maple Homes"
MIDDLE_PAIRS = (
    ("Maple Court Unit 12 Kitchen", "Maple Court Unit 14 Kitchen", ("12", "14")),
    (
        "Riverside Kitchen East Wing Remodel",
        "Riverside Kitchen West Wing Remodel",
        ("East", "West"),
    ),
)


@pytest.mark.parametrize("with_class", [False, True], ids=["no-class", "class"])
def test_jobs_that_differ_in_the_middle_read_apart(browser, company, books, with_class):
    """Round 16, P16-1 and P16-2: "Maple Court Unit 12 Kitchen" and "… Unit
    14 Kitchen" (and "Riverside Kitchen East Wing Remodel" and "… West …")
    read alike in every Job box of about 155px or less, the middle cut
    dropping the part that differs, and the cut kept whole words at neither
    end ("Harbo…se 1"). The Account and Job columns are now closer to even
    (the Job box 140px at least, the Account box 170), and the cut, read
    against the list's other jobs, keeps the part that tells each apart,
    with whole words where they fit. The box's value and tooltip stay the
    whole name."""
    if with_class:
        _ok(company.post("/api/classes", json={"name": "Round Sixteen Points"}))
    customer = _ok(company.post("/api/customers", json={"name": MIDDLE_CUSTOMER}))
    for first, second, _ in MIDDLE_PAIRS:
        for name in (first, second):
            _ok(
                company.post(
                    "/api/jobs", json={"customer_id": customer["id"], "name": name}
                )
            )
    page, handled = _open_at(browser, company, "#/bill-entry", width=1280)
    page.wait_for_selector("#bqe-form")
    settle(page, handled)
    seen, fits = {}, {}
    try:
        for _ in range(3):
            page.evaluate("() => BillQuickEntry.addLine()")
        settle(page, handled)
        jobs = [name for first, second, _ in MIDDLE_PAIRS for name in (first, second)]
        for n, job in enumerate(jobs, start=1):
            box = page.locator(
                f"#bqe-lines tr:nth-child({n}) .cbx--line-job .cbx-input"
            )
            box.click()
            page.keyboard.type(job)
            page.wait_for_function(
                "(name) => { const l = document.querySelectorAll('#cbx-listbox [role=option]');"
                " return l.length > 0 && l[0].textContent.trim() === name"
                " && l[0].getAttribute('aria-selected') === 'true'; }",
                arg=f"{MIDDLE_CUSTOMER}: {job}",
            )
            page.keyboard.press("Enter")
        page.locator("#bqe-number").click()
        for width in (1280, 1366, 1600, 1920):
            page.set_viewport_size({"width": width, "height": 800})
            settle(page, handled)
            _frames(page)
            seen[width] = page.evaluate(JOB_READS)
            fits[width] = page.evaluate(JOB_BOX)
    finally:
        page.close()

    full = [f"{MIDDLE_CUSTOMER}: {job}" for job in jobs]
    for width, reads in seen.items():
        got = (width, reads)
        assert [r["value"] for r in reads] == full, got
        assert [r["title"] for r in reads] == full, got
        if width > 1366:
            continue
        cuts = [r["cut"] or r["value"] for r in reads]
        for pair, (first, second, (one, other)) in enumerate(MIDDLE_PAIRS):
            a, b = cuts[2 * pair], cuts[2 * pair + 1]
            # the two read apart, each by (a start of) the part that differs
            assert a != b, got
            assert one[0] in a.replace(MIDDLE_CUSTOMER, ""), got
            assert other[0] in b.replace(MIDDLE_CUSTOMER, ""), got
            # and the job's own words, not the customer alone
            assert not a.startswith(f"{MIDDLE_CUSTOMER}…"), got
        # whole words at the end that tells the Maple pair apart
        assert cuts[0].endswith("12 Kitchen") and cuts[1].endswith("14 Kitchen"), got
    for width, fit in fits.items():
        got = (width, fit)
        assert fit["has_class"] == with_class, got
        # the Job box gained what the Account box gave, and the Account box
        # still reads an account's name; the row is whole
        assert fit["job"] >= 140 and fit["account_w"] >= 170, got
        assert fit["amt_right"] <= fit["view"] and not fit["scrolls"], got
    # closer to even at 1280, where the boxes are tightest: the Account box
    # was 87 to 90px wider than the Job box there
    assert fits[1280]["account_w"] - fits[1280]["job"] <= 60, fits[1280]
