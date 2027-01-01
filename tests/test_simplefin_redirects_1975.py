"""SimpleFIN redirects and failure sentences (#1975).

The bridge answers HTTP 307 with a Location of the same URL while it is not
ready, and its guide tells clients to follow redirects. send() follows each
one by hand: at most three, only to the origin the request was made to, each
hop through the same public-address check and pin, inside one deadline. HTTP
402 has its own sentence, and a timeout, a failed name lookup and a failed
certificate check are told apart. Nothing secret reaches the log.

Every request here is answered by a stand-in for httpx.Client.request and
every name lookup by a stand-in for getaddrinfo: nothing leaves the machine.
"""

import logging
import secrets
import socket
import ssl

import httpx
import pytest

from app.services import simplefin_service as sf

HOST = "bridge.example.com"
PUBLIC = "93.184.216.34"
USER = secrets.token_hex(8)
PASSWORD = secrets.token_urlsafe(16)
ACCESS_URL = f"https://{USER}:{PASSWORD}@{HOST}/simplefin"
ACCOUNTS_URL = f"https://{HOST}/simplefin/accounts"
BODY_MARK = "raw-body-" + secrets.token_hex(6)
ACCOUNT_NAME = "Checking-" + secrets.token_hex(4)
GOOD = {"errors": [], "accounts": [{"id": "ACT-1", "name": ACCOUNT_NAME}]}


class Clock:
    """A clock that moves only when something waits on it."""

    def __init__(self):
        self.now = 1000.0
        self.sleeps = []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.sleeps.append(seconds)
        self.now += seconds


class Bridge:
    """Answers each request with the next queued answer and keeps what it
    was sent. An answer is an httpx.Response, an exception to raise, or a
    callable taking the recorded request."""

    def __init__(self, monkeypatch, answers, lookups=None, cost=0.0):
        self.answers = list(answers)
        self.seen = []
        self.looked_up = []
        self.clock = Clock()
        self.cost = cost
        lookups = lookups or {HOST: PUBLIC}
        bridge = self

        def gai(host, port, *a, **kw):
            bridge.looked_up.append(host)
            ip = lookups.get(host)
            if callable(ip):
                ip = ip()
            if ip is None:
                raise socket.gaierror("no such name")
            fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
            return [(fam, socket.SOCK_STREAM, 6, "", (ip, port))]

        def request(client, method, url, **kw):
            sent = {
                "method": method,
                "url": str(httpx.Request(method, url, params=kw.get("params")).url),
                "host": client.headers.get("host"),
                "sni": (kw.get("extensions") or {}).get("sni_hostname"),
                "auth": kw.get("auth"),
                "content": kw.get("content"),
                "timeout": client.timeout.read,
            }
            bridge.seen.append(sent)
            bridge.clock.now += bridge.cost
            answer = bridge.answers.pop(0)
            if callable(answer):
                answer = answer(sent)
            if isinstance(answer, BaseException):
                raise answer
            return answer

        monkeypatch.setattr(socket, "getaddrinfo", gai)
        monkeypatch.setattr(httpx.Client, "request", request)
        monkeypatch.setattr(sf, "_sleep", self.clock.sleep)
        monkeypatch.setattr(sf, "_monotonic", self.clock.monotonic)


def _redirect(location, status=307, **headers):
    return httpx.Response(
        status, headers={"location": location, **headers}, text=BODY_MARK
    )


def _log_text(caplog):
    return "\n".join(
        [r.getMessage() for r in caplog.records]
        + [str(r.exc_text or "") for r in caplog.records]
        + [str(r.exc_info or "") for r in caplog.records]
    )


def _nothing_secret(caplog, *more):
    text = _log_text(caplog)
    for secret in (USER, PASSWORD, ACCESS_URL, HOST, BODY_MARK, ACCOUNT_NAME, *more):
        assert secret not in text


def test_not_ready_then_the_accounts(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    bridge = Bridge(
        monkeypatch,
        [_redirect("/simplefin/accounts"), httpx.Response(200, json=GOOD)],
    )
    data = sf.fetch_accounts(ACCESS_URL)
    assert data["accounts"][0]["id"] == "ACT-1"
    assert len(bridge.seen) == 2
    # the second try went to the pinned address, as the first did, with the
    # hostname kept for the Host header and the certificate check
    for sent in bridge.seen:
        assert sent["url"] == f"https://{PUBLIC}/simplefin/accounts"
        assert sent["host"] == HOST and sent["sni"] == HOST
        assert sent["auth"] == (USER, PASSWORD)
    # it was looked up and checked again for the second hop
    assert bridge.looked_up == [HOST, HOST]
    assert bridge.clock.sleeps == [1.0]
    text = _log_text(caplog)
    assert "HTTP 307" in text and "hop 1" in text
    _nothing_secret(caplog)


def test_not_ready_then_payment_required(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    Bridge(
        monkeypatch,
        [_redirect("/simplefin/accounts"), httpx.Response(402, text=BODY_MARK)],
    )
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    said = str(exc.value)
    assert said == sf.PAYMENT_SENTENCE
    assert "payment required" in said and "402" in said
    assert "check your SimpleFIN account" in said and "ask SimpleFIN" in said
    assert "does not always mean money is owed" in said
    assert "reach" not in said and "unavailable" not in said
    assert "HTTP 402" in _log_text(caplog)
    _nothing_secret(caplog)


def test_a_bridge_that_is_never_ready_stops_at_the_limit(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    bridge = Bridge(monkeypatch, [_redirect("/simplefin/accounts")] * 10)
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    # the first request and three follows, then no more
    assert len(bridge.seen) == 1 + sf.MAX_REDIRECTS == 4
    assert bridge.clock.sleeps == [1.0, 2.0, 4.0]
    assert str(exc.value).startswith("SimpleFIN was not ready")
    assert "try again 4 times over 7 seconds" in str(exc.value)
    text = _log_text(caplog)
    assert "3 redirect(s) followed" in text and "7.0s" in text
    _nothing_secret(caplog)


def test_a_same_url_with_its_query_is_the_same_url(monkeypatch):
    # the bridge's Location repeats the query; in another order it is still
    # "ask again", so it waits between tries
    bridge = Bridge(
        monkeypatch,
        [
            _redirect("/simplefin/accounts?account=B&account=A&balances-only=1"),
            httpx.Response(200, json=GOOD),
        ],
    )
    sf.fetch_accounts(ACCESS_URL, balances_only=True, accounts=["A", "B"])
    assert bridge.clock.sleeps == [1.0]
    assert bridge.seen[1]["url"] == (
        f"https://{PUBLIC}/simplefin/accounts?account=B&account=A&balances-only=1"
    )


def test_retry_after_is_honored_up_to_the_cap(monkeypatch):
    bridge = Bridge(
        monkeypatch,
        [
            _redirect("/simplefin/accounts", **{"retry-after": "3"}),
            _redirect("/simplefin/accounts", **{"retry-after": "86400"}),
            _redirect("/simplefin/accounts", **{"retry-after": "soon"}),
            httpx.Response(200, json=GOOD),
        ],
    )
    sf.fetch_accounts(ACCESS_URL)
    assert bridge.clock.sleeps == [3.0, sf.RETRY_AFTER_CAP, 4.0]


def test_the_deadline_ends_it_before_the_limit(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv(sf.TIMEOUT_SETTING, "10")
    # each answer takes 4 s: 4 s, wait 1 s, 9 s, and the next wait of 2 s
    # would pass the 10 s the whole exchange has
    bridge = Bridge(monkeypatch, [_redirect("/simplefin/accounts")] * 10, cost=4.0)
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert len(bridge.seen) == 2
    assert bridge.clock.sleeps == [1.0]
    assert str(exc.value).startswith("SimpleFIN was not ready")
    # the second hop was given only the time that was left
    assert [s["timeout"] for s in bridge.seen] == [10.0, 5.0]
    _nothing_secret(caplog)


def test_no_request_starts_after_the_deadline(monkeypatch):
    monkeypatch.setenv(sf.TIMEOUT_SETTING, "10")
    # a redirect to another path has no wait; the first answer used the time
    bridge = Bridge(monkeypatch, [_redirect("/simplefin/v2/accounts")] * 5, cost=11.0)
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert len(bridge.seen) == 1
    assert "too many times" in str(exc.value)


def test_a_relative_location_is_read_against_the_hostname(monkeypatch):
    bridge = Bridge(
        monkeypatch,
        [_redirect("v2/accounts?start-date=5"), httpx.Response(200, json=GOOD)],
    )
    sf.fetch_accounts(ACCESS_URL)
    # relative to https://bridge.example.com/simplefin/accounts, then pinned
    assert (
        bridge.seen[1]["url"] == f"https://{PUBLIC}/simplefin/v2/accounts?start-date=5"
    )
    assert bridge.seen[1]["host"] == HOST and bridge.seen[1]["sni"] == HOST
    assert bridge.looked_up == [HOST, HOST]
    assert bridge.clock.sleeps == []


def test_an_absolute_same_origin_location_is_followed(monkeypatch):
    bridge = Bridge(
        monkeypatch,
        [
            _redirect(f"https://{HOST.upper()}:443/simplefin/accounts", status=302),
            httpx.Response(200, json=GOOD),
        ],
    )
    sf.fetch_accounts(ACCESS_URL)
    assert len(bridge.seen) == 2 and bridge.seen[1]["auth"] == (USER, PASSWORD)


@pytest.mark.parametrize(
    "location",
    [
        "https://elsewhere.example.net/simplefin/accounts",
        f"https://{HOST}:8443/simplefin/accounts",
        "//elsewhere.example.net/simplefin/accounts",
        f"https://{HOST}@elsewhere.example.net/simplefin/accounts",
        "https://10.0.0.5/simplefin/accounts",
        "https://[::1]/simplefin/accounts",
    ],
)
def test_another_origin_is_refused_and_gets_no_credentials(
    monkeypatch, caplog, location
):
    caplog.set_level(logging.DEBUG)
    bridge = Bridge(
        monkeypatch,
        [_redirect(location), httpx.Response(200, json=GOOD)],
        lookups={HOST: PUBLIC, "elsewhere.example.net": "93.184.216.35"},
    )
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert str(exc.value) == sf.OTHER_ORIGIN_SENTENCE
    assert "credentials were not sent" in str(exc.value)
    # one request, to the bridge; the other address was never looked up
    assert len(bridge.seen) == 1
    assert bridge.looked_up == [HOST]
    assert "another origin" in _log_text(caplog)
    _nothing_secret(caplog, "elsewhere", "10.0.0.5")


def test_a_redirect_to_http_is_refused(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    bridge = Bridge(
        monkeypatch,
        [_redirect(f"http://{HOST}/simplefin/accounts"), httpx.Response(200)],
    )
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert str(exc.value) == sf.INSECURE_REDIRECT_SENTENCE
    assert len(bridge.seen) == 1
    _nothing_secret(caplog)


def test_a_name_that_turns_private_for_the_next_hop_is_refused(monkeypatch):
    # the public-address check runs again for every hop: a second lookup
    # that answers with a private address gets no request
    answers = iter([PUBLIC, "192.168.1.10"])
    bridge = Bridge(
        monkeypatch,
        [_redirect("/simplefin/accounts"), httpx.Response(200, json=GOOD)],
        lookups={HOST: lambda: next(answers)},
    )
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert "private or local address" in str(exc.value)
    assert len(bridge.seen) == 1


def test_a_redirect_with_no_location_is_an_unexpected_answer(monkeypatch):
    Bridge(monkeypatch, [httpx.Response(307, text=BODY_MARK)])
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert "did not expect (HTTP 307)" in str(exc.value)


def test_an_unexpected_status_says_its_number(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    Bridge(monkeypatch, [httpx.Response(418, text=BODY_MARK)])
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert "HTTP 418" in str(exc.value) and BODY_MARK not in str(exc.value)
    Bridge(monkeypatch, [httpx.Response(503, text=BODY_MARK)])
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert "unavailable right now (it answered HTTP 503)" in str(exc.value)
    text = _log_text(caplog)
    assert "HTTP 418" in text and "HTTP 503" in text
    _nothing_secret(caplog)


def test_a_timeout_on_a_later_hop_is_a_timeout(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    monkeypatch.setenv(sf.TIMEOUT_SETTING, "45")
    Bridge(
        monkeypatch,
        [_redirect("/simplefin/accounts"), httpx.ReadTimeout(ACCESS_URL)],
    )
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert "did not answer within 45 seconds" in str(exc.value)
    text = _log_text(caplog)
    assert "ReadTimeout" in text and "hop 1" in text
    # the exception's own text (here it carries the access URL) is not logged
    _nothing_secret(caplog)


def test_a_name_that_cannot_be_looked_up_says_dns(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    bridge = Bridge(monkeypatch, [], lookups={HOST: None})
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert str(exc.value) == sf.DNS_SENTENCE and "DNS" in str(exc.value)
    assert bridge.seen == []
    assert "gaierror" in _log_text(caplog)
    _nothing_secret(caplog)


def _wrapped(cause):
    error = httpx.ConnectError(f"failed for {ACCESS_URL}")
    error.__cause__ = cause
    return error


def test_a_certificate_that_cannot_be_verified_says_so(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    Bridge(monkeypatch, [_wrapped(ssl.SSLCertVerificationError("self-signed"))])
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert str(exc.value) == sf.CERTIFICATE_SENTENCE
    assert "certificate could not be verified" in str(exc.value)
    text = _log_text(caplog)
    assert "ConnectError (SSLCertVerificationError)" in text and "hop 0" in text
    _nothing_secret(caplog)
    # another TLS failure is not called a certificate failure
    Bridge(monkeypatch, [_wrapped(ssl.SSLError("handshake failure"))])
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert str(exc.value) == sf.TLS_SENTENCE
    # and a refused connection is neither
    Bridge(monkeypatch, [_wrapped(ConnectionRefusedError())])
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.fetch_accounts(ACCESS_URL)
    assert str(exc.value) == sf.UNREACHABLE_SENTENCE
    _nothing_secret(caplog)


# --- the claim request goes the same way -----------------------------------


def _setup_token():
    import base64

    claim = f"https://{HOST}/simplefin/claim/{secrets.token_hex(8)}"
    return claim, base64.b64encode(claim.encode()).decode()


def test_a_claim_follows_a_not_ready_redirect_as_a_post(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG)
    claim, token = _setup_token()
    path = claim.split(HOST, 1)[1]
    bridge = Bridge(
        monkeypatch, [_redirect(path), httpx.Response(200, text=ACCESS_URL + "\n")]
    )
    assert sf.claim_access_url(token) == ACCESS_URL
    assert [s["method"] for s in bridge.seen] == ["POST", "POST"]
    assert bridge.seen[1]["url"] == f"https://{PUBLIC}{path}"
    _nothing_secret(caplog, path, token)


def test_a_claim_is_not_turned_into_a_get(monkeypatch):
    # 301, 302 and 303 would replay a one-time POST as something else: not
    # followed, and the token is reported as not taken
    claim, token = _setup_token()
    bridge = Bridge(monkeypatch, [_redirect("/simplefin/elsewhere", status=303)])
    with pytest.raises(sf.SimpleFINError):
        sf.claim_access_url(token)
    assert len(bridge.seen) == 1


def test_a_claim_answered_payment_required_or_down_does_not_blame_the_token(
    monkeypatch,
):
    _, token = _setup_token()
    Bridge(monkeypatch, [httpx.Response(402)])
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.claim_access_url(token)
    assert str(exc.value) == sf.PAYMENT_SENTENCE
    Bridge(monkeypatch, [httpx.Response(502)])
    with pytest.raises(sf.SimpleFINError) as exc:
        sf.claim_access_url(token)
    assert "HTTP 502" in str(exc.value) and "token" not in str(exc.value)


def test_the_guide_has_the_new_sentences():
    from pathlib import Path

    guide = (
        Path(__file__).resolve().parents[1] / "docs/setup-bank-feeds.md"
    ).read_text(encoding="utf-8")
    assert "SimpleFIN was not ready" in guide
    assert 'SimpleFIN answered "payment required" (HTTP 402).' in guide
