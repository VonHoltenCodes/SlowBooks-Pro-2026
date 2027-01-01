"""Shared helpers for reading and writing Settings rows.

Extracted here so multiple routers can import them without creating
cross-router dependencies or violating the "don't import private _functions
from other modules" convention.
"""

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from sqlalchemy.orm import Session

from app.models.settings import Settings, DEFAULT_SETTINGS
from cryptography.fernet import InvalidToken

from app.services.crypto import decrypt_value, encrypt_value, is_encrypted, is_readable
from app.services import item_custom_fields as _item_custom_fields
from app.services import statements_pack as _statements_pack
from app.services.terminology import said

_SENSITIVE_KEYS = frozenset(
    {
        "auth_password_hash",
        "session_secret",
        # which company a sign-in belongs to (app/services/auth.py)
        "company_session_id",
        # the restore a sign-in's users are from (app/services/auth.py)
        "sign_in_restore_mark",
        # the firm profile a company belongs to (app/services/firm_users.py)
        "firm_id",
    }
)

# What a bank feed keeps for itself between syncs: the accounts it last saw
# at the bank (their names, last four digits and balances), which of them is
# which bank account here, and where each left off. These are no one's
# setting. The feed's own routes read them and answer what its page shows;
# the settings answer leaves them out (it goes to every role, to API tokens
# and to email templates), a Save never writes them, and an accountant's
# copy does not carry them.
FEED_STATE_KEYS = frozenset(
    {
        "simplefin_accounts_cache",
        "simplefin_account_map",
        "simplefin_reversed",
        "simplefin_feed_last_sync",
        "mercury_accounts_cache",
        "mercury_account_map",
        "ledgersync_accounts_cache",
        "ledgersync_account_map",
        "ledgersync_sync_marks",
        "ledgersync_document_map",
        "ledgersync_client_id",
        "ledgersync_client_name",
    }
)

# Of those, what came from the bank: account names, last four digits and
# balances, and the id LedgerSync knows this company by. The audit log says
# one of these changed and never to what. (Which account is mapped to which
# stays in the log in full: that is a person's choice, and who made it is
# what the log is for.)
FEED_SEEN_KEYS = frozenset(
    {
        "simplefin_accounts_cache",
        "mercury_accounts_cache",
        "ledgersync_accounts_cache",
        "ledgersync_client_id",
    }
)

# Credentials that must be Fernet-encrypted at rest (fernet:v1: prefix).
# Redaction-on-read (routes/settings SECRET_KEYS) hides these from the
# API; this set hides them from the database file itself. AI provider
# keys are handled by analytics.py with the same crypto primitives;
# auth_password_hash is argon2 (already non-reversible).
ENCRYPTED_SETTINGS_KEYS = frozenset(
    {
        "closing_date_password",
        "smtp_password",
        "stripe_secret_key",
        "stripe_webhook_secret",
        "stripe_invoicing_key",
        "paypal_client_secret",
        "square_access_token",
        "square_webhook_signature_key",
        "simplefin_access_url",
        "mercury_api_token",
        "mercury_webhook_secret",
        "ledgersync_client_token",
        # the bank account an ACH file debits (discussion #211)
        "ach_company_account",
        # Sign in with Google or Microsoft for outgoing email (email_oauth.py)
        "email_oauth_client_secret",
        "email_oauth_refresh_token",
        "email_oauth_pending",
    }
)


# The settings of the QuickBooks Online connector, retired in 2.23.2
# (services/qbo_common.py says why): an Intuit app's credentials and the
# tokens of a connection, with no reader left. A company file that holds
# them is cleaned on the first start after upgrading.
RETIRED_SETTINGS_KEYS = (
    "qbo_enabled",
    "qbo_client_id",
    "qbo_client_secret",
    "qbo_redirect_uri",
    "qbo_environment",
    "qbo_access_token",
    "qbo_refresh_token",
    "qbo_realm_id",
    "qbo_token_expires_at",
    "qbo_oauth_state",
)


def remove_retired_settings(db: Session) -> int:
    """Delete the rows of RETIRED_SETTINGS_KEYS; the number removed."""
    rows = db.query(Settings).filter(Settings.key.in_(RETIRED_SETTINGS_KEYS)).all()
    for row in rows:
        db.delete(row)
    if rows:
        db.commit()
    return len(rows)


SECRET_PLACEHOLDER = "********"


def redact_secrets(settings: dict) -> dict:
    """A copy of the settings with every credential replaced.

    GHSA-c3v4-f43f-4wqm. `get_all_settings()` decrypts on the way out, and
    anything handed the result can read a live credential. `GET /api/settings`
    redacts for every role including admin, so the intent has always been that
    these values do not leave the server — but an editable email template
    rendered against the raw dict walks straight around that, and Jinja's
    sandbox is no help because `company` is a plain dict and reading a key
    from it is an ordinary permitted operation.

    It lives here, beside `ENCRYPTED_SETTINGS_KEYS`, so a credential added
    later is redacted by the same act that encrypts it. Two lists in two files
    is how they drift.
    """
    return {
        k: (SECRET_PLACEHOLDER if k in ENCRYPTED_SETTINGS_KEYS and v else v)
        for k, v in settings.items()
    }


def _maybe_decrypt(key: str, value):
    if key in ENCRYPTED_SETTINGS_KEYS and value:
        try:
            return decrypt_value(value)
        except (InvalidToken, ValueError):
            # Saved under a settings key this install no longer has (a
            # Docker container recreated without its key did this). Read as
            # not set: every use of these fails closed (a webhook with no
            # secret is refused, a closing date with no password refuses
            # changes), and Settings names it to be entered again. Raising
            # here failed every page that reads the settings.
            return ""
    return value


def unreadable_secret_keys(db: Session) -> list[str]:
    """The settings saved encrypted that no key here decrypts: they read as
    not set until someone enters them again."""
    rows = db.query(Settings).filter(Settings.value.like("fernet:%")).all()
    return sorted(r.key for r in rows if not is_readable(r.value))


def get_all_settings(db: Session) -> dict:
    """Return all settings as a dict, merging DB rows over DEFAULT_SETTINGS.

    Sensitive keys (password hashes, secrets) are excluded from the result,
    and so are the records of the accounts the app posts to on its own
    (system_accounts.py, #1432): ids of this company's own, no one's setting.
    What a bank feed keeps for itself (FEED_STATE_KEYS) is left out too:
    read it with `get_setting_raw`.
    """
    from app.services.system_accounts import SETTING_PREFIX

    rows = db.query(Settings).all()
    result = dict(DEFAULT_SETTINGS)
    for row in rows:
        if row.key not in _SENSITIVE_KEYS and not row.key.startswith(SETTING_PREFIX):
            result[row.key] = _maybe_decrypt(row.key, row.value)
    for key in FEED_STATE_KEYS:
        result.pop(key, None)
    result["company_type"] = _company_type(result.get("company_type"))
    return result


def get_setting_raw(db: Session, key: str) -> str | None:
    """Return a single setting value by key (including sensitive keys)."""
    row = db.query(Settings).filter(Settings.key == key).first()
    value = _maybe_decrypt(key, row.value) if row else None
    return _company_type(value) if key == "company_type" else value


def _company_type(stored: str | None) -> str | None:
    from app.services.company_type import STORED_AS

    return STORED_AS.get(stored, stored)


def set_setting(db: Session, key: str, value: str) -> None:
    """Upsert a single setting row (caller must db.commit())."""
    if key in ENCRYPTED_SETTINGS_KEYS and value and not is_encrypted(value):
        value = encrypt_value(value)
    # A row added earlier in this session and not yet flushed is the row to
    # update: the session doesn't autoflush, so the query below can't see
    # it, and a second insert broke the commit on the unique key (2.22.1
    # gate round 3, W-3 / NEW-55: the first key saved over a pre-2.22.1 AI
    # key was a 500, its provider written twice in one save).
    row = (
        next((o for o in db.new if isinstance(o, Settings) and o.key == key), None)
        or db.query(Settings).filter(Settings.key == key).first()
    )
    if row:
        row.value = value
    else:
        row = Settings(key=key, value=value)
        db.add(row)
    if key == "closing_date":
        from app.services.cash_filing import closing_date_moved

        closing_date_moved(db)


def upgrade_plaintext_secrets(db: Session) -> int:
    """One-shot at-rest upgrade: encrypt any legacy plaintext secret rows.

    Called at startup so existing installs close the gap on their first
    boot after upgrading. Returns how many rows were upgraded. Never
    raises — a failed upgrade must not block the app from serving.
    """
    upgraded = 0
    try:
        rows = (
            db.query(Settings)
            .filter(Settings.key.in_(list(ENCRYPTED_SETTINGS_KEYS)))
            .all()
        )
        for row in rows:
            if row.value and not is_encrypted(row.value):
                row.value = encrypt_value(row.value)
                upgraded += 1
        if upgraded:
            db.commit()
    except Exception:
        db.rollback()
    return upgraded


# Settings a person types a number or a date into. Every other setting is
# free text (or an enum, checked by the route). Before these were checked, a
# default tax rate of 150 or -5 and a next invoice number of "abc" all
# answered "Settings saved" — and then every new invoice was refused with a
# validator message about fractions (explore 2.17.3, skytech M4 / macbase1
# F4). A value that cannot work is refused here, where it was typed, in the
# words of the field it was typed into.
_PERCENT_SETTINGS = {
    "default_tax_rate": "Default tax rate",
    "late_fee_rate": "Late fee rate",
    "use_tax_rate": "Use tax rate",
    "estimate_default_markup_pct": "Default markup",
    "job_cost_markup_pct": "Default markup on job costs",
}
# A percent setting whose top is not 100: a markup on cost may be more.
_PERCENT_MAX = {
    "estimate_default_markup_pct": Decimal("1000"),
    "job_cost_markup_pct": Decimal("999.9999"),
}
# A document keeps its tax rate to four places of a percent (New York
# City's 8.875%, 7.0625%), so the default that fills it in can have no more.
_FOUR_PLACE_PERCENTS = {
    "default_tax_rate",
    "use_tax_rate",
    "estimate_default_markup_pct",
    "job_cost_markup_pct",
}
# Percents whose empty value means "follow another setting", kept empty.
_BLANK_IS_DEFAULT = {
    "use_tax_rate",
    "estimate_default_markup_pct",
    "job_cost_markup_pct",
}
# key -> (label, smallest allowed, largest allowed or None)
_WHOLE_NUMBER_SETTINGS = {
    "invoice_next_number": ("Next invoice number", 1, None),
    "estimate_next_number": ("Next estimate number", 1, None),
    "late_fee_grace_days": ("Grace days", 0, None),
    "smtp_port": ("SMTP port", 1, 65535),
    "warn_date_past_days": ("Days in the past", 1, 3650),
    "warn_date_future_days": ("Days in the future", 1, 3650),
    # emailed pay stubs (#1950): 0 sends a scheduled run on its pay date
    "pay_stub_email_days_before": ("Days before the pay date", 0, 14),
}
# Document counters keep the zeros typed in front: "0001" numbers invoices
# 0001, 0002 ... ("INV-0001" style), where "1" numbers them 1, 2 ...
_KEEP_TYPED_DIGITS = {"invoice_next_number", "estimate_next_number"}
# Hours on a new pay run (#1966): a number of hours to two places, or
# empty, which is kept empty (the Hours box then starts empty). 744 is the
# hours in the longest month.
PAY_RUN_HOURS_KEY = "pay_run_default_hours"
PAY_RUN_HOURS_MAX = Decimal("744")
# A closing date that does not parse used to be stored as typed, and then
# read as "no closing date" — the lock silently off.
_DATE_SETTINGS = {"closing_date": "Closing date"}

# A check-alignment nudge in inches (#440): a small shift of the check
# portion so the values land on pre-printed stock. Kept to a half inch each
# way, two decimal places (0.01in steps), stored as a decimal string.
_INCH_NUDGE_SETTINGS = {
    "check_nudge_x_in": "Horizontal nudge",
    "check_nudge_y_in": "Vertical nudge",
    # the deposit slip on pre-printed stock (#798): the whole slip's shift
    "deposit_slip_nudge_x_in": "Deposit slip left/right nudge",
    "deposit_slip_nudge_y_in": "Deposit slip up/down nudge",
}
_NUDGE_LIMIT = Decimal("0.5")

# The check face's per-field layout (#749): pre-printed stock is not
# universal, so each value the face prints can be moved, sized and bolded on
# its own, on top of the whole-face nudge. Stored as one JSON object,
# check_field_layout, keyed by field, each holding only what differs from
# today's face: "x" / "y" (inches, positive = right / down, -1 to 1 in 0.01
# steps), "size" (points, 6 to 18, one decimal place) and "bold" (true or
# false). "" (the default) is today's layout. {field: label}
CHECK_LAYOUT_FIELDS = {
    "payee": "Payee",
    "payee_address": "Payee address",
    "date": "Date",
    "amount": "Amount in figures",
    "amount_words": "Amount in words",
    "memo": "Memo",
}
CHECK_LAYOUT_OFFSET_LIMIT = Decimal("1")
CHECK_LAYOUT_SIZE_MIN = Decimal("6")
CHECK_LAYOUT_SIZE_MAX = Decimal("18")

# The deposit slip on pre-printed stock (#798): a bank's deposit slip
# already carries its labels, its boxes and the MICR line, so SlowBooks
# prints only the figures, each where the company's slip has its box. Kept
# as one JSON object, deposit_slip_layout, keyed by field, each holding only
# what differs from DEPOSIT_SLIP_DEFAULTS: "x" / "y" (inches from the slip's
# top-left, 0 to 11, 0.01 steps; x is where a text field starts and where an
# amount ends, so the cents line up), "size" (points, 6 to 18) and "show"
# (false leaves the field off). check_lines holds how many checks the slip
# lists ("count", 1 to 30) and how far apart its lines are ("spacing", 0.1 to
# 1 inch); check_number and check_amount place the first line. office_copy
# (#1010) prints every figure a second time on the same sheet, for the
# slip's office copy: "show" (off by default) and "x" / "y", inches the copy
# sits right of and below the slip's own figures (-11 to 11, 0.01 steps).
# {field: label}
DEPOSIT_SLIP_FIELDS = {
    "date": "Date",
    "account": "Account",
    "cash": "Cash",
    "check_number": "Check number (first line)",
    "check_amount": "Check amount (first line)",
    "checks_subtotal": "Checks subtotal",
    "total": "Total",
}
# the amounts, placed by where they end
DEPOSIT_SLIP_AMOUNTS = frozenset({"cash", "check_amount", "checks_subtotal", "total"})
DEPOSIT_SLIP_LINES_LABEL = "Check lines"
# A generic business slip, three and a half inches tall at the top of the
# sheet: a starting point to adjust, not any one bank's.
DEPOSIT_SLIP_DEFAULTS = {
    "date": {"x": 1.0, "y": 0.9, "size": 10, "show": True},
    "account": {"x": 1.0, "y": 0.55, "size": 10, "show": True},
    "cash": {"x": 7.9, "y": 0.55, "size": 10, "show": True},
    "check_number": {"x": 4.9, "y": 0.85, "size": 10, "show": True},
    "check_amount": {"x": 7.9, "y": 0.85, "size": 10, "show": True},
    "checks_subtotal": {"x": 7.9, "y": 2.9, "size": 10, "show": True},
    "total": {"x": 7.9, "y": 3.2, "size": 10, "show": True},
    "check_lines": {"count": 8, "spacing": 0.25},
    # off: a slip whose office copy is a carbon, or that has none, prints
    # each figure once; on, a copy one slip's height below is a start
    "office_copy": {"show": False, "x": 0, "y": 3.5},
}
DEPOSIT_SLIP_OFFICE_COPY_LABEL = "Office copy"
DEPOSIT_SLIP_OFFICE_OFFSET_MAX = Decimal("11")
DEPOSIT_SLIP_POSITION_MAX = Decimal("11")
DEPOSIT_SLIP_LINES_MAX = 30
DEPOSIT_SLIP_SPACING_MIN = Decimal("0.1")
DEPOSIT_SLIP_SPACING_MAX = Decimal("1")

_DIGITS = re.compile(r"[0-9]+")
# The two identifiers a bank prints on its ACH origination sheet: what the
# bank assigned, letters or digits, in 10-character fields (nacha_export).
# The company account number is stored as typed; the file's field takes 17
# characters of it.
_ACH_ID_SETTINGS = {
    "ach_immediate_origin": "Immediate origin",
    "ach_company_id": "Company identification",
}
_ALNUM = re.compile(r"[0-9A-Za-z]+")

# Free-text settings with a length cap (#415): a pasted block would run off
# the page it prints on. {key: (label, max_chars)}.
_MAX_LENGTH_SETTINGS = {
    "giving_statement_footer": ("Giving statement footer", 500),
}
# ...and a line cap: the footer prints in the statement's bottom margin, which
# holds six 8pt lines inside the printable area (#426 review: a 14-line
# footer of 140 characters overprinted the last gift row and ran off the
# page). A line longer than fits across the page wraps, so each started
# FOOTER_LINE_CHARS characters of a line count as a line.
# {key: (label, max_lines)}
FOOTER_MAX_LINES = 6
FOOTER_LINE_CHARS = 90
_MAX_LINE_SETTINGS = {
    "giving_statement_footer": ("Giving statement footer", FOOTER_MAX_LINES),
}


def printed_lines(text: str, width: int = FOOTER_LINE_CHARS) -> int:
    """How many lines ``text`` takes on the page: one per typed line, more
    for a line that wraps."""
    if not text:
        return 0
    return sum(max(1, -(-len(line.rstrip()) // width)) for line in text.splitlines())


class SettingValueError(ValueError):
    """A setting value a person has to correct; str() is the sentence to
    show them."""


_ADDRESS_LIST_SETTINGS = {
    "smtp_always_cc": "Always CC",
    "smtp_always_bcc": "Always BCC",
}


# Test mode for outgoing email (#1556): the switch and the one address every
# email goes to while it is on.
TEST_MODE_KEY = "email_safe_mode_enabled"
TEST_ADDRESS_KEY = "email_safe_mode_redirect_to"
TEST_ADDRESS_LABEL = "Test address"
TEST_ADDRESS_NEEDED = (
    "Test address: type the address every email goes to while Send all "
    "email to a test address is on."
)


def _clean_test_address(text: str) -> str:
    """The test address as stored: one bare address, or "" for none."""
    from app.services.email_service import MAX_ADDRESS_LENGTH, parse_addresses

    if not text:
        return ""
    kept, rejected = parse_addresses(text)
    if rejected:
        raise SettingValueError(
            said(TEST_ADDRESS_LABEL + ": not an email address: {}.", text)
        )
    if len(kept) != 1:
        raise SettingValueError(f"{TEST_ADDRESS_LABEL}: one email address only.")
    if len(kept[0]) > MAX_ADDRESS_LENGTH:
        raise SettingValueError(
            f"{TEST_ADDRESS_LABEL} is too long: an email address is at most "
            f"{MAX_ADDRESS_LENGTH} characters."
        )
    return kept[0]


def email_test_refusal(saved: dict, cleaned: dict) -> str:
    """The sentence refusing a save that leaves test mode on with no test
    address, else "". `saved` holds the values the save does not change.
    The send refuses as well (email_service); this says so at Save."""
    on = cleaned.get(TEST_MODE_KEY, saved.get(TEST_MODE_KEY)) or ""
    address = cleaned.get(TEST_ADDRESS_KEY, saved.get(TEST_ADDRESS_KEY)) or ""
    if on.strip().lower() != "true":
        return ""
    try:
        if _clean_test_address(address.strip()):
            return ""
    except SettingValueError:
        pass
    return TEST_ADDRESS_NEEDED


_DEPOSIT_IDS_WANTED = (
    "Deposit into these accounts must be a list of bank account ids, "
    "such as [1, 2], or [] for every bank account."
)
# Customer deposits and retainers (#1237): the liability accounts Record
# Payment offers in Deposit To, as the same kind of list
_CUSTOMER_DEPOSIT_IDS_WANTED = (
    "Customer deposits and retainers must be a list of liability account "
    "ids, such as [12], or [] for none."
)


def _clean_deposit_account_ids(
    value, text: str, wanted: str = _DEPOSIT_IDS_WANTED
) -> str:
    """Make Deposits' destination list (#735) as stored: a JSON list of
    account ids, each once, in id order; "[]" for every bank account. The
    API may send the list itself or its JSON text; an empty value is the
    empty list. Whether each id is a bank account in the chart is checked
    by the settings route, which has the database."""
    import json

    if isinstance(value, (list, tuple)):
        items = list(value)
    elif text == "":
        items = []
    else:
        try:
            items = json.loads(text)
        except ValueError:
            items = None
    if not isinstance(items, list):
        raise SettingValueError(wanted)
    ids = set()
    for item in items:
        if isinstance(item, bool):
            raise SettingValueError(wanted)
        if isinstance(item, int):
            ids.add(item)
        elif isinstance(item, str) and _DIGITS.fullmatch(item.strip()):
            ids.add(int(item.strip()))
        else:
            raise SettingValueError(wanted)
    return json.dumps(sorted(ids))


def _layout_number(value):
    """A number typed or sent for a layout attribute, as a Decimal; None
    for blank (today's value); False for anything that is not a number."""
    if value is None or isinstance(value, bool):
        return None if value is None else False
    text = str(value).strip()
    if text == "":
        return None
    try:
        number = Decimal(text)
    except InvalidOperation:
        return False
    return number if number.is_finite() else False


def _json_number(number: Decimal):
    return int(number) if number == number.to_integral_value() else float(number)


def _clean_check_field_layout(value, text: str) -> str:
    """check_field_layout (#749) as stored: compact JSON with each field's
    attributes that differ from today's face, or "" for none. The API may
    send the object itself or its JSON text. Every field and attribute is
    checked; the first problem of each field is named."""
    import json

    if isinstance(value, dict):
        layout = value
    elif text == "":
        return ""
    else:
        try:
            layout = json.loads(text)
        except ValueError:
            layout = None
    if not isinstance(layout, dict):
        raise SettingValueError(
            "Check field layout must be an object of fields, such as "
            '{"date": {"x": -0.2, "size": 12, "bold": true}}.'
        )
    problems = []
    stored = {}
    for field in sorted(layout):
        attrs = layout[field]
        label = CHECK_LAYOUT_FIELDS.get(field)
        if label is None:
            problems.append(
                f"Check field layout: {field!s} is not a field; the fields are "
                + ", ".join(CHECK_LAYOUT_FIELDS)
                + "."
            )
            continue
        if attrs is None:
            continue
        if not isinstance(attrs, dict):
            problems.append(f"{label}: the layout must be an object.")
            continue
        unknown = sorted(set(attrs) - {"x", "y", "size", "bold"})
        if unknown:
            problems.append(
                f"{label}: {', '.join(map(str, unknown))} is not part of a field's "
                "layout (x, y, size, bold)."
            )
            continue
        kept = {}
        for attr, what in (("x", "left/right"), ("y", "up/down")):
            number = _layout_number(attrs.get(attr))
            if number is None:
                continue
            if number is False or abs(number) > CHECK_LAYOUT_OFFSET_LIMIT:
                problems.append(
                    f"{label} {what} offset must be a number of inches from -1 to 1."
                )
            elif number != number.quantize(Decimal("0.01")):
                problems.append(
                    f"{label} {what} offset can have up to two decimal places "
                    "(0.01in steps)."
                )
            elif number != 0:
                kept[attr] = _json_number(number)
        number = _layout_number(attrs.get("size"))
        if number is not None:
            if (
                number is False
                or not CHECK_LAYOUT_SIZE_MIN <= number <= CHECK_LAYOUT_SIZE_MAX
            ):
                problems.append(
                    f"{label} text size must be a number of points from 6 to 18, "
                    "or empty for the size it prints at today."
                )
            elif number != number.quantize(Decimal("0.1")):
                problems.append(f"{label} text size can have one decimal place (10.5).")
            else:
                kept["size"] = _json_number(number)
        bold = attrs.get("bold")
        if bold in ("true", "false"):
            bold = bold == "true"
        if isinstance(bold, bool):
            kept["bold"] = bold
        elif bold not in (None, ""):
            problems.append(f"{label} bold must be true or false.")
        if kept:
            stored[field] = kept
    if problems:
        raise SettingValueError(" ".join(problems))
    return json.dumps(stored, sort_keys=True, separators=(",", ":")) if stored else ""


def _deposit_slip_lines(attrs, problems: list) -> dict:
    """check_lines of the deposit slip layout (#798): what differs from
    the default count and spacing, problems named in ``problems``."""
    label = DEPOSIT_SLIP_LINES_LABEL
    default = DEPOSIT_SLIP_DEFAULTS["check_lines"]
    if not isinstance(attrs, dict):
        problems.append(f"{label}: the layout must be an object.")
        return {}
    unknown = sorted(set(attrs) - {"count", "spacing"})
    if unknown:
        problems.append(
            f"{label}: {', '.join(map(str, unknown))} is not part of the check "
            "lines (count, spacing)."
        )
        return {}
    kept = {}
    number = _layout_number(attrs.get("count"))
    if number is not None:
        if (
            number is False
            or number != number.to_integral_value()
            or not 1 <= number <= DEPOSIT_SLIP_LINES_MAX
        ):
            problems.append(
                f"{label}: the number of lines must be a whole number from 1 to "
                f"{DEPOSIT_SLIP_LINES_MAX}."
            )
        elif int(number) != default["count"]:
            kept["count"] = int(number)
    number = _layout_number(attrs.get("spacing"))
    if number is not None:
        if (
            number is False
            or not DEPOSIT_SLIP_SPACING_MIN <= number <= DEPOSIT_SLIP_SPACING_MAX
        ):
            problems.append(
                f"{label}: the spacing must be a number of inches from 0.1 to 1."
            )
        elif number != number.quantize(Decimal("0.01")):
            problems.append(
                f"{label}: the spacing can have up to two decimal places "
                "(0.01in steps)."
            )
        elif number != Decimal(str(default["spacing"])):
            kept["spacing"] = _json_number(number)
    return kept


def _deposit_slip_office_copy(attrs, problems: list) -> dict:
    """office_copy of the deposit slip layout (#1010): what differs from
    its default (off, one slip's height below), problems named in
    ``problems``."""
    label = DEPOSIT_SLIP_OFFICE_COPY_LABEL
    default = DEPOSIT_SLIP_DEFAULTS["office_copy"]
    if not isinstance(attrs, dict):
        problems.append(f"{label}: the layout must be an object.")
        return {}
    unknown = sorted(set(attrs) - {"show", "x", "y"})
    if unknown:
        problems.append(
            f"{label}: {', '.join(map(str, unknown))} is not part of the office "
            "copy (show, x, y)."
        )
        return {}
    kept = {}
    show = attrs.get("show")
    if show in ("true", "false"):
        show = show == "true"
    if isinstance(show, bool):
        if show != default["show"]:
            kept["show"] = show
    elif show not in (None, ""):
        problems.append(f"{label} show must be true or false.")
    for attr, what in (("x", "left/right offset"), ("y", "up/down offset")):
        number = _layout_number(attrs.get(attr))
        if number is None:
            continue
        if number is False or abs(number) > DEPOSIT_SLIP_OFFICE_OFFSET_MAX:
            problems.append(
                f"{label} {what} must be a number of inches from -11 to 11."
            )
        elif number != number.quantize(Decimal("0.01")):
            problems.append(
                f"{label} {what} can have up to two decimal places (0.01in steps)."
            )
        elif number != Decimal(str(default[attr])):
            kept[attr] = _json_number(number)
    return kept


def _clean_deposit_slip_layout(value, text: str) -> str:
    """deposit_slip_layout (#798) as stored: compact JSON with each field's
    attributes that differ from DEPOSIT_SLIP_DEFAULTS, or "" for none. The
    API may send the object itself or its JSON text. Every field and
    attribute is checked; the first problem of each field is named."""
    import json

    if isinstance(value, dict):
        layout = value
    elif text == "":
        return ""
    else:
        try:
            layout = json.loads(text)
        except ValueError:
            layout = None
    if not isinstance(layout, dict):
        raise SettingValueError(
            "Deposit slip layout must be an object of fields, such as "
            '{"date": {"x": 1.25, "y": 0.9}, "check_lines": {"count": 6}}.'
        )
    problems = []
    stored = {}
    for field in sorted(layout):
        attrs = layout[field]
        if attrs is None:
            continue
        if field in ("check_lines", "office_copy"):
            if field == "check_lines":
                kept = _deposit_slip_lines(attrs, problems)
            else:
                kept = _deposit_slip_office_copy(attrs, problems)
            if kept:
                stored[field] = kept
            continue
        label = DEPOSIT_SLIP_FIELDS.get(field)
        if label is None:
            problems.append(
                f"Deposit slip layout: {field!s} is not a field; the fields are "
                + ", ".join([*DEPOSIT_SLIP_FIELDS, "check_lines", "office_copy"])
                + "."
            )
            continue
        if not isinstance(attrs, dict):
            problems.append(f"{label}: the layout must be an object.")
            continue
        unknown = sorted(set(attrs) - {"x", "y", "size", "show"})
        if unknown:
            problems.append(
                f"{label}: {', '.join(map(str, unknown))} is not part of a field's "
                "layout (x, y, size, show)."
            )
            continue
        default = DEPOSIT_SLIP_DEFAULTS[field]
        kept = {}
        for attr, what in (("x", "from the left"), ("y", "from the top")):
            number = _layout_number(attrs.get(attr))
            if number is None:
                continue
            if number is False or not 0 <= number <= DEPOSIT_SLIP_POSITION_MAX:
                problems.append(
                    f"{label} {what} must be a number of inches from 0 to 11."
                )
            elif number != number.quantize(Decimal("0.01")):
                problems.append(
                    f"{label} {what} can have up to two decimal places "
                    "(0.01in steps)."
                )
            elif number != Decimal(str(default[attr])):
                kept[attr] = _json_number(number)
        number = _layout_number(attrs.get("size"))
        if number is not None:
            if (
                number is False
                or not CHECK_LAYOUT_SIZE_MIN <= number <= CHECK_LAYOUT_SIZE_MAX
            ):
                problems.append(
                    f"{label} text size must be a number of points from 6 to 18, "
                    "or empty for 10."
                )
            elif number != number.quantize(Decimal("0.1")):
                problems.append(f"{label} text size can have one decimal place (10.5).")
            elif number != default["size"]:
                kept["size"] = _json_number(number)
        show = attrs.get("show")
        if show in ("true", "false"):
            show = show == "true"
        if isinstance(show, bool):
            if not show:
                kept["show"] = False
        elif show not in (None, ""):
            problems.append(f"{label} show must be true or false.")
        if kept:
            stored[field] = kept
    if problems:
        raise SettingValueError(" ".join(problems))
    return json.dumps(stored, sort_keys=True, separators=(",", ":")) if stored else ""


def deposit_slip_layout(text) -> dict:
    """The deposit slip layout (#798) to print by: every field of
    DEPOSIT_SLIP_DEFAULTS with the stored deposit_slip_layout laid over it.
    A field whose stored value does not check out keeps its default, so a
    damaged value prints the slip rather than failing the print."""
    import copy
    import json

    out = copy.deepcopy(DEPOSIT_SLIP_DEFAULTS)
    try:
        raw = json.loads(text) if (text or "").strip() else {}
    except (TypeError, ValueError):
        return out
    if not isinstance(raw, dict):
        return out
    for field, attrs in raw.items():
        if field not in out:
            continue
        try:
            one = _clean_deposit_slip_layout({field: attrs}, "")
        except SettingValueError:
            continue
        if one:
            out[field].update(json.loads(one)[field])
    return out


# The deposit slip layout as a file (#1010): a slip lined up once can be
# saved, kept, and loaded back into Settings on another company or after a
# reset. The file is JSON: "format" and "version" say what it is, "layout"
# is the layout in the setting's own shape (every figure, or only what
# differs from the defaults) and "nudge_x_in" / "nudge_y_in" the nudges
# (left out, 0). A loaded file is someone's typing: it is read under a size
# cap, a key it does not know is refused, and the layout and nudges go
# through the very rules Save Settings applies.
DEPOSIT_SLIP_FILE_FORMAT = "SlowBooks Pro deposit slip layout"
DEPOSIT_SLIP_FILE_VERSION = 1
DEPOSIT_SLIP_FILE_MAX_BYTES = 16 * 1024
DEPOSIT_SLIP_FILE_NAME = "Deposit slip layout.json"
_DEPOSIT_SLIP_FILE_KEYS = ("format", "version", "layout", "nudge_x_in", "nudge_y_in")
_DEPOSIT_SLIP_FILE_REQUIRED = ("format", "version", "layout")
_DEPOSIT_SLIP_FILE_NUDGES = {
    "nudge_x_in": "deposit_slip_nudge_x_in",
    "nudge_y_in": "deposit_slip_nudge_y_in",
}


def deposit_slip_layout_file(settings: dict) -> str:
    """The deposit slip layout file (#1010) for ``settings`` (the layout and
    nudges as stored): every figure written out in full, so the file reads
    on its own, and the nudges."""
    import json

    def nudge(key):
        try:
            number = Decimal(str(settings.get(key) or "0"))
        except InvalidOperation:
            number = Decimal(0)
        return _json_number(number) if number.is_finite() else 0

    body = {
        "format": DEPOSIT_SLIP_FILE_FORMAT,
        "version": DEPOSIT_SLIP_FILE_VERSION,
        "layout": deposit_slip_layout(settings.get("deposit_slip_layout")),
        "nudge_x_in": nudge("deposit_slip_nudge_x_in"),
        "nudge_y_in": nudge("deposit_slip_nudge_y_in"),
    }
    return json.dumps(body, indent=2) + "\n"


def read_deposit_slip_layout_file(data: bytes) -> dict:
    """A deposit slip layout file (#1010) as the settings it holds:
    {"deposit_slip_layout", "deposit_slip_nudge_x_in",
    "deposit_slip_nudge_y_in"}, each the value Save Settings would store.
    Anything else is SettingValueError with a sentence saying why the file
    was not loaded; nothing is stored here."""
    import json

    def refuse(why: str):
        raise SettingValueError(f"This file was not loaded: {why}")

    if len(data) > DEPOSIT_SLIP_FILE_MAX_BYTES:
        refuse(
            f"a deposit slip layout file is at most "
            f"{DEPOSIT_SLIP_FILE_MAX_BYTES // 1024} KB, and this one is larger."
        )
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError:
        refuse("it is not a deposit slip layout file (it is not text).")

    def no_repeats(pairs):
        seen = {}
        for key, value in pairs:
            if key in seen:
                raise ValueError(f"{key} is given twice")
            seen[key] = value
        return seen

    def no_constants(name):
        raise ValueError(f"{name} is not a number")

    try:
        body = json.loads(
            text, object_pairs_hook=no_repeats, parse_constant=no_constants
        )
    except (ValueError, RecursionError) as exc:
        why = str(exc) if "given twice" in str(exc) else "it is not JSON"
        refuse(f"it is not a deposit slip layout file ({why}).")
    if not isinstance(body, dict) or body.get("format") != DEPOSIT_SLIP_FILE_FORMAT:
        refuse(
            "it is not a deposit slip layout file (one saved by Save layout to "
            f'a file says "format": "{DEPOSIT_SLIP_FILE_FORMAT}").'
        )
    unknown = sorted(set(body) - set(_DEPOSIT_SLIP_FILE_KEYS))
    if unknown:
        refuse(
            f"{', '.join(unknown)} is not part of a deposit slip layout file "
            f"({', '.join(_DEPOSIT_SLIP_FILE_KEYS)})."
        )
    missing = [key for key in _DEPOSIT_SLIP_FILE_REQUIRED if key not in body]
    if missing:
        refuse(f"it has no {', '.join(missing)}.")
    version = body["version"]
    if isinstance(version, bool) or version != DEPOSIT_SLIP_FILE_VERSION:
        refuse(
            f"it is version {version!s} of the layout file, and this version of "
            f"SlowBooks Pro reads version {DEPOSIT_SLIP_FILE_VERSION}."
        )
    if not isinstance(body["layout"], dict):
        refuse(
            "its layout must be an object of figures, as Settings saves it "
            '(such as {"date": {"x": 1.25, "y": 0.9}}).'
        )
    try:
        out = {
            "deposit_slip_layout": _clean_deposit_slip_layout(body["layout"], ""),
        }
        for key, setting in _DEPOSIT_SLIP_FILE_NUDGES.items():
            value = body.get(key, 0)
            if isinstance(value, bool) or not isinstance(value, (int, float, str)):
                raise SettingValueError(
                    f"{_INCH_NUDGE_SETTINGS[setting]} must be a number of "
                    "inches from -0.5 to 0.5."
                )
            out[setting] = clean_setting_value(setting, value)
    except SettingValueError as exc:
        refuse(str(exc))
    return out


def check_field_layout(text) -> dict:
    """The stored check_field_layout (#749) as {field: {attr: value}}, with
    anything that does not check out left out, so a damaged value prints
    today's face rather than failing the print."""
    import json

    try:
        cleaned = _clean_check_field_layout(None, (text or "").strip())
    except SettingValueError:
        # keep the fields that are fine on their own
        try:
            raw = json.loads(text)
        except (TypeError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        out = {}
        for field, attrs in raw.items():
            try:
                one = _clean_check_field_layout({field: attrs}, "")
            except SettingValueError:
                continue
            if one:
                out.update(json.loads(one))
        return out
    return json.loads(cleaned) if cleaned else {}


def _clean_simplefin_limit(key: str, value, text: str) -> str:
    """What a company's bank feed brings in (simplefin_service): the account
    list as a JSON list of ids, "" for every account, and the first day as
    YYYY-MM-DD, "" for none. Saved through PUT /api/settings as well as the
    Bank Feeds section's own route, so both store only what a sync can read."""
    import json

    from app.services.simplefin_service import SimpleFINError, clean_account_ids

    if key == "simplefin_not_before":
        if text == "":
            return ""
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            raise SettingValueError(
                "Do not import lines dated before must be a date "
                "(YYYY-MM-DD), or empty to import every line the bank sends."
            ) from None
    if isinstance(value, list):
        ids = value
    elif text == "":
        return ""
    else:
        try:
            ids = json.loads(text)
        except ValueError:
            ids = None
    wanted = (
        "The accounts a bank feed syncs are a list of SimpleFIN account ids "
        '(["ACT-1", "ACT-2"]), or empty for every account.'
    )
    if not isinstance(ids, list):
        raise SettingValueError(wanted)
    try:
        ids = clean_account_ids(ids)
    except SimpleFINError as exc:
        raise SettingValueError(f"{exc}. {wanted}") from None
    if not ids:
        raise SettingValueError(
            "Choose at least one account for the bank feed to sync, or empty "
            "for every account."
        )
    return json.dumps(ids)


# The fiscal calendar's settings (#1504): the values each takes, and the
# sentence a save that sends anything else is refused with.
_FISCAL_CALENDAR_CHOICES = {
    "fiscal_calendar": (
        frozenset({"months", "periods_13", "445", "454", "544"}),
        "The fiscal calendar must be months, 13 four-week periods, 4-4-5, "
        "4-5-4 or 5-4-4.",
    ),
    "fiscal_year_end_weekday": (
        frozenset(
            {
                "monday",
                "tuesday",
                "wednesday",
                "thursday",
                "friday",
                "saturday",
                "sunday",
            }
        ),
        "The weekday the fiscal year ends on must be a day of the week, "
        "Monday to Sunday.",
    ),
    "fiscal_year_end_month": (
        frozenset(str(n) for n in range(1, 13)),
        "The month the fiscal year ends in must be a month, 1 to 12.",
    ),
    "fiscal_year_end_rule": (
        frozenset({"last", "nearest"}),
        "The fiscal year must end on the last chosen weekday of its month "
        "(last) or on the one nearest the month's end (nearest).",
    ),
    "fiscal_extra_week_period": (
        frozenset({"last", *(str(n) for n in range(1, 14))}),
        "The period that takes the 53rd week must be the last period or a "
        "period number, 1 to 13.",
    ),
}


def clean_setting_value(key: str, value) -> str:
    """The string to store for ``key``, or SettingValueError saying what to
    type instead. Settings without a rule are stored as given."""
    text = "" if value is None else str(value).strip()
    if key == "email_auth":
        if text.lower() not in ("password", "google", "microsoft"):
            raise SettingValueError("Sign-in method is Password, Google or Microsoft.")
        return text.lower()
    if key == "stripe_invoicing_key":
        from app.services.payments.stripe_api import key_problem

        problem = key_problem(text)
        if problem:
            raise SettingValueError(problem)
        return text
    if key == "stripe_publishable_key":
        # The box beside the secret key's. This one is stored and shown in
        # the clear, so a key of another kind typed here by mistake is
        # refused, and not said back.
        if text.startswith(("sk_", "rk_", "whsec_")):
            raise SettingValueError(
                "The Stripe publishable key starts with pk_. A secret or "
                "restricted key (sk_ or rk_) goes in the Secret Key box."
            )
        return text
    if key in _item_custom_fields.NAME_SETTINGS:
        # an item custom field's name (#2015): trimmed, 40 characters at most
        try:
            return _item_custom_fields.clean_name(key, value)
        except ValueError as exc:
            raise SettingValueError(str(exc)) from None
    if key == "deposit_account_ids":
        return _clean_deposit_account_ids(value, text)
    if key == "customer_deposit_account_ids":
        return _clean_deposit_account_ids(value, text, _CUSTOMER_DEPOSIT_IDS_WANTED)
    if key == "check_field_layout":
        return _clean_check_field_layout(value, text)
    if key == "deposit_slip_layout":
        return _clean_deposit_slip_layout(value, text)
    if key in _ADDRESS_LIST_SETTINGS:
        # stored as the clean comma-separated list, so what the send uses is
        # what the page shows; an entry that is not an address is refused
        from app.services.email_service import LOG_ADDRESSES_MAX, parse_addresses

        label = _ADDRESS_LIST_SETTINGS[key]
        kept, rejected = parse_addresses(text)
        if rejected:
            # what was typed is said back as typed (said): a nonprofit's
            # "not a customer" is not turned into "not a donor"
            raise SettingValueError(
                said(label + ": not an email address: {}.", ", ".join(rejected[:5]))
            )
        joined = ", ".join(kept)
        if len(joined) > LOG_ADDRESSES_MAX:
            raise SettingValueError(
                f"{label} is at most {LOG_ADDRESSES_MAX} characters of addresses."
            )
        return joined
    if key == TEST_ADDRESS_KEY:
        return _clean_test_address(text)
    if key in _PERCENT_SETTINGS:
        label = _PERCENT_SETTINGS[key]
        if text == "":
            return "" if key in _BLANK_IS_DEFAULT else "0"
        try:
            number = Decimal(text)
        except InvalidOperation:
            number = None
        top = _PERCENT_MAX.get(key, Decimal("100"))
        if number is None or not number.is_finite() or not 0 <= number <= top:
            raise SettingValueError(
                f"{label} must be a number from 0 to {top}. It is a percent: "
                "8.25 means 8.25%."
            )
        if key in _FOUR_PLACE_PERCENTS and number != number.quantize(Decimal("0.0001")):
            raise SettingValueError(
                f"{label} can have up to four decimal places: 8.875 means 8.875%."
            )
        return "0" if number == 0 else format(number, "f")
    if key == PAY_RUN_HOURS_KEY:
        if text == "":
            return ""
        try:
            number = Decimal(text)
        except InvalidOperation:
            number = None
        if (
            number is None
            or not number.is_finite()
            or not 0 <= number <= PAY_RUN_HOURS_MAX
        ):
            raise SettingValueError(
                "Hours on a new pay run must be a number of hours from 0 to "
                "744, or empty to start each Hours box empty."
            )
        if number != number.quantize(Decimal("0.01")):
            raise SettingValueError(
                "Hours on a new pay run can have up to two decimal places: "
                "86.67 is 86.67 hours."
            )
        return "0" if number == 0 else format(number.normalize(), "f")
    if key in _WHOLE_NUMBER_SETTINGS:
        label, low, high = _WHOLE_NUMBER_SETTINGS[key]
        number = int(text) if _DIGITS.fullmatch(text) else None
        if number is None or number < low or (high is not None and number > high):
            if high is not None:
                wanted = f"a whole number from {low} to {high}"
            else:
                wanted = f"a whole number, {low} or more"
            raise SettingValueError(f"{label} must be {wanted}.")
        return text if key in _KEEP_TYPED_DIGITS else str(number)
    if key == "ach_bank_routing":
        from app.services.nacha_export import validate_routing_number

        if text == "":
            return ""
        if not validate_routing_number(text):
            raise SettingValueError(
                "Bank routing number must be the 9-digit ABA routing number "
                "of the company's bank, as printed on the ACH origination "
                "agreement."
            )
        return text
    if key in _ACH_ID_SETTINGS:
        if text == "":
            return ""
        if not _ALNUM.fullmatch(text) or len(text) > 10:
            raise SettingValueError(
                f"{_ACH_ID_SETTINGS[key]} must be up to 10 letters or digits, "
                "as the bank assigned it."
            )
        return text
    if key == "report_basis":
        # the statements' default basis (#483): accrual | cash
        if text == "":
            return "accrual"
        if text.lower() not in ("accrual", "cash"):
            raise SettingValueError("Report basis must be accrual or cash.")
        return text.lower()
    if key == "fiscal_year_start_month":
        # The month a fiscal year starts, 1-12 (#444). "1" is the calendar year.
        number = int(text) if _DIGITS.fullmatch(text) else None
        if number is None or not 1 <= number <= 12:
            raise SettingValueError(
                "First month of the fiscal year must be a month, 1 to 12."
            )
        return str(number)
    if key in _FISCAL_CALENDAR_CHOICES:
        # the fiscal calendar (#1504); whether it may change at all is
        # fiscal_year.calendar_refusals, which knows what is stored
        allowed, refusal = _FISCAL_CALENDAR_CHOICES[key]
        if text.lower() not in allowed:
            raise SettingValueError(refusal)
        return text.lower()
    if key in _statements_pack.TEXT_LIMITS:
        # the Financial Statements Pack's words (#1446): the legend and the
        # letterhead print on one line; the report's text keeps its lines
        label, cap = _statements_pack.TEXT_LIMITS[key]
        if key in _statements_pack.ONE_LINE_KEYS:
            text = _statements_pack.one_line(text)
        else:
            text = "\n".join(line.rstrip() for line in text.splitlines())
        if len(text) > cap:
            raise SettingValueError(f"{label} is at most {cap} characters.")
        return text
    if key == "statements_pack_report_date":
        if text == "":
            return ""
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            raise SettingValueError(
                "The accountant's report date must be a date (YYYY-MM-DD), or "
                "empty for the day the pack is printed."
            ) from None
    if key in _MAX_LENGTH_SETTINGS:
        label, cap = _MAX_LENGTH_SETTINGS[key]
        if len(text) > cap:
            raise SettingValueError(f"{label} is at most {cap} characters.")
        if key in _MAX_LINE_SETTINGS:
            label, most = _MAX_LINE_SETTINGS[key]
            if printed_lines(text) > most:
                raise SettingValueError(
                    f"{label} is at most {most} lines, so it fits at the foot of "
                    f"each page; a line longer than {FOOTER_LINE_CHARS} "
                    "characters wraps and counts as two."
                )
        return text
    if key in _INCH_NUDGE_SETTINGS:
        label = _INCH_NUDGE_SETTINGS[key]
        if text == "":
            return "0"
        try:
            number = Decimal(text)
        except InvalidOperation:
            number = None
        if number is None or not number.is_finite() or abs(number) > _NUDGE_LIMIT:
            raise SettingValueError(
                f"{label} must be a number of inches from -0.5 to 0.5."
            )
        if number != number.quantize(Decimal("0.01")):
            raise SettingValueError(
                f"{label} can have up to two decimal places (0.01in steps)."
            )
        return "0" if number == 0 else format(number.normalize(), "f")
    if key in ("simplefin_only_accounts", "simplefin_not_before"):
        return _clean_simplefin_limit(key, value, text)
    if key in _DATE_SETTINGS:
        if text == "":
            return ""
        try:
            return date.fromisoformat(text).isoformat()
        except ValueError:
            raise SettingValueError(
                f"{_DATE_SETTINGS[key]} must be a date (YYYY-MM-DD), or empty "
                "for no closing date."
            ) from None
    return "" if value is None else str(value)


def default_sales_tax_rate(db: Session) -> Decimal:
    """The company's Default Tax Rate (Settings, a percent: 8.875 is 8.875%)
    as the fraction a document stores, to six places: the rate a new
    invoice, sales receipt, estimate, credit memo or recurring invoice starts
    at on the form, and on the API when the request leaves tax_rate out
    (#1129). An unreadable or out-of-range setting is 0."""
    raw = get_setting_raw(db, "default_tax_rate")
    if raw is None:
        raw = DEFAULT_SETTINGS.get("default_tax_rate") or "0"
    try:
        rate = Decimal(str(raw).strip() or "0") / Decimal("100")
    except (ArithmeticError, InvalidOperation):
        return Decimal("0")
    if not rate.is_finite() or rate < 0 or rate > 1:
        return Decimal("0")
    return rate.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)


def new_lines_taxable(db: Session) -> bool:
    """Whether a new sales line or item is taxable when it does not say
    (Settings -> new_lines_taxable, #486). On unless set to "false"."""
    return get_setting_raw(db, "new_lines_taxable") != "false"


def use_account_numbers(db: Session) -> bool:
    """Whether the chart shows and sorts by account numbers (Settings ->
    use_account_numbers, #567). On unless set to "false"."""
    return get_setting_raw(db, "use_account_numbers") != "false"


def refuse_oversell(db: Session) -> bool:
    """Whether a sale of more of a stock item than is on hand is refused
    (Settings -> inventory_refuse_oversell, #642). Off unless set to
    "true": by default such a sale posts and the response warns."""
    return get_setting_raw(db, "inventory_refuse_oversell") == "true"


def auto_enter_on_open(db: Session) -> bool:
    """Whether the app enters due auto-enter memorized bills and journal
    entries by itself, when it opens and once a day while it runs (Settings
    -> auto_enter_on_open, #605). Recurring invoices are never entered by
    those runs (app/services/scheduler.py). On unless set to "false"."""
    return get_setting_raw(db, "auto_enter_on_open") != "false"


def is_nonprofit(db: Session) -> bool:
    """True when the company file is set to nonprofit mode (Settings ->
    company_type). Gates the nonprofit documents, reports and vocabulary."""
    return get_setting_raw(db, "company_type") == "nonprofit"


# Legal entity type (#488) — the one table that maps an entity type (and, for
# an LLC, its tax election) to a human label and the federal return it files.
# The Schedule C gate (routes/tax.py) and the settings/tax UI read entity_info
# rather than matching strings; nothing else computes this.
# Labels carry their own article ("an LLC", "an S corporation") because the
# right one depends on how the acronym is read, not its first letter — the
# letter-based _article in control_accounts.py would get "a LLC"/"a S corp"
# wrong — so the sentence that uses a label adds no article of its own.
_ENTITY_LABELS = {
    "sole_proprietor": "a sole proprietor",
    "general_partnership": "a general partnership",
    "limited_partnership": "a limited partnership",
    "llp": "a limited liability partnership",
    "llc": "an LLC",
    "c_corp": "a C corporation",
    "s_corp": "an S corporation",
    "nonprofit_corp": "a nonprofit corporation",
}

# entity_type -> (return_form, schedule_c); the non-LLC entities.
_ENTITY_RETURNS = {
    "sole_proprietor": ("Schedule C", True),
    "general_partnership": ("Form 1065", False),
    "limited_partnership": ("Form 1065", False),
    "llp": ("Form 1065", False),
    "c_corp": ("Form 1120", False),
    "s_corp": ("Form 1120-S", False),
    "nonprofit_corp": ("Form 990", False),
}

# llc_tax_election -> (label, return_form, schedule_c).
_LLC_ELECTIONS = {
    "disregarded": ("an LLC taxed as a sole proprietor", "Schedule C", True),
    "partnership": ("an LLC taxed as a partnership", "Form 1065", False),
    "s_corp": ("an LLC taxed as an S corporation", "Form 1120-S", False),
    "c_corp": ("an LLC taxed as a C corporation", "Form 1120", False),
}


def entity_info(settings) -> dict:
    """The company's legal entity type as one record: the stored value, the
    LLC tax election, a human `label`, the `return_form` it files, and whether
    Schedule C is its form (`schedule_c`).

    `return_form` is "Schedule C" for a sole proprietor and a disregarded
    single-member LLC; "Form 1065" for the partnerships and an LLC taxed as
    one; "Form 1120-S" for an S corp (or LLC-as-S-corp); "Form 1120" for a C
    corp (or LLC-as-C-corp); "Form 990" for a nonprofit corporation; and "" when the entity type is unset, or an LLC
    whose election has not been chosen yet. An empty `return_form` is the
    signal to leave Schedule C exactly as before (#488).

    Nonprofit mode (company_type == "nonprofit") overrides all of this: a
    nonprofit files Form 990 and never Schedule C, whatever entity type it has
    picked, so the gate and the page show Form 990, not Schedule C."""
    settings = settings or {}
    entity_type = (settings.get("entity_type") or "").strip()
    election = (settings.get("llc_tax_election") or "").strip()
    nonprofit = (settings.get("company_type") or "").strip() == "nonprofit"
    if nonprofit:
        # A nonprofit files Form 990 regardless of entity type; it never files
        # Schedule C. Overrides the entity table below.
        return {
            "entity_type": entity_type,
            "election": election if entity_type == "llc" else "",
            "label": "a nonprofit",
            "return_form": "Form 990",
            "schedule_c": False,
            "nonprofit": nonprofit,
        }
    unset = {
        "entity_type": "",
        "election": "",
        "label": "",
        "return_form": "",
        "schedule_c": False,
        "nonprofit": nonprofit,
    }
    if entity_type == "":
        return unset
    if entity_type == "llc":
        if election in _LLC_ELECTIONS:
            label, return_form, schedule_c = _LLC_ELECTIONS[election]
            return {
                "entity_type": "llc",
                "election": election,
                "label": label,
                "return_form": return_form,
                "schedule_c": schedule_c,
                "nonprofit": nonprofit,
            }
        # LLC with no election chosen yet: we cannot say which return applies,
        # so Schedule C stays as it was (return_form left empty, no gate).
        return {
            "entity_type": "llc",
            "election": "",
            "label": "an LLC",
            "return_form": "",
            "schedule_c": False,
            "nonprofit": nonprofit,
        }
    if entity_type not in _ENTITY_RETURNS:
        return unset
    return_form, schedule_c = _ENTITY_RETURNS[entity_type]
    return {
        "entity_type": entity_type,
        "election": "",
        "label": _ENTITY_LABELS[entity_type],
        "return_form": return_form,
        "schedule_c": schedule_c,
        "nonprofit": nonprofit,
    }
