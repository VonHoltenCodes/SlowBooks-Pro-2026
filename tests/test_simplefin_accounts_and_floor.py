"""SimpleFIN: only the accounts the .env names, and a date floor.

One SimpleFIN login often reaches personal accounts beside the business
ones, and every request asked the bridge for all of them, so their names and
balances landed in the accounts cache. SLOWBOOKS_SIMPLEFIN_ACCOUNTS names the
account ids a server may fetch: each request asks for only those and each
answer is cut down to them. SLOWBOOKS_SIMPLEFIN_NOT_BEFORE is a day no sync
reaches below, for a company whose earlier weeks are already in the books
from the program it moved from. The bridge is stubbed as in test_simplefin."""

from datetime import date, datetime, time, timezone

import pytest

from app.services import simplefin_service as sf
from tests.test_simplefin import ACCESS_URL, _resp

FLOOR = date(2026, 12, 5)


def _epoch(day, hour=12):
    return int(datetime.combine(day, time(hour), tzinfo=timezone.utc).timestamp())


def _acct(sf_id, txns=()):
    return {
        "id": sf_id,
        "name": f"Account {sf_id}",
        "org": {"name": "Demo Bank"},
        "currency": "USD",
        "balance": "10.00",
        "transactions": list(txns),
    }


def _txn(txn_id, day):
    return {"id": txn_id, "posted": _epoch(day), "amount": "-5.00", "payee": txn_id}


def _bridge(monkeypatch, body):
    """Answer every request with `body`; return the requests made."""
    calls = []

    def fake_send(req, **kw):
        calls.append(req)
        return _resp(json_body=body)

    monkeypatch.setattr(sf, "send", fake_send)
    return calls


@pytest.fixture(autouse=True)
def _no_settings(monkeypatch):
    monkeypatch.delenv(sf.ACCOUNTS_SETTING, raising=False)
    monkeypatch.delenv(sf.NOT_BEFORE_SETTING, raising=False)


# -- the account list -------------------------------------------------------


def test_unset_fetches_every_account_as_before(monkeypatch):
    assert sf.allowed_accounts() is None
    req = sf.build_accounts_request(ACCESS_URL, start_date=date(2026, 11, 1))
    assert "account" not in req["params"]
    calls = _bridge(monkeypatch, {"errors": [], "accounts": [_acct("A"), _acct("B")]})
    data = sf.fetch_accounts(ACCESS_URL, start_date=date(2026, 11, 1))
    assert [a["id"] for a in data["accounts"]] == ["A", "B"]
    assert len(calls) == 1


def test_the_setting_reads_a_comma_separated_list(monkeypatch):
    monkeypatch.setenv(sf.ACCOUNTS_SETTING, " ACT-1 , ACT-2 ")
    assert sf.allowed_accounts() == ["ACT-1", "ACT-2"]
    monkeypatch.setenv(sf.ACCOUNTS_SETTING, "   ")
    assert sf.allowed_accounts() is None  # blank reads as unset
    monkeypatch.setenv(sf.ACCOUNTS_SETTING, " , ,")
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.allowed_accounts()
    assert sf.ACCOUNTS_SETTING in str(exc.value)


def test_every_request_names_the_allowed_accounts(monkeypatch):
    monkeypatch.setenv(sf.ACCOUNTS_SETTING, "ACT-1,ACT-2")
    for kw in ({}, {"balances_only": True}, {"start_date": date(2026, 11, 1)}):
        req = sf.build_accounts_request(ACCESS_URL, **kw)
        assert req["params"]["account"] == ["ACT-1", "ACT-2"]


def test_the_answer_is_cut_down_to_the_allowed_accounts(monkeypatch):
    monkeypatch.setenv(sf.ACCOUNTS_SETTING, "ACT-1")
    _bridge(
        monkeypatch,
        {
            "errors": [
                "Connection to Demo Bank may need attention",
                {"account_id": "ACT-9", "msg": "another account's error"},
                {"account_id": "ACT-1", "msg": "this account's error"},
            ],
            "accounts": [_acct("ACT-9"), _acct("ACT-1"), "not an account"],
        },
    )
    data = sf.fetch_accounts(ACCESS_URL, balances_only=True)
    assert [a["id"] for a in data["accounts"]] == ["ACT-1"]
    assert data["errors"] == [
        "Connection to Demo Bank may need attention",
        {"account_id": "ACT-1", "msg": "this account's error"},
    ]


def test_a_request_not_limited_to_the_accounts_is_refused(monkeypatch):
    monkeypatch.setenv(sf.ACCOUNTS_SETTING, "ACT-1")

    def no_network(url):
        raise AssertionError("the request must be refused before it is sent")

    monkeypatch.setattr(sf, "_assert_public_https", no_network)
    url = "https://bridge.example.com/simplefin/accounts"
    for params in ({}, {"account": "ACT-9"}, {"account": ["ACT-1", "ACT-9"]}):
        with pytest.raises(sf.SimpleFINError) as exc:
            sf.send({"method": "GET", "url": url, "params": params})
        assert "not limited to the accounts" in str(exc.value)


def test_the_claim_asks_for_balances_only(client, monkeypatch):
    from tests.test_simplefin import _token

    calls = []

    def fake_send(req, **kw):
        calls.append(req)
        if req["method"] == "POST":
            return _resp(text=ACCESS_URL + "\n")
        return _resp(json_body={"errors": [], "accounts": [_acct("ACT-1")]})

    monkeypatch.setattr(sf, "send", fake_send)
    r = client.post("/api/simplefin/claim", json={"setup_token": _token()})
    assert r.status_code == 200, r.text
    assert calls[-1]["params"].get("balances-only") == 1


# -- the date floor ---------------------------------------------------------


def test_the_floor_setting(monkeypatch):
    assert sf.not_before() is None
    monkeypatch.setenv(sf.NOT_BEFORE_SETTING, "2026-12-05")
    assert sf.not_before() == FLOOR
    monkeypatch.setenv(sf.NOT_BEFORE_SETTING, "12/05/2026")
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.not_before()
    assert sf.NOT_BEFORE_SETTING in str(exc.value)


def test_the_floor_raises_the_start_date(monkeypatch):
    monkeypatch.setenv(sf.NOT_BEFORE_SETTING, "2026-12-05")
    floor = sf._epoch(FLOOR)
    early = sf.build_accounts_request(ACCESS_URL, start_date=date(2026, 9, 10))
    assert early["params"]["start-date"] == floor
    later = sf.build_accounts_request(ACCESS_URL, start_date=date(2026, 12, 20))
    assert later["params"]["start-date"] == sf._epoch(date(2026, 12, 20))
    open_start = sf.build_accounts_request(ACCESS_URL, end_date=date(2026, 12, 31))
    assert open_start["params"]["start-date"] == floor
    balances = sf.build_accounts_request(ACCESS_URL, balances_only=True)
    assert "start-date" not in balances["params"]


def test_a_window_before_the_floor_asks_for_nothing(monkeypatch):
    monkeypatch.setenv(sf.NOT_BEFORE_SETTING, "2026-12-05")
    calls = _bridge(monkeypatch, {"errors": [], "accounts": [_acct("A")]})
    data = sf.fetch_accounts(
        ACCESS_URL, start_date=date(2026, 11, 1), end_date=date(2026, 12, 5)
    )
    assert data == {"errors": [], "accounts": []}
    assert calls == []


def test_a_transaction_before_the_floor_is_dropped(monkeypatch):
    monkeypatch.setenv(sf.NOT_BEFORE_SETTING, "2026-12-05")
    pending = {"id": "P", "transacted_at": _epoch(date(2026, 12, 1)), "posted": 0}
    _bridge(
        monkeypatch,
        {
            "errors": [],
            "accounts": [
                _acct(
                    "A",
                    [
                        _txn("old", date(2026, 12, 4)),
                        _txn("new", date(2026, 12, 5)),
                        pending,
                    ],
                )
            ],
        },
    )
    data = sf.fetch_accounts(ACCESS_URL, start_date=date(2026, 12, 6))
    assert [t["id"] for t in data["accounts"][0]["transactions"]] == ["new"]


def test_history_skips_the_slices_before_the_floor(monkeypatch):
    monkeypatch.setenv(sf.NOT_BEFORE_SETTING, "2026-12-05")
    calls = _bridge(monkeypatch, {"errors": [], "accounts": [_acct("A")]})
    data = sf.fetch_history(ACCESS_URL, date(2026, 1, 1), date(2026, 12, 20))
    # only the slices that end after the floor are asked for, the first of
    # them from the floor on
    assert (
        data["requests"]
        == len(calls)
        < len(sf.history_windows(date(2026, 1, 1), date(2026, 12, 20)))
    )
    assert calls[0]["params"]["start-date"] == sf._epoch(FLOOR)
    assert all(c["params"]["start-date"] >= sf._epoch(FLOOR) for c in calls)


def test_history_wholly_before_the_floor_still_lists_the_accounts(monkeypatch):
    monkeypatch.setenv(sf.NOT_BEFORE_SETTING, "2026-12-05")
    calls = _bridge(
        monkeypatch,
        {"errors": [], "accounts": [_acct("A", [_txn("x", date(2026, 12, 9))])]},
    )
    data = sf.fetch_history(ACCESS_URL, date(2026, 1, 1), date(2026, 11, 1))
    assert [c["params"].get("balances-only") for c in calls] == [1]
    assert [a["id"] for a in data["accounts"]] == ["A"]
    assert data["accounts"][0]["transactions"] == []
