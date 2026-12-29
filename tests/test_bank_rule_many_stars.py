"""A bank rule's pattern is matched piece by piece, in order (2.34.1).

A pattern used to be made into a regular expression, each star a `.*`. A
pattern of many stars against a payee it does not match could then take
minutes to answer, on every read of the bank feed. The match now looks for
each piece once, so it answers at once whatever the number of stars, and
says what the regular expression said."""

import random
import re

import pytest

from app.services.bank_rules_engine import _matches, pattern_parts

KINDS = ("exact", "starts_with", "contains")


def _as_it_was(rule_type: str, pattern: str, payee: str) -> bool:
    parts = [p if p is None else p.lower() for p in pattern_parts(pattern)]
    rx = "".join(".*" if p is None else re.escape(p) for p in parts)
    how = {"exact": re.fullmatch, "starts_with": re.match, "contains": re.search}
    return how[rule_type](rx, payee, re.S) is not None


@pytest.mark.parametrize("kind", KINDS)
def test_a_pattern_of_many_stars_answers_at_once(kind):
    pattern = "a*" * 60 + "b"
    assert _matches(kind, pattern, "a" * 180) is False
    assert _matches(kind, pattern, "a" * 180 + "b") is True


@pytest.mark.parametrize("kind", KINDS)
def test_it_says_what_the_regular_expression_said(kind):
    rng = random.Random(2341)
    letters = "ab \n*"
    seen = {True: 0, False: 0}
    for _ in range(4000):
        pattern = "".join(rng.choice(letters) for _ in range(rng.randint(1, 7)))
        payee = "".join(rng.choice("ab \n") for _ in range(rng.randint(0, 9)))
        parts = pattern_parts(pattern)
        if None not in parts or not any(p and p.strip() for p in parts):
            continue  # no star, or nothing but stars: other rules decide those
        said = _matches(kind, pattern, payee)
        assert said is _as_it_was(kind, pattern, payee), (kind, pattern, payee)
        seen[said] += 1
    assert min(seen.values()) > 50


@pytest.mark.parametrize(
    "kind, pattern, payee, said",
    [
        ("exact", "amzn*seattle", "amzn mktp us seattle", True),
        ("exact", "amzn*seattle", "amzn mktp us seattle wa", False),
        ("exact", "*seattle", "amzn seattle", True),
        ("exact", "amzn*", "amzn", True),
        ("exact", "a*a", "a", False),
        ("starts_with", "amzn*us", "amzn mktp us seattle", True),
        ("starts_with", "*us", "amzn mktp us seattle", True),
        ("starts_with", "mktp*us", "amzn mktp us seattle", False),
        ("contains", "mktp*seattle", "amzn mktp us seattle wa", True),
        ("contains", "seattle*mktp", "amzn mktp us seattle wa", False),
        ("contains", "5\\**coffee", "sq 5* blue coffee", True),
    ],
)
def test_the_pieces_are_found_in_order(kind, pattern, payee, said):
    assert _matches(kind, pattern, payee) is said
