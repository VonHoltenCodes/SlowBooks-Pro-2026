"""What the audit log never shows: password hashes and secrets (2.24.0 gate,
NEW-148).

The audit log snapshots a row's values before and after a change. A user's
``password_hash`` was redacted on INSERT and DELETE but copied on UPDATE,
and a settings row was snapshotted with its value, so the argon2id hash of
the operator's password, the company's session id and the Fernet
ciphertext of the closing-date password were in the log, readable by the
Accountant role, carried in the Accountant's Package and in the
Accountant's Copy. This module is the one list of what is redacted, and
every reader and writer of audit values goes through it: the flush hook
(what is written), ``GET /api/audit`` (what is read, so rows written
before 2.24.0 are redacted too), the package's audit CSV, the Closing Date
Exceptions report, and the copy (whose audit_log is rewritten through it).
"""

from __future__ import annotations

from typing import Any

from sqlalchemy import select

REDACTED = "***"

# Tables whose rows are HR's and payroll's, an administrator's to read: the
# routes that serve them are refused to every other role, or blank the
# private fields (app.main's role gate, the employees router). A snapshot of
# one in the audit log holds those same fields, so the log's readers leave
# these rows out for anyone but an administrator: GET /api/audit, its table
# list and the Accountant's Package's audit CSV.
HR_TABLES = frozenset(
    {
        "employees",
        "employee_bank_accounts",
        "portal_accesses",
        "pay_runs",
        "pay_stubs",
        "pay_stub_benefits",
        "benefit_codes",
        "benefit_rates",
        "employee_groups",
        "employee_group_benefits",
        "employee_benefits",
        "benefit_ytd",
        "garnishment_orders",
        "onboarding_tasks",
        "document_audits",
        "payroll_opening_balances",
        "payroll_opening_quarters",
        "payroll_opening_state_balances",
        "payroll_opening_benefits",
        # a W-2 box 12 amount entered for an employee and a year (#1924)
        "w2_box12_amounts",
        # what a stub paid by union wage row and fund, and by certified
        # payroll class; the plan credits and the reports themselves
        # (2.34.1: their rows hold rates and were left in the log)
        "pay_stub_union_wages",
        "pay_stub_union_funds",
        "pay_stub_certified_entries",
        "prevailing_plan_credits",
        "certified_payroll_classes",
        "certified_payroll_reports",
        # a time-off bank's dollars are its hours at the pay rate (2.34.1)
        "pto_accruals",
        "pto_requests",
        # union payroll (#1654): the locals' wage sheets and fund rates
        "union_locals",
        "union_classifications",
        "union_funds",
        "union_rate_sheets",
        "union_wage_rows",
        "union_fund_rates",
        "union_sheet_extras",
        # the account number with each fund office (piece 3)
        "union_fund_office_accounts",
        # the burden setups of the labor rate sheet (piece 4)
        "union_labor_rate_setups",
        # the sheet's options: a member's fund choices, the steps a run moved
        "employee_union_fund_choices",
        "pay_stub_union_steps",
        # earnings types (#1690) and a stub's lines of them
        "earnings_types",
        "pay_stub_earnings",
        # local taxes (#1691): the jurisdictions and what each stub paid
        "local_tax_jurisdictions",
        "local_tax_rates",
        "pay_stub_local_taxes",
        # emailed pay stubs (#1950): who was sent one, and when a run's go
        "pay_stub_emails",
        "pay_stub_email_schedules",
        # brokerage (#1696): the agents, their plans, what they owe and earn
        "commission_plans",
        "commission_plan_tiers",
        "commission_plan_fees",
        "brokerage_teams",
        "brokerage_agents",
        "agent_charges",
        "agent_charges_taken",
        "brokerage_deals",
        "brokerage_deal_agents",
        "brokerage_deal_referrals",
        "brokerage_deal_bills",
        "trust_accounts",
        "trust_entries",
        "trust_own_entries",
        "trust_statements",
        "brokerage_earnest_held",
    }
)


def _holds(column, text: str):
    """The snapshot's text holds these words, with or without the space a
    JSON writer puts after a colon."""
    from sqlalchemy import Text, cast, or_

    as_text = cast(column, Text)
    return or_(as_text.like(f"%{text}%"), as_text.like(f"%{text.replace(': ', ':')}%"))


def _employee_file_ids(table: str):
    """The ids, in `attachments` or `stored_files`, of an employee's
    documents (a W-4, an I-9): the ones on file now, and the ones the log
    itself saw made or deleted. A change's snapshot holds only the fields
    that moved, so the rows are told by their id, not by their own words."""
    from sqlalchemy import and_, not_, or_, select

    from app.models.attachments import Attachment
    from app.models.audit import AuditLog
    from app.models.stored_files import StoredFile
    from app.services.file_store import KIND_EMPLOYEE_DOCUMENT

    whole = and_(
        AuditLog.table_name == table, AuditLog.action.in_(("INSERT", "DELETE"))
    )
    if table == "attachments":
        on_file = select(Attachment.id).where(Attachment.employee_id.isnot(None))
        # a whole snapshot that does not say "no employee" is an employee's
        nobody = '"employee_id": null'
        in_log = select(AuditLog.record_id).where(
            whole,
            not_(
                or_(
                    _holds(AuditLog.new_values, nobody),
                    _holds(AuditLog.old_values, nobody),
                )
            ),
        )
    else:
        on_file = select(StoredFile.id).where(StoredFile.kind == KIND_EMPLOYEE_DOCUMENT)
        kind = f'"kind": "{KIND_EMPLOYEE_DOCUMENT}"'
        in_log = select(AuditLog.record_id).where(
            whole,
            or_(_holds(AuditLog.new_values, kind), _holds(AuditLog.old_values, kind)),
        )
    return on_file, in_log


def without_hr_rows(query, table_column):
    """The audit query with the HR and payroll tables' rows left out, and
    with them the rows of an employee's documents in the two tables every
    attachment shares."""
    from sqlalchemy import and_, not_, or_

    from app.models.audit import AuditLog

    query = query.filter(table_column.notin_(sorted(HR_TABLES)))
    for table in ("attachments", "stored_files"):
        on_file, in_log = _employee_file_ids(table)
        query = query.filter(
            not_(
                and_(
                    table_column == table,
                    or_(
                        AuditLog.record_id.in_(on_file),
                        AuditLog.record_id.in_(in_log),
                    ),
                )
            )
        )
    return query


# Columns, on any table, whose value is a secret or a digest of one.
REDACT_COLUMNS = frozenset(
    {
        "password_hash",
        "token_hash",
        "token_enc",
        "secret",
        "api_key",
        "api_key_enc",
        "routing_number_enc",
        "account_number_enc",
        # an employee's full Social Security number (#1654): a snapshot says
        # it changed, never what it was or became, ciphertext included
        "ssn_enc",
        "webhook_secret",
        "signing_secret",
        # Stripe Invoicing (#1692): the address of Stripe's page for an
        # invoice takes a payment from whoever holds it, and the send key is
        # what makes a send to Stripe happen once
        "hosted_url",
        "send_key",
    }
)
_REDACT_SUFFIXES = ("_hash", "_enc", "_secret", "_token", "_password")


def _sensitive_setting_keys() -> frozenset:
    from app.services.accountants_copy import KEY_TOKEN
    from app.services.settings_service import (
        _SENSITIVE_KEYS,
        ENCRYPTED_SETTINGS_KEYS,
        FEED_SEEN_KEYS,
    )

    return frozenset(
        {
            *_SENSITIVE_KEYS,
            *ENCRYPTED_SETTINGS_KEYS,
            # what a bank feed saw at the bank: account names and balances
            *FEED_SEEN_KEYS,
            KEY_TOKEN,
            "ai_api_key",
            "closing_date_password",
        }
    )


_SETTING_KEYS: frozenset | None = None


def sensitive_setting_keys() -> frozenset:
    global _SETTING_KEYS
    if _SETTING_KEYS is None:
        _SETTING_KEYS = _sensitive_setting_keys()
    return _SETTING_KEYS


_NOT_SECRETS = frozenset({"must_change_password", "ask_password_on_start"})


def is_secret_column(name: str) -> bool:
    if name in _NOT_SECRETS:
        return False
    return name in REDACT_COLUMNS or name.endswith(_REDACT_SUFFIXES)


def secret_setting_ids(db) -> frozenset:
    """The ids of the settings rows whose value is never shown. The snapshot
    of a changed row holds only what changed, so a row written before its
    key was on the list says `value` and not which setting: its record id
    does."""
    from app.models.settings import Settings

    return frozenset(
        row_id
        for row_id, key in db.query(Settings.id, Settings.key)
        if key in sensitive_setting_keys()
    )


def redact_values(
    table_name: str, values: dict | None, secret_setting: bool = False
) -> dict | None:
    """A copy of a row's snapshot with its secrets replaced by ***: every
    secret column, and a settings row's value when its key is one of the
    secrets (`secret_setting` says so for a snapshot that has no key)."""
    if not isinstance(values, dict):
        return values
    out: dict[str, Any] = {}
    secret_setting = table_name == "settings" and (
        secret_setting or values.get("key") in sensitive_setting_keys()
    )
    for k, v in values.items():
        # a secret is text; a flag (must_change_password, a true/false) says
        # something happened and stays (2.24.0 gate, W-26 / NEW-166)
        if is_secret_column(k) and isinstance(v, str) and v != "":
            out[k] = REDACTED
        elif secret_setting and k == "value" and isinstance(v, str) and v != "":
            out[k] = REDACTED
        else:
            out[k] = v
    return out


def redact_row(row, secret_settings: frozenset = frozenset()) -> dict:
    """An AuditLog row as the API answers it, redacted. `secret_settings` is
    `secret_setting_ids(db)`, read once for the page."""
    secret = row.table_name == "settings" and row.record_id in secret_settings
    return {
        "id": row.id,
        "table_name": row.table_name,
        "record_id": row.record_id,
        "action": row.action,
        "old_values": redact_values(row.table_name, row.old_values, secret),
        "new_values": redact_values(row.table_name, row.new_values, secret),
        "changed_fields": row.changed_fields,
        "timestamp": row.timestamp,
        "source": row.source,
        "username": row.username,
    }


# ── An employee's rate in job labor (2.34.1) ────────────────────────────────

# On a labor line's snapshot, what says the employee's rate or who it is.
_LABOR_LINE_FIELDS = {
    "job_cost_lines": ("rate", "employee_id", "time_entry_id"),
    "field_ticket_lines": ("cost_rate",),
}


def _names_no_employee(table_name: str, values: dict) -> bool:
    """A whole snapshot that says the line is nobody's labor: equipment, a
    material, a cost typed with no employee. A change's snapshot holds only
    the fields that moved, so it cannot say, and is treated as an
    employee's."""
    if "employee_id" not in values:
        return False
    if values["employee_id"] is None:
        return True
    return table_name == "field_ticket_lines" and values.get("line_type") not in (
        None,
        "labor",
    )


def without_labor_pay(table_name: str, values: dict | None) -> dict | None:
    """A copy of a snapshot as a reader without payroll access is given it:
    a labor line's text without the employee's name and rate
    (app.services.labor_text), and on a job cost line or a field ticket
    line that names an employee, no rate and no employee. What was written
    is not changed; this is what is read."""
    if not isinstance(values, dict):
        return values
    from app.services.labor_text import without_pay_deep

    out = without_pay_deep(values)
    fields = _LABOR_LINE_FIELDS.get(table_name)
    if fields and not _names_no_employee(table_name, values):
        for name in fields:
            if name in out:
                out[name] = None
    return out


def row_for_reader(session, row) -> None:
    """An AuditLog row just read in a request whose reader is without
    payroll access: its two snapshots as that reader is given them. Every
    reader of the log gets the row this way (GET /api/audit, a document's
    Activity, the Accountant's Package, Closing Date Exceptions), because
    it is done as the row is loaded (app.models.audit). The row is marked
    unchanged, so nothing is written back."""
    from sqlalchemy.orm.attributes import set_committed_value

    from app.services.labor_text import withheld_from

    if not withheld_from(session):
        return
    word = _imported_pay_word(session, row)
    for column in ("old_values", "new_values"):
        values = row.__dict__.get(column)
        if isinstance(values, dict):
            values = without_labor_pay(row.table_name, values)
            if word:
                if values.get("description"):
                    values["description"] = word
                # the import's own key for the entry ends in the name
                if values.get("source_ref"):
                    values["source_ref"] = None
            set_committed_value(row, column, values)


def _imported_pay_word(session, row) -> str:
    """What stands in for the name on an audit row of an imported paycheck
    or of one of its lines (#1934, app.services.imported_pay); "" for any
    other row. The entry is asked for by id, because a change's snapshot
    holds only the fields that moved."""
    if row.table_name not in ("transactions", "transaction_lines"):
        return ""
    from app.services import imported_pay

    txn_id = row.record_id
    if row.table_name == "transaction_lines":
        txn_id = None
        for column in ("new_values", "old_values"):
            values = row.__dict__.get(column)
            if isinstance(values, dict) and values.get("transaction_id"):
                txn_id = values["transaction_id"]
                break
        if txn_id is None:
            from app.models.transactions import TransactionLine

            txn_id = (
                session.connection()
                .execute(
                    select(TransactionLine.transaction_id).where(
                        TransactionLine.id == row.record_id
                    )
                )
                .scalar()
            )
    return imported_pay.words_by_id(session).get(txn_id, "")
