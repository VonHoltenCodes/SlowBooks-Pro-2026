"""The company's optional areas (#1320): Settings → Company → Features.

Each area a company may not use has one switch, a company setting
"feature_<key>" that is "true" (the default, so an upgraded or new company
looks as it always did) or "false". An area added later that a company
would not expect to see is off until turned on (Union Payroll). Off hides the area from the window: its
sidebar entries, pages, Fast Rack buttons, form fields and report cards
(app.js App.FEATURES holds that side, and the words for what each hides).
Nothing is deleted, no posting changes, the REST API answers as before (the
AI connection and the integrations keep working), and turning it back on
shows everything again.

An area that already holds records says so before it is hidden (the note
below, shown under its switch and returned by the save); one whose records
would go on affecting the books unseen cannot be turned off while they are
there (Foreign currencies; Email Reminders while the app sends them
itself). A construction company keeps the areas its contractor features
are built on.

Areas the issues asked for that are not here, and why, are in
docs/features.md: Classes and Job Costing are fields on nearly every form,
and Sales Tax posts from a rate that a hidden field would still apply.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Optional

from sqlalchemy.orm import Session


@dataclass(frozen=True)
class Feature:
    key: str
    label: str
    # a construction company keeps it on, and why (None: every company may
    # turn it off)
    construction_why: Optional[str] = None
    # off until a company turns it on (an area few companies use)
    on_by_default: bool = True

    @property
    def setting(self) -> str:
        return f"feature_{self.key}"


FEATURES: tuple[Feature, ...] = (
    Feature(
        "estimates",
        "Estimates",
        "contracts and schedules of values are built from accepted estimates",
    ),
    Feature(
        "purchase_orders",
        "Purchase Orders",
        "subcontracts and the commitment reports are purchase orders",
    ),
    Feature(
        "payroll",
        "Payroll & HR",
        "field tickets and job cost labor draw on its employees",
    ),
    Feature("budgets", "Budgets"),
    Feature("fixed_assets", "Fixed Assets"),
    Feature("reseller_permits", "Reseller Permits"),
    Feature("foreign_currency", "Foreign currencies"),
    Feature("union_payroll", "Union Payroll", on_by_default=False),
    Feature("online_payments", "Online Payments"),
    Feature("email_reminders", "Email Reminders"),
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


NOTES: dict[str, Callable[[Session], Optional[str]]] = {
    "estimates": _estimates_note,
    "purchase_orders": _purchase_orders_note,
    "payroll": _payroll_note,
    "budgets": _budgets_note,
    "fixed_assets": _fixed_assets_note,
    "reseller_permits": _reseller_permits_note,
    "union_payroll": _union_payroll_note,
    "online_payments": _online_payments_note,
    "email_reminders": _email_reminders_note,
}

# An area whose records would go on affecting the books, or the customers,
# unseen: it cannot be turned off while it holds them. Each is asked with
# the settings as they would stand after the save, so one save may clear
# what stood in the way and turn the area off.
REFUSALS: dict[str, Callable[[Session, dict], Optional[str]]] = {
    "foreign_currency": _foreign_currency_refusal,
    "email_reminders": _email_reminders_refusal,
}


def construction_refusal(feature: Feature) -> Optional[str]:
    if not feature.construction_why:
        return None
    return (
        f"{feature.label} stays on for a construction company: "
        f"{feature.construction_why}."
    )


def is_on(settings: dict, feature: Feature, company_type: str) -> bool:
    """On as the window shows it: the stored switch, except that a
    construction company keeps its contractor areas."""
    if company_type == "construction" and feature.construction_why:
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
    """Every switch: its key, setting and label, whether it is on, and, for
    one that is on, the sentence that turning it off would bring (`note`)
    or why it cannot be turned off now (`why_not`)."""
    from app.services.settings_service import get_all_settings

    settings = get_all_settings(db)
    company_type = settings.get("company_type") or "business"
    out = []
    for f in FEATURES:
        on = is_on(settings, f, company_type)
        why_not = None
        if company_type == "construction":
            why_not = construction_refusal(f)
        if why_not is None and f.key in REFUSALS and on:
            why_not = REFUSALS[f.key](db, settings)
        note = NOTES[f.key](db) if f.key in NOTES else None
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
        if company_type == "construction" and f.construction_why:
            raise ValueError(construction_refusal(f))
        refusal = REFUSALS.get(f.key)
        sentence = refusal(db, after) if refusal else None
        if sentence:
            raise ValueError(sentence)
        note = NOTES[f.key](db) if f.key in NOTES else None
        if note:
            notes.append(note)
    return notes
