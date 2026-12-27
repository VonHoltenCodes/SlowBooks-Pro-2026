"""#1523: Safari's Add to Dock reads the manifest named in the page's HTML.

The company's chosen icon has to be named on the page as the server sends it,
not only after the sign-in status swaps the link, or Safari's Add to Dock on a
Mac builds an app with the stock turtle. The App icon hint cannot promise Add
to Dock when it does not carry the chosen icon.
"""

import re
from pathlib import Path

from app.services import app_icon

from tests.test_company_logo_in_app import _upload, _visitor
from tests.test_company_logo_app_icon import _logo_png
from tests.test_served_companies import B_PW, served as served_host  # noqa: F401


def _link(html, rel):
    m = re.search(r'<link[^>]*rel="' + re.escape(rel) + r'"[^>]*>', html)
    assert m, rel
    href = re.search(r'href="([^"]+)"', m.group(0))
    assert href, m.group(0)
    return href.group(1)


def test_the_page_names_the_chosen_manifest_and_touch_icon(client):
    _upload(client, _logo_png())
    r = client.put("/api/settings", json={"app_icon": "company_logo"})
    assert r.status_code == 200, r.text
    for page in (client, _visitor()):
        html = page.get("/").text
        manifest = _link(html, "manifest")
        touch = _link(html, "apple-touch-icon")
        assert manifest.startswith("/api/auth/app-manifest?v="), manifest
        assert touch.startswith("/api/auth/app-icon/180?v="), touch
        assert 'crossorigin="use-credentials"' in html
        fetched = page.get(manifest).json()
        assert fetched != app_icon.stock_manifest()
        assert page.get(touch).content != app_icon.stock_icon("180")


def test_the_hint_does_not_name_add_to_dock():
    root = Path(__file__).resolve().parents[1]
    settings = (root / "app" / "static" / "js" / "settings.js").read_text(
        encoding="utf-8"
    )
    hint = next(line for line in settings.splitlines() if "id: 'app-icon-help'" in line)
    assert "Add to Dock" not in hint


def test_the_signed_in_companys_page_names_its_own_manifest(served_host):  # noqa: F811
    from tests.test_company_logo_app_icon import _give_app_icon

    folder = served_host / "companies"
    _give_app_icon(folder, "alpha.db", (200, 30, 30, 255))
    _give_app_icon(folder, "bravo.db", (30, 30, 200, 255))
    signed = _visitor()
    assert (
        signed.post("/api/auth/company", json={"file": "bravo.db"}).status_code == 200
    )
    r = signed.post("/api/auth/login", json={"username": "lee", "password": B_PW})
    assert r.status_code == 200, r.text
    html = signed.get("/").text
    manifest = _link(html, "manifest")
    assert "file=bravo.db" in manifest
    assert "file=alpha.db" not in manifest
