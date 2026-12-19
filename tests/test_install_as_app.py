"""SlowBooks Pro can be installed as an app; its worker keeps nothing of the books.

A browser offers "Install app" (Chrome, Edge, Android) or Add to Home Screen
(Safari on iPhone and iPad) when the page names a web app manifest with its
icons and a service worker is in charge of the site. The manifest and the
icons are static files; the worker answers at /sw.js, the one new route that
needs no sign-in, because a browser fetches it before anyone signs in and a
worker only covers the folder it is served from.

The worker is network-only. These tests hold it to that: it never stores an
API answer, and /api still answers 401 without a sign-in. It is not
registered in the desktop app, and its cache is named by the shell it
stores, so an upgrade that changes the offline page replaces it.
"""

import hashlib
import json
import re
import shutil
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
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


def test_manifest_colors_are_the_sidebars_navy():
    css = (STATIC / "css" / "style.css").read_text(encoding="utf-8")
    navy = re.search(r"--qb-navy:\s*(#[0-9a-fA-F]{6})", css).group(1)
    assert _manifest()["theme_color"].lower() == navy.lower()


def _bar_top_stop(css_name, selector):
    css = (STATIC / "css" / css_name).read_text(encoding="utf-8")
    return re.search(
        re.escape(selector)
        + r" \{[^}]*?background: linear-gradient\(180deg, (#[0-9a-f]{6})",
        css,
    ).group(1)


def test_theme_color_is_the_top_of_the_page_in_each_theme():
    """A browser tab is not tinted the sidebar's navy above a light gray top
    bar, and the dark theme is not left navy: the bar the browser draws is
    the color at the top of the page. Only the iPhone and iPad app, whose
    top is the navy band, is navy in the light theme."""
    light = _bar_top_stop("style.css", "#topbar")
    dark = _bar_top_stop("dark.css", '[data-theme="dark"] #topbar')
    assert (light, dark) == ("#e8edf2", "#2a2e38")
    assert f'name="theme-color" content="{light}"' in _head()
    js = (STATIC / "js" / "pwa.js").read_text(encoding="utf-8")
    assert f"var DARK_TOP = '{dark}';" in js
    assert f"var LIGHT_TOP = ios ? '{_manifest()['theme_color']}' : '{light}';" in js
    # kept in step with the theme in a tab too, not only in an installed app
    code = re.sub(r"/\*.*?\*/", "", js, flags=re.S)
    assert code.index("syncThemeColor();") < code.index("if (!ios) return;")
    assert code.index("new MutationObserver(syncThemeColor)") < code.index(
        "if (!ios) return;"
    )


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
    assert (
        '<link rel="manifest" href="/static/manifest.webmanifest" '
        'crossorigin="use-credentials">'
    ) in head
    assert 'rel="apple-touch-icon"' in head
    assert "/static/img/apple-touch-icon.png" in head
    assert 'name="apple-mobile-web-app-capable" content="yes"' in head
    assert 'name="mobile-web-app-capable" content="yes"' in head
    assert 'name="apple-mobile-web-app-title" content="SlowBooks"' in head
    assert '<link rel="stylesheet" href="/static/css/pwa.css">' in head


def test_ios_draws_the_installed_app_edge_to_edge_under_a_translucent_bar():
    """iOS 26 blurs the top of an installed app that keeps a plain status
    bar, so the page asks for the whole screen and draws its own band."""
    head = _head()
    assert "viewport-fit=cover" in head
    assert (
        'name="apple-mobile-web-app-status-bar-style" content="black-translucent"'
        in head
    )


def test_pwa_js_loads_before_the_styles_and_is_not_deferred():
    """It marks html.pwa-standalone before the first paint, so it is a plain
    script in the head ahead of the stylesheets, after boot_check.js."""
    head = _head()
    script = '<script src="/static/js/pwa.js"></script>'
    assert script in head
    assert head.index("boot_check.js") < head.index(script)
    assert head.index(script) < head.index("/static/css/style.css")
    assert head.index("/static/css/style.css") < head.index("/static/css/pwa.css")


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


def test_standalone_is_set_from_the_device_not_from_the_page():
    js = (STATIC / "js" / "pwa.js").read_text(encoding="utf-8")
    assert "nav.standalone ||" in js
    assert "(display-mode: standalone)" in js
    assert "classList.add('pwa-standalone')" in js


def test_the_ios_mark_needs_safaris_standalone_and_an_iphone_or_ipad():
    """display-mode: standalone alone (Chrome, Edge, Android) is not iOS."""
    js = (STATIC / "js" / "pwa.js").read_text(encoding="utf-8")
    assert "ios = nav.standalone === true &&" in js
    assert "/iPhone|iPad|iPod/.test(nav.userAgent || '')" in js
    assert "(nav.maxTouchPoints || 0) > 1" in js
    assert "if (ios) root.classList.add('pwa-ios');" in js


def test_registration_waits_for_a_secure_context():
    js = (STATIC / "js" / "pwa.js").read_text(encoding="utf-8")
    assert "window.isSecureContext" in js
    assert "navigator.serviceWorker.register('/sw.js', { scope: '/' })" in js
    assert "'serviceWorker' in navigator" in js


def test_registration_is_skipped_in_the_desktop_app():
    """pywebview's page at http://127.0.0.1 is a secure context too."""
    js = (STATIC / "js" / "pwa.js").read_text(encoding="utf-8")
    shim = (STATIC / "js" / "desktop_shim.js").read_text(encoding="utf-8")
    # the same test desktop_shim.js uses for the desktop window
    assert "typeof window.pywebview !== 'undefined'" in shim
    assert "WebView2" in shim
    assert (
        "return typeof window.pywebview !== 'undefined' || /WebView2/.test(nav.userAgent || '');"
        in js
    )
    assert "window.isSecureContext && !desktopApp()" in js
    # checked again at load, when pywebview may have arrived
    assert "if (desktopApp()) return;" in js


def test_offline_page_has_no_script_and_needs_no_books():
    page = (STATIC / "offline.html").read_text(encoding="utf-8")
    assert "<script" not in page
    assert "/api" not in page
    assert 'href="/"' in page  # Try again
    assert "/static/img/pwa-icon-192.png" in page


def test_offline_page_theme_color_is_its_own_background():
    page = (STATIC / "offline.html").read_text(encoding="utf-8")
    assert "background: #f4f6f9" in page and "background: #1a1d24" in page
    assert (
        '<meta name="theme-color" media="(prefers-color-scheme: light)" content="#f4f6f9">'
        in page
    )
    assert (
        '<meta name="theme-color" media="(prefers-color-scheme: dark)" content="#1a1d24">'
        in page
    )
    assert '#003366">' not in page


def test_no_text_says_the_device_keeps_nothing_of_the_books():
    """The worker keeps nothing of the books, but the browser's own cache can
    hold what it fetched, as in any tab: no text claims the device keeps
    nothing."""
    texts = {
        "offline.html": (STATIC / "offline.html").read_text(encoding="utf-8"),
        "CHANGELOG.md": (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"),
        "features.md": (ROOT / "docs" / "features.md").read_text(encoding="utf-8"),
        "server-edition.md": (ROOT / "docs" / "server-edition.md").read_text(
            encoding="utf-8"
        ),
    }
    for name, text in texts.items():
        low = " ".join(text.lower().split())
        for claim in (
            "nothing of the books is kept on the device",
            "keeps none of the books on the device",
            "nothing from your books is stored on this device",
        ):
            assert claim not in low, (name, claim)
    for name in ("CHANGELOG.md", "features.md", "server-edition.md"):
        assert "browser's own cache" in texts[name], name


# ---------------------------------------------------------------------------
# The routes: /sw.js is public, everything else stays behind the sign-in
# ---------------------------------------------------------------------------


def _shell_digest(static):
    digest = hashlib.sha256()
    for name in ("offline.html", "img/pwa-icon-192.png"):
        digest.update((static / name).read_bytes())
    return digest.hexdigest()[:16]


def test_sw_js_answers_without_a_sign_in(unauthed_client):
    r = unauthed_client.get("/sw.js", follow_redirects=False)
    assert r.status_code == 200, r.text
    assert r.headers["content-type"].startswith("text/javascript")
    assert r.headers["service-worker-allowed"] == "/"
    assert r.headers["cache-control"] == "no-cache"
    # the file as it is, but for the version: the digest of the shell
    assert "const VERSION = 'dev';" in _worker()
    stamped = f"const VERSION = '{_shell_digest(STATIC)}';"
    assert r.text == _worker().replace("const VERSION = 'dev';", stamped)
    assert "const CACHE = 'slowbooks-shell-' + VERSION;" in r.text


def test_a_changed_offline_page_changes_the_worker(
    unauthed_client, monkeypatch, tmp_path
):
    """An upgrade with a new offline page serves a different /sw.js, so a
    browser installs the new worker, which stores the new page under a new
    cache name (and its activate drops the old one)."""
    import app.main as main

    before = unauthed_client.get("/sw.js").text
    static = tmp_path / "static"
    (static / "img").mkdir(parents=True)
    for name in ("sw.js", "offline.html", "img/pwa-icon-192.png"):
        shutil.copyfile(STATIC / name, static / name)
    (static / "offline.html").write_text(
        (STATIC / "offline.html")
        .read_text(encoding="utf-8")
        .replace("Try again", "Try once more"),
        encoding="utf-8",
    )
    monkeypatch.setattr(main, "static_dir", static)
    after = unauthed_client.get("/sw.js").text
    assert before != after
    assert f"const VERSION = '{_shell_digest(static)}';" in after
    assert _shell_digest(static) != _shell_digest(STATIC)


@pytest.mark.parametrize(
    "server_mode, status", [(None, 404), ("1", 200)], ids=["desktop", "server"]
)
def test_sw_js_is_not_served_to_the_desktop_apps_window(
    unauthed_client, monkeypatch, server_mode, status
):
    """The desktop window (launcher flag, loopback, not Server Edition) gets
    a 404, so no worker registers there and an earlier one is dropped. A
    Server Edition browser on the same machine still gets the worker."""
    from app.main import app

    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    if server_mode:
        monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", server_mode)
    else:
        monkeypatch.delenv("SLOWBOOKS_SERVER_MODE", raising=False)
    local = TestClient(app, client=("127.0.0.1", 50000))
    r = local.get("/sw.js", follow_redirects=False)
    assert r.status_code == status
    if status == 404:
        assert "VERSION" not in r.text
        assert "service-worker-allowed" not in r.headers
    # a request from another machine is never the desktop window
    monkeypatch.delenv("SLOWBOOKS_SERVER_MODE", raising=False)
    assert unauthed_client.get("/sw.js").status_code == 200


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


# ---------------------------------------------------------------------------
# The installed app's look: css/pwa.css
# ---------------------------------------------------------------------------


def _pwa_css():
    css = (STATIC / "css" / "pwa.css").read_text(encoding="utf-8")
    return re.sub(r"/\*.*?\*/", "", css, flags=re.S)


def test_every_rule_but_the_notch_padding_is_for_the_iphone_and_ipad_app_only():
    css = _pwa_css()
    selectors = []
    for block in re.finditer(r"([^{}@]+)\{", css):
        if block.group(1).strip().startswith("media"):
            continue  # the rule inside it is read on its own
        selectors += [x.strip() for x in block.group(1).split(",") if x.strip()]
    outside = [x for x in selectors if not x.startswith("html.pwa-ios")]
    assert outside == ["body"], outside
    # and that one rule is the sides alone, from the notch
    body = re.search(r"(?<![\w.#-])body \{([^}]*)\}", css).group(1)
    assert re.findall(r"([\w-]+):", body) == ["padding-left", "padding-right"]
    assert "env(safe-area-inset-left" in body and "env(safe-area-inset-right" in body


def test_the_top_bar_is_sticky_opaque_and_below_the_inset():
    css = _pwa_css()
    bar = re.search(r"html\.pwa-ios #topbar \{([^}]*)\}", css).group(1)
    assert "position: sticky" in bar
    assert (
        "opacity: 1" in bar and "filter: none" in bar and "backdrop-filter: none" in bar
    )
    assert "padding-top: var(--pwa-top)" in bar
    assert "--pwa-top: calc(max(env(safe-area-inset-top, 0px), 20px) + 28px)" in css
    assert "#topbar * { filter: none" in css
    # nothing in the file makes anything less than fully opaque
    assert set(re.findall(r"(?<!-)opacity:\s*([^;]+);", css)) == {"1"}
    assert not re.search(r"rgba|transparent", css)


def test_the_band_is_the_stock_navy_and_the_dark_themes_own_dark():
    css = _pwa_css()
    style = (STATIC / "css" / "style.css").read_text(encoding="utf-8")
    dark = (STATIC / "css" / "dark.css").read_text(encoding="utf-8")
    assert "--pwa-band: var(--qb-navy)" in css  # light: #003366
    assert "--qb-navy:        #003366" in style
    top_stop = re.search(
        r'\[data-theme="dark"\] #topbar \{\s*background: linear-gradient\(180deg, (#[0-9a-f]{6})',
        dark,
    ).group(1)
    assert f"--pwa-band: {top_stop};" in css
    # the light bar keeps its own two stops
    assert "#e8edf2" in style and "#c8d0dc" in style
    assert "--pwa-bar-from: #e8edf2" in css and "--pwa-bar-to: #c8d0dc" in css
    assert "::before" in css and "bottom: 100%" in css  # the overscroll fill


def test_the_bottom_bar_carries_the_inset_and_the_body_does_not():
    css = _pwa_css()
    body = re.search(r"html\.pwa-ios body \{([^}]*)\}", css).group(1)
    assert "padding: 0 var(--pwa-inset-r) 0 var(--pwa-inset-l)" in body
    assert "height: max(100%, 100lvh)" in body
    status = re.search(r"html\.pwa-ios #statusbar \{([^}]*)\}", css).group(1)
    assert "padding-bottom: env(safe-area-inset-bottom, 0px)" in status
    assert "box-sizing: content-box" in status


def test_pwa_css_names_no_colour_of_a_private_theme():
    css = (STATIC / "css" / "pwa.css").read_text(encoding="utf-8").lower()
    for sage in ("#cbded8", "#002244", "#dde3ea"):
        assert sage not in css


def test_the_stylesheet_is_served_without_a_sign_in(unauthed_client):
    r = unauthed_client.get("/static/css/pwa.css")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("text/css")
    assert unauthed_client.get("/static/js/pwa.js").status_code == 200
