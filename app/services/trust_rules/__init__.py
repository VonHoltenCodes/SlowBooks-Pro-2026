"""Each state's rules for a brokerage's trust account (#1696).

A state is one module here, built from the state's own published rule and
nothing else: its due dates and warnings, the records it requires in print,
and what it asks a broker to keep. Each behavior names the subsection it is
from. To add a state, write its module and list it in ``RULES``.

Everything a rule says here is a date or a sentence. Nothing in it refuses an
entry or decides a question the rule leaves to the broker.

The state is the one chosen on the Trust Accounts page, else the company's
own (Settings, Company Information). A state with no module has no due dates
and no records of its own, and the page says so; the ledgers, the
reconciliation and the reports are the same in every state.
"""

from __future__ import annotations

from datetime import date
from typing import Iterable, Optional

from sqlalchemy.orm import Session

from app.models.brokerage import BrokerageDeal, TrustAccount, TrustEntry
from app.services.business_days import Calendar
from app.services.settings_service import get_setting_raw, set_setting
from app.services.state_tax import list_states
from app.services.trust_rules import illinois
from app.services.trust_rules.base import OPEN, Context, Item, StateRule

RULES: dict[str, StateRule] = {rule.code: rule for rule in (illinois.RULE,)}

STATE_KEY = "brokerage_trust_state"
CLOSED_KEY = "brokerage_bank_closed_days"


def states() -> dict[str, str]:
    """{"IL": "Illinois", ...}"""
    return {s["code"]: s["name"] for s in list_states()}


def state_code(text: Optional[str]) -> Optional[str]:
    """The two-letter code of a state typed as a code or a name."""
    said = " ".join((text or "").replace(".", "").split()).casefold()
    for code, name in states().items():
        if said in (code.casefold(), name.casefold()):
            return code
    return None


def closed_days(db: Session) -> list[date]:
    text = get_setting_raw(db, CLOSED_KEY) or ""
    return [date.fromisoformat(d) for d in text.split(",") if d]


def save(db: Session, state: Optional[str], closed: Iterable[date]) -> None:
    """Keep the state chosen (None: the company's own) and the days the bank
    was closed. The caller commits."""
    set_setting(db, STATE_KEY, state or "")
    set_setting(db, CLOSED_KEY, ",".join(d.isoformat() for d in sorted(set(closed))))


def current_state(db: Session) -> tuple[Optional[str], Optional[str]]:
    """(the state whose rules apply, the one chosen for it here)."""
    chosen = state_code(get_setting_raw(db, STATE_KEY))
    return chosen or state_code(get_setting_raw(db, "company_state")), chosen


def rule_for(db: Session) -> Optional[StateRule]:
    return RULES.get(current_state(db)[0] or "")


def context(db: Session) -> Context:
    return Context(date.today(), Calendar.of(closed_days(db)))


def not_added(db: Session) -> str:
    """The sentence a company reads when its state has no rules here."""
    code = current_state(db)[0]
    works = "The ledgers, the reconciliation and the reports all work."
    if code is None:
        return (
            "Choose the state whose trust account rules apply to you to see "
            f"whether its due dates and record layouts are here. {works}"
        )
    return (
        f"{states()[code]}'s trust account due dates and record layouts are not "
        f"added yet. {works}"
    )


def deal_view(db: Session, deal: BrokerageDeal) -> dict:
    """What the state's rule adds to a deal's page: nothing, in a state with
    none here."""
    rule = rule_for(db)
    if rule is None:
        return {"rule": None, "items": [], "pay_notes": []}
    ctx = context(db)
    return {
        "rule": rule.heading,
        "items": [i.as_dict() for i in rule.deal_items(deal, ctx)],
        "pay_notes": rule.pay_notes(deal, ctx),
    }


def _row(item: Item, what: str, link: str) -> dict:
    return {**item.as_dict(), "what": what, "link": link}


def still_open(db: Session) -> list[dict]:
    """Everything still to do on every deal and trust account, the earliest
    due date first and what has none after."""
    rule = rule_for(db)
    if rule is None:
        return []
    ctx = context(db)
    rows = []
    with_money = db.query(TrustEntry.deal_id).filter(TrustEntry.voided.is_(False))
    for deal in db.query(BrokerageDeal).filter(BrokerageDeal.id.in_(with_money)):
        rows += [
            _row(i, deal.property_address, f"#/brokerage/deals/{deal.id}")
            for i in rule.deal_items(deal, ctx)
            if i.kind in OPEN
        ]
    for account in db.query(TrustAccount):
        rows += [
            _row(i, account.account.name, f"#/brokerage/trust/{account.id}")
            for i in rule.account_items(db, account, ctx)
            if i.kind in OPEN
        ]
    return sorted(rows, key=lambda r: (r["due"] or "9999", r["what"]))
