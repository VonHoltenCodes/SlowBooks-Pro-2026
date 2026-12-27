"""Sidebar simplification (#1319): the sidebar as index.html ships it.

Employees and Payroll sit under Payroll & HR; Items & Services, Fixed Assets
and Opening Balances under Accounting; Migrate Data and the two interop
pages under System; the Manage and Interop sections are gone; Recurring
Invoices has no entry of its own (its page is reached from Memorized
Transactions and keeps its address). The marks that decide who is offered
an entry (data-write, data-nonprofit) moved with it.

The same in a window, with the roles, is
tests/test_browser_sidebar_simplification_1319.py; the routes, the Fast Rack
and a hidden retired section are tests/js/sidebar_simplification_1319.test.cjs.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INDEX = ROOT / "index.html"
JS = ROOT / "app" / "static" / "js"

SECTIONS = {
    "Customers & Sales": [
        "customers",
        "jobs",
        "invoices",
        "quick-entry",
        "sales-receipts",
        "in-kind-gifts",
        "estimates",
        "payments",
        "collections",
        "memorized",
        "credit-memos",
        "batch-payments",
    ],
    "Vendors & Payables": [
        "vendors",
        "purchase-orders",
        "bills",
        "bill-entry",
        "vendor-credits",
        "job-costs",
        "expenses",
    ],
    "Brokerage": [
        "brokerage-deals",
        "brokerage-agents",
        "brokerage-plans",
        "brokerage-trust",
    ],
    "Property Management": ["leases", "rent-roll"],
    "Payroll & HR": [
        "employees",
        "payroll",
        "hr-onboarding",
        "hr-time-entries",
        "hr-pto",
        "hr-benefits",
        "hr-deductions",
        "hr-tax-forms",
        "reseller-permits",
    ],
    "Banking": ["banking", "bank-rules", "deposits", "cc-charges"],
    "Accounting": [
        "accounts",
        "items",
        "journal",
        "classes",
        "releases",
        "functional-allocations",
        "fixed-assets",
        "opening-balances",
        "budgets",
        "reports",
        "analytics",
        "tax",
        "sales-tax",  # its own page since #1830
    ],
    "System": ["settings", "audit", "companies", "migrate", "iif", "csv"],
}


def _sidebar():
    """[(section, [(page, address, the <li>'s attributes, its words)])]"""
    html = INDEX.read_text(encoding="utf-8")
    nav = html[html.index('<ul class="nav-links">') : html.index("sidebar-footer")]
    out = []
    for m in re.finditer(
        r'<li class="nav-section">([^<]+)</li>'
        r'|<li([^>]*)><a href="(#/[^"]*)" class="nav-link[^"]*" data-page="([^"]+)">'
        r"\s*<span[^>]*>[^<]*</span>([^<]*)</a></li>",
        nav,
    ):
        if m.group(1):
            out.append((m.group(1).replace("&amp;", "&"), []))
        elif out:
            words = m.group(5).strip().replace("&amp;", "&")
            out[-1][1].append((m.group(4), m.group(3), m.group(2), words))
    return out


def test_the_sections_and_the_pages_under_each():
    sidebar = _sidebar()
    assert [name for name, _ in sidebar] == list(SECTIONS)
    for name, links in sidebar:
        have = [page for page, *_ in links]
        want = SECTIONS[name]
        # in the decided order; an entry added since sits among them
        assert [p for p in have if p in want] == want, name


def test_no_entry_was_lost_and_recurring_invoices_has_none():
    links = [link for _, entries in _sidebar() for link in entries]
    pages = [page for page, *_ in links]
    assert len(pages) == len(set(pages))
    assert set(p for want in SECTIONS.values() for p in want) <= set(pages)
    assert "recurring" not in pages
    assert "#/recurring" not in [address for _, address, *_ in links]
    words = {page: said for page, _, _, said in links}
    # our own names, as they were
    assert words["items"] == "Items & Services"
    assert words["memorized"] == "Memorized Transactions"
    assert words["collections"] == "Collections"
    assert words["iif"] == "Interoperability"
    assert words["csv"] == "CSV Import/Export"
    assert words["tax"] == "Tax Reports"
    assert words["audit"] == "Audit Log"
    assert words["companies"] == "Companies"
    for page in ("invoices", "quick-entry", "payments", "batch-payments"):
        assert page in pages, page


def test_each_moved_entry_keeps_its_address_and_its_marks():
    links = {
        page: (address, attrs)
        for _, entries in _sidebar()
        for page, address, attrs, _ in entries
    }
    for page, address in {
        "employees": "#/employees",
        "payroll": "#/payroll",
        "items": "#/items",
        "fixed-assets": "#/fixed-assets",
        "opening-balances": "#/opening-balances",
        "migrate": "#/migrate",
        "iif": "#/iif",
        "csv": "#/csv",
    }.items():
        assert links[page][0] == address, page
    # the pages that only enter things: not offered to a read-only sign-in
    only_enter = {page for page, (_, attrs) in links.items() if "data-write" in attrs}
    assert only_enter == {
        "quick-entry",
        "batch-payments",
        "bill-entry",
        "opening-balances",
        "migrate",
    }
    nonprofit = {
        page for page, (_, attrs) in links.items() if "data-nonprofit" in attrs
    }
    assert nonprofit == {"in-kind-gifts", "releases", "functional-allocations"}
    real_estate = {
        page for page, (_, attrs) in links.items() if "data-real-estate" in attrs
    }
    assert real_estate == set(SECTIONS["Brokerage"] + SECTIONS["Property Management"])


def test_the_pages_say_where_the_other_is():
    recurring = (JS / "recurring.js").read_text(encoding="utf-8")
    assert '<a href="#/memorized">Memorized Transactions</a>' in recurring
    memorized = (JS / "memorized.js").read_text(encoding="utf-8")
    assert 'id="mem-recurring-link" href="#/recurring"' in memorized
    # in the company's words: Recurring Pledges for a nonprofit
    assert "${T('Recurring Invoices')}</a>" in memorized


def test_the_docs_say_so():
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    section = changelog[
        changelog.index("\n### v2.33.0") : changelog.index("\n### v2.32.4")
    ]
    assert "#1319" in section
    features = (ROOT / "docs" / "features.md").read_text(encoding="utf-8")
    assert "#1319" in features
    assert "59 sidebar nav links" in features
