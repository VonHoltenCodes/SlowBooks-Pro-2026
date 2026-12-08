"""The Bank Accounts page's two transfer buttons read apart (NEW-290).

"Transfers…" and "Transfer" sat side by side and read as the same thing.
The list is now "Transfer History…" and the new-transfer button
"New Transfer", on the register too. Each window is titled as its button
reads (NEW-291).
"""

import re
from pathlib import Path

JS = (Path(__file__).resolve().parents[1] / "app/static/js/banking.js").read_text(
    encoding="utf-8"
)


def _label(onclick):
    found = re.findall(
        r'onclick="BankingPage\.' + re.escape(onclick) + r'">([^<]*)</button>', JS
    )
    assert found, onclick
    return found


def test_history_button_label():
    assert _label("showTransfers()") == ["Transfer History…"]


def test_new_transfer_button_labels():
    assert _label("showTransferForm()") == ["New Transfer"]
    assert _label("showTransferForm(${id})") == ["New Transfer"]


def test_old_labels_are_gone():
    assert ">Transfers…</button>" not in JS
    assert ">Transfer</button>" not in JS


def test_each_window_is_titled_as_its_button_reads():
    assert "openModal('Transfer History', body)" in JS
    assert "openModal('New Transfer', `" in JS
    assert "openModal('Transfers'" not in JS
    assert "openModal('Transfer'," not in JS
