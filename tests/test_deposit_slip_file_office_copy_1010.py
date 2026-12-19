"""The pre-printed deposit slip's layout as a file, and an office copy (#1010).

Settings -> Check Printing -> Deposit slips (#798) lines the figures up on a
bank's pre-printed slip. Two additions:

- **Save layout to a file** answers the layout, the office copy and the
  nudges (the form's, saved or not) as a small JSON file; **Load a layout
  file** reads one back and answers the values for the form, checked by the
  very rules Save Settings applies. A loaded file is untrusted: it is read
  under a size cap, a key the format does not have is refused, and each
  refusal says why. Nothing is stored until Save Settings.
- **Print an office copy** (off by default) prints every figure a second
  time on the same sheet, moved by the copy's own offset, for a slip whose
  office copy sits beside or below it.

Every test here reads the rendered HTML (render_pdf replaced), so nothing new
renders with WeasyPrint and nothing skips on Windows.
"""

import json
import re

import pytest

from app.services import pdf_service
from app.services.settings_service import (
    DEPOSIT_SLIP_DEFAULTS,
    DEPOSIT_SLIP_FILE_FORMAT,
    DEPOSIT_SLIP_FILE_MAX_BYTES,
)

_FIELD = re.compile(
    r'<div class="slip-field slip-(\w+)( slip-amount)?" data-field="\w+" '
    r'style="left: ([-\d.]+)in; top: ([-\d.]+)in; font-size: ([\d.]+)pt;">([^<]*)</div>'
)
_COPY = re.compile(
    r'<div class="slip-office-copy" style="left: ([-\d.]+)in; top: ([-\d.]+)in;">'
)
FILE_URL = "/api/settings/deposit-slip-layout-file"


def _figures(html):
    return [(f, text) for f, _a, _l, _t, _s, text in _FIELD.findall(html)]


def _pages(html):
    """Each page as (its own figures, the office copy's offset or None, the
    office copy's figures)."""
    out = []
    for page in html.split('<div class="slip-page">')[1:]:
        own, _, copy = page.partition('<div class="slip-office-copy"')
        offset = _COPY.search('<div class="slip-office-copy"' + copy) if copy else None
        out.append(
            (
                _figures(own),
                (float(offset.group(1)), float(offset.group(2))) if offset else None,
                _figures(copy),
            )
        )
    return out


@pytest.fixture
def as_html(monkeypatch):
    monkeypatch.setattr(pdf_service, "render_pdf", lambda html, **kw: html.encode())


@pytest.fixture
def acme(client):
    return client.post("/api/customers", json={"name": "Acme Diner"}).json()["id"]


def _receive(client, cid, amount, check=None, method="Check"):
    r = client.post(
        "/api/payments",
        json={
            "customer_id": cid,
            "date": "2026-09-10",
            "amount": amount,
            "method": method,
            "check_number": check,
            "allocations": [],
        },
    )
    assert r.status_code == 201, r.text


def _deposit(client, seed_accounts):
    pending = client.get("/api/deposits/pending").json()
    r = client.post(
        "/api/deposits",
        json={
            "deposit_to_account_id": seed_accounts["1000"].id,
            "date": "2026-09-12",
            "reference": "SLIP-8",
            "line_ids": [p["transaction_line_id"] for p in pending],
        },
    )
    assert r.status_code in (200, 201), r.text
    return r.json()["transaction_id"]


@pytest.fixture
def deposit(client, seed_accounts, acme):
    _receive(client, acme, "332.30", check="4420")
    _receive(client, acme, "100.00", check="4421")
    _receive(client, acme, "25.00", method="Cash")
    return _deposit(client, seed_accounts)


def _put(client, **settings):
    r = client.put("/api/settings", json=settings)
    assert r.status_code == 200, r.text


def _saved(client, key="deposit_slip_layout"):
    return client.get("/api/settings").json()[key]


def _load(client, body, name="layout.json"):
    data = body if isinstance(body, bytes) else json.dumps(body).encode()
    return client.post(FILE_URL, files={"file": (name, data, "application/json")})


def _file(**extra):
    return {"format": DEPOSIT_SLIP_FILE_FORMAT, "version": 1, "layout": {}, **extra}


# ----- the office copy ---------------------------------------------------


def test_the_office_copy_is_off_out_of_the_box(client, deposit, as_html):
    assert DEPOSIT_SLIP_DEFAULTS["office_copy"] == {"show": False, "x": 0, "y": 3.5}
    _put(client, deposit_slip_stock="preprinted")
    html = client.get(f"/api/deposits/{deposit}/pdf").text
    ((own, offset, copy),) = _pages(html)
    assert len(own) == 9 and offset is None and copy == []
    # moving an office copy that is off prints nothing more
    _put(client, deposit_slip_layout='{"office_copy":{"y":5}}')
    ((own, offset, copy),) = _pages(client.get(f"/api/deposits/{deposit}/pdf").text)
    assert offset is None and copy == []


def test_the_office_copy_prints_every_figure_again_at_its_offset(
    client, deposit, as_html
):
    _put(
        client,
        deposit_slip_stock="preprinted",
        deposit_slip_layout=json.dumps(
            {"office_copy": {"show": True, "x": -0.25, "y": 5.5}, "total": {"x": 6}}
        ),
        deposit_slip_nudge_x_in="0.1",
    )
    assert json.loads(_saved(client))["office_copy"] == {
        "show": True,
        "x": -0.25,
        "y": 5.5,
    }
    ((own, offset, copy),) = _pages(client.get(f"/api/deposits/{deposit}/pdf").text)
    assert offset == (-0.25, 5.5)
    # the same figures, at the same places within the copy (the copy as a
    # whole is moved), the nudge in both
    assert copy == own and len(own) == 9
    html = client.get(f"/api/deposits/{deposit}/pdf").text
    lefts = re.findall(
        r'slip-total slip-amount" data-field="total" style="left: ([\d.]+)in', html
    )
    assert lefts == ["3.6", "3.6"]


def test_every_page_and_a_void_deposit_carry_the_office_copy(
    client, seed_accounts, acme, as_html
):
    for n in range(3):
        _receive(client, acme, f"{10 + n}.00", check=f"60{n}")
    deposit = _deposit(client, seed_accounts)
    _put(
        client,
        deposit_slip_stock="preprinted",
        deposit_slip_layout='{"check_lines":{"count":2},"office_copy":{"show":true}}',
    )
    pages = _pages(client.get(f"/api/deposits/{deposit}/pdf").text)
    assert len(pages) == 2
    for own, offset, copy in pages:
        assert offset == (0, 3.5) and copy == own
    assert client.post(f"/api/deposits/{deposit}/void").status_code == 200
    ((own, offset, copy),) = _pages(client.get(f"/api/deposits/{deposit}/pdf").text)
    assert dict(copy) == {"date": "09/12/2026", "account": "Checking", "total": "VOID"}


def test_the_plain_paper_slip_has_no_office_copy(client, deposit, as_html):
    before = client.get(f"/api/deposits/{deposit}/pdf").text
    _put(client, deposit_slip_layout='{"office_copy":{"show":true}}')
    assert client.get(f"/api/deposits/{deposit}/pdf").text == before


def test_an_office_copy_at_its_defaults_saves_as_nothing(client):
    _put(
        client,
        deposit_slip_layout='{"office_copy":{"show":false,"x":0,"y":3.5}}',
    )
    assert _saved(client) == ""
    _put(client, deposit_slip_layout={"office_copy": {"show": "true"}})
    assert _saved(client) == '{"office_copy":{"show":true}}'


@pytest.mark.parametrize(
    "copy, says",
    [
        ({"x": 12}, "Office copy left/right offset must be a number of inches"),
        ({"y": "abc"}, "Office copy up/down offset must be a number of inches"),
        ({"y": 1.005}, "Office copy up/down offset can have up to two decimal"),
        ({"show": "maybe"}, "Office copy show must be true or false."),
        ({"z": 1}, "z is not part of the office copy (show, x, y)."),
        ("on", "Office copy: the layout must be an object."),
    ],
)
def test_an_office_copy_out_of_bounds_is_refused(client, copy, says):
    r = client.put("/api/settings", json={"deposit_slip_layout": {"office_copy": copy}})
    assert r.status_code == 422
    assert says in r.text
    assert _saved(client) == ""


def test_the_test_slip_prints_the_unsaved_office_copy(client, as_html):
    r = client.get(
        "/api/deposits/test-slip",
        params={"deposit_slip_layout": '{"office_copy":{"show":true,"x":4.25,"y":0}}'},
    )
    assert r.status_code == 200, r.text
    ((own, offset, copy),) = _pages(r.text)
    assert offset == (4.25, 0) and copy == own
    assert ("total", "1,559.56") in copy


def test_a_damaged_stored_office_copy_prints_without_it():
    from app.services.settings_service import deposit_slip_layout

    assert deposit_slip_layout('{"office_copy": {"show": "maybe"}}')["office_copy"] == {
        "show": False,
        "x": 0,
        "y": 3.5,
    }
    assert pdf_service.deposit_slip_office_copy({"deposit_slip_layout": "x"}) is None


# ----- the layout as a file ---------------------------------------------


def test_save_layout_to_a_file_writes_every_figure_and_the_nudges(client):
    _put(
        client,
        deposit_slip_layout='{"date":{"x":1.25},"office_copy":{"show":true,"y":5}}',
        deposit_slip_nudge_x_in="0.1",
        deposit_slip_nudge_y_in="-0.05",
    )
    r = client.get(FILE_URL)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("application/json")
    disposition = r.headers["content-disposition"]
    assert disposition.startswith("attachment") and "Deposit slip layout.json" in (
        disposition.replace("%20", " ")
    )
    body = r.json()
    assert list(body) == ["format", "version", "layout", "nudge_x_in", "nudge_y_in"]
    assert body["format"] == DEPOSIT_SLIP_FILE_FORMAT and body["version"] == 1
    assert body["nudge_x_in"] == 0.1 and body["nudge_y_in"] == -0.05
    assert set(body["layout"]) == set(DEPOSIT_SLIP_DEFAULTS)
    assert body["layout"]["date"] == {"x": 1.25, "y": 0.9, "size": 10, "show": True}
    assert body["layout"]["office_copy"] == {"show": True, "x": 0, "y": 5}
    # the desktop app asks for it inline and saves it itself
    r = client.get(FILE_URL, headers={"X-Slowbooks-Desktop": "1"})
    assert r.headers["content-disposition"].startswith("inline")


def test_the_file_takes_the_forms_unsaved_values_and_checks_them(client):
    r = client.get(
        FILE_URL,
        params={
            "deposit_slip_layout": '{"total":{"x":6}}',
            "deposit_slip_nudge_y_in": "0.25",
        },
    )
    assert r.status_code == 200, r.text
    assert r.json()["layout"]["total"]["x"] == 6
    assert r.json()["nudge_y_in"] == 0.25
    assert _saved(client) == ""
    r = client.get(FILE_URL, params={"deposit_slip_layout": '{"date":{"x":20}}'})
    assert r.status_code == 422 and "Date from the left" in r.json()["detail"]


def test_a_saved_file_loads_back_as_the_same_settings(client):
    _put(
        client,
        deposit_slip_layout=json.dumps(
            {
                "account": {"show": False},
                "check_lines": {"count": 6, "spacing": 0.3},
                "office_copy": {"show": True, "x": 0.5, "y": 4},
                "total": {"x": 7.5, "size": 12},
            }
        ),
        deposit_slip_nudge_x_in="-0.1",
    )
    saved = (
        _saved(client),
        _saved(client, "deposit_slip_nudge_x_in"),
        _saved(client, "deposit_slip_nudge_y_in"),
    )
    downloaded = client.get(FILE_URL).content
    _put(client, deposit_slip_layout="", deposit_slip_nudge_x_in="0")
    r = _load(client, downloaded)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "deposit_slip_layout": saved[0],
        "deposit_slip_nudge_x_in": saved[1],
        "deposit_slip_nudge_y_in": saved[2],
    }
    # loading stores nothing: the form saves it
    assert _saved(client) == "" and _saved(client, "deposit_slip_nudge_x_in") == "0"


def test_a_hand_made_file_of_what_differs_loads_with_no_nudges(client):
    r = _load(client, _file(layout={"date": {"x": 2}}))
    assert r.status_code == 200, r.text
    assert r.json() == {
        "deposit_slip_layout": '{"date":{"x":2}}',
        "deposit_slip_nudge_x_in": "0",
        "deposit_slip_nudge_y_in": "0",
    }
    # a byte-order mark, as a Windows editor saves one, is fine
    r = _load(client, b"\xef\xbb\xbf" + json.dumps(_file()).encode())
    assert r.status_code == 200, r.text


@pytest.mark.parametrize(
    "body, says",
    [
        (b"\xff\xfe\x00garbage", "it is not text"),
        (b"{not json", "it is not JSON"),
        (b'{"format": NaN}', "it is not JSON"),
        (
            b'{"format": "SlowBooks Pro deposit slip layout", "version": 1, '
            b'"layout": {}, "layout": {"date": {"x": 2}}}',
            "layout is given twice",
        ),
        ([1, 2], "it is not a deposit slip layout file"),
        ({"layout": {}}, "it is not a deposit slip layout file"),
        (_file(format="Some other program"), "it is not a deposit slip layout file"),
        (_file(bank="First Prairie"), "bank is not part of a deposit slip layout file"),
        (
            {"format": DEPOSIT_SLIP_FILE_FORMAT, "version": 1},
            "it has no layout.",
        ),
        (_file(version=2), "it is version 2 of the layout file"),
        (_file(version=True), "it is version True of the layout file"),
        (_file(layout="date"), "its layout must be an object of figures"),
        (_file(layout={"date": {"x": 20}}), "Date from the left must be a number"),
        (_file(layout={"memo": {"x": 1}}), "memo is not a field"),
        (_file(layout={"date": {"color": "red"}}), "color is not part of a field"),
        (
            _file(layout={"office_copy": {"x": 50}}),
            "Office copy left/right offset must be",
        ),
        (_file(nudge_x_in=2), "Deposit slip left/right nudge must be"),
        (_file(nudge_y_in=True), "Deposit slip up/down nudge must be"),
        (_file(nudge_y_in=[0]), "Deposit slip up/down nudge must be"),
    ],
)
def test_a_file_that_is_not_a_good_layout_is_refused_with_why(client, body, says):
    r = _load(client, body)
    assert r.status_code == 422, r.text
    detail = r.json()["detail"]
    assert detail.startswith("This file was not loaded: "), detail
    assert says in detail, detail
    assert _saved(client) == ""


def test_a_file_past_the_size_cap_is_refused_unread(client):
    padded = json.dumps(_file()) + " " * DEPOSIT_SLIP_FILE_MAX_BYTES
    r = _load(client, padded.encode())
    assert r.status_code == 422
    assert "at most 16 KB" in r.json()["detail"]


def test_the_settings_page_has_the_file_and_office_copy_controls():
    src = open("app/static/js/settings.js", encoding="utf-8").read()
    assert "DEPOSIT_SLIP_OFFICE: { show: false, x: 0, y: 3.5 }" in src
    assert "fetch('/api/settings/deposit-slip-layout-file'" in src
    assert "{ name: 'Office copy', id: 'settings-deposit-slip-office-help'" in src
    assert "{ name: 'Layout file', id: 'settings-deposit-slip-file-help'" in src
