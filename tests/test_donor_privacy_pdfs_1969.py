"""Hide donor identity on paper (#1969): what a PDF and a print page show.

tests/test_donor_privacy_1969.py reads every answer for a donor's whole
name. A printed page can show less than a whole name and still say who gave:
a report cuts its Name column to a width, a long word is set in a piece of
its own, and an address has a city line no list of names holds. Here the
pages are read the way a person reads them, as the words on the sheet:

- a made-up church whose donors have names made to be cut (long, one with a
  word of twenty letters, one with an apostrophe, one renamed after giving),
  addresses with every part filled in, a street line typed on one invoice
  alone, and a person the invoice is addressed to;
- every PDF, print page and file export in the app's route table is asked by
  a token with the box: no name, no part of one of four or more letters, and
  no part of an address is in the words of any of them;
- the PDFs a donor appears on are drawn and their text read back out of the
  PDF itself, where the PDF library is installed; where it is not (the
  Windows runner) the same routes are read as the page each is drawn from.
  Nothing here skips;
- a reader without the box is given byte for byte the PDF they were given
  before.
"""

import html as html_lib
import io
import json
import re

import pytest
from app.services import donor_privacy, pdf_service
from tests.conftest import WEASYPRINT_AVAILABLE
from tests.test_donor_privacy_1969 import (
    _NOT_WALKED,
    YEAR,
    _account,
    _get_routes,
    _ok,
    _query_for,
    _signed_in,
    _token,
)

# Made-up people, with names no word of a report begins or ends like.
LONG = "Zorvane Quillmarkenshaw Ysoldwyn"  # cut by any column
WORDY = "Tamzyn Vexelhoffenstaedtler"  # a word of twenty letters
QUOTED = "Brynzel O'Qwillerby"  # written &#39; on a page
BEFORE = "Thwackwort Uzziel Jyndrake"  # the name the ledger saved
AFTER = "Orsolya Plimwhistle"
PERSON = ("Quorra", "Vellacotte")  # whom the invoice is addressed to
NAMES = [LONG, WORDY, QUOTED, BEFORE, AFTER, " ".join(PERSON)]
STREETS = ["41 Larkspur Hollowgate", "Suite 7B-Zq", "9 Tamarack Mewsley"]
ONLY_ON_THE_INVOICE = "77 Xanthippe Crescentway"
CITIES = ["Quennelby", "Wyxhamstead"]
ZIPS = ["60497-3518", "97003-6642"]
COUNTRY = "Ruritania"
REACH = ["zorvane@quillmarkenshaw.example", "815-555-0142", "815-555-0177"]
ADDRESS_PARTS = STREETS + [ONLY_ON_THE_INVOICE] + CITIES + ZIPS + [COUNTRY] + REACH

_LETTERS = re.compile(r"[^\W\d_]+")
# every word of a name or an address that is four letters or more
_WORDS = sorted(
    {
        w.casefold()
        for text in NAMES + STREETS + [ONLY_ON_THE_INVOICE] + CITIES + [COUNTRY]
        for w in _LETTERS.findall(text)
        if len(w) >= 4
    }
)
_NUMBERS = sorted({n for text in ADDRESS_PARTS for n in re.findall(r"\d{3,}", text)})


@pytest.fixture()
def church(client, db_session, seed_accounts):
    _ok(client.put("/api/settings", json={"company_type": "nonprofit"}))
    client.post("/api/nonprofit/setup-accounts")
    bank, income = _account(db_session, "1000"), _account(db_session, "4000")

    def donor(name, **more):
        return _ok(client.post("/api/customers", json={"name": name, **more}))["id"]

    long = donor(
        LONG,
        email=REACH[0],
        phone=REACH[1],
        bill_address1=STREETS[0],
        bill_address2=STREETS[1],
        bill_city=CITIES[0],
        bill_state="IL",
        bill_zip=ZIPS[0],
        bill_country=COUNTRY,
        ship_address1=STREETS[2],
        ship_city=CITIES[1],
        ship_state="OR",
        ship_zip=ZIPS[1],
        ship_country=COUNTRY,
    )
    wordy = donor(WORDY, bill_city=CITIES[1], bill_state="OR", bill_zip=ZIPS[1])
    quoted = donor(QUOTED, phone=REACH[2])
    renamed = donor(BEFORE, bill_address1=STREETS[2], bill_city=CITIES[0])
    person = _ok(
        client.post(
            f"/api/customers/{long}/contacts",
            json={"first_name": PERSON[0], "last_name": PERSON[1]},
        )
    )["id"]

    def invoice(customer, day, words, amount, **more):
        return _ok(
            client.post(
                "/api/invoices",
                json={
                    "customer_id": customer,
                    "date": day,
                    "tax_rate": 0,
                    "lines": [{"description": words, "quantity": 1, "rate": amount}],
                    **more,
                },
            )
        )

    def paid(customer, day, amount, inv=None):
        _ok(
            client.post(
                "/api/payments",
                json={
                    "customer_id": customer,
                    "date": day,
                    "amount": amount,
                    "method": "Check",
                    "deposit_to_account_id": bank,
                    "allocations": (
                        [{"invoice_id": inv["id"], "amount": amount}] if inv else []
                    ),
                },
            )
        )

    first = invoice(
        long,
        "2026-03-02",
        "Roof pledge",
        "400",
        contact_id=person,
        notes=f"With thanks to {LONG} for the roof.",
    )
    paid(long, "2026-03-09", "400.00", first)
    # a street line typed on this invoice alone: no donor's record has it
    typed = invoice(
        wordy,
        "2026-03-11",
        f"Organ fund, in memory, from {WORDY}",
        "250",
        bill_address1=ONLY_ON_THE_INVOICE,
        bill_city=CITIES[1],
        bill_state="OR",
        bill_zip=ZIPS[1],
    )
    paid(wordy, "2026-03-12", "250.00", typed)
    third = invoice(quoted, "2026-03-15", "Window pledge", "90")
    paid(quoted, "2026-03-20", "90.00", third)
    # the fourth donor gives, and is renamed afterwards
    fourth = invoice(renamed, "2026-04-01", "Bell pledge", "310")
    paid(renamed, "2026-04-06", "310.00", fourth)
    receipt = _ok(
        client.post(
            "/api/sales-receipts",
            json={
                "customer_id": renamed,
                "date": "2026-05-09",
                "tax_rate": "0",
                "method": "Cash",
                "lines": [{"description": "Plate gift", "quantity": 1, "rate": "60"}],
            },
        )
    )
    estimate = _ok(
        client.post(
            "/api/estimates",
            json={
                "customer_id": long,
                "date": "2026-05-12",
                "lines": [{"description": "Hall rental", "quantity": 1, "rate": 75}],
            },
        )
    )
    memo = _ok(
        client.post(
            "/api/credit-memos",
            json={
                "customer_id": long,
                "date": "2026-05-14",
                "lines": [{"description": "Pledge reduced", "quantity": 1, "rate": 25}],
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
                    {"account_id": income, "customer_id": wordy, "amount": "75.00"},
                    {"account_id": income, "customer_id": quoted, "amount": "20.00"},
                ],
            },
        )
    )
    for who, customer in ((BEFORE, renamed), (LONG, long), (QUOTED, quoted)):
        _ok(
            client.post(
                "/api/banking/transactions",
                json={
                    "account_id": bank,
                    "date": "2026-06-12",
                    "amount": "35.00",
                    "category_account_id": income,
                    "payee": who.upper(),
                    "description": f"Correction for {who}",
                    "customer_id": customer,
                },
            )
        )
    _ok(client.put(f"/api/customers/{renamed}", json={"name": AFTER}))
    return {
        "bank": bank,
        "income": income,
        "donors": {"long": long, "wordy": wordy, "quoted": quoted, "renamed": renamed},
        "invoices": [first["id"], typed["id"], third["id"], fourth["id"]],
        "receipt": receipt["invoice"]["id"],
        "estimate": estimate["id"],
        "memo": memo["id"],
        "deposit": deposit["transaction_id"],
    }


@pytest.fixture()
def readers(client, church):
    """(a token with the box ticked, the same token without it)."""
    return (
        _token(client, "hidden", hide_donor_identity=True),
        _token(client, "plain"),
    )


# ---- reading a sheet --------------------------------------------------------

_DROPPED = re.compile(r"<(style|script|title)\b.*?</\1\s*>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_PAGE_MARK = b"%PDF-1.4 the page:\n"


def _page_not_pdf(monkeypatch):
    """A PDF is the page it is drawn from, as bytes: read, not rendered."""
    monkeypatch.setattr(
        pdf_service, "_draw_pdf", lambda page: _PAGE_MARK + page.encode("utf-8")
    )


def _words_of_a_page(page: str) -> list:
    """The words a page shows, twice over: with its tags taken as nothing
    (a word set in two elements reads as one) and as spaces."""
    kept = []
    title = re.search(r"<title\b[^>]*>(.*?)</title\s*>", page, re.S | re.I)
    body = _DROPPED.sub(" ", page)
    for tags_as in ("", " "):
        text = html_lib.unescape(_TAG.sub(tags_as, body))
        kept.append(text + " " + (html_lib.unescape(title.group(1)) if title else ""))
    return kept


def _sheets(response) -> list:
    """What the answer shows a reader, as text (one or more readings of it)
    with the headers, which carry a file's name."""
    head = "\n".join(f"{k}: {v}" for k, v in response.headers.items())
    kind = response.headers.get("content-type", "")
    body = response.content
    if body.startswith(_PAGE_MARK):
        texts = _words_of_a_page(body[len(_PAGE_MARK) :].decode("utf-8"))
    elif body.startswith(b"%PDF-"):
        import pypdf

        reader = pypdf.PdfReader(io.BytesIO(body))
        texts = ["\n".join(page.extract_text() for page in reader.pages)]
        info = reader.metadata or {}
        texts[0] += "\n" + " ".join(str(v) for v in info.values())
    elif "html" in kind:
        texts = _words_of_a_page(body.decode("utf-8", "replace"))
    else:
        texts = [body.decode("utf-8", "replace")]
    return [head + "\n" + text for text in texts]


def _said(response) -> list:
    """Each thing about a donor that the answer shows: a whole name or
    address part, a word of one, a part of a word of four letters or more at
    a word's start or end (what a cut leaves), a street or ZIP number."""
    found = set()
    for text in _sheets(response):
        folded = " ".join(text.split()).casefold()
        squeezed = re.sub(r"\s+", "", folded)
        for whole in NAMES + ADDRESS_PARTS:
            if whole.casefold() in folded:
                found.add(whole)
            elif re.sub(r"\s+", "", whole.casefold()) in squeezed:
                found.add(whole)
        for number in _NUMBERS:
            if re.search(rf"(?<!\d){number}(?!\d)", folded):
                found.add(number)
        for seen in set(_LETTERS.findall(folded)):
            if len(seen) < 4:
                continue
            for word in _WORDS:
                if seen in word and (word.startswith(seen) or word.endswith(seen)):
                    found.add(f"{seen} (of {word})")
                elif word in seen:
                    found.add(f"{word} (in {seen})")
    return sorted(found)


def test_the_reading_finds_a_name_however_it_is_set():
    """The check itself: a cut name, a word in a piece of its own, an
    escaped quote mark and a city line are each found; a sheet of numbers
    and ordinary words is clean."""

    class Answer:
        def __init__(self, page):
            self.headers = {"content-type": "text/html"}
            self.content = page.encode("utf-8")

    cut = LONG[:12]
    for page, expected in (
        (f"<td>Invoice #1002 - {cut}…</td>", "quil"),
        ('<td>Tamzyn <span class="long-word">Vexelhoffenstaedtler</span></td>', WORDY),
        ("<td>Brynzel O&#39;Qwillerby</td>", QUOTED),
        (f"<div>Donor 2<br>{CITIES[0]}, IL {ZIPS[0]}</div>", CITIES[0]),
        (f"<div>{CITIES[0][:5]}<span>{CITIES[0][5:]}</span></div>", CITIES[0]),
    ):
        assert any(expected.casefold() in s.casefold() for s in _said(Answer(page))), (
            page,
            _said(Answer(page)),
        )
    assert not _said(Answer("<td>Donor 4</td><td>Total Income 1,240.00</td>"))


# ---- the routes a donor can be printed on -----------------------------------

_FILE_ROUTE = re.compile(
    r"/(pdf|print|print-preview|csv|statement|receipt)$"
    r"|/export[./]|\.(csv|pdf|xlsx)$|/(print|pdf|unprinted|test-print|test-slip)$"
    r"|/(csv|iif)/export/|/templates/|/file$"
)
_IDS = ("1", "2", "3", "4")


def _file_routes():
    return [
        (path, route)
        for path, route in _get_routes()
        if _FILE_ROUTE.search(path) and not _NOT_WALKED.match(path)
    ]


def _ask_every_file_route(reader) -> dict:
    answers = {}
    for path, route in _file_routes():
        query = _query_for(route)
        for record in _IDS:
            asked = re.sub(r"\{[^}]+\}", record, path)
            key = (asked, json.dumps(query, sort_keys=True))
            if key not in answers:
                answers[key] = reader.get(asked, params=query)
    return answers


def _donor_routes(church) -> list:
    """The PDFs a donor is printed on, asked the way the app asks them."""
    income, bank = church["income"], church["bank"]
    listed = [
        ("/api/reports/profit-loss-detail/pdf", YEAR),
        ("/api/reports/account-transactions/pdf", {"account_id": income, **YEAR}),
        ("/api/reports/account-transactions/pdf", {"account_id": bank, **YEAR}),
        ("/api/reports/account-transactions/pdf", {"section": "income", **YEAR}),
        ("/api/reports/general-ledger/pdf", YEAR),
        ("/api/reports/ar-aging/pdf", {"as_of_date": "2026-12-31"}),
        ("/api/analytics/export.pdf", {}),
        (f"/api/deposits/{church['deposit']}/pdf", {}),
        (f"/api/estimates/{church['estimate']}/pdf", {}),
        (f"/api/credit-memos/{church['memo']}/pdf", {}),
        (f"/api/invoices/{church['receipt']}/pdf", {}),
        ("/api/invoices/pdf", {"ids": ",".join(map(str, church["invoices"]))}),
    ]
    listed += [(f"/api/invoices/{i}/pdf", {}) for i in church["invoices"]]
    return listed


def test_the_file_routes_are_the_ones_the_app_has():
    """Nothing is asked: the routes are counted, so the walk below is as
    wide as it was, and each route this file names is one the walk takes."""
    paths = {path for path, _ in _file_routes()}
    assert len(paths) > 250, len(paths)
    assert len([p for p in paths if p.endswith("/pdf")]) > 80
    for path in (
        "/api/reports/profit-loss-detail/pdf",
        "/api/reports/profit-loss-detail/print",
        "/api/reports/profit-loss-detail/csv",
        "/api/reports/account-transactions/pdf",
        "/api/reports/general-ledger/pdf",
        "/api/invoices/{invoice_id}/pdf",
        "/api/invoices/{invoice_id}/print-preview",
        "/api/invoices/pdf",
        "/api/invoices/print-preview",
        "/api/estimates/{estimate_id}/pdf",
        "/api/credit-memos/{cm_id}/pdf",
        "/api/deposits/{deposit_id}/pdf",
        "/api/analytics/export.pdf",
        "/api/csv/export/invoices",
        "/api/iif/export/invoices",
    ):
        assert path in paths, path


def test_no_pdf_print_page_or_export_shows_a_donor(readers, church, monkeypatch):
    """Every PDF (as the page it is drawn from), print page and file export
    in the route table, and the donors' own documents by their ids."""
    _page_not_pdf(monkeypatch)
    hidden, plain = readers
    answers = _ask_every_file_route(hidden)
    for path, params in _donor_routes(church):
        answers[(path, json.dumps(params, sort_keys=True))] = hidden.get(
            path, params=params
        )
        for other in ("print", "print-preview"):
            if path.endswith("/pdf") and path != "/api/invoices/pdf":
                page = path[: -len("pdf")] + other
                answers[(page, json.dumps(params, sort_keys=True))] = hidden.get(
                    page, params=params
                )
    assert len(answers) > 300, len(answers)
    leaks = {
        f"{asked}?{query}": found
        for (asked, query), r in answers.items()
        if (found := _said(r))
    }
    assert not leaks, json.dumps(leaks, indent=1, ensure_ascii=False)
    # nothing is an error: a page is given, refused in a sentence, or not there
    codes = {key: r.status_code for key, r in answers.items()}
    assert not {k: c for k, c in codes.items() if c >= 500}, codes
    answered = [k for k, c in codes.items() if c == 200]
    assert len(answered) > 100, len(answered)
    # the walk reaches the donors: without the box the same routes name them
    named = [key for key, r in _ask_every_file_route(plain).items() if _said(r)]
    assert len(named) > 12, named


def test_the_pdfs_a_donor_is_on_are_read(readers, church, monkeypatch):
    """The PDFs themselves, drawn and read back as text, where the PDF
    library is here; the page each is drawn from where it is not."""
    if not WEASYPRINT_AVAILABLE:
        _page_not_pdf(monkeypatch)
    hidden, plain = readers
    number = {k: donor_privacy.number(v) for k, v in church["donors"].items()}
    for path, params in _donor_routes(church):
        shown = plain.get(path, params=params)
        assert shown.status_code == 200, (path, shown.text[:300])
        assert shown.content.startswith(b"%PDF-"), path
        # the reading works: the reader without the box is shown a donor
        assert _said(shown), path
        r = hidden.get(path, params=params)
        assert r.status_code == 200, (path, r.text[:300])
        assert r.content.startswith(b"%PDF-"), path
        assert not _said(r), (path, params, _said(r))
        if "/invoices/" in path or "profit-loss-detail" in path:
            text = " ".join(" ".join(_sheets(r)).split())
            assert any(n in text for n in number.values()), (path, text[:600])
    # the report that cut the name: the Name column says the number
    detail = hidden.get("/api/reports/profit-loss-detail/pdf", params=YEAR)
    text = " ".join(" ".join(_sheets(detail)).split())
    assert f"Correction for {number['renamed']}" in text, text[:900]
    assert f"Correction for {number['long']}" in text, text[:900]


def test_an_invoice_on_paper_has_no_address(readers, church, monkeypatch):
    """Under the heading: the donor's number, and no street, city, state and
    ZIP, country or person, on the PDF's page and on the print preview."""
    _page_not_pdf(monkeypatch)
    hidden, plain = readers
    first, typed = church["invoices"][0], church["invoices"][1]
    long, wordy = church["donors"]["long"], church["donors"]["wordy"]
    for invoice, donor, parts in (
        (first, long, [STREETS[0], STREETS[1], CITIES[0], ZIPS[0], COUNTRY, PERSON[1]]),
        (typed, wordy, [ONLY_ON_THE_INVOICE, CITIES[1], ZIPS[1]]),
    ):
        for path in (
            f"/api/invoices/{invoice}/pdf",
            f"/api/invoices/{invoice}/print-preview",
        ):
            before = " ".join(" ".join(_sheets(plain.get(path))).split())
            for part in parts:
                assert part in before, (path, part)
            r = hidden.get(path)
            assert r.status_code == 200, r.text[:300]
            after = " ".join(_sheets(r)[1].split())
            assert not _said(r), (path, _said(r))
            # the number once under the heading, and nothing else there
            block = re.search(r"Bill To\s(.*?)Amount Due", after)
            assert block, after[-1500:]
            assert block.group(1).strip() == donor_privacy.number(donor), block.group(0)
    # the JSON the page agrees with
    data = _ok(hidden.get(f"/api/invoices/{first}"))
    assert data["bill_address1"] == data["bill_city"] == data["bill_zip"] == ""


def test_a_read_only_user_with_the_box_is_shown_the_same_pages(
    client, church, monkeypatch
):
    _page_not_pdf(monkeypatch)
    token = _token(client, "hidden", hide_donor_identity=True)
    user, _ = _signed_in(client, "reader", "readonly", hide_donor_identity=True)
    assert _ok(user.get("/api/whoami"))["hide_donor_identity"] is True
    for path, params in _donor_routes(church):
        mine, theirs = user.get(path, params=params), token.get(path, params=params)
        assert mine.status_code == theirs.status_code == 200, path
        assert mine.content == theirs.content, path
        assert not _said(mine), (path, _said(mine))


def test_without_the_box_every_pdf_is_byte_for_byte_what_it_was(
    readers, church, monkeypatch
):
    """The page each PDF is drawn from, for a token without the box and for
    the administrator: the same bytes with this module's part taken out."""
    _page_not_pdf(monkeypatch)
    _, plain = readers
    routes = _donor_routes(church)
    routes += [
        (f"/api/invoices/{church['invoices'][0]}/print-preview", {}),
        ("/api/reports/profit-loss-detail/print", YEAR),
        ("/api/reports/profit-loss-detail/csv", YEAR),
        ("/api/reports/account-transactions/csv", {"section": "income", **YEAR}),
    ]
    now = [plain.get(path, params=params) for path, params in routes]

    def never(*args, **kwargs):
        raise AssertionError("a page was read for names with the box off")

    monkeypatch.setattr(donor_privacy, "numbered", never)
    monkeypatch.setattr(donor_privacy, "prepare", never)
    monkeypatch.setattr(donor_privacy, "masker", never)
    monkeypatch.setattr(donor_privacy.Masker, "page", never)
    monkeypatch.setattr(donor_privacy.Masker, "context", never)
    monkeypatch.setattr(donor_privacy.Masker, "json", never)
    monkeypatch.setattr(donor_privacy, "refused", lambda path: False)
    for (path, params), before in zip(routes, now):
        after = plain.get(path, params=params)
        assert after.status_code == before.status_code == 200, (path, before.text)
        assert after.content == before.content, path
        assert after.headers.get("content-disposition") == before.headers.get(
            "content-disposition"
        ), path


def test_a_pdf_drawn_without_the_box_is_the_same_pdf(readers, church, monkeypatch):
    """Drawn twice, with the module's part in and out: the same page goes
    to the PDF library, so the same PDF comes back. (A drawn PDF carries the
    moment it was made, so it is the pages that are compared.)"""
    drawn = []
    real = pdf_service._draw_pdf

    def draw(page):
        drawn.append(page)
        return real(page) if WEASYPRINT_AVAILABLE else _PAGE_MARK + page.encode()

    monkeypatch.setattr(pdf_service, "_draw_pdf", draw)
    _, plain = readers
    routes = [
        ("/api/reports/profit-loss-detail/pdf", YEAR),
        (f"/api/invoices/{church['invoices'][0]}/pdf", {}),
    ]
    for path, params in routes:
        assert plain.get(path, params=params).status_code == 200, path
    with_it = list(drawn)
    drawn.clear()
    monkeypatch.setattr(donor_privacy, "context_for_page", lambda context: context)
    monkeypatch.setattr(donor_privacy, "shown", lambda value: value)
    monkeypatch.setattr(donor_privacy, "page_for_pdf", lambda page: page)
    for path, params in routes:
        r = plain.get(path, params=params)
        assert r.status_code == 200 and r.content.startswith(b"%PDF-"), path
    assert len(with_it) == len(routes) and drawn == with_it


# ---- the stand-in a page reads a record through -----------------------------


def test_a_record_is_read_and_never_changed(client, church, db_session):
    """The invoice a page is drawn from is the row in the books: the page
    reads it through a stand-in, and the row keeps its name and address."""
    from app.models.invoices import Invoice

    donor_privacy.begin(True)
    try:
        invoice = db_session.get(Invoice, church["invoices"][0])
        long = church["donors"]["long"]
        given = donor_privacy.context_for_page(
            {"inv": invoice, "bill_to_name": LONG, "bill_to_country": COUNTRY}
        )
        page = given["inv"]
        assert given["bill_to_name"] == donor_privacy.number(long)
        assert given["bill_to_country"] == ""
        assert page.bill_address1 == page.bill_city == page.bill_zip == ""
        assert page.contact_name == ""
        assert page.customer.name == donor_privacy.number(long)
        assert page.customer.email == page.customer.bill_country == ""
        assert page.id == invoice.id and page.total == invoice.total
        assert (
            page.notes == f"With thanks to {donor_privacy.number(long)} for the roof."
        )
        assert [line.description for line in page.lines] == ["Roof pledge"]
        with pytest.raises(AttributeError):
            page.notes = "changed"
        # the books are as they were
        assert invoice.bill_address1 == STREETS[0] and invoice.bill_city == CITIES[0]
        assert invoice.customer.name == LONG
        assert not db_session.dirty
    finally:
        donor_privacy.begin(False)
    context = {"inv": object(), "bill_to_name": LONG}
    assert donor_privacy.context_for_page(context) is context
    assert donor_privacy.shown(context) is context
