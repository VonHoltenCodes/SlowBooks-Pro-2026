"""Receive Payments: a Save & New button (#1006).

Record Payment's form gets Save & New beside Record Payment: the payment is
recorded as Record Payment records it, then a blank form opens with the date
kept. Ctrl+Enter pressed it until #1316; since then the key presses Save
Payment, as on every other form, and Save & New has no key. A read-only
sign-in has it hidden (data-write), and an edit (void and replace) has none. The behaviour
runs under node in tests/js/payment_save_and_new_1006.test.cjs."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
JS = (ROOT / "app/static/js/payments.js").read_text()


def _form_html():
    start = JS.index("openModal('Record Payment'")
    return JS[start : JS.index("</form>`", start)]


def _actions():
    html = _form_html()
    return html[html.index('<div class="form-actions">') :]


def test_save_and_new_sits_after_record_payment():
    actions = _actions()
    assert "Save &amp; New</button>" in actions
    # Save Payment (#1316; it read Record Payment) stays the first submit:
    # Ctrl+S and Replace's "Void and Replace" relabel both go to it
    assert actions.index(">Save Payment</button>") < actions.index(
        "Save &amp; New</button>"
    )


def test_save_and_new_is_a_write_control_with_no_shortcut():
    tag = re.search(r"<button[^>]*data-save-new[^>]*>", _actions(), re.S).group(0)
    assert 'type="submit"' in tag
    assert "btn btn-primary" in tag
    assert "data-write" in tag
    # #1316: Ctrl+Enter is Save Payment's (utils.js SaveKeys, which labels
    # the main button when the dialog opens), not Save & New's
    assert "aria-keyshortcuts" not in tag
    assert "Ctrl+Enter" not in tag


def test_the_form_has_no_key_handler_of_its_own():
    # the one document handler (utils.js SaveKeys) takes Ctrl+Enter here
    assert "onkeydown" not in _form_html()
    assert "    _keys(e) {" not in JS


def test_save_reads_the_button_pressed_and_reopens_with_the_date():
    save = JS[
        JS.index("    async save(e) {") : JS.index("    async _newAfterSave(date) {")
    ]
    assert "e.submitter" in save and "data-save-new" in save
    assert "Replace.replacing(form)" in save
    assert "if (andNew) await PaymentsPage._newAfterSave(data.date);" in save
    assert "else App.refresh();" in save
    after = JS[JS.index("    async _newAfterSave(date) {") :]
    after = after[: after.index("\n    },")]
    assert "PaymentsPage.showForm()" in after
    assert "box.value = date" in after


def test_an_edit_has_no_save_and_new():
    replace = JS[JS.index("    async replace(id) {") : JS.index("    _giveBack: null,")]
    assert "Replace.mark(form, 'payment', id);" in replace
    assert "[data-save-new]')?.remove()" in replace


def test_the_node_suite_is_there():
    assert (ROOT / "tests/js/payment_save_and_new_1006.test.cjs").exists()
