"""The Interoperability page (QuickBooks IIF) says when an import came back with errors
(#197): both imports end through IIFPage._reportImport, the one place that
says "Import complete". The page itself is driven in a browser in
test_browser_ui.py; this needs none."""

from pathlib import Path

JS_PATH = Path(__file__).resolve().parents[1] / "app" / "static" / "js" / "iif.js"
JS = JS_PATH.read_text(encoding="utf-8")


def test_both_imports_report_through_the_one_helper():
    # the IIF import also passes what it could not take (#288); the report
    # CSV import has no such count
    assert JS.count("IIFPage._reportImport(total, (result.errors || []).length") == 2


def test_only_the_helper_says_import_complete():
    assert JS.count("App.setStatus('Interoperability — Import complete')") == 1
    helper = JS.split(
        "_reportImport(total, errors, unsupported = 0, words = null) {", 1
    )[1].split("\n    },", 1)[0]
    assert "Import complete" in helper and "if (errors > 0)" in helper


def test_the_report_csv_section_sends_statements_to_banking():
    """A bank or card statement is imported on Bank Accounts, from the
    account (#396): the Report CSV section says so, with a link named as the
    page's heading names it, in the words the page uses for its button."""
    section = JS.split("Import from Report CSV</h3>", 1)[1].split("</div>", 1)[0]
    assert '<a href="#/banking">Bank Accounts</a>' in section
    assert "<strong>Import file</strong>" in section
    banking = (JS_PATH.parent / "banking.js").read_text(encoding="utf-8")
    assert ">Import file</button>" in banking
