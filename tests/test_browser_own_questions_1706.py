"""The app's own questions in place of the browser's (#1706): utils.js
askConfirm, askText and sayNotice, on the page itself."""

import pytest

pytest.importorskip("playwright.sync_api")

from tests.test_browser_grid import _open_at  # noqa: E402
from tests.test_theme_contrast import (  # noqa: E402,F401  (the fixtures)
    browser_fixture,
    company_fixture,
    settle,
)

BOX = "[role='alertdialog']"
FOCUSED = "() => document.activeElement.dataset.answer || document.activeElement.id"


@pytest.fixture()
def page(browser, company):
    page, handled = _open_at(browser, company, "#/customers")
    settle(page, handled)
    native = []
    page.on("dialog", lambda d: (native.append(d.message), d.dismiss()))
    page.evaluate("""() => {
        const b = document.createElement('button');
        b.id = 'asker';
        b.textContent = 'Ask';
        b.onclick = () => window.ASK();
        document.getElementById('page-content').prepend(b);
        window.answers = [];
    }""")
    yield page
    page.close()
    assert native == []


def _asker(page, call):
    page.evaluate(
        f"() => {{ window.ASK = async () => window.answers.push(await {call}); }}"
    )


def _answers(page, n):
    page.wait_for_function("n => window.answers.length === n", arg=n)
    return page.evaluate("() => window.answers")


def test_ok_cancel_and_escape_answer_and_the_keyboard_goes_back(page):
    _asker(page, "askConfirm('Reset it?\\n\\nSecond line.')")
    page.click("#asker")
    box = page.locator(BOX)
    assert box.locator("h3").text_content() == "SlowBooks Pro"
    assert "127.0.0.1" not in box.text_content()
    # the lines of the message stay apart, as the browser's dialog had them
    assert "\n\nSecond line." in box.locator("p").inner_text()
    assert page.evaluate(FOCUSED) == "yes"
    box.get_by_role("button", name="Cancel").click()
    assert _answers(page, 1) == [False]
    assert page.evaluate(FOCUSED) == "asker"
    page.click("#asker")
    page.keyboard.press("Escape")
    assert _answers(page, 2) == [False, False]
    # asked and answered by the keyboard: Enter is OK
    page.keyboard.press("Enter")
    page.wait_for_selector(BOX)
    page.wait_for_timeout(100)
    assert page.evaluate("() => window.answers.length") == 2  # its Enter only asked
    page.keyboard.press("Enter")
    assert _answers(page, 3) == [False, False, True]
    assert page.evaluate(FOCUSED) == "asker"
    assert page.locator(BOX).count() == 0


def test_a_void_or_delete_has_a_red_ok_and_enter_is_still_ok(page):
    _asker(page, "askConfirm('Void this bill?', { danger: true })")
    page.click("#asker")
    assert page.evaluate(FOCUSED) == "yes"
    ok = page.locator(BOX).get_by_role("button", name="OK")
    assert "btn-danger" in ok.get_attribute("class")
    page.keyboard.press("Enter")
    assert _answers(page, 1) == [True]
    page.click("#asker")
    page.keyboard.press("Tab")
    assert page.evaluate(FOCUSED) == "no"
    page.keyboard.press("Enter")
    assert _answers(page, 2) == [True, False]


def test_two_named_answers_start_on_the_safe_one(page):
    _asker(
        page,
        "askChoice({ title: 'Saved?', message: 'Not yet.', yes: 'Go', no: 'Stay' })",
    )
    page.click("#asker")
    assert page.evaluate(FOCUSED) == "no"
    page.keyboard.press("Enter")
    assert _answers(page, 1) == [False]


def test_the_double_click_that_asks_does_not_answer(page):
    _asker(page, "askConfirm('Void this bill?', { danger: true })")
    # the button under the middle of the window, where OK comes up
    page.evaluate("() => { window.ASK(); }")
    at = page.locator(BOX).get_by_role("button", name="OK").bounding_box()
    page.keyboard.press("Escape")
    _answers(page, 1)
    page.evaluate(
        "([x, y]) => { document.getElementById('asker').style.cssText ="
        " `position:fixed;left:${x - 20}px;top:${y - 20}px;width:80px;height:60px;z-index:9000`; }",
        [at["x"], at["y"]],
    )
    page.mouse.dblclick(at["x"] + 8, at["y"] + 8)
    page.wait_for_timeout(200)
    assert page.locator(BOX).count() == 1
    assert page.evaluate("() => window.answers.length") == 1
    page.keyboard.press("Escape")
    assert _answers(page, 2) == [False, False]


def test_a_question_with_a_box_to_type_in(page):
    _asker(page, "askText('New class name:', 'Site')")
    page.click("#asker")
    assert page.input_value(f"{BOX} input") == "Site"
    page.keyboard.type("Yard")  # the text it starts with is selected
    page.keyboard.press("Enter")
    assert _answers(page, 1) == ["Yard"]
    # left blank is an answer; Cancel and Escape are none
    page.click("#asker")
    page.fill(f"{BOX} input", "")
    page.locator(BOX).get_by_role("button", name="OK").click()
    assert _answers(page, 2) == ["Yard", ""]
    page.click("#asker")
    page.locator(BOX).get_by_role("button", name="Cancel").click()
    page.click("#asker")
    page.keyboard.press("Escape")
    assert _answers(page, 4) == ["Yard", "", None, None]


def test_a_notice_has_one_button_and_questions_wait_their_turn(page):
    page.evaluate("""() => {
        sayNotice('Keep the key.').then(() => window.answers.push('read'));
        askConfirm('And then?').then(a => window.answers.push(a));
    }""")
    box = page.locator(BOX)
    assert box.count() == 1 and "Keep the key." in box.text_content()
    assert box.get_by_role("button").count() == 1
    page.keyboard.press("Enter")
    page.wait_for_function(
        "() => document.getElementById('choice-text')?.textContent === 'And then?'"
    )
    page.keyboard.press("Escape")
    assert _answers(page, 2) == ["read", False]


def test_the_page_behind_takes_no_key(page):
    page.evaluate("() => CustomersPage.showForm()")
    page.wait_for_selector("#modal-body form")
    page.fill("#modal-body [name=name]", "Half typed")
    page.evaluate("() => { askConfirm('Sure?').then(a => window.answers.push(a)); }")
    page.keyboard.press("Alt+KeyN")
    page.keyboard.press("Control+KeyS")
    page.keyboard.press("Alt+ArrowLeft")
    page.keyboard.press("Escape")
    assert _answers(page, 1) == [False]
    # the form is as it was, open and unsaved
    assert page.input_value("#modal-body [name=name]") == "Half typed"
    assert page.evaluate(FOCUSED) != "asker"
    assert page.evaluate("() => location.hash") == "#/customers"


def test_settings_leave_question_keeps_or_goes(page):
    page.evaluate("() => { location.hash = '#/settings'; }")
    page.wait_for_selector('[name="company_phone"]', state="attached")
    page.evaluate(
        """() => { const i = document.querySelector('[name="company_phone"]');
        i.value = '555-0142'; i.dispatchEvent(new Event('input', { bubbles: true })); }"""
    )
    assert page.evaluate("() => SettingsPage.isDirty()")
    page.click('#sidebar a[href="#/customers"]:not(.recent-screens__link)')
    page.wait_for_selector(BOX)
    page.keyboard.press("Escape")
    page.wait_for_function("() => location.hash === '#/settings'")
    assert page.input_value('[name="company_phone"]') == "555-0142"
    # the browser's own Back while the question is up joins it
    page.click('#sidebar a[href="#/customers"]:not(.recent-screens__link)')
    page.wait_for_selector(BOX)
    page.evaluate("() => history.back()")
    page.wait_for_function("() => location.hash === '#/settings'")
    page.wait_for_timeout(100)
    assert page.locator(BOX).count() == 1
    page.keyboard.press("Escape")
    assert page.input_value('[name="company_phone"]') == "555-0142"
    page.click('#sidebar a[href="#/customers"]:not(.recent-screens__link)')
    page.wait_for_selector(BOX)
    page.locator(BOX).get_by_role("button", name="OK").click()
    page.wait_for_function(
        "() => location.hash === '#/customers' && !document.getElementById('settings-form')"
    )
