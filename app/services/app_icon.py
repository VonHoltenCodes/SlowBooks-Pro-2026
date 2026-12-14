# ============================================================================
# The installed app's icon as a choice (2.34.0).
#
# Two settings, both an administrator's. 'app_icon' picks the icon: one of the
# stock turtles (turtle, turtle_dark, turtle_silhouette, turtle_santa), the company_logo the
# company uploaded in Settings, or custom:<id> of one of the company's uploaded
# icons; the default is the turtle. 'app_icon_background' picks the square the
# logo or an uploaded icon is drawn on (white, black or dark); the default is
# white. The page, the manifest and the icons are served before a sign-in, as
# the browser and the phone fetch them with no session. Any problem -- a choice
# that names no such icon, an SVG (Pillow cannot draw one), a file that cannot
# be decoded, an image that is all transparent -- draws the plain turtle.
# ============================================================================

import io
import logging
import re
import threading
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote, urlencode

from PIL import Image, ImageOps

SETTING = "app_icon"
BACKGROUND_SETTING = "app_icon_background"
DEFAULT_CHOICE = "turtle"
BUILTIN_STYLES = ("turtle", "turtle_dark", "turtle_silhouette", "turtle_santa")
COMPANY_LOGO = "company_logo"
CUSTOM_PREFIX = "custom:"
STYLE_SUFFIX = {
    "turtle": "",
    "turtle_dark": "-dark",
    "turtle_silhouette": "-silhouette",
    "turtle_santa": "-santa",
}
BACKGROUNDS = {
    "white": (255, 255, 255),
    "black": (0, 0, 0),
    "dark": (22, 30, 48),
}
DEFAULT_BACKGROUND = "white"
_CHOICE_RE = re.compile(r"\Acustom:(\d{1,12})\Z")
MANIFEST_PATH = "/api/auth/app-manifest"
ICON_PATH = "/api/auth/app-icon"
STOCK_MANIFEST_URL = "/static/manifest.webmanifest"
STOCK_TOUCH_ICON_URL = "/static/img/apple-touch-icon.png"
STATIC_DIR = Path(__file__).resolve().parents[1] / "static"

# kind -> (pixels, maskable, the stock turtle file's path under STATIC_DIR without '.png')
KINDS = {
    "192": (192, False, "img/pwa-icon-192"),
    "512": (512, False, "img/pwa-icon-512"),
    "512-maskable": (512, True, "img/pwa-icon-512-maskable"),
    "180": (180, False, "img/apple-touch-icon"),
}
MANIFEST_KINDS = (
    "192",
    "512",
    "512-maskable",
)  # the manifest's three icons, in this order
TOUCH_KIND = "180"
ANY_FILL = (
    0.84  # the icon's longer side takes at most this share of an 'any' icon's side
)
MASKABLE_FILL = 0.56  # inside the maskable safe zone (a centred circle of 40% radius): 0.8 / sqrt(2) = 0.566, less a margin
RASTER_TYPES = frozenset({"image/png", "image/jpeg", "image/gif", "image/webp"})
UPLOAD_TYPES = RASTER_TYPES  # an uploaded icon: png, jpeg, webp or a still gif
MAX_LOGO_PIXELS = (
    25_000_000  # an image larger than this is not decoded: the turtle instead
)
_CACHE_SIZE = 16
_cache: dict = {}  # (company key, source id, kind, background) -> PNG bytes
_cache_lock = threading.Lock()
_render_lock = threading.Semaphore(1)  # one decode at a time, whoever asks
_DECISION_SIZE = 64
_undrawable: dict = (
    {}
)  # (company key, source id) -> True: an image already found not drawable
logger = logging.getLogger(__name__)


class Choice(NamedTuple):
    """The company's chosen icon: a style, the file row when it is a logo or an
    uploaded icon, and the background it is drawn on."""

    style: str
    row: object | None
    background: str


def render_icon(
    data: bytes,
    content_type: str,
    size: int,
    maskable: bool,
    background: str = "white",
) -> bytes | None:
    """The image fitted inside a square of size x size on the chosen background
    as PNG bytes, or None when it cannot be drawn (not a raster type, damaged,
    too large, all transparent). Never raises."""
    if content_type not in RASTER_TYPES or not data:
        return None
    try:
        img = Image.open(io.BytesIO(data))
        if img.width * img.height > MAX_LOGO_PIXELS:
            return None
        img.seek(0)  # the first frame of a GIF
        # A phone photo keeps its upright orientation.
        img = ImageOps.exif_transpose(img) or img
        # convert also turns CMYK, palette and LA images into RGBA.
        img = img.convert("RGBA")
        # Trim fully transparent margins.
        box = img.getchannel("A").getbbox()
        if box is None:  # all transparent
            return None
        img = img.crop(box)
        side = round(size * (MASKABLE_FILL if maskable else ANY_FILL))
        # Fit inside the square; a wide or tall image is small but whole.
        scale = min(side / img.width, side / img.height)
        new = (max(1, round(img.width * scale)), max(1, round(img.height * scale)))
        img = img.resize(new, Image.LANCZOS)
        color = BACKGROUNDS.get(background, BACKGROUNDS[DEFAULT_BACKGROUND])
        canvas = Image.new("RGB", (size, size), color)
        # Paste with the alpha mask so any transparency shows the background.
        canvas.paste(img, ((size - new[0]) // 2, (size - new[1]) // 2), img)
        out = io.BytesIO()
        canvas.save(out, format="PNG", optimize=True)
        return out.getvalue()
    except Exception:
        logger.debug("Could not draw the image as an app icon", exc_info=True)
        return None


def stock_icon(kind: str, style: str = "turtle") -> bytes:
    """The stock turtle's own PNG for this kind and style (KeyError for a kind
    not in KINDS)."""
    base = KINDS[kind][2]
    suffix = STYLE_SUFFIX.get(style, "")
    return (STATIC_DIR / f"{base}{suffix}.png").read_bytes()


def icon_png(
    company_key: str,
    source_id: int,
    data: bytes,
    content_type: str,
    kind: str,
    background: str = "white",
) -> bytes:
    """The icon for this kind: drawn from the image (cached by company, source
    id, kind and background, at most _CACHE_SIZE entries) or the turtle's. Draws
    run one at a time (_render_lock), and an image found not drawable is
    remembered per company and source id, so it is never decoded again; the
    plain turtle is answered at once."""
    key = (company_key, source_id, kind, background)
    decision = (company_key, source_id)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
        if decision in _undrawable:
            return stock_icon(kind)
    size, maskable, _ = KINDS[kind]
    with _render_lock:
        with _cache_lock:
            if key in _cache:
                return _cache[key]
        png = render_icon(data, content_type, size, maskable, background)
    with _cache_lock:
        if png is None:
            _undrawable[decision] = True
            while len(_undrawable) > _DECISION_SIZE:
                _undrawable.pop(next(iter(_undrawable)))
            return stock_icon(kind)
        _cache[key] = png
        while len(_cache) > _CACHE_SIZE:
            _cache.pop(next(iter(_cache)))
    return png


def forget_company(company_key=None) -> None:
    """Drop the drawn icons and the undrawable notes of one company (its
    str(file name), 'None' for the started company), or of every company when
    company_key is None: a company file closed, dropped or restored may come
    back with other pictures under the same ids."""
    with _cache_lock:
        if company_key is None:
            _cache.clear()
            _undrawable.clear()
            return
        for key in [k for k in _cache if k[0] == company_key]:
            del _cache[key]
        for decision in [d for d in _undrawable if d[0] == company_key]:
            del _undrawable[decision]


def cached_icon(
    company_key: str, source_id: int, kind: str, background: str = "white"
) -> bytes | None:
    """The icon already drawn for this key, or the plain turtle's when the image
    was already found not drawable; None when it still has to be drawn."""
    key = (company_key, source_id, kind, background)
    decision = (company_key, source_id)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
        if decision in _undrawable:
            return stock_icon(kind)
    return None


def parse_choice(value: str | None) -> tuple[str, int | None]:
    """The stored app_icon value as (style, file id). 'turtle', the dark and
    silhouette turtles and 'company_logo' carry no id; 'custom:<id>' carries the
    uploaded icon's id; anything else falls back to the plain turtle."""
    value = (value or "").strip()
    if value in BUILTIN_STYLES or value == COMPANY_LOGO:
        return value, None
    m = _CHOICE_RE.match(value)
    if m:
        return "custom", int(m.group(1))
    return DEFAULT_CHOICE, None


def choice(db) -> Choice:
    """The company's chosen icon and background as a Choice, read from the
    settings in one query. Never raises."""
    try:
        from app.models.settings import Settings
        from app.services import file_store

        values = dict(
            db.query(Settings.key, Settings.value)
            .filter(
                Settings.key.in_((SETTING, BACKGROUND_SETTING, "company_logo_path"))
            )
            .all()
        )
        background = values.get(BACKGROUND_SETTING)
        if background not in BACKGROUNDS:
            background = DEFAULT_BACKGROUND
        style, file_id = parse_choice(values.get(SETTING))
        if style in BUILTIN_STYLES:
            return Choice(style, None, background)
        if style == COMPANY_LOGO:
            row = file_store.logo_row(
                db, file_store.logo_id(values.get("company_logo_path"))
            )
        else:  # custom
            row = file_store.app_icon_row(db, file_id)
        allowed = UPLOAD_TYPES if style == "custom" else RASTER_TYPES
        if row is None or row.missing or row.content_type not in allowed:
            return Choice(DEFAULT_CHOICE, None, background)
        return Choice(style, row, background)
    except Exception:
        logger.exception("Could not read the app icon choice")
        return Choice(DEFAULT_CHOICE, None, DEFAULT_BACKGROUND)


def token(c: Choice) -> str:
    """A short cache-busting token for this choice; every character is in
    [A-Za-z0-9_-]."""
    if c.row is not None:
        return f"{c.row.id}-{c.background}"
    return c.style


def _query(token_value: str, filename: str | None) -> str:
    query = {"file": filename, "v": token_value} if filename else {"v": token_value}
    return urlencode(query, quote_via=quote)


def icon_url(kind: str, token_value: str, filename: str | None = None) -> str:
    return f"{ICON_PATH}/{kind}?{_query(token_value, filename)}"


def manifest_url(token_value: str, filename: str | None = None) -> str:
    return f"{MANIFEST_PATH}?{_query(token_value, filename)}"


def touch_icon_url(token_value: str, filename: str | None = None) -> str:
    return icon_url(TOUCH_KIND, token_value, filename)


def stock_manifest() -> dict:
    import json

    return json.loads((STATIC_DIR / "manifest.webmanifest").read_text(encoding="utf-8"))


def manifest_with_style(token_value: str, filename: str | None = None) -> dict:
    """The stock manifest (name, colors, id, scope, start_url unchanged) with its
    three icons drawn from the choice: same sizes, type and purpose, in
    MANIFEST_KINDS order."""
    m = stock_manifest()
    m["icons"] = [
        {
            "src": icon_url(k, token_value, filename),
            "sizes": f"{KINDS[k][0]}x{KINDS[k][0]}",
            "type": "image/png",
            "purpose": "maskable" if KINDS[k][1] else "any",
        }
        for k in MANIFEST_KINDS
    ]
    return m
