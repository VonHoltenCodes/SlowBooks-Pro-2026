"""Where a customer statement's documents come from: the database, asked for
one customer, or a whole company read once.

The statement is worked out in one place (routes/reports/receivables.
statement_activity) from what this hands it. Books Check sets every
customer's statement beside that customer's balance (#1843), and asking the
database a dozen questions for each of them would keep the dashboard waiting,
so `everyone=True` reads each kind of document once and picks out each
customer's from memory. Which documents belong to a customer is the same rule
either way."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal
from functools import cached_property

from sqlalchemy import or_
from sqlalchemy.orm import Session, selectinload

from app.models.credit_memos import CreditApplication, CreditMemo, CreditMemoStatus
from app.models.invoices import INVOICE_NOT_POSTED, Invoice
from app.models.payments import Payment, PaymentAllocation

ZERO = Decimal("0")


class StatementSource:
    def __init__(self, db: Session, as_of: date, everyone: bool = False):
        self.db = db
        self.as_of = as_of
        self.everyone = everyone

    # ── the company ──────────────────────────────────────────────────────

    @cached_property
    def words(self):
        from app.services.terminology import terms_from_db

        return terms_from_db(self.db)

    @cached_property
    def home(self) -> str:
        from app.services.currency import home_currency

        return home_currency(self.db)

    # ── who is on the statement ──────────────────────────────────────────

    @cached_property
    def _all_subs(self) -> dict[int, dict[int, str]]:
        from app.models.contacts import Customer

        out: dict[int, dict[int, str]] = defaultdict(dict)
        for sid, name, pid in self.db.query(
            Customer.id, Customer.name, Customer.parent_customer_id
        ).filter(
            Customer.parent_customer_id.isnot(None), Customer.bill_with_parent.is_(True)
        ):
            out[pid][sid] = name
        return out

    def subs(self, customer_id: int) -> dict[int, str]:
        """{id: name} of the sub-customers billed with this one (#638)."""
        if self.everyone:
            return dict(self._all_subs.get(customer_id, {}))
        from app.services.sub_customers import billed_subs

        return {s.id: s.name for s in billed_subs(self.db, customer_id)}

    # ── the documents ────────────────────────────────────────────────────

    def _invoice_query(self):
        return self.db.query(Invoice).filter(
            Invoice.status.notin_(INVOICE_NOT_POSTED), Invoice.date <= self.as_of
        )

    def _payment_query(self):
        return (
            self.db.query(Payment)
            .options(
                selectinload(Payment.allocations).joinedload(PaymentAllocation.invoice)
            )
            .filter(
                or_(Payment.is_voided.is_(False), Payment.is_voided.is_(None)),
                Payment.date <= self.as_of,
            )
        )

    def _memo_query(self):
        return (
            self.db.query(CreditMemo)
            .options(
                selectinload(CreditMemo.applications).joinedload(
                    CreditApplication.invoice
                )
            )
            .filter(
                CreditMemo.status != CreditMemoStatus.VOID,
                CreditMemo.date <= self.as_of,
            )
        )

    @cached_property
    def _invoices_of(self) -> dict[int, list[Invoice]]:
        out = defaultdict(list)
        for inv in self._invoice_query().order_by(Invoice.id):
            out[inv.customer_id].append(inv)
        return out

    @staticmethod
    def _by_customer(docs, applications) -> dict[int, dict[int, object]]:
        """Each document under its own customer and under the customer of
        every invoice it was applied to."""
        out: dict[int, dict[int, object]] = defaultdict(dict)
        for doc in docs:
            out[doc.customer_id][doc.id] = doc
            for a in applications(doc):
                if a.invoice is not None:
                    out[a.invoice.customer_id][doc.id] = doc
        return out

    @cached_property
    def _payments_of(self):
        return self._by_customer(
            self._payment_query().order_by(Payment.id), lambda p: p.allocations
        )

    @cached_property
    def _memos_of(self):
        return self._by_customer(
            self._memo_query().order_by(CreditMemo.id), lambda cm: cm.applications
        )

    @staticmethod
    def _merged(by_customer, ids) -> list:
        out: dict[int, object] = {}
        for cid in ids:
            out.update(by_customer.get(cid, {}))
        return list(out.values())

    def invoices(self, ids: list[int]) -> list[Invoice]:
        """The standing invoices of these customers."""
        if self.everyone:
            return [inv for cid in ids for inv in self._invoices_of.get(cid, ())]
        return self._invoice_query().filter(Invoice.customer_id.in_(ids)).all()

    def payments(self, ids: list[int]) -> list[Payment]:
        """The standing payments of these customers, and those of anyone
        applied to their invoices."""
        if self.everyone:
            return self._merged(self._payments_of, ids)
        paid_here = (
            self.db.query(PaymentAllocation.payment_id)
            .join(Invoice, Invoice.id == PaymentAllocation.invoice_id)
            .filter(Invoice.customer_id.in_(ids))
        )
        return (
            self._payment_query()
            .filter(or_(Payment.customer_id.in_(ids), Payment.id.in_(paid_here)))
            .all()
        )

    def memos(self, ids: list[int]) -> list[CreditMemo]:
        """The standing credit memos, by the same rule."""
        if self.everyone:
            return self._merged(self._memos_of, ids)
        credited_here = (
            self.db.query(CreditApplication.credit_memo_id)
            .join(Invoice, Invoice.id == CreditApplication.invoice_id)
            .filter(Invoice.customer_id.in_(ids))
        )
        return (
            self._memo_query()
            .filter(
                or_(CreditMemo.customer_id.in_(ids), CreditMemo.id.in_(credited_here))
            )
            .all()
        )

    # ── what happened to them ────────────────────────────────────────────

    @cached_property
    def _all_refunds(self) -> dict[str, dict[int, list]]:
        return {}

    def refunds(self, kind: str, document_ids: list[int]) -> dict[int, list]:
        """{payment or credit memo id: its refunds by the day} (#1840)."""
        from app.services.customer_refunds import live_refunds

        def by_document(refunds) -> dict[int, list]:
            out: dict[int, list] = {}
            for r in refunds:
                if r.date <= self.as_of:
                    out.setdefault(r.document_id, []).append(r)
            return out

        if not self.everyone:
            return by_document(live_refunds(self.db, kind, document_ids))
        if kind not in self._all_refunds:
            self._all_refunds[kind] = by_document(live_refunds(self.db, kind))
        found = self._all_refunds[kind]
        return {i: found[i] for i in document_ids if i in found}

    @cached_property
    def _all_returns(self) -> dict:
        from app.services.returned_checks import live_returns

        return live_returns(self.db)

    def returns(self, payment_ids: list[int]) -> dict:
        """{payment id: its return}, those the bank had made by the day
        (#1841)."""
        from app.services.returned_checks import live_returns

        found = (
            self._all_returns if self.everyone else live_returns(self.db, payment_ids)
        )
        return {
            pid: found[pid]
            for pid in payment_ids
            if pid in found and found[pid].date <= self.as_of
        }

    @cached_property
    def _all_fees(self) -> dict:
        from app.services.open_balances import late_fees

        return late_fees(self.db)

    def later_fees(self, invoice_ids: list[int]) -> dict[int, Decimal]:
        """{invoice id: the late fees on it dated after the day}: they are in
        its total, and it did not owe them yet, as the A/R Aging reads it."""
        from app.services.open_balances import late_fees

        fees = self._all_fees if self.everyone else late_fees(self.db, invoice_ids)
        out = {}
        for iid in invoice_ids:
            later = sum((a for d, a in fees.get(iid, ()) if d > self.as_of), ZERO)
            if later:
                out[iid] = later
        return out

    @cached_property
    def _all_on_ledger(self) -> dict[int, list]:
        from app.services import ledger_applications as la

        return la.applied_by(self.db, la.RECEIVABLE)

    def on_ledger(self, payment_ids: list[int]) -> dict[int, list]:
        """{payment id: the journal lines it is applied to} (#1288), those
        dated by the day."""
        from app.services import ledger_applications as la

        found = (
            self._all_on_ledger
            if self.everyone
            else la.applied_by(self.db, la.RECEIVABLE, payment_ids)
        )
        out = {}
        for pid in payment_ids:
            then = [a for a in found.get(pid, ()) if a.date <= self.as_of]
            if then:
                out[pid] = then
        return out

    @cached_property
    def _journal(self) -> dict[int, list]:
        from app.services.control_journal_lines import receivable_lines

        out: dict[int, list] = defaultdict(list)
        # whole: the payment applied to one (#1288) is a line of its own, whole
        for line in receivable_lines(self.db, self.as_of, named_only=True, gross=True):
            out[line.party_id].append(line)
        return out

    def journal(self, ids: list[int]) -> list:
        """The entries on Accounts Receivable that name one of these
        customers and are not a document's own posting (#897)."""
        return [line for cid in ids for line in self._journal.get(cid, ())]
