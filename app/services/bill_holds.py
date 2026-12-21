# ============================================================================
# Payment holds on bills (#1555): a bill on hold is settled by no means
# until the hold is released. Pay Bills (and every path through it: a bank
# feed match, a replaced payment, the AI assistant), an early-payment
# discount and an applied vendor credit each refuse it with one sentence.
# ============================================================================

from __future__ import annotations

from fastapi import HTTPException

REASON_MAX = 500


def clean_reason(reason) -> str | None:
    """The reason as kept: trimmed, at most the column's length, None when
    nothing is left."""
    return (str(reason or "").strip()[:REASON_MAX]) or None


# A hold SlowBooks Pro placed from the paperwork (#1569) is stored with this
# in front of its reason (app/services/program_holds.py). The sentences a
# person reads say who placed it in their own words, so it is never shown.
PROGRAM_PREFIX = "Placed by SlowBooks Pro:"
_ENDS = (".", "!", "?", "\u2026")


def shown_reason(reason, placed_by=None) -> str | None:
    """A hold's reason as a person reads it (NEW-307): trimmed, without the
    stored "Placed by SlowBooks Pro:" of a hold the program placed. Ends as
    it was typed; a sentence it goes into ends with `ended`."""
    text = clean_reason(reason)
    if text and placed_by == "program" and text.startswith(PROGRAM_PREFIX):
        text = text[len(PROGRAM_PREFIX) :].strip()
    return text or None


def ended(text: str) -> str:
    """`text` with one closing full stop, never two."""
    text = text.rstrip()
    return text if text.endswith(_ENDS) else text + "."


def hold_sentence(bill) -> str:
    """One sentence saying a bill is on payment hold and why, in the same
    words wherever a hold is told: the refusal to pay it, the AI assistant's
    answer. The bill's own page says it the same way (bills.js)."""
    placed_by = getattr(bill, "hold_placed_by", None)
    reason = shown_reason(getattr(bill, "hold_reason", None), placed_by)
    if placed_by == "program":
        head = f"SlowBooks Pro put bill {bill.bill_number} on payment hold"
    else:
        head = f"Bill {bill.bill_number} is on payment hold"
    return ended(head + (f": {reason}" if reason else ""))


def held_message(bill) -> str:
    return hold_sentence(bill) + " Release the hold on the bill before paying it."


def refuse_if_held(bill) -> None:
    """409 Conflict for a bill on payment hold, in the same words wherever
    the bill would be paid down."""
    if bill is not None and getattr(bill, "on_hold", False):
        raise HTTPException(status_code=409, detail=held_message(bill))


# A draft bill (#1586) posts nothing to the ledger and is no part of what is
# owed, so it is settled by no means either: not paid, not credited. Pay
# Bills, Apply Credit and the bank feed never offer one (they list open
# bills only); a request that names one anyway is refused in one sentence.
def draft_message(bill) -> str:
    return (
        f"Bill {bill.bill_number} is a draft: it is not posted, so it cannot "
        "be paid or credited yet."
    )


def refuse_if_draft(bill) -> None:
    """409 Conflict for a draft bill, in the same words wherever the bill
    would be paid down."""
    from app.models.bills import BillStatus

    if bill is not None and getattr(bill, "status", None) == BillStatus.DRAFT:
        raise HTTPException(status_code=409, detail=draft_message(bill))
