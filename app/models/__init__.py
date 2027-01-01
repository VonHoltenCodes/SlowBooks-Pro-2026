from app.models.accounts import Account
from app.models.contacts import Contact, Customer, Vendor
from app.models.items import Item
from app.models.transactions import Transaction, TransactionLine
from app.models.invoices import Invoice, InvoiceLine
from app.models.estimates import Estimate, EstimateLine
from app.models.payments import (
    Payment,
    PaymentAllocation,
    PaymentLedgerApplication,
)
from app.models.banking import BankAccount, BankTransaction, Reconciliation
from app.models.settings import Settings
from app.models.classes import TxnClass  # noqa: F401 — registers the table
from app.models.jobs import Job, SovLine  # noqa: F401 — registers the tables
from app.models.change_orders import (  # noqa: F401 — registers the tables
    ChangeOrder,
    ChangeOrderLine,
)
from app.models.field_tickets import (  # noqa: F401 — registers the tables
    FieldTicket,
    FieldTicketLine,
)
from app.models.billing_schedules import (  # noqa: F401 — registers the tables
    BillingMilestone,
    BillingSchedule,
)
from app.models.preferences import UserPreference  # noqa: F401 — registers the table
from app.models.cost_codes import CostCode  # noqa: F401 — registers the table
from app.models.job_costing import (  # noqa: F401 — registers the tables
    CostType,
    Equipment,
    JobBudget,
    JobCost,
    JobCostLine,
    JobCostToComplete,
)
from app.models.trade_packages import (  # noqa: F401 — registers the tables
    TradePackage,
    TradePackageSection,
)
from app.models.fixed_assets import FixedAsset, FixedAssetType  # noqa: F401
from app.models.in_kind import InKindGift, InKindGiftLine  # noqa: F401
from app.models.nonprofit import (  # noqa: F401 — registers the tables
    AllocationRule,
    AllocationRuleTarget,
    FunctionalAllocation,
    FunctionalAllocationLine,
    RestrictionRelease,
)

# Phase 1: Foundation
from app.models.audit import AuditLog

# Server Edition: user principals
from app.models.users import User  # noqa: F401 — registers the table
from app.models.api_tokens import ApiToken  # noqa: F401 — registers the table

# Phase 2: Accounts Payable
from app.models.purchase_orders import PurchaseOrder, PurchaseOrderLine
from app.models.bills import (
    Bill,
    BillLine,
    BillPayment,
    BillPaymentAllocation,
    BillPaymentLedgerApplication,
)
from app.models.credit_memos import CreditMemo, CreditMemoLine, CreditApplication
from app.models.vendor_credits import (
    VendorCredit,
    VendorCreditLine,
    VendorCreditApplication,
)

# Phase 3: Productivity
from app.models.cost_categories import (  # noqa: F401 — registers the table
    CostCategory,
)
from app.models.payment_terms import PaymentTerm  # noqa: F401 — registers the table
from app.models.recurring import RecurringInvoice, RecurringInvoiceLine
from app.models.memorized import (  # noqa: F401 — registers the tables
    MemorizedTransaction,
    MemorizedTransactionLine,
)

# Phase 4: Communication & Export
from app.models.email_log import EmailLog

# Phase 5: Advanced Integration
from app.models.tax import (  # noqa: F401 — registers the tables
    TaxCategoryMapping,
    TaxLine,
    TaxLineAssignment,
    TaxWorksheet,
)
from app.models.backups import Backup

# Phase 6: Ambitious
from app.models.auth import LoginAttempt
from app.models.companies import Company
from app.models.document_audit import DocumentAudit
from app.models.portal_access import PortalAccess
from app.models.reseller_permit import ResellerPermit
from app.models.payroll import Employee, PayRun, PayStub
from app.models.stub_emails import (  # noqa: F401 — registers the tables
    PayStubEmail,
    PayStubEmailSchedule,
)

# Tier 1: Full payroll / HR system
from app.models.time_entries import TimeEntry
from app.models.pto import PTOPolicy, PTOAccrual, PTORequest
from app.models.bank_accounts import EmployeeBankAccount

# Tier 2: deductions and garnishments
from app.models.deductions import GarnishmentOrder
from app.models.benefits import (
    BenefitCode,
    BenefitRate,
    EmployeeGroup,
    EmployeeGroupBenefit,
    EmployeeBenefit,
    BenefitYTD,
    PayStubBenefit,
)

# Opening YTD balances for a mid-year switch (#433)
from app.models.payroll_opening import (  # noqa: F401 — registers the tables
    PayrollOpeningBalance,
    PayrollOpeningBenefit,
    PayrollOpeningQuarter,
    PayrollOpeningStateBalance,
)

# W-2 box 12 amounts entered by hand: code TT, qualified overtime (#1924)
from app.models.w2_box12 import W2Box12Amount  # noqa: F401 — registers the table

# Tier 3: HR onboarding
from app.models.hr import OnboardingTask

# Invoices sent through Stripe Invoicing (#1692)
from app.models.stripe_invoices import (  # noqa: F401 — registers the tables
    StripeInvoice,
    StripeInvoiceCredit,
)

# A bank feed's statements and check images
from app.models.bank_feed_documents import (  # noqa: F401 — registers the tables
    BankFeedCheckImage,
    BankFeedStatement,
)

# Phase 8: QuickBooks Online
from app.models.qbo_mapping import QBOMapping

# Phase 10: Quick Wins + Medium Effort Features
from app.models.bank_rules import BankRule
from app.models.budgets import Budget
from app.models.attachments import Attachment
from app.models.stored_files import StoredFile
from app.models.email_templates import EmailTemplate
from app.models.invoice_messages import InvoiceMessage

# Phase 11: Inventory + Saved Reports
from app.models.items import InventoryAdjustment, InventoryMovement
from app.models.saved_reports import SavedReport

# Possible Duplicates report (#414): groups kept as "not a duplicate"
from app.models.duplicate_dismissals import DuplicateDismissal  # noqa: F401

__all__ = [
    "Account",
    "Customer",
    "Vendor",
    "Contact",
    "Item",
    "Transaction",
    "TransactionLine",
    "Invoice",
    "InvoiceLine",
    "Estimate",
    "EstimateLine",
    "Payment",
    "PaymentAllocation",
    "PaymentLedgerApplication",
    "BankAccount",
    "BankTransaction",
    "Reconciliation",
    "Settings",
    # Phase 1
    "AuditLog",
    # Phase 2
    "PurchaseOrder",
    "PurchaseOrderLine",
    "Bill",
    "BillLine",
    "BillPayment",
    "BillPaymentAllocation",
    "BillPaymentLedgerApplication",
    "CreditMemo",
    "CreditMemoLine",
    "CreditApplication",
    "VendorCredit",
    "VendorCreditLine",
    "VendorCreditApplication",
    # Phase 3
    "RecurringInvoice",
    "RecurringInvoiceLine",
    "MemorizedTransaction",
    "MemorizedTransactionLine",
    # Phase 4
    "EmailLog",
    # Phase 5
    "TaxCategoryMapping",
    "TaxWorksheet",
    "TaxLine",
    "TaxLineAssignment",
    "Backup",
    # Phase 6
    "Company",
    "Employee",
    "PayRun",
    "PayStub",
    # Tier 1: Full payroll / HR
    "TimeEntry",
    "PTOPolicy",
    "PTOAccrual",
    "PTORequest",
    "EmployeeBankAccount",
    # Tier 2: deductions and garnishments
    "BenefitCode",
    "BenefitRate",
    "EmployeeGroup",
    "EmployeeGroupBenefit",
    "EmployeeBenefit",
    "BenefitYTD",
    "PayStubBenefit",
    "GarnishmentOrder",
    # Tier 3: HR onboarding
    "OnboardingTask",
    # Phase 8
    "QBOMapping",
    # Phase 10
    "BankRule",
    "Budget",
    "Attachment",
    "StoredFile",
    "EmailTemplate",
    "InvoiceMessage",
    # Phase 11
    "InventoryMovement",
    "InventoryAdjustment",
    "SavedReport",
    # Auth audit
    "LoginAttempt",
    # Document audit (tax forms, regulated PDFs)
    "DocumentAudit",
    # Portal access audit
    "PortalAccess",
    # Reseller permits — expiry tracking + manual verification trail
    "ResellerPermit",
]
from app.models.ocr_templates import OcrTemplate  # noqa: F401
from app.models.request_keys import RequestKey  # noqa: F401
from app.models.accountants_copies import AccountantsCopy  # noqa: E402,F401

# Construction billing (#555): registered here too, not only through their
# routes, so every process that imports the models knows every table. The
# cron script (scripts/run_recurring.py) imports the services without the
# web app, and its first invoice could not be flushed: invoices.
# pay_application_id names pay_applications, a table only the routes had
# registered (2.31.1 gate, W-83).
from app.models.pay_applications import PayApplication  # noqa: E402,F401
from app.models.pay_applications import PayApplicationLine  # noqa: E402,F401
from app.models.lien_waivers import LienWaiver  # noqa: E402,F401
from app.models.lien_waivers import IncomingLienWaiver  # noqa: E402,F401
from app.models.lien_waivers import LienNotice  # noqa: E402,F401
from app.models.bills import BillHoldRelease  # noqa: E402,F401
from app.models.job_deposits import JobDeposit  # noqa: E402,F401
from app.models.collections import (  # noqa: F401 — registers the tables
    CustomerStatement,
    InvoiceReminder,
    InvoiceReminderRule,
)
from app.models.bank_check_details import BankCheckDetails  # noqa: E402,F401
from app.models.deposit_lines import DepositOtherLine  # noqa: E402,F401

# Union payroll (#1654): the locals, their classifications and funds, and
# the dated rate sheets; employees.union_local_id names union_locals. Piece
# 2: what a pay stub was paid and charged from a sheet (PayStubUnion*).
# Piece 3: the account number with each fund office, for fund reports.
# Piece 4: the burden setups the labor rate sheet is figured with.
from app.models.union_payroll import (  # noqa: E402,F401
    PayStubUnionFund,
    PayStubUnionWage,
    UnionClassification,
    UnionFund,
    UnionFundOfficeAccount,
    UnionFundRate,
    UnionLaborRateSetup,
    UnionLocal,
    UnionRateSheet,
    UnionSheetExtra,
    UnionWageRow,
)

# Union payroll, piece 5 (#1654): certified payroll jobs and weekly reports,
# prevailing-wage plan credits, and each time entry as a stub paid it.
from app.models.certified_payroll import (  # noqa: E402,F401
    CertifiedPayrollClass,
    CertifiedPayrollJob,
    CertifiedPayrollReport,
    PayStubCertifiedEntry,
    PrevailingPlanCredit,
)

# Earnings types (#1690): the pay items a company sets up itself, and a pay
# stub's lines of them.
from app.models.earnings_types import (  # noqa: E402,F401
    EarningsType,
    PayStubEarning,
)

# Local payroll taxes (#1691): the jurisdictions, their dated rates, and what
# each pay stub was charged from them. employees.*_tax_jurisdiction_id name them.
from app.models.local_tax import (  # noqa: E402,F401
    LocalTaxJurisdiction,
    LocalTaxRate,
    PayStubLocalTax,
)
from app.models.brokerage import (  # noqa: E402,F401
    AgentCharge,
    AgentChargeTaken,
    BrokerageAgent,
    BrokerageDeal,
    BrokerageTeam,
    CommissionPlan,
    CommissionPlanFee,
    CommissionPlanTier,
    DealAgent,
    DealBill,
    DealReferral,
    EarnestHeld,
    TrustAccount,
    TrustEntry,
    TrustOwnEntry,
    TrustStatement,
)

# Leases and the rent roll: registered here so the recurring-invoice run
# (which prices a lease's installment at the rent in effect) knows the tables
# outside the web app too.
from app.models.leases import Lease, LeaseRentStep  # noqa: E402,F401

# The one definition of each derived figure (#1843): create_all makes the
# views and the triggers that keep the stored figures after the tables, as
# start-up and every company opened need them.
from app import db_definitions as _db_definitions  # noqa: E402
from app import db_triggers as _db_triggers  # noqa: E402
from app.database import Base as _Base  # noqa: E402

_db_definitions.register(_Base.metadata)
_db_triggers.read_back(Invoice, Bill, CreditMemo, VendorCredit)
