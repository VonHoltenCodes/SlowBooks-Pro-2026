"""An API token limited to an API pack (#1792).

The pack only takes away: the token calls the pack's operations and no
others, and what is in the pack still answers to its role and permissions.
The two are the pack's own, set when the token is made; the pack is never
changed after. A token whose pack this version doesn't have is refused
everything, and a token with no pack works as it did.
"""

import contextlib
import re

import anyio
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.models.api_tokens import ApiToken
from app.services.api_packs import (
    PACKS,
    PERMISSION_WORDS,
    WORD_PARAMETERS,
    allows,
    pack,
    path_pattern,
)

METHODS = ("get", "post", "put", "patch", "delete")
EACH = pytest.mark.parametrize("p", PACKS, ids=lambda p: p.key)


@pytest.fixture(autouse=True)
def _chart(seed_accounts):
    return seed_accounts


@pytest.fixture(scope="module")
def spec():
    return app.openapi()["paths"]


def _mint(client, label, **body):
    r = client.post("/api/tokens", json={"label": label, **body})
    assert r.status_code == 201, r.text
    return r.json()


def _bearer(made):
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {made['token']}"
    return c


def _concrete(path):
    return re.sub(r"\{[^}]+\}", "987654", path)


@contextlib.contextmanager
def _one_event_loop(api):
    """Every request of a test client outside a ``with`` starts an event loop
    of its own and closes it. On Windows a loop is a pair of TCP sockets on
    localhost, and a closed one keeps its ports for a while: a test that asks
    a thousand times, six packs running, uses the machine's ports up, and the
    next loop waits for a connection that never comes. One loop for all of a
    test's requests, as a client used in a ``with`` has, without running the
    app's start-up (see the note on ``client`` in conftest)."""
    with anyio.from_thread.start_blocking_portal(**api.async_backend) as portal:
        api.portal = portal
        try:
            yield api
        finally:
            api.portal = None


# ---- making one -----------------------------------------------------------


@EACH
def test_a_pack_token_takes_the_packs_role_and_permissions(client, p):
    made = _mint(client, "outside", pack=p.key)
    assert (made["pack"], made["pack_title"]) == (p.key, p.title)
    assert made["pack_missing"] is False
    assert made["role"] == p.role
    for name in PERMISSION_WORDS:
        assert made[name] is (name in p.permissions), name
    (listed,) = client.get("/api/tokens").json()
    assert {k: v for k, v in made.items() if k != "token"} == listed


def test_the_packs_own_role_and_permissions_may_be_named(client):
    made = _mint(
        client,
        "outside",
        pack="tax-preparation",
        role="accountant",
        allow_tax_forms=True,
        allow_backups=False,
    )
    assert made["pack"] == "tax-preparation"


@pytest.mark.parametrize(
    "extra, words",
    [
        ({"role": "bookkeeper"}, "Accountant, with Can read tax forms"),
        ({"role": "admin"}, "Accountant, with Can read tax forms"),
        ({"allow_backups": True}, "Can make backups can't be turned on"),
        ({"allow_payroll": True}, "Can run payroll can't be turned on"),
        ({"allow_imports": True}, "Can import can't be turned on"),
        ({"allow_tax_forms": False}, "Can read tax forms can't be turned off"),
    ],
)
def test_another_role_or_permission_is_refused(client, extra, words):
    r = client.post(
        "/api/tokens", json={"label": "x", "pack": "tax-preparation", **extra}
    )
    assert r.status_code == 400, r.text
    assert "Tax preparation pack" in r.json()["detail"]
    assert words in r.json()["detail"]
    assert client.get("/api/tokens").json() == []


@pytest.mark.parametrize("key", ["no-such-pack", "", "Tax-Preparation"])
def test_an_unknown_pack_is_refused(client, key):
    r = client.post("/api/tokens", json={"label": "x", "pack": key})
    assert r.status_code == 400, r.text
    assert "no such pack" in r.json()["detail"]
    assert client.get("/api/tokens").json() == []


@pytest.mark.parametrize("body", [{}, {"role": None}, {"pack": None}])
def test_with_no_pack_the_role_is_still_required(client, body):
    r = client.post("/api/tokens", json={"label": "x", **body})
    assert r.status_code == 422, r.text
    assert r.json()["detail"][0]["loc"] == ["body", "role"]


def test_the_pack_is_never_changed(client, db_session):
    limited = _mint(client, "limited", pack="tax-preparation")
    plain = _mint(client, "plain", role="accountant")
    for made in (limited, plain):
        for key in ("payroll-servicer", "tax-preparation", None):
            r = client.put(f"/api/tokens/{made['id']}", json={"pack": key})
            assert r.status_code == 400, r.text
            assert "can't be changed" in r.json()["detail"]
    db_session.expire_all()
    assert db_session.get(ApiToken, limited["id"]).pack == "tax-preparation"
    assert db_session.get(ApiToken, plain["id"]).pack is None


def test_its_permissions_stay_the_packs(client):
    made = _mint(client, "limited", pack="tax-preparation")
    url = f"/api/tokens/{made['id']}"
    for change in ({"allow_backups": True}, {"allow_tax_forms": False}):
        assert client.put(url, json=change).status_code == 400
    r = client.put(url, json={"label": "renamed"})
    assert r.status_code == 200 and r.json()["label"] == "renamed"
    assert r.json()["allow_tax_forms"] and not r.json()["allow_backups"]
    r = client.put(url, json={"is_active": False})
    assert r.status_code == 200 and r.json()["pack"] == "tax-preparation"
    assert _bearer(made).get("/api/whoami").status_code == 401


# ---- what it reaches ------------------------------------------------------


@EACH
def test_every_operation_in_the_pack_answers(client, p):
    api = _bearer(_mint(client, "outside", pack=p.key))
    refused = [
        (method, path)
        for method, path in p.operations()
        if api.request(method, _concrete(path)).status_code in (401, 403)
    ]
    assert not refused, refused


@EACH
def test_every_other_operation_of_the_app_is_refused_and_names_the_pack(
    client, p, spec
):
    """Every operation the app has, with a number and with a word for each
    parameter: what the pack doesn't list is a 403 that names the pack."""
    api = _bearer(_mint(client, "outside", pack=p.key))
    mine = set(p.operations())
    public = ("/api/auth/",)
    todo = []
    for path, item in spec.items():
        for method in (m.upper() for m in item if m in METHODS):
            if (method, path) in mine or not path.startswith("/api/"):
                continue
            url = _concrete(path)
            if path.startswith(public) or re.search(
                r"/(webhook|create-checkout-session)$", path
            ):
                continue  # answers with no sign-in at all
            todo.append((method, path, url))
    with _one_event_loop(api):
        for method, path, url in todo:
            r = api.request(method, url)
            assert r.status_code == 403, (method, path, r.status_code)
            assert f"limited to the {p.title} pack" in r.json()["detail"], path
    assert len(todo) > 900


def test_the_refusal_is_the_shape_of_the_others(client):
    api = _bearer(_mint(client, "outside", pack="tax-preparation"))
    r = api.get("/api/customers")
    assert r.status_code == 403
    assert r.json() == {
        "detail": 'The API token "outside" is limited to the Tax preparation '
        "pack, and this is not in the pack. GET /api/packs/tax-preparation "
        "lists what is."
    }


@EACH
def test_no_operation_beside_the_packs_matches_its_patterns(p, spec):
    """/api/accounts/unused-seeded is not /api/accounts/{account_id}."""
    mine = set(p.operations())
    through = [
        (method.upper(), path)
        for path, item in spec.items()
        for method in item
        if method in METHODS
        and (method.upper(), path) not in mine
        and allows(p, method.upper(), path)
    ]
    assert not through, through
    for method, path in mine:
        assert allows(p, method, _concrete(path)), (method, path)


@EACH
def test_a_parameter_is_a_number_unless_the_app_says_a_word(p, spec):
    for method, path in p.operations():
        given = {
            q["name"]: q["schema"]["type"]
            for q in spec[path][method.lower()].get("parameters", [])
            if q["in"] == "path"
        }
        assert set(given) == set(re.findall(r"\{([^}]+)\}", path)), path
        for name, kind in given.items():
            assert kind == ("string" if name in WORD_PARAMETERS else "integer"), path


def test_a_pattern_is_the_whole_path_and_one_segment():
    rx = path_pattern("/api/journal/{entry_id}/void")
    assert rx.fullmatch("/api/journal/12/void")
    for path in (
        "/api/journal/12/void/",
        "/api/journal/12/void\n",
        "/api/journal/12/3/void",
        "/api/journal//void",
        "/api/journal/x/void",
        "/x/api/journal/12/void",
    ):
        assert not rx.fullmatch(path), path
    word = path_pattern("/api/tax/worksheets/{worksheet}")
    assert word.fullmatch("/api/tax/worksheets/schedule-c")
    assert not word.fullmatch("/api/tax/worksheets/a/b")
    with pytest.raises(ValueError):
        path_pattern("/api/files/{name:path}")


def test_a_path_dressed_up_is_still_refused(client):
    api = _bearer(_mint(client, "outside", pack="payroll-servicer"))
    for path in (
        "/api/employees/1%3F/ssn",
        "/api/employees/1%2Fssn",
        "/api/accounts%3F/x",
        "/api/employees/1/",
        "/api//employees",
    ):
        r = api.get(path)
        assert r.status_code == 403 and "Payroll servicer" in r.json()["detail"], path
    assert api.request("HEAD", "/api/employees").status_code == 403


def test_the_role_and_permissions_still_apply_underneath(client, db_session):
    """A row whose role or permission is less than its pack's gets less."""
    made = _mint(client, "outside", pack="payroll-servicer")
    api = _bearer(made)
    assert api.get("/api/payroll").status_code == 200
    row = db_session.get(ApiToken, made["id"])
    row.allow_payroll = False
    db_session.commit()
    r = api.get("/api/payroll")
    assert r.status_code == 403
    assert r.json() == {"detail": "Your role doesn't allow this action"}
    assert api.get("/api/accounts").status_code == 200
    row.role = "readonly"
    row.allow_payroll = True
    db_session.commit()
    assert api.post("/api/time-entries", json={}).status_code == 403


def test_a_pack_the_app_does_not_have_refuses_everything(client, db_session):
    made = _mint(client, "outside", pack="tax-preparation")
    api = _bearer(made)
    row = db_session.get(ApiToken, made["id"])
    for key in ("gone-pack", ""):
        row.pack = key
        row.last_used_at = None
        db_session.commit()
        for path in ("/api/whoami", "/api/packs", "/api/accounts", "/api/auth/status"):
            r = api.get(path)
            assert r.status_code == 403, (key, path)
            assert "does not have" in r.json()["detail"], path
            assert "Revoke it" in r.json()["detail"], path
        db_session.expire_all()
        assert row.last_used_at is None  # it never got in
        (listed,) = client.get("/api/tokens").json()
        assert listed["pack"] == key and listed["pack_title"] is None
        assert listed["pack_missing"] is True
    url = f"/api/tokens/{made['id']}"
    assert client.put(url, json={"allow_backups": True}).status_code == 400
    assert client.put(url, json={"is_active": False}).status_code == 200


def test_a_token_with_no_pack_is_unchanged(client):
    made = _mint(client, "plain", role="accountant", allow_tax_forms=True)
    assert made["pack"] is None and made["pack_title"] is None
    assert made["pack_missing"] is False
    api = _bearer(made)
    # what its role reads, in the pack or not
    for path in ("/api/accounts", "/api/customers", "/api/invoices", "/api/vendors"):
        assert api.get(path).status_code == 200, path
    # and what its role refuses, in the role's own words
    r = api.post("/api/customers", json={"name": "Harbor Light"})
    assert r.status_code == 403 and "accountant's sign-in" in r.json()["detail"]
    r = api.get("/api/users")
    assert r.json() == {"detail": "API tokens cannot manage users or tokens"}
    who = api.get("/api/whoami").json()
    assert who["pack"] is None and who["pack_title"] is None


def test_the_read_only_tax_token_reads_vendors_whole_and_posts_nothing(client):
    made = client.post(
        "/api/vendors", json={"name": "Juniper Supply", "tax_id": "00-0000001"}
    )
    assert made.status_code == 201, made.text
    for key in ("tax-preparation", "tax-preparation-read-only"):
        api = _bearer(_mint(client, key, pack=key))
        # a 1099 needs the number, so neither pack withholds it
        assert [v["tax_id"] for v in api.get("/api/vendors").json()] == ["00-0000001"]
        paid = api.get(f"/api/vendors/{made.json()['id']}/payment-history")
        assert paid.status_code == 200, paid.text
        assert api.get("/api/reports/profit-loss-by-class").status_code == 200
        assert api.post("/api/vendors", json={"name": "x"}).status_code == 403
    r = api.post("/api/journal", json={})
    assert r.status_code == 403
    assert "Read-only tax preparation pack" in r.json()["detail"]


# ---- reading the packs ----------------------------------------------------


def test_the_packs_can_be_read(client):
    every = client.get("/api/packs").json()
    assert [d["key"] for d in every] == [p.key for p in PACKS]
    for p, d in zip(PACKS, every):
        assert client.get(f"/api/packs/{p.key}").json() == d
        assert (d["title"], d["version"], d["about"]) == (p.title, p.version, p.about)
        assert (d["role"], d["permissions"]) == (p.role, list(p.permissions))
        assert d["not_in_it"] == list(p.not_in_it)
        assert (d["reads"], d["writes"]) == (len(p.reads()), len(p.writes()))
        ops = [
            (o["method"], o["path"], o["write"])
            for g in d["groups"]
            for o in g["operations"]
        ]
        assert ops == [(m, path, (m, path) in p.writes()) for m, path in p.operations()]
    r = client.get("/api/packs/no-such-pack")
    assert r.status_code == 404 and r.json()["detail"] == "No such pack"


def test_who_may_read_them(client):
    assert TestClient(app).get("/api/packs").status_code == 401
    for role in ("readonly", "accountant", "bookkeeper"):
        api = _bearer(_mint(client, role, role=role))
        assert api.get("/api/packs").status_code == 200, role


@EACH
def test_a_pack_token_reads_its_own_pack_and_says_who_it_is(client, p):
    api = _bearer(_mint(client, "outside", pack=p.key))
    who = api.get("/api/whoami").json()
    assert (who["pack"], who["pack_title"]) == (p.key, p.title)
    assert who["role"] == p.role
    assert api.get(f"/api/packs/{who['pack']}").json()["title"] == p.title
    assert pack(who["pack"]) is p
