"""Past Customers sorts by its column headings (#1958).

A heading pressed sorts by its column, and pressed again turns it round. The
server does the sorting for the view, the CSV and the labels alike, so the
three always come in one order: counts and money as numbers, dates by the
day, text without regard to capitals, a blank last whichever way, and a tie
in the list's own order. An order it does not know is the list's own.

What a press does on the page is in tests/js/past_customers_sort_1958.test.cjs.
"""

import csv
import io
import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from app.models.contacts import Customer
from app.models.invoices import Invoice, InvoiceStatus
from app.models.jobs import Job
from app.routes import customers_past
from app.services import pdf_service

ROOT = Path(__file__).resolve().parents[1]

A, B, C, E, F = "Acme Signs", "Belle Bakery", "crane co", "Élan Studio", "Fable Farm"

# each column ascending, then descending. Élan has a job with no date and
# nothing else, so it is the blank of most columns; its lifetime sales are
# zero, which is a figure and not a blank.
ORDERS = {
    "name": ([A, B, C, E, F], [F, E, C, B, A]),
    "company": ([A, F, C, B, E], [B, C, F, A, E]),
    "phone": ([A, F, B, C, E], [B, F, A, C, E]),
    "service_address": ([A, C, F, B, E], [B, F, C, A, E]),
    "first_job": ([A, B, C, F, E], [F, C, B, A, E]),
    "last_job": ([B, C, F, A, E], [A, F, C, B, E]),
    # Belle and Élan have one each: Belle first both ways
    "job_count": ([B, E, A, F, C], [C, F, A, B, E]),
    "lifetime_sales": ([E, A, C, F, B], [B, F, C, A, E]),
    "last_job_name": ([A, F, E, B, C], [E, F, A, B, C]),
}
CASES = [
    (column, direction, names)
    for column, both in ORDERS.items()
    for direction, names in zip(("asc", "desc"), both)
]


@pytest.fixture
def past(db_session):
    """Five customers whose order differs from column to column."""

    def add(name, company="", phone="", street="", invoices=(), jobs=()):
        cust = Customer(
            name=name,
            company=company,
            phone=phone,
            bill_address1=street,
            is_active=True,
        )
        db_session.add(cust)
        db_session.flush()
        for n, (when, amount) in enumerate(invoices):
            db_session.add(
                Invoice(
                    invoice_number=f"P{cust.id}-{n}",
                    customer_id=cust.id,
                    date=when,
                    status=InvoiceStatus.PAID,
                    subtotal=Decimal(amount),
                    total=Decimal(amount),
                )
            )
        for job_name, end in jobs:
            db_session.add(Job(customer_id=cust.id, name=job_name, end_date=end))
        return cust

    # added out of order, so no answer is right by the order of entry
    add(E, jobs=[("Sign", None)])
    add(
        F,
        "Fable",
        "555-1500",
        "7 Quay Rd",
        [(date(2023, 5, 1), "300")],
        [
            ("Mural", date(2023, 6, 30)),
            ("Gate", date(2023, 6, 1)),
            ("Barn", date(2023, 5, 15)),
        ],
    )
    # ten invoices of $20: 10 is more than 2, and 200 less than 1000
    start = date(2022, 1, 1)
    add(
        C,
        "Mill Co",
        "",
        "5 Pine Ave",
        [(start + timedelta(days=n), "20") for n in range(10)],
    )
    add(
        A,
        "acme LLC",
        "555-1000",
        "12 Oak St",
        [(date(2019, 7, 20), "50"), (date(2024, 9, 1), "45.50")],
        [("awning", date(2020, 1, 1)), ("Old sign", date(2019, 12, 1))],
    )
    add(B, "Zeta Foods", "555-2000", "88 Harbor Rd", [(date(2021, 3, 15), "1000")])
    db_session.commit()


@pytest.fixture
def html_pdf(monkeypatch):
    monkeypatch.setattr(pdf_service, "render_pdf", lambda html, **kw: html.encode())


def _view(client, **params):
    r = client.get("/api/customers/past", params=params)
    assert r.status_code == 200, r.text
    return [row["name"] for row in r.json()["rows"]]


def _csv(client, **params):
    r = client.get("/api/customers/past.csv", params=params)
    assert r.status_code == 200, r.text
    return [row["Name"] for row in csv.DictReader(io.StringIO(r.text.lstrip("\ufeff")))]


def _labels(client, **params):
    r = client.get("/api/customers/past/labels.pdf", params=params)
    assert r.status_code == 200, r.text
    html = r.content.decode()
    shown = [name for name in ORDERS["name"][0] if name in html]
    return sorted(shown, key=html.index)


@pytest.mark.parametrize("column, direction, names", CASES)
def test_the_view_the_csv_and_the_labels_come_in_the_order_chosen(
    client, past, html_pdf, column, direction, names
):
    chosen = {"sort": column, "direction": direction}
    assert _view(client, **chosen) == names
    assert _csv(client, **chosen) == names
    assert _labels(client, **chosen) == names


@pytest.mark.parametrize(
    "params",
    [
        {"sort": ""},
        {"sort": "shoe_size", "direction": "desc"},
        # in the row, but not a heading
        {"sort": "_last_job_date", "direction": "desc"},
        {"sort": "do_not_contact"},
        {"sort": "name; DROP TABLE customers"},
        {"direction": "desc"},
    ],
)
def test_an_order_it_does_not_know_is_the_lists_own(client, past, html_pdf, params):
    default = _view(client)
    assert sorted(default) == sorted(ORDERS["name"][0])
    assert _view(client, **params) == default
    assert _csv(client, **params) == _csv(client) == default
    assert _labels(client, **params) == _labels(client) == default


@pytest.mark.parametrize("direction", [None, "", "sideways", "DESC"])
def test_any_direction_but_desc_is_ascending(client, past, direction):
    params = {"sort": "lifetime_sales"}
    if direction is not None:
        params["direction"] = direction
    assert _view(client, **params) == ORDERS["lifetime_sales"][0]


def test_the_order_holds_with_the_filters_and_do_not_contact(
    client, db_session, past, html_pdf
):
    db_session.query(Customer).filter_by(name=F).one().notes = "Do not mail"
    db_session.commit()
    params = {"sort": "lifetime_sales", "direction": "desc", "min_sales": "90"}
    assert _view(client, **params) == [B, F, C, A]
    # left out of both exports unless asked, the rest in the view's order
    assert _csv(client, **params) == _labels(client, **params) == [B, C, A]
    params["include_do_not_contact"] = "1"
    assert _csv(client, **params) == _labels(client, **params) == [B, F, C, A]


def test_customers_of_one_name_keep_one_order(client, db_session, past):
    ids = []
    for _ in range(3):
        twin = Customer(name="Twin Oaks", is_active=True)
        db_session.add(twin)
        db_session.flush()
        db_session.add(Job(customer_id=twin.id, name="Deck"))
        ids.append(twin.id)
    db_session.commit()
    for params in ({}, {"sort": "name"}, {"sort": "name", "direction": "desc"}):
        rows = client.get("/api/customers/past", params=params).json()["rows"]
        twins = [r["customer_id"] for r in rows if r["name"] == "Twin Oaks"]
        assert twins == ids, params


def test_every_heading_is_a_column_the_server_sorts():
    js = (ROOT / "app/static/js/reports.js").read_text(encoding="utf-8")
    columns = js[js.index("    _pastColumns() {") :]
    columns = columns[: columns.index("\n    },")]
    keys = re.findall(r"key: '(\w+)'", columns)
    assert keys == list(customers_past._SORT_COLUMNS) == list(ORDERS)
    assert columns.count("label:") == len(keys)


def test_a_heading_under_the_pointer_reads_in_the_dark_theme():
    """The light theme's hover is more specific than the dark heading, so
    without a rule of its own a heading turned pale under pale words."""
    css = (ROOT / "app/static/css/dark.css").read_text(encoding="utf-8")
    assert '[data-theme="dark"] thead th.sortable:hover {' in css
