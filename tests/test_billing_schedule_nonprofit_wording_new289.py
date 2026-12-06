"""A nonprofit's billing schedule surfaces keep their invoice words
(NEW-289, 2.33.0-rc.1 gate).

A billing schedule milestone is billed on an invoice, never a pledge, on a
nonprofit too (it prints as an Invoice), so the vocabulary swap must not
turn "ready to invoice" into "ready to pledge". The rest of each sentence
is still in the company's words: a job is a grant, a customer a donor. The
dashboard card's title and description agree, and a business is
unchanged."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from app.services.terminology import Terms, keeping_invoice_words
from tests.test_billing_schedule_1090 import DRAWINGS, _invoice, _job, _schedule

ROOT = Path(__file__).resolve().parents[1]

requires_node = pytest.mark.skipif(
    shutil.which("node") is None, reason="node is not installed"
)


def _card(client):
    widgets = client.get("/api/dashboard/widgets").json()["widgets"]
    return next(
        (w["title"], w["description"]) for w in widgets if w["id"] == "ready_to_invoice"
    )


def test_a_nonprofits_ready_to_invoice_card_title_and_description_agree(
    client, seed_accounts
):
    r = client.put("/api/settings", json={"company_type": "nonprofit"})
    assert r.status_code == 200, r.text
    assert _card(client) == (
        "Ready to Invoice",
        "Billing schedule milestones ready to invoice on every grant, with the "
        "day each became ready",
    )


def test_a_business_ready_to_invoice_card_is_unchanged(client, seed_accounts):
    assert _card(client) == (
        "Ready to Invoice",
        "Billing schedule milestones ready to invoice on every job, with the "
        "day each became ready",
    )


def test_the_invoice_words_are_kept_and_the_rest_is_reworded():
    np = Terms("nonprofit")
    said = keeping_invoice_words(
        "This invoice bills a milestone of the job's billing schedule. "
        "Invoicing it again makes no second Invoice; it is invoiced once."
    )
    assert np.worded(said) == (
        "This invoice bills a milestone of the grant's billing schedule. "
        "Invoicing it again makes no second Invoice; it is invoiced once."
    )
    assert Terms("business").worded(said) == said


@pytest.fixture
def nonprofit_books(client, seed_accounts, seed_customer):
    r = client.put("/api/settings", json={"company_type": "nonprofit"})
    assert r.status_code == 200, r.text
    return client


def test_a_nonprofits_billing_schedule_refusal_says_invoice(
    nonprofit_books, seed_customer
):
    job = _job(nonprofit_books, seed_customer.id)
    s = _schedule(nonprofit_books, job["id"])
    pending = next(m for m in s["milestones"] if m["event"] == DRAWINGS["event"])
    detail = _invoice(nonprofit_books, s, pending, status=409)["detail"]
    assert detail == (
        "Milestone 2 (25% upon drawing approval) waits on Drawing approval. "
        "Mark it complete before invoicing it."
    )
    assert "pledg" not in detail.lower()


def _page(mode):
    """The Billing schedule tab's empty state, tiles and statuses rendered
    under node with terms.js in the given mode."""
    script = """
const fs = require('fs'), vm = require('vm');
const ctx = { console, window: {}, escapeHtml: s => String(s), formatCurrency: n => '$' + n };
vm.createContext(ctx);
const src = fs.readFileSync('app/static/js/terms.js', 'utf8') + '\\n'
  + fs.readFileSync('app/static/js/billing_schedule.js', 'utf8')
  + `\\nTerms.init({ company_type: ${JSON.stringify(process.argv[1])} });
this.out = {
  empty: BillingSchedulePage.emptyHtml(),
  ready: BillingSchedulePage.say(BillingSchedulePage.STATUS.ready),
  hint: BillingSchedulePage.say('A milestone with an event is ready to invoice when you mark it complete.'),
  note: BillingSchedulePage.say(BillingSchedulePage.CHANGE_ORDERS_NOTE),
};`;
vm.runInContext(src, ctx);
console.log(JSON.stringify(ctx.out));
"""
    res = subprocess.run(
        ["node", "-e", script, mode],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


@requires_node
def test_a_nonprofits_billing_schedule_tab_keeps_its_invoice_words():
    out = _page("nonprofit")
    assert (
        "This grant has no billing schedule. A billing schedule holds a "
        "donor's purchase order and the milestones it is invoiced in, and "
        "keeps track of what has been invoiced and what is left to bill."
    ) in out["empty"]
    assert out["ready"] == "Ready to invoice"
    assert out["hint"] == (
        "A milestone with an event is ready to invoice when you mark it complete."
    )
    assert out["note"].startswith(
        "Approved change orders are billed on their own invoices."
    )
    assert not any("pledg" in v.lower() for v in out.values())


@requires_node
def test_a_business_billing_schedule_tab_is_unchanged():
    out = _page("business")
    assert (
        "This job has no billing schedule. A billing schedule holds a "
        "customer's purchase order"
    ) in out["empty"]
    assert out["ready"] == "Ready to invoice"


def test_the_billing_schedule_buttons_and_the_dashboard_card_say_invoice():
    page = (ROOT / "app/static/js/billing_schedule.js").read_text(encoding="utf-8")
    dash = (ROOT / "app/static/js/dashboard.js").read_text(encoding="utf-8")
    assert "T('Invoice')" not in page
    card = dash[dash.index("ready_to_invoice(d) {") :]
    card = card[: card.index("\n        },")]
    assert "Terms.text(" not in card
    assert "No milestone is ready to invoice." in card
