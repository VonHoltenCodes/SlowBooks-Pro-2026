# ============================================================================
# Settings — one key-value table, merged over DEFAULT_SETTINGS on read.
# ============================================================================

from sqlalchemy import Column, Integer, String, Text, DateTime, func

from app.database import Base
from app.services.item_custom_fields import (
    SETTING_DEFAULTS as ITEM_CUSTOM_FIELD_SETTINGS,
)
from app.services.statements_pack import PACK_SETTINGS


class Settings(Base):
    __tablename__ = "settings"

    id = Column(Integer, primary_key=True, index=True)
    key = Column(String(100), unique=True, nullable=False)
    value = Column(Text, nullable=True)
    updated_at = Column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# Default settings keys
DEFAULT_SETTINGS = {
    # Receipt-scanning engine preference: "auto" = platform-native engine
    # first (Windows OCR / Apple Vision), tesseract fallback; "tesseract"
    # = prefer tesseract when installed (sharper region reads). The
    # SLOWBOOKS_OCR_ENGINE env var (support tool) outranks this.
    "ocr_engine": "auto",
    # Company type drives the vocabulary (Customer/Donor, Invoice/Pledge,
    # Class/Fund ...), the nonprofit nav items and reports, the default
    # dashboard layout and the on-demand net-asset accounts. Data never
    # changes name; only what is rendered. business | nonprofit | construction
    "company_type": "business",
    "company_name": "My Company",
    # Display name, a trade name or DBA (#679): printed in place of the company
    # name on the customer's documents (invoice, sales receipt, estimate,
    # statement, credit memo), the invoice and statement emails and the public
    # pay page. Tax and payroll forms keep company_name, the legal name. Empty
    # prints the company name, as before.
    "display_name": "",
    # First month of the fiscal year, "1"-"12" (#444). "1" = the calendar
    # year (the default) and changes nothing. Moves reports' fiscal-year
    # presets and default periods, the dashboard's profit card and nonprofit
    # FY-to-date; payroll forms (W-2, 941) stay on the calendar year by law.
    "fiscal_year_start_month": "1",
    # The fiscal calendar (#1504, app/services/fiscal_calendar.py): months
    # (the default, as above) | periods_13 (13 four-week periods) | 445 |
    # 454 | 544 (12 periods in quarters of 13 weeks). A period calendar's
    # 52/53-week year ends on fiscal_year_end_weekday (monday..sunday), the
    # last one in fiscal_year_end_month ("1"-"12") or the one nearest that
    # month's end (fiscal_year_end_rule: last | nearest); the 53rd week goes
    # to fiscal_extra_week_period ("last" or a period number). A company on
    # months may move to a period calendar once; after that none of these
    # change (fiscal_year.calendar_refusals). No stored data changes.
    "fiscal_calendar": "months",
    "fiscal_year_end_weekday": "saturday",
    "fiscal_year_end_month": "12",
    "fiscal_year_end_rule": "last",
    "fiscal_extra_week_period": "last",
    # Which basis the Profit & Loss and Balance Sheet run on unless the
    # report says otherwise (#483, docs/design/cash-basis.md): accrual |
    # cash. Every other report reads accrual until it takes the switch.
    "report_basis": "accrual",
    # Legal entity type (#488) — separate from company_type, and placed away
    # from it so a sibling PR editing that line merges cleanly. Drives which
    # federal return the company files (Schedule C only for a sole proprietor
    # or a single-member LLC taxed as one). "" = unset, so existing companies
    # see no change until they choose. llc_tax_election is only meaningful
    # when entity_type == "llc". Books never change; this is tax form only.
    # entity_type: sole_proprietor | general_partnership | limited_partnership
    #              | llp | llc | c_corp | s_corp | nonprofit_corp
    # llc_tax_election: disregarded | partnership | s_corp | c_corp
    "entity_type": "",
    "llc_tax_election": "",
    # Account numbers on the chart (#567). "true" (the default) is how it
    # always was: a label reads "6100 - Name", the chart has a Number
    # column, accounts list by number, and the chart import hands a
    # numberless row the next free number. "false" is for a company that
    # does not number its accounts: every label, picker, report and PDF
    # prints the name alone, accounts list by name within their type, the
    # chart hides the column, and an imported row with no number stays
    # unnumbered. A number is optional on the form either way; an account
    # with one keeps it. The seeded chart keeps its numbers, and the
    # control accounts are still found by theirs (control_accounts.py).
    "use_account_numbers": "true",
    "company_address1": "",
    "company_address2": "",
    "company_city": "",
    "company_state": "",
    "company_zip": "",
    "company_phone": "",
    "company_email": "",
    "company_website": "",
    "company_tax_id": "",
    # Construction mode: the contractor's license number, printed in the
    # estimate PDF's header, and the default terms / inclusions / exclusions
    # text a new construction estimate starts with (editable on each one).
    "company_license": "",
    "estimate_terms": "",
    # How a construction estimate is priced (#774): "line_markup", each line
    # its cost plus its own markup, or "commercial_bid", lines at cost with
    # packages, allowances, alternates and four markups under the subtotal.
    # Commercial bid is the default, so a construction company keeps the bid
    # sheet it has unless it picks markup per line. The default markup percent
    # (0 to 1000, blank is 0) prefills a new line in the markup per line form.
    "estimate_style": "commercial_bid",
    "estimate_default_markup_pct": "",
    # Bill job costs (#1206): the item a billed job cost goes on when its
    # bill line has none, the item a markup shown on its own line goes on,
    # and the markup percent the Job costs to bill panel starts with (0 to
    # 999.9999, blank is 0). All empty until the company sets them; the
    # panel asks for an item when none is set.
    "job_cost_item_id": "",
    "job_cost_markup_item_id": "",
    "job_cost_markup_pct": "",
    "operator_name": "",
    "operator_email": "",
    # Desktop: "true" signs the company out whenever the app is quit, so the
    # next start asks for the password (services/auth.py). Off by default.
    "ask_password_on_start": "false",
    # Desktop app on Windows and macOS (#765): "true" offers Update now on the
    # update banner, which downloads, verifies and opens the installer. Off by
    # default; the update check itself is always on and has no setting.
    "install_updates_in_app": "false",
    "default_terms": "Net 30",
    "default_tax_rate": "0.0",
    # Construction: the use tax a contractor self-assesses on materials it
    # buys untaxed for a "contractor pays" job, a PERCENT like
    # default_tax_rate. Empty is the default tax rate.
    "use_tax_rate": "",
    # "false" starts every new sales line (invoice, estimate, sales receipt,
    # credit memo, recurring, Quick Entry) and every new item untaxed (#486):
    # a service company that charges no sales tax stops unticking the Tax box
    # line by line. "true" (the default) is how it always was. A line or an
    # item that says is_taxable keeps what it says; a tax-exempt customer
    # still makes every line untaxed.
    "new_lines_taxable": "true",
    "invoice_prefix": "",
    "invoice_next_number": "1001",
    "estimate_prefix": "E-",
    "estimate_next_number": "1001",
    "invoice_notes": "Thank you for your business.",
    "invoice_footer": "",
    # Giving statements (#415, nonprofit mode): the ministry's own footer on
    # the year-end statement (its address, website, EIN, a verse) replaces the
    # old product footer. Plain text with line breaks, escaped on the page;
    # empty prints what printed before, minus the product name. The opening
    # message is a saved giving-statement message (invoice_messages table), not
    # a settings key. The IRS sentence is always printed and is not editable.
    "giving_statement_footer": "",
    # Feature 10: Closing Date Enforcement
    "closing_date": "",
    "closing_date_password": "",
    # with no closing-date password, a change in the closed period is
    # refused ("refuse") or warned about and saved once a signed-in person
    # confirms it ("warn", #1277)
    "closing_date_no_password": "refuse",
    # Feature 8: SMTP Email
    "smtp_host": "",
    "smtp_port": "587",
    "smtp_user": "",
    "smtp_password": "",
    "smtp_from_email": "",
    "smtp_from_name": "",
    "smtp_use_tls": "true",
    # how the SMTP sign-in is made: "password", "google" or "microsoft"
    "email_auth": "password",
    "email_oauth_client_id": "",
    "email_oauth_tenant": "",
    "email_oauth_client_secret": "",
    "email_oauth_refresh_token": "",
    "email_oauth_account": "",
    "email_oauth_connected_at": "",
    "email_oauth_refreshed_at": "",
    "email_oauth_pending": "",
    # Copied on every email the program sends (#611): comma-separated
    # addresses; Cc shows to the recipient, Bcc does not.
    "smtp_always_cc": "",
    "smtp_always_bcc": "",
    # Feature 15: Company Logo
    "company_logo_path": "",
    "invoice_show_logo": "true",
    # Logo only (#682): "true" prints the logo without the company-name
    # heading on the customer's documents (invoice, sales receipt, estimate,
    # statement, credit memo), for a logo that already carries the name. Only
    # when a logo prints: without one the heading stays, so a document never
    # goes out nameless. The address block prints either way.
    "invoice_logo_only": "false",
    # How big the logo prints on the forms: small | medium | large | xlarge.
    # Small is the size it always printed, 60 px tall and 200 px wide at most
    # (pdf_service.LOGO_SIZES).
    "invoice_logo_size": "small",
    # the Amount Due box beside Bill To on invoices and pledges (#680)
    "invoice_show_amount_due": "true",
    # The company's own logo in SlowBooks Pro (2.32.0): "true" shows the logo
    # above in the top bar while signed in, on the sign-in screen and beside
    # the company in the lists of companies (app/services/company_logo.py).
    # Off by default; an administrator's, offered only once a logo is set.
    "company_logo_in_app": "false",
    # The installed app's icon (2.33.0): which picture the manifest's icons
    # and the apple-touch-icon are drawn from (app/services/app_icon.py):
    # the turtle, a dark turtle, a turtle silhouette, the turtle in a
    # Santa hat, the company logo
    # (company_logo) or an icon an administrator uploaded (custom:<id>), and
    # the colour transparent parts are drawn on (white, black or dark). An
    # administrator's.
    "app_icon": "turtle",
    "app_icon_background": "white",
    # Report PDF paper size: letter | a4
    "pdf_paper_size": "letter",
    # Pre-printed check stock (#440, from discussion #354). "plain" prints
    # the full voucher — labels, lines, borders and the two stubs — as it
    # always has. "preprinted" prints only the values (payee, amount, amount
    # in words, date, memo) onto stock that already carries "PAY TO THE ORDER
    # OF", the MEMO and signature lines and the borders; the stubs are
    # unchanged. The nudge shifts the check portion only (not the stubs) to
    # line the values up with the pre-printed boxes, in inches from -0.5 to
    # +0.5. Stored as a decimal string.
    "check_stock": "plain",
    # Check position (#727): "bottom" prints stub / stub / check as it
    # always has; "top" prints the check face in the top third and two
    # vouchers below it, for QuickBooks Desktop's standard voucher stock.
    # The stock and the nudges apply to the face in either position.
    "check_position": "bottom",
    # Check memo (#800): what a bill payment's check memo carries when
    # none is typed on the payment: "reference" (the bill's invoice number,
    # "Invoice 196132"), "memo" (the bill's whole memo, as before) or "none".
    "check_memo": "reference",
    "check_nudge_x_in": "0",
    "check_nudge_y_in": "0",
    # Blank check stock (#739): "true" prints what pre-printed stock would
    # carry — the logo, the bank's name and city, the fractional routing
    # number and the MICR line from the bank account's check details — on
    # the plain layout, with every field where it already prints. The MICR
    # amount field is left for the bank of first deposit unless
    # check_micr_amount is "true".
    "check_blank_stock": "false",
    "check_micr_amount": "false",
    # The dollar sign on the amount in figures (#799): "true" prints the
    # amount box as "1,234.56", for check stock that prints its own "$"
    # beside the box. The amount in words, the stubs and the vouchers keep
    # theirs; plain, pre-printed and blank stock and the test check alike.
    "check_amount_no_dollar_sign": "false",
    # Asterisks before the amount in figures (#1239): "true" prints the
    # amount box as "$**1,234.56" ("**1,234.56" with the sign left off), so
    # nothing can be written in front of it.
    "check_amount_asterisk_fill": "false",
    # Per-field check layout (#749): each value on the check face (payee,
    # payee address, date, amount in figures, amount in words, memo) moved,
    # sized and bolded on its own, on top of the nudges, as JSON of what
    # differs from today's face (settings_service._clean_check_field_layout).
    # "" is today's layout, so a company that never sets it sees no change.
    "check_field_layout": "",
    # Deposit slip stock (#798): "plain" prints SlowBooks' own deposit slip
    # (#260) on plain paper, as it always has. "preprinted" prints only the
    # figures — the date, the account, the cash, each check's number and
    # amount, the checks subtotal and the total — onto the bank's
    # pre-printed slip, each where deposit_slip_layout puts it (JSON of what
    # differs from settings_service.DEPOSIT_SLIP_DEFAULTS, "" for none), with
    # no labels, no MICR line and no routing or account digits. The nudges
    # shift the whole slip, in inches from -0.5 to +0.5.
    "deposit_slip_stock": "plain",
    "deposit_slip_layout": "",
    "deposit_slip_nudge_x_in": "0",
    "deposit_slip_nudge_y_in": "0",
    # Opening-balance wizard readiness metadata
    "chart_setup_source": "",
    "chart_setup_ready_at": "",
    # Multi-currency: ISO code the general ledger is kept in
    "home_currency": "USD",
    # Stripe Online Payments
    "stripe_enabled": "false",
    "stripe_publishable_key": "",
    "stripe_secret_key": "",
    "stripe_webhook_secret": "",
    # Send an invoice through Stripe Invoicing (#1692): off until a company
    # turns it on. A restricted key of its own, listed in SECRET_KEYS.
    "stripe_invoicing_enabled": "false",
    "stripe_invoicing_key": "",
    # PayPal Online Payments
    "paypal_enabled": "false",
    "paypal_environment": "sandbox",  # sandbox | live
    "paypal_client_id": "",
    "paypal_client_secret": "",
    "paypal_webhook_id": "",
    # Square Online Payments
    "square_enabled": "false",
    "square_environment": "sandbox",  # sandbox | production
    "square_access_token": "",
    "square_location_id": "",
    "square_webhook_signature_key": "",
    # Square signs webhooks over the EXACT notification URL registered in
    # its dashboard; set this to that URL (required for webhook verification)
    "square_notification_url": "",
    # Per-provider clearing account (#583). Off by default: a captured
    # payment keeps posting to Undeposited Funds. When on, it posts to the
    # provider's clearing account and the fee to the fee account. The account
    # id settings are "" to use the on-demand defaults ("Stripe Clearing",
    # "Merchant Account Fees", …); a chosen id overrides.
    "stripe_clearing_enabled": "false",
    "stripe_clearing_account_id": "",
    "stripe_fee_account_id": "",
    "paypal_clearing_enabled": "false",
    "paypal_clearing_account_id": "",
    "paypal_fee_account_id": "",
    "square_clearing_enabled": "false",
    "square_clearing_account_id": "",
    "square_fee_account_id": "",
    # SimpleFIN bank feeds (user-held bridge.simplefin.org credential).
    # access_url embeds basic-auth creds — listed in SECRET_KEYS.
    "simplefin_access_url": "",
    "simplefin_account_map": "{}",  # JSON {simplefin id: bank_account_id}
    # JSON [simplefin id, ...]: feeds whose bank connection reports amounts
    # with the opposite sign (deposits negative); imported flipped
    "simplefin_reversed": "[]",
    "simplefin_accounts_cache": "[]",  # last-seen bridge accounts, for the UI
    "simplefin_last_sync": "",
    # JSON {simplefin id: ISO time} (#905): each feed's own last sync, so a
    # feed mapped later gets the first-sync window rather than the overlap
    # after the others' last sync. "" = not kept yet (a connection from
    # before 2.32.0): its mapped feeds are seeded from simplefin_last_sync.
    "simplefin_feed_last_sync": "",
    # What a sync brings in, for this company (Settings → Connections → Bank
    # Feeds, What syncs…). simplefin_only_accounts: JSON [simplefin id, ...]
    # of the accounts the company syncs; every request asks for only those
    # and every answer is cut down to them. "" = every account the connection
    # offers, as before. simplefin_not_before: YYYY-MM-DD, the earliest day a
    # sync brings in; "" = no floor, as before.
    "simplefin_only_accounts": "",
    "simplefin_not_before": "",
    # Mercury read-only feed; mapping and sync state are managed by its routes.
    "mercury_api_token": "",
    "mercury_webhook_secret": "",
    # LedgerSync read-only feed; its client, mapping and sync state are
    # managed by its routes.
    "ledgersync_client_token": "",
    # Make Deposits (#734): the bank account id the Deposits page opens on,
    # and the one listed first under Undeposited Funds in a payment's or a
    # sales receipt's Deposit To. "" = none, the list's own order as before.
    # A deposit or a payment already saved keeps its own account.
    "default_deposit_account_id": "",
    # Make Deposits (#735): a JSON list of the bank account ids the
    # destination list offers (Make Deposits, and the bank accounts in a
    # payment's or a sales receipt's Deposit To); "[]" = every bank account,
    # as before. An account off the list is hidden nowhere else (chart,
    # registers, reports), and a deposit already in it keeps it. The default
    # deposit account above must be on the list, or the list empty.
    "deposit_account_ids": "[]",
    # Pay Bills (#1423) and Enter Expense (#1457): the bank or credit card
    # account id Pay Bills opens on in Pay From Account and Enter Expense
    # opens on in Paid From, from the same list they offer (the chart's
    # active bank and credit card accounts). A bill payment sent through
    # the API without pay_from_account_id pays from it too. "" = none: the
    # Bill Payments picker opens on Select... and Paid From keeps its own
    # starting account, as before; an API payment pays from Checking (and
    # is refused when Checking is inactive, #1906). One
    # since made inactive or deleted is skipped, and they fall back as with
    # none. A bill payment already saved keeps its own account.
    "default_pay_from_account_id": "",
    # Customer deposits and retainers (#1237): a JSON list of liability
    # account ids (active, not a bank or credit card, not a control account)
    # that Record Payment offers in Deposit To, in a group of their own, to
    # apply money held for a customer to its invoices (DR the liability / CR
    # A/R, no money moves). Only Record Payment offers them; a payment to one
    # is applied to invoices in full. "[]" = none, the form as before.
    "customer_deposit_account_ids": "[]",
    # Class tracking (#243): "true" starts every entry form with no class
    # chosen and asks before a transaction is saved without one (it would
    # be reported under Uncategorized); "false" starts the picker on
    # Uncategorized and asks nothing.
    "class_warn_blank": "false",
    # QuickBooks Desktop's warnings (#481), off until a company turns them
    # on under Settings → Transaction Warnings: a transaction dated more
    # than N days before today or after it asks before it saves (the closing date keeps its own lock); a check,
    # register payment or bill payment whose number the bank account
    # already has is a 409 the person answers (keep the number or edit it);
    # saving changes to a transaction already saved asks first.
    "warn_date_past": "false",
    "warn_date_past_days": "90",
    "warn_date_future": "false",
    "warn_date_future_days": "30",
    "warn_duplicate_check_number": "false",
    "warn_edit_transaction": "false",
    # A sale of more of a stock item than is on hand (#642): "false" posts
    # it, as always, and the response says so (a `warnings` list the forms
    # show; the count goes below zero until the receiving bill is entered).
    # "true" refuses it with a 422 naming the item and how many short.
    "inventory_refuse_oversell": "false",
    # Whole quantities (#1885). "true" (as always): a line takes a decimal
    # quantity of any item whose own box allows it. "false": no item takes
    # a fraction anywhere, services and hours billed included, and the
    # item's own box is not shown. The second key is what a new item's box
    # starts as; it is asked only while the first is "true". The rule is
    # services/whole_quantities.py.
    "allow_fractional_quantities": "true",
    "new_items_allow_fractional_quantities": "true",
    # Custom fields on items (#2015, services/item_custom_fields.py): the
    # name of each of the five fields (item_custom1_name ...; "" is a field
    # not in use), and for each field and for the item's Code whether it
    # prints under the lines of a purchase order (item_custom1_print_po,
    # item_code_print_po) and of a bill (..._print_bill). All "false": both
    # documents print exactly as they did before the fields existed.
    **ITEM_CUSTOM_FIELD_SETTINGS,
    # Payment holds from the paperwork (#1569): "true" lets SlowBooks Pro put
    # a Sub's open bill on payment hold when its certificate of insurance has
    # expired, its W-9 is not on file, or an earlier paid bill of the job has
    # no unconditional lien waiver on file, saying it placed the hold and
    # why. "false" (the default) only shows those reasons as suggestions on
    # the bill and in Pay Bills; no bill's behavior changes.
    "program_payment_holds": "false",
    # Sidebar items a company doesn't use, hidden from the menu (#334): a
    # JSON list of nav-link pages ("payroll", "hr-onboarding", …) and nav
    # sections ("section:Payroll & HR"). The pages stay reachable by
    # address. Empty = everything shows.
    "hidden_menu": "[]",
    # The company's optional areas (#1320, Settings → Company → Features):
    # "true" shows the area, "false" hides it from the window (sidebar,
    # pages, Fast Rack, form fields, report cards). On by default, so an
    # upgraded company looks as it did; nothing is deleted and the API is
    # unchanged. app/services/features.py holds the table and the rules.
    "feature_estimates": "true",
    "feature_purchase_orders": "true",
    "feature_payroll": "true",
    "feature_budgets": "true",
    "feature_fixed_assets": "true",
    "feature_reseller_permits": "true",
    "feature_foreign_currency": "true",
    # Union Payroll (#1654) is off until turned on: locals,
    # rate sheets and an employee's home local and classification.
    "feature_union_payroll": "false",
    # Employee Timesheets (#1805), off until turned on: the employee portal's
    # Timesheets tab shows each employee the active customers and jobs.
    "feature_portal_timesheets": "false",
    # A real estate company's brokerage (#1696), off until it is turned on;
    # no other company type is offered it
    "feature_brokerage": "false",
    "feature_property_management": "false",
    # Online Payments and Email Reminders (#1648): on, as every company
    # had them before.
    "feature_online_payments": "true",
    "feature_email_reminders": "true",
    # Classes (#1648): on, as every company had them before; a nonprofit
    # keeps them on whatever this says (its funds are its classes).
    "feature_classes": "true",
    # A union pay stub lists each employer fund contribution in its own
    # section, labeled as paid by the employer and not part of net pay
    # (#1654). On by default; non-union stubs never show it.
    "union_stub_employer_funds": "true",
    # Direct deposit (discussion #211): what the bank needs at the top of
    # an ACH file, saved once so a processed pay run downloads its file
    # from the page. The bank's routing number is the file's destination
    # and the originating DFI; the two 10-character identifiers are the
    # bank's to assign (usually "1" + EIN) and fall back to the EIN; the
    # company account funds the credits and is encrypted at rest.
    "ach_bank_routing": "",
    "ach_bank_name": "",
    "ach_immediate_origin": "",
    "ach_company_id": "",
    "ach_company_account": "",
    # Inventory adjustments post to (#1918): the id of the expense or cost of
    # goods sold account an adjustment's other side posts to, "" for the rule
    # that was always there (5900 when the chart has it, else the item's cost
    # of goods account). inventory_service.adjustment_offset_account_id.
    "inventory_adjustment_account_id": "",
    # Where a pay run posts (#620): the account id for each piece, "" for the
    # seeded account it always used (services/payroll_accounts.py holds the
    # table). Net pay takes a bank account or a liability such as 2300
    # Payroll Liabilities, for wages paid later; the two expenses take an
    # expense or cost of goods sold account; each payable a liability.
    "payroll_net_pay_account_id": "",
    "payroll_wages_account_id": "",
    "payroll_employer_tax_account_id": "",
    "payroll_federal_withholding_account_id": "",
    "payroll_state_withholding_account_id": "",
    "payroll_social_security_account_id": "",
    "payroll_medicare_account_id": "",
    "payroll_futa_account_id": "",
    "payroll_suta_account_id": "",
    "payroll_other_deductions_account_id": "",
    # A state item's own liability account (#1731), "" for the account the
    # other deductions post to; one per item of services/state_items.py.
    "payroll_state_ca_sdi_account_id": "",
    "payroll_state_co_famli_account_id": "",
    "payroll_state_ct_paid_leave_account_id": "",
    "payroll_state_de_paid_leave_account_id": "",
    "payroll_state_dc_pfl_account_id": "",
    "payroll_state_hi_tdi_account_id": "",
    "payroll_state_me_pfml_account_id": "",
    "payroll_state_md_famli_account_id": "",
    "payroll_state_ma_pfml_account_id": "",
    "payroll_state_mn_paid_leave_account_id": "",
    "payroll_state_nj_tdi_account_id": "",
    "payroll_state_nj_fli_account_id": "",
    "payroll_state_ny_sdi_account_id": "",
    "payroll_state_ny_pfl_account_id": "",
    "payroll_state_or_paid_leave_account_id": "",
    "payroll_state_or_transit_account_id": "",
    "payroll_state_ri_tdi_account_id": "",
    "payroll_state_vt_child_care_account_id": "",
    "payroll_state_wa_pfml_account_id": "",
    "payroll_state_wa_cares_account_id": "",
    "payroll_state_wa_lni_account_id": "",
    # The paid-leave employer share as the agency determined it (#825):
    # "yes" (ESD / OED determined it applies), "no" (it does not), or
    # "headcount", the pay run's own count (Washington PFML from 50
    # employees working in Washington, Paid Leave Oregon from 25), the
    # behaviour before the setting. services/state_tax/employer_share.py.
    "payroll_wa_pfml_employer_share": "headcount",
    "payroll_or_paid_leave_employer_share": "headcount",
    # Memorized transactions and recurring invoices (#605): "true" (the
    # default) enters every due auto-enter schedule when the app opens and
    # once a day while it runs, every missed occurrence in order
    # (services/scheduler.py). "false" leaves them to Enter All Due, Enter
    # now, or a server's cron run of scripts/run_recurring.py.
    "auto_enter_on_open": "true",
    # Phase 10: Late Fee Automation
    "late_fee_enabled": "false",
    "late_fee_rate": "1.5",
    "late_fee_grace_days": "15",
    # Collections (#653): "true" lets the app send the due payment reminders
    # itself, once a day, when someone opens it. last_run is the ISO date of
    # that automatic run, so it happens once however often the app loads.
    "invoice_reminders_auto": "false",
    "invoice_reminders_last_run": "",
    # Who is reminded about a sub-customer billed with its parent (a tenant
    # billed with its property): property, tenant or both. The property,
    # whose A/R the invoice sits on, unless chosen otherwise.
    "invoice_reminders_billed_sub_to": "property",
    # Automatic Emails (#1680): "true" pauses that kind of email for the
    # whole company, leaving every other setting and each customer's own
    # boxes as they are (app/services/email_pause.py).
    "auto_email_pause_reminders": "false",
    "auto_email_pause_statements": "false",
    "auto_email_pause_letters": "false",
    # Emailed pay stubs (#1950): the same kind of pause, for the pay stub
    # emails (Settings, Pay Stub Emails), and how many days before the pay
    # date a scheduled send goes (0 is the pay date itself).
    "auto_email_pause_pay_stubs": "false",
    "pay_stub_email_days_before": "1",
    # Hours on a new pay run (#1966): what an hourly employee's Hours box
    # starts at. "80" until it is set; "" (saved blank) starts the box empty,
    # so each employee's hours are typed.
    "pay_run_default_hours": "80",
    # Outbound email safe mode: when "true", every outgoing email (invoices,
    # statements, collection reminders, portal invites, test emails) is
    # redirected to email_safe_mode_redirect_to with CC/BCC stripped so
    # staging or parallel-run testing can never email live contacts.
    "email_safe_mode_enabled": "false",
    "email_safe_mode_redirect_to": "",
    # The Financial Statements Pack's choices (#1446): cash flows, trial
    # balance, cover page, the accountant's report and its letter, the page
    # legend and the basis wording (app/services/statements_pack.py). The
    # defaults print the pack as it printed before.
    **PACK_SETTINGS,
}
