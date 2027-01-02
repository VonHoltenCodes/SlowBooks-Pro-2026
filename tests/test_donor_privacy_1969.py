"""Hide donor identity (#1969).

A made-up church with two donors. Gifts arrive by a payment on an invoice, a
sales receipt, a bank deposit and a register entry; one donor is renamed
after giving, so the ledger's saved text still holds the old name. A token
(and a Read-only user) with the box ticked then reads every GET route in the
app's own route table: no donor's name, old or new, and no address, email or
phone of one appears in any answer, in JSON, CSV, a print page or the page a
PDF is drawn from. The donor routes are refused in one sentence, a search by
a name finds nothing, and the amounts are the ones a reader without the box
is given.

PDFs are not drawn here: the page each one is made from is read instead
(pdf_service._draw_pdf is replaced), so nothing in this file needs the PDF
library. Nothing here needs PostgreSQL.
"""

import json
import re
import secrets
import zlib
from datetime import date
from typing import get_args

import pytest
from fastapi.testclient import TestClient

from app.main import _AUTH_EXEMPT_EXACT, _AUTH_EXEMPT_PREFIXES, _AUTH_EXEMPT_RE, app
from app.models.accounts import Account
from app.services import donor_privacy, pdf_service
from tests.test_rbac_users import _login_as
from tests.test_sensitive_route_auth_contract import _iter_app_routes

# Made-up people: no donor of any church is named here.
FIRST = "Zorvane Quillmark"
SECOND_BEFORE = "Brindle Thackwort"
SECOND = "Orsolya Plimwhistle"
CONTACT = ("Quorra", "Vellacott")
FUND_DONOR = "Hesper Dunmarrow Trust"
SECRETS = [
    FIRST,
    SECOND_BEFORE,
    SECOND,
    "Quillmark",
    "Thackwort",
    "Plimwhistle",
    "Vellacott",
    "Dunmarrow",
    "zorvane@quillmark.example",
    "orsolya@plimwhistle.example",
    "quorra@vellacott.example",
    "815-555-0142",
    "815-555-0177",
    "41 Larkspur Hollow",
    "9 Tamarack Mews",
    "Suite 7B",
]
_FOLDED = [s.casefold() for s in SECRETS]
# a name as a file's name or an address writes it
_FOLDED += [s.casefold().replace(" ", "_") for s in SECRETS if " " in s]
_FOLDED += [s.casefold().replace(" ", "%20") for s in SECRETS if " " in s]

YEAR = {"start_date": "2026-01-01", "end_date": "2026-12-31"}


def _ok(r, *codes):
    assert r.status_code in (codes or (200, 201)), r.text
    return r.json()


def _account(db, number):
    return db.query(Account).filter(Account.account_number == number).one().id


@pytest.fixture()
def church(client, db_session, seed_accounts):
    """The books, entered through the API as an administrator."""
    _ok(client.put("/api/settings", json={"company_type": "nonprofit"}))
    client.post("/api/nonprofit/setup-accounts")
    bank, income = _account(db_session, "1000"), _account(db_session, "4000")
    first = _ok(
        client.post(
            "/api/customers",
            json={
                "name": FIRST,
                "email": "zorvane@quillmark.example",
                "phone": "815-555-0142",
                "bill_address1": "41 Larkspur Hollow",
                "bill_address2": "Suite 7B",
                "bill_city": "Shorewood",
                "bill_state": "IL",
                "bill_zip": "60404",
            },
        )
    )["id"]
    second = _ok(
        client.post(
            "/api/customers",
            json={
                "name": SECOND_BEFORE,
                "email": "orsolya@plimwhistle.example",
                "phone": "815-555-0177",
                "ship_address1": "9 Tamarack Mews",
            },
        )
    )["id"]
    _ok(
        client.post(
            f"/api/customers/{first}/contacts",
            json={
                "first_name": CONTACT[0],
                "last_name": CONTACT[1],
                "email": "quorra@vellacott.example",
            },
        )
    )
    fund = _ok(
        client.post(
            "/api/classes",
            json={
                "name": "Roof Fund",
                "restriction": "temporarily_restricted",
                "donor_name": FUND_DONOR,
            },
        ),
    )["id"]
    # a pledge invoiced and paid: the payment's entry says "Payment from ..."
    invoice = _ok(
        client.post(
            "/api/invoices",
            json={
                "customer_id": first,
                "date": "2026-03-02",
                "tax_rate": 0,
                "class_id": fund,
                "lines": [{"description": "Roof pledge", "quantity": 1, "rate": "400"}],
            },
        )
    )
    _ok(
        client.post(
            "/api/payments",
            json={
                "customer_id": first,
                "date": "2026-03-09",
                "amount": "400.00",
                "method": "Check",
                "check_number": "7301",
                "deposit_to_account_id": bank,
                "allocations": [{"invoice_id": invoice["id"], "amount": "400.00"}],
            },
        )
    )
    # the second donor gives before the rename: an unapplied payment, a
    # sales receipt, a line on a bank deposit and a register entry
    _ok(
        client.post(
            "/api/payments",
            json={
                "customer_id": second,
                "date": "2026-04-06",
                "amount": "125.00",
                "method": "Check",
                "check_number": "7302",
                "deposit_to_account_id": bank,
                "allocations": [],
            },
        )
    )
    receipt = _ok(
        client.post(
            "/api/sales-receipts",
            json={
                "customer_id": second,
                "date": "2026-05-09",
                "tax_rate": "0",
                "method": "Cash",
                "lines": [{"description": "Plate gift", "quantity": 1, "rate": "60"}],
            },
        )
    )
    deposit = _ok(
        client.post(
            "/api/deposits",
            json={
                "deposit_to_account_id": bank,
                "date": "2026-06-10",
                "reference": "SLIP-1969",
                "line_ids": [],
                "other_lines": [
                    {"account_id": income, "customer_id": first, "amount": "75.00"},
                    {"account_id": income, "amount": "20.00"},
                ],
            },
        )
    )
    _ok(
        client.post(
            "/api/banking/transactions",
            json={
                "account_id": bank,
                "date": "2026-06-12",
                "amount": "35.00",
                "category_account_id": income,
                "payee": SECOND_BEFORE.upper(),
                "description": f"Gift from {SECOND_BEFORE}",
                "customer_id": second,
            },
        )
    )
    # money from nobody in particular
    _ok(
        client.post(
            "/api/banking/transactions",
            json={
                "account_id": bank,
                "date": "2026-06-14",
                "amount": "52.00",
                "category_account_id": income,
                "description": "Bake sale table",
            },
        )
    )
    _ok(client.put(f"/api/customers/{second}", json={"name": SECOND}))
    return {
        "first": first,
        "second": second,
        "bank": bank,
        "income": income,
        "fund": fund,
        "invoice": invoice,
        "receipt": receipt,
        "deposit": deposit,
    }


def _token(client, label, **fields):
    made = _ok(
        client.post(
            "/api/tokens", json={"label": label, "role": "bookkeeper", **fields}
        )
    )
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {made['token']}"
    return c


@pytest.fixture()
def readers(client, church):
    """(a token with the box ticked, the same token without it)."""
    return (
        _token(client, "hidden", hide_donor_identity=True),
        _token(client, "plain"),
    )


@pytest.fixture()
def pages_not_pdfs(monkeypatch):
    """A PDF is the page it is drawn from, as bytes: read, not rendered."""
    monkeypatch.setattr(
        pdf_service,
        "_draw_pdf",
        lambda page: b"%PDF-1.4 the page:\n" + page.encode("utf-8"),
    )


# ---- the route table --------------------------------------------------------

# Reads that go out to another service, or wait on one: nothing of the books
# is in their answers.
_NOT_WALKED = re.compile(
    r"^/api/(system/update-check|system/app-update|fx/rate|analytics/ai-models"
    r"|simplefin|mercury|ledgersync|auth/oidc|settings/email-oauth)"
)


def _exempt(path: str) -> bool:
    return (
        path in _AUTH_EXEMPT_EXACT
        or path.startswith(_AUTH_EXEMPT_PREFIXES)
        or bool(_AUTH_EXEMPT_RE.match(path))
    )


def _get_routes():
    """Every GET route behind the gate, with its required query fields."""
    seen = {}
    for route in _iter_app_routes(app.routes):
        path = getattr(route, "path", "")
        if "GET" not in (getattr(route, "methods", None) or ()):
            continue
        if not path.startswith("/api/") or _exempt(path):
            continue
        seen[path] = route
    return sorted(seen.items())


def _a_value(name: str, annotation):
    kinds = {annotation, *get_args(annotation)}
    if date in kinds:
        return "2026-06-30"
    if bool in kinds:
        return "false"
    if int in kinds:
        return "2026" if "year" in name else "1"
    return "x"


def _query_for(route) -> dict:
    out = {}
    dependant = getattr(route, "dependant", None)
    for field in getattr(dependant, "query_params", []):
        name = field.name
        if name in YEAR:
            out[name] = YEAR[name]
        elif name in ("date_from", "from_date"):
            out[name] = YEAR["start_date"]
        elif name in ("date_to", "to_date"):
            out[name] = YEAR["end_date"]
        elif name == "year":
            out[name] = "2026"
        elif field.field_info.is_required():
            out[name] = _a_value(name, field.field_info.annotation)
    return out


# The walk asks every GET route twice over, and a test that walks as two
# readers asks four times: taken in one piece it ran to the suite's time limit
# for one test on a slow machine. It is taken in parts instead. A route's part
# comes from its own address, so a route added later moves no other route.
_PARTS = 3


def _part_of(path: str) -> int:
    return zlib.crc32(path.encode("utf-8")) % _PARTS


def _walk(reader, part=None):
    """{(path as asked, query): response} for every GET route, each asked
    with 1 and with 2 for the ids in its path. With a part, only the routes
    in it."""
    answers = {}
    for path, route in _get_routes():
        if _NOT_WALKED.match(path):
            continue
        if part is not None and _part_of(path) != part:
            continue
        query = _query_for(route)
        for record in ("1", "2"):
            asked = re.sub(r"\{[^}]+\}", record, path)
            key = (asked, json.dumps(query, sort_keys=True))
            if key not in answers:
                answers[key] = (path, reader.get(asked, params=query))
    return answers


def _text_of(response) -> str:
    """Everything a reader is sent: the headers and the body, with a JSON
    body also as the text its values decode to."""
    head = "\n".join(f"{k}: {v}" for k, v in response.headers.items())
    body = response.content.decode("utf-8", "replace")
    kind = response.headers.get("content-type", "")
    if "json" in kind and body:
        body += "\n" + json.dumps(response.json(), ensure_ascii=False)
    return head + "\n" + body


def _names_in(response) -> list:
    text = _text_of(response).casefold()
    return [s for s in _FOLDED if s in text]


def _figures(value, out=None):
    """Every number in a JSON answer, in order."""
    out = [] if out is None else out
    if isinstance(value, dict):
        for item in value.values():
            _figures(item, out)
    elif isinstance(value, list):
        for item in value:
            _figures(item, out)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        out.append(value)
    return out


def test_the_parts_of_the_walk_are_the_whole_of_it():
    """Nothing is asked here: the routes are only counted. Every route
    walked is in exactly one part, and the walk is as wide as it was."""
    walked = [path for path, _ in _get_routes() if not _NOT_WALKED.match(path)]
    by_part = [[p for p in walked if _part_of(p) == n] for n in range(_PARTS)]
    assert sorted(p for part in by_part for p in part) == sorted(walked)
    assert len(walked) > 400, len(walked)
    assert all(len(part) > 100 for part in by_part), [len(p) for p in by_part]


@pytest.mark.parametrize("part", range(_PARTS))
def test_no_answer_to_any_get_route_names_a_donor(readers, pages_not_pdfs, part):
    hidden, plain = readers
    answers = _walk(hidden, part)
    assert len(answers) > 180, len(answers)
    leaks = {
        f"{asked}?{query}": found
        for (asked, query), (_, r) in answers.items()
        if (found := _names_in(r))
    }
    assert not leaks, json.dumps(leaks, indent=1)
    answered = [k for k, (_, r) in answers.items() if r.status_code == 200]
    assert len(answered) > 60, len(answered)

    # the same walk without the box does name them, in many places: the walk
    # reaches the donors, and the box is what keeps them out
    shown = _walk(plain, part)
    named = [k for k, (_, r) in shown.items() if _names_in(r)]
    assert len(named) > 12, len(named)

    # a route refused for the box is refused in its one sentence; a file
    # that cannot be read for names in the other; nothing else is taken away
    for key, (path, r) in answers.items():
        before = shown[key][1]
        if donor_privacy.refused(key[0]):
            assert r.status_code == 403, key
            assert r.json() == {"detail": donor_privacy.REFUSAL}, key
        elif r.status_code != before.status_code:
            assert r.status_code == 403, (key, r.status_code, before.status_code)
            assert r.json() == {"detail": donor_privacy.FILE_REFUSAL}, key
            assert "json" not in before.headers.get("content-type", ""), key

    # amounts, totals, dates and ids are the ones the other reader is given
    compared = 0
    for key, (path, r) in answers.items():
        before = shown[key][1]
        if r.status_code != 200 or before.status_code != 200:
            continue
        if "json" not in r.headers.get("content-type", ""):
            continue
        if path in _OWN_ANSWER:
            continue
        assert _figures(r.json()) == _figures(before.json()), key
        compared += 1
    assert compared > 35, compared


# Answers that say which token asked, or the time: not the books' figures.
_OWN_ANSWER = {"/api/whoami", "/api/system", "/api/support/diagnostics"}


def test_every_route_about_a_donor_is_sorted_into_refused_or_numbered():
    """A GET route added later whose address names customers or donors is
    either on the refused list or named here as one that answers with
    numbers: it cannot arrive unsorted."""
    numbered = set()  # none today: each such route is refused
    about = re.compile(r"customer|donor|giving|pledge", re.I)
    unsorted = [
        path
        for path, _ in _get_routes()
        if about.search(path)
        and not donor_privacy.refused(re.sub(r"\{[^}]+\}", "1", path))
        and path not in numbered
    ]
    assert not unsorted, unsorted


def test_the_ledger_says_donor_and_the_number(readers, church):
    hidden, plain = readers
    number = {
        FIRST: donor_privacy.number(church["first"]),
        SECOND: donor_privacy.number(church["second"]),
    }
    ledger = "/api/reports/general-ledger"
    seen = _ok(hidden.get(ledger, params=YEAR)), _ok(plain.get(ledger, params=YEAR))
    as_hidden, as_plain = (json.dumps(s) for s in seen)
    assert f"Payment from {FIRST}" in as_plain
    assert f"Payment from {number[FIRST]}" in as_hidden
    # the renamed donor's saved text holds the old name; the number is the same
    assert f"Payment from {SECOND_BEFORE}" in as_plain
    assert f"Payment from {number[SECOND]}" in as_hidden
    invoices = _ok(hidden.get("/api/invoices"))
    rows = invoices["items"] if isinstance(invoices, dict) else invoices
    assert rows
    for row in rows:
        assert row["customer_name"] == donor_privacy.number(row["customer_id"])
    # a fund's Donor / grantor box is typed text, with no number to give
    funds = _ok(hidden.get("/api/classes"))
    assert FUND_DONOR not in json.dumps(funds)
    assert donor_privacy.UNNUMBERED in json.dumps(funds) or '"donor_name": "Donor"' in (
        json.dumps(funds)
    )


@pytest.mark.parametrize(
    "path",
    [
        "/api/customers",
        "/api/customers/1",
        "/api/customers/1/contacts",
        "/api/customers/past",
        "/api/donors/giving-statement/preview",
        "/api/donors/1/giving-statement/pdf",
        "/api/donors/gifts/payment/1/acknowledgment/preview",
        "/api/reports/income-by-customer",
        "/api/reports/customer-statement/1/pdf",
        "/api/reports/pledges",
        "/api/attachments/invoice/1",
        "/api/audit",
        "/api/activity",
        "/api/bank-rules",
        "/api/backups",
        "/api/csv/export/customers",
        "/api/iif/export/all",
    ],
)
def test_the_donor_routes_are_refused_in_one_sentence(readers, path):
    hidden, plain = readers
    r = hidden.get(path, params=YEAR)
    assert r.status_code == 403, r.text
    assert r.json() == {"detail": donor_privacy.REFUSAL}
    assert r.json()["detail"].count(".") == 1
    assert plain.get(path, params=YEAR).status_code != 403


def test_a_donor_record_is_not_written_either(readers, church):
    hidden, _ = readers
    for call in (
        hidden.post("/api/customers", json={"name": "Anyone"}),
        hidden.put(f"/api/customers/{church['first']}", json={"notes": "x"}),
        hidden.delete(f"/api/customers/{church['first']}"),
    ):
        assert call.status_code == 403
        assert call.json() == {"detail": donor_privacy.REFUSAL}


def _found(reader, path, **params):
    r = reader.get(path, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def _count(answer) -> int:
    """How many records an answer lists, whatever its shape."""
    if isinstance(answer, list):
        return len(answer)
    if isinstance(answer, dict):
        for key in ("items", "results", "lines", "rows"):
            if isinstance(answer.get(key), list):
                return len(answer[key])
        return sum(_count(v) for v in answer.values() if isinstance(v, (list, dict)))
    return 0


@pytest.mark.parametrize(
    "term",
    [
        FIRST,
        "Quillmark",
        "quill",
        "from Zorvane",
        "from Z",
        "Thackwort",
        SECOND,
        "Vellacott",
        "zorvane@quillmark.example",
        "8155550142",
    ],
)
def test_a_search_by_a_name_finds_nothing(readers, church, term):
    hidden, plain = readers
    nothing = "zz-no-such-text-zz"
    for path, field, more in (
        ("/api/search", "q", {}),
        ("/api/invoices", "search", {}),
        ("/api/reclassify/lines", "payee", YEAR),
        ("/api/journal", "search", {}),
        ("/api/payments", "search", {}),
        ("/api/sales-receipts", "search", {}),
    ):
        asked = hidden.get(path, params={field: term, **more})
        empty = hidden.get(path, params={field: nothing, **more})
        assert asked.status_code == empty.status_code, (path, asked.text)
        # exactly the answer of a search that matches nothing
        assert asked.content == empty.content, (path, term)
        assert not _names_in(asked)


def test_the_searches_do_find_the_donors_for_a_reader_shown_names(readers, church):
    """The searches above are real ones: without the box they answer."""
    _, plain = readers
    assert _count(_found(plain, "/api/search", q="Quillmark")) > 0
    assert _count(_found(plain, "/api/invoices", search="Quillmark")) > 0


def test_a_search_by_a_document_number_an_amount_or_a_memo_still_works(readers, church):
    hidden, plain = readers
    number = church["invoice"]["invoice_number"]
    for path, params in (
        ("/api/search", {"q": number}),
        ("/api/invoices", {"search": number}),
        ("/api/search", {"q": "SLIP-1969"}),
        ("/api/search", {"q": "400.00"}),
        ("/api/search", {"q": "7301"}),
        ("/api/search", {"q": "Bake sale"}),
    ):
        got, same = _found(hidden, path, **params), _found(plain, path, **params)
        assert _count(got) > 0, (path, params)
        assert _count(got) == _count(same), (path, params)
        assert not _names_in(hidden.get(path, params=params))


def test_an_order_by_name_is_not_given(readers, church):
    hidden, _ = readers
    plain_order = hidden.get("/api/invoices")
    by_name = hidden.get("/api/invoices", params={"sort": "customer_name"})
    assert by_name.status_code in (200, 400, 422)
    if by_name.status_code == 200:
        assert by_name.content == plain_order.content


def test_what_touches_a_name():
    names = donor_privacy.NameIndex([FIRST, "815-555-0142"])
    for term in (
        FIRST,
        FIRST.upper(),
        "quill",
        "vane",
        "mark",
        "Payment from Zorvane Quillmark",
        "from Zor",
        "from z",
        "Quillmark pledge",
        "k pledge",
        "8155550142",
        "555-0142",
    ):
        assert names.touches(term), term
    for term in ("roof", "INV-1001", "400.00", "pledge", "fromage", "7301", "5550"):
        assert not names.touches(term), term


def test_backups_and_hidden_donors_are_refused_together(client, church):
    both = client.post(
        "/api/tokens",
        json={
            "label": "both",
            "role": "bookkeeper",
            "allow_backups": True,
            "hide_donor_identity": True,
        },
    )
    assert both.status_code == 400
    assert both.json() == {"detail": donor_privacy.BACKUPS_REFUSAL}
    assert [t["label"] for t in _ok(client.get("/api/tokens"))] == []

    backups = _ok(
        client.post(
            "/api/tokens",
            json={"label": "backups", "role": "bookkeeper", "allow_backups": True},
        )
    )
    late = client.put(
        f"/api/tokens/{backups['id']}", json={"hide_donor_identity": True}
    )
    assert late.status_code == 400
    assert late.json() == {"detail": donor_privacy.BACKUPS_REFUSAL}

    hides = _ok(
        client.post(
            "/api/tokens",
            json={"label": "hides", "role": "readonly", "hide_donor_identity": True},
        )
    )
    assert hides["hide_donor_identity"] is True
    late = client.put(f"/api/tokens/{hides['id']}", json={"allow_backups": True})
    assert late.status_code == 400
    assert late.json() == {"detail": donor_privacy.BACKUPS_REFUSAL}
    # one for the other, in one save
    swapped = _ok(
        client.put(
            f"/api/tokens/{hides['id']}",
            json={"allow_backups": True, "hide_donor_identity": False},
        )
    )
    assert swapped["allow_backups"] is True
    assert swapped["hide_donor_identity"] is False


def test_a_row_that_says_both_still_makes_no_backup(client, church, db_session):
    """A row edited outside the app: the box wins."""
    from app.models.api_tokens import ApiToken

    made = _ok(
        client.post(
            "/api/tokens",
            json={"label": "edited", "role": "bookkeeper", "allow_backups": True},
        )
    )
    row = db_session.get(ApiToken, made["id"])
    row.hide_donor_identity = True
    db_session.commit()
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {made['token']}"
    for call in (c.get("/api/backups"), c.post("/api/backups")):
        assert call.status_code == 403
        assert call.json() == {"detail": donor_privacy.REFUSAL}


def test_a_token_is_made_without_the_box(client, church):
    made = _ok(client.post("/api/tokens", json={"label": "t", "role": "readonly"}))
    assert made["hide_donor_identity"] is False
    c = TestClient(app)
    c.headers["Authorization"] = f"Bearer {made['token']}"
    assert _ok(c.get("/api/whoami"))["hide_donor_identity"] is False
    assert FIRST in c.get("/api/customers").text


def test_a_print_page_opened_by_its_one_time_address_is_numbered(readers, church):
    hidden, plain = readers
    sheet = {
        "path": "/api/reports/general-ledger/print",
        "query": "start_date=2026-01-01&end_date=2026-12-31",
    }
    for reader, named in ((plain, True), (hidden, False)):
        made = _ok(reader.post("/api/print-tokens", json=sheet))
        page = TestClient(app).get(f"/print/{made['token']}")
        assert page.status_code == 200
        assert (FIRST in page.text) is named
        assert bool(_names_in(page)) is named
    assert f"Payment from {donor_privacy.number(church['first'])}" in page.text


def test_an_invoices_payment_link_is_not_given(readers, church):
    """The page behind the link is addressed to the donor by name."""
    hidden, plain = readers
    invoice = church["invoice"]["id"]
    link = plain.get(f"/api/payments/payment-link/{invoice}")
    assert link.status_code != 403
    refused = hidden.get(f"/api/payments/payment-link/{invoice}")
    assert refused.status_code == 403
    assert refused.json() == {"detail": donor_privacy.REFUSAL}
    assert _ok(hidden.get(f"/api/invoices/{invoice}")).get("payment_token") is None


def test_a_save_leaves_the_fields_the_reader_is_not_shown(readers, church, client):
    """The invoice is read with its address blank; sent back as read, the
    address in the books is the one it had."""
    hidden, _ = readers
    invoice = church["invoice"]["id"]
    before = _ok(client.get(f"/api/invoices/{invoice}"))
    assert before["bill_address1"] == "41 Larkspur Hollow"
    read = _ok(hidden.get(f"/api/invoices/{invoice}"))
    assert read["bill_address1"] == "" and read["bill_city"] == ""
    saved = hidden.put(
        f"/api/invoices/{invoice}",
        json={
            "po_number": "PO-77",
            "bill_address1": read["bill_address1"],
            "bill_city": read["bill_city"],
        },
    )
    assert saved.status_code == 200, saved.text
    assert not _names_in(saved)
    after = _ok(client.get(f"/api/invoices/{invoice}"))
    assert after["po_number"] == "PO-77"
    assert after["bill_address1"] == "41 Larkspur Hollow"
    assert after["bill_city"] == before["bill_city"]
    # and a gift is recorded by the donor's number, with its answer numbered
    gift = hidden.post(
        "/api/payments",
        json={
            "customer_id": church["second"],
            "date": "2026-07-01",
            "amount": "15.00",
            "method": "Cash",
            "deposit_to_account_id": church["bank"],
            "allocations": [],
        },
    )
    assert gift.status_code == 201, gift.text
    assert not _names_in(gift)
    assert gift.json()["customer_id"] == church["second"]


# ---- the Read-only user -----------------------------------------------------


def _user(client, username, role, **fields):
    word = secrets.token_urlsafe(16)
    made = client.post(
        "/api/users",
        json={"username": username, "password": word, "role": role, **fields},
    )
    return made, word


def _signed_in(client, username, role, **fields):
    made, word = _user(client, username, role, **fields)
    row = _ok(made)
    c = TestClient(app)
    _login_as(c, username, word)
    # the one-time password an administrator gives is replaced at sign-in
    if c.get("/api/whoami").status_code == 403:
        new = secrets.token_urlsafe(16)
        changed = c.post(
            "/api/auth/change-password",
            json={"current_password": word, "new_password": new},
        )
        assert changed.status_code == 200, changed.text
    return c, row


def test_the_box_is_a_read_only_users(client, church):
    for role in ("bookkeeper", "accountant", "admin"):
        made, _ = _user(client, f"u-{role}", role, hide_donor_identity=True)
        assert made.status_code == 400
        assert made.json() == {"detail": donor_privacy.READONLY_ONLY}
    plain = _ok(_user(client, "keeper", "bookkeeper")[0])
    late = client.put(f"/api/users/{plain['id']}", json={"hide_donor_identity": True})
    assert late.status_code == 400
    assert late.json() == {"detail": donor_privacy.READONLY_ONLY}


@pytest.mark.parametrize("part", range(_PARTS))
def test_no_answer_to_a_read_only_user_with_the_box_names_a_donor(
    client, church, pages_not_pdfs, part
):
    """The walk again, as a person signed in rather than a token."""
    trustee, _ = _signed_in(client, "trustee", "readonly", hide_donor_identity=True)
    answers = _walk(trustee, part)
    leaks = {
        f"{asked}?{query}": found
        for (asked, query), (_, r) in answers.items()
        if (found := _names_in(r))
    }
    assert not leaks, json.dumps(leaks, indent=1)
    answered = sum(r.status_code == 200 for _, r in answers.values())
    assert answered > 50, answered


def test_a_read_only_user_with_the_box_reads_as_the_token_does(
    client, church, pages_not_pdfs
):
    trustee, row = _signed_in(client, "trustee", "readonly", hide_donor_identity=True)
    auditor, other = _signed_in(client, "auditor", "readonly")
    assert row["hide_donor_identity"] is True
    assert other["hide_donor_identity"] is False
    assert _ok(trustee.get("/api/whoami"))["hide_donor_identity"] is True

    refused = trustee.get("/api/customers")
    assert refused.status_code == 403
    assert refused.json() == {"detail": donor_privacy.REFUSAL}
    assert FIRST in auditor.get("/api/customers").text

    number = donor_privacy.number(church["first"])
    ledger = trustee.get("/api/reports/general-ledger", params=YEAR)
    assert f"Payment from {number}" in ledger.text
    # a search by a name finds nothing; one by a number finds the invoice
    invoice = church["invoice"]["invoice_number"]
    assert _count(_found(trustee, "/api/invoices", search="Quillmark")) == 0
    assert _count(_found(trustee, "/api/invoices", search=invoice)) == 1
    assert _count(_found(auditor, "/api/invoices", search="Quillmark")) == 1

    # unticked, the same person is shown names on the next request
    _ok(client.put(f"/api/users/{row['id']}", json={"hide_donor_identity": False}))
    assert FIRST in trustee.get("/api/customers").text
    # ... and the box does not follow a user to another role
    _ok(client.put(f"/api/users/{row['id']}", json={"hide_donor_identity": True}))
    _ok(client.put(f"/api/users/{row['id']}", json={"role": "bookkeeper"}))
    users = {u["username"]: u for u in _ok(client.get("/api/users"))}
    assert users["trustee"]["hide_donor_identity"] is False


# ---- nothing changes for anyone else ----------------------------------------

_SAMPLE = [
    ("/api/customers", {}),
    ("/api/invoices", {}),
    ("/api/payments", {}),
    ("/api/journal", {}),
    ("/api/deposits", {}),
    ("/api/sales-receipts", {}),
    ("/api/classes", {}),
    ("/api/search", {"q": "Quillmark"}),
    ("/api/reports/general-ledger", YEAR),
    ("/api/reports/general-ledger/csv", YEAR),
    ("/api/reports/general-ledger/print", YEAR),
    ("/api/reports/general-ledger/pdf", YEAR),
    ("/api/reports/income-by-customer", YEAR),
    ("/api/reports/ar-aging", {}),
    ("/api/reports/profit-loss", YEAR),
    ("/api/banking/check-register", {"account_id": 1}),
    ("/api/invoices/1/print-preview", {}),
]


def test_with_the_box_off_every_answer_is_as_it_was(
    client, church, readers, pages_not_pdfs, monkeypatch
):
    """Byte for byte: a token without the box is answered exactly as it is
    with this module's part of the gate taken out."""
    _, plain = readers
    now = [plain.get(path, params=params) for path, params in _SAMPLE]

    def never(*args, **kwargs):
        raise AssertionError("an answer was read for names with the box off")

    monkeypatch.setattr(donor_privacy, "numbered", never)
    monkeypatch.setattr(donor_privacy, "prepare", never)
    monkeypatch.setattr(donor_privacy, "masker", lambda: None)
    monkeypatch.setattr(donor_privacy, "page_for_pdf", lambda page: page)
    monkeypatch.setattr(donor_privacy, "refused", lambda path: False)
    for (path, params), before in zip(_SAMPLE, now):
        after = plain.get(path, params=params)
        assert after.status_code == before.status_code == 200, (path, before.text)
        assert after.content == before.content, path
        assert after.headers.get("content-type") == before.headers.get(
            "content-type"
        ), path
        assert after.headers.get("content-disposition") == before.headers.get(
            "content-disposition"
        ), path
    # and the administrator's own session, whose pages print from these
    for path, params in _SAMPLE:
        assert client.get(path, params=params).status_code == 200, path


# ---- the migration ----------------------------------------------------------


def test_the_migration_adds_the_two_columns_and_takes_them_away(tmp_path):
    """f1969d0e7a3b on a SQLite file at the revision before: a token and a
    user that exist start without the box, and going back leaves the tables
    as they were."""
    import sqlalchemy as sa
    from alembic import command

    from tests.test_migration_api_token_pack import _add, _cfg

    before, revision = "d2b7f39a6c15", "f1969d0e7a3b"
    url = f"sqlite:///{tmp_path / 'books.db'}"
    engine = sa.create_engine(url)

    def has(table):
        names = {c["name"] for c in sa.inspect(engine).get_columns(table)}
        return "hide_donor_identity" in names

    try:
        command.upgrade(_cfg(url), before)
        # the first migration makes the tables from the models as they are
        # now, so the columns may be there already
        if has("api_tokens"):
            command.stamp(_cfg(url), revision)
            command.downgrade(_cfg(url), before)
        assert not has("api_tokens") and not has("users")
        with engine.begin() as conn:
            _add(conn, "old")
        command.upgrade(_cfg(url), revision)
        assert has("api_tokens") and has("users")
        with engine.connect() as conn:
            rows = conn.execute(
                sa.text("SELECT label, hide_donor_identity FROM api_tokens")
            ).fetchall()
            assert [(label, bool(box)) for label, box in rows] == [("old", False)]
        # over what is already there: nothing to do
        command.stamp(_cfg(url), before)
        command.upgrade(_cfg(url), revision)
        command.downgrade(_cfg(url), before)
        assert not has("api_tokens") and not has("users")
        with engine.connect() as conn:
            assert conn.execute(sa.text("SELECT label FROM api_tokens")).fetchall() == [
                ("old",)
            ]
    finally:
        engine.dispose()


# ---- a document sent by mail ------------------------------------------------


def test_a_reader_who_is_not_shown_the_donor_does_not_mail_the_document(
    readers, church, monkeypatch
):
    """A document sent by mail is drawn in the request that sends it, so a
    reader donor identity is hidden from would send the numbered one: the
    donor's own invoice addressed to a number. The send is refused in the
    one sentence, and nothing is sent. The same token without the box is
    not refused."""
    hidden, plain = readers
    sent = []
    from app.services import email_service

    for name in dir(email_service):
        if name.startswith("send"):
            monkeypatch.setattr(
                email_service, name, lambda *a, **k: sent.append((a, k)) or True
            )
    invoice = church["invoice"]["id"]
    sends = [
        f"/api/invoices/{invoice}/email",
        f"/api/invoices/{invoice}/email-preview",
        "/api/estimates/1/email",
        "/api/purchase-orders/1/email",
        "/api/reports/batch-email-statements",
    ]
    for path in sends:
        r = hidden.post(path, json={})
        assert r.status_code == 403, (path, r.status_code)
        assert r.json() == {"detail": donor_privacy.REFUSAL}, path
    assert sent == []
    # the one sentence is not what the other token is answered
    for path in sends:
        shown = plain.post(path, json={})
        assert shown.status_code != 403 or shown.json() != {
            "detail": donor_privacy.REFUSAL
        }, path
    # marking an invoice sent, and the templates' own test message, send
    # nothing of a donor's and are not taken away
    assert not donor_privacy.refused(f"/api/invoices/{invoice}/send")
    assert not donor_privacy.refused("/api/email-templates/1/send-test")
