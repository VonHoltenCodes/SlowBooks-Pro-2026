"""Bill job costs from the screen (#1206): the invoice form offers "Add job
costs (N)" for a customer with billable costs waiting, the Job costs to bill
panel puts the ticked costs on the invoice as lines (in part, by amount,
with the markup in the rate or on a line of its own), and the save records
what was billed.

Reuses the contrast sweep's books and harness (tests/test_theme_contrast.py).
Skipped, as one module, where playwright or its Chromium is not installed.
"""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_dialog_contrast import OPEN  # noqa: E402
from tests.splash import NO_SPLASH  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    _open as _open_under_splash,
    _visit,
    browser_fixture,
    company_fixture,
    settle,
)


def _open(browser, company, *args, **kwargs):
    """The page with the start-up splash put away: while it is up it keeps
    the keyboard (#1736), so no field under it takes focus."""
    page, handled = _open_under_splash(browser, company, *args, **kwargs)
    page.evaluate(NO_SPLASH)
    return page, handled


def _ok(r):
    assert r.status_code in (200, 201), r.text
    return r.json()


@pytest.fixture
def waiting(company, seed_accounts):
    """A customer with one job and two billable costs on one bill (300.00
    and 60.00), an item to bill them on and one for markup, and a default
    markup of 10%."""
    company.put(
        "/api/settings",
        json={"warn_edit_transaction": "false", "warn_date_past": "false"},
    )
    customer = _ok(company.post("/api/customers", json={"name": "Lakeside owner"}))
    job = _ok(
        company.post(
            "/api/jobs", json={"customer_id": customer["id"], "name": "Lakeside"}
        )
    )
    vendor = _ok(company.post("/api/vendors", json={"name": "Structural consultant"}))
    account = seed_accounts["6000"].id

    def line(description, rate):
        return {
            "description": description,
            "account_id": account,
            "quantity": 1,
            "rate": rate,
            "job_id": job["id"],
            "is_billable": True,
        }

    bill = _ok(
        company.post(
            "/api/bills",
            json={
                "vendor_id": vendor["id"],
                "date": "2026-11-03",
                "bill_number": "SC-77",
                "lines": [line("Framing review", 300), line("Site visit", 60)],
            },
        )
    )
    items = [
        _ok(
            company.post(
                "/api/items", json={"name": name, "item_type": "service", "rate": 0}
            )
        )
        for name in ("Billed job costs", "Markup on costs")
    ]
    _ok(
        company.put(
            "/api/settings",
            json={
                "job_cost_item_id": str(items[0]["id"]),
                "job_cost_markup_item_id": str(items[1]["id"]),
                "job_cost_markup_pct": "10",
            },
        )
    )
    return {
        "customer": customer["id"],
        "job": job["id"],
        "bill_lines": [ln["id"] for ln in bill["lines"]],
        "item": items[0]["id"],
        "markup_item": items[1]["id"],
    }


def _form(page, handled, call):
    page.evaluate(f"async () => {{ await {call}; }}")
    page.wait_for_function(OPEN, timeout=5000)
    settle(page, handled)


def _tick(page, selector, on):
    """Tick or untick a box as a click would (the start-up splash sits over
    the page in this harness, so the dialog tests set and announce it)."""
    page.evaluate(
        """([sel, on]) => { const el = document.querySelector(sel);
            el.checked = on; el.dispatchEvent(new Event('change', { bubbles: true })); }""",
        [selector, on],
    )


BUTTON = """() => { const b = document.getElementById('inv-add-job-costs');
    return { hidden: b.hidden, text: b.textContent, expanded: b.getAttribute('aria-expanded') }; }"""

# every control of the panel and the name a screen reader says for it
NAMES = """() => [...document.querySelectorAll('#inv-job-costs input, #inv-job-costs select, #inv-job-costs button')]
    .map(el => (el.getAttribute('aria-label')
        || (el.labels && el.labels[0] && el.labels[0].textContent.trim())
        || el.textContent.trim()))"""

ROWS = """() => [...document.querySelectorAll('#inv-lines tr')].map(r => ({
    item: r.querySelector('.line-item').value,
    desc: r.querySelector('.line-desc').value,
    rate: r.querySelector('.line-rate').value,
    job: r.dataset.jobId,
    costs: JSON.parse(r.dataset.billedCosts || '[]'),
    badge: !!r.querySelector('.line-job-cost'),
}))"""


def test_costs_are_picked_onto_a_new_invoice_in_part_with_markup_in_the_rate(
    browser, company, waiting, client
):
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/invoices")
        _form(page, handled, f"InvoicesPage.showForm(null, {waiting['customer']})")
        assert page.evaluate(BUTTON) == {
            "hidden": False,
            "text": "Add job costs (2)",
            "expanded": "false",
        }
        page.evaluate("() => InvoicesPage.openJobCosts()")
        assert page.evaluate(BUTTON)["expanded"] == "true"
        # the panel takes the keyboard at its heading, and every control
        # in it has a name
        assert page.evaluate(
            "() => document.activeElement.id === 'inv-job-costs-h'"
            " && document.activeElement.textContent === 'Job costs to bill'"
        )
        names = page.evaluate(NAMES)
        assert all(names), names
        assert "Bill now for Bill SC-77 line 1" in names
        assert "Bill Bill SC-77 line 2" in names
        assert {"Markup %", "Bill on item", "Markup on its own line"} <= set(names)
        assert page.evaluate("() => document.getElementById('jc-markup').value") == "10"
        assert (
            page.evaluate("() => document.getElementById('jc-add').textContent")
            == "Add selected costs"
        )
        # more than is left is said in the panel, and nothing is added
        page.fill("#jc-costs tr:nth-child(2) .jc-now", "300.01")
        assert page.evaluate("() => InvoicesPage.addJobCosts()") is False
        assert (
            page.evaluate("() => document.getElementById('jc-problem').textContent")
            == "Bill SC-77 line 1 has $300.00 left to bill."
        )
        # 120.00 of the first cost, the second left for later
        page.fill("#jc-costs tr:nth-child(2) .jc-now", "120")
        _tick(page, "#jc-costs tr:nth-child(3) .jc-pick", False)
        assert page.evaluate("() => InvoicesPage.addJobCosts()") is True
        rows = page.evaluate(ROWS)
        assert rows == [
            {
                "item": str(waiting["item"]),
                "desc": "Structural consultant, Bill SC-77: Framing review",
                "rate": "132",
                "job": str(waiting["job"]),
                "costs": [
                    {
                        "bill_line_id": waiting["bill_lines"][0],
                        "transaction_line_id": None,
                        "amount": "120.00",
                        "markup_pct": 10,
                    }
                ],
                "badge": True,
            }
        ]
        # both costs still have something left: 180.00 and 60.00
        assert page.evaluate(BUTTON)["text"] == "Add job costs (2)"
        page.evaluate("() => document.getElementById('invoice-form').requestSubmit()")
        settle(page, handled)
        page.wait_for_function(f"() => !({OPEN})()", timeout=5000)
        costs = client.get(f"/api/jobs/{waiting['job']}/unbilled-costs").json()["costs"]
        assert [(c["billed"], c["unbilled"]) for c in costs] == [(120, 180), (0, 60)]
        invoices = client.get(f"/api/invoices?customer_id={waiting['customer']}").json()
        rows = invoices["items"] if isinstance(invoices, dict) else invoices
        assert [inv["total"] for inv in rows] == ["132.00"]
    finally:
        page.close()


def test_markup_on_its_own_line_and_an_edit_that_drops_a_cost(
    browser, company, waiting, client
):
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/invoices")
        _form(page, handled, f"InvoicesPage.showForm(null, {waiting['customer']})")
        page.evaluate("() => InvoicesPage.openJobCosts()")
        _tick(page, "#jc-own-line", True)
        assert page.evaluate(
            "() => !document.getElementById('jc-markup-item-group').hidden"
        )
        assert page.evaluate("() => InvoicesPage.addJobCosts()") is True
        rows = page.evaluate(ROWS)
        # the costs at cost, then one markup line for the job, which bills none
        assert [(r["rate"], len(r["costs"]), r["item"]) for r in rows] == [
            ("300", 1, str(waiting["item"])),
            ("60", 1, str(waiting["item"])),
            ("36", 0, str(waiting["markup_item"])),
        ]
        assert rows[2]["desc"] == "Markup 10% on job costs"
        # nothing waits now, so the button is gone
        assert page.evaluate(BUTTON)["hidden"] is True
        page.evaluate("() => document.getElementById('invoice-form').requestSubmit()")
        settle(page, handled)
        page.wait_for_function(f"() => !({OPEN})()", timeout=5000)
        assert (
            client.get(f"/api/jobs/{waiting['job']}/unbilled-costs").json()["costs"]
            == []
        )
        invoices = client.get(f"/api/invoices?customer_id={waiting['customer']}").json()
        inv = (invoices["items"] if isinstance(invoices, dict) else invoices)[0]
        assert inv["total"] == "396.00"

        # the edit shows the costs on their rows; removing a row lets its
        # cost go, and the button offers it again before the save
        _form(page, handled, f"InvoicesPage.showForm({inv['id']})")
        rows = page.evaluate(ROWS)
        assert [r["badge"] for r in rows] == [True, True, False]
        assert page.evaluate(BUTTON)["hidden"] is True
        page.evaluate(
            "() => InvoicesPage.removeLine(Number("
            "document.querySelectorAll('#inv-lines tr')[1].dataset.line))"
        )
        settle(page, handled)
        assert page.evaluate(BUTTON) == {
            "hidden": False,
            "text": "Add job costs (1)",
            "expanded": "false",
        }
        page.evaluate("() => document.getElementById('invoice-form').requestSubmit()")
        settle(page, handled)
        page.wait_for_function(f"() => !({OPEN})()", timeout=5000)
        costs = client.get(f"/api/jobs/{waiting['job']}/unbilled-costs").json()["costs"]
        assert [(c["description"], c["unbilled"]) for c in costs] == [
            ("Site visit", 60)
        ]
    finally:
        page.close()


def test_a_nonprofit_adds_selected_costs_too(browser, company, waiting):
    """The panel's add button reads "Add selected costs" in every company
    type; it never takes the company's word for an invoice. The panel's
    heading and the form's button still do."""
    _ok(company.put("/api/settings", json={"company_type": "nonprofit"}))
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/invoices")
        _form(page, handled, f"InvoicesPage.showForm(null, {waiting['customer']})")
        assert page.evaluate("() => Terms.isNonprofit()") is True
        words = page.evaluate("() => [Terms.text('Add job costs (2)')]")
        assert words != ["Add job costs (2)"], words
        # the heading in the company's word and sentence capitals
        words.append("Grant costs to bill")
        assert page.evaluate(BUTTON)["text"] == words[0]
        page.evaluate("() => InvoicesPage.openJobCosts()")
        got = page.evaluate("""() => ({
            add: document.getElementById('jc-add').textContent,
            heading: document.getElementById('inv-job-costs-h').textContent,
        })""")
        assert got == {"add": "Add selected costs", "heading": words[1]}
    finally:
        page.close()


TAX = """() => [...document.querySelectorAll('#inv-lines tr')]
    .map(r => r.querySelector('.line-taxable').checked)"""


def test_a_cost_lines_tax_box_follows_its_item(browser, company, waiting, client):
    """The item for billed job costs is not taxable, the markup item is: the
    lines Add selected costs makes are ticked as picking each item by hand would
    tick them, not by the company's "new lines are taxable" default."""
    _ok(company.put(f"/api/items/{waiting['item']}", json={"is_taxable": False}))
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/invoices")
        _form(page, handled, f"InvoicesPage.showForm(null, {waiting['customer']})")
        # a new line is taxable here unless its item says otherwise
        assert page.evaluate("() => TaxDefault.checked(undefined)") == "checked"
        page.evaluate("() => InvoicesPage.openJobCosts()")
        _tick(page, "#jc-own-line", True)
        assert page.evaluate("() => InvoicesPage.addJobCosts()") is True
        assert page.evaluate(TAX) == [False, False, True]
        page.evaluate("() => document.getElementById('invoice-form').requestSubmit()")
        settle(page, handled)
        page.wait_for_function(f"() => !({OPEN})()", timeout=5000)
        invoices = client.get(f"/api/invoices?customer_id={waiting['customer']}").json()
        inv = (invoices["items"] if isinstance(invoices, dict) else invoices)[0]
        saved = client.get(f"/api/invoices/{inv['id']}").json()["lines"]
        assert [ln["is_taxable"] for ln in saved] == [False, False, True]
    finally:
        page.close()


def test_the_job_page_offers_bill_job_costs_and_opens_the_invoice_ready(
    browser, company, waiting
):
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, f"#/jobs/{waiting['job']}")
        button = page.locator("#page-content button:has-text('Bill job costs (2)')")
        button.wait_for(state="attached", timeout=5000)
        assert button.count() == 1
        # what the button does: a new invoice for the job, the panel open
        _form(
            page,
            handled,
            f"InvoicesPage.showForm(null, {waiting['customer']}, "
            f"{{ jobId: {waiting['job']}, openJobCosts: true }})",
        )
        page.wait_for_function(
            "() => !document.getElementById('inv-job-costs').hidden", timeout=5000
        )
        got = page.evaluate("""() => ({
            customer: document.getElementById('inv-customer-select').value,
            job: document.querySelector('#invoice-form [name=job_id]').value,
            costs: document.querySelectorAll('#jc-costs tr[data-cost]').length,
            focus: document.activeElement.id,
        })""")
        assert got == {
            "customer": str(waiting["customer"]),
            "job": str(waiting["job"]),
            "costs": 2,
            "focus": "inv-job-costs-h",
        }
    finally:
        page.close()


# ── cost categories ────────────────────────────────────────────────────────

CATEGORY_ROWS = """() => [...document.querySelectorAll('#inv-lines tr')].map(r => ({
    rate: r.querySelector('.line-rate').value,
    category: (r.querySelector('.line-cost-category') || {}).textContent || null,
    markup: r.dataset.categoryMarkup === '1',
    costs: JSON.parse(r.dataset.billedCosts || '[]').length,
}))"""

# the groups of the panel that show, with what each starts with
GROUPS = """() => [...document.querySelectorAll('#jc-costs tbody[data-category]')]
    .filter(b => !b.hidden).map(b => ({
        name: b.querySelector('.jc-category-head span').textContent,
        markup: b.querySelector('.jc-group-markup').value,
        own: b.querySelector('.jc-group-own-line').checked,
        costs: b.querySelectorAll('tr[data-cost]').length,
    }))"""


def _category(company, name, **fields):
    return _ok(company.post("/api/cost-categories", json={"name": name, **fields}))


def test_with_no_category_in_use_no_form_asks_for_one(browser, company, waiting):
    _category(company, "Permits", is_active=False)
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/invoices")
        _form(page, handled, f"InvoicesPage.showForm(null, {waiting['customer']})")
        page.evaluate("() => InvoicesPage.openJobCosts()")
        assert page.evaluate(
            "() => [document.querySelectorAll('.jc-category, .jc-group-markup').length,"
            " document.querySelectorAll('#inv-job-costs thead th').length]"
        ) == [0, 9]
        assert page.evaluate("() => InvoicesPage.addJobCosts()") is True
        assert page.evaluate("""() => InvoicesPage.rowCategory(
                document.querySelector('#inv-lines tr'))""") == {}
        for call in ("ItemsPage.showForm()", "App.showAccountForm()"):
            _form(page, handled, call)
            assert not page.evaluate(
                "() => !!document.querySelector('[name=cost_category_id]')"
            )
    finally:
        page.close()


def test_costs_are_picked_by_category_each_with_its_markup(
    browser, company, waiting, client, seed_accounts
):
    outside = _category(company, "Outside consultants", markup_pct=10)
    trips = _category(company, "Trips", markup_pct=5, markup_own_line=False)
    _ok(
        company.put(
            f"/api/accounts/{seed_accounts['6000'].id}",
            json={"cost_category_id": outside["id"]},
        )
    )
    _ok(
        company.put(
            f"/api/items/{waiting['markup_item']}",
            json={"cost_category_id": trips["id"]},
        )
    )
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/invoices")
        _form(page, handled, f"InvoicesPage.showForm(null, {waiting['customer']})")
        page.evaluate("() => InvoicesPage.openJobCosts()")
        # both costs start in their account's category
        assert page.evaluate(GROUPS) == [
            {"name": "Outside consultants", "markup": "10", "own": True, "costs": 2}
        ]
        names = page.evaluate(NAMES)
        assert all(names), names
        assert "Markup % for Outside consultants" in names
        assert "Category for Bill SC-77 line 2" in names
        # the second goes with the trips, 50.00 of it, by the keyboard
        second = f"tr[data-cost='b{waiting['bill_lines'][1]}']"
        page.fill(f"{second} .jc-now", "50")
        page.select_option(f"{second} .jc-category", str(trips["id"]))
        assert page.evaluate(f"""() => document.activeElement
                === document.querySelector("{second} .jc-category")""")
        assert page.evaluate(GROUPS) == [
            {"name": "Outside consultants", "markup": "10", "own": True, "costs": 1},
            {"name": "Trips", "markup": "5", "own": False, "costs": 1},
        ]
        assert page.input_value(f"{second} .jc-now") == "50"
        assert page.evaluate(
            "() => !document.getElementById('jc-markup-item-group').hidden"
        )
        assert page.evaluate("() => InvoicesPage.addJobCosts()") is True
        # and a trip typed by hand, on an item of that category
        page.evaluate("() => InvoicesPage.addLine()")
        page.evaluate(f"""() => {{
            const row = document.querySelector('#inv-lines tr:last-child');
            row.querySelector('.line-item').value = '{waiting['markup_item']}';
            InvoicesPage.itemSelected(Number(row.dataset.line));
            row.querySelector('.line-desc').value = 'Mileage';
            row.querySelector('.line-rate').value = '20';
        }}""")
        want = [
            ("300", "Outside consultants", False, 1),
            ("30", "Outside consultants", True, 0),
            ("52.5", "Trips", False, 1),
            ("20", "Trips", False, 0),
        ]

        def rows():
            return [
                (r["rate"], r["category"], r["markup"], r["costs"])
                for r in page.evaluate(CATEGORY_ROWS)
            ]

        assert rows() == want
        # an item of no category takes a typed line out of it again
        page.evaluate(f"""() => {{
            const row = document.querySelector('#inv-lines tr:last-child');
            const select = row.querySelector('.line-item');
            const pick = (id) => {{ select.value = id; InvoicesPage.itemSelected(Number(row.dataset.line)); }};
            pick('{waiting['item']}');
            window._none = row.dataset.costCategoryId === undefined
                && !row.querySelector('.line-cost-category');
            pick('{waiting['markup_item']}');
            row.querySelector('.line-rate').value = '20';
        }}""")
        assert page.evaluate("() => window._none") is True
        page.evaluate("() => document.getElementById('invoice-form').requestSubmit()")
        settle(page, handled)
        page.wait_for_function(f"() => !({OPEN})()", timeout=5000)
        invoices = client.get(f"/api/invoices?customer_id={waiting['customer']}").json()
        inv = (invoices["items"] if isinstance(invoices, dict) else invoices)[0]
        assert inv["total"] == "402.50"
        saved = client.get(f"/api/invoices/{inv['id']}").json()["lines"]
        got = [(ln["cost_category_name"], ln["is_category_markup"]) for ln in saved]
        assert got == [(name, markup) for _r, name, markup, _c in want]

        # opened again and saved, each line is where it was
        _form(page, handled, f"InvoicesPage.showForm({inv['id']})")
        assert [r[1:] for r in rows()] == [r[1:] for r in want]
        page.evaluate("() => document.getElementById('invoice-form').requestSubmit()")
        settle(page, handled)
        page.wait_for_function(f"() => !({OPEN})()", timeout=5000)
        again = client.get(f"/api/invoices/{inv['id']}").json()["lines"]
        assert [
            (ln["cost_category_name"], ln["is_category_markup"]) for ln in again
        ] == got
    finally:
        page.close()


def test_the_categories_are_kept_under_settings(browser, company, waiting, client):
    _category(company, "Outside consultants", is_active=False)
    page, handled = _open(browser, company)
    try:
        _visit(page, handled, "#/settings")
        page.wait_for_selector("#cost-category-list table", state="attached")
        text = "() => document.getElementById('cost-category-list').textContent"
        assert "Outside consultants (inactive)" in page.evaluate(text)
        page.evaluate(
            "() => document.querySelector('#cost-category-list button[aria-label=\"Make Outside consultants active\"]').click()"
        )
        page.wait_for_function(f"() => !({text})().includes('(inactive)')")
        assert page.evaluate("() => CostCategories.on()") is True

        _form(page, handled, "SettingsPage.editCostCategory()")
        hidden = "() => document.getElementById('cat-income-group').hidden"
        assert page.evaluate(hidden) is True
        page.fill("#cat-name", "Permits")
        page.fill("#cat-markup", "12.5")
        page.select_option("#cat-posting", "income_account")
        assert page.evaluate(hidden) is False
        # the account is asked for, and the dialog stays with what was typed
        submit = "() => document.getElementById('cost-category-editor').requestSubmit()"
        page.evaluate(submit)
        page.wait_for_function(
            "() => document.body.textContent.includes('Choose the income account')"
        )
        assert page.input_value("#cat-name") == "Permits"
        income = [
            a
            for a in client.get("/api/accounts").json()
            if a["account_type"] == "income"
        ][0]
        page.evaluate(
            f"() => {{ document.getElementById('cat-income').value = '{income['id']}'; }}"
        )
        page.evaluate(submit)
        page.wait_for_function(f"() => !({OPEN})()", timeout=5000)
        page.wait_for_function(f"() => ({text})().includes('Permits')")
        row = client.get("/api/cost-categories").json()[-1]
        assert (row["name"], float(row["markup_pct"]), row["income_account_id"]) == (
            "Permits",
            12.5,
            income["id"],
        )
        assert "12.5%, on its own line" in page.evaluate(text)

        # both forms ask for a category now, and save it
        _form(page, handled, f"ItemsPage.showForm({waiting['item']})")
        page.select_option("#item-cost-category", str(row["id"]))
        page.evaluate("() => document.getElementById('item-form').requestSubmit()")
        page.wait_for_function(f"() => !({OPEN})()", timeout=5000)
        item = client.get(f"/api/items/{waiting['item']}").json()
        assert item["cost_category_id"] == row["id"]
        _form(page, handled, "App.showAccountForm()")
        page.fill("[name=name]", "Permit costs")
        page.select_option("#account-cost-category", str(row["id"]))
        page.evaluate(
            "() => document.querySelector('.modal form, #modal form, form[onsubmit*=saveAccount]').requestSubmit()"
        )
        page.wait_for_function(f"() => !({OPEN})()", timeout=5000)
        account = [
            a for a in client.get("/api/accounts").json() if a["name"] == "Permit costs"
        ][0]
        assert account["cost_category_id"] == row["id"]
    finally:
        page.close()


@pytest.mark.parametrize("size, theme", [("100", "dark"), ("150", "light")])
def test_the_grouped_panel_fits_a_small_window(
    browser, company, waiting, seed_accounts, size, theme
):
    """In a 900 x 600 window, at Text size 150% too, the panel stays inside
    the form: a table wider than it scrolls within it, to its last field."""
    from tests.test_browser_text_size import _open as _sized

    _category(company, "Outside consultants", markup_pct=10)
    page, handled = _sized(
        browser, company, "#/invoices", size, width=900, height=600, theme=theme
    )
    try:
        _form(page, handled, f"InvoicesPage.showForm(null, {waiting['customer']})")
        page.evaluate("() => InvoicesPage.openJobCosts()")
        got = page.evaluate("""() => {
            const panel = document.getElementById('inv-job-costs');
            const field = document.querySelector('#jc-costs .jc-now');
            field.focus();
            const f = field.getBoundingClientRect(), p = panel.getBoundingClientRect();
            return { over: panel.scrollWidth - panel.clientWidth,
                     inside: f.left >= p.left && f.right <= p.right + 1 }; }""")
        assert got == {"over": 0, "inside": True}
    finally:
        page.close()
