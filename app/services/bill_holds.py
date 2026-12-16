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


def held_message(bill) -> str:
    reason = clean_reason(getattr(bill, "hold_reason", None))
    return (
        f"Bill {bill.bill_number} is on payment hold"
        + (f": {reason}" if reason else "")
        + ". Release the hold on the bill before paying it."
    )


def refuse_if_held(bill) -> None:
    """409 Conflict for a bill on payment hold, in the same words wherever
    the bill would be paid down."""
    if bill is not None and getattr(bill, "on_hold", False):
        raise HTTPException(status_code=409, detail=held_message(bill))
