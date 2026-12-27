"""Allocate a Cost from the screen, round 13 (NEW-306 and its points).

A read-only sign-in can open Allocate a Cost from Job Costs, choose the
amount and the way, and see what each job would get: the preview is a read
(#1567), and only the post is refused. The dialog offers that sign-in no way
to post, says so in one sentence, and the read-only sweep's judgment finds
no write in it. At a 1280-wide window the preview's Job column stays in view
while its ways scroll sideways, and the chosen way is in view as drawn.

Reuses the contrast sweep's books and harness (tests/test_theme_contrast.py)
and the read-only sweep's sign-in and judgment (tests/test_readonly_browser.py).
Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_readonly_browser import (  # noqa: E402
    OPEN,
    _reader,
    _signed_in,
    _sweep,
)
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _theme,
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


@pytest.fixture
def two_jobs(company):
    """Two jobs with long names (so the Job column wraps) and November
    costs of 3,000.00 and 1,000.00."""
    company.put(
        "/api/settings",
        json={"warn_edit_transaction": "false", "warn_date_past": "false"},
    )
    _ok(company.post("/api/cost-types/setup-offsets"))
    customer = _ok(
        company.post("/api/customers", json={"name": "Hollow Creek Builders"})
    )
    jobs = []
    for name, amount in (
        ("Riverside Commons Phase Two Renovation", 3000),
        ("Lakeshore Library Annex Addition", 1000),
    ):
        job = _ok(
            company.post(
                "/api/jobs", json={"customer_id": customer["id"], "name": name}
            )
        )
        _ok(
            company.post(
                "/api/job-costs",
                json={
                    "date": "2026-11-10",
                    "job_id": job["id"],
                    "memo": "labor",
                    "lines": [{"cost_type": "labor", "quantity": 1, "rate": amount}],
                },
            )
        )
        jobs.append(job)
    return jobs


def _set(page, selector, value):
    """Set a box as typing would (the start-up splash sits over the page in
    this harness, so the dialog tests set and announce it)."""
    page.evaluate(
        """([sel, v]) => { const el = document.querySelector(sel);
            el.value = v;
            el.dispatchEvent(new Event('input', { bubbles: true }));
            el.dispatchEvent(new Event('change', { bubbles: true })); }""",
        [selector, value],
    )


def _open_preview(page, handled, method):
    """From Job Costs: Allocate a Cost, $1,000 for November, the way, and
    Preview (the form's own submit, as Enter or the button sends it)."""
    _visit(page, handled, "#/job-costs")
    button = page.evaluate(
        """() => { const b = [...document.querySelectorAll('#page-content button')]
                .find(x => x.textContent.trim() === 'Allocate a Cost');
            if (!b || !b.getClientRects().length) return null;
            b.click(); return true; }"""
    )
    assert button, "Job Costs offers no Allocate a Cost"
    page.wait_for_function(OPEN, timeout=5000)
    page.wait_for_selector("#modal-body form [name='amount']")
    settle(page, handled)
    _set(page, "#modal-body [name='amount']", "1000")
    _set(page, "#modal-body [name='method']", method)
    _set(page, "#modal-body [name='start_date']", "2026-11-01")
    _set(page, "#modal-body [name='end_date']", "2026-11-30")
    page.evaluate("() => document.querySelector('#modal-body form').requestSubmit()")
    page.wait_for_selector("#alloc-preview table")
    settle(page, handled)


def test_a_read_only_sign_in_previews_an_allocation_and_is_offered_no_post(
    browser, company, books, two_jobs, db_session
):
    reader = _reader(company, db_session)
    page, handled = _signed_in(browser, reader, "readonly")
    try:
        _open_preview(page, handled, "equal")
        got = page.evaluate("""() => {
                const body = document.getElementById('modal-body');
                const shown = el => !!el && el.getClientRects().length > 0;
                return {
                    text: body.innerText,
                    buttons: [...body.querySelectorAll('button')].filter(shown)
                        .map(b => b.textContent.trim()).filter(Boolean),
                    saves: !!body.querySelector('form[onsubmit*="saveAllocate"]'),
                    fields: [...body.querySelectorAll('form [name]')].map(f => f.name),
                    chosen: [...body.querySelectorAll('#alloc-preview thead th')]
                        .map(th => th.textContent.trim()),
                    status: document.getElementById('alloc-preview-status').textContent,
                };
            }""")
        assert got["saves"] is False
        assert "Allocate" not in got["buttons"]
        assert "Preview" in got["buttons"]
        assert got["text"].count("can preview an allocation but not post it") == 1
        assert "A read-only sign-in can preview an allocation but not post it." in (
            got["text"]
        )
        for name in ("date", "memo", "debit_account_id", "credit_account_id"):
            assert name not in got["fields"]
        assert got["chosen"][:2] == ["Job", "Equally (chosen)"]
        table = page.inner_text("#alloc-preview table")
        assert "$1,000.00" in table
        for job in two_jobs:
            assert job["name"] in table
        assert got["status"] == "Check what each job gets."
        # the read-only sweep's own judgment: nothing in the dialog is a
        # write but the Amount box, and that only by its class. The sweep
        # takes a field whose id or class a save's source names as sent by
        # it, by text; every amount box is class "money" (the app's amount
        # box, which tests/test_amount_boxes_1442.py requires), and ".money"
        # is in saves that have nothing to do with this one (ctx.moneyIn on
        # Banking, the Employees opening's own boxes). The box's only id is the one the app gives every field for its label,
        # and the form it is in only previews (above).
        writes = [(c["key"], c["why"]) for c in _sweep(page, "#modal") if c["why"]]
        assert writes == [('input[number] "amount"', "a field a save sends")]
        amount = page.evaluate(
            """() => { const a = document.querySelector('#modal-body [name="amount"]');
                return { classes: [...a.classList],
                         form: a.form.getAttribute('onsubmit') }; }"""
        )
        assert amount == {
            "classes": ["money"],
            "form": "JobCostsPage.previewSubmit(event)",
        }
    finally:
        page.close()


SCROLLED = """() => {
    const box = document.querySelector('#alloc-preview .table-container');
    const cells = [...box.querySelectorAll('table tr > :first-child')];
    const chosen = box.querySelector('thead th.alloc-chosen');
    const r = box.getBoundingClientRect();
    const out = { wide: box.scrollWidth > box.clientWidth };
    const chosenRect = chosen.getBoundingClientRect();
    out.chosenInView = chosenRect.left >= r.left - 1 && chosenRect.right <= r.right + 1;
    box.scrollLeft = box.scrollWidth;
    out.scrolled = box.scrollLeft > 0;
    out.jobInView = cells.every(c => {
        const cr = c.getBoundingClientRect();
        return cr.left >= r.left - 1 && cr.right <= r.right + 1;
    });
    // the held cell has a ground, so the scrolled columns do not show through
    out.grounds = cells.map(c => {
        const cs = getComputedStyle(c);
        return cs.backgroundImage !== 'none' ? 'an image' : cs.backgroundColor;
    });
    // a cell under it, now behind the held column, reads the job's name, not a figure
    const first = cells[1].getBoundingClientRect();
    // (the harness's start-up splash lies over everything: the first
    // element of the table's own under that point is the one drawn on top)
    const top = document.elementsFromPoint(first.left + 4, first.top + first.height / 2)
        .find(el => box.contains(el));
    out.onTop = !!top && cells[1].contains(top);
    return out;
}"""


@pytest.mark.parametrize("theme", ["light", "dark"])
def test_at_1280_wide_the_job_column_stays_in_view_and_the_chosen_way_is_shown(
    browser, company, books, two_jobs, db_session, theme
):
    reader = _reader(company, db_session)
    page, handled = _signed_in(browser, reader, "readonly")
    try:
        page.set_viewport_size({"width": 1280, "height": 800})
        _theme(page, theme)
        # the last way, Weights below: drawn first, not off to the right
        _open_preview(page, handled, "percent")
        got = page.evaluate(SCROLLED)
        assert got["wide"], "the table fits: the test is not looking"
        assert got["chosenInView"]
        assert got["scrolled"]
        assert got["jobInView"]
        assert got["onTop"]
        transparent = ("rgba(0, 0, 0, 0)", "transparent")
        assert not [g for g in got["grounds"] if g in transparent], got["grounds"]
    finally:
        page.close()
