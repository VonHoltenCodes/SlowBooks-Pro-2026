"""SlowBooks Pro can be installed as an app, and keeps nothing of the books.

A browser offers "Install app" (Chrome, Edge, Android) or Add to Home Screen
(Safari on iPhone and iPad) when the page names a web app manifest with its
icons and a service worker is in charge of the site. The manifest and the
icons are static files; the worker answers at /sw.js, the one new route that
needs no sign-in, because a browser fetches it before anyone signs in and a
worker only covers the folder it is served from.

The worker is network-only. These tests hold it to that: it never stores an
API answer, and /api still answers 401 without a sign-in.
"""

import json
import re
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
STATIC = ROOT / "app" / "static"
INDEX = (ROOT / "index.html").read_text(encoding="utf-8")


def _manifest():
    return json.loads((STATIC / "manifest.webmanifest").read_text(encoding="utf-8"))


def _head():
    return INDEX[INDEX.index("<head>") : INDEX.index("</head>")]


# ---------------------------------------------------------------------------
# The manifest: what Chrome checks before it offers to install
# ---------------------------------------------------------------------------


def test_manifest_meets_the_install_criteria():
    m = _manifest()
    assert m["name"] == "SlowBooks Pro"
    assert m["short_name"] == "SlowBooks"
    assert m["start_url"] == "/"
    assert m["scope"] == "/"
    assert m["display"] == "standalone"
    sizes = {(i["sizes"], i.get("purpose", "any")) for i in m["icons"]}
    assert ("192x192", "any") in sizes
    assert ("512x512", "any") in sizes
    assert ("512x512", "maskable") in sizes


def test_manifest_colours_are_the_sidebars_navy():
    css = (STATIC / "css" / "style.css").read_text(encoding="utf-8")
    navy = re.search(r"--qb-navy:\s*(#[0-9a-fA-F]{6})", css).group(1)
    assert _manifest()["theme_color"].lower() == navy.lower()
    assert f'name="theme-color" content="{navy}"' in _head()


def test_every_icon_exists_at_its_stated_size_and_is_opaque():
    for icon in _manifest()["icons"]:
        assert icon["src"].startswith("/static/img/")
        im = Image.open(ROOT / "app" / icon["src"].lstrip("/"))
        assert f"{im.width}x{im.height}" == icon["sizes"], icon["src"]
        if icon.get("purpose") == "maskable":
            assert im.getpixel((0, 0))[3] == 255, "a maskable icon is full-bleed"
            assert im.getpixel((im.width - 1, im.height - 1))[3] == 255


def test_maskable_icon_keeps_its_turtle_inside_the_safe_zone():
    """The platform may crop a maskable icon to a circle of 80% of its width;
    everything that is not the plain background must sit inside it."""
    im = Image.open(STATIC / "img" / "pwa-icon-512-maskable.png").convert("RGB")
    bg = im.getpixel((0, 0))
    radius = im.width * 0.4
    centre = im.width / 2
    for x in range(0, im.width, 2):
        for y in range(0, im.height, 2):
            if im.getpixel((x, y)) != bg:
                assert (x - centre) ** 2 + (y - centre) ** 2 <= radius**2, (x, y)


def test_apple_touch_icon_is_180_and_has_no_transparency():
    im = Image.open(STATIC / "img" / "apple-touch-icon.png")
    assert im.size == (180, 180)
    assert im.mode in ("RGB", "RGBA")
    if im.mode == "RGBA":
        assert im.getchannel("A").getextrema() == (255, 255)


def test_index_html_names_the_manifest_the_icon_and_the_ios_tags():
    head = _head()
    assert '<link rel="manifest" href="/static/manifest.webmanifest">' in head
    assert 'rel="apple-touch-icon"' in head
    assert "/static/img/apple-touch-icon.png" in head
    assert 'name="apple-mobile-web-app-capable" content="yes"' in head
    assert 'name="mobile-web-app-capable" content="yes"' in head
    assert 'name="apple-mobile-web-app-title" content="SlowBooks"' in head
    assert '<script src="/static/js/pwa.js" defer></script>' in head


# ---------------------------------------------------------------------------
# The worker: network-only, nothing of the books
# ---------------------------------------------------------------------------


def _worker():
    return (STATIC / "sw.js").read_text(encoding="utf-8")


def test_worker_has_a_fetch_handler_which_chrome_requires():
    assert "addEventListener('fetch'" in _worker()


def test_worker_never_stores_an_api_answer_or_any_page():
    sw = _worker()
    code = re.sub(r"/\*.*?\*/", "", sw, flags=re.S)
    code = re.sub(r"//[^\n]*", "", code)
    assert "/api" not in code
    assert ".put(" not in code
    assert code.count("addAll") == 1  # the two files of the shell, once
    assert "OFFLINE, ICON" in code


def test_worker_answers_only_a_page_load_and_its_own_icon():
    code = re.sub(r"/\*.*?\*/", "", _worker(), flags=re.S)
    assert "req.mode === 'navigate'" in code
    assert code.count("respondWith") == 2
    assert code.count("fetch(req).catch") == 2  # network first, both times
    # the shell is the offline page and one icon, both public static files
    assert "const SHELL = [OFFLINE, ICON];" in code
    assert "OFFLINE = '/static/offline.html'" in code
    assert "ICON = '/static/img/pwa-icon-192.png'" in code


def test_registration_waits_for_a_secure_context():
    js = (STATIC / "js" / "pwa.js").read_text(encoding="utf-8")
    assert "window.isSecureContext" in js
    assert "navigator.serviceWorker.register('/sw.js', { scope: '/' })" in js
    assert "'serviceWorker' in navigator" in js


def test_offline_page_has_no_script_and_needs_no_books():
    page = (STATIC / "offline.html").read_text(encoding="utf-8")
    assert "<script" not in page
    assert "/api" not in page
    assert 'href="/"' in page  # Try again
    assert "/static/img/pwa-icon-192.png" in page


# ---------------------------------------------------------------------------
# The routes: /sw.js is public, everything else stays behind the sign-in
# ---------------------------------------------------------------------------


def test_sw_js_answers_without_a_sign_in(unauthed_client):
    r = unauthed_client.get("/sw.js", follow_redirects=False)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/javascript")
    assert r.headers["service-worker-allowed"] == "/"
    assert r.headers["cache-control"] == "no-cache"
    assert r.text == _worker()


def test_sw_js_is_the_only_new_route_without_a_sign_in():
    from app.main import _AUTH_EXEMPT_EXACT

    assert "/sw.js" in _AUTH_EXEMPT_EXACT
    assert "/static/manifest.webmanifest" not in _AUTH_EXEMPT_EXACT  # /static/ is open
    assert not [p for p in _AUTH_EXEMPT_EXACT if "sw" in p and p != "/sw.js"]


def test_sw_js_is_not_in_the_api_spec(unauthed_client):
    spec = unauthed_client.get("/openapi.json")
    assert spec.status_code == 200
    assert "/sw.js" not in spec.json()["paths"]


def test_manifest_icons_and_offline_page_are_served(unauthed_client):
    r = unauthed_client.get("/static/manifest.webmanifest")
    assert r.status_code == 200
    assert (
        "manifest+json" in r.headers["content-type"]
        or "json" in r.headers["content-type"]
    )
    for icon in _manifest()["icons"]:
        got = unauthed_client.get(icon["src"])
        assert got.status_code == 200, icon["src"]
        assert got.headers["content-type"] == "image/png"
    assert unauthed_client.get("/static/offline.html").status_code == 200
    assert unauthed_client.get("/static/img/apple-touch-icon.png").status_code == 200


def test_the_page_carries_the_manifest_link(unauthed_client):
    r = unauthed_client.get("/")
    assert r.status_code == 200
    assert "/static/manifest.webmanifest" in r.text


def test_the_api_is_still_closed_without_a_sign_in(unauthed_client):
    for path in (
        "/api/accounts",
        "/api/customers",
        "/api/invoices",
        "/api/dashboard/stats",
        "/api/settings",
    ):
        assert unauthed_client.get(path).status_code == 401, path


def test_the_content_security_policy_allows_the_worker_and_the_manifest():
    """worker-src and manifest-src fall back to default-src 'self'."""
    from app.main import _build_csp

    for desktop in (False, True):
        csp = _build_csp(desktop)
        assert "default-src 'self'" in csp
        assert "worker-src" not in csp
        assert "manifest-src" not in csp
