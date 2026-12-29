"""Banking overview, and bank feed setup in Settings (#1322).

Two things, as decided on the issue:

1. The Bank Accounts page lists every bank and card account in a row of its
   own with its balance, when it was last reconciled and how many statement
   lines wait for review, each fact always there; a row opens the account's
   register.
2. Bank feed setup (connecting a feed, where each of its accounts imports,
   Reverse signs, the token, Mercury's webhook secret) is in Settings,
   Connections, Bank Feeds. Banking keeps what is done with a connected feed
   day to day (Sync Now, Fetch older history, Sync Mercury) and a link to
   the setup. A mapping is saved as it is chosen, so Sync never posts one.

The names Bank Accounts and Bank Rules, the full-screen register, card
charges and where a reconciliation starts are unchanged.
"""

import json
import re
import shutil
import subprocess
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.accounts import Account, AccountType
from app.models.banking import (
    BankAccount,
    BankTransaction,
    Reconciliation,
    ReconciliationStatus,
)

ROOT = Path(__file__).resolve().parents[1]
JS = ROOT / "app" / "static" / "js"
BANKING = (JS / "banking.js").read_text(encoding="utf-8")
SETTINGS = (JS / "settings.js").read_text(encoding="utf-8")
CSS = (ROOT / "app" / "static" / "css" / "style.css").read_text(encoding="utf-8")
SHELL = (ROOT / "index.html").read_text(encoding="utf-8")

# what an "Imports into" box does with a choice, the pointer and the keys
MAP_BOX = (
    'onchange="BankingPage.feedMapChosen(this)"\n'
    '                onkeydown="BankingPage.feedMapKey(event)" onpointerdown="this._keyed = false"'
    ' onblur="BankingPage.feedMapLeft(this)"'
)

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def _method(src, head):
    start = src.index(head)
    return src[start : src.index("\n    },\n", start)]


# ---- what was kept ---------------------------------------------------------


def test_the_names_and_the_register_are_as_they_were():
    assert re.search(
        r'<a href="#/banking" class="nav-link" data-page="banking">\s*'
        r"<span[^>]*>[^<]*</span> Bank Accounts</a>",
        SHELL,
    )
    assert re.search(
        r'<a href="#/bank-rules" class="nav-link" data-page="bank-rules">\s*'
        r"<span[^>]*>[^<]*</span> Bank Rules</a>",
        SHELL,
    )
    app = (JS / "app.js").read_text(encoding="utf-8")
    # the register is a page of its own, never a dialog
    assert (
        "'/banking/:id':   { page: 'banking',         label: 'Register',"
        "           render: (id, query) => BankingPage.renderRegister(id, query)"
    ) in app
    assert "'/cc-charges':    { page: 'cc-charges'," in app
    fast_rack = (JS / "fast_rack.js").read_text(encoding="utf-8")
    assert "label: 'Bank Accounts', kind: 'nav', target: '#/banking'" in fast_rack


def test_the_page_is_named_bank_accounts_wherever_the_app_names_it():
    """The page's heading, its route label (Recent, the status line, the
    document title) and the sentences that send someone to it say Bank
    Accounts, as the sidebar and Fast Rack do; the sidebar's section is
    still Banking and the address is still #/banking."""
    render = _method(BANKING, "    async render() {")
    assert "<h2>Bank Accounts</h2>" in render
    assert "<h2>Banking</h2>" not in BANKING
    assert "while Bank Accounts is open" in BANKING
    assert "while Banking is open" not in BANKING
    app = (JS / "app.js").read_text(encoding="utf-8")
    for path in ("'/banking':       ", "'/check-register': "):
        line = next(x for x in app.splitlines() if x.strip().startswith(path.strip()))
        assert "label: 'Bank Accounts'," in line, line
        assert "label: 'Banking'" not in line, line
    assert '<li class="nav-section">Banking</li>' in SHELL
    iif = (JS / "iif.js").read_text(encoding="utf-8")
    assert '<a href="#/banking">Bank Accounts</a>' in iif
    assert "Bank Accounts → the account → Reconcile" in (JS / "reports.js").read_text(
        encoding="utf-8"
    )
    assert "Add one on Bank Accounts first." in (JS / "tax.js").read_text(
        encoding="utf-8"
    )
    deposits = (ROOT / "app" / "services" / "deposit_other_lines.py").read_text(
        encoding="utf-8"
    )
    assert deposits.count("(Bank Accounts, Transfer)") == 2
    assert "(Banking, Transfer Funds)" not in deposits


# ---- the overview ----------------------------------------------------------


def test_each_overview_row_is_a_link_to_the_register_with_the_three_facts():
    page = _method(BANKING, "    async render() {")
    assert '<div class="bank-overview" id="bank-overview">' in page
    assert (
        '<a class="card card-link" href="#/banking/${a.account_id}"'
        ' data-row-key="bank:${a.account_id}"' in page
    )
    # the three facts are the row's description, with its kind and its feed
    assert (
        'aria-describedby="${id}-kind ${id}-value ${id}-reconciled ${id}-review ${id}-feed"'
        in page
    )
    for label in ("Balance", "Last reconciled", "To review"):
        assert f'<div class="bank-overview-label">{label}</div>' in page, label
    # always there: a date or Never, a count or 0
    assert "a.last_reconciled ? formatDate(a.last_reconciled) : 'Never'" in page
    assert "${Number(a.to_review) || 0}" in page
    # the old card showed them only when there was something to show
    assert "· reconciled ${" not in BANKING and "to review</span>" not in BANKING


def test_the_overview_rows_are_laid_out_by_the_list_not_by_the_link():
    """The row is a card that links; its layout is the list's, so a plain
    card with the same words in the list looks the same (the keyboard
    sweep's measure of a card link)."""
    assert ".bank-overview > .card { display: flex; flex-wrap: wrap;" in CSS
    assert ".bank-overview-account { flex: 3 1 240px; min-width: 0; }" in CSS
    assert ".bank-overview-fact { flex: 1 1 130px; min-width: 0; }" in CSS
    assert not re.search(r"\.bank-overview[^{]*\.card-link", CSS)


def test_the_overview_reads_balance_reconciled_and_review_per_account(
    client, db_session
):
    checking = Account(
        name="Operating",
        account_number="1000",
        account_type=AccountType.ASSET,
        bank_kind="bank",
    )
    card = Account(
        name="Shop Card",
        account_number="2100",
        account_type=AccountType.LIABILITY,
        bank_kind="credit_card",
    )
    db_session.add_all([checking, card])
    db_session.commit()
    feed = BankAccount(name="Operating", account_id=checking.id)
    db_session.add(feed)
    db_session.commit()
    for n in range(3):
        db_session.add(
            BankTransaction(
                bank_account_id=feed.id,
                date=date(2026, 3, 1 + n),
                amount=Decimal("-10.00"),
                payee=f"Line {n}",
                match_status="unmatched",
            )
        )
    db_session.add(
        BankTransaction(
            bank_account_id=feed.id,
            date=date(2026, 3, 9),
            amount=Decimal("-5.00"),
            payee="Left out",
            match_status="excluded",
        )
    )
    for when, status in (
        (date(2026, 1, 31), ReconciliationStatus.COMPLETED),
        (date(2026, 2, 28), ReconciliationStatus.COMPLETED),
        (date(2026, 3, 31), ReconciliationStatus.IN_PROGRESS),
    ):
        db_session.add(
            Reconciliation(
                account_id=checking.id,
                statement_date=when,
                statement_balance=Decimal("0"),
                status=status,
            )
        )
    db_session.commit()
    rows = {r["name"]: r for r in client.get("/api/banking/overview").json()}
    assert set(rows) == {"Operating", "Shop Card"}
    # the last finished reconciliation, and only the lines still waiting
    assert rows["Operating"]["last_reconciled"] == "2026-02-28"
    assert rows["Operating"]["to_review"] == 3
    assert rows["Operating"]["balance"] == 0
    # an account never reconciled, with no feed: the row still has every fact
    assert rows["Shop Card"]["last_reconciled"] is None
    assert rows["Shop Card"]["to_review"] == 0
    assert rows["Shop Card"]["feed"] is None


# ---- bank feed setup is in Settings ---------------------------------------


def test_settings_has_the_bank_feeds_section_beside_the_form():
    section = SETTINGS[SETTINGS.index("SettingsPage._bankFeedsHtml = function") :]
    section = section[: section.index("SettingsPage.loadBankFeeds = async function")]
    assert (
        '<div class="settings-section" data-group="connections" id="settings-bank-feeds"'
        ' role="group" aria-labelledby="settings-h-bank-feeds">' in section
    )
    assert '<h3 id="settings-h-bank-feeds">Bank Feeds</h3>' in section
    assert '<a href="#/banking">Bank Accounts</a>' in section
    # beside the form, in the panel: it has forms of its own and saves itself
    render = SETTINGS[SETTINGS.index("    async render() {") :]
    page = render[: render.index("// Unsaved changes.")]
    page = page[page.rindex("return `") :]
    # ahead of the form: the first section of Connections, so nothing above
    # it grows as the page loads and moves the landing away
    assert page.index("${SettingsPage._myPreferencesHtml()}") < page.index(
        "${SettingsPage._bankFeedsHtml()}"
    )
    assert page.index("${SettingsPage._bankFeedsHtml()}") < page.index("${form}")
    form = render[render.index("const form = `") : render.index("const savebar = `")]
    assert "bank-feed" not in form
    assert "SettingsPage.loadBankFeeds();" in render
    # drawn by Banking's own setup renderers
    loader = SETTINGS[SETTINGS.index("SettingsPage.loadBankFeeds = async function") :]
    loader = loader[: loader.index("\n};\n")]
    assert "BankingPage._renderFeedSection(feed, feeds, rows)" in loader
    assert "BankingPage._renderMercurySection(mercury, feeds, rows)" in loader
    # LedgerSync's is the first
    assert loader.index("_renderLedgersyncSection(") < loader.index(
        "_renderFeedSection("
    )


def test_banking_draws_no_setup_and_the_setup_draws_no_sync():
    page = _method(BANKING, "    async render() {")
    assert "_renderFeedSection" not in page and "_renderMercurySection" not in page
    assert "BankingPage._feedCards(feed, mercury, feeds, rows, ledgersync)" in page
    assert "_renderLedgersyncSection" not in page
    simplefin = _method(BANKING, "    _renderFeedSection(feed, feeds, rows = []) {")
    mercury = _method(BANKING, "    _renderMercurySection(feed, feeds, rows = []) {")
    for setup in (simplefin, mercury):
        assert "syncSimpleFIN" not in setup and "syncMercury" not in setup
        assert "showSimpleFINHistory" not in setup and "mercury-since" not in setup
    # every setup control is still an administrator's
    for control in (
        "BankingPage.refreshSimpleFIN()",
        "BankingPage.showSimpleFINUpdateToken()",
        "BankingPage.disconnectSimpleFIN()",
    ):
        assert f'data-admin onclick="{control}"' in simplefin, control
    assert 'data-admin onclick="BankingPage.disconnectMercury(this)"' in mercury
    assert '<form onsubmit="BankingPage.connectMercury(event)" data-admin>' in mercury


def test_sync_imports_through_the_saved_mapping_and_never_posts_one():
    for head in (
        "    async syncLedgersync(e) {",
        "    async syncMercury(e) {",
        "    async syncSimpleFIN() {",
        "    async fetchSimpleFINHistory(e) {",
    ):
        body = _method(BANKING, head)
        assert "/map'" not in body and "_saveFeedMap" not in body, head
        assert "_feedMapping" not in body, head
    # the mapping is saved where it is chosen
    changed = _method(BANKING, "    async feedMapChanged(el, left = false) {")
    assert "await BankingPage._saveFeedMap(source);" in changed
    assert "save(BankingPage._feedMapping(source))" in _method(
        BANKING, "    async _saveFeedMap(source) {"
    )
    assert "await BankingPage._feedsChanged();" in changed
    # a box's choice goes through the keyboard's rule (feedMapChosen: one
    # made with the arrow keys is saved once, on Enter or on leaving the box)
    cell = _method(BANKING, "    _importCell(")
    assert MAP_BOX in cell
    assert "BankingPage.feedMapChanged(el)" in _method(
        BANKING, "    feedMapChosen(el) {"
    )
    assert 'onchange="BankingPage.feedMapChanged(this)"' in _method(
        BANKING, "    _renderFeedSection(feed, feeds, rows = []) {"
    )


@pytest.mark.parametrize(
    "head",
    [
        "    async saveMercuryWebhook(e) {",
        "    async disableMercuryWebhook(button) {",
        "    async connectMercury(e) {",
        "    async disconnectMercury(button) {",
        "    async connectLedgersync(e) {",
        "    async refreshLedgersync(button) {",
        "    async disconnectLedgersync(button) {",
        "    async useOwnAccount(e) {",
        "    async connectSimpleFIN(e) {",
        "    async refreshSimpleFIN() {",
        "    async moveSimpleFIN(e) {",
        "    async updateSimpleFINToken(e) {",
        "    async disconnectSimpleFIN() {",
    ],
)
def test_a_setup_action_draws_the_setup_again_where_it_is(head):
    body = _method(BANKING, head)
    assert "BankingPage._feedsChanged()" in body, head
    assert "BankingPage.go('#/banking')" not in body, head


def test_the_messages_that_named_banking_name_the_setup():
    for key in (
        "simplefin_access_url",
        "mercury_api_token",
        "mercury_webhook_secret",
        "ledgersync_client_token",
    ):
        line = re.search(rf"{key}: '([^']+)'", SETTINGS).group(1)
        assert "Connections, Bank Feeds" in line and "on Banking" not in line, line
    service = (ROOT / "app" / "services" / "simplefin_service.py").read_text(
        encoding="utf-8"
    )
    assert '"Update token in Settings, under Connections, Bank Feeds"' in service
    assert "on the Banking page" not in service


def test_the_guides_put_the_setup_in_settings():
    docs = ROOT / "docs"
    simplefin = (docs / "setup-bank-feeds.md").read_text(encoding="utf-8")
    assert (
        "**Settings → Connections → Bank Feeds → Bank Feeds (SimpleFIN) →" in simplefin
    )
    assert "Banking → Bank Feeds" not in simplefin
    mercury = (docs / "setup-mercury.md").read_text(encoding="utf-8")
    assert "open **Settings →\n   Connections → Bank Feeds**" in mercury
    assert "Under **Banking → Bank Feed" not in mercury
    banking = (docs / "banking.md").read_text(encoding="utf-8")
    assert "**Settings → Connections → Bank Feeds**" in banking
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    section = changelog[
        changelog.index("\n### v2.33.0") : changelog.index("\n### v2.32.4")
    ]
    # wherever the paragraph sits among the release's entries
    ours = [
        p
        for p in section.strip().split("\n\n")
        if p.startswith("**Bank Accounts shows every account at a glance")
    ]
    assert len(ours) == 1
    assert "(#1322)" in ours[0]


# ---- drawn -----------------------------------------------------------------

PROBE = r"""
const fs = require('fs'), vm = require('vm');
const ctx = { console, window: {}, document: { addEventListener: () => {} },
  location: { origin: 'https://books.example.test', protocol: 'https:', hash: '#/banking' },
  setTimeout: () => 0, clearTimeout: () => {} };
vm.createContext(ctx);
const read = f => fs.readFileSync('app/static/js/' + f, 'utf8');
vm.runInContext(read('utils.js') + '\n' + read('hint.js') + '\n' + read('banking.js')
  + '\nthis.BankingPage = BankingPage;', ctx);
const B = ctx.BankingPage;
const rows = [
  { account_id: 7, account_number: '1000', name: 'Operating Checking', bank_kind: 'bank',
    feed: { bank_account_id: 3, name: 'Operating Checking' } },
  { account_id: 8, account_number: '2100', name: 'Company Card', bank_kind: 'credit_card', feed: null },
];
const feeds = [{ id: 3, name: 'Operating Checking', is_active: true, bank_kind: 'bank' }];
const off = { connected: false };
const simplefin = { connected: true, last_sync: '2026-03-01T09:30:00', reversed: [],
  accounts: [{ id: 'ACT-1', name: 'Demo Checking', org: 'Demo', balance: '1.00', currency: 'USD' },
             { id: 'ACT-2', name: 'Demo Savings', org: 'Demo', balance: '2.00', currency: 'USD', state: 'new' }],
  account_map: { 'ACT-1': 3 } };
const mercury = { connected: true, since: '2026-01-01', last_sync: null,
  accounts: [{ id: 'm1', name: 'Mercury Checking', balance: '10.00', available_balance: '10.00' }],
  account_map: {}, webhook: { path: '/api/mercury/webhook', event_types: [] } };
console.log(JSON.stringify({
  none: B._feedCards(off, off, feeds, rows),
  simplefin: B._feedCards(simplefin, off, feeds, rows),
  both: B._feedCards(simplefin, mercury, feeds, rows),
  setup: B._renderFeedSection(simplefin, feeds, rows) + B._renderMercurySection(mercury, feeds, rows),
}));
"""


@pytest.fixture(scope="module")
def drawn():
    out = subprocess.run(
        ["node", "-e", PROBE],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert out.returncode == 0, out.stderr[-4000:]
    return json.loads(out.stdout)


SETUP_LINK = re.compile(
    r'<a href="#/settings" class="btn btn-secondary" data-feed-setup-link\s+'
    r"onclick=\"try \{ sessionStorage\.setItem\('settings_focus', 'settings-h-bank-feeds'\); \}"
    r' catch \(e\) \{\}">Bank feed setup</a>'
)


@needs_node
def test_with_no_feed_banking_says_so_beside_the_link_to_the_setup(drawn):
    none = drawn["none"]
    assert "No bank feed is connected." in none
    assert len(SETUP_LINK.findall(none)) == 1
    # nothing to connect with, and nothing to sync
    for gone in ("<form", "<input", "<select", "Sync Now", "Sync Mercury", "Connect"):
        assert gone not in none.replace("is connected", "").replace(
            "Connections", ""
        ), gone


@needs_node
def test_a_connected_feed_keeps_its_day_to_day_actions_on_banking(drawn):
    simplefin = drawn["simplefin"]
    assert 'onclick="BankingPage.syncSimpleFIN()">Sync Now</button>' in simplefin
    assert (
        'onclick="BankingPage.showSimpleFINHistory()">Fetch older history…</button>'
        in simplefin
    )
    # in this computer's own time, whichever it is: the morning of March 1 in UTC
    assert re.search(r"Last sync: (Feb 28|Mar 1), 2026, \d", simplefin)
    assert len(SETUP_LINK.findall(simplefin)) == 1
    # only the connected feed has a card
    assert "Bank Feed (Mercury)" not in simplefin
    both = drawn["both"]
    assert '<form onsubmit="BankingPage.syncMercury(event)" data-write>' in both
    assert 'id="mercury-since"' in both and 'id="mercury-balances"' in both
    assert len(SETUP_LINK.findall(both)) == 2
    # the mapping is read here, as text, by every sign-in; the setup's
    # controls are not on the page
    assert '<span class="feed-imports-into">1000 - Operating Checking</span>' in both
    assert '<span class="feed-imports-into">Not imported</span>' in both
    assert "New — not mapped" in both
    for gone in (
        "<select",
        "simplefin-reverse",
        "Disconnect",
        "Update token",
        "Refresh accounts</button>\n                    <button",
        "mercury-webhook",
        "Use an account I already have",
        "Move this mapping",
    ):
        assert gone not in both, gone
    # a feed with nothing mapped says a sync has nothing to bring in
    assert both.count('class="feed-unmapped"') == 1


@needs_node
def test_the_setup_has_the_mapping_and_the_connection_and_no_sync(drawn):
    setup = drawn["setup"]
    assert (
        '<select class="simplefin-map" data-sfid="ACT-1" data-admin'
        ' aria-label="Import Demo Checking into" ' + MAP_BOX + ">" in setup
    )
    assert (
        '<select class="mercury-map" data-mercury-id="m1" data-admin'
        ' aria-label="Import Mercury Checking into" ' + MAP_BOX + ">" in setup
    )
    assert setup.count('class="simplefin-reverse" data-admin') == 2
    for kept in (
        "Refresh accounts",
        "Update token…",
        "Disconnect",
        "Move this mapping to…",
        "Balance webhooks",
        "Webhook signing secret",
    ):
        assert kept in setup, kept
    for gone in ("Sync Now", "Sync Mercury", "Fetch older history", "mercury-since"):
        assert gone not in setup, gone
    assert setup.count('<a href="#/banking">Bank Accounts</a>') == 2


# ---- in the window ---------------------------------------------------------

sync_api = pytest.importorskip("playwright.sync_api")


def _books(db_session):
    checking = Account(
        name="Operating",
        account_number="1000",
        account_type=AccountType.ASSET,
        bank_kind="bank",
    )
    savings = Account(
        name="Reserve",
        account_number="1010",
        account_type=AccountType.ASSET,
        bank_kind="bank",
    )
    db_session.add_all([checking, savings])
    db_session.commit()
    feed = BankAccount(name="Operating", account_id=checking.id)
    db_session.add(feed)
    db_session.commit()
    for n in range(2):
        db_session.add(
            BankTransaction(
                bank_account_id=feed.id,
                date=date(2026, 3, 1 + n),
                amount=Decimal("-10.00"),
                payee=f"Line {n}",
                match_status="unmatched",
            )
        )
    db_session.add(
        Reconciliation(
            account_id=checking.id,
            statement_date=date(2026, 2, 28),
            statement_balance=Decimal("0"),
            status=ReconciliationStatus.COMPLETED,
        )
    )
    db_session.commit()
    return checking, savings, feed


def test_the_overview_rows_open_registers_and_the_link_opens_the_setup(
    client, db_session
):
    from tests.test_browser_bank_feed_no_bank_account import _browse

    checking, savings, _feed = _books(db_session)

    def test(page, dialogs):
        rows = page.locator("#bank-overview a.card-link")
        rows.first.wait_for()
        assert rows.count() == 2
        first = page.locator(f'#bank-overview a[data-row-key="bank:{checking.id}"]')
        text = re.sub(r"\s+", " ", first.inner_text())
        assert "OPERATING" in text.upper()
        # (the labels are drawn in capitals)
        assert re.search(r"BALANCE \$0\.00", text.upper())
        assert "LAST RECONCILED FEB 28, 2026 TO REVIEW" in text.upper(), text
        assert re.search(r"TO REVIEW 2$", text.upper()), text
        second = page.locator(f'#bank-overview a[data-row-key="bank:{savings.id}"]')
        text = re.sub(r"\s+", " ", second.inner_text()).upper()
        assert "LAST RECONCILED NEVER" in text and text.endswith("TO REVIEW 0"), text
        # one row under another, each the list's width
        boxes = [rows.nth(i).bounding_box() for i in range(2)]
        assert boxes[1]["y"] >= boxes[0]["y"] + boxes[0]["height"]
        assert abs(boxes[0]["width"] - boxes[1]["width"]) < 1
        # the keyboard opens a row's register, and Back comes back to the row
        second.focus()
        page.keyboard.press("Enter")
        page.wait_for_function(
            "(h) => location.hash === h", arg=f"#/banking/{savings.id}"
        )
        page.get_by_role("heading", name=re.compile("Reserve")).first.wait_for()
        page.go_back()
        page.locator("#bank-overview").wait_for()
        # no feed is connected: Banking says so, with no connect form, and
        # its link opens Settings on Bank Feeds
        card = page.locator("#bank-feeds-none")
        assert "No bank feed is connected." in card.inner_text()
        assert page.locator("#simplefin-token").count() == 0
        assert page.locator("#mercury-token").count() == 0
        card.get_by_role("link", name="Bank feed setup").click()
        page.wait_for_function("() => location.hash === '#/settings'")
        page.locator("#simplefin-token").wait_for()
        assert (
            page.evaluate("() => document.activeElement.id") == "settings-h-bank-feeds"
        )
        # in view, at the top of the group
        assert page.evaluate(
            """() => { const h = document.getElementById('settings-h-bank-feeds').getBoundingClientRect(),
                c = document.getElementById('content').getBoundingClientRect();
                return h.top >= c.top && h.bottom <= c.top + 200; }"""
        )
        assert (
            page.locator(
                '#settings-groups [role="tab"][aria-selected="true"]'
            ).inner_text()
            == "Connections"
        )
        section = page.locator("#settings-bank-feeds")
        assert section.get_by_role("button", name="Connect", exact=True).is_visible()
        assert section.get_by_role("button", name="Connect Mercury").is_visible()
        # beside the form: its fields are not Save Settings' to send, and
        # typing in one leaves nothing unsaved behind
        assert page.evaluate(
            "() => !document.getElementById('settings-form')"
            ".contains(document.getElementById('settings-bank-feeds'))"
        )
        page.locator("#simplefin-token").fill("x")
        assert page.evaluate("() => SettingsPage.isDirty()") is False
        # Find a setting reaches it by either feed's name
        page.locator("#settings-find").fill("mercury")
        assert section.is_visible()
        page.locator("#settings-find").fill("")
        # and its link goes back to Bank Accounts
        section.get_by_role("link", name="Bank Accounts").first.click()
        page.wait_for_function("() => location.hash === '#/banking'")
        page.locator("#bank-overview").wait_for()

    _browse(client, test, setup=False)


def test_a_mapping_is_saved_as_it_is_chosen_and_sync_posts_none(client, db_session):
    from tests.test_browser_bank_feed_no_bank_account import (
        _browse,
        _connected,
        _feed_for,
        _map,
        _to_setup,
    )

    checking, savings, feed = _books(db_session)
    _connected(db_session, {"ACT-1": feed.id})

    def test(page, dialogs):
        # on Banking the mapping is text, with Sync Now beside it
        card = page.locator("#bank-feed-simplefin")
        card.wait_for()
        assert card.locator("select").count() == 0
        assert (
            card.locator(".feed-imports-into").first.inner_text() == "1000 - Operating"
        )
        assert card.get_by_role("button", name="Sync Now", exact=True).is_visible()
        _to_setup(page)
        setup = page.locator("#bank-feed-setup")
        assert setup.get_by_role("button", name="Sync Now").count() == 0
        box = page.get_by_role("combobox", name="Import Demo Savings into")
        box.wait_for()
        box.focus()
        box.select_option(label="1010 - Reserve")
        page.get_by_text("Mapping saved", exact=True).wait_for()
        # drawn again from what was saved, the keyboard still on the box
        page.wait_for_function(
            """() => { const a = document.activeElement;
                return a && a.matches('select.simplefin-map') && a.dataset.sfid === 'ACT-2'
                    && a.value.startsWith('acct:') && a.selectedOptions[0].text.trim() === '1010 - Reserve'; }"""
        )
        # Reverse signs, too
        tick = page.locator('.simplefin-reverse[data-sfid="ACT-1"]')
        tick.check()
        page.wait_for_function(
            """() => { const a = document.activeElement;
                return a && a.matches('.simplefin-reverse') && a.dataset.sfid === 'ACT-1' && a.checked; }"""
        )
        assert dialogs == []

    _browse(client, test, setup=False)
    from app.services.settings_service import get_setting_raw

    db_session.expire_all()
    assert _map(db_session) == {
        "ACT-1": feed.id,
        "ACT-2": _feed_for(db_session, savings.id).id,
    }
    assert json.loads(get_setting_raw(db_session, "simplefin_reversed") or "[]") == [
        "ACT-1"
    ]


def test_the_arrow_keys_pass_over_accounts_without_saving_them(client, db_session):
    """On a closed list each arrow key changes the choice. Saving each one
    made a bank feed record for every account passed over, and stopped the
    list at an account another feed imports into (its refusal put the box
    back). A choice made with the keys is saved once: as the keyboard leaves
    the box, or on Enter."""
    from tests.test_browser_bank_feed_no_bank_account import (
        _browse,
        _connected,
        _feed_for,
        _map,
    )

    checking, savings, feed = _books(db_session)
    payroll = Account(
        name="Payroll",
        account_number="1020",
        account_type=AccountType.ASSET,
        bank_kind="bank",
    )
    db_session.add(payroll)
    db_session.commit()
    _connected(db_session, {"ACT-1": feed.id})
    on_box = """(want) => { const a = document.activeElement;
        return !!a && a.matches('select.simplefin-map') && a.dataset.sfid === 'ACT-2'
            && a.selectedOptions[0].text.trim() === want; }"""

    def test(page, dialogs):
        posts = []
        page.on(
            "request",
            lambda r: (
                posts.append(r.url)
                if r.method == "POST" and r.url.endswith("/api/simplefin/map")
                else None
            ),
        )
        box = page.get_by_role("combobox", name="Import Demo Savings into")
        box.wait_for()
        assert [o.strip() for o in box.locator("option").all_inner_texts()] == [
            "— not imported —",
            "1000 - Operating",
            "1010 - Reserve",
            "1020 - Payroll",
        ]
        box.focus()
        # past Operating, which Demo Checking imports into, and past Reserve
        for _ in range(3):
            page.keyboard.press("ArrowDown")
        assert page.evaluate(on_box, "1020 - Payroll")
        assert posts == []
        assert page.get_by_text("Map each SimpleFIN account").count() == 0
        # leaving the box saves the choice, once; the keyboard stays where
        # it went, on the setup drawn again
        page.keyboard.press("Tab")
        page.get_by_text("Mapping saved", exact=True).wait_for()
        page.wait_for_function(
            """() => { const a = document.activeElement, row = a && a.closest('tr');
                return !!row && row.dataset.sfid === 'ACT-2' && a.tagName === 'BUTTON'
                    && a.textContent.trim() === 'Use an account I already have…'
                    && row.querySelector('select').selectedOptions[0].text.trim() === '1020 - Payroll'; }"""
        )
        assert len(posts) == 1
        # Enter saves a choice too, the keyboard still on the box
        box = page.get_by_role("combobox", name="Import Demo Savings into")
        box.focus()
        page.keyboard.press("ArrowUp")
        assert page.evaluate(on_box, "1010 - Reserve")
        assert len(posts) == 1
        page.evaluate("() => { document.activeElement.dataset.before = '1'; }")
        with page.expect_response(lambda r: r.url.endswith("/api/simplefin/map")):
            page.keyboard.press("Enter")
        # drawn again from what was saved
        page.wait_for_function(
            "() => !!document.activeElement && !document.activeElement.dataset.before"
            " && document.activeElement.matches('select.simplefin-map')"
        )
        assert page.evaluate(on_box, "1010 - Reserve")
        assert len(posts) == 2
        # over the account in use and back to the one saved: nothing to save
        page.keyboard.press("ArrowUp")
        assert page.evaluate(on_box, "1000 - Operating")
        page.keyboard.press("ArrowDown")
        page.keyboard.press("Tab")
        page.wait_for_function(
            "() => !document.activeElement.matches('select.simplefin-map')"
        )
        assert len(posts) == 2
        assert dialogs == []

    _browse(client, test)
    db_session.expire_all()
    assert _map(db_session) == {
        "ACT-1": feed.id,
        "ACT-2": _feed_for(db_session, savings.id).id,
    }
    # Payroll was chosen and saved on the way; Operating was only passed over
    assert db_session.query(BankAccount).count() == 3
    assert _feed_for(db_session, payroll.id)


@pytest.mark.parametrize("anchoring", ["none", "auto"])
def test_a_landing_below_bank_feeds_stays_put_when_the_section_fills(
    client, db_session, anchoring
):
    """Bank Feeds is drawn one line high and fills to several hundred pixels
    above the other Connections sections. A landing on one of them (the gear
    on Analytics, on AI Insights) was pushed down by that in an engine that
    does not anchor its scrolling (WebKit: `none` here); one that does
    (`auto`) is not moved twice."""
    from tests.test_browser_bank_feed_no_bank_account import _browse, _connected

    _checking, _savings, feed = _books(db_session)
    _connected(db_session, {"ACT-1": feed.id})
    top = """() => document.getElementById('settings-ai')
        .closest('.settings-section').getBoundingClientRect().top"""

    def test(page, dialogs):
        page.add_style_tag(content=f"* {{ overflow-anchor: {anchoring} !important; }}")
        # the fill is held until the landing is made, then made by hand
        page.evaluate(
            """() => { SettingsPage._fillBankFeeds = SettingsPage.loadBankFeeds;
                SettingsPage.loadBankFeeds = async () => {};
                sessionStorage.setItem('settings_focus', 'settings-ai');
                location.hash = '#/settings'; }"""
        )
        page.wait_for_function(
            "() => !!document.activeElement && !!document.activeElement.closest('#settings-ai')"
        )
        page.wait_for_load_state("networkidle")
        section = page.locator("#settings-bank-feeds")
        small = section.bounding_box()["height"]
        landed = page.evaluate(top)
        page.evaluate("() => SettingsPage._fillBankFeeds()")
        page.locator("#bank-feed-setup select.simplefin-map").first.wait_for()
        assert section.bounding_box()["height"] > small + 200
        # The page scrolls by whole pixels and the section grows by a part
        # of one more (750.56 here), so "put" is within a pixel. Rounded and
        # compared, the two sides fell either side of a half once another
        # section above (Stripe Invoicing) moved the landing by a fraction.
        assert abs(page.evaluate(top) - landed) < 1
        # in view (the fill of a section in view moves nothing)
        page.evaluate("() => { document.getElementById('content').scrollTop = 0; }")
        at_top = page.evaluate("() => document.getElementById('content').scrollTop")
        page.evaluate("() => SettingsPage._fillBankFeeds()")
        assert (
            page.evaluate("() => document.getElementById('content').scrollTop")
            == at_top
        )

    _browse(client, test, setup=False)
