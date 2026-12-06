"""A nonprofit's billing schedule surfaces keep their invoice words
(NEW-289, 2.33.0-rc.1 gate).

A billing schedule milestone is billed on an invoice, never a pledge, on a
nonprofit too (it prints as an Invoice), so the vocabulary swap must not
turn "ready to invoice" into "ready to pledge". The rest of each sentence
is still in the company's words: a job is a grant, a customer a donor. The
dashboard card's title and description agree, and a business is
unchanged."""

import json
import re
import shutil
import subprocess
from datetime import date, timedelta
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
        "grant agreement and the milestones it is invoiced in, and "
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
    # only the row link's title is reworded ("job" -> "grant"); nothing the
    # card says of invoicing goes through the dictionary
    reworded = re.findall(r"Terms\.text\((.*?)\)\}", card)
    assert reworded == ['"Open this job\'s billing schedule"']
    assert "No milestone is ready to invoice." in card


# ── a grant's billing schedule holds its grant agreement ─────────────
#
# On a nonprofit the schedule's purchase-order words are the award's: the
# number, date and amount of the grant agreement. A milestone's typed
# description and event are shown exactly as written, and a business sees
# every word as before.

SIGN_OFF = {"description": "Customer sign-off", "percent": 25, "due_date": "2026-01-05"}


def test_the_dictionary_names_the_grant_agreement_and_its_award():
    np = Terms("nonprofit")
    assert np("PO value") == "Award amount"
    assert np("PO date") == "Award date"
    assert np.text("Percent of the PO value") == "Percent of the award amount"
    assert np.text("The PO value is more than zero.") == (
        "The award amount is more than zero."
    )
    assert np.text("Attach the customer’s purchase order here.") == (
        "Attach the grant agreement here."
    )
    assert np.text("A billing schedule holds a customer's purchase order") == (
        "A billing schedule holds a grant agreement"
    )
    for mode in ("business", "construction"):
        t = Terms(mode)
        for s in ("PO value", "PO date", "The PO value is more than zero."):
            assert t.text(s) == s and t(s) == s
    # a vendor's purchase order keeps its name
    assert np.text("Could not assign a unique PO number") == (
        "Could not assign a unique PO number"
    )


@pytest.mark.parametrize(
    "mode, words",
    [
        ("nonprofit", "The award amount is more than zero."),
        ("business", "The PO value is more than zero."),
    ],
)
def test_the_schedules_own_checks_name_the_award_on_a_nonprofit(
    client, seed_accounts, seed_customer, mode, words
):
    r = client.put("/api/settings", json={"company_type": mode})
    assert r.status_code == 200, r.text
    job = _job(client, seed_customer.id)
    r = client.post(
        "/api/billing-schedules", json={"job_id": job["id"], "total_amount": "0"}
    )
    assert r.status_code == 422 and words in r.text
    r = client.post(
        "/api/billing-schedules",
        json={"job_id": job["id"], "total_amount": "99999999999999.00"},
    )
    assert r.status_code == 422, r.text
    # the sentence the form shows is each error's message
    said = " ".join(e["message"] for e in r.json()["detail"])
    assert ("The award amount must be" in said) == (mode == "nonprofit")
    assert ("The PO value must be" in said) == (mode == "business")
    r = client.post(
        "/api/billing-schedules",
        json={
            "job_id": job["id"],
            "total_amount": "100",
            "milestones": [{"description": "Year 1 payment"}],
        },
    )
    assert r.status_code == 422, r.text
    measure = (
        "the award amount or a fixed amount"
        if mode == "nonprofit"
        else "the PO value or a fixed amount"
    )
    assert measure in " ".join(e["message"] for e in r.json()["detail"])


def _over_the_award(client, customer_id):
    """A schedule whose voided milestone would now bill past its value."""
    job = _job(client, customer_id)
    s = _schedule(client, job["id"], milestones=[SIGN_OFF], total_amount="10000.00")
    made = _invoice(client, s, s["milestones"][0])
    r = client.put(
        f"/api/billing-schedules/{s['id']}",
        json={
            "total_amount": "20000.00",
            "milestones": [
                {"id": s["milestones"][0]["id"], **SIGN_OFF},
                {
                    "description": "Balance",
                    "amount": "17500.00",
                    "due_date": "2026-01-06",
                },
            ],
        },
    )
    assert r.status_code == 200, r.text
    assert client.post(f"/api/invoices/{made['invoice_id']}/void").status_code == 200
    s = client.get(f"/api/billing-schedules/{s['id']}").json()
    rows = {m["line_no"]: m for m in s["milestones"]}
    _invoice(client, s, rows[2])
    return _invoice(client, s, rows[1], status=409)["detail"]


def test_a_nonprofits_refusal_names_the_award_amount_and_keeps_typed_words(
    nonprofit_books, seed_customer
):
    assert _over_the_award(nonprofit_books, seed_customer.id) == (
        "Invoicing Milestone 1 (Customer sign-off) for $5,000.00 would take "
        "this schedule to $22,500.00 invoiced, more than the award amount of "
        "$20,000.00. Change the milestones or the award amount first."
    )


def test_a_business_refusal_is_unchanged(client, seed_accounts, seed_customer):
    assert _over_the_award(client, seed_customer.id) == (
        "Invoicing Milestone 1 (Customer sign-off) for $5,000.00 would take "
        "this schedule to $22,500.00 invoiced, more than the PO value of "
        "$20,000.00. Change the milestones or the PO value first."
    )


def test_a_nonprofits_milestone_invoice_note_keeps_the_typed_description(
    nonprofit_books, seed_customer
):
    job = _job(nonprofit_books, seed_customer.id)
    s = _schedule(
        nonprofit_books, job["id"], milestones=[SIGN_OFF], total_amount="10000.00"
    )
    made = _invoice(nonprofit_books, s, s["milestones"][0])
    r = nonprofit_books.put(
        f"/api/invoices/{made['invoice_id']}", json={"job_id": None}
    )
    assert r.status_code == 409, r.text
    assert r.json()["detail"] == (
        "This invoice bills Milestone 1 (Customer sign-off) of the grant's "
        "billing schedule, so its lines, donor and grant stay as billed. To "
        "change them, void the invoice, change the milestone on the billing "
        "schedule and invoice it again. The dates, terms and notes can be "
        "edited here."
    )


def test_a_nonprofits_typed_event_and_description_are_shown_as_written(
    nonprofit_books, seed_customer
):
    job = _job(nonprofit_books, seed_customer.id)
    s = _schedule(
        nonprofit_books,
        job["id"],
        milestones=[
            {"description": "Final invoice", "percent": 50, "event": "Job kickoff"},
            {"description": "Customer sign-off", "percent": 50, "event": "Job report"},
        ],
    )
    rows = {m["line_no"]: m for m in s["milestones"]}
    ahead = (date.today() + timedelta(days=1)).isoformat()
    detail = _invoice(nonprofit_books, s, rows[1], status=409)["detail"]
    assert detail == (
        "Milestone 1 (Final invoice) waits on Job kickoff. Mark it complete "
        "before invoicing it."
    )
    r = nonprofit_books.post(
        f"/api/billing-schedules/{s['id']}/milestones/{rows[2]['id']}/reopen",
        json={},
    )
    assert r.status_code == 409, r.text
    assert (
        r.json()["detail"] == "Milestone 2 (Customer sign-off) is not marked complete."
    )
    r = nonprofit_books.post(
        f"/api/billing-schedules/{s['id']}/milestones/{rows[1]['id']}/complete",
        json={"completed_on": ahead},
    )
    assert r.status_code == 422, r.text
    assert r.json()["detail"].startswith(
        f"Milestone 1 (Final invoice) cannot be marked complete on {ahead}: "
    )


def test_a_business_typed_event_sentence_is_unchanged(
    client, seed_accounts, seed_customer
):
    job = _job(client, seed_customer.id)
    s = _schedule(
        client,
        job["id"],
        milestones=[
            {"description": "Final invoice", "percent": 50, "event": "Job kickoff"}
        ],
    )
    detail = _invoice(client, s, s["milestones"][0], status=409)["detail"]
    assert detail == (
        "Milestone 1 (Final invoice) waits on Job kickoff. Mark it complete "
        "before invoicing it."
    )


def _schedule_history(client, customer_id):
    job = _job(client, customer_id)
    s = _schedule(client, job["id"], milestones=[SIGN_OFF], total_amount="10000.00")
    r = client.put(
        f"/api/billing-schedules/{s['id']}",
        json={
            "po_number": "4410-B",
            "po_date": "2026-01-09",
            "total_amount": "12000.00",
        },
    )
    assert r.status_code == 200, r.text
    r = client.get(f"/api/activity?type=billing_schedule&id={s['id']}")
    assert r.status_code == 200, r.text
    events = r.json()["events"]
    return "\n".join(e["text"] + "\n" + "\n".join(e["details"]) for e in events)


def test_a_nonprofits_billing_schedule_activity_names_the_award(
    nonprofit_books, seed_customer
):
    said = _schedule_history(nonprofit_books, seed_customer.id)
    for word in ("Award number PO-4410 → 4410-B", "Award date 2026-01-02"):
        assert word in said, said
    # the typed number keeps its own "PO-", and the milestone its words
    assert "Billing Schedule PO-4410" in said
    assert "Milestone: Customer sign-off" in said
    assert "P.O. number" not in said and "PO date" not in said


def test_a_business_billing_schedule_activity_is_unchanged(
    client, seed_accounts, seed_customer
):
    said = _schedule_history(client, seed_customer.id)
    for word in ("P.O. number PO-4410 → 4410-B", "PO date 2026-01-02"):
        assert word in said, said
    assert "Award" not in said


def _tab(mode):
    """The Billing schedule tab's award words, drawn under node with
    terms.js in the given mode: tiles, header and badge, the form's labels,
    aria labels, caption and placeholders, and the form's footer."""
    script = r"""
const fs = require('fs'), vm = require('vm');
const foot = { innerHTML: '' };
const fields = { '#bs-total': { value: '100' }, '#bs-line-foot': foot };
let rows = [];
const ctx = {
  console, window: {}, escapeHtml: s => String(s ?? '').replace(/&/g, '&amp;').replace(/"/g, '&quot;'),
  formatCurrency: n => '$' + Number(n).toFixed(2), formatDate: s => s,
  $: sel => fields[sel] || null, $$: () => rows,
};
vm.createContext(ctx);
vm.runInContext(fs.readFileSync('app/static/js/terms.js', 'utf8') + '\n'
  + fs.readFileSync('app/static/js/billing_schedule.js', 'utf8')
  + '\nthis.Terms = Terms; this.Page = BillingSchedulePage;', ctx);
ctx.Terms.init({ company_type: process.argv[1] });
const P = ctx.Page;
const s = {
  id: 1, po_number: '4410', po_date: '2026-01-02', status: 'complete',
  total_amount: 100, invoiced: 0, paid: 0, unpaid: 0, ready: 0, unbilled: 100,
  unscheduled: 25, milestones: [], change_orders: [],
};
const row = (pct) => ({
  dataset: {},
  querySelector: (c) => ({ '.bs-pct': { value: String(pct) }, '.bs-amt': { value: '' },
    '.bs-line-amt': { textContent: '' } })[c],
});
const out = {
  attach: P.say('Attach the customer’s purchase order here.'),
  schedule: P.scheduleHtml(s),
  form: P.formHtml({ id: 1, milestones: [{}] }),
};
rows = [];
P.recalc(); out.left = foot.innerHTML;
rows = [row(100)];
P.recalc(); out.even = foot.innerHTML;
rows = [row(100), row(50)];
P.recalc(); out.over = foot.innerHTML;
console.log(JSON.stringify(out));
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
def test_a_nonprofits_billing_schedule_tab_names_the_award():
    out = _tab("nonprofit")
    assert out["attach"] == "Attach the grant agreement here."
    page = out["schedule"]
    assert "Billing schedule · Award 4410 · 2026-01-02" in page
    assert ">Award amount<" in page
    assert (
        'title="Award amount less the milestone amounts invoiced, before tax"' in page
    )
    assert 'title="Award amount no milestone covers yet"' in page
    assert (
        'title="Every milestone is on an invoice; $25.00 of the award amount is '
        'on no milestone"'
    ) in page
    form = out["form"]
    assert '<label for="bs-po">Award number</label>' in form
    assert '<label for="bs-po-date">Award date</label>' in form
    assert '<label for="bs-total">Award amount</label>' in form
    assert 'aria-label="Percent of the award amount"' in form
    assert (
        "Milestones: give each a percent of the award amount or a fixed amount"
    ) in form
    assert 'placeholder="Year 1 payment"' in form
    assert 'placeholder="Interim report accepted"' in form
    assert "$100.00 of the award amount is not on a milestone" in out["left"]
    assert "The milestones add up to the award amount" in out["even"]
    assert "$50.00 more than the award amount" in out["over"]
    drawn = "".join(out.values())
    assert "PO value" not in drawn and "PO number" not in drawn
    assert "pledg" not in drawn.lower()
    # the tiles that are not about the award keep their words
    for kept in (">Left to bill<", ">Invoiced<", ">Paid<", ">Unpaid<"):
        assert kept in page, kept


@requires_node
def test_a_business_billing_schedule_tab_reads_as_before():
    out = _tab("business")
    assert out["attach"] == "Attach the customer’s purchase order here."
    page = out["schedule"]
    assert "Billing schedule · PO 4410 · 2026-01-02" in page
    assert ">PO value<" in page
    assert 'title="PO value less the milestone amounts invoiced, before tax"' in page
    assert 'title="PO value no milestone covers yet"' in page
    assert (
        'title="Every milestone is on an invoice; $25.00 of the PO value is on '
        'no milestone"'
    ) in page
    form = out["form"]
    assert '<label for="bs-po">PO number</label>' in form
    assert '<label for="bs-po-date">PO date</label>' in form
    assert '<label for="bs-total">PO value</label>' in form
    assert 'aria-label="Percent of the PO value"' in form
    assert "Milestones: give each a percent of the PO value or a fixed amount" in form
    assert 'placeholder="25% upon order"' in form
    assert 'placeholder="Drawing approval"' in form
    assert "$100.00 of the PO value is not on a milestone" in out["left"]
    assert "The milestones add up to the PO value" in out["even"]
    assert "$50.00 more than the PO value" in out["over"]
    assert "Award" not in "".join(out.values())
