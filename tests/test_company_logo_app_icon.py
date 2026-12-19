"""Tests for the company logo as the installed app's icon (the app_icon setting).

When the company chooses its logo as the app icon, the PWA manifest and the app
icons are drawn from the uploaded company logo instead of the stock turtle art.
When it chooses the turtle (or the logo cannot be drawn), the stock icons are
served. The picker's other choices are in tests/test_app_icon_picker.py.
"""

import io
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from app.models.settings import DEFAULT_SETTINGS
from app.services import app_icon

from tests.test_company_logo_in_app import SVG, _upload, _visitor
from tests.test_served_companies import B_PW, served as served_host  # noqa: F401


def _logo_png(w=300, h=100, color=(200, 30, 30, 255)) -> bytes:
    im = Image.new("RGBA", (w, h), color)
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def _turn(c, on):
    r = c.put("/api/settings", json={"app_icon": "company_logo" if on else "turtle"})
    assert r.status_code == 200, r.text


def _img(data) -> Image.Image:
    return Image.open(io.BytesIO(data))


@pytest.fixture(autouse=True)
def _clear_icon_cache():
    app_icon._cache.clear()
    app_icon._undrawable.clear()


def test_the_setting_is_off_by_default(client):
    assert DEFAULT_SETTINGS["app_icon"] == "turtle"
    assert DEFAULT_SETTINGS["app_icon_background"] == "white"
    assert client.get("/api/settings").json()["app_icon"] == "turtle"


def test_the_setting_takes_a_known_choice_and_nothing_else(client):
    _upload(client, _logo_png())
    for bad in ("yes", "custom:", "custom:1x", "../x", "Turtle"):
        r = client.put("/api/settings", json={"app_icon": bad})
        assert r.status_code == 422, bad
    r = client.put("/api/settings", json={"app_icon_background": "pink"})
    assert r.status_code == 422


def test_only_an_administrator_changes_it():
    from app.main import _ADMIN_WRITE_PREFIXES

    assert "/api/settings" in _ADMIN_WRITE_PREFIXES


def test_with_no_logo_a_save_stores_it_off(client):
    _turn(client, True)
    assert client.get("/api/settings").json()["app_icon"] == "turtle"


def test_removing_the_logo_turns_it_off(client):
    _upload(client, _logo_png())
    _turn(client, True)
    r = client.delete("/api/uploads/logo")
    assert r.status_code == 200
    assert client.get("/api/settings").json()["app_icon"] == "turtle"


def test_off_the_manifest_is_the_stock_one(client):
    _upload(client, _logo_png())
    r = _visitor().get("/api/auth/app-manifest")
    assert r.status_code == 200
    assert "manifest+json" in r.headers["content-type"]
    assert r.json() == app_icon.stock_manifest()
    assert "app_manifest_url" not in _visitor().get("/api/auth/status").json()


def test_on_the_manifest_names_icons_drawn_from_the_logo(client):
    _upload(client, _logo_png())
    _turn(client, True)
    m = _visitor().get("/api/auth/app-manifest").json()
    assert [i["sizes"] for i in m["icons"]] == ["192x192", "512x512", "512x512"]
    assert [i["purpose"] for i in m["icons"]] == ["any", "any", "maskable"]
    for i in m["icons"]:
        assert i["src"].startswith("/api/auth/app-icon/")
    assert m["id"] == "/"
    assert m["name"] == app_icon.stock_manifest()["name"]


def test_each_icon_is_drawn_at_its_size_opaque_on_white(client):
    _upload(client, _logo_png())
    _turn(client, True)
    for kind, (size, _, _) in app_icon.KINDS.items():
        r = _visitor().get(f"/api/auth/app-icon/{kind}")
        assert r.status_code == 200
        assert r.headers["content-type"] == "image/png"
        im = _img(r.content)
        assert im.size == (size, size)
        assert im.mode == "RGB"
        assert im.getpixel((1, 1)) == (255, 255, 255)
        assert im.getpixel((size // 2, size // 2)) == (200, 30, 30)
        assert r.content != app_icon.stock_icon(kind)


def test_the_maskable_icon_keeps_the_logo_inside_the_safe_zone():
    png = app_icon.render_icon(_logo_png(400, 400), "image/png", 512, True)
    im = _img(png)
    diff = ImageChops.difference(
        im.convert("RGB"), Image.new("RGB", im.size, (255, 255, 255))
    )
    bbox = diff.getbbox()
    assert bbox is not None
    radius = 0.4 * 512
    for x, y in [
        (bbox[0], bbox[1]),
        (bbox[2], bbox[1]),
        (bbox[0], bbox[3]),
        (bbox[2], bbox[3]),
    ]:
        assert ((x - 256) ** 2 + (y - 256) ** 2) ** 0.5 <= radius


def test_the_status_names_the_manifest_and_touch_icon_only_when_on(client):
    _upload(client, _logo_png())
    _turn(client, True)
    s = _visitor().get("/api/auth/status").json()
    assert s["app_manifest_url"].startswith("/api/auth/app-manifest?v=")
    assert s["app_touch_icon_url"].startswith("/api/auth/app-icon/180?v=")
    _turn(client, False)
    s = _visitor().get("/api/auth/status").json()
    assert "app_manifest_url" not in s
    assert "app_touch_icon_url" not in s


def test_an_svg_logo_keeps_the_turtle(client):
    _upload(client, SVG, "image/svg+xml")
    _turn(client, True)
    assert _visitor().get("/api/auth/app-manifest").json() == app_icon.stock_manifest()
    r = _visitor().get("/api/auth/app-icon/192")
    assert r.content == app_icon.stock_icon("192")
    assert "app_manifest_url" not in _visitor().get("/api/auth/status").json()


def test_a_logo_that_cannot_be_drawn_falls_back_to_the_turtle(monkeypatch, client):
    _upload(client, _logo_png())
    _turn(client, True)
    app_icon._cache.clear()
    monkeypatch.setattr(app_icon, "render_icon", lambda *a, **k: None)
    r = _visitor().get("/api/auth/app-icon/512")
    assert r.status_code == 200
    assert r.content == app_icon.stock_icon("512")


def test_off_every_icon_is_the_turtle(client):
    for kind in app_icon.KINDS:
        r = _visitor().get(f"/api/auth/app-icon/{kind}")
        assert r.status_code == 200
        assert r.content == app_icon.stock_icon(kind)


def test_an_unknown_icon_kind_is_404():
    assert _visitor().get("/api/auth/app-icon/999").status_code == 404


def test_the_answers_carry_no_referrer_and_no_cache(client):
    _upload(client, _logo_png())
    _turn(client, True)
    r = _visitor().get("/api/auth/app-manifest")
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cache-control"] == "no-cache"
    r = _visitor().get("/api/auth/app-icon/192")
    assert r.headers["referrer-policy"] == "no-referrer"
    assert r.headers["cache-control"] == "no-cache"
    assert "sandbox" in r.headers["content-security-policy"]


def test_the_page_swaps_only_the_two_addresses_the_status_gives():
    root = Path(__file__).resolve().parents[1]
    pwa_js = (root / "app" / "static" / "js" / "pwa.js").read_text(encoding="utf-8")
    assert "window.SlowBooksAppIcon" in pwa_js
    assert "/static/manifest.webmanifest" in pwa_js
    assert "/static/img/apple-touch-icon.png" in pwa_js
    assert r"^\/api\/auth\/app-manifest" in pwa_js
    app_js = (root / "app" / "static" / "js" / "app.js").read_text(encoding="utf-8")
    auth_js = (root / "app" / "static" / "js" / "auth.js").read_text(encoding="utf-8")
    assert "SlowBooksAppIcon(" in app_js
    assert "SlowBooksAppIcon(" in auth_js
    settings_js = (root / "app" / "static" / "js" / "settings.js").read_text(
        encoding="utf-8"
    )
    assert 'name="app_icon"' in settings_js
    assert 'name="app_icon_background"' in settings_js
    assert "Upload your icon" in settings_js
    assert "company_logo_app_icon" not in settings_js


def test_index_html_keeps_the_stock_manifest_and_touch_icon():
    root = Path(__file__).resolve().parents[1]
    index = (root / "index.html").read_text(encoding="utf-8")
    assert 'href="/static/manifest.webmanifest"' in index
    assert 'href="/static/img/apple-touch-icon.png"' in index


def test_a_file_naming_another_company_reads_as_not_opted_in(client):
    """?file= never picks a company the request did not select: the stock
    manifest and the turtle, the same as a company that has not opted in."""
    _upload(client, _logo_png())
    _turn(client, True)
    v = _visitor()
    stock = app_icon.stock_manifest()
    for q in ("?file=other.sqlite", "?file=", "?file=..%2Fx"):
        r = v.get("/api/auth/app-manifest" + q)
        assert r.status_code == 200
        assert r.json() == stock
        icon = v.get("/api/auth/app-icon/192" + q)
        assert icon.status_code == 200
        assert icon.content == app_icon.stock_icon("192")


def test_refused_and_not_opted_in_answer_alike(client):
    """A refused ?file= and a company that has not opted in give the same body
    and headers."""
    _upload(client, _logo_png())
    v = _visitor()
    off = v.get("/api/auth/app-icon/512")
    _turn(client, True)
    refused = v.get("/api/auth/app-icon/512?file=other.sqlite")
    assert off.content == refused.content
    for h in (
        "content-type",
        "cache-control",
        "referrer-policy",
        "content-security-policy",
    ):
        assert off.headers.get(h) == refused.headers.get(h)


def test_a_logo_that_cannot_be_drawn_is_decoded_once(monkeypatch):
    calls = []

    def fake(*a, **k):
        calls.append(1)
        return None

    monkeypatch.setattr(app_icon, "render_icon", fake)
    for kind in ("192", "512", "512-maskable", "180", "192"):
        assert app_icon.icon_png(
            "co", 7, b"x", "image/png", kind
        ) == app_icon.stock_icon(kind)
    assert len(calls) == 1


def test_draws_run_one_at_a_time(monkeypatch):
    import threading
    import time

    state = {"now": 0, "most": 0}
    lock = threading.Lock()
    real = app_icon.render_icon

    def slow(*a, **k):
        with lock:
            state["now"] += 1
            state["most"] = max(state["most"], state["now"])
        time.sleep(0.05)
        with lock:
            state["now"] -= 1
        return real(*a, **k)

    monkeypatch.setattr(app_icon, "render_icon", slow)
    logo = _logo_png()
    threads = [
        threading.Thread(
            target=app_icon.icon_png, args=("co", i, logo, "image/png", "192")
        )
        for i in range(6)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert state["most"] == 1


def test_a_single_company_server_needs_no_cookie_for_the_logo_icons(client):
    """A browser fetches the manifest and its icons with no cookie; on the
    usual server of one company that is enough."""
    _upload(client, _logo_png())
    _turn(client, True)
    visitor = _visitor()
    manifest = visitor.get("/api/auth/app-manifest").json()
    assert manifest != app_icon.stock_manifest()
    for icon in manifest["icons"]:
        r = visitor.get(icon["src"])
        assert r.status_code == 200 and "set-cookie" not in r.headers
        assert r.content != app_icon.stock_icon("192")


def test_the_manifest_link_asks_for_the_session_cookie():
    """The manifest link, in the page and where pwa.js swaps it, is fetched
    with credentials (same origin), so a server of several companies answers
    for the company the browser signed in to."""
    root = Path(__file__).resolve().parents[1]
    index = (root / "index.html").read_text(encoding="utf-8")
    assert (
        '<link rel="manifest" href="/static/manifest.webmanifest" '
        'crossorigin="use-credentials">'
    ) in index
    pwa = (root / "app/static/js/pwa.js").read_text(encoding="utf-8")
    assert "setAttribute('crossorigin', 'use-credentials')" in pwa
    swap = "setHref(" + chr(34) + "link[rel='manifest']" + chr(34)
    assert pwa.index("'crossorigin'") < pwa.index(swap)


@pytest.fixture
def host(served_host):  # noqa: F811
    """The Server Edition host with two companies (tests/test_served_companies.py)."""
    return served_host


def _give_app_icon(folder, filename, color):
    from sqlalchemy.orm import sessionmaker

    import app.database as db_module
    from app.services import file_store
    from app.services.settings_service import set_setting

    engine = db_module.create_engine("sqlite:///" + (folder / filename).as_posix())
    with sessionmaker(bind=engine)() as db:
        file_store.replace_logo(db, _logo_png(color=color), "image/png")
        set_setting(db, "app_icon", "company_logo")
        db.commit()
    engine.dispose()


def test_several_companies_follow_the_session_company_and_not_a_named_one(host):
    """With a sign-in the manifest is the company the session chose; with no
    sign-in it is the company the server was started for, whatever the request
    carries by cookie or header; a ?file= for any other company is the turtle."""
    folder = host / "companies"
    _give_app_icon(folder, "alpha.db", (200, 30, 30, 255))
    _give_app_icon(folder, "bravo.db", (30, 30, 200, 255))
    stock = app_icon.stock_manifest()
    signed = _visitor()
    assert (
        signed.post("/api/auth/company", json={"file": "bravo.db"}).status_code == 200
    )
    r = signed.post("/api/auth/login", json={"username": "lee", "password": B_PW})
    assert r.status_code == 200, r.text
    status = signed.get("/api/auth/status").json()
    url = status["app_manifest_url"]
    assert "file=bravo.db" in url
    assert signed.get(url).json() != stock
    icon = signed.get(signed.get(url).json()["icons"][0]["src"])
    assert Image.open(io.BytesIO(icon.content)).getpixel((96, 96))[2] == 200
    # no cookie: the started company's, and a named other company is refused
    anon = _visitor()
    started = anon.get("/api/auth/app-manifest").json()
    assert started != stock and "file=" not in started["icons"][0]["src"]
    assert anon.get(url).json() == stock
    # a visitor that only chose bravo.db by cookie, with no sign-in, gets the
    # started company's manifest, not bravo's
    chosen = _visitor()
    assert (
        chosen.post("/api/auth/company", json={"file": "bravo.db"}).status_code == 200
    )
    assert (
        chosen.get("/api/auth/app-manifest").json()
        == anon.get("/api/auth/app-manifest").json()
    )
    # before a sign-in the started company (alpha.db) may be named; no other
    assert anon.get("/api/auth/app-icon/192?file=alpha.db").content != (
        app_icon.stock_icon("192")
    )
    assert anon.get("/api/auth/app-icon/192?file=bravo.db").content == (
        app_icon.stock_icon("192")
    )
    # a session that chose bravo.db is not given alpha.db's by naming it
    assert signed.get("/api/auth/app-icon/192?file=alpha.db").content == (
        app_icon.stock_icon("192")
    )


def test_the_sign_in_screens_manifest_names_the_started_company_and_is_served(host):
    """The addresses the sign-in screen gets (before any session) carry the
    started company's file name and draw its logo, not the turtle."""
    folder = host / "companies"
    _give_app_icon(folder, "alpha.db", (200, 30, 30, 255))
    status = _visitor().get("/api/auth/status").json()
    url = status["app_manifest_url"]
    assert "file=alpha.db" in url
    anon = _visitor()
    manifest = anon.get(url).json()
    assert manifest != app_icon.stock_manifest()
    assert anon.get(manifest["icons"][0]["src"]).content != app_icon.stock_icon("192")
