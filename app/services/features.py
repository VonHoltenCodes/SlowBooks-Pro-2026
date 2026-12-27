"""The company's optional areas (#1320): Settings → Company → Features.

Each area a company may not use has one switch, a company setting
"feature_<key>" that is "true" (the default, so an upgraded or new company
looks as it always did) or "false". An area added later that a company
would not expect to see is off until turned on (Union Payroll, Employee
Timesheets, Property Management). Off hides the area from the window: its
sidebar entries, pages, Fast Rack buttons, form fields and report cards
(app.js App.FEATURES holds that side, and the words for what each hides).
Nothing is deleted, no posting changes, the REST API answers as before (the
AI connection and the integrations keep working), and turning it back on
shows everything again.

An area that already holds records says so before it is hidden (the note
below, shown under its switch and returned by the save); one whose records
would go on affecting the books unseen cannot be turned off while they are
there (Foreign currencies; Email Reminders while the app sends them
itself; Classes while a class is in use or a rule or template would go on
filing new entries under one). A construction company keeps the areas its
contractor features are built on, and a nonprofit keeps Classes: its funds
are its classes.

Areas the issues asked for that are not here, and why, are in
docs/features.md: Job Costing is a field on nearly every form, and Sales
Tax posts from a rate that a hidden field would still apply.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from sqlalchemy.orm import Session


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    # the company types that keep it on, each with why (_kept below; none:
    # every company may turn it off)
    kept: tuple[tuple[str, str], ...] = ()
    # off until a company turns it on (an area few companies use)
    on_by_default: bool = True
    # the one company type the area is for (#1696): no other type is offered
    # the switch, and the area is off there whatever is stored
    only_for: Optional[str] = None

    @property
    def setting(self) -> str:
        return f"feature_{self.key}"

    def offered(self, company_type: str) -> bool:
        return self.only_for is None or self.only_for == company_type

    def kept_why(self, company_type: str) -> Optional[str]:
        """Why a company of this type keeps the area on (None: it may turn
        it off)."""
        return dict(self.kept).get(company_type)

    @property
    def construction_why(self) -> Optional[str]:
        return self.kept_why("construction")


def _kept(company_type: str, why: str) -> tuple[tuple[str, str], ...]:
    return ((company_type, why),)


FEATURES: tuple[Feature, ...] = (
    Feature(
        "estimates",
        "Estimates",
        _kept(
            "construction",
            "contracts and schedules of values are built from accepted estimates",
        ),
    ),
    Feature(
        "purchase_orders",
        "Purchase Orders",
        _kept(
            "construction",
            "subcontracts and the commitment reports are purchase orders",
        ),
    ),
    Feature(
        "payroll",
        "Payroll & HR",
        _kept("construction", "field tickets and job cost labor draw on its employees"),
    ),
    Feature("budgets", "Budgets"),
    Feature("fixed_assets", "Fixed Assets"),
    Feature("reseller_permits", "Reseller Permits"),
    Feature("foreign_currency", "Foreign currencies"),
    Feature("union_payroll", "Union Payroll", on_by_default=False),
    Feature("portal_timesheets", "Employee Timesheets", on_by_default=False),
    # #1696: a real estate company's deals, agents and commissions
    Feature("brokerage", "Brokerage", on_by_default=False, only_for="real_estate"),
    # #1631: a landlord's or a property manager's leases and rent roll
    Feature(
        "property_management",
        "Property Management",
        on_by_default=False,
        only_for="real_estate",
    ),
    Feature("online_payments", "Online Payments"),
    Feature("email_reminders", "Email Reminders"),
    # #1648: a nonprofit's funds are its classes
    Feature(
        "classes",
        "Classes",
        _kept(
            "nonprofit",
            "every gift, grant and expense is kept by class, and a class's "
            "restriction decides the net assets it counts in",
        ),
    ),
)

BY_KEY = {f.key: f for f in FEATURES}
BY_SETTING = {f.setting: f for f in FEATURES}
DEFAULTS = {f.setting: "true" if f.on_by_default else "false" for f in FEATURES}


def _n(count: int, one: str, many: str) -> str:
    return f"{count:,} {one if count == 1 else many}"


def _listed(names: list[str]) -> str:
    """ "2026", "2026 and 2027", "2025, 2026 and 2027"."""
    if len(names) < 2:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


# ---- what each area holds -------------------------------------------------
# Each returns the sentence to say when the area is turned off with records
# in it (None when it holds none).


def _estimates_note(db: Session) -> Optional[str]:
    from app.models.estimates import Estimate

    count = db.query(Estimate).count()
    if not count:
        return None
    shows = "shows" if count == 1 else "show"
    return (
        f"{_n(count, 'estimate stays', 'estimates stay')} as entered and "
        f"{shows} again when Estimates is turned back on. Estimates never post, "
        "so the books do not change."
    )


def _purchase_orders_note(db: Session) -> Optional[str]:
    from app.models.purchase_orders import POStatus, PurchaseOrder

    count = db.query(PurchaseOrder).count()
    if not count:
        return None
    still_open = (
        db.query(PurchaseOrder)
        .filter(
            PurchaseOrder.status.in_([POStatus.DRAFT, POStatus.SENT, POStatus.PARTIAL])
        )
        .count()
    )
    held = f" ({still_open:,} still open)" if still_open else ""
    stays, shows = ("stays", "shows") if count == 1 else ("stay", "show")
    return (
        f"{_n(count, 'purchase order', 'purchase orders')}{held} {stays} as "
        f"entered and {shows} again when Purchase Orders is turned back on. "
        "Purchase orders never post, and a bill made from one keeps its link."
    )


def _payroll_note(db: Session) -> Optional[str]:
    from app.models.payroll import Employee, PayRun, PayRunStatus

    employees = db.query(Employee).count()
    runs = db.query(PayRun).filter(PayRun.status == PayRunStatus.PROCESSED).count()
    if not employees and not runs:
        return None
    parts = []
    if employees:
        parts.append(_n(employees, "employee", "employees"))
    if runs:
        parts.append(_n(runs, "pay run", "pay runs"))
    verb = "stays" if len(parts) == 1 and (employees or runs) == 1 else "stay"
    return (
        " and ".join(parts) + f" {verb} as entered. Pay runs already posted stay "
        "in the ledger and the reports, a register line still opens its pay "
        "run, and Tax Forms keeps the year-end forms."
    )


def _budgets_note(db: Session) -> Optional[str]:
    from app.models.budgets import Budget

    years = sorted({y for (y,) in db.query(Budget.year).distinct()})
    if not years:
        return None
    named = _listed([str(y) for y in years])
    return (
        f"The budgets for {named} stay as entered and show again when "
        "Budgets is turned back on. Budgets never post."
    )


def _fixed_assets_note(db: Session) -> Optional[str]:
    from app.models.fixed_assets import FixedAsset

    count = db.query(FixedAsset).count()
    if not count:
        return None
    return (
        f"{_n(count, 'fixed asset stays', 'fixed assets stay')} as entered. "
        "Depreciation already posted stays in the ledger; none is posted "
        "while Fixed Assets is off."
    )


def _reseller_permits_note(db: Session) -> Optional[str]:
    from app.models.reseller_permit import ResellerPermit

    count = db.query(ResellerPermit).count()
    if not count:
        return None
    if count == 1:
        return (
            "1 reseller permit stays on file. It still counts as its "
            "customer's exemption certificate, and the customer's page still "
            "lists it."
        )
    return (
        f"{count:,} reseller permits stay on file. They still count as their "
        "customers' exemption certificates, and each customer's page still "
        "lists them."
    )


def _union_payroll_note(db: Session) -> Optional[str]:
    from app.models.union_payroll import UnionLocal, UnionRateSheet

    locals_ = db.query(UnionLocal).count()
    if not locals_:
        return None
    sheets = db.query(UnionRateSheet).count()
    held = f" and {_n(sheets, 'rate sheet', 'rate sheets')}" if sheets else ""
    verb = "stays" if locals_ == 1 and not sheets else "stay"
    return (
        f"{_n(locals_, 'union local', 'union locals')}{held} {verb} as entered, "
        "and each employee keeps a home local and classification. They show "
        "again when Union Payroll is turned back on."
    )


def _portal_timesheets_note(db: Session) -> Optional[str]:
    from app.models.time_entries import TimeEntry, TimeEntryStatus

    entered = db.query(TimeEntry).filter(TimeEntry.portal_entered.is_(True))
    count = entered.count()
    if not count:
        return None
    waiting = entered.filter(TimeEntry.status == TimeEntryStatus.SUBMITTED).count()
    held = f" ({waiting:,} waiting for review)" if waiting else ""
    stays = "stays" if count == 1 else "stay"
    return (
        f"{_n(count, 'time entry', 'time entries')} employees entered{held} "
        f"{stays} as entered, and an administrator can still review them under "
        "Time Entries. Employees cannot see or change them until Employee "
        "Timesheets is turned back on."
    )


def _brokerage_note(db: Session) -> Optional[str]:
    from app.models.brokerage import BrokerageAgent, BrokerageDeal

    deals = db.query(BrokerageDeal).count()
    agents = db.query(BrokerageAgent).count()
    if not deals and not agents:
        return None
    parts = []
    if deals:
        parts.append(_n(deals, "deal", "deals"))
    if agents:
        parts.append(_n(agents, "agent", "agents"))
    verb = "stays" if deals + agents == 1 else "stay"
    return (
        " and ".join(parts) + f" {verb} as entered, and what closings posted "
        "stays in the ledger. They show again when Brokerage is turned back on."
    )


def _property_management_note(db: Session) -> Optional[str]:
    from app.models.leases import Lease
    from app.models.recurring import RecurringInvoice

    leases = db.query(Lease).count()
    if not leases:
        return None
    billed = (
        db.query(RecurringInvoice)
        .filter(
            RecurringInvoice.lease_id.isnot(None),
            RecurringInvoice.is_active.is_(True),
        )
        .count()
    )
    bills = ""
    if billed:
        runs, its = ("runs", "it") if billed == 1 else ("run", "them")
        bills = (
            f" {_n(billed, 'monthly bill still', 'monthly bills still')} {runs}: "
            f"pause {its} under Recurring Invoices to stop billing."
        )
    return (
        f"{_n(leases, 'lease stays', 'leases stay')} as entered and "
        f"{'shows' if leases == 1 else 'show'} again when Property Management is "
        f"turned back on.{bills}"
    )


def open_pay_links(db: Session) -> int:
    """Open invoices a customer can still pay online: sent or part paid,
    money owed, and not kept off online payment (#1295)."""
    from app.models.invoices import Invoice, InvoiceStatus

    return (
        db.query(Invoice)
        .filter(
            Invoice.status.in_([InvoiceStatus.SENT, InvoiceStatus.PARTIAL]),
            Invoice.balance_due > 0,
            Invoice.is_sales_receipt.is_(False),
            Invoice.no_online_payment.is_(False),
            Invoice.payment_token.isnot(None),
        )
        .count()
    )


def _online_payments_note(db: Session) -> Optional[str]:
    from app.services.payments import enabled_providers

    names = [p.display_name for p in enabled_providers(db)]
    if not names:
        return None
    links = open_pay_links(db)
    connected = "is" if len(names) == 1 else "are"
    held = ""
    if links:
        held = (
            f" {_n(links, 'open invoice has', 'open invoices have')} a pay "
            "link; one already sent still works, and a payment made through "
            "it is recorded as before."
        )
    return (
        f"{_listed(names)} {connected} connected.{held} While Online Payments "
        "is off, invoices and their emails offer no Pay Online link and the "
        "window has no Copy Payment Link; the connection stays as set up."
    )


def reminder_rules_on(db: Session) -> int:
    from app.models.collections import InvoiceReminderRule

    return (
        db.query(InvoiceReminderRule)
        .filter(InvoiceReminderRule.enabled.is_(True))
        .count()
    )


def _email_reminders_note(db: Session) -> Optional[str]:
    from app.models.collections import InvoiceReminder, InvoiceReminderRule
    from app.services.settings_service import get_all_settings

    rules = db.query(InvoiceReminderRule).count()
    sent = db.query(InvoiceReminder).count()
    if not rules and not sent:
        return None
    parts = []
    if rules:
        parts.append(_n(rules, "reminder rule", "reminder rules"))
    if sent:
        parts.append("the log of " + _n(sent, "reminder", "reminders"))
    verb = "stays" if not sent and rules == 1 else "stay"
    # turning off is refused while the app sends them itself with a rule
    # on, so one of the two holds by the time this is said
    auto = get_all_settings(db).get("invoice_reminders_auto") == "true"
    why = (
        "no reminder rule is on"
        if auto and not reminder_rules_on(db)
        else "Send reminders automatically is Off"
    )
    return (
        " and ".join(parts) + f" {verb} as entered, and each customer keeps "
        "its reminder choice. No reminder is sent while Email Reminders is "
        f"off: {why}."
    )


def foreign_documents(db: Session) -> int:
    """Documents and payments in a currency other than the home currency."""
    from sqlalchemy import func

    from app.models.bills import Bill, BillPayment
    from app.models.invoices import Invoice
    from app.models.payments import Payment
    from app.services.currency import home_currency

    home = home_currency(db)
    total = 0
    for model in (Invoice, Bill, Payment, BillPayment):
        total += (
            db.query(model)
            .filter(model.currency.isnot(None), model.currency != "")
            .filter(func.upper(model.currency) != home)
            .count()
        )
    return total


def _foreign_currency_refusal(db: Session, settings: dict) -> Optional[str]:
    from app.services.currency import home_currency

    count = foreign_documents(db)
    if not count:
        return None
    return (
        f"Foreign currencies stays on while "
        f"{_n(count, 'document or payment is', 'documents and payments are')} "
        f"in a currency other than {home_currency(db)}: hidden, their currency "
        "and rate would still be on the books with nothing on the form to say so."
    )


def _email_reminders_refusal(db: Session, settings: dict) -> Optional[str]:
    if settings.get("invoice_reminders_auto") != "true":
        return None
    rules = reminder_rules_on(db)
    if not rules:
        return None
    return (
        "Email Reminders stays on while SlowBooks Pro sends reminders itself "
        f"({_n(rules, 'rule is', 'rules are')} on): hidden, they would go on "
        "emailing customers with nothing in the window to say so. Set Send "
        "reminders automatically to Off under Settings → Collections first."
    )


def _own_classes(db: Session, archived: bool) -> int:
    """The company's classes other than the system default (Uncategorized),
    archived or not."""
    from app.models.classes import TxnClass

    return (
        db.query(TxnClass)
        .filter(
            TxnClass.is_system_default.is_(False),
            TxnClass.is_archived.is_(archived),
        )
        .count()
    )


def classes_in_use(db: Session) -> list[tuple[int, str, str, str]]:
    """What would go on filing new entries under a class with the Class
    fields hidden (#1648): each as (count, one, many, what clears it). A
    class other than Uncategorized that is not archived (it is offered on
    every form); and a bank rule, a statement line waiting in To Review, a
    memorized transaction (on its header or a line) or a recurring invoice
    that names one. Naming Uncategorized is not counted: an entry filed
    there is reported as one with no class. Past transactions are not
    counted either: their classes stay in the books."""
    from sqlalchemy import or_

    from app.models.bank_rules import BankRule
    from app.models.banking import BankTransaction
    from app.models.classes import TxnClass
    from app.models.memorized import MemorizedTransaction, MemorizedTransactionLine
    from app.models.recurring import RecurringInvoice

    default = [
        cid
        for (cid,) in db.query(TxnClass.id).filter(TxnClass.is_system_default.is_(True))
    ]

    def names_one(column):
        named = column.isnot(None)
        return named & column.notin_(default) if default else named

    rows = [
        (
            _own_classes(db, archived=False),
            "class besides Uncategorized is active",
            "classes besides Uncategorized are active",
            "archive {them} under Settings → Classes",
        ),
        (
            db.query(BankRule).filter(names_one(BankRule.class_id)).count(),
            "bank rule",
            "bank rules",
            "the bank rules",
        ),
        (
            db.query(BankTransaction)
            .filter(
                BankTransaction.match_status == "unmatched",
                names_one(BankTransaction.pick_class_id),
            )
            .count(),
            "statement line waiting in To Review",
            "statement lines waiting in To Review",
            "the lines in To Review",
        ),
        (
            db.query(MemorizedTransaction)
            .filter(
                or_(
                    names_one(MemorizedTransaction.class_id),
                    MemorizedTransaction.lines.any(
                        names_one(MemorizedTransactionLine.class_id)
                    ),
                )
            )
            .count(),
            "memorized transaction",
            "memorized transactions",
            "the memorized transactions",
        ),
        (
            db.query(RecurringInvoice)
            .filter(names_one(RecurringInvoice.class_id))
            .count(),
            "recurring invoice",
            "recurring invoices",
            "the recurring invoices",
        ),
    ]
    return [r for r in rows if r[0]]


def _classes_refusal(db: Session, settings: dict) -> Optional[str]:
    held = classes_in_use(db)
    if not held:
        return None
    said, todo = [], []
    own = held[0] if held[0][1].startswith("class ") else None
    if own:
        said.append(_n(own[0], own[1], own[2]))
        todo.append(own[3].format(them="it" if own[0] == 1 else "them"))
    named = [r for r in held if r is not own]
    if named:
        one = len(named) == 1 and named[0][0] == 1
        said.append(
            _listed([_n(c, o, m) for c, o, m, _ in named])
            + (" names a class" if one else " name a class")
        )
        todo.append("clear the class on " + _listed([w for *_, w in named]))
    first = f"{todo[0]}, and {todo[1]}," if len(todo) == 2 else todo[0]
    return (
        f"Classes stays on while {' and '.join(said)}: hidden, new entries "
        "would go on being filed under a class with nothing on the form to "
        f"say so. {first[0].upper()}{first[1:]} first."
    )


def _classes_note(db: Session) -> Optional[str]:
    from app.models.transactions import TransactionLine

    archived = _own_classes(db, archived=True)
    if not archived:
        return None
    lines = (
        db.query(TransactionLine).filter(TransactionLine.class_id.isnot(None)).count()
    )
    stays = "stays" if archived == 1 else "stay"
    held = (
        ", and every transaction keeps the class it was entered with" if lines else ""
    )
    return (
        f"{_n(archived, 'archived class', 'archived classes')} {stays} as "
        f"entered{held}; the reports by class show them again when Classes is "
        "turned back on. Exports keep their Class column, and imports go on "
        "reading a file's classes, archived ones included."
    )


NOTES: dict[str, Callable[[Session], Optional[str]]] = {
    "estimates": _estimates_note,
    "purchase_orders": _purchase_orders_note,
    "payroll": _payroll_note,
    "budgets": _budgets_note,
    "fixed_assets": _fixed_assets_note,
    "reseller_permits": _reseller_permits_note,
    "union_payroll": _union_payroll_note,
    "portal_timesheets": _portal_timesheets_note,
    "brokerage": _brokerage_note,
    "property_management": _property_management_note,
    "online_payments": _online_payments_note,
    "email_reminders": _email_reminders_note,
    "classes": _classes_note,
}

# An area whose records would go on affecting the books, or the customers,
# unseen: it cannot be turned off while it holds them. Each is asked with
# the settings as they would stand after the save, so one save may clear
# what stood in the way and turn the area off.
REFUSALS: dict[str, Callable[[Session, dict], Optional[str]]] = {
    "foreign_currency": _foreign_currency_refusal,
    "email_reminders": _email_reminders_refusal,
    "classes": _classes_refusal,
}


def kept_refusal(feature: Feature, company_type: str) -> Optional[str]:
    """Why a company of this type cannot turn the area off (None: it may):
    a construction company's contractor areas, a nonprofit's Classes."""
    why = feature.kept_why(company_type)
    if not why:
        return None
    return f"{feature.label} stays on for a {company_type} company: {why}."


def is_on(settings: dict, feature: Feature, company_type: str) -> bool:
    """On as the window shows it: the stored switch, except that a
    construction company keeps its contractor areas, and a nonprofit its
    Classes."""
    if not feature.offered(company_type):
        return False
    if feature.kept_why(company_type):
        return True
    stored = settings.get(feature.setting) or DEFAULTS[feature.setting]
    return stored != "false"


def area_on(db: Session, key: str) -> bool:
    """Is the area shown in this company? For the few things outside the
    window that follow the window's switch (an invoice's emailed pay link)."""
    from app.services.settings_service import get_all_settings

    settings = get_all_settings(db)
    return is_on(settings, BY_KEY[key], settings.get("company_type") or "business")


def status(db: Session) -> list[dict]:
    """Every switch the company's type is offered: its key, setting and label, whether it is on, and, for
    one that is on, the sentence that turning it off would bring (`note`)
    or why it cannot be turned off now (`why_not`)."""
    from app.services.settings_service import get_all_settings

    from app.services.terminology import terms_for

    settings = get_all_settings(db)
    company_type = settings.get("company_type") or "business"
    terms = terms_for(settings)
    out = []
    for f in FEATURES:
        if not f.offered(company_type):
            continue
        on = is_on(settings, f, company_type)
        why_not = kept_refusal(f, company_type)
        if why_not is None and f.key in REFUSALS and on:
            why_not = REFUSALS[f.key](db, settings)
        note = NOTES[f.key](db) if f.key in NOTES else None
        # said in the company's words (a nonprofit's classes are its funds),
        # as the save's refusal is (app.main words every error it sends)
        why_not, note = (terms.text(x) if x else x for x in (why_not, note))
        out.append(
            {
                "key": f.key,
                "setting": f.setting,
                "label": f.label,
                "on": on,
                "why_not": why_not,
                "note": note,
            }
        )
    return out


def check_turning_off(db: Session, cleaned: dict, stored: dict) -> list[str]:
    """For a settings save: the areas this save turns off (on before, "false"
    now). One that cannot be turned off raises ValueError with the sentence;
    the rest return their notes, to say what stays."""
    company_type = cleaned.get("company_type") or stored.get("company_type")
    company_type = company_type or "business"
    after = {**stored, **cleaned}
    notes = []
    for f in FEATURES:
        if cleaned.get(f.setting) != "false":
            continue
        if not is_on(stored, f, stored.get("company_type") or "business"):
            continue
        if f.kept_why(company_type):
            raise ValueError(kept_refusal(f, company_type))
        refusal = REFUSALS.get(f.key)
        sentence = refusal(db, after) if refusal else None
        if sentence:
            raise ValueError(sentence)
        note = NOTES[f.key](db) if f.key in NOTES else None
        if note:
            notes.append(note)
    return notes
