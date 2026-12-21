"""One buttons column on every list (discussion #1647, "a list fix goes to
every list"): a table whose last column holds each row's buttons heads it
"Actions" with the `actions` class (style.css: right-aligned over its
buttons, only as wide as they are, never wrapping), as listViewHtml() does
for the record lists. Read from the source, as the scanners in
test_keyboard_paths.py are.

A blank last heading is a defect a screen reader cannot read, unless the
column is a line editor's: an entry grid whose last column removes the line
(the `col-actions` pattern of the document forms, or one listed below with
why), or a report grid, which keeps the reports' own patterns.
"""

import re
from pathlib import Path

JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js"

# A last heading left blank on purpose: (file, text on that heading's line,
# what the table is). Each must still be found, so the list never goes stale.
ENTRY_OR_REPORT_GRIDS = [
    (
        "banking.js",
        '>✓</th><th scope="col"></th>',
        "the register: a ledger with its entry row",
    ),
    (
        "banking.js",
        'onchange="BankingPage.tickAll(this)"',
        "To review: each line is filled in and added",
    ),
    (
        "banking.js",
        '<th scope="col">Memo</th><th scope="col"></th>',
        "a split's lines, entered",
    ),
    (
        "billing_schedule.js",
        "Date due or expected</th><th",
        "the schedule's milestones, entered",
    ),
    (
        "employees.js",
        '<th scope="col">State</th>${heads}',
        "opening balances by state, entered",
    ),
    (
        "employees.js",
        '<th scope="col">Employer</th><th scope="col"></th>',
        "opening benefits, entered",
    ),
    ("expenses.js", '>Amount</th><th scope="col"></th>', "an expense's lines, entered"),
    (
        "field_tickets.js",
        "'<th scope=\"col\" class=\"amount\">Bill</th>' : ''}<th",
        "a ticket's lines, entered",
    ),
    ("in_kind.js", "What it is (account)</th><th", "a gift's lines, entered"),
    (
        "job_costs.js",
        'title="Billable">Bill?</th><th',
        "a job cost entry's lines, entered",
    ),
    (
        "jobs.js",
        '<th scope="col" style="width:70px"></th>',
        "the schedule of values, entered",
    ),
    ("jobs.js", '>Sell</th><th scope="col"></th>', "a change order's lines, entered"),
    ("nonprofit.js", ">Weight</th><th", "an allocation's weights, entered"),
    (
        "union_payroll.js",
        "Scales with overtime</th><th",
        "a rate sheet's added lines, entered",
    ),
    (
        "reports.js",
        '<th scope="col">Reconciled</th>',
        "Possible Duplicates, a report grid",
    ),
]

# a heading row's last cell (the first, a row header's, is another matter)
_BLANK_LAST = re.compile(r"(?<!<tr>)<th\b([^>]*)>\s*</th>(?=\s*(?:</tr>|`|'))")
_ACTIONS = re.compile(r"<th\b([^>]*)>\s*Actions\s*</th>")


def test_every_buttons_column_is_headed_actions_and_drawn_as_one():
    unclassed, blank, found = [], [], set()
    for p in sorted(JS.glob("*.js")):
        src = p.read_text(encoding="utf-8")
        for m in _ACTIONS.finditer(src):
            if not re.search(r'class="[^"]*\bactions\b', m.group(1)):
                unclassed.append(f"{p.name}: {m.group(0)}")
        for m in _BLANK_LAST.finditer(src):
            attrs = m.group(1)
            # a line editor's remove column, the order handle: named or the
            # document forms' own pattern
            if "aria-label=" in attrs or re.search(
                r'class="col-(actions|order)"', attrs
            ):
                continue
            # a heading kept in the row but not drawn (the class column with
            # Classes turned off, #1648) heads nothing a person sees
            if re.search(r"(?<![\w-])hidden(?![\w-])", attrs):
                continue
            line = src[src.rfind("\n", 0, m.start()) + 1 : src.find("\n", m.end())]
            hit = [g for g in ENTRY_OR_REPORT_GRIDS if g[0] == p.name and g[1] in line]
            if hit:
                found.add(hit[0][:2])
            else:
                blank.append(f"{p.name}: {line.strip()[:140]}")
        # a record list's columns: never a blank last heading
        for m in re.finditer(r"columns:\s*\[[^\]]*,\s*''\s*\]", src):
            blank.append(f"{p.name}: {m.group(0)[:140]}")
    assert not unclassed, f'an "Actions" heading without class="actions": {unclassed}'
    assert (
        not blank
    ), f'a buttons column under a blank heading (head it <th scope="col" class="actions">Actions</th>): {blank}'
    stale = [g for g in ENTRY_OR_REPORT_GRIDS if g[:2] not in found]
    assert not stale, f"no longer found: {stale}"
