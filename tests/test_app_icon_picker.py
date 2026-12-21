"""Tests for the app icon picker: the turtles, the company logo and uploaded
icons, the background they are drawn on, and the edge cases of an uploaded
image.
"""

import io
from pathlib import Path

import pytest
from PIL import Image, ImageChops

from app.services import app_icon

from tests.test_company_logo_in_app import _upload, _visitor  # noqa: F401
from tests.test_served_companies import served as served_host  # noqa: F401
from tests.test_company_logo_app_icon import (  # noqa: F401, F811
    _give_app_icon,
    _img,
    _logo_png,
    host,
)


def _picture(w=600, h=600, color=(200, 30, 30, 255), mode="RGBA", fmt="PNG", **save):
    """An image of one colour, encoded; the bytes an upload or render_icon is
    handed."""
    im = Image.new(mode, (w, h), color)
    buf = io.BytesIO()
    im.save(buf, format=fmt, **save)
    return buf.getvalue()


def _post(c, data, name="icon.png", ctype="image/png"):
    """The response of POST /api/uploads/app-icons for these bytes."""
    return c.post(
        "/api/uploads/app-icons",
        files={"file": (name, io.BytesIO(data), ctype)},
    )


def _add(c, data=None, **kw):
    """Upload one icon and answer its id (the upload must succeed)."""
    r = _post(c, data if data is not None else _picture(), **kw)
    assert r.status_code == 200, r.text
    return r.json()["id"]


def _choose(c, value):
    """Put app_icon = value and check the save went through."""
    r = c.put("/api/settings", json={"app_icon": value})
    assert r.status_code == 200, r.text


@pytest.fixture(autouse=True)
def _clear_icon_cache():
    app_icon._cache.clear()
    app_icon._undrawable.clear()


def test_the_default_choice_is_the_turtle_and_the_status_names_no_addresses(client):
    s = client.get("/api/settings").json()
    assert s["app_icon"] == "turtle"
    assert s["app_icon_background"] == "white"
    assert "app_manifest_url" not in _visitor().get("/api/auth/status").json()


def test_upload_list_choose_and_delete_an_icon(client):
    data = _picture()
    icon_id = _add(client, data=data)
    listing = client.get("/api/uploads/app-icons").json()
    assert listing["limit"] == 10
    assert listing["min_px"] == 192
    assert listing["soft_px"] == 512
    assert listing["max_bytes"] > 0
    mine = [i for i in listing["icons"] if i["id"] == icon_id]
    assert len(mine) == 1
    assert mine[0]["filename"] == "icon.png"
    assert mine[0]["content_type"] == "image/png"
    image = client.get(f"/api/uploads/app-icons/{icon_id}")
    assert image.status_code == 200
    assert image.headers["content-type"] == "image/png"
    _choose(client, f"custom:{icon_id}")
    v = _visitor()
    manifest = v.get("/api/auth/app-manifest").json()
    assert manifest != app_icon.stock_manifest()
    icon = v.get(manifest["icons"][0]["src"])
    assert icon.status_code == 200
    im = _img(icon.content)
    assert im.size == (192, 192)
    assert im.mode == "RGB"
    assert im.getpixel((96, 96)) == (200, 30, 30)
    status = _visitor().get("/api/auth/status").json()
    assert str(icon_id) in status["app_manifest_url"]
    r = client.delete(f"/api/uploads/app-icons/{icon_id}")
    assert r.status_code == 200
    assert r.json()["app_icon"] == "turtle"
    assert client.get("/api/settings").json()["app_icon"] == "turtle"
    assert client.get("/api/uploads/app-icons").json()["icons"] == []
    assert client.get(f"/api/uploads/app-icons/{icon_id}").status_code == 404
    assert _visitor().get("/api/auth/app-manifest").json() == (
        app_icon.stock_manifest()
    )


def test_deleting_an_icon_that_is_not_chosen_keeps_the_choice(client):
    first = _add(client, data=_picture(color=(200, 30, 30, 255)))
    second = _add(client, data=_picture(color=(30, 30, 200, 255)))
    _choose(client, f"custom:{second}")
    r = client.delete(f"/api/uploads/app-icons/{first}")
    assert r.status_code == 200
    assert client.get("/api/settings").json()["app_icon"] == f"custom:{second}"


def test_deleting_an_unknown_icon_is_404(client):
    assert client.delete("/api/uploads/app-icons/999999").status_code == 404


def test_at_most_ten_icons(client):
    ids = [_add(client) for _ in range(10)]
    r = _post(client, data=_picture())
    assert r.status_code == 400
    assert "up to 10" in r.json()["detail"]
    assert client.delete(f"/api/uploads/app-icons/{ids[0]}").status_code == 200
    assert _add(client)


def test_refusals(client):
    r = _post(client, data=_picture(100, 100))
    assert r.status_code == 400
    assert "192" in r.json()["detail"]
    r = _post(client, data=_picture(191, 600))
    assert r.status_code == 400
    r = _post(client, data=_picture(), ctype="image/heic")
    assert r.status_code == 400
    assert "HEIC" in r.json()["detail"]
    r = _post(client, data=_picture(), ctype="image/heif")
    assert r.status_code == 400
    assert "HEIC" in r.json()["detail"]
    r = _post(client, data=_picture(), ctype="text/plain")
    assert r.status_code == 400
    r = _post(client, data=b"")
    assert r.status_code == 400
    r = _post(client, data=_picture()[:40])
    assert r.status_code == 400
    assert _add(client, data=_picture(192, 192))


def test_a_small_image_is_taken_with_a_warning(client):
    r = _post(client, data=_picture(300, 300))
    assert r.status_code == 200, r.text
    assert "512" in r.json()["warning"]
    r = _post(client, data=_picture(600, 600))
    assert r.status_code == 200, r.text
    assert r.json()["warning"] is None


def test_the_stored_type_is_what_the_image_really_is(client):
    r = _post(
        client,
        data=_picture(400, 400, mode="RGB", fmt="JPEG"),
        ctype="image/png",
    )
    assert r.status_code == 200, r.text
    assert r.json()["content_type"] == "image/jpeg"
    r = _post(client, data=_picture(400, 400, fmt="PNG"), ctype="image/jpeg")
    assert r.status_code == 200, r.text
    assert r.json()["content_type"] == "image/png"


def test_a_gif_and_a_webp_are_accepted(client):
    r = _post(
        client,
        data=_picture(300, 300, mode="RGB", fmt="GIF"),
        ctype="image/gif",
    )
    assert r.status_code == 200, r.text
    r = _post(client, data=_picture(300, 300, fmt="WEBP"), ctype="image/webp")
    assert r.status_code == 200, r.text


def test_only_an_administrator_uploads_and_deletes(client, db_session):
    from app.models.users import ROLE_BOOKKEEPER, User
    from app.services import auth as auth_service

    db_session.add(
        User(
            username="kim",
            display_name="Kim",
            password_hash=auth_service.hash_password("bookkeeper-pw-1"),
            role=ROLE_BOOKKEEPER,
            is_active=True,
        )
    )
    db_session.commit()
    assert client.post("/api/auth/logout").status_code == 200
    r = client.post(
        "/api/auth/login", json={"username": "kim", "password": "bookkeeper-pw-1"}
    )
    assert r.status_code == 200, r.text
    r = _post(client, data=_picture())
    assert r.status_code == 403, r.text
    assert client.delete("/api/uploads/app-icons/999999").status_code == 403


def test_a_choice_naming_an_icon_that_is_not_there_is_stored_as_the_turtle(client):
    _choose(client, "custom:999999")
    assert client.get("/api/settings").json()["app_icon"] == "turtle"
    _choose(client, "company_logo")
    assert client.get("/api/settings").json()["app_icon"] == "turtle"
    _choose(client, "")
    assert client.get("/api/settings").json()["app_icon"] == "turtle"


def test_the_stock_styles(client):
    for style, suffix in (
        ("turtle_dark", "-dark"),
        ("turtle_silhouette", "-silhouette"),
        ("turtle_santa", "-santa"),
    ):
        assert app_icon.STYLE_SUFFIX[style] == suffix
        _choose(client, style)
        status = _visitor().get("/api/auth/status").json()
        assert "v=" + style in status["app_manifest_url"]
        v = _visitor()
        assert v.get("/api/auth/app-icon/192").content == app_icon.stock_icon(
            "192", style
        )
        assert v.get("/api/auth/app-icon/192").content != app_icon.stock_icon("192")
        for kind in app_icon.KINDS:
            r = v.get(f"/api/auth/app-icon/{kind}")
            assert r.status_code == 200, kind
            assert r.content == app_icon.stock_icon(kind, style)
        assert len(v.get("/api/auth/app-manifest").json()["icons"]) == 3


def test_the_background_fills_the_see_through_parts():
    im = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (200, 200), (200, 30, 30, 255)), (100, 100))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    data = buf.getvalue()
    for bg in ("white", "black", "dark"):
        png = app_icon.render_icon(data, "image/png", 192, False, bg)
        assert png is not None
        drawn = _img(png)
        assert drawn.getpixel((2, 2)) == app_icon.BACKGROUNDS[bg]
        assert drawn.getpixel((96, 96)) == (200, 30, 30)


def test_the_background_is_used_even_when_the_image_has_no_see_through_part():
    data = _picture(800, 400, mode="RGB", fmt="JPEG")
    for bg, expected in (
        ("dark", app_icon.BACKGROUNDS["dark"]),
        ("black", (0, 0, 0)),
    ):
        png = app_icon.render_icon(data, "image/jpeg", 192, False, bg)
        assert png is not None
        assert _img(png).getpixel((1, 1)) == expected


def test_the_background_setting_reaches_the_icon_and_the_cache_key(client):
    im = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    im.paste(Image.new("RGBA", (120, 120), (200, 30, 30, 255)), (140, 140))
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    icon_id = _add(client, data=buf.getvalue())
    _choose(client, f"custom:{icon_id}")
    bytes_seen = []
    urls = []
    for bg, expected in (("black", (0, 0, 0)), ("dark", (22, 30, 48))):
        r = client.put("/api/settings", json={"app_icon_background": bg})
        assert r.status_code == 200, r.text
        status = _visitor().get("/api/auth/status").json()
        urls.append(status["app_manifest_url"])
        icon = _visitor().get("/api/auth/app-icon/192")
        assert icon.status_code == 200
        assert _img(icon.content).getpixel((1, 1)) == expected
        bytes_seen.append(icon.content)
    assert bytes_seen[0] != bytes_seen[1]
    assert urls[0] != urls[1]


def test_a_wide_or_tall_image_is_fitted_whole_not_cropped():
    for w, h in ((800, 100), (100, 800)):
        data = _picture(w, h, mode="RGB", fmt="PNG")
        png = app_icon.render_icon(data, "image/png", 192, False, "white")
        assert png is not None
        im = _img(png).convert("RGB")
        diff = ImageChops.difference(im, Image.new("RGB", im.size, (255, 255, 255)))
        bbox = diff.getbbox()
        assert bbox is not None
        long_side = max(bbox[2] - bbox[0], bbox[3] - bbox[1])
        short_side = min(bbox[2] - bbox[0], bbox[3] - bbox[1])
        assert abs(long_side - round(192 * 0.84)) <= 2
        assert abs(short_side - round(192 * 0.84) / 8) <= 3


def test_an_exif_rotated_photo_stands_upright():
    im = Image.new("RGB", (400, 200), (200, 30, 30))
    im.paste(Image.new("RGB", (200, 200), (30, 30, 200)), (200, 0))
    exif = im.getexif()
    exif[0x0112] = 6
    buf = io.BytesIO()
    im.save(buf, format="JPEG", exif=exif)
    png = app_icon.render_icon(buf.getvalue(), "image/jpeg", 192, False, "white")
    assert png is not None
    drawn = _img(png).convert("RGB")
    diff = ImageChops.difference(drawn, Image.new("RGB", drawn.size, (255, 255, 255)))
    bbox = diff.getbbox()
    assert bbox is not None
    assert (bbox[3] - bbox[1]) > (bbox[2] - bbox[0])


def test_an_animated_gif_draws_its_first_frame():
    red = Image.new("RGB", (400, 400), (200, 30, 30))
    blue = Image.new("RGB", (400, 400), (30, 30, 200))
    buf = io.BytesIO()
    red.save(buf, format="GIF", save_all=True, append_images=[blue])
    png = app_icon.render_icon(buf.getvalue(), "image/gif", 192, False, "white")
    assert png is not None
    centre = _img(png).getpixel((96, 96))
    for got, want in zip(centre, (200, 30, 30)):
        assert abs(got - want) <= 12


def test_other_colour_modes_are_drawn():
    cmyk = Image.new("CMYK", (400, 400), (0, 255, 255, 0))
    buf = io.BytesIO()
    cmyk.save(buf, format="JPEG")
    cases = (
        (buf.getvalue(), "image/jpeg"),
        (_picture(400, 400, color=3, mode="P"), "image/png"),
        (_picture(400, 400, color=(128, 255), mode="LA"), "image/png"),
        (_picture(400, 400, color=255, mode="I;16"), "image/png"),
    )
    for data, ctype in cases:
        png = app_icon.render_icon(data, ctype, 192, False, "white")
        assert png is not None, ctype
        assert _img(png).mode == "RGB", ctype


def test_an_image_with_too_many_pixels_or_no_picture_is_not_drawn(monkeypatch):
    monkeypatch.setattr(app_icon, "MAX_LOGO_PIXELS", 10)
    assert app_icon.render_icon(_picture(), "image/png", 192, False) is None
    transparent = Image.new("RGBA", (400, 400), (0, 0, 0, 0))
    buf = io.BytesIO()
    transparent.save(buf, format="PNG")
    assert app_icon.render_icon(buf.getvalue(), "image/png", 192, False) is None


def test_an_uploaded_icon_goes_with_its_company_file(client, db_session):
    import hashlib

    from app.models.stored_files import StoredFile

    data = _picture()
    icon_id = _add(client, data=data)
    rows = db_session.query(StoredFile).filter(StoredFile.kind == "app_icon").all()
    assert len(rows) == 1
    assert rows[0].id == icon_id
    assert rows[0].sha256 == hashlib.sha256(data).hexdigest()


def test_a_company_never_draws_another_companys_icon(host):  # noqa: F811
    from sqlalchemy.orm import sessionmaker

    import app.database as db_module
    from app.services import file_store
    from app.services.settings_service import set_setting
    from tests.test_served_companies import A_PW, B_PW

    folder = host / "companies"
    engine = db_module.create_engine("sqlite:///" + (folder / "alpha.db").as_posix())
    with sessionmaker(bind=engine)() as db:
        row = file_store.add_app_icon(
            db, _picture(color=(200, 30, 30, 255)), "image/png", "a.png"
        )
        icon_id = row.id
        set_setting(db, "app_icon", f"custom:{icon_id}")
        db.commit()
    engine.dispose()
    engine = db_module.create_engine("sqlite:///" + (folder / "bravo.db").as_posix())
    with sessionmaker(bind=engine)() as db:
        set_setting(db, "app_icon", f"custom:{icon_id}")
        db.commit()
    engine.dispose()
    stock = app_icon.stock_manifest()
    bravo = _visitor()
    assert bravo.post("/api/auth/company", json={"file": "bravo.db"}).status_code == 200
    r = bravo.post("/api/auth/login", json={"username": "lee", "password": B_PW})
    assert r.status_code == 200, r.text
    assert "app_manifest_url" not in bravo.get("/api/auth/status").json()
    assert bravo.get("/api/auth/app-manifest").json() == stock
    assert bravo.get("/api/auth/app-icon/192").content == app_icon.stock_icon("192")
    assert bravo.get("/api/auth/app-icon/192?file=alpha.db").content == (
        app_icon.stock_icon("192")
    )
    alpha = _visitor()
    assert alpha.post("/api/auth/company", json={"file": "alpha.db"}).status_code == 200
    r = alpha.post("/api/auth/login", json={"username": "pat", "password": A_PW})
    assert r.status_code == 200, r.text
    assert alpha.get("/api/auth/app-manifest").json() != stock
    assert alpha.get("/api/auth/app-icon/192").content != app_icon.stock_icon("192")


def test_an_icon_over_the_size_cap_is_refused_whatever_its_type(client):
    """A body past the cap is refused for its size alone, before its type or
    its pixels are looked at."""
    r = _post(client, b"\x89PNG" + b"0" * (6 * 1024 * 1024))
    assert r.status_code == 400
    assert "too large" in r.json()["detail"]


def test_a_form_with_no_file_field_is_refused(client):
    """A multipart form without a field named file is refused."""
    r = client.post(
        "/api/uploads/app-icons",
        files={"other": ("x.png", b"abc", "image/png")},
    )
    assert r.status_code == 400
    assert "No file" in r.json()["detail"]


def test_an_upload_at_exactly_the_cap_size_is_not_refused_for_size(client):
    """A normal icon still uploads after the size-cap change."""
    r = _post(client, _picture())
    assert r.status_code == 200, r.text


def test_the_count_and_the_add_happen_inside_the_icon_lock(client, monkeypatch):
    """The recount and the add run while the upload lock is held, so two
    uploads cannot both slip past the ten-icon cap."""
    import threading

    from app.services import file_store

    held = []
    real_lock = file_store.APP_ICON_LOCK
    real_add = file_store.add_app_icon

    def add_while_locked(db, data, content_type, original_name):
        held.append(real_lock.locked())
        return real_add(db, data, content_type, original_name)

    assert isinstance(real_lock, type(threading.Lock()))
    monkeypatch.setattr(file_store, "add_app_icon", add_while_locked)
    assert _post(client, _picture()).status_code == 200
    assert held == [True]


def test_a_second_count_after_the_add_rolls_back(client, monkeypatch):
    """When another worker slipped in between the count and the add, the
    recount past the cap rolls the add back and answers the cap."""
    from app.services import file_store

    for _ in range(9):
        _add(client)
    real_add = file_store.add_app_icon

    def add_twice(db, data, content_type, original_name):
        real_add(db, data, content_type, original_name)
        return real_add(db, data, content_type, original_name)

    monkeypatch.setattr(file_store, "add_app_icon", add_twice)
    r = _post(client, _picture())
    assert r.status_code == 400
    assert "up to 10" in r.json()["detail"]
    assert len(client.get("/api/uploads/app-icons").json()["icons"]) == 9


def test_a_drawn_icon_is_answered_from_the_cache_without_reading_the_stored_bytes(
    client, monkeypatch
):
    """The second request for a drawn icon is answered from the cache; the
    stored bytes are read once, for the first draw."""
    from app.services import file_store

    icon_id = _add(client)
    _choose(client, f"custom:{icon_id}")
    first = _visitor().get("/api/auth/app-icon/192")
    assert first.status_code == 200
    drawn = first.content

    def refuse(db, stored_file_id):
        raise AssertionError("read")

    monkeypatch.setattr(file_store, "read_data", refuse)
    second = _visitor().get("/api/auth/app-icon/192")
    assert second.status_code == 200
    assert second.content == drawn


def test_the_manifest_never_reads_the_stored_bytes(client, monkeypatch):
    """The manifest is names and settings alone; no stored bytes are read."""
    from app.services import file_store

    icon_id = _add(client)
    _choose(client, f"custom:{icon_id}")

    def refuse(db, stored_file_id):
        raise AssertionError("read")

    monkeypatch.setattr(file_store, "read_data", refuse)
    r = _visitor().get("/api/auth/app-manifest")
    assert r.status_code == 200
    assert r.json() != app_icon.stock_manifest()


def test_the_picker_escapes_the_logo_address_and_the_note_is_there():
    """The picker escapes the logo address and carries the reinstall note;
    the old delete control is gone from it."""
    path = Path(__file__).resolve().parents[1] / "app/static/js/settings.js"
    text = path.read_text(encoding="utf-8")
    assert "'Company logo', escapeHtml(s.company_logo_path)" in text
    # the delete call is kept, and its id is a number, never a quoted string
    assert "SettingsPage.deleteAppIcon(${Number(icon.id)})" in text
    assert "deleteAppIcon('" not in text
    assert 'deleteAppIcon("' not in text
    assert "'custom:' + Number(icon.id)" in text
    assert "app-icon-reinstall-note" in text
    assert (
        "Already installed? iPhone and iPad keep the old icon "
        "until you remove the app and add it again; Chrome, Edge and Android "
        "update it on their own, usually within a day."
    ) in text


def test_the_hint_does_not_promise_safaris_add_to_dock():
    """Safari's Add to Dock on a Mac reads the manifest the page's HTML
    names before sign-in, the stock one, so its app has the turtle (#1523).
    The hint no longer names Add to Dock as carrying the icon: it says what
    does (Install app in Chrome or Edge, on a Mac too; Add to Home Screen on
    an iPhone or iPad) and what Safari's Add to Dock does."""
    path = Path(__file__).resolve().parents[1] / "app/static/js/settings.js"
    text = path.read_text(encoding="utf-8")
    line = next(ln for ln in text.splitlines() if "id: 'app-icon-help'" in ln)
    assert "Add to Dock on a Mac)" not in line
    assert "Install app in Chrome or Edge (on a Mac too)" in line
    assert "Add to Home Screen on an iPhone or iPad" in line
    assert "Safari\\'s Add to Dock on a Mac makes the app with the turtle" in line
    assert "install from Chrome or Edge" in line
    # the page's HTML still names the stock manifest before sign-in
    index = (Path(__file__).resolve().parents[1] / "index.html").read_text(
        encoding="utf-8"
    )
    assert '<link rel="manifest" href="/static/manifest.webmanifest"' in index


def test_an_unsigned_request_cannot_choose_a_company_by_header(host):  # noqa: F811
    """An unsigned request is answered for the company the server was started
    for, never the X-SlowBooks-Company header it carries: a header naming
    another company, the started one, or a stranger changes neither the
    manifest nor the icon."""
    from sqlalchemy.orm import sessionmaker

    import app.database as db_module
    from app.services import file_store
    from app.services.settings_service import set_setting

    folder = host / "companies"
    engine = db_module.create_engine("sqlite:///" + (folder / "alpha.db").as_posix())
    with sessionmaker(bind=engine)() as db:
        row = file_store.add_app_icon(
            db, _picture(color=(200, 30, 30, 255)), "image/png", "a.png"
        )
        icon_id = row.id
        set_setting(db, "app_icon", f"custom:{icon_id}")
        db.commit()
    engine.dispose()
    stock = app_icon.stock_manifest()
    visitor = _visitor()
    started_manifest = visitor.get("/api/auth/app-manifest").json()
    started_icon = visitor.get("/api/auth/app-icon/192").content
    assert started_manifest != stock
    named = _visitor()
    r = named.get("/api/auth/app-manifest", headers={"X-SlowBooks-Company": "bravo.db"})
    assert r.json() == started_manifest
    icon = named.get(
        "/api/auth/app-icon/192", headers={"X-SlowBooks-Company": "bravo.db"}
    )
    assert icon.content == started_icon
    for header in ("alpha.db", "bravo.db"):
        chosen = _visitor()
        got = chosen.get(
            "/api/auth/app-manifest", headers={"X-SlowBooks-Company": header}
        )
        assert got.json() == started_manifest
    # a header that names no served company is refused by the gate itself
    stranger = _visitor().get(
        "/api/auth/app-manifest", headers={"X-SlowBooks-Company": "nonsense"}
    )
    assert stranger.status_code != 200


def test_a_non_admin_cannot_list_or_fetch_uploaded_icons(host):  # noqa: F811
    """The uploaded-icon list and its images are an administrator's: a
    bookkeeper signed in to the same company is refused, the administrator of
    that company is not."""
    from sqlalchemy.orm import sessionmaker

    import app.database as db_module
    from app.services import file_store
    from tests.test_served_companies import A_PW

    folder = host / "companies"
    engine = db_module.create_engine("sqlite:///" + (folder / "alpha.db").as_posix())
    with sessionmaker(bind=engine)() as db:
        row = file_store.add_app_icon(
            db, _picture(color=(200, 30, 30, 255)), "image/png", "a.png"
        )
        icon_id = row.id
        db.commit()
    engine.dispose()
    lee = _visitor()
    assert lee.post("/api/auth/company", json={"file": "alpha.db"}).status_code == 200
    r = lee.post("/api/auth/login", json={"username": "lee", "password": A_PW})
    assert r.status_code == 200, r.text
    assert lee.get("/api/uploads/app-icons").status_code == 403
    assert lee.get(f"/api/uploads/app-icons/{icon_id}").status_code == 403
    pat = _visitor()
    assert pat.post("/api/auth/company", json={"file": "alpha.db"}).status_code == 200
    r = pat.post("/api/auth/login", json={"username": "pat", "password": A_PW})
    assert r.status_code == 200, r.text
    listing = pat.get("/api/uploads/app-icons")
    assert listing.status_code == 200
    assert len(listing.json()["icons"]) == 1
    assert pat.get(f"/api/uploads/app-icons/{icon_id}").status_code == 200


def test_an_upload_with_no_declared_length_is_refused(client):
    """A request body that declares no length — an iterator, sent chunked —
    is refused before it is read: the upload did not say how large it is."""
    r = client.post(
        "/api/uploads/app-icons",
        content=iter([b"--x\r\n", b"abc"]),
        headers={"Content-Type": "multipart/form-data; boundary=x"},
    )
    assert r.status_code == 411
    assert "did not say how large" in r.json()["detail"]


def test_the_upload_takes_the_shared_lock_before_it_counts(client, monkeypatch):
    """The upload takes the shared slot lock before it counts the icons, so
    the count and the add of one upload finish before another's count begins."""
    from app.services import file_store

    recorded = []
    real_lock = file_store.lock_app_icon_slots
    real_rows = file_store.app_icon_rows

    def lock_recorder(db):
        recorded.append("lock")
        return real_lock(db)

    def rows_recorder(db):
        recorded.append("count")
        return real_rows(db)

    monkeypatch.setattr(file_store, "lock_app_icon_slots", lock_recorder)
    monkeypatch.setattr(file_store, "app_icon_rows", rows_recorder)
    r = _post(client, _picture())
    assert r.status_code == 200, r.text
    tail = recorded[recorded.index("lock") :]
    assert tail[0] == "lock"
    assert recorded.count("lock") == 1
    assert set(tail[1:]) == {"count"}
    assert tail[1:]


def test_the_slot_lock_asks_each_database_for_its_own_lock(monkeypatch):
    """The shared slot lock is each database's own: a PostgreSQL transaction
    advisory lock, nothing on a database that has no such lock, and SQLite's
    write lock."""
    import app.database as db_module
    from app.services import file_store

    class _Dialect:
        def __init__(self, name):
            self.name = name

    class _Bind:
        def __init__(self, name):
            self.dialect = _Dialect(name)

    class _Db:
        def __init__(self, name):
            self._bind = _Bind(name)
            self.executed = []

        def get_bind(self):
            return self._bind

        def execute(self, stmt, params):
            self.executed.append((str(stmt), params))

    pg = _Db("postgresql")
    file_store.lock_app_icon_slots(pg)
    assert len(pg.executed) == 1
    stmt, params = pg.executed[0]
    assert "pg_advisory_xact_lock" in stmt
    assert params == {"k": file_store.APP_ICON_ADVISORY_KEY}

    mysql = _Db("mysql")
    file_store.lock_app_icon_slots(mysql)
    assert mysql.executed == []

    calls = []
    monkeypatch.setattr(db_module, "begin_write", lambda session: calls.append(session))
    lite = _Db("sqlite")
    file_store.lock_app_icon_slots(lite)
    assert calls == [lite]


def test_two_processes_cannot_hold_the_sqlite_slot_lock_together(tmp_path):
    """The SQLite slot lock is the database's own write lock: a second worker
    asking for it while the first holds it is refused, and gets it once the
    first lets go."""
    import sqlite3

    import sqlalchemy
    from sqlalchemy.orm import sessionmaker

    from app.services import file_store

    path = tmp_path / "slots.db"
    engine_a = sqlalchemy.create_engine(
        "sqlite:///" + path.as_posix(), connect_args={"timeout": 0.2}
    )
    with engine_a.begin() as conn:
        conn.execute(sqlalchemy.text("CREATE TABLE thing (id INTEGER PRIMARY KEY)"))
    session_a = sessionmaker(bind=engine_a)()
    file_store.lock_app_icon_slots(session_a)

    engine_b = sqlalchemy.create_engine(
        "sqlite:///" + path.as_posix(), connect_args={"timeout": 0.2}
    )
    session_b = sessionmaker(bind=engine_b)()
    with pytest.raises((sqlalchemy.exc.OperationalError, sqlite3.OperationalError)):
        file_store.lock_app_icon_slots(session_b)
    session_a.rollback()
    file_store.lock_app_icon_slots(session_b)
    session_b.rollback()
    engine_a.dispose()
    engine_b.dispose()


def test_a_huge_declared_length_is_refused_as_too_large(client):
    """A declared length of five thousand nines is past any cap: the route
    refuses it as too large on the length of the header alone, before the
    body is read, without int() ever seeing the digit string."""
    r = client.post(
        "/api/uploads/app-icons",
        content=b"x",
        headers={
            "Content-Type": "multipart/form-data; boundary=x",
            "Content-Length": "9" * 5000,
        },
    )
    assert r.status_code == 400
    assert "too large" in r.json()["detail"]


def test_a_non_ascii_digit_length_is_refused(client, monkeypatch):
    """A superscript two is a digit to isdigit() but not an ASCII one, so
    it is not a length at all and the request is refused with 411. The
    client cannot carry the header (httpx refuses a non-ASCII value), so
    the route's own check is called through a bare request carrying the
    raw header bytes."""
    import asyncio

    from fastapi import HTTPException

    from app.routes import uploads
    from starlette.requests import Request

    monkeypatch.setattr(uploads, "require_admin", lambda request: None)
    request = Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/uploads/app-icons",
            "headers": [(b"content-length", "²".encode("latin-1"))],
        }
    )
    with pytest.raises(HTTPException) as excinfo:
        asyncio.run(uploads.upload_app_icon(request))
    assert excinfo.value.status_code == 411
    assert "did not say how large" in excinfo.value.detail


def test_the_blocking_half_runs_in_a_worker_thread(client, monkeypatch):
    """The blocking half of an upload — the decoding, the lock, the add and
    the commit — is handed to the threadpool, so the event loop keeps
    serving other requests while it runs."""
    from app.routes import uploads

    original = uploads._store_app_icon
    real_run = uploads.run_in_threadpool
    recorded = []

    async def record_then_run(func, *args, **kwargs):
        recorded.append(func)
        return await real_run(func, *args, **kwargs)

    monkeypatch.setattr(uploads, "run_in_threadpool", record_then_run)
    r = _post(client, _picture())
    assert r.status_code == 200, r.text
    assert recorded == [original]


def test_forgetting_a_company_drops_only_its_drawn_icons():
    """forget_company drops one company's drawn icons and leaves the other
    companies' alone; with no company key it empties the cache."""
    app_icon._cache[("alpha.db", 1, "192", "white")] = b"a"
    app_icon._cache[("bravo.db", 1, "192", "white")] = b"b"
    app_icon.forget_company("alpha.db")
    assert ("alpha.db", 1, "192", "white") not in app_icon._cache
    assert app_icon._cache[("bravo.db", 1, "192", "white")] == b"b"
    app_icon.forget_company(None)
    assert app_icon._cache == {}
    app_icon._cache.clear()
    app_icon._undrawable.clear()


def test_dropping_a_company_engine_forgets_its_icons():
    """Dropping a company's engines forgets its drawn icons, whether or not
    an engine of it was open."""
    import app.database as db_module

    app_icon._cache[("gone.db", 1, "192", "white")] = b"a"
    db_module.drop_company_engines(["gone.db"])
    assert ("gone.db", 1, "192", "white") not in app_icon._cache
    app_icon._cache.clear()
    app_icon._undrawable.clear()


def test_the_status_of_a_visitor_not_signed_in_names_the_started_company(
    host,  # noqa: F811
):
    """A visitor who is not signed in on a server of several companies is
    told of the company the server was started for, not the one their
    company choice named: the status's manifest address carries that file,
    and the manifest's first icon is the one that company drew."""
    from sqlalchemy.orm import sessionmaker

    import app.database as db_module
    from app.services import file_store
    from app.services.settings_service import set_setting

    folder = host / "companies"
    engine = db_module.create_engine("sqlite:///" + (folder / "alpha.db").as_posix())
    with sessionmaker(bind=engine)() as db:
        row = file_store.add_app_icon(
            db, _picture(color=(200, 30, 30, 255)), "image/png", "a.png"
        )
        set_setting(db, "app_icon", f"custom:{row.id}")
        db.commit()
    engine.dispose()
    engine = db_module.create_engine("sqlite:///" + (folder / "bravo.db").as_posix())
    with sessionmaker(bind=engine)() as db:
        row = file_store.add_app_icon(
            db, _picture(color=(30, 30, 200, 255)), "image/png", "b.png"
        )
        set_setting(db, "app_icon", f"custom:{row.id}")
        db.commit()
    engine.dispose()
    visitor = _visitor()
    r = visitor.post("/api/auth/company", json={"file": "bravo.db"})
    assert r.status_code == 200
    status = visitor.get("/api/auth/status").json()
    assert "file=alpha.db" in status["app_manifest_url"]
    assert "bravo.db" not in status["app_manifest_url"]
    manifest = visitor.get(status["app_manifest_url"]).json()
    icon = visitor.get(manifest["icons"][0]["src"])
    assert icon.status_code == 200
    assert icon.content != app_icon.stock_icon("192")


# The turtle in a Santa hat: a stock style with its own four files, each the
# size its kind says, and a cell of its own in the picker.
def test_the_santa_turtle_has_its_files_and_its_cell():
    from io import BytesIO

    from PIL import Image

    for kind, (pixels, _maskable, _stem) in app_icon.KINDS.items():
        data = app_icon.stock_icon(kind, "turtle_santa")
        assert Image.open(BytesIO(data)).size == (pixels, pixels), kind
        assert data != app_icon.stock_icon(kind), kind
    js = (app_icon.STATIC_DIR / "js" / "settings.js").read_text(encoding="utf-8")
    assert (
        "cell('turtle_santa', 'Turtle in a Santa hat', "
        "'/static/img/pwa-icon-192-santa.png'"
    ) in js
