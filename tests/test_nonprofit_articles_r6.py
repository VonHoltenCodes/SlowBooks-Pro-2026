"""Round 6 of the 2.32.2 gate (M-3): the vocabulary swap keeps the article
agreeing with the word it puts in. A nonprofit's "an invoice" is "a
pledge", never "an pledge", wherever a sentence of ours is reworded
(Terms.text: the error boundary, the PDFs, the reports). The same sentences
are read by terms.js in tests/js/nonprofit_articles_r6.test.cjs, so the two
rules cannot drift apart."""

import json
from pathlib import Path

import pytest

from app.services.terminology import Sentence, Terms, said

CASES = json.loads(
    (Path(__file__).parent / "fixtures" / "article_cases_r6.json").read_text(
        encoding="utf-8"
    )
)


@pytest.mark.parametrize("written,reads", CASES["nonprofit"] + CASES["mac"])
def test_the_article_agrees_on_a_nonprofit(written, reads):
    assert Terms("nonprofit").text(written) == reads


@pytest.mark.parametrize("written,_reads", CASES["nonprofit"] + CASES["mac"])
def test_business_and_construction_read_as_written(written, _reads):
    assert Terms("business").text(written) == written
    assert Terms("construction").text(written) == written


def test_construction_keeps_its_one_word():
    t = Terms("construction")
    assert t.text("a Subcontractor and an invoice") == "a Sub and an invoice"


def test_what_a_person_typed_keeps_its_article():
    """Data inside a sentence is never reworded, and neither is the article
    in front of it."""
    t = Terms("nonprofit")
    s = said("Nothing named {} is an invoice.", "an invoice")
    assert isinstance(s, Sentence)
    assert t.worded(s) == "Nothing named an invoice is a pledge."


def test_an_address_is_still_kept():
    t = Terms("nonprofit")
    assert (
        t.text_keeping_addresses("Send an invoice to an invoice@example.com")
        == "Send a pledge to an invoice@example.com"
    )


def test_the_donor_statement_line_reads_a_pledge():
    """The payment line the Mac read on the donor statement PDF."""
    t = Terms("nonprofit")
    assert t.text("$30.00 not applied to an invoice yet") == (
        "$30.00 not applied to a pledge yet"
    )


def test_no_route_puts_an_in_front_of_a_looked_up_word():
    """ "an {t('invoice')}" reads "an pledge": the phrase goes through
    an_invoice() or text() whole."""
    import re

    app = Path(__file__).parent.parent / "app"
    found = [
        str(p.relative_to(app))
        for p in app.rglob("*.py")
        if re.search(r"""\ban \{t\(["']""", p.read_text(encoding="utf-8"))
    ]
    assert found == []
