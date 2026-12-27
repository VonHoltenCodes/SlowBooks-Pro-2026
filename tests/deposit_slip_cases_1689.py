"""Deposits with no fee, as GET /api/deposits/{id} answers them, for the
pin that a slip without a fee prints as it did before #1689
(test_deposit_fee_1689). Rendered on the code before the change, they are
the pages in tests/fixtures/deposit_slip_1689/."""

import datetime

COMPANY = {
    "company_name": "Corner Bakery",
    "company_address1": "1 Main St",
    "company_city": "Springfield",
    "company_state": "IL",
    "company_zip": "60000",
    "company_phone": "555-0100",
}
DAY = datetime.date(2026, 9, 12)


def _payment(n, amount, method, check=""):
    return {
        "transaction_line_id": n,
        "transaction_id": n,
        "date": datetime.date(2026, 9, 10),
        "description": "Payment from Acme Diner",
        "reference": "",
        "source_type": "payment",
        "amount": amount,
        "payment_id": n,
        "received_from": "Acme Diner",
        "check_number": check,
        "payment_reference": "",
        "method": method,
        "document": f"Invoice #{1000 + n}",
    }


def _other(n, name, account, amount, memo="", check="", method=""):
    return {
        "id": n,
        "account_name": account,
        "received_from": name,
        "memo": memo,
        "check_number": check,
        "method": method,
        "amount": amount,
    }


PAYMENTS = [
    _payment(1, 300.0, "Check", "4420"),
    _payment(2, 100.0, "Credit Card"),
    _payment(3, 25.0, "Cash"),
]
OTHERS = [
    _other(1, "Flour Mill Co", "Insurance", 45.5, "Policy refund", "88123", "Check"),
    _other(2, "State Office", "Other Income", 120.0, "Oven rebate"),
]


def _deposit(payments, others, amount, voided=False):
    return {
        "id": 9,
        "date": DAY,
        "reference": "SLIP-9",
        "account_id": 1,
        "account_name": "Checking",
        "amount": amount,
        "items": len(payments) or None,
        "other_items": len(others),
        "voided": voided,
        "reconciled": False,
        "payments": payments,
        "other_lines": others,
        "payments_total": sum(p["amount"] for p in payments),
        "other_total": sum(o["amount"] for o in others),
        "uncleared": [],
        "note": None,
    }


# file name -> (the deposit, the settings it prints under)
PREPRINTED = {**COMPANY, "deposit_slip_stock": "preprinted"}
CASES = {
    "payments": (_deposit(PAYMENTS, [], 425.0), COMPANY),
    "payments_and_other_lines": (_deposit(PAYMENTS, OTHERS, 590.5), COMPANY),
    "other_lines": (_deposit([], OTHERS, 165.5), COMPANY),
    "no_list": (_deposit([], [], 60.0), COMPANY),
    "void": (_deposit([], OTHERS, 590.5, voided=True), COMPANY),
    "preprinted": (_deposit(PAYMENTS, OTHERS, 590.5), PREPRINTED),
}
