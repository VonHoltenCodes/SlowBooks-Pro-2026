import logging

# ============================================================================
# Settings — QuickBooks 2003 had a 12-tab preferences dialog; we condensed
# everything into a single key-value store because nobody needs 12 tabs.
# ============================================================================

from datetime import date

import hashlib
import json
import re

from fastapi import APIRouter, Depends, File, HTTPException, Request, UploadFile
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from app.services.terminology import Sentence, said
from app import PRODUCT_NAME
from app.database import get_db
from app.models.settings import DEFAULT_SETTINGS
from app.routes._roles import require_admin
from app.schemas.common import StrictModel
from app.services import bank_check_details
from app.services import check_memo as _check_memo
from app.services import email_oauth
from app.services import features as _features
from app.services import item_custom_fields as _item_fields
from app.services import statements_pack as _statements_pack
from app.services.company_type import COMPANY_TYPES
from app.services.nacha_export import validate_routing_number
from app.services.state_tax.employer_share import (
    SETTING_KEYS as EMPLOYER_SHARE_KEYS,
    SHARE_VALUES,
    refusal as employer_share_refusal,
)
from app.services.email_pause import PAUSE_SETTINGS
from app.services.settings_service import (
    ENCRYPTED_SETTINGS_KEYS,
    FEED_STATE_KEYS,
    SECRET_PLACEHOLDER,
    TEST_ADDRESS_KEY,
    TEST_MODE_KEY,
    SettingValueError,
    clean_setting_value,
    email_test_refusal,
    entity_info,
    get_all_settings,
    get_setting_raw,
    redact_secrets,
    set_setting,
    unreadable_secret_keys,
)

# Aliases used by upstream Phase 9/10 routes that import from this module
_get_all = get_all_settings
_set = set_setting


# Settings keys whose values are credentials / secrets — never echo the
# plaintext value back via GET. Anyone with a session would otherwise be
# able to scrape every stored Stripe/SMTP credential and the closing-
# period override password. Empty values still report as empty so the UI
# can render an unconfigured state; non-empty values report SECRET_PLACEHOLDER
# so the operator can tell the value is set without exposing it.
# ONE list, in settings_service, beside the encryption it mirrors. This file
# used to carry a second frozenset identical to ENCRYPTED_SETTINGS_KEYS; they
# happened to agree, and nothing would have said so if they stopped. A
# credential added to one and not the other is encrypted at rest and rendered
# in plaintext by an email template (GHSA-c3v4-f43f-4wqm).
SECRET_KEYS = ENCRYPTED_SETTINGS_KEYS
_redact_secrets = redact_secrets

_OAUTH_MANAGED_KEYS = frozenset(
    {
        "email_oauth_refresh_token",
        "email_oauth_pending",
        "email_oauth_account",
        "email_oauth_connected_at",
        "email_oauth_refreshed_at",
        "email_oauth_client_id",
        "email_oauth_tenant",
        "email_oauth_client_secret",
    }
)


# Settings whose value is one of a fixed set. The SPA renders a <select>;
# this is the server-side twin so an API token cannot store "banana".
ENUM_SETTINGS = {
    "company_type": frozenset(COMPANY_TYPES),
    "ocr_engine": frozenset({"auto", "tesseract"}),
    # Legal entity type (#488) — kept away from company_type so a sibling PR
    # that edits that line merges without a conflict. "" is unset and allowed
    # (an existing company that has not chosen yet); llc_tax_election is only
    # meaningful for an LLC.
    "entity_type": frozenset(
        {
            "",
            "sole_proprietor",
            "general_partnership",
            "limited_partnership",
            "llp",
            "llc",
            "c_corp",
            "s_corp",
            "nonprofit_corp",
        }
    ),
    "llc_tax_election": frozenset(
        {"", "disregarded", "partnership", "s_corp", "c_corp"}
    ),
    "ask_password_on_start": frozenset({"true", "false"}),
    "install_updates_in_app": frozenset({"true", "false"}),
    "closing_date_no_password": frozenset({"warn", "refuse"}),
    "invoice_show_logo": frozenset({"true", "false"}),
    "invoice_logo_only": frozenset({"true", "false"}),
    "invoice_logo_size": frozenset({"small", "medium", "large", "xlarge"}),
    # the Amount Due box beside Bill To (#680): shown unless turned off
    "invoice_show_amount_due": frozenset({"true", "false"}),
    "company_logo_in_app": frozenset({"true", "false"}),
    "app_icon_background": frozenset({"white", "black", "dark"}),
    "class_warn_blank": frozenset({"true", "false"}),
    "new_lines_taxable": frozenset({"true", "false"}),
    "use_account_numbers": frozenset({"true", "false"}),
    "check_stock": frozenset({"plain", "preprinted"}),
    # Where the check face prints (#727): bottom = stub / stub / check,
    # top = check / voucher / voucher (QuickBooks' standard voucher stock).
    "check_position": frozenset({"bottom", "top"}),
    # What a bill payment's check memo carries (#800): the bill's
    # reference, the bill's memo, or nothing (app/services/check_memo.py).
    "check_memo": _check_memo.CHOICES,
    "check_blank_stock": frozenset({"true", "false"}),
    "check_micr_amount": frozenset({"true", "false"}),
    # The deposit slip (#798): plain paper prints SlowBooks' own slip;
    # preprinted lays the figures onto the bank's slip by
    # deposit_slip_layout.
    "deposit_slip_stock": frozenset({"plain", "preprinted"}),
    "check_amount_no_dollar_sign": frozenset({"true", "false"}),
    "check_amount_asterisk_fill": frozenset({"true", "false"}),
    "warn_date_past": frozenset({"true", "false"}),
    "warn_date_future": frozenset({"true", "false"}),
    "warn_duplicate_check_number": frozenset({"true", "false"}),
    "warn_edit_transaction": frozenset({"true", "false"}),
    "inventory_refuse_oversell": frozenset({"true", "false"}),
    "allow_fractional_quantities": frozenset({"true", "false"}),
    "new_items_allow_fractional_quantities": frozenset({"true", "false"}),
    # What prints under a purchase order's or bill's lines (#2015).
    **{key: frozenset({"true", "false"}) for key in _item_fields.PRINT_SETTINGS},
    # SlowBooks Pro puts a Sub's bill on payment hold from the paperwork
    # facts (#1569, app/services/program_holds.py); off, it only suggests.
    "program_payment_holds": frozenset({"true", "false"}),
    "stripe_invoicing_enabled": frozenset({"true", "false"}),
    "auto_enter_on_open": frozenset({"true", "false"}),
    "email_safe_mode_enabled": frozenset({"true", "false"}),
    # A kind of automatic email paused for the whole company (#1680).
    **{key: frozenset({"true", "false"}) for key in PAUSE_SETTINGS.values()},
    # A construction estimate's layout (#774).
    "estimate_style": frozenset({"line_markup", "commercial_bid"}),
    # The paid-leave employer share as the agency determined it (#825).
    **{key: SHARE_VALUES for key in EMPLOYER_SHARE_KEYS},
    # The company's optional areas (#1320): on or off.
    **{key: frozenset({"true", "false"}) for key in _features.DEFAULTS},
    # The Financial Statements Pack's choices (#1446)
    **{key: frozenset({"true", "false"}) for key in _statements_pack.BOOLEAN_KEYS},
    "statements_pack_report": frozenset(_statements_pack.REPORT_KINDS),
    # Employer fund contributions on union pay stubs (#1654)
    "union_stub_employer_funds": frozenset({"true", "false"}),
    "statements_pack_compare": frozenset(_statements_pack.COMPARE_KINDS),
}

# The sentence a settings save answers with when the company type changed:
# an open window keeps the old type's words and sidebar until it is
# started again, and the app does not redraw them live (owner's call,
# 2026-11-12: a note, not a live re-render).
COMPANY_TYPE_WORDS = {
    "business": "business",
    "nonprofit": "nonprofit",
    "construction": "construction",
    "real_estate": "real estate",
}
COMPANY_TYPE_RESTART_NOTE = (
    "The company is now a {kind} company. An open SlowBooks Pro window keeps "
    "its old words and pages until it is started again; restart it to see "
    "the {kind} ones."
)


# A refusal said in a bookkeeper's words where the bare list would not be.
ENUM_REFUSALS = {"check_memo": _check_memo.REFUSAL}


class SettingsUpdate(BaseModel):
    # Accept any subset of DEFAULT_SETTINGS keys. Unknown keys are silently
    # ignored by the handler (same as before). We keep this permissive because
    # DEFAULT_SETTINGS is the authoritative key list, not the schema.
    model_config = ConfigDict(extra="allow")


logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/settings", tags=["settings"])


def _with_entity(db: Session) -> dict:
    """Settings with secrets redacted, plus a computed `entity` object
    (settings_service.entity_info) so one table — the server's — decides the
    entity label, federal return and the Schedule C gate. The UI reads this
    rather than copying the table (#488)."""
    settings = get_all_settings(db)
    result = _redact_secrets(settings)
    result["entity"] = entity_info(settings)
    # the fiscal year the company is in, by its calendar (#1504): the
    # browser reads its bounds, periods and the sentence Settings shows,
    # rather than working out a 52/53-week year itself
    from app.services import fiscal_calendar

    result["fiscal_calendar_info"] = fiscal_calendar.summary(
        fiscal_calendar.from_settings(settings), date.today()
    )
    return result


def get_settings(db: Session) -> dict:
    """The settings answer as a dict, for code in this process."""
    return _with_entity(db)


@router.get("")
def read_settings(request: Request, db: Session = Depends(get_db)):
    """Every company setting, secrets redacted.

    Units to know before copying a value onto a document:
    `default_tax_rate` is a PERCENT string as the user types it ("8.9" =
    8.9%, up to four decimal places: "8.875"); a document's `tax_rate`
    (invoices, bills, estimates, credit memos, sales receipts, purchase
    orders, recurring templates) is a FRACTION (0.089), kept to six places.
    Divide by 100 before posting; the API rejects a document `tax_rate`
    above 1.

    The answer carries an `ETag`, a digest of the body. Send it back in
    `If-None-Match` and an unchanged answer is a bare `304 Not Modified`:
    the open window asks this on focus and on every page it opens (#828),
    so a setting changed by another window, a script or an API token shows
    without a Save, at the cost of one small request when nothing changed.
    """
    body = jsonable_encoder(_with_entity(db))
    tag = settings_etag(body)
    if _tag_matches(request.headers.get("if-none-match"), tag):
        return Response(status_code=304, headers={"ETag": tag})
    return JSONResponse(body, headers={"ETag": tag})


def settings_etag(body: dict) -> str:
    """The settings answer's entity tag: a digest of exactly what was sent,
    so any change to a value the body carries (from any route) changes it,
    and nothing else does. Secrets are redacted before this sees them."""
    raw = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return '"' + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32] + '"'


def _tag_matches(header: str | None, tag: str) -> bool:
    """If-None-Match holds this tag: one of a comma-separated list, weak
    (W/) or strong, or `*`."""
    if not header:
        return False
    for candidate in header.split(","):
        candidate = candidate.strip()
        if candidate == "*":
            return True
        if candidate.startswith("W/"):
            candidate = candidate[2:]
        if candidate == tag:
            return True
    return False


@router.get("/unreadable-secrets")
def get_unreadable_secrets(db: Session = Depends(get_db)):
    """Settings saved encrypted under a key this install no longer has.

    They read as not set, so what uses them stops (email, a payment
    provider, a bank feed) instead of every page failing; Settings names
    them to be entered again. Recreating a Docker container before 2.18
    lost its settings key this way."""
    return {"keys": unreadable_secret_keys(db)}


# What a program that writes sales away from the office needs of the
# settings, and no more (#1984): the company as a ticket prints it, the
# defaults a new invoice takes, and the switches that decide what an invoice
# line may say. Not the tax ID, not a bank or mail server detail.
SALES_DEFAULT_KEYS = (
    "company_name",
    "company_address1",
    "company_address2",
    "company_city",
    "company_state",
    "company_zip",
    "company_phone",
    "company_email",
    "company_website",
    "home_currency",
    "default_terms",
    "default_tax_rate",
    "new_lines_taxable",
    "invoice_prefix",
    "allow_fractional_quantities",
    "inventory_refuse_oversell",
    "default_deposit_account_id",
)


@router.get("/sales-defaults")
def read_sales_defaults(db: Session = Depends(get_db)):
    """The part of the settings a program that writes invoices needs: the
    company's name, address and contact lines as a document prints them, its
    currency, the default terms and sales tax rate, whether a new line starts
    taxable, the invoice number prefix, whether quantities may be fractions
    and whether a sale past the stock on hand is refused, and the account
    payments are deposited to. Each value is as `GET /api/settings` gives it
    (`default_tax_rate` is a PERCENT string: "8.9" is 8.9%). Nothing else of
    the settings is here: no tax ID, no bank detail, no mail or connection
    setting."""
    settings = get_all_settings(db)
    return {key: settings.get(key, "") for key in SALES_DEFAULT_KEYS}


@router.get("/features")
def get_features(db: Session = Depends(get_db)):
    """The company's optional areas (#1320), as Settings → Company →
    Features draws them: each switch's `key`, its `setting` (the key
    PUT /api/settings takes, "true" or "false"), `label`, whether it is `on` (a construction company keeps
    the areas its contractor features use), `why_not`, the sentence when it
    cannot be turned off now, and `note`, what stays when it is turned off
    while it holds records. Off only hides the area from the window: the
    API, the books and the records are unchanged."""
    return {"features": _features.status(db)}


@router.get("/payroll-accounts")
def get_payroll_accounts(db: Session = Depends(get_db)):
    """Where each piece of a pay run posts (#620): the pieces in posting
    order (net pay, gross wages, employer payroll taxes, each payable), each
    with its settings key, the account chosen for it (`chosen`, "" for the
    default), the seeded account it posts to when none is chosen
    (`default`), what it takes in words (`wanted`), and `problem`, the
    sentence that says why a chosen account no longer works;
    `state_pieces`, the same for each state item (#1731), with its `state`
    and `in_use` (the company pays people there, or an account is chosen);
    plus `choices`, per kind (bank, liability, expense), the active accounts a
    piece of that kind may be pointed at. The Settings page draws its
    Payroll Accounts pickers from this."""
    from app.services import payroll_accounts

    return payroll_accounts.describe(db)


@router.get("/closing-date/unapplied")
def closing_date_unapplied(through: date, db: Session = Depends(get_db)):
    """What closing the books through `through` would leave on the cash
    basis's two unapplied accounts (#1843).

    A period is filed, on the cash basis, as it reads on the day it is
    closed. Money received from a customer and not applied to an invoice by
    then is income of that period (Unapplied Cash Payment Income), money paid
    to a vendor and not applied to a bill is expense of it (Unapplied Cash
    Bill Payment Expense), and both stay there once the period is closed,
    even if the payment is applied to a document later. The Settings page
    asks this before it saves a later closing date, and says so.

    `received` and `paid` cover the dates after the closing date in force
    (every date, when there is none) through `through`; both are "0.00" when
    `through` closes nothing new. `received_account` and `paid_account` are
    the two accounts' names in this company's chart (null for one the chart
    has never needed). Reads only.
    """
    from app.services import cash_basis, system_accounts
    from app.services.closing_date import get_closing_date

    current = get_closing_date(db)
    if current is not None and through <= current:
        amounts = {"received": 0, "paid": 0}
    else:
        amounts = cash_basis.unapplied_through(db, current, through)
    names = {
        key: (account.name if account is not None else None)
        for key, account in (
            (
                "received",
                system_accounts.find(db, system_accounts.UNAPPLIED_INCOME_ROLE),
            ),
            ("paid", system_accounts.find(db, system_accounts.UNAPPLIED_EXPENSE_ROLE)),
        )
    }
    return {
        "through": through.isoformat(),
        "after": current.isoformat() if current else None,
        "received": f"{amounts['received']:.2f}",
        "paid": f"{amounts['paid']:.2f}",
        "received_account": names["received"],
        "paid_account": names["paid"],
    }


def _guard_closing_period(request: Request, db: Session, fields: dict):
    """The closing-date lock is only a control if the principal it constrains
    cannot switch it off. A token could previously clear closing_date, post
    into the closed period, and set closing_date_password — while the agent
    documentation states the override password is "off-limits to agents
    entirely".

    Scoped deliberately to token principals. A human with a session is the
    person the lock exists to serve and can still move or clear it; requiring
    the override password from them would lock out anyone who set one and
    forgot it. Tokens may still move the date FORWARD (tightening the lock),
    only loosening is refused.

    Since #659 no token reaches settings at all (an administrator's token is
    refused at the door and no other role writes settings); this stays as
    the backstop if that ever changes.
    """
    principal = getattr(getattr(request, "state", None), "token_principal", None)
    if principal is None:
        return  # session user — unchanged behaviour

    if "closing_date_password" in fields:
        raise HTTPException(
            status_code=403,
            detail="API tokens cannot set the closing-date override password.",
        )

    if fields.get("closing_date_no_password") == "warn":
        raise HTTPException(
            status_code=403,
            detail="API tokens cannot loosen the closing date.",
        )

    if "closing_date" not in fields:
        return

    def _parse(v):
        if not v:
            return None
        try:
            return date.fromisoformat(str(v))
        except ValueError:
            return None

    from app.services.closing_date import get_closing_date

    current = get_closing_date(db)
    if current is None:
        return  # no lock set yet — nothing to loosen

    incoming = _parse(fields.get("closing_date"))
    if incoming is None or incoming < current:
        raise HTTPException(
            status_code=403,
            detail=(
                f"API tokens cannot clear or roll back the closing date "
                f"(currently {current.isoformat()}). Moving it forward is "
                f"allowed; loosening it requires a signed-in user."
            ),
        )


def _clearing_account_for_save(db, provider: str, value: str):
    """Resolve and validate a chosen account id from the settings form, or
    raise a 400. Shared shape for the clearing and fee pickers."""
    from app.models.accounts import Account

    try:
        acct_id = int(value)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=400,
            detail=f"{provider.title()} account id must be a number.",
        )
    acct = db.query(Account).filter(Account.id == acct_id).first()
    if acct is None:
        raise HTTPException(
            status_code=400,
            detail=f"The chosen {provider.title()} account does not exist.",
        )
    if acct.is_active is False:
        raise HTTPException(
            status_code=400,
            detail=f"The chosen {provider.title()} account is inactive.",
        )
    return acct


def _guard_clearing_accounts(db: Session, cleaned: dict) -> None:
    """A chosen online-payment clearing account must be an ordinary, active
    asset account — not a bank-feed account (deposits land there at payout,
    #584) and not a control account (1100 A/R, 1200 Undeposited Funds, …,
    which the posting code resolves by number). The fee account must be an
    active expense account. Refuse with a 400 at save rather than letting a
    bad id post nowhere later."""
    from app.models.accounts import AccountType
    from app.services.control_accounts import is_control

    for provider in ("stripe", "paypal", "square"):
        value = cleaned.get(f"{provider}_clearing_account_id")
        if value:  # "" clears the override and uses the default account
            acct = _clearing_account_for_save(db, provider, value)
            if (
                acct.account_type != AccountType.ASSET
                or acct.bank_kind
                or is_control(acct.account_number, acct.account_type)
            ):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"The {provider.title()} clearing account must be an "
                        "ordinary asset account — not a bank, credit-card or "
                        "control account."
                    ),
                )
        fee_value = cleaned.get(f"{provider}_fee_account_id")
        if fee_value:
            fee_acct = _clearing_account_for_save(db, provider, fee_value)
            if fee_acct.account_type != AccountType.EXPENSE:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"The {provider.title()} fee account must be an "
                        "expense account."
                    ),
                )


def _guard_payroll_accounts(db: Session, cleaned: dict) -> None:
    """A chosen payroll posting account (#620) must exist, be active and be
    a kind the piece takes: a bank account or a liability for net pay, an
    expense or cost of goods sold account for wages and employer taxes, a
    liability that is not a credit card or a control account for each
    payable. Refused with a 400 saying so at save, rather than a pay run
    that posts somewhere wrong later. "" clears the choice (the seeded
    default); the table is services/payroll_accounts.py."""
    from app.models.accounts import Account
    from app.services import payroll_accounts

    for key, value in cleaned.items():
        piece = payroll_accounts.PIECE_BY_KEY.get(key)
        if piece is None or not value:
            continue
        acct_id = payroll_accounts.parse_id(value)
        if acct_id is None:
            raise HTTPException(
                status_code=400,
                detail=f"The {piece.label} account id must be a number.",
            )
        acct = db.get(Account, acct_id)
        problem = payroll_accounts.account_problem(acct, piece, db)
        if problem:
            raise HTTPException(status_code=400, detail=problem)
        _refuse_a_ticked_customer_deposit_account(db, cleaned, piece, acct)


def _customer_deposit_ids_after(db: Session, cleaned: dict) -> set[int]:
    """Customer deposits and retainers (#1237) as it will be after this
    save: the request's list when it sends one (cleaned to JSON), else the
    saved one."""
    from app.services.customer_deposit_accounts import configured_ids

    if "customer_deposit_account_ids" not in cleaned:
        return configured_ids(db)
    return {int(i) for i in json.loads(cleaned["customer_deposit_account_ids"])}


def _refuse_a_ticked_customer_deposit_account(
    db: Session, cleaned: dict, piece, acct
) -> None:
    """A payroll posting account (#620) may not be one ticked under
    Customer deposits and retainers (#1237) once this save is made, whether
    the request sends the list or not: a 400 saying so, rather than a save
    that leaves the two settings in conflict. An overlap already saved
    before this save is left for the person to put right (the form sends
    both settings on every save, so refusing it would refuse every save)."""
    from app.services.customer_deposit_accounts import configured_ids, payroll_ids

    if acct.id not in _customer_deposit_ids_after(db, cleaned):
        return
    if acct.id in configured_ids(db) and acct.id in payroll_ids(db):
        return
    raise HTTPException(
        status_code=400,
        detail=said(
            "The "
            + piece.label
            + " account cannot be {}: it is ticked under Settings → "
            "Connections → Deposits → Customer deposits and retainers. Untick "
            "it there, or choose another account. Nothing was saved.",
            acct.name,
        ),
    )


def _deposit_bank_account(db: Session, value, label: str):
    """The bank account a Make Deposits setting names, or a 422 saying what
    is wrong with it (#734): an id in the chart, a bank account (not
    Undeposited Funds, a credit card or any other kind), and active."""
    from app.models.accounts import Account

    text = str(value).strip()
    acct = db.get(Account, int(text)) if text.isdigit() else None
    if acct is None:
        raise HTTPException(
            status_code=422,
            detail=said(
                label + ": no account {} in the chart. Nothing was saved.", text
            ),
        )
    if acct.bank_kind != "bank":
        raise HTTPException(
            status_code=422,
            detail=(
                f"{label} must be a bank account; {acct.name} is not one. "
                "Nothing was saved."
            ),
        )
    if acct.is_active is False:
        raise HTTPException(
            status_code=422,
            detail=f"{label}: {acct.name} is inactive. Nothing was saved.",
        )
    return acct


def _guard_customer_deposit_accounts(db: Session, cleaned: dict) -> None:
    """Customer deposits and retainers (#1237): every account the request
    ticks (cleaned to a JSON list of ids) is in the chart, a liability, not a
    bank or credit card account, not a control account (Accounts Payable,
    Sales Tax Payable and the rest, which their own documents keep), not a
    construction account the app posts to on its own (Retainage Payable, the
    WIP accounts, Use Tax Payable, and Customer Deposits, whose job deposits
    the pay application applies), not a payroll account (the 23xx payroll
    liabilities and any account Settings → Payroll Accounts names, counting
    the ones this same request chooses) and active.
    Anything else is refused with a 422 saying why, before any setting is
    written.

    An account already on the saved list is judged only on what this save
    changes: one that has stopped qualifying since it was ticked (made
    inactive, deleted, renamed onto a construction account) stays on the
    list the form sends back, is treated as not ticked, and does not lock
    every other setting; one this save would make a payroll account is
    refused."""
    from app.models.accounts import Account
    from app.services.customer_deposit_accounts import (
        configured_ids,
        not_usable_because,
    )

    if "customer_deposit_account_ids" not in cleaned:
        return
    saved = configured_ids(db)
    label = "Customer deposits and retainers"
    for acct_id in sorted(_customer_deposit_ids_after(db, cleaned)):
        acct = db.get(Account, acct_id)
        if acct_id in saved:
            if acct is None:
                continue
            if not_usable_because(db, acct) is not None or acct.is_active is False:
                continue
        if acct is None:
            raise HTTPException(
                status_code=422,
                detail=said(
                    label + ": no account {} in the chart. Nothing was saved.",
                    str(acct_id),
                ),
            )
        why = not_usable_because(db, acct, pending=cleaned)
        if why is None and acct.is_active is False:
            # it qualifies but for being inactive: say how to fix that
            raise HTTPException(
                status_code=422,
                detail=said(
                    label + ": {} is inactive. Make it active in the Chart of "
                    "Accounts, or untick it here. Nothing was saved.",
                    acct.name,
                ),
            )
        if why:
            raise HTTPException(
                status_code=422,
                detail=said(
                    label + ": {} " + why + ". Choose a liability account that "
                    "holds money customers paid ahead. Nothing was saved.",
                    acct.name,
                ),
            )


# Bill job costs (#1206): {setting: its label on the Settings page}
JOB_COST_ITEM_SETTINGS = {
    "job_cost_item_id": "Item for billed job costs",
    "job_cost_markup_item_id": "Item for markup",
}


def _guard_job_cost_items(db: Session, cleaned: dict) -> None:
    """Each Bill job costs item setting is "" or an active item that is not
    a discount nor a stock item; anything else is refused with a 422 before
    any setting is written."""
    from app.models.items import Item

    for key, label in JOB_COST_ITEM_SETTINGS.items():
        value = (cleaned.get(key) or "").strip()
        if key not in cleaned or not value:
            if key in cleaned:
                cleaned[key] = ""
            continue
        item = db.get(Item, int(value)) if value.isdigit() else None
        if item is None or not item.is_active:
            raise HTTPException(
                status_code=422,
                detail=f"{label} must be an active item from the Items list, "
                "or empty. Nothing was saved.",
            )
        if getattr(item, "allows_negative_price", False):
            raise HTTPException(
                status_code=422,
                detail=f"{label} cannot be a discount item. Nothing was saved.",
            )
        if item.track_inventory:
            raise HTTPException(
                status_code=422,
                detail=f"{label} cannot be a stock item: a billed cost goes "
                "on the invoice at quantity 1, which would sell one from "
                "stock. Nothing was saved.",
            )
        cleaned[key] = str(item.id)


def _left_as_it_was(db: Session, cleaned: dict, key: str, label: str):
    """A default account the request sends back unchanged that has been made
    inactive since it was chosen (#1449): it must not refuse the other
    settings on the page. The key comes out of the save, so the stored
    choice stays as it was (not dropped, not saved again), and the answer
    carries a sentence saying so. None when the value is new or the account
    is not an inactive one: the usual checks judge it."""
    from app.models.accounts import Account

    text = str(cleaned.get(key) or "").strip()
    if not text or text != (get_setting_raw(db, key) or "").strip():
        return None
    acct = db.get(Account, int(text)) if text.isdigit() else None
    if acct is None or acct.is_active is not False:
        return None
    del cleaned[key]
    return said(
        label + ": {} is inactive, so it was left as it was. Choose another "
        "account, or None.",
        acct.name,
    )


def _guard_deposit_accounts(db: Session, cleaned: dict) -> list[str]:
    """Make Deposits' default destination (#734) is "" or an active bank
    account from the chart, and so is every account on its destination
    list (#735, cleaned to a JSON list of ids). The default must be on the
    list, or the list empty; each saved value counts where the request
    leaves it out. Anything else is refused with a 422 before any setting
    is written.

    A default made inactive since it was saved, sent back unchanged, is
    left as it was and named in the sentence returned (#1449), and an
    account already on the saved list that has been made inactive since may
    stay on it: neither refuses the other settings. A request that newly
    chooses an inactive account is still refused."""
    import json

    notes = []
    note = _left_as_it_was(
        db, cleaned, "default_deposit_account_id", "Default deposit account"
    )
    if note:
        notes.append(note)
    if "default_deposit_account_id" in cleaned:
        value = cleaned["default_deposit_account_id"]
        if value:
            acct = _deposit_bank_account(db, value, "Default deposit account")
            cleaned["default_deposit_account_id"] = str(acct.id)
    if "deposit_account_ids" in cleaned:
        try:
            saved_list = {
                str(i)
                for i in json.loads(get_setting_raw(db, "deposit_account_ids") or "[]")
            }
        except (TypeError, ValueError):
            saved_list = set()
        for acct_id in json.loads(cleaned["deposit_account_ids"]):
            if str(acct_id) in saved_list and _is_inactive_account(db, acct_id):
                continue
            _deposit_bank_account(db, acct_id, "Deposit into these accounts")
    if "default_deposit_account_id" in cleaned or "deposit_account_ids" in cleaned:
        default = cleaned.get("default_deposit_account_id")
        if default is None:
            default = get_setting_raw(db, "default_deposit_account_id") or ""
        chosen = cleaned.get("deposit_account_ids")
        if chosen is None:
            chosen = get_setting_raw(db, "deposit_account_ids") or "[]"
        try:
            chosen_ids = {str(i) for i in json.loads(chosen)}
        except (TypeError, ValueError):
            chosen_ids = set()
        if default and chosen_ids and default not in chosen_ids:
            raise HTTPException(
                status_code=422,
                detail=(
                    "The default deposit account must be one of the accounts "
                    "under Deposit into these accounts, or that list must be "
                    "empty. Nothing was saved."
                ),
            )
    return notes


def _is_inactive_account(db: Session, acct_id) -> bool:
    from app.models.accounts import Account

    text = str(acct_id).strip()
    acct = db.get(Account, int(text)) if text.isdigit() else None
    return acct is not None and acct.is_active is False


def _guard_pay_from_account(db: Session, cleaned: dict) -> list[str]:
    """Pay Bills' default pay-from account (#1423) is "" or an account Pay
    Bills itself offers: one in the chart with a bank kind (a bank or a
    credit card account) and active. Anything else is refused with a 422
    before any setting is written. Stored as the account id.

    One made inactive since it was saved, sent back unchanged, is left as
    it was and named in the sentence returned (#1449), so it does not
    refuse the other settings; a request that newly chooses an inactive
    account is still refused."""
    from app.models.accounts import Account

    note = _left_as_it_was(
        db, cleaned, "default_pay_from_account_id", "Default pay-from account"
    )
    if note:
        return [note]
    if "default_pay_from_account_id" not in cleaned:
        return []
    text = str(cleaned["default_pay_from_account_id"] or "").strip()
    if not text:
        cleaned["default_pay_from_account_id"] = ""
        return []
    label = "Default pay-from account"
    acct = db.get(Account, int(text)) if text.isdigit() else None
    if acct is None:
        raise HTTPException(
            status_code=422,
            detail=said(
                label + ": no account {} in the chart. Nothing was saved.", text
            ),
        )
    if not acct.bank_kind:
        raise HTTPException(
            status_code=422,
            detail=said(
                label + " must be a bank or credit card account; {} is not "
                "one. Nothing was saved.",
                acct.name,
            ),
        )
    if acct.is_active is False:
        raise HTTPException(
            status_code=422,
            detail=said(label + ": {} is inactive. Nothing was saved.", acct.name),
        )
    cleaned["default_pay_from_account_id"] = str(acct.id)
    return []


def _guard_inventory_adjustment_account(db: Session, cleaned: dict) -> list[str]:
    """ "Inventory adjustments post to" (#1918) is "" (the rule that was
    always there) or an active expense or cost of goods sold account from
    the chart. Anything else (Accounts Receivable, Accounts Payable,
    Undeposited Funds, an inventory asset account, an inactive account) is
    refused with a 422 before any setting is written. Stored as the account
    id.

    A choice that no longer stands (the account made inactive, deleted or
    retyped since), sent back unchanged, is left as it was and named in the
    sentence returned, as a default account made inactive is (#1449): it
    does not refuse the other settings, and adjustments post as if none
    were chosen meanwhile."""
    from app.models.accounts import Account
    from app.services import inventory_service

    key = inventory_service.ADJUSTMENT_ACCOUNT_KEY
    label = inventory_service.ADJUSTMENT_ACCOUNT_LABEL
    if key not in cleaned:
        return []
    text = str(cleaned[key] or "").strip()
    if not text:
        cleaned[key] = ""
        return []
    acct = db.get(Account, int(text)) if text.isdigit() else None
    problem = inventory_service.adjustment_account_problem(acct)
    if not problem:
        cleaned[key] = str(acct.id)
        return []
    if text == (get_setting_raw(db, key) or "").strip():
        del cleaned[key]
        return [
            said(
                label + ": {}, so it was left as it was and adjustments post "
                "as if no account were chosen. Choose another account, or "
                "None.",
                problem,
            )
        ]
    if acct is None:
        problem = f"no account {text} in the chart"
    raise HTTPException(
        status_code=422,
        detail=said(
            label + ": {}. Choose an active expense or cost of goods sold "
            "account. Nothing was saved.",
            problem,
        ),
    )


def _clearing_off_warnings(db: Session, cleaned: dict) -> list[str]:
    """Turning a provider's clearing off while its clearing account still
    holds money is allowed, with a warning (#584): payouts stay available
    until the balance is zero, and new captures go straight to the bank side
    (Undeposited Funds)."""
    from app.services.payments.clearing import (
        DISPLAY_NAMES,
        PROVIDER_NAMES,
        clearing_balance,
        clearing_enabled_db,
    )

    warnings = []
    for provider in PROVIDER_NAMES:
        key = f"{provider}_clearing_enabled"
        if cleaned.get(key) == "false" and clearing_enabled_db(db, provider):
            held = clearing_balance(db, provider)
            if held > 0:
                warnings.append(
                    f"{DISPLAY_NAMES[provider]} Clearing still holds {held:,.2f}. "
                    "New payments now skip it, but you can keep recording "
                    "payouts until it is paid out."
                )
    return warnings


def _guard_features(db: Session, cleaned: dict) -> list[str]:
    """An area turned off by this save (#1320): refused with a 422 before
    any setting is written when it cannot be turned off now (a construction
    company's contractor areas; Foreign currencies while a document is in
    another currency), else what stays, for the answer to say. An area
    already off, sent off again by the form, is left alone."""
    if not any(key in cleaned for key in _features.DEFAULTS):
        return []
    try:
        return _features.check_turning_off(db, cleaned, get_all_settings(db))
    except ValueError as exc:
        raise HTTPException(
            status_code=422, detail=f"{exc} Nothing was saved."
        ) from None


def _logo_option_needs_its_logo(db: Session, cleaned: dict) -> None:
    """Show the company logo in SlowBooks Pro never stands on with no logo
    (2.32.0): a save that would leave it on with none (a form drawn before
    the logo was removed, a second window, a script, or one that clears the
    logo's path) stores it off, so a logo uploaded later shows only once an
    administrator turns it on again. Stored off rather than refused, so a
    page drawn before the removal still saves its other edits."""
    from app.services import company_logo, file_store

    path_key = "company_logo_path"
    for key in (company_logo.SETTING,):
        if key not in cleaned and path_key not in cleaned:
            continue
        on = cleaned.get(key)
        if on is None:
            on = get_setting_raw(db, key) or ""
        if on.strip() != "true":
            continue
        path = cleaned.get(path_key)
        if path is None:
            path = get_setting_raw(db, path_key)
        if file_store.logo_row(db, file_store.logo_id(path)) is None:
            cleaned[key] = "false"


def _app_icon_needs_its_picture(db: Session, cleaned: dict) -> None:
    """The app's icon never stands on a picture that is not there (2.33.0).

    A value that is empty stores the turtle, the default. A value the
    service does not recognize is refused with a 422 before any setting is
    written. A value that names a picture the company no longer has — a
    logo removed, an uploaded icon deleted — is stored as the turtle rather
    than refused, like the logo option, so a page drawn before the picture
    was removed still saves its other edits."""
    from app.services import app_icon, file_store

    if app_icon.SETTING not in cleaned and "company_logo_path" not in cleaned:
        return
    value = cleaned.get(app_icon.SETTING)
    if value is None:
        value = get_setting_raw(db, app_icon.SETTING) or ""
    value = value.strip()
    if value == "":
        cleaned[app_icon.SETTING] = app_icon.DEFAULT_CHOICE
        return
    if (
        app_icon.SETTING in cleaned
        and value not in app_icon.BUILTIN_STYLES
        and value != app_icon.COMPANY_LOGO
        and app_icon._CHOICE_RE.fullmatch(value) is None
    ):
        raise HTTPException(
            status_code=422,
            detail=(
                "app_icon must be turtle, turtle_dark, turtle_silhouette, "
                "turtle_santa, "
                "company_logo or an uploaded icon (custom:<id>). "
                "Nothing was saved."
            ),
        )
    style, file_id = app_icon.parse_choice(value)
    if style == app_icon.COMPANY_LOGO:
        path = cleaned.get("company_logo_path")
        if path is None:
            path = get_setting_raw(db, "company_logo_path")
        if file_store.logo_row(db, file_store.logo_id(path)) is None:
            cleaned[app_icon.SETTING] = app_icon.DEFAULT_CHOICE
    elif style == "custom":
        if file_store.app_icon_row(db, file_id) is None:
            cleaned[app_icon.SETTING] = app_icon.DEFAULT_CHOICE


@router.put("")
def update_settings(
    data: SettingsUpdate, request: Request, db: Session = Depends(get_db)
):
    # model_dump returns extras plus any declared fields. Still whitelisted
    # against DEFAULT_SETTINGS so unknown keys are silently dropped.
    #
    # For SECRET_KEYS: if the incoming value is the redaction placeholder,
    # skip the update. Otherwise the UI would round-trip the placeholder
    # back into storage and silently overwrite the real secret when the
    # operator edits any other setting without re-typing the password.
    _guard_closing_period(
        request,
        db,
        {k: v for k, v in data.model_dump().items() if k in DEFAULT_SETTINGS},
    )
    incoming = data.model_dump()
    if incoming.get("company_name"):
        from app.services.company_service import (
            _current_company_file,
            company_name_taken_by,
        )

        other = company_name_taken_by(
            incoming["company_name"], exclude_file=_current_company_file()
        )
        if other:
            raise HTTPException(
                status_code=409,
                detail=said(
                    "Another company file ({}) is already named '{}'. Choose "
                    "a name that tells the two apart.",
                    other,
                    incoming["company_name"].strip(),
                ),
            )
    # Check every value before writing any: one refused field must not leave
    # the others half-saved, and the person sees every problem at once.
    cleaned = {}
    problems = []
    for key, value in data.model_dump().items():
        if key not in DEFAULT_SETTINGS:
            continue
        if key in _OAUTH_MANAGED_KEYS:
            # set only by the sign-in routes above, never by a Save
            continue
        if key in FEED_STATE_KEYS:
            # a bank feed's own state, written only by the feed's routes
            continue
        if key == "email_auth":
            # any capitalization of a known method; anything else is refused
            try:
                value = clean_setting_value(key, value)
            except SettingValueError as exc:
                problems.append(str(exc))
                continue
            if value != "password":
                # a Save may switch back to the password; only a finished
                # sign-in sets Google or Microsoft
                continue
        allowed = ENUM_SETTINGS.get(key)
        if allowed is not None and value not in allowed:
            if key in EMPLOYER_SHARE_KEYS:
                raise HTTPException(status_code=422, detail=employer_share_refusal(key))
            raise HTTPException(
                status_code=422,
                detail=ENUM_REFUSALS.get(key)
                or (
                    f"{key} must be one of: "
                    + ", ".join(sorted(x for x in allowed if x))
                ),
            )
        if key in SECRET_KEYS and value == SECRET_PLACEHOLDER:
            continue
        try:
            cleaned[key] = clean_setting_value(key, value)
        except SettingValueError as exc:
            problems.append(str(exc))
    if not problems and (TEST_MODE_KEY in cleaned or TEST_ADDRESS_KEY in cleaned):
        # test mode on with no test address (#1556): every send would be
        # refused, so the save is refused too, naming the field
        refusal = email_test_refusal(
            {k: get_setting_raw(db, k) for k in (TEST_MODE_KEY, TEST_ADDRESS_KEY)},
            cleaned,
        )
        if refusal:
            problems.append(refusal)
    if not problems:
        # a period calendar, once set, stays as it was set (#1504)
        from app.services.fiscal_year import calendar_refusals

        problems += calendar_refusals(db, cleaned)
    if problems:
        raise HTTPException(
            status_code=422,
            # each problem keeps what was typed in it as typed (said)
            detail=Sentence(" ").join(problems) + " Nothing was saved.",
        )
    _guard_clearing_accounts(db, cleaned)
    _guard_payroll_accounts(db, cleaned)
    account_notes = _guard_deposit_accounts(db, cleaned)
    account_notes += _guard_pay_from_account(db, cleaned)
    account_notes += _guard_inventory_adjustment_account(db, cleaned)
    _guard_customer_deposit_accounts(db, cleaned)
    _guard_job_cost_items(db, cleaned)
    feature_notes = _guard_features(db, cleaned)
    # The "Taxed as" select is hidden for a non-LLC but the form still submits
    # its last value; drop a stale election so it never lingers (#488).
    if "llc_tax_election" in cleaned:
        effective_type = cleaned.get("entity_type")
        if effective_type is None:
            effective_type = get_setting_raw(db, "entity_type") or ""
        if effective_type != "llc":
            cleaned["llc_tax_election"] = ""
    _logo_option_needs_its_logo(db, cleaned)
    _app_icon_needs_its_picture(db, cleaned)
    clearing_warnings = _clearing_off_warnings(db, cleaned)
    # The open window's words and sidebar follow the company type at the
    # next start (the window that changes it reloads itself): a save from
    # elsewhere, an agent or a script, is told so in a sentence (#828).
    type_before = get_setting_raw(db, "company_type") or "business"
    holds_before = get_setting_raw(db, "program_payment_holds") == "true"
    entity_saved = "entity_type" in cleaned or "llc_tax_election" in cleaned
    entity_before = entity_info(get_all_settings(db)) if entity_saved else None
    for key, value in cleaned.items():
        set_setting(db, key, value)
    # Turning on the holds from the paperwork (#1569) holds every open
    # Sub's bill a fact stands for, now, rather than at the next payment.
    # The save's answer says what that did (P12-1): how many open bills
    # were put on hold and their total, or that none needed one.
    program_held = []
    holds_turned_on = (
        cleaned.get("program_payment_holds") == "true" and not holds_before
    )
    if holds_turned_on:
        from app.services import program_holds

        db.flush()
        program_held = program_holds.place_everywhere(db)
        holds_note = program_holds.placed_note(program_held)
    # The equity accounts follow a newly chosen entity type while the chart
    # is still the untouched seed and nothing has posted (#488 step 2); the
    # answer says what happened either way.
    equity = None
    if entity_saved:
        from app.seed.chart_of_accounts import equity_family
        from app.services.entity_equity import apply_entity_equity

        db.flush()
        equity = apply_entity_equity(db, entity_info(get_all_settings(db)))
        # The page sends the entity type with every save. That the equity
        # accounts were left as they are is said when the choice moves the
        # company to another set of them, not at each save after (round 13).
        if equity["note"] and equity["family"] == equity_family(
            entity_before.get("return_form")
        ):
            equity["note"] = ""
    db.commit()
    if "company_name" in incoming:
        from app.services.company_service import sync_manifest_name

        sync_manifest_name(incoming.get("company_name"))
    result = _with_entity(db)
    if equity is not None:
        result["entity_equity"] = equity
    if clearing_warnings:
        result["clearing_warnings"] = clearing_warnings
    if feature_notes:
        result["feature_notes"] = feature_notes
    if account_notes:
        result["account_notes"] = account_notes
    if holds_turned_on:
        result["program_holds_placed"] = len(program_held)
        result["program_holds_total"] = str(program_holds.held_total(program_held))
        result["program_holds_note"] = holds_note
    type_after = cleaned.get("company_type", type_before) or "business"
    if type_after != type_before:
        result["restart_note"] = COMPANY_TYPE_RESTART_NOTE.format(
            kind=COMPANY_TYPE_WORDS.get(type_after, type_after)
        )
    return result


@router.post("/test-email")
def test_email(request: Request, db: Session = Depends(get_db)):
    """Feature 8: Send a test email to verify SMTP settings."""
    settings = get_all_settings(db)
    if not settings.get("smtp_host"):
        raise HTTPException(status_code=400, detail="SMTP not configured")
    try:
        from app.services.email_service import send_email

        sent = send_email(
            db=db,
            to_email=settings.get("smtp_from_email") or settings.get("smtp_user", ""),
            subject=f"{PRODUCT_NAME} — Test Email",
            html_body=f"<p>This is a test email from {PRODUCT_NAME}. SMTP is configured correctly.</p>",
            entity_type="settings_test",
        )
        if not sent:
            # send_email() swallows the SMTP error and logs it; the answer
            # says the reason itself (#447): the sentence and, Test Email
            # being an administrator's, the mail server's reply as it was
            # received, read through the one reader of the log
            from app.routes._roles import reads_mail_server_words
            from app.services.email_errors import failed_test_email_detail

            detail = failed_test_email_detail(
                db, reads_mail_server_words(request), settings.get("smtp_host", "")
            )
            raise HTTPException(status_code=502, detail=detail)
        from app.services.email_errors import sent_answer

        # with a note when the server refused a copy (an Always CC or
        # Always BCC address it does not take)
        return sent_answer(db, "settings_test", None)
    except HTTPException:
        # Don't let the catch-all below rewrite our own 502 into a 500.
        raise
    except Exception:
        # A failure before send_email ran (never SMTP, which it catches): log
        # the traceback and point at the list without echoing internals.
        logger.exception("Test email failed")
        raise HTTPException(
            status_code=500,
            detail=(
                "Email failed — see Settings → Email (SMTP) → Recent sends "
                "for the reason."
            ),
        )


# ----- Sign in with Google or Microsoft for outgoing email -------------------


def _oauth_company_key() -> str:
    from app import database

    return database.served_company() or database.started_company_file() or ""


def _oauth_refusal(exc):
    # our own sentence only; never the provider's words
    code = 502 if exc.kind in ("network", "other") else 400
    return HTTPException(
        status_code=code, detail={"kind": exc.kind, "message": exc.sentence()}
    )


class EmailOAuthStart(StrictModel):
    provider: str = Field(max_length=20)
    client_id: str = Field("", max_length=300)
    client_secret: str = Field("", max_length=300)
    tenant: str = Field("", max_length=255)
    login_hint: str = Field("", max_length=254)


class EmailOAuthFinish(StrictModel):
    pasted: str = Field(max_length=4000)


class EmailOAuthCheck(StrictModel):
    provider: str = Field(max_length=20)
    client_id: str = Field("", max_length=300)
    client_secret: str = Field("", max_length=300)
    tenant: str = Field("", max_length=255)


@router.get("/email-oauth/status", dependencies=[Depends(require_admin)])
def email_oauth_status(db: Session = Depends(get_db)):
    """Where the outgoing-email sign-in stands for Settings → Email. A safe
    summary: no token, code, verifier, state or secret is ever in it."""
    return email_oauth.status(db)


@router.post("/email-oauth/check", dependencies=[Depends(require_admin)])
def email_oauth_check(body: EmailOAuthCheck):
    """Check a client ID, tenant or secret against the provider's shape
    before a sign-in is started. Each answer is a plain sentence or None;
    only the fields the request fills in are checked."""
    provider = body.provider
    if provider not in (email_oauth.GOOGLE, email_oauth.MICROSOFT):
        raise HTTPException(
            status_code=422, detail="provider must be google or microsoft"
        )
    client_id = (
        email_oauth.check_client_id(provider, body.client_id)
        if body.client_id
        else None
    )
    tenant = (
        email_oauth.check_tenant(body.tenant)
        if provider == email_oauth.MICROSOFT and body.tenant
        else None
    )
    client_secret = (
        email_oauth.check_client_secret(body.client_secret)
        if provider == email_oauth.GOOGLE
        and body.client_secret
        and body.client_secret != SECRET_PLACEHOLDER
        else None
    )
    return {
        "client_id": client_id,
        "tenant": tenant,
        "client_secret": client_secret,
    }


@router.post("/email-oauth/start", dependencies=[Depends(require_admin)])
def email_oauth_start(body: EmailOAuthStart, db: Session = Depends(get_db)):
    """Begin a sign-in: the answer says what the user must do — open Google's
    address, or type Microsoft's code at microsoft.com/devicelogin. A secret
    sent back as the placeholder keeps the saved one."""
    client_secret = body.client_secret
    if client_secret == SECRET_PLACEHOLDER:
        client_secret = ""
    try:
        result = email_oauth.start(
            db,
            body.provider,
            body.client_id,
            client_secret,
            body.tenant,
            body.login_hint,
        )
    except email_oauth.OAuthError as exc:
        raise _oauth_refusal(exc) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None
    for key in ("device_code", "verifier", "state"):
        result.pop(key, None)
    return result


@router.post("/email-oauth/finish", dependencies=[Depends(require_admin)])
def email_oauth_finish(body: EmailOAuthFinish, db: Session = Depends(get_db)):
    """Finish a Google sign-in from the redirect address the user pasted
    back from the browser."""
    try:
        return email_oauth.finish_google(db, body.pasted, _oauth_company_key())
    except email_oauth.OAuthError as exc:
        raise _oauth_refusal(exc) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.post("/email-oauth/poll", dependencies=[Depends(require_admin)])
def email_oauth_poll(db: Session = Depends(get_db)):
    """Ask Microsoft whether a device-code sign-in is finished; called
    between the user typing the code and Microsoft accepting it."""
    try:
        return email_oauth.poll_microsoft(db, _oauth_company_key())
    except email_oauth.OAuthError as exc:
        raise _oauth_refusal(exc) from None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from None


@router.post("/email-oauth/cancel", dependencies=[Depends(require_admin)])
def email_oauth_cancel(db: Session = Depends(get_db)):
    """Drop a sign-in that was started and not finished."""
    email_oauth.cancel(db, _oauth_company_key())
    return {"ok": True}


@router.post("/email-oauth/disconnect", dependencies=[Depends(require_admin)])
def email_oauth_disconnect(db: Session = Depends(get_db)):
    """Forget the sign-in; the client ID, tenant and secret stay for the
    next one."""
    email_oauth.disconnect(db, _oauth_company_key())
    return email_oauth.status(db)


# ----- a bank account's check details (#739) --------------------------------

_FRACTIONAL = re.compile(r"[0-9][0-9 /-]*")
_ON_US = re.compile(r"[0-9][0-9-]*")


class BankCheckDetailsIn(StrictModel):
    """What blank check stock prints for a bank account. Each field left out
    keeps what is saved; `account_number` "" clears it."""

    bank_name: str = Field(default="", max_length=100)
    bank_city_state: str = Field(default="", max_length=100)
    fractional_routing: str = Field(default="", max_length=30)
    routing_number: str = Field(default="", max_length=9)
    account_number: str = Field(default="", max_length=17)

    @field_validator("*", mode="before")
    @classmethod
    def _strip(cls, value):
        return value.strip() if isinstance(value, str) else value

    @field_validator("routing_number")
    @classmethod
    def _aba(cls, value):
        if value and not validate_routing_number(value):
            raise ValueError(
                "The routing number is the bank's 9-digit ABA routing number, "
                "as printed at the left of the MICR line of a check."
            )
        return value

    @field_validator("account_number")
    @classmethod
    def _on_us(cls, value):
        if value and not _ON_US.fullmatch(value):
            raise ValueError(
                "The account number is digits, with dashes where the bank "
                "prints them, up to 17 characters."
            )
        return value

    @field_validator("fractional_routing")
    @classmethod
    def _fraction(cls, value):
        if value and not _FRACTIONAL.fullmatch(value):
            raise ValueError(
                "The fractional routing number is digits, dashes and a "
                "slash, like 70-1234/719."
            )
        return value


def _check_bank_account(db: Session, account_id: int):
    from app.routes.checks import _bank_account

    return _bank_account(db, account_id)


@router.get("/check-bank-details/{account_id}")
def get_bank_check_details(account_id: int, db: Session = Depends(get_db)):
    """A bank account's details for blank check stock (#739); the account
    number reads as its last four. Under /api/settings so writing them is
    an administrator's, as the rest of check printing's setup is."""
    _check_bank_account(db, account_id)
    return bank_check_details.describe(db, account_id)


@router.put("/check-bank-details/{account_id}")
def put_bank_check_details(
    account_id: int, data: BankCheckDetailsIn, db: Session = Depends(get_db)
):
    """Save a bank account's details for blank check stock (#739)."""
    _check_bank_account(db, account_id)
    return bank_check_details.save(db, account_id, data.model_dump(exclude_unset=True))


# ----- the deposit slip layout as a file (#1010) ----------------------------


@router.get("/deposit-slip-layout-file")
def download_deposit_slip_layout_file(
    request: Request,
    deposit_slip_layout: str | None = None,
    deposit_slip_nudge_x_in: str | None = None,
    deposit_slip_nudge_y_in: str | None = None,
    db: Session = Depends(get_db),
):
    """The deposit slip layout and nudges as a file to keep and load back
    (#1010): JSON naming its format and version, every figure written out.

    The Settings page passes the form's current (unsaved) layout and nudges,
    each checked the way saving it would be, as the test slip does; any left
    out reads the saved setting. Nothing is stored."""
    from app.services.request_utils import content_disposition
    from app.services.settings_service import (
        DEPOSIT_SLIP_FILE_NAME,
        deposit_slip_layout_file,
    )

    company = dict(get_all_settings(db))
    for key, value in (
        ("deposit_slip_layout", deposit_slip_layout),
        ("deposit_slip_nudge_x_in", deposit_slip_nudge_x_in),
        ("deposit_slip_nudge_y_in", deposit_slip_nudge_y_in),
    ):
        if value is not None:
            try:
                company[key] = clean_setting_value(key, value)
            except SettingValueError as exc:
                raise HTTPException(status_code=422, detail=str(exc))
    # the desktop app's web view takes an "attachment" answer to the page's
    # own fetch() for a download of its own; the page saves the file
    desktop = request.headers.get("X-Slowbooks-Desktop")
    return Response(
        content=deposit_slip_layout_file(company),
        media_type="application/json",
        headers={
            "Content-Disposition": content_disposition(
                DEPOSIT_SLIP_FILE_NAME, "inline" if desktop else "attachment"
            )
        },
    )


@router.post("/deposit-slip-layout-file")
async def read_deposit_slip_layout_file_upload(file: UploadFile = File(...)):
    """Reads a deposit slip layout file (#1010) and answers the settings it
    holds, {deposit_slip_layout, deposit_slip_nudge_x_in,
    deposit_slip_nudge_y_in}, each as Save Settings would store it, for the
    Settings page to fill its form with. Nothing is stored: the layout takes
    effect when the form is saved. A file that is too large, is not a layout
    file, carries a key the format does not have, or holds a value Save
    Settings would refuse is a 422 saying why. An administrator's, as the
    settings it fills are."""
    from app.services.settings_service import (
        DEPOSIT_SLIP_FILE_MAX_BYTES,
        read_deposit_slip_layout_file,
    )

    # one byte past the cap is enough to say it is too large
    data = await file.read(DEPOSIT_SLIP_FILE_MAX_BYTES + 1)
    try:
        return read_deposit_slip_layout_file(data)
    except SettingValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))
