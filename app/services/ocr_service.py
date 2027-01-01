# ============================================================================
# Receipt / Document Intake — Tier 2 OCR pipeline
# See docs/design/receipt-intake.md + docs/design/receipt-intake-spec.md.
#
# Deterministic regex/anchor extraction over Tesseract output — no AI in v1.
# ZERO Python dependencies by design: we shell out to the user-installed
# `tesseract` binary (never bundled; the desktop builds use the OS engine
# instead, see ocr_engines.py). PDFs are rasterized natively on Windows
# (Windows.Data.Pdf) and macOS (Quartz), by poppler-utils elsewhere — see
# pdf_raster.py. Everything is detected at runtime and degrades gracefully:
# the route layer turns "not available" into a friendly message and the app
# runs exactly as before.
# ============================================================================

import logging
import os
import re
import shutil
import subprocess
import time
from calendar import monthrange
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Optional
from uuid import uuid4

from app.models.stored_files import KIND_RECEIPT_SCAN, StoredFile
from app.services import file_store

logger = logging.getLogger(__name__)

# Language allowlist for auto-detect (see spec §5.5). Intersected with what
# `tesseract --list-langs` reports; never user input, so no injection surface.
ALLOWED_LANGS = {"eng", "spa", "fra", "deu", "por", "ita", "nld"}

# Intake bucket policy (spec §5.3): scans expire after 72h, so a receipt
# scanned on a Friday evening is still there on Monday morning; hard caps
# protect against a forgotten client filling the company's database.
INTAKE_TTL_HOURS = 72
INTAKE_MAX_FILES = 500
INTAKE_MAX_BYTES = 1024**3  # 1 GB

_INTAKE_ID_RE = re.compile(r"\A[0-9a-f]{32}\Z")

OCR_TIMEOUT_SECONDS = 20
# Rasterization resolution for PDF pages. 200 was too coarse for some
# WeasyPrint-generated PDFs under poppler (amount columns vanished); 300
# renders every ground-truth sample cleanly and is still fast for a
# receipt-sized page.
PDF_DPI = 300


class OCRRuntimeError(Exception):
    """Tesseract ran but failed (bad data, no language data, timeout...)."""


# ---------------------------------------------------------------------------
# Runtime binary detection (all cached — spawning --version per request is
# wasteful; the status endpoint and every modal open would do it)
# ---------------------------------------------------------------------------

_INFO_CACHE_TTL = 60.0
_cache = {"at": 0.0, "info": None}


def tesseract_info() -> dict:
    """{"available", "version", "languages"} — cached, never raises."""
    now = time.monotonic()
    if _cache["info"] is not None and now - _cache["at"] < _INFO_CACHE_TTL:
        return _cache["info"]
    info = _probe_tesseract()
    info["poppler"] = _poppler_available()
    from app.services import pdf_raster

    # "windows" | "macos" | "poppler" | None — the PDF renderer this box uses
    info["pdf"] = pdf_raster.pdf_renderer(poppler_ok=info["poppler"])
    _cache.update(at=now, info=info)
    return info


# Where the stock installers put tesseract when it is NOT on PATH. The UB
# Mannheim Windows installer (the one Settings links to) defaults to Program
# Files and does not touch PATH; macOS GUI apps never see the Homebrew PATH
# a terminal has. VH308 had tesseract.exe in Program Files the whole time
# the app reported it missing (2026-09-02).
def _tesseract_candidates(windows: bool = os.name == "nt") -> list[Path]:
    out: list[Path] = []
    if windows:
        for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
            base = os.environ.get(var)
            if base:
                out.append(Path(base) / "Tesseract-OCR" / "tesseract.exe")
        local = os.environ.get("LOCALAPPDATA")
        if local:
            out.append(Path(local) / "Programs" / "Tesseract-OCR" / "tesseract.exe")
    else:
        out += [
            Path("/opt/homebrew/bin/tesseract"),
            Path("/usr/local/bin/tesseract"),
            Path("/opt/local/bin/tesseract"),
        ]
    return out


def tesseract_cmd() -> Optional[str]:
    """Path to the tesseract binary: PATH first, then the stock install
    locations. None when nothing is found."""
    found = shutil.which("tesseract")
    if found:
        return found
    for cand in _tesseract_candidates():
        if cand.is_file():
            return str(cand)
    return None


def _probe_tesseract() -> dict:
    cmd = tesseract_cmd()
    if cmd is None:
        return {"available": False, "version": None, "languages": [], "path": None}
    version = None
    languages: list[str] = []
    try:
        out = subprocess.run(
            [cmd, "--version"], capture_output=True, text=True, timeout=10
        )
        first = (out.stdout or out.stderr or "").strip().splitlines()
        if first:
            m = re.match(r"tesseract\s+v?([\d.]+)", first[0])
            if m:
                version = m.group(1)
    except (OSError, subprocess.TimeoutExpired):
        pass
    try:
        out = subprocess.run(
            [cmd, "--list-langs"], capture_output=True, text=True, timeout=10
        )
        for line in (out.stdout or "").splitlines():
            line = line.strip()
            # The header ("List of available languages in ...") goes to
            # stdout on some builds; skip it and anything non-lang-like.
            if line and not line.lower().startswith("list of") and " " not in line:
                languages.append(line)
    except (OSError, subprocess.TimeoutExpired):
        pass
    return {"available": True, "version": version, "languages": languages, "path": cmd}


def _poppler_available() -> bool:
    """PDF rasterization needs both pdftoppm and pdfinfo (poppler-utils)."""
    return shutil.which("pdftoppm") is not None and shutil.which("pdfinfo") is not None


def tesseract_available() -> bool:
    return tesseract_info()["available"]


def poppler_available() -> bool:
    return tesseract_info()["poppler"]


def ocr_language() -> Optional[str]:
    """Pick the Tesseract language string: eng when available, else any
    allowlisted intersection. None when nothing usable is installed."""
    installed = set(tesseract_info()["languages"])
    usable = installed & ALLOWED_LANGS
    if not usable:
        return None
    return "eng" if "eng" in usable else "+".join(sorted(usable))


# ---------------------------------------------------------------------------
# Tesseract invocation — direct subprocess, no wrapper package
# ---------------------------------------------------------------------------


def tesseract_env() -> dict[str, str]:
    """The environment every OCR run starts Tesseract with: one thread.

    Tesseract is built with OpenMP and starts a thread per core. Several runs
    at once then fight over the same cores, and on a small server three
    receipts could each pass OCR_TIMEOUT_SECONDS. Its own FAQ gives one
    thread as the way to run several at once, and one receipt alone reads no
    slower. Not a setting: more threads gain nothing on a page this size.
    """
    return {**os.environ, "OMP_THREAD_LIMIT": "1"}


def ocr_image_bytes(data: bytes, lang: Optional[str] = None) -> str:
    """OCR raw image bytes via `tesseract stdin stdout`.

    Tesseract reads the image from stdin and writes the extracted text to
    stdout; leptonica decodes PNG/JPEG/WebP/TIFF natively, so no image
    library is needed on the Python side. Raises OCRRuntimeError on any
    failure (nonzero exit, timeout, missing binary).
    """
    cmd = [tesseract_cmd() or "tesseract", "stdin", "stdout", "--psm", "3"]
    if lang:
        cmd += ["-l", lang]
    try:
        proc = subprocess.run(
            cmd,
            input=data,
            capture_output=True,
            timeout=OCR_TIMEOUT_SECONDS,
            env=tesseract_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise OCRRuntimeError(
            f"Tesseract timed out after {OCR_TIMEOUT_SECONDS}s"
        ) from exc
    except OSError as exc:
        raise OCRRuntimeError(f"Could not run tesseract: {exc}") from exc
    if proc.returncode != 0:
        stderr = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise OCRRuntimeError(
            f"Tesseract failed (exit {proc.returncode})"
            + (f": {stderr[:300]}" if stderr else "")
        )
    return (proc.stdout or b"").decode("utf-8", errors="replace")


def ocr_image_words(data: bytes, lang: Optional[str] = None):
    """OCR raw image bytes via `tesseract stdin stdout tsv`.

    Returns (text, words): `text` reconstructed from the TSV word rows
    (line-faithful — the deterministic parsers are line-based), `words` a
    list of {text, left, top, width, height, conf} dicts for the v2
    canvas. One subprocess call serves both. Raises OCRRuntimeError like
    ocr_image_bytes.
    """
    cmd = [tesseract_cmd() or "tesseract", "stdin", "stdout", "--psm", "3"]
    if lang:
        cmd += ["-l", lang]
    cmd += ["tsv"]
    try:
        proc = subprocess.run(
            cmd,
            input=data,
            capture_output=True,
            timeout=OCR_TIMEOUT_SECONDS,
            env=tesseract_env(),
        )
    except subprocess.TimeoutExpired as exc:
        raise OCRRuntimeError(
            f"Tesseract timed out after {OCR_TIMEOUT_SECONDS}s"
        ) from exc
    except OSError as exc:
        raise OCRRuntimeError(f"Could not run tesseract: {exc}") from exc
    if proc.returncode != 0:
        stderr = (proc.stderr or b"").decode("utf-8", errors="replace").strip()
        raise OCRRuntimeError(
            f"Tesseract failed (exit {proc.returncode})"
            + (f": {stderr[:300]}" if stderr else "")
        )
    tsv = (proc.stdout or b"").decode("utf-8", errors="replace")
    return _parse_tesseract_tsv(tsv)


def _parse_tesseract_tsv(tsv: str):
    """TSV rows -> (reconstructed_text, word dicts).

    Columns: level page block par line word left top width height conf text.
    Word rows are level 5; lines break on (block, par, line) changes; a
    paragraph change inserts a blank line so multi-block receipts keep
    their visual grouping for the line-based parsers.
    """
    words: list[dict] = []
    lines: list[str] = []
    current_key = None
    current_words: list[str] = []
    for row in tsv.splitlines()[1:]:
        cols = row.split("\t")
        if len(cols) < 12:
            continue
        try:
            level = int(cols[0])
        except ValueError:
            continue
        if level != 5:
            continue
        text = cols[11]
        if not text.strip():
            continue
        try:
            left, top, width, height = (int(c) for c in cols[6:10])
            conf = float(cols[10])
        except ValueError:
            left = top = width = height = 0
            conf = -1.0
        key = (cols[2], cols[3], cols[4])  # block, par, line
        if key != current_key:
            if current_words:
                lines.append(" ".join(current_words))
            if current_key is not None and cols[2:4] != list(current_key[:2]):
                lines.append("")  # block/par boundary -> blank line
            current_key = key
            current_words = []
        current_words.append(text)
        words.append(
            {
                "text": text,
                "left": left,
                "top": top,
                "width": width,
                "height": height,
                "conf": conf,
            }
        )
    if current_words:
        lines.append(" ".join(current_words))
    return "\n".join(lines), words


# The most a small page image is enlarged by before reading (an image 113
# pixels tall or more gets the factor it always did).
MAX_UPSCALE_FACTOR = 16


def preprocess_page(data: bytes):
    """Full-page enhancement before tesseract: grayscale -> upscale toward
    ~1800px height -> autocontrast -> binarize. Returns (png_bytes, factor)
    where factor is the integer upscale (word boxes divide by it to return
    to the original image's coordinate space).

    Measured on 39 real-world SROIE receipts: total-field extraction went
    10% -> 33% with this pass. Applied on the tesseract path only — the
    platform-native engines handle photographic input themselves. Falls
    back to the raw bytes on any decode problem (tesseract then reports
    its own error).

    An image with more pixels than upload_limits.MAX_IMAGE_PIXELS is not
    decoded and not handed on: OCRRuntimeError says so. The enlargement is
    held to MAX_UPSCALE_FACTOR and upload_limits.MAX_ENLARGED_PIXELS, so a
    small or oddly shaped image is enlarged less, never refused.
    """
    from app.services import upload_limits

    try:
        import io as _io

        from PIL import Image, ImageOps

        img = upload_limits.open_image(data, upload_limits.SCAN_IMAGE_FORMATS)
        img.load()
        img = ImageOps.exif_transpose(img).convert("L")
        factor = 1
        if img.height < 1800:
            factor = upload_limits.enlargement(
                img.width, img.height, round(1800 / img.height), MAX_UPSCALE_FACTOR
            )
        if factor > 1:
            img = img.resize((img.width * factor, img.height * factor), Image.LANCZOS)
        img = ImageOps.autocontrast(img, cutoff=1)
        img = img.point(lambda p: 255 if p > 140 else 0)
        out = _io.BytesIO()
        img.save(out, format="PNG")
        return out.getvalue(), factor
    except upload_limits.ImageTooLarge as exc:
        raise OCRRuntimeError(str(exc)) from exc
    except Exception:
        return data, 1


# ---------------------------------------------------------------------------
# PDF handling — page 1 only (spec §3); renderers live in pdf_raster.py
# ---------------------------------------------------------------------------


def rasterize_pdf(data: bytes, dpi: int = PDF_DPI):
    """Rasterize PDF page 1 to PNG bytes. Returns (png_bytes, page_count).

    Natively on Windows (Windows.Data.Pdf) and macOS (Quartz) — nothing to
    install — with poppler-utils as the fallback and the Linux path
    (app/services/pdf_raster.py, issue #116). Raises ValueError with a
    per-platform message when nothing can render here."""
    from app.services import pdf_raster

    return pdf_raster.rasterize(data, dpi, poppler_ok=poppler_available())


# ---------------------------------------------------------------------------
# Deterministic parsers — raw OCR text → structured fields
# ---------------------------------------------------------------------------

_MONTH_NAMES: dict[str, int] = {}
for _num, _names in enumerate(
    [
        ["Jan", "January"],
        ["Feb", "February"],
        ["Mar", "March"],
        ["Apr", "April"],
        ["May"],
        ["Jun", "June"],
        ["Jul", "July"],
        ["Aug", "August"],
        ["Sep", "Sept", "September"],
        ["Oct", "October"],
        ["Nov", "November"],
        ["Dec", "December"],
    ],
    start=1,
):
    for _n in _names:
        _MONTH_NAMES[_n.lower()] = _num

# A currency amount: optional $, thousands separators, exactly two decimals.
# The (?!\s*%) guard stops a percentage like "(7.25%)" being read as an
# amount on a tax line.
# Two decimals exactly: "7.000 %" (Walmart's tax-RATE line) must not read
# as 7.00 — a third decimal or a trailing % marks a rate, not money.
_AMOUNT_RE = re.compile(r"\$?\s?\d{1,3}(?:,\d{3})*\.\d{2}(?!\d|\s*%)")

# "total" as OCR actually renders it — Tesseract on real thermal receipts
# gives "Tatal", "Totel", "Tota!" (corpus eval, 2026-09-02).  \b keeps
# "Subtotal" from matching; "TotalGST"/"TotalQty" (no space) are caught by
# the exclude pattern below.
_TOTAL_WORD = r"t[oae0]t[aeo][l!1\]](?![a-z])"
_TOTAL_ANCHOR_RE = re.compile(
    rf"\b(?:grand\s+)?{_TOTAL_WORD}|\bamount\s+due\b|\bbalance\s+due\b",
    re.IGNORECASE,
)
# A "total" line that is definitely the grand total, not a running one:
# tax-inclusive totals, amount/balance due, payable.  GST/VAT receipts
# print "Total (Excluding GST)" *before* "Total (Inclusive of GST)", so
# first-anchor-wins picked the pre-tax figure on 11/20 real receipts.
_TOTAL_STRONG_RE = re.compile(
    r"grand\s*total|incl(?:usive|uding|\.)?\b|\bamount\s+due\b|\bbalance\s+due\b"
    r"|total\s+due\b|total\s+payable\b|amount\s+payable\b|net\s+total\b",
    re.IGNORECASE,
)
# A "total" line that is NOT the grand total: pre-tax totals, subtotals,
# item/quantity counts, the tax line itself ("Total GST"), summary tables.
_TOTAL_EXCLUDE_RE = re.compile(
    r"excl(?:uding|usive|\.)?\b|exc[il1]d|before\s+tax|pre-?tax|sub\s*-?\s*total"
    r"|total\s*(?:gst|vat|hst|pst|tax|sales\s+tax)\b"
    r"|total\s*[qog0][t1l][yv]\b|total\s*(?:items?|units?|pcs|pieces|savings?|discount)"
    r"|tax\s*code|tax\s*\(",
    re.IGNORECASE,
)
# When an anchor's amount sits on the NEXT line (WinRT splits "TOTAL" /
# "49.13"; some printers do too) that line must be *only* an amount.
# Without this, a column header "Description Qty U.price Total TAX" swallowed
# the first line item as the total/tax.
_AMOUNT_ONLY_LINE_RE = re.compile(
    r"^[\s$(:;.,\-–|]*\d{1,3}(?:,\d{3})*\.\d{2}[\s)|]*[A-Za-z]{0,2}\s*$"
)

# Lenient amount for anchor lines only: OCR drops or displaces the decimal
# point on thermal prints ("Total Incl. of GST 7 00", "Total _ 140. 00").
# Used only when the line has no properly-formed amount.
_LOOSE_AMOUNT_RE = re.compile(
    r"(?<![\d.])(\d{1,3}(?:,\d{3})*)\s?[.\s]\s?(\d{2})(?![\d.]|\s*%)"
)

_TAX_ANCHOR_RE = re.compile(
    r"\b(?:total\s*)?(?:tax|gst|vat|hst|pst|qst)\b", re.IGNORECASE
)
# The one TOTAL line that *is* the tax: "Total GST 8.40" / "TotalTax".
_TAX_TOTAL_LINE_RE = re.compile(r"total\s*(?:gst|vat|hst|pst|qst|tax)\b", re.IGNORECASE)
_TAX_EXCLUDE_RE = re.compile(
    r"tax\s+(?:included|free|exempt)|no\s+tax|tax\s*(?:-|–)?\s*exempt"
    # headers / labels that mention tax but carry no tax amount
    r"|tax\s+(?:invoice|receipt|code|summary|id|reg|no\b)"
    r"|gst\s*(?:id|reg|no\b|summary|tin)|vat\s*(?:reg|no\b|number|id)"
    r"|\bqty\b|\bprice\b|description|amount\s*\("
    # tax-inclusive / tax-exclusive TOTAL lines belong to parse_total
    r"|incl(?:usive|uding|\.)?\b|excl(?:uding|usive|\.)?\b|exc[il1]d",
    re.IGNORECASE,
)
_SUBTOTAL_RE = re.compile(
    rf"sub\s*-?\s*total|\b{_TOTAL_WORD}[^\n]{{0,12}}\(?\s*(?:excl|exc[il1]d|before\s+tax|pre-?tax)",
    re.IGNORECASE,
)


def _valid_date(y: int, m: int, d: int) -> bool:
    if m < 1 or m > 12 or d < 1 or y < 1900 or y > 2100:
        return False
    return d <= monthrange(y, m)[1]


def _amounts_in_line(line: str) -> list[str]:
    """Currency amounts on one line, normalized to plain decimal strings."""
    return [_normalize_amount(m.group()) for m in _AMOUNT_RE.finditer(line)]


def _normalize_amount(raw: str) -> str:
    """'$1,234.56' → '1234.56'. Keeps raw on parse failure (parser marks
    confidence low and the operator reviews anyway)."""
    cleaned = raw.replace("$", "").replace(",", "").strip()
    try:
        return f"{Decimal(cleaned):.2f}"
    except InvalidOperation:
        return cleaned


def _largest_amount(text: str) -> Optional[str]:
    best: Optional[tuple[Decimal, str]] = None
    for line in text.splitlines():
        for m in _AMOUNT_RE.finditer(line):
            cleaned = m.group().replace("$", "").replace(",", "").strip()
            try:
                val = Decimal(cleaned)
            except InvalidOperation:
                continue
            if best is None or val > best[0]:
                best = (val, f"{val:.2f}")
    return best[1] if best else None


def _numeric_date(line: str) -> Optional[str]:
    """Any numeric triplet with one consistent separator: 2018-02-14,
    02/14/2018, 14-02-2018, 14.02.18. US ordering (MM/DD) wins when both
    readings are valid dates; day-first is the fallback that rescues
    "14-02-2018" (SkyTech hardware lap — the raw string landed in the
    form and the date input refused it)."""
    m = re.search(r"\b(\d{1,4})([-/.])(\d{1,2})\2(\d{2,4})\b", line)
    if not m:
        return None
    a, b, c = int(m.group(1)), int(m.group(3)), int(m.group(4))
    if len(m.group(1)) == 4:
        candidates = [(a, b, c)]  # YYYY-MM-DD
    else:
        if len(m.group(4)) not in (2, 4):
            return None
        y = c + 2000 if c < 100 else c
        candidates = [(y, a, b), (y, b, a)]  # MM-DD-YYYY, then DD-MM-YYYY
    for y, mo, d in candidates:
        if _valid_date(y, mo, d):
            return f"{y:04d}-{mo:02d}-{d:02d}"
    return None


# A date that is not the purchase date: return-policy windows ("purchases
# made on or after 9/15/2020" — Whole Foods, US corpus), validity/expiry
# lines, promotions.  Such a line is skipped even when it is the first
# date on the receipt; the transaction date usually sits near the total or
# at the very bottom on US register tape.
_DATE_SKIP_RE = re.compile(
    r"on\s+or\s+(?:after|before)|\breturns?\b|\brefunds?\b|\bexchanges?\b"
    r"|valid\s+(?:thru|through|until|till|from)|\bexpir|\bexp\.?\s*date"
    r"|\boffer\b|\bcoupon|\bsurvey|\bsweepstakes|\bpromotion",
    re.IGNORECASE,
)


def parse_date(text: str) -> Optional[str]:
    """First parseable date in the text (receipts print the purchase date
    near the top), US-first ordering, ISO YYYY-MM-DD out.  Lines that
    talk about a return window, validity or a promotion are skipped."""
    for line in text.splitlines():
        line = line.strip()
        if _DATE_SKIP_RE.search(line):
            continue
        iso = _numeric_date(line)
        if iso:
            return iso
        # "Aug 14, 2026" / "Aug 14 2026"
        m = re.search(r"\b([A-Za-z]{3,9})\s+(\d{1,2}),?\s+(\d{4})\b", line)
        if m and m.group(1).lower() in _MONTH_NAMES:
            mo = _MONTH_NAMES[m.group(1).lower()]
            d, y = int(m.group(2)), int(m.group(3))
            if _valid_date(y, mo, d):
                return f"{y:04d}-{mo:02d}-{d:02d}"
        # "14 Aug 2026", "28 Mar 18", "05-JAN-2017", "02/JAN/2017"
        m = re.search(r"\b(\d{1,2})[\s/-]+([A-Za-z]{3,9})[\s/-]+(\d{2,4})\b", line)
        if m and m.group(2).lower() in _MONTH_NAMES and len(m.group(3)) in (2, 4):
            d, mo, y = (
                int(m.group(1)),
                _MONTH_NAMES[m.group(2).lower()],
                int(m.group(3)),
            )
            if y < 100:
                y += 2000
            if _valid_date(y, mo, d):
                return f"{y:04d}-{mo:02d}-{d:02d}"
    return None


def _anchored_amounts(lines: list[str], i: int) -> list[str]:
    """Amounts on anchor line i, or on the next amount-only line (≤2 ahead,
    never past the last line — an anchor as the final OCR line with nothing
    after it crashed here; found by corpus eval)."""
    amounts = _amounts_in_line(lines[i])
    if not amounts:
        amounts = [
            _normalize_amount(f"{m.group(1)}.{m.group(2)}")
            for m in _LOOSE_AMOUNT_RE.finditer(lines[i])
        ]
    j = i
    while not amounts and j < min(i + 2, len(lines) - 1):
        j += 1
        if _AMOUNT_ONLY_LINE_RE.match(lines[j]):
            amounts = _amounts_in_line(lines[j])
        elif lines[j].strip():
            break  # a real line of other content — the anchor had no amount
    return amounts


def parse_total(text: str) -> tuple[Optional[str], str]:
    """(total, confidence) — anchor-first per spec §5.4, but *which* anchor
    matters on real receipts (SROIE corpus eval, 2026-09-02):

    * strong anchors (tax-inclusive total, grand total, amount/balance due,
      payable) win outright — the last one, since "Total: 102.39" is
      routinely followed by the post-rounding "Total 102.40";
    * excluded anchors (pre-tax totals, subtotals, Total Qty, Total GST,
      GST-summary tables) are never the grand total;
    * otherwise the last plain TOTAL line, preferring one with a single
      amount over a summary row with several.

    Zero amounts are skipped ("Balance Due 0.00" after payment).  No usable
    anchor → the largest currency amount, low confidence."""
    lines = text.splitlines()
    strong: list[str] = []
    plain: list[tuple[str, int]] = []
    for i, line in enumerate(lines):
        if not _TOTAL_ANCHOR_RE.search(line):
            continue
        if _TOTAL_EXCLUDE_RE.search(line) and not _TOTAL_STRONG_RE.search(line):
            continue
        amounts = [a for a in _anchored_amounts(lines, i) if _is_positive(a)]
        if not amounts:
            continue
        if _TOTAL_STRONG_RE.search(line):
            strong.append(amounts[0])
        else:
            plain.append((amounts[0], len(amounts)))
    if strong:
        return strong[-1], "high"
    if plain:
        singles = [a for a, n in plain if n == 1]
        return (singles[-1] if singles else plain[-1][0]), "high"
    fallback = _largest_amount(text)
    return (fallback, "low") if fallback else (None, "missing")


def _smallest(amounts: list[str]) -> str:
    try:
        return min(amounts, key=Decimal)
    except InvalidOperation:
        return amounts[0]


def _is_positive(amount: str) -> bool:
    try:
        return Decimal(amount) > 0
    except InvalidOperation:
        return False


def parse_tax(text: str) -> tuple[Optional[str], Optional[str]]:
    """(tax, subtotal) — anchored lines, tax-included/exempt excluded.

    Tax anchors cover TAX plus GST/VAT/HST/PST/QST; header-ish lines ("Tax
    Invoice", "GST ID", "Tax Code % Amt Tax", column headers) and the
    tax-inclusive/-exclusive TOTAL lines are skipped — those belong to
    parse_total.  Subtotal anchors: "Subtotal", "Sub Total", and the GST
    receipt form "Total (Excluding GST)".

    Like parse_total, an anchor's amount may sit on the next line — the
    WinRT engine in particular splits "TAX 6.25%" and "2.89" into separate
    lines (seen on the VH308 hardware lap) — but only an amount-only line
    counts (see _anchored_amounts)."""
    lines = text.splitlines()
    tax: Optional[str] = None
    subtotal: Optional[str] = None
    for i, line in enumerate(lines):
        if subtotal is None and _SUBTOTAL_RE.search(line):
            amounts = _anchored_amounts(lines, i)
            subtotal = amounts[0] if amounts else None
            continue
        if tax is None and _TAX_ANCHOR_RE.search(line):
            if _TOTAL_ANCHOR_RE.search(line) and not _TAX_TOTAL_LINE_RE.search(line):
                continue  # a TOTAL line that mentions GST/tax — parse_total's job
            if not _TAX_EXCLUDE_RE.search(line):
                amounts = _anchored_amounts(lines, i)
                # "SR 6% 69.15 4.18" — tax is always smaller than its base
                tax = _smallest(amounts) if amounts else None
    return tax, subtotal


def _looks_like_words(line: str) -> bool:
    """True when a line is mostly letters — at least 5 letters, letters make
    up 70%+ of its non-space characters, and at least two tokens carry two
    or more letters.  Logo/edge noise ("0) y BO3Z0ly", "—  ByBOlOtd") fails."""
    compact = re.sub(r"\s+", "", line)
    letters = sum(ch.isalpha() for ch in compact)
    wordy = sum(1 for tok in line.split() if sum(ch.isalpha() for ch in tok) >= 2)
    return letters >= 5 and letters / max(len(compact), 1) >= 0.7 and wordy >= 2


def parse_merchant(text: str) -> tuple[Optional[str], str]:
    """(merchant, confidence) — the first non-empty line that looks like a
    name (2+ words, no currency amount, no date/phone/pure-number line).
    First-line-of-receipt hits are high-confidence; later hits low."""
    for idx, line in enumerate(ln.strip() for ln in text.splitlines()):
        if not line or len(line.split()) < 2:
            continue
        if _AMOUNT_RE.search(line):
            continue  # a totals/price line, not a merchant name
        if re.search(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", line):
            continue
        if re.search(r"\(\d{3}\)\s?\d{3}[-.\s]\d{4}", line):
            continue  # phone number
        if re.match(r"^[\d\s.,#-]+$", line):
            continue  # pure number / address number
        if not _looks_like_words(line):
            continue  # OCR noise from a logo / torn edge ("0) y BO3Z0ly")
        return line[:60], ("high" if idx == 0 else "low")
    return None, "missing"


_REF_LABEL_RE = re.compile(
    r"\b(?:invoice|inv|receipt|rcpt|reference|ref|bill|order|ticket|"
    r"transaction|trans|txn|doc(?:ument)?|check|chk|slip)\b\.?\s*"
    r"(?:no|num|number|id|#)?\.?\s*[:#.]?\s*"
    r"([A-Za-z0-9][A-Za-z0-9/-]{1,24})",
    re.I,
)
# Lines whose number is something else: a tax registration, a phone, a
# table/terminal id. "GST Reg No: 001234" must not become the bill number.
_REF_SKIP_RE = re.compile(
    r"\b(?:reg|gst|vat|tin|ssm|tax\s*id|tel|phone|fax|table|pax|terminal|"
    r"cashier|company|co\.?\s*no|roc|pos\s*id|card|acct|account)\b",
    re.I,
)


# Walmart's transaction code: "TC# 3041 7466 0669 7952 272" — the number
# printed under the barcode that identifies the receipt (returns, Walmart
# Pay lookups).  Spaced groups, so it needs its own pattern.
_TC_RE = re.compile(r"\bTC\s*#?\s*[:.]?\s*((?:\d{3,4}\s+){2,6}\d{2,4}|\d{12,24})\b")
# The card terminal's own block: "REF # 712400283994" next to "APPR CODE",
# "NETWORK ID", "TERMINAL #" is the authorization reference, not the
# receipt number (Walmart, US corpus).
_CARD_BLOCK_RE = re.compile(
    r"appr(?:oval)?\.?\s*code|auth(?:orization)?\.?\s*(?:code|no|#)|network\s*id"
    r"|terminal\s*#|\baid\s*:|\bmid\s*:|\btid\s*:|entry\s+method|chip\s+read",
    re.I,
)
_REF_LABEL_ONLY_RE = re.compile(r"\bref(?:erence)?\b", re.I)


def parse_reference(text: str) -> Optional[str]:
    """The vendor's own document number ("Invoice No: 7011", "Receipt #
    A-1187") — what goes in Bill # / Reference so the same receipt can't
    be entered twice. Labeled numbers only: a bare digit run is as likely
    a registration or phone number."""
    lines = [ln.strip() for ln in text.splitlines()]
    for line in lines:
        m = _TC_RE.search(line)
        if m:
            return re.sub(r"\s+", " ", m.group(1))[:40]
    for i, line in enumerate(lines):
        m = _REF_LABEL_RE.search(line) if line else None
        if not m:
            continue
        # A lookalike label ("Reg No", "Tel") only disqualifies the number
        # it introduces — "INV No.: 593101 Pax(s): 2" is still an invoice.
        if _REF_SKIP_RE.search(line[: m.start()]):
            continue
        if _REF_LABEL_ONLY_RE.match(line[m.start() :]) and any(
            _CARD_BLOCK_RE.search(lines[j])
            for j in range(max(0, i - 2), min(len(lines), i + 3))
        ):
            continue  # the card terminal's auth reference, not the receipt
        token = m.group(1).rstrip("/-")
        if not re.search(r"\d", token) or len(token) < 2:
            continue
        if re.match(r"^\d{1,2}/\d{1,2}(?:/\d{2,4})?$", token):
            continue  # a date after "Receipt" — not a number
        if token.lower() in ("no", "num", "number", "id"):
            continue
        return token[:40]
    return None


def extract_receipt(text: str) -> dict:
    """Run every parser and assemble the extraction result + partial flags."""
    merchant_value, merchant_conf = parse_merchant(text)
    total, total_conf = parse_total(text)
    tax, subtotal = parse_tax(text)

    reasons: list[str] = []
    # A "total" that equals the subtotal is the pre-tax figure (GST/VAT
    # receipts print several TOTAL lines); when the tax is known, the real
    # total is their sum — offered at low confidence so the operator checks.
    if (
        total is not None
        and subtotal is not None
        and tax is not None
        and total == subtotal
    ):
        try:
            total = f"{Decimal(subtotal) + Decimal(tax):.2f}"
            total_conf = "low"
        except InvalidOperation:
            pass
    if total is None:
        reasons.append("total not detected")
    elif total_conf == "low":
        reasons.append("total is low-confidence — verify the amount")
    if merchant_value is None:
        reasons.append("merchant not detected")
    # Date-missing is reported by the route (it applies the today default).

    return {
        "merchant": {"value": merchant_value, "confidence": merchant_conf},
        "date": parse_date(text),
        "total": total,
        "total_confidence": total_conf,
        "subtotal": subtotal,
        "tax": tax,
        "tax_detected": tax is not None,
        "reference": parse_reference(text),
        "partial_reasons": reasons,
    }


# ---------------------------------------------------------------------------
# Intake bucket — pending scans awaiting attachment to a saved document.
# Each is a row of the company's own stored files (kind receipt_scan),
# addressed by a random 32-hex id until it is attached. They expire after
# 72h and are evicted oldest-first past 500 scans / 1 GB. They used to be
# files in an intake folder every company on a desktop install shared: every
# company's dashboard listed every company's pending receipts, and a backup
# carried none of them.
# ---------------------------------------------------------------------------


def _aware(dt: datetime | None) -> datetime:
    """SQLite hands a stored UTC time back without its zone."""
    if dt is None:
        return datetime.now(timezone.utc)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _pending(db):
    return db.query(StoredFile).filter(StoredFile.kind == KIND_RECEIPT_SCAN)


def _age_hours(row: StoredFile, now: datetime) -> float:
    return (now - _aware(row.created_at)).total_seconds() / 3600


def save_intake(
    db, data: bytes, original_filename: str, mime_type: str, *, owner=None
) -> str:
    """Store a scan; returns the intake id. Sweeps expired entries first.
    Commits."""
    sweep_intake(db, incoming=len(data))
    intake_id = uuid4().hex
    row = file_store.store(
        db,
        KIND_RECEIPT_SCAN,
        data,
        Path(original_filename or "receipt").name,
        mime_type,
        token=intake_id,
    )
    if owner is not None:
        row.scan_owner = owner
        row.scan_state = "waiting"
    db.commit()
    return intake_id


def visible_intakes(db):
    # Only the original unowned scans retain the old company-wide visibility.
    return _pending(db).filter(
        (StoredFile.scan_owner == db.info.get("scan_owner"))
        | StoredFile.scan_owner.is_(None)
    )


def intake_file(db, intake_id: str) -> Optional[StoredFile]:
    """The unexpired pending scan with this id (bytes not loaded), or None.
    An expired one is deleted on the way (and committed)."""
    if not _INTAKE_ID_RE.fullmatch(intake_id or ""):
        return None
    row = visible_intakes(db).filter(StoredFile.token == intake_id).first()
    if row is None:
        return None
    if _age_hours(row, datetime.now(timezone.utc)) > INTAKE_TTL_HOURS:
        db.delete(row)
        db.commit()
        return None
    return row


def get_intake(db, intake_id: str) -> Optional[dict]:
    """Load an unexpired intake with its file bytes, or None."""
    row = intake_file(db, intake_id)
    if row is None:
        return None
    data = file_store.read_data(db, row.id)
    if data is None:
        return None
    return {
        "intake_id": intake_id,
        "original_filename": row.original_name,
        "mime_type": row.content_type,
        "size": row.size,
        "created_at": _aware(row.created_at).isoformat(timespec="seconds"),
        "data": data,
    }


def delete_intake(db, intake_id: str) -> None:
    """Discard a pending scan, bytes and all. Idempotent. Commits."""
    if not _INTAKE_ID_RE.fullmatch(intake_id or ""):
        return
    for row in visible_intakes(db).filter(StoredFile.token == intake_id).all():
        if row.scan_state in ("waiting", "scanning"):
            continue
        db.delete(row)
    db.commit()


def _result_merchant(row: StoredFile) -> Optional[str]:
    if row.scan_state != "read" or not row.scan_result:
        return None
    try:
        import json

        data = json.loads(row.scan_result)
        merchant = (data.get("merchant") or {}).get("value")
        return str(merchant) if merchant else None
    except Exception:
        return None


def list_intake(db) -> list[dict]:
    """Unexpired intake entries (newest first): {intake_id, original_filename,
    state, merchant, created_at, age_hours}. Used by Receipts to Review."""
    from app.services import receipt_queue

    now = datetime.now(timezone.utc)
    out = []
    rows = visible_intakes(db).order_by(
        StoredFile.created_at.desc(), StoredFile.id.desc()
    )
    for row in rows.all():
        age_h = _age_hours(row, now)
        if age_h > INTAKE_TTL_HOURS:
            continue
        if row.scan_state == "scanning":
            receipt_queue.recover(db, row)
        out.append(
            {
                "intake_id": row.token,
                "original_filename": row.original_name or "",
                "state": row.scan_state,
                "merchant": _result_merchant(row),
                "created_at": _aware(row.created_at).isoformat(timespec="seconds"),
                "age_hours": age_h,
            }
        )
    return out


class IntakeFull(Exception):
    """All remaining space is in use by active scans."""


def sweep_intake(db, *, incoming=None) -> int:
    """Expire >72h-old intakes, then enforce the count / byte caps. Returns
    how many were removed. Opportunistic: called on each save. The caller
    commits (save_intake does)."""
    now = datetime.now(timezone.utc)
    removed = 0
    kept = []
    for row in _pending(db).order_by(StoredFile.created_at, StoredFile.id).all():
        if _age_hours(row, now) > INTAKE_TTL_HOURS:
            db.delete(row)
            removed += 1
        else:
            kept.append(row)
    # Caps (evict oldest first)
    total = sum(row.size or 0 for row in kept) + (incoming or 0)
    count = len(kept) + int(incoming is not None)
    for row in kept:
        if count <= INTAKE_MAX_FILES and total <= INTAKE_MAX_BYTES:
            break
        if row.scan_state in ("waiting", "scanning"):
            continue
        count -= 1
        total -= row.size or 0
        db.delete(row)
        removed += 1
    if count > INTAKE_MAX_FILES or total > INTAKE_MAX_BYTES:
        raise IntakeFull
    if removed:
        db.flush()
    return removed
