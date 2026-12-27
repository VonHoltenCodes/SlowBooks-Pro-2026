"""Round 13 on the holds from the paperwork (#1569).

NEW-307: a hold SlowBooks Pro placed is stored with "Placed by SlowBooks
Pro:" in front of its reason. No sentence a person reads shows that lead:
the refusal to pay the bill, the bill's Activity, Pay Bills. None ends with
two full stops, whatever the stored reason ends with. The stored value is
as it was.

P12-1: turning on "Hold bills for missing paperwork" says what it did: how
many open bills were put on hold and their total, or that none needed one.
"""

from types import SimpleNamespace

from app.services.bill_holds import held_message, hold_sentence, shown_reason
from tests.test_incoming_lien_waivers_1569 import (
    _bill,
    _holds_on,
    _ok,
    _paid_draw,
    _pay,
    _sub,
)

# ── NEW-307: one phrasing, one full stop ─────────────────────────────────


def _b(reason, placed_by=None, number="H-1"):
    return SimpleNamespace(
        bill_number=number, hold_reason=reason, hold_placed_by=placed_by
    )


def test_a_program_holds_reason_is_shown_without_its_stored_lead():
    stored = "Placed by SlowBooks Pro: No W-9 on file for Lakeview Masonry."
    assert shown_reason(stored, "program") == "No W-9 on file for Lakeview Masonry."
    assert hold_sentence(_b(stored, "program")) == (
        "SlowBooks Pro put bill H-1 on payment hold: No W-9 on file for "
        "Lakeview Masonry."
    )
    # a person's own words are theirs, even the same ones
    assert shown_reason(stored, None) == stored


def test_the_refusal_ends_each_sentence_once_whatever_the_reason_ends_with():
    for reason in ("Price dispute", "Price dispute.", "Price dispute.  "):
        msg = held_message(_b(reason))
        assert msg == (
            "Bill H-1 is on payment hold: Price dispute. "
            "Release the hold on the bill before paying it."
        ), msg
    # a reason cut at the column's length ends with its ellipsis alone
    cut = held_message(_b("Placed by SlowBooks Pro: No W-9 on file for La…", "program"))
    assert "La… Release" in cut and ".." not in cut
    assert held_message(_b(None)) == (
        "Bill H-1 is on payment hold. Release the hold on the bill before paying it."
    )


def test_paying_a_program_held_bill_is_refused_in_the_phrased_sentence(
    client, seed_accounts, seed_customer
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    # the stored reason is as it was
    assert second["hold_reason"].startswith("Placed by SlowBooks Pro: ")
    r = _pay(client, seed_accounts, v["id"], second["id"])
    assert r.status_code == 409, r.text
    detail = r.json()["detail"]
    assert detail.startswith("SlowBooks Pro put bill D-2 on payment hold: Bill D-1 ")
    assert "Placed by" not in detail and ".." not in detail
    assert detail.endswith(
        "is on file. Release the hold on the bill before paying it."
    ), detail


def test_the_bills_activity_tells_the_program_hold_without_the_lead(
    client, seed_accounts, seed_customer
):
    _holds_on(client)
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    events = _ok(client.get(f"/api/activity?type=bill&id={second['id']}&tz_offset=0"))[
        "events"
    ]
    texts = [str(e.get("text") or e.get("sentence") or e) for e in events]
    held = [t for t in texts if "Put on hold by SlowBooks Pro" in t]
    assert held, texts
    # round 14: the hold is SlowBooks Pro's own row, and names no person
    assert held[0].startswith("Put on hold by SlowBooks Pro: Bill D-1 ")
    assert "after a change by" not in held[0]
    assert ": Bill D-1 was paid on" in held[0]
    assert "Placed by" not in held[0] and ".." not in held[0]


# ── P12-1: turning it on says what it did ────────────────────────────────


def test_turning_it_on_says_how_many_bills_were_held_and_their_total(
    client, seed_accounts, seed_customer
):
    v, job, first, second = _paid_draw(client, seed_accounts, seed_customer.id)
    lone = _sub(client, "Lakeview Masonry", w9=False)
    third = _ok(_bill(client, seed_accounts, lone["id"], amount=250.5))
    r = _ok(client.put("/api/settings", json={"program_payment_holds": "true"}))
    assert r["program_holds_placed"] == 2
    assert r["program_holds_total"] == "1250.50"
    assert r["program_holds_note"] == (
        "SlowBooks Pro put 2 open bills on payment hold ($1,250.50) for missing "
        "paperwork. To pay one, open the bill and choose Release hold."
    )
    for b in (second, third):
        assert _ok(client.get(f"/api/bills/{b['id']}"))["on_hold"] is True
    # saving again with it already on holds nothing new and says nothing
    again = _ok(client.put("/api/settings", json={"program_payment_holds": "true"}))
    assert "program_holds_note" not in again


def test_turning_it_on_with_nothing_to_hold_says_so(client, seed_accounts):
    v = _sub(client)
    _ok(_bill(client, seed_accounts, v["id"]))
    r = _ok(client.put("/api/settings", json={"program_payment_holds": "true"}))
    assert r["program_holds_placed"] == 0
    assert r["program_holds_total"] == "0"
    assert r["program_holds_note"] == (
        "No open bill needed a hold for missing paperwork."
    )
    # turning it off says nothing about holds
    off = _ok(client.put("/api/settings", json={"program_payment_holds": "false"}))
    assert "program_holds_note" not in off


def test_the_settings_page_shows_the_note_with_settings_saved():
    from pathlib import Path

    src = (Path(__file__).resolve().parents[1] / "app/static/js/settings.js").read_text(
        encoding="utf-8"
    )
    assert "Settings saved. ${saved.program_holds_note}" in src
    assert (
        "Turning it on puts every open bill missing this paperwork on hold at "
        "once, and the save says how many and their total." in src
    )
