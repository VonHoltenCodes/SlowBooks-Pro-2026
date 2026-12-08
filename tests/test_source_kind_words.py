"""A posting's kind in words on the PDF and CSV (bank_register.source_word)
and in Books Check's sentences: a job's own postings read "Grant cost",
"Grant cost reversal" on a nonprofit and "Job cost reversal" on a business
or a construction company, as the screen's sourceWord does."""

from app.services.bank_register import source_word
from app.services.books_check import _source_words
from app.services.terminology import Terms


def test_a_nonprofit_names_a_reversal_a_grant_cost_reversal():
    words = Terms("nonprofit")
    assert source_word("job_cost", words) == "Grant cost"
    assert source_word("job_cost_reversal", words) == "Grant cost reversal"
    assert source_word("job_cost_reversal_void", words) == "Grant cost reversal void"
    assert source_word("job_deposit", words) == "Grant deposit"
    assert source_word("bank_entry", words) == "Bank entry"


def test_a_business_and_a_contractor_read_job_cost_reversal():
    for mode in ("business", "construction"):
        words = Terms(mode)
        assert source_word("job_cost", words) == "Job cost"
        assert source_word("job_cost_reversal", words) == "Job cost reversal"
        assert source_word("job_cost_void", words) == "Job cost void"
        assert source_word("job_deposit", words) == "Job deposit"
    assert source_word("job_cost_reversal") == "Job cost reversal"


def test_kinds_spelled_out_before_read_the_same():
    for kind, word in (
        ("wip_adjustment", "Wip adjustment"),
        ("wip_reversal_void", "Wip reversal void"),
        ("accountants_copy", "Accountants copy"),
        ("qbo_carry_bill_payment_void", "Qbo carry bill payment void"),
    ):
        assert source_word(kind) == word


def test_books_check_names_a_reversal_by_its_entry():
    assert _source_words("job_cost_reversal") == "a job cost entry's reversal"
    assert _source_words("job_cost_reversal_void") == "a job cost entry's reversal"
    assert Terms("nonprofit").text(_source_words("job_cost_reversal")) == (
        "a grant cost entry's reversal"
    )
