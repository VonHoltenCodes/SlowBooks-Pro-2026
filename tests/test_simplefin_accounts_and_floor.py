"""SimpleFIN: the accounts a company syncs, and its first day.

One SimpleFIN login often reaches personal accounts beside the business
ones, and every request asked the bridge for all of them, so their names and
balances landed in the accounts cache. A company names the accounts it syncs
(simplefin_only_accounts): each request asks for only those and each answer
is cut down to them. simplefin_not_before is a day no sync reaches below,
for a company whose earlier weeks are already in the books from the program
it moved from. Both are the company's own settings, chosen in Settings →
Connections → Bank Feeds (What syncs…), since a SimpleFIN connection
belongs to one company; nothing in the .env sets them. With neither set a
sync is what it was. The bridge is stubbed as in test_simplefin."""

import json
import secrets
from datetime import date, datetime, time, timezone

import pytest
from sqlalchemy.orm import sessionmaker

from app.models.banking import BankAccount, BankTransaction
from app.models.settings import DEFAULT_SETTINGS
from app.routes import simplefin as routes
from app.services import simplefin_service as sf
from app.services.settings_service import (
    SettingValueError,
    clean_setting_value,
    get_setting_raw,
    set_setting,
)
from tests.test_simplefin import _bearer, _resp, _token

FLOOR = date(2026, 12, 5)


def _access_url():
    # made up per run: no credential is written into the repo
    user, word = secrets.token_urlsafe(8), secrets.token_urlsafe(16)
    return f"https://{user}:{word}@bridge.example.com/simplefin"


ACCESS_URL = _access_url()


def _epoch(day, hour=12):
    return int(datetime.combine(day, time(hour), tzinfo=timezone.utc).timestamp())


def _acct(sf_id, txns=(), name=None):
    return {
        "id": sf_id,
        "name": name or f"Account {sf_id}",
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


def _connect(db, account_map=None, cache=None, **extra):
    set_setting(db, "simplefin_access_url", ACCESS_URL)
    set_setting(db, "simplefin_account_map", json.dumps(account_map or {}))
    set_setting(db, "simplefin_accounts_cache", json.dumps(cache or []))
    for key, value in extra.items():
        set_setting(db, key, value)
    db.commit()


def _setting(db, key):
    db.expire_all()
    return get_setting_raw(db, key)


def _bank(db, name):
    ba = BankAccount(name=name, bank_name="Demo Bank")
    db.add(ba)
    db.commit()
    return ba


def _summary(sf_id, name):
    return {
        "id": sf_id,
        "name": name,
        "org": "Demo Bank",
        "currency": "USD",
        "balance": "10.00",
    }


# -- the settings ------------------------------------------------------------


def test_the_defaults_are_no_limit():
    assert DEFAULT_SETTINGS[sf.ONLY_ACCOUNTS_KEY] == ""
    assert DEFAULT_SETTINGS[sf.NOT_BEFORE_KEY] == ""
    assert sf.parse_only_accounts("") is None
    assert sf.parse_not_before("") is None


def test_nothing_is_read_from_the_env(monkeypatch):
    # the install-wide .env variables of the first version are gone: a
    # company's own settings are the only source
    monkeypatch.setenv("SLOWBOOKS_SIMPLEFIN_ACCOUNTS", "ACT-9")
    monkeypatch.setenv("SLOWBOOKS_SIMPLEFIN_NOT_BEFORE", "2026-12-05")
    req = sf.build_accounts_request(ACCESS_URL, start_date=date(2026, 11, 1))
    assert "account" not in req["params"]
    assert req["params"]["start-date"] == sf._epoch(date(2026, 11, 1))


def test_a_stored_value_is_cleaned_or_refused():
    key = sf.ONLY_ACCOUNTS_KEY
    assert clean_setting_value(key, "") == ""
    assert clean_setting_value(key, [" ACT-1 ", "ACT-2", "ACT-1"]) == json.dumps(
        ["ACT-1", "ACT-2"]
    )
    assert clean_setting_value(key, '["ACT-1"]') == json.dumps(["ACT-1"])
    for bad in ("ACT-1,ACT-2", "[]", '[""]', "{}", [None]):
        with pytest.raises(SettingValueError):
            clean_setting_value(key, bad)
    assert clean_setting_value(sf.NOT_BEFORE_KEY, "") == ""
    assert clean_setting_value(sf.NOT_BEFORE_KEY, " 2026-12-05 ") == "2026-12-05"
    with pytest.raises(SettingValueError):
        clean_setting_value(sf.NOT_BEFORE_KEY, "12/05/2026")


def test_a_damaged_value_refuses_rather_than_opening_the_feed():
    for raw in ("not json", "[]", '{"a": 1}', '[""]'):
        with pytest.raises(sf.SimpleFINError):
            sf.parse_only_accounts(raw)
    with pytest.raises(sf.SimpleFINError):
        sf.parse_not_before("12/05/2026")


# -- the account list --------------------------------------------------------


def test_no_list_fetches_every_account_as_before(monkeypatch):
    req = sf.build_accounts_request(ACCESS_URL, start_date=date(2026, 11, 1))
    assert "account" not in req["params"]
    calls = _bridge(monkeypatch, {"errors": [], "accounts": [_acct("A"), _acct("B")]})
    data = sf.fetch_accounts(ACCESS_URL, start_date=date(2026, 11, 1))
    assert [a["id"] for a in data["accounts"]] == ["A", "B"]
    assert len(calls) == 1


def test_every_request_names_the_listed_accounts():
    ids = ["ACT-1", "ACT-2"]
    for kw in ({}, {"balances_only": True}, {"start_date": date(2026, 11, 1)}):
        req = sf.build_accounts_request(ACCESS_URL, accounts=ids, **kw)
        assert req["params"]["account"] == ids


def test_the_answer_is_cut_down_to_the_listed_accounts(monkeypatch):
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
    data = sf.fetch_accounts(ACCESS_URL, balances_only=True, accounts=["ACT-1"])
    assert [a["id"] for a in data["accounts"]] == ["ACT-1"]
    assert data["errors"] == [
        "Connection to Demo Bank may need attention",
        {"account_id": "ACT-1", "msg": "this account's error"},
    ]


def test_the_claim_asks_for_balances_only_and_starts_a_new_list(
    client, db_session, monkeypatch
):
    calls = []

    def fake_send(req, **kw):
        calls.append(req)
        if req["method"] == "POST":
            return _resp(text=ACCESS_URL + "\n")
        return _resp(json_body={"errors": [], "accounts": [_acct("ACT-1")]})

    monkeypatch.setattr(sf, "send", fake_send)
    # a list chosen for an earlier connection names that connection's ids
    set_setting(db_session, sf.ONLY_ACCOUNTS_KEY, json.dumps(["OLD-1"]))
    set_setting(db_session, sf.NOT_BEFORE_KEY, "2026-12-05")
    db_session.commit()
    r = client.post("/api/simplefin/claim", json={"setup_token": _token()})
    assert r.status_code == 200, r.text
    assert calls[-1]["params"].get("balances-only") == 1
    assert "account" not in calls[-1]["params"]
    assert not _setting(db_session, sf.ONLY_ACCOUNTS_KEY)
    # the first day is the books', and stays
    assert _setting(db_session, sf.NOT_BEFORE_KEY) == "2026-12-05"


# -- the date floor ----------------------------------------------------------


def test_the_floor_raises_the_start_date():
    floor = sf._epoch(FLOOR)
    early = sf.build_accounts_request(
        ACCESS_URL, start_date=date(2026, 9, 10), floor=FLOOR
    )
    assert early["params"]["start-date"] == floor
    later = sf.build_accounts_request(
        ACCESS_URL, start_date=date(2026, 12, 20), floor=FLOOR
    )
    assert later["params"]["start-date"] == sf._epoch(date(2026, 12, 20))
    open_start = sf.build_accounts_request(
        ACCESS_URL, end_date=date(2026, 12, 31), floor=FLOOR
    )
    assert open_start["params"]["start-date"] == floor
    balances = sf.build_accounts_request(ACCESS_URL, balances_only=True, floor=FLOOR)
    assert "start-date" not in balances["params"]


def test_a_window_before_the_floor_asks_for_nothing(monkeypatch):
    calls = _bridge(monkeypatch, {"errors": [], "accounts": [_acct("A")]})
    data = sf.fetch_accounts(
        ACCESS_URL, start_date=date(2026, 11, 1), end_date=FLOOR, floor=FLOOR
    )
    assert data == {"errors": [], "accounts": []}
    assert calls == []


def test_a_transaction_before_the_floor_is_dropped(monkeypatch):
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
    data = sf.fetch_accounts(ACCESS_URL, start_date=date(2026, 12, 6), floor=FLOOR)
    assert [t["id"] for t in data["accounts"][0]["transactions"]] == ["new"]


def test_history_skips_the_slices_before_the_floor(monkeypatch):
    calls = _bridge(monkeypatch, {"errors": [], "accounts": [_acct("A")]})
    data = sf.fetch_history(
        ACCESS_URL, date(2026, 1, 1), date(2026, 12, 20), ["A"], FLOOR
    )
    # only the slices that end after the floor are asked for, the first of
    # them from the floor on, each for the listed account only
    assert (
        data["requests"]
        == len(calls)
        < len(sf.history_windows(date(2026, 1, 1), date(2026, 12, 20)))
    )
    assert calls[0]["params"]["start-date"] == sf._epoch(FLOOR)
    assert all(c["params"]["start-date"] >= sf._epoch(FLOOR) for c in calls)
    assert all(c["params"]["account"] == ["A"] for c in calls)


def test_history_wholly_before_the_floor_still_lists_the_accounts(monkeypatch):
    calls = _bridge(
        monkeypatch,
        {"errors": [], "accounts": [_acct("A", [_txn("x", date(2026, 12, 9))])]},
    )
    data = sf.fetch_history(
        ACCESS_URL, date(2026, 1, 1), date(2026, 11, 1), floor=FLOOR
    )
    assert [c["params"].get("balances-only") for c in calls] == [1]
    assert [a["id"] for a in data["accounts"]] == ["A"]
    assert data["accounts"][0]["transactions"] == []


# -- per company -------------------------------------------------------------


@pytest.fixture
def other_company():
    """A second company file: a database of its own, as every company has."""
    from tests.conftest import _test_engine

    engine = _test_engine()
    session = sessionmaker(bind=engine)()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


def test_two_companies_sync_by_their_own_choices(
    db_session, other_company, monkeypatch
):
    """One install, two companies, each with its own connection: the first
    syncs only its business checking from Dec 5, the second sets nothing and
    syncs every account from the first-sync window, as before."""
    first, second = db_session, other_company
    a_bank = _bank(first, "First Checking")
    b_bank = _bank(second, "Second Checking")
    b_card = _bank(second, "Second Card")
    _connect(
        first,
        {"BIZ": a_bank.id},
        [_summary("BIZ", "Business"), _summary("HOME", "Household")],
        **{
            sf.ONLY_ACCOUNTS_KEY: json.dumps(["BIZ"]),
            sf.NOT_BEFORE_KEY: "2026-12-05",
        },
    )
    _connect(second, {"CHK": b_bank.id, "CARD": b_card.id})

    calls = []
    answers = {
        "first": {
            "errors": [],
            "accounts": [
                _acct(
                    "BIZ",
                    [
                        _txn("b-old", date(2026, 12, 4)),
                        _txn("b-new", date(2026, 12, 6)),
                    ],
                ),
                # a bridge that ignores account= still has the answer cut
                _acct("HOME", [_txn("h-1", date(2026, 12, 6))], name="Household"),
            ],
        },
        "second": {
            "errors": [],
            "accounts": [
                _acct("CHK", [_txn("c-old", date(2026, 12, 4))]),
                _acct("CARD", [_txn("d-new", date(2026, 12, 6))]),
            ],
        },
    }
    which = {"now": "first"}

    class _Today(date):
        @classmethod
        def today(cls):
            return date(2026, 12, 9)

    monkeypatch.setattr(routes, "date", _Today)

    def fake_send(req, **kw):
        calls.append((which["now"], req))
        return _resp(json_body=answers[which["now"]])

    monkeypatch.setattr(sf, "send", fake_send)
    first_result = routes.sync(None, first)
    which["now"] = "second"
    second_result = routes.sync(None, second)

    (_, first_req), (_, second_req) = calls
    assert first_req["params"]["account"] == ["BIZ"]
    assert first_req["params"]["start-date"] >= sf._epoch(FLOOR)
    assert "account" not in second_req["params"]
    assert second_req["params"]["start-date"] < sf._epoch(FLOOR)

    assert first_result["imported"] == 1
    assert second_result["imported"] == 2
    first_lines = {t.payee for t in first.query(BankTransaction).all()}
    second_lines = {t.payee for t in second.query(BankTransaction).all()}
    assert first_lines == {"b-new"}
    assert second_lines == {"c-old", "d-new"}
    # the household account never reached the first company's account list
    cache = json.loads(_setting(first, "simplefin_accounts_cache"))
    assert [a["id"] for a in cache] == ["BIZ"]
    assert "HOME" not in _setting(first, "simplefin_accounts_cache")
    assert {
        a["id"] for a in json.loads(_setting(second, "simplefin_accounts_cache"))
    } == {
        "CHK",
        "CARD",
    }


def test_a_damaged_setting_refuses_the_sync(db_session, monkeypatch):
    bank = _bank(db_session, "Checking")
    _connect(db_session, {"A": bank.id}, **{sf.NOT_BEFORE_KEY: "12/05/2026"})

    def no_network(req, **kw):  # pragma: no cover - must not be reached
        raise AssertionError("a refused sync reached the bridge")

    monkeypatch.setattr(sf, "send", no_network)
    with pytest.raises(routes.HTTPException) as exc:
        routes.sync(None, db_session)
    assert exc.value.status_code == 400
    assert "Bank Feeds" in exc.value.detail


# -- choosing them in the app ------------------------------------------------


def test_the_status_says_what_syncs(client, db_session):
    _connect(
        db_session,
        cache=[_summary("BIZ", "Business"), _summary("HOME", "Household")],
    )
    body = client.get("/api/simplefin/status").json()
    assert body["only_accounts"] is None
    assert body["not_before"] == ""
    assert [a["id"] for a in body["accounts"]] == ["BIZ", "HOME"]
    set_setting(db_session, sf.ONLY_ACCOUNTS_KEY, json.dumps(["BIZ"]))
    set_setting(db_session, sf.NOT_BEFORE_KEY, "2026-12-05")
    db_session.commit()
    body = client.get("/api/simplefin/status").json()
    assert body["only_accounts"] == ["BIZ"]
    assert body["not_before"] == "2026-12-05"
    # an account the company does not sync is not listed
    assert [a["id"] for a in body["accounts"]] == ["BIZ"]
    assert ACCESS_URL not in json.dumps(body)


def test_the_offered_accounts_are_read_live_and_kept_nowhere(
    client, db_session, monkeypatch
):
    _connect(
        db_session,
        cache=[_summary("BIZ", "Business")],
        **{sf.ONLY_ACCOUNTS_KEY: json.dumps(["BIZ", "GONE"])},
    )
    calls = _bridge(
        monkeypatch,
        {
            "errors": [],
            "accounts": [
                _acct("BIZ", name="Business"),
                _acct("HOME", name="Household"),
            ],
        },
    )
    r = client.get("/api/simplefin/offered-accounts")
    assert r.status_code == 200, r.text
    body = r.json()
    # every account, not only the listed ones, balances only
    assert "account" not in calls[0]["params"]
    assert calls[0]["params"].get("balances-only") == 1
    assert body["accounts"] == [
        {
            "id": "BIZ",
            "name": "Business",
            "org": "Demo Bank",
            "offered": True,
            "syncs": True,
        },
        {
            "id": "HOME",
            "name": "Household",
            "org": "Demo Bank",
            "offered": True,
            "syncs": False,
        },
        {"id": "GONE", "name": "GONE", "org": "", "offered": False, "syncs": True},
    ]
    assert body["only_accounts"] == ["BIZ", "GONE"]
    assert ACCESS_URL not in r.text
    assert "balance" not in r.text
    # nothing about the household account was saved
    assert "HOME" not in _setting(db_session, "simplefin_accounts_cache")


def test_the_offered_accounts_say_when_the_bridge_fails(
    client, db_session, monkeypatch
):
    _connect(db_session)
    monkeypatch.setattr(sf, "send", lambda req, **kw: _resp(status=500))
    r = client.get("/api/simplefin/offered-accounts")
    assert r.status_code == 502
    assert r.json()["detail"] == (
        "The SimpleFIN bridge is unavailable right now (it answered HTTP 500). "
        "Try again later."
    )
    assert ACCESS_URL not in r.text


def test_saving_the_choices(client, db_session):
    bank = _bank(db_session, "Checking")
    _connect(
        db_session,
        {"BIZ": bank.id},
        [_summary("BIZ", "Business"), _summary("HOME", "Household")],
    )
    r = client.post(
        "/api/simplefin/limits",
        json={"only_accounts": ["BIZ"], "not_before": "2026-12-05"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["only_accounts"] == ["BIZ"]
    assert r.json()["not_before"] == "2026-12-05"
    assert _setting(db_session, sf.ONLY_ACCOUNTS_KEY) == json.dumps(["BIZ"])
    assert _setting(db_session, sf.NOT_BEFORE_KEY) == "2026-12-05"
    # the household account's name and balance leave the account list now
    assert "HOME" not in _setting(db_session, "simplefin_accounts_cache")

    # a field left out keeps what is saved
    r = client.post("/api/simplefin/limits", json={"not_before": ""})
    assert r.status_code == 200, r.text
    assert _setting(db_session, sf.ONLY_ACCOUNTS_KEY) == json.dumps(["BIZ"])
    assert not _setting(db_session, sf.NOT_BEFORE_KEY)

    # null is every account again
    r = client.post("/api/simplefin/limits", json={"only_accounts": None})
    assert r.status_code == 200, r.text
    assert not _setting(db_session, sf.ONLY_ACCOUNTS_KEY)


def test_saving_refuses_what_a_sync_cannot_use(client, db_session):
    bank = _bank(db_session, "Checking")
    _connect(
        db_session,
        {"BIZ": bank.id},
        [_summary("BIZ", "Business"), _summary("HOME", "Household")],
    )
    for body, words in (
        ({"only_accounts": []}, "at least one account"),
        ({"not_before": "12/05/2026"}, "Do not import lines dated before"),
        # an account that imports somewhere is set to not imported first
        ({"only_accounts": ["HOME"]}, "Business imports into a SlowBooks Pro account"),
    ):
        r = client.post("/api/simplefin/limits", json=body)
        assert r.status_code == 400, (body, r.text)
        assert words in r.json()["detail"]
    assert not _setting(db_session, sf.ONLY_ACCOUNTS_KEY)
    assert not _setting(db_session, sf.NOT_BEFORE_KEY)


def test_the_settings_api_stores_only_what_a_sync_can_read(client, db_session):
    r = client.put("/api/settings", json={sf.ONLY_ACCOUNTS_KEY: "ACT-1,ACT-2"})
    assert r.status_code == 422
    r = client.put("/api/settings", json={sf.NOT_BEFORE_KEY: "Dec 5"})
    assert r.status_code == 422
    r = client.put(
        "/api/settings",
        json={sf.ONLY_ACCOUNTS_KEY: '["ACT-1"]', sf.NOT_BEFORE_KEY: "2026-12-05"},
    )
    assert r.status_code == 200, r.text
    assert _setting(db_session, sf.ONLY_ACCOUNTS_KEY) == '["ACT-1"]'


def test_choosing_is_an_administrators(authed_client, db_session, monkeypatch):
    _connect(db_session, cache=[_summary("BIZ", "Business")])

    def no_network(req, **kw):  # pragma: no cover - must not be reached
        raise AssertionError("a refused call reached the bridge")

    monkeypatch.setattr(sf, "send", no_network)
    for role in ("bookkeeper", "readonly"):
        who = _bearer(
            authed_client.post(
                "/api/tokens", json={"label": role, "role": role}
            ).json()["token"]
        )
        assert who.get("/api/simplefin/offered-accounts").status_code == 403
        r = who.post("/api/simplefin/limits", json={"only_accounts": ["BIZ"]})
        assert r.status_code == 403
        # reading what syncs is everyone's
        assert who.get("/api/simplefin/status").json()["only_accounts"] is None
    assert not _setting(db_session, sf.ONLY_ACCOUNTS_KEY)


def test_disconnect_forgets_the_list_and_keeps_the_first_day(client, db_session):
    _connect(
        db_session,
        **{
            sf.ONLY_ACCOUNTS_KEY: json.dumps(["BIZ"]),
            sf.NOT_BEFORE_KEY: "2026-12-05",
        },
    )
    assert client.post("/api/simplefin/disconnect").status_code == 200
    assert not _setting(db_session, sf.ONLY_ACCOUNTS_KEY)
    assert _setting(db_session, sf.NOT_BEFORE_KEY) == "2026-12-05"
