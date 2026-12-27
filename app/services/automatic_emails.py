"""Automatic Emails (#1680): one place that says what SlowBooks Pro emails
customers in a run, to whom, how often, and what is paused.

Three kinds exist. Only payment reminders are started by SlowBooks Pro
itself (once a day, by the first window opened: App.checkReminders). Monthly
statements and collection letters go to every customer they apply to, but in
a run a person starts. Nothing here sends: the runs are in
app/services/collections.py and app/routes/reports/receivables.py, and both
ask app/services/email_pause.py before each email.

The lists are made by the rules the runs use (rule_for_a_run,
statement_candidates, letter_invoices), so the page and a run agree.
"""

from datetime import date, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.collections import CustomerStatement
from app.models.contacts import Customer
from app.models.email_log import EmailLog
from app.services import collections as runs
from app.services import features
from app.services.contacts import send_addresses_many
from app.services.email_pause import (
    LABELS,
    LETTERS,
    PAUSE_SETTINGS,
    REMINDERS,
    STATEMENTS,
    is_paused,
)
from app.services.settings_service import get_all_settings
from app.services.terminology import terms_for

KINDS = tuple(LABELS)

NO_EMAIL = "no email address on file"
BOX_OFF = {
    REMINDERS: "no email address of its own, and no contact's Receives box for "
    "reminders and collection letters is ticked",
    STATEMENTS: "no email address of its own, and no contact's Receives box for "
    "statements is ticked",
}
BOX_OFF[LETTERS] = BOX_OFF[REMINDERS]
STATEMENT_OFF = "Send a monthly statement is not ticked"
INACTIVE = "customer is inactive"
NOTHING_TO_REPORT = "nothing owed and no activity in the last month"
NOT_DUE_YET = "the next reminder is not due yet"
ALL_SENT = "every reminder reached so far has gone out"
HELD = (
    "the last reminder reached a copy but not the customer; check the email "
    "address, then use Remind now"
)


def _no_address(kind: str, box_off: bool) -> str:
    return BOX_OFF[kind] if box_off else NO_EMAIL


# ---- who gets each kind ----------------------------------------------------


def _reminder_customers(db: Session, settings: dict, terms) -> list[dict]:
    """The customers with an invoice that is overdue or has reached a rule,
    one row each, and what a run made now would do for them."""
    today = date.today()
    rules = [r for r in runs.list_rules(db) if r.enabled]
    in_range = []
    for inv in runs.open_invoices(db):
        days = (today - inv.due_date).days
        if days > 0 or any(runs.rule_matches(r.days_from_due, days) for r in rules):
            in_range.append((inv, days))
    ids = [inv.id for inv, _ in in_range]
    spent = runs._spent_by_invoice(db, ids)
    reached = runs._reached_by_invoice(db, ids)

    rows: dict[int, dict] = {}
    waiting: dict[int, set] = {}
    people: dict[int, list] = {}
    for inv, days in in_range:
        customer = inv.customer
        row = rows.get(customer.id)
        if row is None:
            people[customer.id] = runs._addressees(customer, settings)
            waiting[customer.id] = set()
            row = rows[customer.id] = {
                "customer_id": customer.id,
                "customer_name": customer.name,
                "invoices": 0,
                "ready_invoices": 0,
                "days_overdue": days,
            }
        row["invoices"] += 1
        row["days_overdue"] = max(row["days_overdue"], days)
        rule, ready, held = runs.rule_for_a_run(
            rules, days, spent.get(inv.id, set()), reached.get(inv.id, set())
        )
        if ready:
            row["ready_invoices"] += 1
        else:
            waiting[customer.id].add(
                HELD if held else NOT_DUE_YET if rule else ALL_SENT
            )

    mail = send_addresses_many(
        db, [p for group in people.values() for p in group], "reminder"
    )
    for cid, row in rows.items():
        addresses, blocked = [], []
        for person in people[cid]:
            to, copies, box_off = mail[person.id]
            if not person.is_active:
                why = INACTIVE
            elif not person.invoice_reminders_enabled:
                why = "reminders are turned off for this customer"
            elif not to:
                why = _no_address(REMINDERS, box_off)
            else:
                addresses += [to, *copies]
                continue
            why = terms.text(why)
            # with two named, each one's own reason; a name is never reworded
            blocked.append(f"{person.name}: {why}" if len(people[cid]) > 1 else why)
        once: dict[str, str] = {}
        for address in addresses:
            once.setdefault(address.lower(), address)
        addresses = list(once.values())
        reason = None
        if not addresses:
            reason = "; ".join(blocked)
        elif not rules:
            reason = "no reminder rule is on"
        elif not row["ready_invoices"]:
            reason = next(r for r in (HELD, NOT_DUE_YET, ALL_SENT) if r in waiting[cid])
        row.update(
            to=addresses[0] if addresses else None,
            cc=addresses[1:],
            applies=True,
            will_send=reason is None,
            reason=reason,
        )
    return sorted(rows.values(), key=lambda r: r["customer_name"].lower())


def _statement_customers(db: Session, settings: dict, terms) -> list[dict]:
    """Every active customer, and an inactive one whose box is still ticked:
    the list is where a statement is turned on as well as off."""
    customers = (
        db.query(Customer)
        .filter(Customer.is_active.is_(True) | Customer.monthly_statement.is_(True))
        .order_by(func.lower(Customer.name), Customer.id)
        .all()
    )
    due = {
        c["customer_id"]: c
        for c in runs.statement_candidates(db, date.today(), release=False)
    }
    last = dict(
        db.query(CustomerStatement.customer_id, func.max(CustomerStatement.sent_at))
        .filter(CustomerStatement.status == "sent")
        .group_by(CustomerStatement.customer_id)
        .all()
    )
    mail = send_addresses_many(db, customers, "statement")
    rows = []
    for c in customers:
        to, copies, box_off = mail[c.id]
        if not c.monthly_statement:
            reason = STATEMENT_OFF
        elif not c.is_active:
            reason = INACTIVE
        elif not to:
            reason = _no_address(STATEMENTS, box_off)
        elif c.id not in due:
            reason = NOTHING_TO_REPORT
        else:
            reason = due[c.id]["reason"]
        sent_on = runs._local_date(last.get(c.id))
        rows.append(
            {
                "customer_id": c.id,
                "customer_name": c.name,
                "to": to or None,
                "cc": copies,
                "monthly_statement": bool(c.monthly_statement),
                "last_sent": sent_on.isoformat() if sent_on else None,
                "applies": bool(c.monthly_statement and c.is_active),
                "will_send": reason is None,
                "reason": terms.text(reason) if reason else None,
            }
        )
    return rows


def _letter_customers(db: Session, settings: dict, terms) -> list[dict]:
    """The customers a 30-day letter would go to: the widest of the three.
    A letter does not ask the customer's reminders box, only for an address."""
    today = date.today()
    owed = runs.letter_invoices(db, today, min(runs.LETTER_DAYS.values()))
    ids = list(owed)
    customers = []
    for start in range(0, len(ids), 500):
        part = ids[start : start + 500]
        customers += db.query(Customer).filter(Customer.id.in_(part)).all()
    mail = send_addresses_many(db, customers, "collection")
    rows = []
    for c in sorted(customers, key=lambda c: c.name.lower()):
        to, copies, box_off = mail[c.id]
        rows.append(
            {
                "customer_id": c.id,
                "customer_name": c.name,
                "invoices": len(owed[c.id]),
                "days_overdue": max((today - i.due_date).days for i in owed[c.id]),
                "to": to or None,
                "cc": copies,
                "applies": True,
                "will_send": bool(to),
                "reason": None if to else terms.text(_no_address(LETTERS, box_off)),
            }
        )
    return rows


_CUSTOMERS = {
    REMINDERS: _reminder_customers,
    STATEMENTS: _statement_customers,
    LETTERS: _letter_customers,
}


def customers_of(db: Session, kind: str) -> list[dict]:
    settings = get_all_settings(db)
    return _CUSTOMERS[kind](db, settings, terms_for(settings))


# ---- each kind's state -----------------------------------------------------


def _off_reasons(kind: str, settings: dict, shown: bool, rules: list) -> list[str]:
    """What keeps this kind from going out besides a pause. `shown`: the
    Email Reminders area is on under Features. Collection letters are sent
    from Reports, which that switch leaves alone."""
    why = []
    if kind == REMINDERS:
        if not shown:
            why.append("Email Reminders is turned off under Features")
        if settings.get("invoice_reminders_auto") != "true":
            why.append(
                "Send reminders automatically is Off; they go out only when "
                "someone presses Send due reminders"
            )
        if not rules:
            why.append("no reminder rule is on")
    if kind == STATEMENTS and not shown:
        why.append(
            "Email Reminders is turned off under Features, which hides the "
            "Collections page they are sent from"
        )
    if not runs._smtp_ready(settings):
        why.append("no email account is set up")
    return why


def _schedule(kind: str, rules: list) -> str:
    if kind == REMINDERS:
        words = "Once a day, when SlowBooks Pro is first opened."
        if rules:
            words += (
                " Rules on: "
                + ", ".join(
                    # "3 days overdue", "on the due date"
                    label[0].lower() + label[1:]
                    for label in (runs.rule_label(r.days_from_due) for r in rules)
                )
                + "."
            )
        return words
    if kind == STATEMENTS:
        return (
            "At most once a month for each customer, when someone presses Send "
            "monthly statements on the Collections page."
        )
    return (
        "When someone presses Send Collection Letters on the A/R Aging report, "
        "for invoices 30, 60 or 90 days overdue."
    )


def _last_ran(db: Session, kind: str, settings: dict) -> str | None:
    if kind == REMINDERS:
        return settings.get(runs.LAST_RUN_KEY) or None
    if kind == STATEMENTS:
        sent = db.query(func.max(CustomerStatement.sent_at)).filter(
            CustomerStatement.status == "sent"
        )
    else:
        sent = db.query(func.max(EmailLog.sent_at)).filter(
            EmailLog.entity_type == "collection", EmailLog.status == "sent"
        )
    day = runs._local_date(sent.scalar())
    return day.isoformat() if day else None


def kind_status(db: Session, kind: str) -> dict:
    settings = get_all_settings(db)
    terms = terms_for(settings)
    shown = features.is_on(
        settings,
        features.BY_KEY["email_reminders"],
        settings.get("company_type") or "business",
    )
    rules = [r for r in runs.list_rules(db) if r.enabled]
    paused = is_paused(db, kind)
    why = _off_reasons(kind, settings, shown, rules)
    state = "off" if why else "paused" if paused else "on"
    if paused:
        why.append("paused here for the whole company")
    last_ran = _last_ran(db, kind, settings)
    next_due = None
    if kind == REMINDERS and state == "on":
        today = date.today()
        ran_today = last_ran == today.isoformat()
        next_due = (today + timedelta(days=1 if ran_today else 0)).isoformat()
    rows = [r for r in _CUSTOMERS[kind](db, settings, terms) if r["applies"]]
    ready = sum(1 for r in rows if r["will_send"])
    return {
        "kind": kind,
        "label": LABELS[kind],
        "state": state,
        "paused": paused,
        "why": terms.text("; ".join(why)) if why else None,
        "feature_on": shown,
        "by_itself": kind == REMINDERS,
        "schedule": terms.text(_schedule(kind, rules)),
        "applies_to": len(rows),
        "ready": ready,
        "left_out": len(rows) - ready,
        "last_ran": last_ran,
        "next_due": next_due,
        "setting": PAUSE_SETTINGS[kind],
    }


def overview(db: Session) -> list[dict]:
    return [kind_status(db, kind) for kind in KINDS]


# ---- the monthly statement box, many at once -------------------------------


def set_statement_box(db: Session, customer_ids, on: bool) -> int | None:
    """Set the box on these customers; how many changed, or None when an id
    is no customer's. One at a time through the session, so each change is
    in the audit log. The caller commits."""
    ids = list(dict.fromkeys(customer_ids))
    found = []
    for start in range(0, len(ids), 500):
        part = ids[start : start + 500]
        found += db.query(Customer).filter(Customer.id.in_(part)).all()
    if len(found) != len(ids):
        return None
    changed = 0
    for customer in found:
        if bool(customer.monthly_statement) != on:
            customer.monthly_statement = on
            changed += 1
    return changed
