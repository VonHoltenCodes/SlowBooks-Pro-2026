"""The exchange-rate lookup: only three-letter codes reach the feed's URL,
and a rate is fetched once a day, a failure once every few minutes."""

from decimal import Decimal

import pytest

import app.services.fx_service as fx


@pytest.fixture
def calls(monkeypatch):
    """Record each feed request; USD->CAD answers, every other series fails."""
    made = []

    def fake_fetch(from_code, to_code):
        made.append((from_code, to_code))
        if (from_code, to_code) == ("USD", "CAD"):
            return {
                "rate": Decimal("1.3700"),
                "observation_date": "2026-12-17",
                "series": "FXUSDCAD",
            }
        return None

    monkeypatch.setattr(fx, "_fetch_direct", fake_fetch)
    return made


@pytest.mark.parametrize(
    "code",
    ["US", "USDX", "US1", "U/D", "USD/../x", "USD?recent=9", "ÜSD", " USD"],
)
def test_a_code_that_is_not_three_letters_never_reaches_the_feed(calls, code):
    result = fx.get_rate(code, "CAD")
    assert result["rate"] is None
    assert result["error"] == "invalid currency code"
    assert calls == []


def test_lower_case_codes_still_work(calls):
    result = fx.get_rate("usd", "cad")
    assert result["rate"] == Decimal("1.3700")
    assert calls == [("USD", "CAD")]


def test_a_rate_is_fetched_once_a_day(calls):
    first = fx.get_rate("USD", "CAD")
    second = fx.get_rate("USD", "CAD")
    assert first == second
    assert second["source"] == "bankofcanada-direct"
    assert calls == [("USD", "CAD")]


def test_a_cached_result_cannot_be_changed_by_the_caller(calls):
    fx.get_rate("USD", "CAD")["rate"] = Decimal("0")
    assert fx.get_rate("USD", "CAD")["rate"] == Decimal("1.3700")


def test_a_new_day_fetches_again(calls, monkeypatch):
    fx.get_rate("USD", "CAD")
    key = ("USD", "CAD")
    result, day, expires = fx._cache[key]
    fx._cache[key] = (result, day.replace(year=day.year - 1), expires)
    fx.get_rate("USD", "CAD")
    assert calls == [("USD", "CAD"), ("USD", "CAD")]


def test_a_failure_is_kept_for_a_few_minutes_only(calls, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(fx.time, "monotonic", lambda: now[0])

    assert fx.get_rate("EUR", "JPY")["error"] == "rate unavailable"
    tries = len(calls)  # direct, then both CAD legs
    assert tries == 3

    fx.get_rate("EUR", "JPY")
    assert len(calls) == tries  # still remembered

    now[0] += fx.FAILURE_TTL_SECONDS
    fx.get_rate("EUR", "JPY")
    assert len(calls) == tries * 2  # asked the feed again


def test_same_currency_needs_no_feed(calls):
    assert fx.get_rate("CAD", "CAD")["rate"] == Decimal("1")
    assert calls == []


def test_the_rate_endpoint_refuses_a_bad_code(client, seed_accounts, calls):
    resp = client.get("/api/fx/rate", params={"from_currency": "US/D"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["rate"] is None
    assert body["error"] == "invalid currency code"
    assert calls == []
