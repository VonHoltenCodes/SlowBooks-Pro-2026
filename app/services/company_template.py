"""A new company started from a template company (#1961, stage 3).

A firm keeps one company set up the way it sets up every client: its chart
of accounts, items, classes, terms, document choices and feature switches.
+ New Company's "Start from" makes the new company the normal way and then
puts the template's setup in place of the starter one.

What is copied is an allow-list, written out below: the tables in
COPIED_TABLES (and only the columns each names) and the settings in
COPIED_SETTINGS. Everything else stays what a new company normally has. A
table, a column or a setting added to the app later is NOT copied until
someone puts it on a list here, and tests/test_company_template_1961.py
fails until it is on one list or the other, so the choice is always made by
a person.

Never copied, whatever a list says: a transaction, a customer, a vendor, an
employee, a bank feed, an attachment, the audit log, the closing date, a
reconciliation, a user, an API token, any secret or credential, and the
company's own identity (name, address, tax ID, logo, phone, email).

A copied row keeps the id it has in the template. The copied tables are
replaced whole in a company that holds nothing else yet, so every link
between them (an item's income account, a setting that names an account)
means in the new company what it meant in the template.

Company files (SQLite) only: the desktop app and the Windows Server Edition.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.services import company_service
from app.services.terminology import said

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# The tables that are copied, and the columns of each
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TableCopy:
    """One copied table: ``columns`` are copied as they are; ``fresh`` are
    left to what a new row gets (a balance of zero, today's timestamps, no
    quantity on hand). Every column of the table is in one or the other."""

    columns: tuple[str, ...]
    fresh: tuple[str, ...] = ()


_STAMPS = ("created_at", "updated_at")

# In the order they are filled. (SQLite checks no foreign key while a
# company file is being made, so the order is for the reader.)
COPIED_TABLES: dict[str, TableCopy] = {
    # The chart of accounts: structure, numbers, names, types, active flags.
    # Every balance is zero: nothing is posted in the new company.
    "accounts": TableCopy(
        columns=(
            "id",
            "name",
            "account_number",
            "account_type",
            "parent_id",
            "description",
            "is_active",
            "is_system",
            "bank_kind",
            "detail_type",
            "cost_category_id",
        ),
        fresh=("balance", *_STAMPS),
    ),
    # Cost categories: which accounts an invoice line posts to, and markup.
    "cost_categories": TableCopy(
        columns=(
            "id",
            "name",
            "sort_order",
            "markup_pct",
            "markup_own_line",
            "markup_account_id",
            "posting",
            "income_account_id",
            "is_active",
        ),
        fresh=_STAMPS,
    ),
    # Items and services: the price list. No quantity on hand, no average
    # cost (that is cost history), and no link to a payment processor's
    # product.
    "items": TableCopy(
        columns=(
            "id",
            "name",
            "code",
            "item_type",
            "description",
            "rate",
            "cost",
            "income_account_id",
            "expense_account_id",
            "is_taxable",
            "stripe_tax_code",
            "is_active",
            "allows_negative_price",
            "allows_fractional_quantity",
            "track_inventory",
            "reorder_point",
            "asset_account_id",
            "cost_category_id",
        ),
        fresh=("quantity_on_hand", "avg_cost", "stripe_product_id", *_STAMPS),
    ),
    # Classes (a nonprofit's funds). A fund's donor is a person's name and
    # stays behind.
    "classes": TableCopy(
        columns=(
            "id",
            "name",
            "is_archived",
            "is_system_default",
            "restriction",
            "default_function",
            "purpose",
        ),
        fresh=("donor_name", *_STAMPS),
    ),
    "payment_terms": TableCopy(
        columns=(
            "id",
            "name",
            "kind",
            "net_days",
            "due_day",
            "cutoff_days",
            "discount_percent",
            "discount_days",
            "discount_day",
            "is_active",
        ),
        fresh=_STAMPS,
    ),
    # Document templates and default messages.
    "email_templates": TableCopy(
        columns=("id", "name", "subject_template", "body_template", "template_type"),
        fresh=_STAMPS,
    ),
    "invoice_messages": TableCopy(
        columns=("id", "name", "body", "kind", "is_default"),
        fresh=_STAMPS,
    ),
    "invoice_reminder_rules": TableCopy(
        columns=("id", "days_from_due", "enabled", "subject", "body"),
        fresh=_STAMPS,
    ),
    # What a new company is given that points at its chart: these are
    # replaced with the template's so they keep pointing at the right
    # accounts.
    "fixed_asset_types": TableCopy(
        columns=(
            "id",
            "name",
            "description",
            "asset_account_id",
            "accumulated_depreciation_account_id",
            "depreciation_expense_account_id",
            "depreciation_method",
            "effective_life_years",
            "annual_rate",
            "is_active",
        ),
        fresh=_STAMPS,
    ),
    "cost_types": TableCopy(
        columns=(
            "id",
            "code",
            "name",
            "is_labor",
            "burden_pct",
            "burden_method",
            "default_account_id",
            "offset_account_id",
            "burden_offset_account_id",
            "sort_order",
            "is_active",
        ),
        fresh=_STAMPS,
    ),
    "cost_codes": TableCopy(
        columns=(
            "id",
            "code",
            "name",
            "cost_type",
            "level",
            "account_id",
            "parent_id",
            "notes",
            "is_active",
        ),
        fresh=_STAMPS,
    ),
    "trade_packages": TableCopy(
        columns=("id", "name", "notes", "is_active", "sort_order"),
        fresh=_STAMPS,
    ),
    "trade_package_sections": TableCopy(columns=("package_id", "cost_code_id")),
}

# Tables a new company is given rows in that are NOT replaced from the
# template: its own settings (copied key by key, below) and the schema's
# version stamp. The test checks a new company of every type holds rows in
# these and the copied tables and nowhere else, so nothing a new company
# starts with is left pointing at an account that was replaced.
KEPT_FROM_NEW_COMPANY = frozenset({"settings", "alembic_version"})

# Every other table is never copied: what was entered in the template
# (transactions and every document, customers, vendors, employees, jobs),
# its bank accounts and feeds, attachments and stored files, the audit log,
# reconciliations, users and their preferences, API tokens, sign-in
# records, backups, and setup this stage does not carry yet (payroll and
# union setup, bank rules, memorized transactions, saved reports, tax-line
# assignments, budgets). Written out so that a table added later fails the
# test until someone puts it on one list or the other.
NEVER_COPIED_TABLES = frozenset(
    {
        "accountants_copies",
        "agent_charges",
        "agent_charges_taken",
        "allocation_rule_targets",
        "allocation_rules",
        "api_tokens",
        "attachments",
        "audit_log",
        "backups",
        "bank_accounts",
        "bank_check_details",
        "bank_feed_check_images",
        "bank_feed_statements",
        "bank_rules",
        "bank_transactions",
        "benefit_codes",
        "benefit_rates",
        "benefit_ytd",
        "bill_hold_releases",
        "bill_lines",
        "bill_payment_allocations",
        "bill_payment_ledger_applications",
        "bill_payments",
        "billing_milestones",
        "billing_schedules",
        "bills",
        "brokerage_agents",
        "brokerage_deal_agents",
        "brokerage_deal_bills",
        "brokerage_deal_referrals",
        "brokerage_deals",
        "brokerage_earnest_held",
        "brokerage_teams",
        "budgets",
        "certified_payroll_classes",
        "certified_payroll_jobs",
        "certified_payroll_reports",
        "change_order_lines",
        "change_orders",
        "commission_plan_fees",
        "commission_plan_tiers",
        "commission_plans",
        "companies",
        "contacts",
        "credit_applications",
        "credit_memo_lines",
        "credit_memos",
        "customer_statements",
        "customers",
        "deposit_other_lines",
        "document_audits",
        "duplicate_dismissals",
        "earnings_types",
        "email_log",
        "employee_bank_accounts",
        "employee_benefits",
        "employee_group_benefits",
        "employee_groups",
        "employee_union_fund_choices",
        "employees",
        "equipment",
        "estimate_lines",
        "estimates",
        "field_ticket_lines",
        "field_tickets",
        "fixed_assets",
        "functional_allocation_lines",
        "functional_allocations",
        "garnishment_orders",
        "in_kind_gift_lines",
        "in_kind_gifts",
        "incoming_lien_waivers",
        "inventory_adjustments",
        "inventory_movements",
        "invoice_line_costs",
        "invoice_lines",
        "invoice_reminders",
        "invoices",
        "job_budgets",
        "job_cost_lines",
        "job_cost_to_complete",
        "job_costs",
        "job_deposits",
        "jobs",
        "lease_rent_steps",
        "leases",
        "lien_notices",
        "lien_waivers",
        "local_tax_jurisdictions",
        "local_tax_rates",
        "login_attempts",
        "memorized_transaction_lines",
        "memorized_transactions",
        "ocr_templates",
        "oidc_logins",
        "onboarding_tasks",
        "pay_application_lines",
        "pay_applications",
        "pay_runs",
        "pay_stub_benefits",
        "pay_stub_certified_entries",
        "pay_stub_earnings",
        "pay_stub_local_taxes",
        "pay_stub_union_funds",
        "pay_stub_union_steps",
        "pay_stub_union_wages",
        "pay_stubs",
        "payment_allocations",
        "payment_ledger_applications",
        "payments",
        "payroll_opening_balances",
        "payroll_opening_benefits",
        "payroll_opening_quarters",
        "payroll_opening_state_balances",
        "portal_accesses",
        "prevailing_plan_credits",
        "pto_accruals",
        "pto_policies",
        "pto_requests",
        "purchase_order_lines",
        "purchase_orders",
        "qbo_mappings",
        "reconciliations",
        "recurring_invoice_lines",
        "recurring_invoices",
        "request_keys",
        "reseller_permits",
        "restriction_releases",
        "saved_reports",
        "sov_lines",
        "stored_files",
        "stripe_invoice_credits",
        "stripe_invoices",
        "tax_category_mappings",
        "tax_line_assignments",
        "tax_lines",
        "tax_worksheets",
        "time_entries",
        "transaction_lines",
        "transactions",
        "trust_accounts",
        "trust_entries",
        "trust_own_entries",
        "trust_statements",
        "union_classifications",
        "union_fund_office_accounts",
        "union_fund_rates",
        "union_funds",
        "union_labor_rate_setups",
        "union_locals",
        "union_rate_sheets",
        "union_sheet_extras",
        "union_wage_rows",
        "user_preferences",
        "users",
        "vendor_credit_applications",
        "vendor_credit_lines",
        "vendor_credits",
        "vendors",
        "w2_box12_amounts",
        "wip_entry_locks",
    }
)


# ---------------------------------------------------------------------------
# The settings that are copied
# ---------------------------------------------------------------------------

COPIED_SETTINGS = frozenset(
    {
        # terminology and the company type
        "company_type",
        # the fiscal year (a first month typed for the new company wins)
        "fiscal_year_start_month",
        "fiscal_calendar",
        "fiscal_year_end_weekday",
        "fiscal_year_end_month",
        "fiscal_year_end_rule",
        "fiscal_extra_week_period",
        # how the books are kept and shown
        "report_basis",
        "use_account_numbers",
        "home_currency",
        "ocr_engine",
        "auto_enter_on_open",
        "hidden_menu",
        "app_icon",
        "app_icon_background",
        # sales tax setup
        "default_tax_rate",
        "use_tax_rate",
        "new_lines_taxable",
        # document choices: numbering FORMAT (the counters start fresh),
        # default terms and messages
        "default_terms",
        "invoice_prefix",
        "estimate_prefix",
        "invoice_notes",
        "invoice_footer",
        "giving_statement_footer",
        "estimate_terms",
        "estimate_style",
        "estimate_default_markup_pct",
        "job_cost_item_id",
        "job_cost_markup_item_id",
        "job_cost_markup_pct",
        "invoice_show_logo",
        "invoice_logo_only",
        "invoice_logo_size",
        "invoice_show_amount_due",
        "company_logo_in_app",
        # form layouts
        "pdf_paper_size",
        "check_stock",
        "check_position",
        "check_memo",
        "check_nudge_x_in",
        "check_nudge_y_in",
        "check_blank_stock",
        "check_micr_amount",
        "check_amount_no_dollar_sign",
        "check_amount_asterisk_fill",
        "check_field_layout",
        "deposit_slip_stock",
        "deposit_slip_layout",
        "deposit_slip_nudge_x_in",
        "deposit_slip_nudge_y_in",
        # the statements pack: its pages, wording and the firm that signs it
        "statements_pack_cash_flows",
        "statements_pack_trial_balance",
        "statements_pack_cover",
        "statements_pack_report",
        "statements_pack_legend",
        "statements_pack_basis_wording",
        "statements_pack_firm_name",
        "statements_pack_firm_location",
        "statements_pack_signature",
        "statements_pack_omit_disclosures",
        "statements_pack_other_basis",
        "statements_pack_not_independent",
        "statements_pack_compare",
        "statements_pack_changes_in_equity",
        "statements_pack_balance_sheet_first",
        # which of the chart's accounts are used for what
        "default_deposit_account_id",
        "deposit_account_ids",
        "default_pay_from_account_id",
        "customer_deposit_account_ids",
        "payroll_net_pay_account_id",
        "payroll_wages_account_id",
        "payroll_employer_tax_account_id",
        "payroll_federal_withholding_account_id",
        "payroll_state_withholding_account_id",
        "payroll_social_security_account_id",
        "payroll_medicare_account_id",
        "payroll_futa_account_id",
        "payroll_suta_account_id",
        "payroll_other_deductions_account_id",
        "payroll_state_ca_sdi_account_id",
        "payroll_state_co_famli_account_id",
        "payroll_state_ct_paid_leave_account_id",
        "payroll_state_de_paid_leave_account_id",
        "payroll_state_dc_pfl_account_id",
        "payroll_state_hi_tdi_account_id",
        "payroll_state_me_pfml_account_id",
        "payroll_state_md_famli_account_id",
        "payroll_state_ma_pfml_account_id",
        "payroll_state_mn_paid_leave_account_id",
        "payroll_state_nj_tdi_account_id",
        "payroll_state_nj_fli_account_id",
        "payroll_state_ny_sdi_account_id",
        "payroll_state_ny_pfl_account_id",
        "payroll_state_or_paid_leave_account_id",
        "payroll_state_or_transit_account_id",
        "payroll_state_ri_tdi_account_id",
        "payroll_state_vt_child_care_account_id",
        "payroll_state_wa_pfml_account_id",
        "payroll_state_wa_cares_account_id",
        "payroll_state_wa_lni_account_id",
        # warnings and entry rules
        "class_warn_blank",
        "warn_date_past",
        "warn_date_past_days",
        "warn_date_future",
        "warn_date_future_days",
        "warn_duplicate_check_number",
        "warn_edit_transaction",
        "inventory_refuse_oversell",
        "allow_fractional_quantities",
        "new_items_allow_fractional_quantities",
        "program_payment_holds",
        # feature switches
        "feature_estimates",
        "feature_purchase_orders",
        "feature_payroll",
        "feature_budgets",
        "feature_fixed_assets",
        "feature_reseller_permits",
        "feature_foreign_currency",
        "feature_union_payroll",
        "feature_portal_timesheets",
        "feature_brokerage",
        "feature_property_management",
        "feature_online_payments",
        "feature_email_reminders",
        "feature_classes",
        "union_stub_employer_funds",
        # late fees and reminders: the rules, not anything sent
        "late_fee_enabled",
        "late_fee_rate",
        "late_fee_grace_days",
        "invoice_reminders_auto",
        "invoice_reminders_billed_sub_to",
        "auto_email_pause_reminders",
        "auto_email_pause_statements",
        "auto_email_pause_letters",
    }
)

# The accounts the app made for itself are remembered by id under this
# prefix (app/services/system_accounts.py). The accounts are copied with
# their ids, so what remembers them is copied too, and the new company's own
# are dropped with the starter chart they pointed into.
COPIED_SETTING_PREFIXES = ("system_account_",)

# Never copied, each for the reason beside it. A key that is on no list is
# not copied either; the lists exist so that is a decision.
NEVER_COPIED_SETTINGS = frozenset(
    {
        # the company's identity: typed for the new company
        "company_name",
        "display_name",
        "company_address1",
        "company_address2",
        "company_city",
        "company_state",
        "company_zip",
        "company_phone",
        "company_email",
        "company_website",
        "company_tax_id",
        "company_license",
        "company_logo_path",
        "entity_type",
        "llc_tax_election",
        "operator_name",
        "operator_email",
        # sign-in and the session
        "auth_password_hash",
        # which firm profile the company belongs to: the new company gets
        # its own when it is made (firm_users.seed), never the template's
        "firm_id",
        "session_secret",
        "company_session_id",
        "sign_in_restore_mark",
        "ask_password_on_start",
        "install_updates_in_app",
        # the counters start fresh
        "invoice_next_number",
        "estimate_next_number",
        # the closing date and its password
        "closing_date",
        "closing_date_password",
        "closing_date_no_password",
        # outgoing mail: the server, the account, its password and tokens,
        # and the addresses mail is copied or redirected to
        "smtp_host",
        "smtp_port",
        "smtp_user",
        "smtp_password",
        "smtp_from_email",
        "smtp_from_name",
        "smtp_use_tls",
        "smtp_always_cc",
        "smtp_always_bcc",
        "email_auth",
        "email_oauth_client_id",
        "email_oauth_tenant",
        "email_oauth_client_secret",
        "email_oauth_refresh_token",
        "email_oauth_account",
        "email_oauth_connected_at",
        "email_oauth_refreshed_at",
        "email_oauth_pending",
        "email_safe_mode_enabled",
        "email_safe_mode_redirect_to",
        "invoice_reminders_last_run",
        # payment processors: keys, ids, and everything that turns one on
        "stripe_enabled",
        "stripe_publishable_key",
        "stripe_secret_key",
        "stripe_webhook_secret",
        "stripe_invoicing_enabled",
        "stripe_invoicing_key",
        "paypal_enabled",
        "paypal_environment",
        "paypal_client_id",
        "paypal_client_secret",
        "paypal_webhook_id",
        "square_enabled",
        "square_environment",
        "square_access_token",
        "square_location_id",
        "square_webhook_signature_key",
        "square_notification_url",
        "stripe_clearing_enabled",
        "stripe_clearing_account_id",
        "stripe_fee_account_id",
        "paypal_clearing_enabled",
        "paypal_clearing_account_id",
        "paypal_fee_account_id",
        "square_clearing_enabled",
        "square_clearing_account_id",
        "square_fee_account_id",
        # bank feeds: the connection and what it has seen
        "simplefin_access_url",
        "simplefin_account_map",
        "simplefin_reversed",
        "simplefin_accounts_cache",
        "simplefin_last_sync",
        "simplefin_feed_last_sync",
        "simplefin_only_accounts",
        "simplefin_not_before",
        "mercury_api_token",
        "mercury_webhook_secret",
        "ledgersync_client_token",
        # the bank an ACH file draws on
        "ach_bank_routing",
        "ach_bank_name",
        "ach_immediate_origin",
        "ach_company_id",
        "ach_company_account",
        # facts about this employer, not a way of working
        "payroll_wa_pfml_employer_share",
        "payroll_or_paid_leave_employer_share",
        # how this company's own chart came to be
        "chart_setup_source",
        "chart_setup_ready_at",
        # written for one company's statements
        "statements_pack_report_text",
        "statements_pack_report_date",
        "statements_pack_notes",
        # backups: a new company keeps what it is given when it is made
        "backup_at_close",
        "backup_at_close_keep",
        "backup_at_close_failed",
        # marks the app keeps for itself
        "developer_sandbox",
        "benefit_billing_tracked_from",
        "brokerage_trust_state",
        "brokerage_bank_closed_days",
        "labor_pay_withheld",
        "audit_save_id",
    }
)

# Never copied by what the key starts with: whole areas that are a
# connection to somewhere else, or one company's own state.
NEVER_COPIED_SETTING_PREFIXES = (
    "ai_",  # the AI assistant's provider, key and model
    "switchboard_",  # Connect to AI assistant
    "accountants_copy_",
    "simplefin_",
    "mercury_",
    "ledgersync_",
    "stripe_",
    "paypal_",
    "square_",
    "smtp_",
    "email_oauth_",
    "oidc_",  # single sign-on
    "qbo_",  # a retired connector's tokens
    "backup_",  # backup destinations and their credentials
    "ach_",
    "auth_",
    "session_",
)


def setting_is_copied(key: str) -> bool:
    """Whether a template's setting goes into a new company. A key under a
    never-copied prefix is never copied, whatever else names it."""
    if key in NEVER_COPIED_SETTINGS or key.startswith(NEVER_COPIED_SETTING_PREFIXES):
        return False
    return key in COPIED_SETTINGS or key.startswith(COPIED_SETTING_PREFIXES)


def setting_is_decided(key: str) -> bool:
    """Whether someone has said what happens to this setting: it is on the
    copy list or on a never-copied list."""
    return (
        key in COPIED_SETTINGS
        or key.startswith(COPIED_SETTING_PREFIXES)
        or key in NEVER_COPIED_SETTINGS
        or key.startswith(NEVER_COPIED_SETTING_PREFIXES)
    )


# ---------------------------------------------------------------------------
# Refusals
# ---------------------------------------------------------------------------

NOT_ON_DATABASES = (
    "Starting a company from a template, and making companies from a "
    "spreadsheet, work where each company is a file (the desktop app and the "
    "Windows Server Edition). This server keeps its companies as PostgreSQL "
    "databases, so make each one with + New Company."
)
TEMPLATE_UNKNOWN = "That company is not in this install's list of companies."
TEMPLATE_NOT_YOURS = (
    "You can start a company only from one you are an administrator of. Open "
    "that company, sign in as an administrator there, and make the new "
    "company from it."
)
TEMPLATE_UNREADABLE = (
    "The template company could not be read, so no company was made. Open "
    "it to check it, then try again."
)
COPY_FAILED = (
    "The company could not be filled in from the template, so it was not "
    "made. Check the logs for details."
)
MONTH_REFUSAL = "The first month of the fiscal year must be a month, 1 to 12."
MONTH_ON_PERIOD_CALENDAR = (
    "The template keeps a calendar of weeks, not months, so its fiscal year "
    "cannot start in a month typed here. Leave the first month blank."
)


def type_differs(template_name: str, template_type: str) -> str:
    from app.services.company_type import COMPANY_TYPES

    word = COMPANY_TYPES.get(template_type, template_type)
    return said(
        "A company started from {} is a {} company, as the template is. "
        "Leave the company type blank, or choose that one.",
        template_name,
        word,
    )


# ---------------------------------------------------------------------------
# Reading the template
# ---------------------------------------------------------------------------


@dataclass
class Snapshot:
    """What was read from a template: the rows of each copied table, the
    copied settings, and what the template is called."""

    name: str
    file: str
    company_type: str
    tables: dict[str, list[dict]] = field(default_factory=dict)
    settings: dict[str, str | None] = field(default_factory=dict)


def _tables() -> dict:
    import app.models  # noqa: F401  (every table is registered)
    from app.database import Base

    return Base.metadata.tables


def read_template(db: Session, *, name: str, file: str) -> Snapshot:
    """Read what is copied out of the template company ``db`` is open on.
    Only the listed columns and settings are ever selected."""
    from app.models.settings import Settings
    from app.services.company_type import DEFAULT_COMPANY_TYPE, STORED_AS
    from app.services.crypto import is_encrypted

    tables = _tables()
    snap = Snapshot(name=name, file=file, company_type=DEFAULT_COMPANY_TYPE)
    for table_name, spec in COPIED_TABLES.items():
        table = tables[table_name]
        columns = [table.c[c] for c in spec.columns]
        rows = db.execute(select(*columns)).mappings().all()
        snap.tables[table_name] = [dict(r) for r in rows]
    for row in db.query(Settings.key, Settings.value).all():
        if not setting_is_copied(row.key):
            continue
        if row.value is not None and is_encrypted(row.value):
            # nothing on the copy list is stored encrypted; a value that is
            # was put there by something this list does not know about
            continue
        snap.settings[row.key] = row.value
    stored = (snap.settings.get("company_type") or "").strip()
    snap.company_type = STORED_AS.get(stored, stored) or DEFAULT_COMPANY_TYPE
    return snap


# ---------------------------------------------------------------------------
# Filling the new company
# ---------------------------------------------------------------------------


def _chunks(rows: list[dict], size: int = 400):
    for start in range(0, len(rows), size):
        yield rows[start : start + size]


def apply_snapshot(session: Session, snap: Snapshot) -> dict:
    """Put the template's setup into the new company ``session`` is open on,
    in place of the starter one. The caller commits. Returns how many rows
    of each table were copied."""
    from app.models.settings import Settings

    tables = _tables()
    for table_name in COPIED_TABLES:
        session.execute(tables[table_name].delete())
    counts = {}
    for table_name in COPIED_TABLES:
        rows = snap.tables.get(table_name) or []
        for chunk in _chunks(rows):
            session.execute(tables[table_name].insert(), chunk)
        counts[table_name] = len(rows)

    # What the starter chart's own accounts were remembered as goes with the
    # starter chart; the template's take their place.
    for row in session.query(Settings).all():
        if row.key.startswith(COPIED_SETTING_PREFIXES):
            session.delete(row)
    session.flush()
    for key, value in snap.settings.items():
        row = session.query(Settings).filter(Settings.key == key).first()
        if row is None:
            session.add(Settings(key=key, value=value))
        else:
            row.value = value
    session.flush()
    return counts


def _audit(session: Session, snap: Snapshot, counts: dict, username: str | None):
    from app.services.audit import log_event

    log_event(
        session,
        table_name="company",
        record_id=0,
        action="INSERT",
        new_values={
            "started_from": snap.name,
            "template_file": snap.file,
            "copied": ", ".join(f"{n} {t}" for t, n in counts.items() if n),
            "settings_copied": len(snap.settings),
        },
        source="admin",
        username=username,
    )


# ---------------------------------------------------------------------------
# The first month and the legal entity typed for a new company
# ---------------------------------------------------------------------------


def clean_month(value) -> str | None:
    """ "1".."12" for a first month of the fiscal year, or None when it is
    not one. Blank is the default and comes back as ""."""
    text = str(value if value is not None else "").strip()
    if not text:
        return ""
    if text.isdigit() and 1 <= int(text) <= 12:
        return str(int(text))
    return None


def entity_refusal(entity_type: str | None) -> str | None:
    from app.routes.settings import ENUM_SETTINGS

    if not entity_type or entity_type in ENUM_SETTINGS["entity_type"]:
        return None
    return "entity_type must be one of: " + ", ".join(
        sorted(x for x in ENUM_SETTINGS["entity_type"] if x)
    )


def _apply_typed(session: Session, month: str, entity_type: str | None) -> None:
    """The first month and the legal entity, as first-run setup would save
    them: the entity also gives a chart whose equity accounts are still the
    untouched starter ones the accounts of that entity, and leaves a chart
    that has been edited as it is (app/services/entity_equity.py)."""
    from app.services.settings_service import (
        entity_info,
        get_all_settings,
        set_setting,
    )

    if month:
        set_setting(session, "fiscal_year_start_month", month)
    if entity_type:
        from app.services.entity_equity import apply_entity_equity

        set_setting(session, "entity_type", entity_type)
        session.flush()
        apply_entity_equity(session, entity_info(get_all_settings(session)))


# ---------------------------------------------------------------------------
# Making the company
# ---------------------------------------------------------------------------


def _refused(sentence: str) -> dict:
    return {"success": False, "error": sentence}


def make_company(
    db: Session,
    name: str,
    database_name: str | None = None,
    description: str | None = None,
    *,
    company_type: str | None = None,
    template: Snapshot | None = None,
    fiscal_year_start_month=None,
    entity_type: str | None = None,
    username: str | None = None,
) -> dict:
    """+ New Company with the parts this stage adds: a template to start
    from, and the first month and legal entity typed for it. With none of
    them it is company_service.create_company and nothing else.

    The company is made the normal way first (so whatever a new company
    normally gets, it gets), then filled in. If the filling fails, the new
    company file is taken back: nothing half-made is left."""
    from app.services import company_type as types

    month = clean_month(fiscal_year_start_month)
    if month is None:
        return _refused(MONTH_REFUSAL)
    refused = entity_refusal(entity_type) or types.refusal(company_type)
    if refused:
        return _refused(refused)
    extras = bool(template or month or entity_type)
    if extras and not company_service._is_sqlite():
        return _refused(NOT_ON_DATABASES)

    if template is not None:
        if company_type and company_type != template.company_type:
            return _refused(type_differs(template.name, template.company_type))
        company_type = template.company_type
        calendar = template.settings.get("fiscal_calendar") or "months"
        if month and calendar != "months":
            return _refused(MONTH_ON_PERIOD_CALENDAR)
    elif entity_type == "nonprofit_corp" and not company_type:
        # as first-run setup does for a brand-new company (#1705)
        company_type = "nonprofit"

    result = company_service.create_company(
        db, name, database_name, description, company_type=company_type
    )
    if not result.get("success") or not extras:
        return result

    filename = result["file"]
    path = company_service.company_db_path(filename)
    try:
        counts = _fill(path, template, month, entity_type, username)
    except Exception:
        logger.exception("Failed to fill in the new company %s", filename)
        company_service._unmake_company_file(filename, Path(path))
        return _refused(COPY_FAILED)
    if template is not None:
        result = {
            **result,
            "template": {"name": template.name, "file": template.file},
            "copied": counts,
        }
    return result


def _fill(path, template, month, entity_type, username) -> dict:
    engine = create_engine("sqlite:///" + Path(path).as_posix(), hide_parameters=True)
    try:
        with Session(engine) as session:
            counts = {}
            if template is not None:
                counts = apply_snapshot(session, template)
                _audit(session, template, counts, username)
            _apply_typed(session, month, entity_type)
            session.commit()
            return counts
    finally:
        engine.dispose()
