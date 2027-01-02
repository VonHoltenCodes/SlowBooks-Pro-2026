"""The desktop's company picker (#1705), in a real browser: each company's
Open is a button named for it, one tab stop, and the row looks and clicks as
before; a new company is made as the type chosen."""

import json

import pytest

pytest.importorskip("playwright.sync_api")

import desktop_launcher as dl  # noqa: E402
from tests.test_browser_ui import browser, new_page  # noqa: E402,F401

COMPANIES = [
    {"name": "Lantern Hill Pottery", "file": "lantern-hill-pottery.db"},
    {"name": "Lantern Hill Pottery (2)", "file": "lantern-hill-pottery-2.db"},
    {"name": 'Juniper "Row" & Co.', "file": "juniper.db"},
    {"name": "Gone Books", "file": "gone.db", "missing": True},
]

BRIDGE = """() => {
    window.calls = [];
    window.answer = { success: false, error: 'Could not open company.' };
    const kept = (name, value) => (...args) => {
        window.calls.push([name, ...args]); return Promise.resolve(value()); };
    window.pywebview = { api: {
        list_companies: () => Promise.resolve({ companies: %s, last_opened: null, auto_open: false }),
        open_company: kept('open', () => window.answer),
        create_company: kept('create', () => ({ success: false, error: 'Not now.' })),
        startup_status: () => Promise.resolve({}),
        text_size: () => Promise.resolve({ size: 100 }),
        closing: () => Promise.resolve({}),
    } };
    window.dispatchEvent(new Event('pywebviewready'));
}""" % json.dumps(COMPANIES)


@pytest.fixture
def picker(browser):  # noqa: F811
    page = new_page(browser, viewport={"width": 900, "height": 900})
    page.set_content(dl.PICKER_HTML)
    page.evaluate(BRIDGE)
    page.wait_for_selector(".company")
    yield page
    page.close()


def _settled(page):
    page.wait_for_function(
        "() => document.getElementById('status').className === 'error'"
    )
    return page.evaluate("() => window.calls.splice(0)")


def test_each_companys_open_is_a_button_named_for_it(picker):
    for c in COMPANIES[:3]:
        name = f"Open {c['name']}"
        assert picker.get_by_role("button", name=name, exact=True).count() == 1
    assert picker.get_by_role("button", name="Open Gone Books").count() == 0


def test_the_keyboard_opens_a_company_from_one_tab_stop(picker):
    stops = []
    for _ in range(5):
        picker.keyboard.press("Tab")
        stops.append(
            picker.evaluate(
                "() => document.activeElement.getAttribute('aria-label')"
                " || document.activeElement.textContent || document.activeElement.id"
            )
        )
    assert stops == [
        "Open Lantern Hill Pottery",
        "Open Lantern Hill Pottery (2)",
        'Open Juniper "Row" & Co.',
        "Remove from list",
        "newname",
    ]
    for key, c in (("Enter", COMPANIES[0]), ("Space", COMPANIES[1])):
        button = picker.get_by_role("button", name=f"Open {c['name']}", exact=True)
        button.focus()
        picker.keyboard.press(key)
        # once, not once for the button and again for the row
        assert _settled(picker) == [["open", c["file"]]]
        assert button.evaluate("b => b === document.activeElement")


def test_a_company_being_opened_is_not_opened_again_from_the_keyboard(picker):
    picker.evaluate("() => { window.answer = new Promise(() => {}); }")
    picker.get_by_role("button", name="Open Lantern Hill Pottery", exact=True).focus()
    picker.keyboard.press("Enter")
    picker.keyboard.press("Enter")
    picker.keyboard.press("Tab")
    picker.keyboard.press("Enter")
    assert picker.evaluate("() => window.calls") == [["open", COMPANIES[0]["file"]]]


def test_the_row_looks_and_clicks_as_it_did(picker):
    for spot in (".name", ".open"):
        picker.click(f'.company[data-file="{COMPANIES[1]["file"]}"] {spot}')
        assert _settled(picker) == [["open", COMPANIES[1]["file"]]]
    # the plain words it was, drawn in a row beside the button's
    looks = picker.evaluate("""() => {
        const row = document.querySelector('.company');
        const now = row.querySelector('.open');
        const was = document.createElement('div');
        was.className = 'open'; was.innerHTML = 'Open &rsaquo;';
        const look = el => { const s = getComputedStyle(el), r = el.getBoundingClientRect();
            return [s.color, s.fontFamily, s.fontSize, s.fontWeight, s.backgroundColor,
                    s.borderTopWidth, s.padding, s.cursor, r.width, r.height, r.left, r.top,
                    row.getBoundingClientRect().height]; };
        const a = look(now);
        now.replaceWith(was);
        return [a, look(was)];
    }""")
    assert looks[0] == looks[1]


def test_a_new_company_is_made_as_the_type_chosen(picker):
    picker.fill("#newname", "Lantern Hill Arts")
    assert picker.get_by_label("Company Type").input_value() == "business"
    picker.get_by_label("Company Type").select_option("nonprofit")
    picker.click("#createbtn")
    assert _settled(picker) == [["create", "Lantern Hill Arts", "nonprofit"]]


def test_a_company_made_is_on_the_list_though_it_cannot_be_opened(
    browser,  # noqa: F811
):
    """A new company whose first open fails (another copy holds the port,
    say) is on the list with the reason under it. The list used to go on
    reading "No companies yet" while the name was refused as taken (N1-2,
    the 2.33.3 gate)."""
    page = new_page(browser, viewport={"width": 900, "height": 900})
    try:
        page.set_content(dl.PICKER_HTML)
        page.evaluate("""() => {
            window.calls = [];
            const listed = [];
            window.pywebview = { api: {
                list_companies: () => Promise.resolve({ companies: listed.slice(), last_opened: null, auto_open: false }),
                create_company: (name, type) => { window.calls.push(['create', name, type]);
                    listed.push({ name, file: 'cedar-bend.db' });
                    return Promise.resolve({ success: true, name, file: 'cedar-bend.db' }); },
                open_company: (file) => { window.calls.push(['open', file]);
                    return Promise.resolve({ success: false, error: 'SlowBooks Pro is already running.' }); },
                startup_status: () => Promise.resolve({}),
                text_size: () => Promise.resolve({ size: 100 }),
                closing: () => Promise.resolve({}),
            } };
            window.dispatchEvent(new Event('pywebviewready'));
        }""")
        page.wait_for_selector("#list .empty")
        page.fill("#newname", "Cedar Bend Bakery")
        page.click("#createbtn")
        page.wait_for_function(
            "() => document.getElementById('status').className === 'error'"
        )
        assert page.inner_text("#status") == "SlowBooks Pro is already running."
        assert page.evaluate("() => window.calls") == [
            ["create", "Cedar Bend Bakery", "business"],
            ["open", "cedar-bend.db"],
        ]
        # listed, and its Open works again now the attempt is over
        button = page.get_by_role("button", name="Open Cedar Bend Bakery", exact=True)
        assert button.count() == 1
        assert page.locator("#list .empty").count() == 0
        assert page.is_enabled("#createbtn")
        button.click()
        page.wait_for_function("() => window.calls.length === 3")
        assert page.evaluate("() => window.calls[2]") == ["open", "cedar-bend.db"]
    finally:
        page.close()


def test_a_brand_new_users_first_company_is_opened_once(browser):  # noqa: F811
    """The window's first start with no company, as it really is: the list
    is allowed to open the last company by itself, and the company just made
    becomes the last one. The list drawn after the create used to open it
    too, beside the create's own open: two opens at once, each migrating in
    the one process, and the picker showed the one word 'script' with the
    company not opened (2.35.0-rc.1 gate)."""
    page = new_page(browser, viewport={"width": 900, "height": 900})
    try:
        page.set_content(dl.PICKER_HTML)
        page.evaluate("""() => {
            window.calls = [];
            const listed = [];
            window.pywebview = { api: {
                list_companies: () => Promise.resolve({ companies: listed.slice(),
                    last_opened: listed.length ? listed[0].file : null, auto_open: true }),
                create_company: (name, type) => { window.calls.push(['create', name, type]);
                    listed.push({ name, file: 'larkspur.db' });
                    return Promise.resolve({ success: true, name, file: 'larkspur.db' }); },
                // an open takes a while: long enough for a second one to start
                open_company: (file) => { window.calls.push(['open', file]);
                    return new Promise(done => setTimeout(() => done(
                        { success: false, error: 'Stopped here by the test.' }), 400)); },
                startup_status: () => Promise.resolve({}),
                text_size: () => Promise.resolve({ size: 100 }),
                closing: () => Promise.resolve({}),
            } };
            window.dispatchEvent(new Event('pywebviewready'));
        }""")
        page.wait_for_selector("#list .empty")
        page.fill("#newname", "Larkspur Tea Room")
        page.click("#createbtn")
        page.wait_for_function(
            "() => document.getElementById('status').className === 'error'"
        )
        assert page.inner_text("#status") == "Stopped here by the test."
        # a moment more, in which a second open would have been asked for
        page.wait_for_timeout(600)
        assert page.evaluate("() => window.calls") == [
            ["create", "Larkspur Tea Room", "business"],
            ["open", "larkspur.db"],
        ]
    finally:
        page.close()


def test_a_second_open_while_one_is_under_way_does_nothing(picker):
    picker.evaluate("""() => {
        window.pywebview.api.open_company = (file) => { window.calls.push(['open', file]);
            return new Promise(done => setTimeout(() => done(window.answer), 300)); };
    }""")
    picker.evaluate(
        "() => { openCompany('juniper.db', 'Juniper'); openCompany('juniper.db', 'Juniper'); }"
    )
    assert _settled(picker) == [["open", "juniper.db"]]


def test_the_unlock_form_names_the_copy_as_it_is_listed(picker):
    picker.evaluate("() => { window.answer = { locked: true, admins: [] }; }")
    picker.click(f'.company[data-file="{COMPANIES[1]["file"]}"]')
    picker.wait_for_selector("#unlock-title")
    assert picker.inner_text("#unlock-title") == "Unlock Lantern Hill Pottery (2)"
