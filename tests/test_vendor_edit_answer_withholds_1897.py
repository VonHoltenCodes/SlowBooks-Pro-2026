"""A vendor edit answers as the vendor is read (#1897).

A token limited to a pack that withholds the vendor's tax ID reads vendors
without it, and a vendor it adds answers without it. The answer of a
vendor edit carried it all the same. No shipped pack that withholds the
tax ID holds the edit, so the pack here is the test's own.
"""

from dataclasses import replace

from fastapi.testclient import TestClient

from app.main import app
from app.services import api_packs

TAX_ID = "00-0000001"


def _vendor(client):
    r = client.post("/api/vendors", json={"name": "Juniper Supply", "tax_id": TAX_ID})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _pack_token(client, monkeypatch, withholds):
    editing = replace(
        api_packs.RECEIPT_CAPTURE,
        key="test-vendor-editing",
        title="Test vendor editing",
        groups=(
            api_packs.Group(
                title="Vendors",
                about="Read a vendor and change it.",
                operations=(
                    ("GET", "/api/vendors/{vendor_id}"),
                    ("PUT", "/api/vendors/{vendor_id}"),
                ),
            ),
        ),
        withholds=withholds,
    )
    monkeypatch.setattr(api_packs, "PACKS", api_packs.PACKS + (editing,))
    made = client.post("/api/tokens", json={"label": "editor", "pack": editing.key})
    assert made.status_code == 201, made.text
    api = TestClient(app)
    api.headers["Authorization"] = f"Bearer {made.json()['token']}"
    return api


def test_the_edit_s_answer_withholds_what_the_read_withholds(client, monkeypatch):
    vid = _vendor(client)
    api = _pack_token(client, monkeypatch, (api_packs.VENDOR_TAX_ID,))
    assert api.get(f"/api/vendors/{vid}").json()["tax_id"] is None
    r = api.put(f"/api/vendors/{vid}", json={"phone": "555-0100"})
    assert r.status_code == 200, r.text
    assert r.json()["phone"] == "555-0100"
    assert r.json()["tax_id"] is None and TAX_ID not in r.text
    # the number itself is untouched
    assert client.get(f"/api/vendors/{vid}").json()["tax_id"] == TAX_ID


def test_a_sign_in_and_a_pack_that_withholds_nothing_read_it_as_before(
    client, monkeypatch
):
    vid = _vendor(client)
    r = client.put(f"/api/vendors/{vid}", json={"phone": "555-0100"})
    assert r.status_code == 200 and r.json()["tax_id"] == TAX_ID
    api = _pack_token(client, monkeypatch, ())
    r = api.put(f"/api/vendors/{vid}", json={"phone": "555-0101"})
    assert r.status_code == 200 and r.json()["tax_id"] == TAX_ID
