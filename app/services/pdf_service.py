# ============================================================================
# PDF generation — WeasyPrint + Jinja2 templates.
# ============================================================================

import calendar
import re
import unicodedata
from contextvars import ContextVar
from decimal import ROUND_FLOOR, Decimal
from pathlib import Path
from typing import NamedTuple

from jinja2 import Environment, Template, pass_context

from app import EDITION_NAME, EDITION_YEAR
from app.services import local_templates

TEMPLATE_DIR = Path(__file__).parent.parent / "templates"

# ----------------------------------------------------------------------------
# Long words on a printed page (app/templates/_print_text.html has the rule).
#
# A word longer than the room it has broke nothing and bent everything: one
# tracking address in a line's description took the Qty, Rate and Amount
# columns and the totals off the paper, a long payer on a deposit slip took
# its Amount column, a reference on a giving statement its running total.
# Every word of LONG_WORD characters or more on a printed page is now set in
# a <span class="long-word">, which may break at any character, so it never
# holds a column, a flex row or a box wider than the page gives it. Shorter
# words are as they were: they break between words only, and inside when
# one alone is wider than its line. A count of characters is not a width
# (nineteen W's are wider than twenty ordinary letters), so a table's
# columns are kept by widths, not by this: the description asks for none
# of its own, and a column of short text is as wide as its text up to the
# most its template gives it (``_own_width``, and _print_text.html).
#
# It is done to the page once it is drawn, not in each template, so no
# field can be missed: Template.render() of this environment answers the
# page with its long words wrapped, when the page takes the rule in (a
# printed template; an email's body or a web page does not, and is not
# touched). Only text is read: never a tag, an attribute, a style sheet or
# a title.
#
# overflow-wrap: anywhere on a whole cell would do the same, but WeasyPrint
# measures such a cell one character at a time against all of its text: a
# 1,200-character description took six seconds to lay out, and it is laid
# out up to four times. A word in its own element is measured alone, and a
# word longer than any line (LONG_WORD_WHOLE) is set in short pieces with a
# place to break between them, so a run of a thousand characters costs no
# more than a thousand characters of words. Such a word's lines end at a
# piece's end, a few characters short of the column's edge, and a long last
# line cut in two (choose_last_line) is cut where a piece starts, so its
# two parts are set as the whole was. A piece is of whole letters: a mark
# stays with its letter and a joined emoji in one (``_letters``), so text
# written without spaces (Thai) is shaped in pieces as it is whole.
# ----------------------------------------------------------------------------
LONG_WORD = 20
# up to this long, a word is one piece (it may fit a line): it moves to the
# next line whole when it fits there, and breaks only where its line ends
LONG_WORD_WHOLE = 100
_LONG_WORD_PIECE = 10
_PRINT_RULE = ".long-word {"
_TAG = re.compile(r"(<[^>]+>)")
# a word's characters, a character reference (&amp;) counted as one
_CHAR = re.compile(r"&[#\w]+;|\S")
_RAW_TEXT = ("style", "script", "title", "svg")
_INLINE_END = re.compile(r"</(?:strong|b|em|i|u|a|small|span|label)\s*>", re.I)
_SPAN = '<span class="long-word">'
# Between two pieces, and before a long word that follows a label with no
# space ("<strong>Notes:</strong>word"): a place a line may break, with no
# width and no text. WeasyPrint sizes a word that follows an inline element
# on its line as unbreakable; after this it starts a line, as far as the
# measuring goes.
_GAP = '<span class="long-word-gap"></span>'


def _joins_back(char: str, before: str) -> bool:
    """Whether a character is set with the one before it, as one letter to
    the eye: a mark over or under its letter (an accent typed after it, a
    Thai vowel or tone mark, a keycap's box), a joiner and what it joins (a
    family is four people and three joiners), a skin tone, the second letter
    of a flag, a consonant after a virama. A piece of a long word never
    starts with one: apart from its letter a mark prints on a dotted circle,
    and a family prints as its members."""
    code = ord(char[0]) if len(char) == 1 else 0
    if not code or code < 0x300:
        return False
    if unicodedata.category(char) in ("Mn", "Mc", "Me"):
        return True
    if code in (0x200C, 0x200D, 0x0E33, 0x0EB3) or 0x1F3FB <= code <= 0x1F3FF:
        return True
    # the vowels and final consonants of a Korean syllable typed in parts,
    # and an emoji's tag letters
    if 0x1160 <= code <= 0x11FF or 0xE0020 <= code <= 0xE007F:
        return True
    if len(before) != 1:
        return False
    if before == "\u200d" or unicodedata.combining(before) == 9:
        return True
    return False


def _letters(chars: list) -> list:
    """A word's characters gathered as a reader counts them: each letter
    with its marks, each joined emoji and each flag as one."""
    out, flag = [], False
    for char in chars:
        pair = len(char) == 1 and 0x1F1E6 <= ord(char) <= 0x1F1FF
        if out and (_joins_back(char, out[-1][-1]) or (pair and flag)):
            out[-1].append(char)
            flag = False
        else:
            out.append([char])
            flag = pair
    return out


def _pieces(chars: list) -> list:
    """A word longer than any line as short pieces, each of whole letters
    (see ``_letters``) and of _LONG_WORD_PIECE characters or a few more."""
    pieces, piece = [], []
    for letter in _letters(chars):
        piece.extend(letter)
        if len(piece) >= _LONG_WORD_PIECE:
            pieces.append("".join(piece))
            piece = []
    if piece:
        pieces.append("".join(piece))
    return pieces


def _wrap_words(text: str, least: int, gap_first: bool = False) -> str:
    """One run of text (no tags in it) with every word of ``least``
    characters or more in a long-word span."""

    def wrap(match):
        chars = _CHAR.findall(match.group(0))
        if len(chars) < least:
            return match.group(0)
        whole = len(chars) <= LONG_WORD_WHOLE
        pieces = ["".join(chars)] if whole else _pieces(chars)
        made = _GAP.join(f"{_SPAN}{piece}</span>" for piece in pieces)
        return (_GAP if gap_first and match.start() == 0 else "") + made

    return re.sub(r"\S+", wrap, text)


def break_long_words(html: str, least: int = LONG_WORD) -> str:
    """``html`` with every word of ``least`` characters or more, in its
    text, set in a long-word span. What is already in one stays as it is."""
    out, raw, wrapped, last = [], None, 0, ""
    for part in _TAG.split(html):
        if part.startswith("<") and part.endswith(">"):
            name = re.match(r"</?\s*([\w-]+)", part)
            name = name.group(1).lower() if name else ""
            if raw:
                raw = None if part.startswith("</") and name == raw else raw
            elif name in _RAW_TEXT and not part.startswith("</"):
                raw = name
            elif part == _SPAN:
                wrapped += 1
            elif wrapped and name == "span":
                wrapped += -1 if part.startswith("</") else 1
            out.append(part)
            last = part
        elif raw or wrapped or not part.strip():
            out.append(part)
        else:
            out.append(_wrap_words(part, least, bool(_INLINE_END.fullmatch(last))))
    return "".join(out)


class _PrintedTemplate(Template):
    """A template of this environment: a printed page it renders has its
    long words set to break (see LONG_WORD)."""

    def render(self, *args, **kwargs):
        # A page is drawn from the company's settings with every credential
        # replaced, as an email is: a local template (#1235) is a file on
        # the server, and one that printed `company` would put a key on
        # paper.
        if isinstance(kwargs.get("company"), dict):
            from app.services.settings_service import redact_secrets

            kwargs["company"] = redact_secrets(kwargs["company"])
        # A reader donor identity is hidden from (#1969) is given the page
        # made from numbered names and empty address fields: the values are
        # changed before the template cuts or wraps them, where text cut
        # short by a column could no longer be recognized as a name. The
        # same values for everyone else.
        from app.services.donor_privacy import context_for_page

        if args:
            args, kwargs = (), dict(*args, **kwargs)
        kwargs = context_for_page(kwargs)
        token = _local_drawn.set([])
        try:
            html = super().render(*args, **kwargs)
            drawn = bool(_local_drawn.get())
        except Exception as exc:
            refusal = local_templates.render_failure(exc)
            if refusal is None:
                raise
            raise refusal from exc
        finally:
            _local_drawn.reset(token)
        html = break_long_words(html) if _PRINT_RULE in html else html
        return _guard_local_page(html) if drawn else html


# Local templates (#1235, app/services/local_templates.py). A page drawn by
# one (any part of it: the page, an include, a layout it extends) is also
# the Print page a signed-in browser opens, on the app's own address. Its
# scripts must not run there with the person's session: the page carries a
# policy that lets only the print script (print_html adds it) run, and no
# fetch, form or plugin. A policy in the page can only narrow the server's.
# Built-in pages are untouched.
_local_drawn: ContextVar[list | None] = ContextVar("local_drawn", default=None)


class GuardedPage(str):
    """A page a local template drew, as _PrintedTemplate.render returns it:
    the renderer's own record that the page carries our script guard and
    needs it wherever it goes (Print all, print_all.combine_documents).
    Nothing in a page's text can make a page one, or stop it being one."""


def is_guarded(page: str) -> bool:
    """Whether a local template drew ``page`` (see GuardedPage)."""
    return isinstance(page, GuardedPage)


# The page is the template author's text, so these scan it with str.find and
# patterns that cannot backtrack: each is linear in its length.
_COMMENT_CLOSE = re.compile(r"--!?>")
_TAG_STOP = re.compile(r"[>\"']")
_ATTR = re.compile(r"""([^\s"'>/=]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]*)))?""")


def _comment_end(html: str, i: int) -> int:
    """Where the comment opened by the <!-- at ``i`` ends, or -1 when it is
    never closed. As HTML reads it: <!--> and <!---> are whole comments,
    and a comment ends at its first --> (or --!>)."""
    j = i + 4
    if html.startswith(">", j):
        return j + 1
    if html.startswith("->", j):
        return j + 2
    close = _COMMENT_CLOSE.search(html, j)
    return close.end() if close else -1


def _tag_end(html: str, i: int) -> int:
    """Where the tag whose attributes start at ``i`` ends (just past its
    >), or -1 when it never does. A > inside a quoted value does not end
    it."""
    while True:
        stop = _TAG_STOP.search(html, i)
        if stop is None:
            return -1
        if stop.group() == ">":
            return stop.end()
        close = html.find(stop.group(), stop.end())
        if close < 0:
            return -1
        i = close + 1


def doctype_end(html: str) -> int:
    """Where the page's doctype ends, or 0 when it has none. Whitespace and
    whole comments may come before it (still standards mode); a comment
    ends where HTML ends it (_comment_end), and one never closed ends the
    search. A doctype inside a comment is not one."""
    i, n = 0, len(html)
    while i < n:
        if html[i].isspace():
            i += 1
        elif html.startswith("<!--", i):
            i = _comment_end(html, i)
            if i < 0:
                return 0
        else:
            break
    if html[i : i + 9].lower() != "<!doctype":
        return 0
    close = html.find(">", i + 9)
    return close + 1 if close >= 0 else 0


def _is_guard_tag(tag: str) -> bool:
    for m in _ATTR.finditer(tag, 5):
        if m.group(1).lower() == "http-equiv":
            value = m.group(2) or m.group(3) or m.group(4) or ""
            if value.strip().lower() == "content-security-policy":
                return True
    return False


def _guard_spans(html: str):
    """Where each script-policy meta tag in the page starts and ends, in
    any case or quoting. Text inside a comment is not a tag."""
    k, n = 0, len(html)
    while True:
        k = html.find("<", k)
        if k < 0:
            return
        if html.startswith("<!--", k):
            k = _comment_end(html, k)
            if k < 0:
                # the rest of the page is the comment
                return
            continue
        if html[k + 1 : k + 5].lower() == "meta" and (
            k + 5 == n or html[k + 5] in " \t\n\r\f/>"
        ):
            end = _tag_end(html, k + 5)
            if end < 0:
                # the rest of the page is this tag; nothing after it closes
                return
            if _is_guard_tag(html[k:end]):
                yield k, end
            k = end
            continue
        k += 1


def guard_tags(html: str) -> list[str]:
    """Every script-policy meta tag in the page, as a browser reads them."""
    return [html[start:end] for start, end in _guard_spans(html)]


def drop_guards(html: str) -> str:
    """The page with every script-policy meta tag taken out."""
    out, pos = [], 0
    for start, end in _guard_spans(html):
        out.append(html[pos:start])
        pos = end
    out.append(html[pos:])
    return "".join(out)


def _mark_local_drawn() -> str:
    drawn = _local_drawn.get()
    if drawn is not None:
        drawn.append(True)
    return ""


def guard_meta() -> str:
    """Our script guard for a page a local template drew: a policy that
    lets only the print script (print_html adds it) run, and no fetch, form,
    plugin or base change. Always this tag, never one found in a page."""
    import base64
    import hashlib

    from app.routes._print import PRINT_SCRIPT

    script = PRINT_SCRIPT.split("<script>", 1)[1].rsplit("</script>", 1)[0]
    digest = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    return (
        '<meta http-equiv="Content-Security-Policy" content="'
        f"script-src 'sha256-{digest}' 'unsafe-eval'; connect-src 'none'; "
        "form-action 'none'; object-src 'none'; base-uri 'none'\">"
    )


def insert_guard(html: str) -> str:
    """``html`` with our guard right after its doctype, so the page keeps
    its standards mode (or first, when it has none)."""
    at = doctype_end(html)
    return html[:at] + guard_meta() + html[at:]


def _guard_local_page(html: str) -> "GuardedPage":
    return GuardedPage(insert_guard(html))


_jinja_env = Environment(
    autoescape=True, loader=local_templates.DocumentLoader(str(TEMPLATE_DIR))
)
_jinja_env.template_class = _PrintedTemplate
_jinja_env.globals["_sb_local_template"] = _mark_local_drawn
# What a printed document calls the product: the name with this edition's
# year, for every footer (app/__init__.py).
_jinja_env.globals["product_name"] = EDITION_NAME
_jinja_env.globals["edition_year"] = EDITION_YEAR


def _company_logo_data_uri(company_settings: dict) -> str:
    """Return the company logo as a base64 data URI, or empty string.

    The logo is read from the company's own database (the stored file its
    company_logo_path setting names), never from a file on disk: every
    company on a desktop install used to share one uploads/company_logo.png,
    so one company's invoices went out with another's logo (2.18.0 gate).
    Only a stored logo of an image type is ever embedded.
    """
    from app.services.file_store import logo_data_uri

    return logo_data_uri(company_settings)


# WeasyPrint is imported lazily (issue #121). Importing it pulls in the
# native pango/cairo/gobject stack, and doing that at module scope meant
# `import app.main` — and therefore the whole test suite — could not run on a
# machine without it. That is how a Windows-only failure reached a release:
# CI runs pytest on Linux only, and the one box that would have caught it
# could not import the app. Rendering a PDF still requires the stack; only
# importing the module no longer does.
_FETCHER = None


# An install without WeasyPrint (a bare Windows server install, #807)
# answered every PDF route with a plain-text 500. The import failing now
# raises this, and app.main answers it 503 with the sentence; the print
# previews never reach the import, so they keep working.
WEASYPRINT_MISSING = (
    "This install cannot make PDFs because WeasyPrint or its Pango libraries"
    " are missing: install them as the install guide (INSTALL.md) says under"
    ' "PDFs need WeasyPrint", or use Print, which works without them.'
)


class PdfEngineMissing(RuntimeError):
    """WeasyPrint, or the native libraries it loads, is not installed."""


# When the package is installed but its native libraries are not (Homebrew
# glib without pango, say), the import gets as far as dlopen()ing gobject,
# fails on pango, and the failed import's cffi handle closes gobject again —
# but glib cannot be unloaded on macOS, so it keeps the strings gobject's
# constructor interned. A second import re-opens gobject, its constructor
# looks those up in now-unmapped memory, and the process segfaults: every
# second PDF crashed the server. The first such failure is final for the
# life of the process, so it is kept here and the import is never retried.
_NATIVE_LOAD_FAILURE: OSError | None = None


def _weasyprint():
    """(HTML, URLFetcher) — imported on first use, not at import time."""
    global _NATIVE_LOAD_FAILURE
    if _NATIVE_LOAD_FAILURE is not None:
        raise PdfEngineMissing(WEASYPRINT_MISSING) from _NATIVE_LOAD_FAILURE
    try:
        from weasyprint import HTML, URLFetcher
    except OSError as exc:
        # the package is there and its pango/gobject libraries are not
        _NATIVE_LOAD_FAILURE = exc
        raise PdfEngineMissing(WEASYPRINT_MISSING) from exc
    except ImportError as exc:
        # nothing was loaded, so a later import (after an install) may work
        raise PdfEngineMissing(WEASYPRINT_MISSING) from exc

    return HTML, URLFetcher


def _build_safe_fetcher():
    """Restrict WeasyPrint to data: URIs only.

    Without this, user-controlled HTML (e.g. invoice notes, customer name
    fields) could embed <img src="file:///etc/passwd"> and have the server
    read and embed local files into the generated PDF. Templates currently
    need no external fetches; if that changes, whitelist specific https
    origins here rather than opening up file:// broadly.

    WeasyPrint 70 (CVE-2026-55073) made the fetcher a class so that every
    channel of write_pdf() honours it; ``allowed_protocols`` is the
    library's own gate, and ``fetch`` refuses anything else a second time.
    """
    _HTML, URLFetcher = _weasyprint()

    class _SafeURLFetcher(URLFetcher):
        def __init__(self):
            super().__init__(allowed_protocols=("data",))

        def fetch(self, url, headers=None):
            if not url.lower().startswith("data:"):
                raise ValueError(f"URL scheme not allowed in PDF templates: {url!r}")
            return super().fetch(url, headers=headers)

    return _SafeURLFetcher()


def _get_fetcher():
    """The document's fetcher, built on first use.

    WeasyPrint calls attributes on this object (``_fail_on_errors``), so it
    must be the URLFetcher instance itself — a plain callable wrapper is not
    a substitute.
    """
    global _FETCHER
    if _FETCHER is None:
        _FETCHER = _build_safe_fetcher()
    return _FETCHER


def __getattr__(name):
    """Module-level lazy attribute (PEP 562): `pdf_service._safe_url_fetcher`
    still resolves to the fetcher instance, but building it — and therefore
    importing WeasyPrint — happens on first access rather than at import."""
    if name == "_safe_url_fetcher":
        return _get_fetcher()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


# A report's Print page (#683) is the HTML its PDF is rendered from: the
# print route runs the PDF route with this set, and render_pdf hands the
# page over here instead of rendering it (app/routes/_print.py).
_print_capture: ContextVar[list | None] = ContextVar("pdf_print_capture", default=None)


def render_pdf(html_str: str) -> bytes:
    """Every PDF the app produces goes through here. PDF/UA-1 makes the
    output *tagged* — headings, tables and reading order are exposed to
    screen readers instead of a flat picture of text — which is what makes
    a W-2 or an invoice readable to a blind user. Falls back to a plain PDF
    if the installed WeasyPrint can't do the variant, so a render never
    fails on an environment quirk."""
    capture = _print_capture.get()
    if capture is not None:
        capture.append(html_str)
        return b""
    return _write_pdf(html_str)


def _write_pdf(html_str: str) -> bytes:
    # a reader donor identity is hidden from (#1969) gets the page with each
    # donor numbered; the page is unchanged for everyone else
    from app.services.donor_privacy import page_for_pdf

    html_str = page_for_pdf(html_str)
    return _draw_pdf(html_str)


def _draw_pdf(html_str: str) -> bytes:
    HTML, _ = _weasyprint()
    doc = HTML(string=html_str, url_fetcher=_get_fetcher())
    try:
        return doc.write_pdf(pdf_variant="pdf/ua-1")
    except Exception:  # pragma: no cover - older WeasyPrint / font edge cases
        return doc.write_pdf()


def _money(body: str, negative: bool, code=None) -> str:
    """An amount's digits with its sign and currency: "-$10.00", the minus
    before the dollar sign (a discount line printed "$-10.00"), or with an
    ISO `code` "EUR -10.00". An amount that rounds to nothing has no sign."""
    sign = "-" if negative and body.strip("0.,") else ""
    return f"{code} {sign}{body}" if code else f"{sign}${body}"


def _format_currency(value, code=None):
    """Dollars ("$1,234.50", "-$10.00"), or with an ISO `code` "EUR
    1,234.50". A document in a foreign currency passes its code, so a euro
    invoice never prints as dollars (2.17.3 exploratory W-M2)."""
    try:
        v = float(value or 0)
    except (TypeError, ValueError):
        v = 0.0
    return _money(f"{abs(v):,.2f}", v < 0, code)


def _format_rate(value, code=None):
    """A unit price: two places ("$12.50"), or up to four when it has them
    ("$0.045"); sales line rates are kept to four places. A discount's is
    negative: "-$10.00"."""
    from decimal import Decimal, InvalidOperation

    try:
        d = Decimal(str(value or 0))
    except (InvalidOperation, ValueError):
        d = Decimal("0")
    a = abs(d)
    if a == a.quantize(Decimal("0.01")):
        body = f"{a:,.2f}"
    else:
        body = format(a.normalize(), ",f")
    return _money(body, d < 0, code)


def _format_qty(value):
    """A line's quantity as the API shows it: two places ("3.00"), or the
    places it has when finer ("2.125"); quantities are kept to four
    (2.23.0, NEW-94: the PDFs printed the column raw, which read 2.1250
    once the column was widened)."""
    from app.schemas.common import quantity_text

    return quantity_text(value)


def _format_tax_percent(value):
    """A document's tax rate (a fraction) as the percent it prints: at least
    two places, up to the four a rate keeps ("8.875", "8.25", "7.00"). The
    documents printed "%.2f", so New York City's 8.875% read 8.88%. The Sales
    Tax report prints it the same way (SalesLines.taxPercent)."""
    from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

    try:
        pct = Decimal(str(value or 0)) * 100
        pct = pct.quantize(Decimal("0.0001"), rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        pct = Decimal("0")
    if pct == pct.quantize(Decimal("0.01")):
        return f"{pct:.2f}"
    return format(pct.normalize(), "f")


def document_currency_code(doc, company_settings: dict) -> str:
    """The ISO code to print on a document's amounts: its own currency when
    that is not the home currency, else "" (plain dollars)."""
    code = (getattr(doc, "currency", None) or "").strip().upper()
    home = ((company_settings or {}).get("home_currency") or "USD").strip().upper()
    return code if code and code != home else ""


def _format_date(value):
    if not value:
        return ""
    if hasattr(value, "strftime"):
        return value.strftime("%b %d, %Y")
    return str(value)


# The end of a long last line or of long notes, kept with what follows it
# (W-187, W-188): a block that may break across pages (#1045) is cut in two,
# and its last few lines go into the unbreakable group with the totals or
# the footer, so that group never starts a page on its own. Chromium does
# not honour break-after: avoid on a row, nor reliably break-before: avoid
# after a long block; an unbreakable group is what both engines keep.
DOC_TAIL_KEEP = 240  # characters, about two to three lines of a line's description
DOC_TAIL_MOST = (
    600  # a sentence's end within this many characters of the end is the cut
)


def _tail_split(text, keep=DOC_TAIL_KEEP, most=DOC_TAIL_MOST):
    """``(head, end)``: ``text`` cut so ``end`` is its last ``keep`` characters
    or a little more. The cut is at a sentence's or a line's end when one
    falls in the last ``most`` characters, else at a space; text this short
    is all ``end``."""
    text = (text or "").rstrip()
    if len(text) <= keep:
        return "", text
    hi = len(text) - keep  # the cut is at or before this
    lo = max(1, len(text) - most)
    cut = -1
    for m in re.finditer(r"[.!?;:](?=\s)|\n", text[lo:hi]):
        cut = lo + m.end()
    if cut <= 0:
        cut = text.rfind(" ", 1, hi)
    if cut <= 0:
        cut = hi
    return text[:cut].rstrip(), text[cut:].lstrip()


_jinja_env.globals["tail_split"] = _tail_split


# A long last line (W-200, W-201, NEW-266, 2.32.0 round 23; NEW-271, round
# 24). The document is first laid out with the line whole, and that layout,
# the one the PDF prints (same fonts, width and CSS), decides:
# - the whole line and the totals on one page, with room to spare (so a
#   browser's print, whose pages run a little differently, keeps them
#   together too): it prints whole, with no cut at all;
# - the line on the totals' page but with little room, or running over a
#   page break with more than DOC_TAIL_LINES of its lines on the totals'
#   page: it is "kept", printed whole inside the unbreakable group with the
#   totals, when that group fits on a page (checked by laying it out) and
#   moving the line leaves the page before it at least half full;
# - otherwise it is cut at a line boundary of that layout, so what reaches
#   the totals' page is the end alone, never part of the first part: its
#   last DOC_TAIL_LINES lines, or, when the line itself runs over onto the
#   totals' page with more than that, the lines the page break leaves there.
# Cutting off the last two lines of a line that already ran over a page left
# the rest of its first part on the totals' page too (NEW-271: 3 to 11 lines
# there, the first part's last line set full in mid-page over a seam).
# Qty, Rate and Amount sit at the top of every row (vertical-align: top),
# so a cut row's figures are where any row's are: on its first line.
DOC_TAIL_LINES = 2
# the room (points) the group must leave at the foot of its page for the
# whole line to be printed uncut: about five lines, more than Chromium's
# and WeasyPrint's pages ever differ by over a document
DOC_TAIL_SLACK = 72.0
# When nothing can be laid out (no WeasyPrint): the end is about two lines
# of the narrowest description column (some 60 characters a line), cut at
# a sentence's end only within a third line.
DOC_LINE_TAIL_KEEP = 120
DOC_LINE_TAIL_MOST = 170
_WORD = re.compile(r"\S+")


def _cut_words(text: str, words: int):
    """``(head, end)``: ``text`` with its last ``words`` words as the end."""
    starts = [m.start() for m in _WORD.finditer(text)]
    if words <= 0 or words >= len(starts):
        return "", text
    at = starts[-words]
    return text[:at].rstrip(), text[at:]


class _Carried(NamedTuple):
    """The end of a long last line that the layout carries with the totals:
    how many characters its lines hold, spaces and line breaks not counted,
    and whether the first of those lines is a blank one (W-213).

    A layout line ends where the layout broke it: at a space, after a
    hyphen or a slash, between two characters of a script written without
    spaces, or inside a word longer than its column. Counting the carried
    lines' words found the same place only when every line ended at a space:
    text with no spaces was not cut at all (its Qty, Rate and Amount printed
    a page away from it), and a line the layout broke after a hyphen put the
    cut a word early. The characters are the same in the layout's lines and
    in the description, so they find the line's own boundary whatever ended
    the line."""

    chars: int
    blank: int = 0


def _cut_chars(text: str, chars: int):
    """``(head, end)``: ``text`` with its last ``chars`` characters, spaces
    and line breaks not counted, as the end."""
    at, left = len(text), chars
    while left > 0 and at > 0:
        at -= 1
        if not text[at].isspace():
            left -= 1
    if chars <= 0 or left > 0 or not text[:at].strip():
        return "", text
    return text[:at].rstrip(), text[at:]


def _plain_lines(value) -> str:
    return str(value or "").replace("\r\n", "\n").replace("\r", "\n")


def _desc(value):
    """A line's description as it prints (W-213): escaped, each line break
    a <br>, so a description typed as separate lines prints as them. What
    ``line_cut`` already made is passed through."""
    from markupsafe import Markup, escape

    if isinstance(value, Markup):
        return value
    return escape(_plain_lines(value)).replace("\n", Markup("<br>"))


_jinja_env.filters["desc"] = _desc


def _own_width(value):
    """A value for a column of short text beside a description (who a
    deposit is from, a reference, an item number, a unit): the text, and
    before it the same text on one line in an element that takes no height
    and prints nothing (.one-line, app/templates/_print_text.html).

    The column is as wide as its widest cell, and a cell that wraps is only
    as wide as its longest word: beside a description that has the rest of
    the table, a name would print a word to a line. The line that does not
    wrap is what gives the column the width of its text; the template gives
    the cell the most it may be, and text wider than that wraps there. No
    count of characters decides it: twenty capital W's are wider than
    twenty ordinary letters."""
    from markupsafe import Markup, escape

    text = escape("" if value is None else value)
    if not str(text).strip():
        return text
    return Markup('<span class="one-line" aria-hidden="true">%s</span>%s') % (
        text,
        text,
    )


_jinja_env.filters["own_width"] = _own_width

# what a report prints on one line: a number, an amount, a percentage, a
# date. A word in one is a currency or a unit (three letters at most) or a
# month.
_MONTHS = frozenset(
    name.lower().rstrip(".")
    for names in (calendar.month_name, calendar.month_abbr)
    for name in names
    if name
)


def _is_figure(value) -> bool:
    """Whether a report's cell is a figure, which is on one line, and not
    words, which wrap in their column: by what is in it, never by how long
    it is. A reference and a memo are words, and so is one word alone
    ("Wire", "INV-1042"): a word may have to break inside, which a line
    that never wraps cannot."""
    if value is None or isinstance(value, (int, float)):
        return True
    tokens = str(value).split()
    if len(tokens) > 4:
        return False
    digits = False
    for token in tokens:
        bare = token.strip(".,;:()[]%+-−–—$€£¥")
        if not bare:
            continue
        if bare.isalpha():
            if len(bare) > 3 and bare.lower() not in _MONTHS:
                return False
            continue
        if not all(c.isdigit() or not c.isalnum() for c in bare):
            return False
        digits = True
    return digits or not any(t.strip("—–-−") for t in tokens)


_jinja_env.tests["figure"] = _is_figure

# A figure is on one line, and its column is as wide as that line: so a
# figure is one only while it is no wider than a column of words may be. A
# run of digits wider than that (a wire's trace number of 26 digits typed
# as a payment's reference) is set as words are: it wraps in its column and
# breaks inside, where on one line it left its cell and printed over the
# column beside it. Its width is judged from what it is made of, as a
# sans-serif face sets digits and their punctuation.
_FIGURE_EM = {",": 0.32, ".": 0.32, " ": 0.32, "-": 0.37, "(": 0.39, ")": 0.39}


def _figure_em(token: str) -> float:
    return sum(
        _FIGURE_EM.get(c, 0.6 if c.isdigit() or c == "$" else 0.8) for c in token
    )


# An amount as a report sets it: a sign, a currency, digits in groups of
# three or with cents, a percent. An amount prints whole on one line up to
# the largest one SlowBooks keeps (thirteen figures and cents); anything
# else, a bare run of digits (a trace number) or a reference of numbers
# with commas, points or a sign in it, is judged by its width.
_AMOUNT = re.compile(
    r"[-−+]?\(?[-−+]?[$€£¥]?[-−]?"
    r"(?:\d{1,3}(?:,\d{3}){1,4}|\d{1,13})"
    r"(?:\.(?P<places>\d{1,4}))?\)?(?P<percent>%)?"
)


def _is_amount(token: str) -> bool:
    m = _AMOUNT.fullmatch(token)
    if not m or not any(c in token for c in "$€£¥.,%"):
        return False
    # cents for money; a percent may have a few more places
    return len(m["places"] or "") <= (4 if m["percent"] else 2)


def _one_line(value, cap: float = 0.0) -> bool:
    """Whether a report's cell is a figure that is set on one line: a
    figure (``_is_figure``) with nothing in it wider than ``cap`` ems, the
    most a word of its section's columns counts for (``_word_cap``). An
    amount is always on one line, whatever its width (``_is_amount``)."""
    if not _is_figure(value):
        return False
    if value is None or isinstance(value, (int, float)):
        return True
    cap = cap or _CAP_MOST_EM
    return all(
        _is_amount(token) or _figure_em(token) <= cap for token in str(value).split()
    )


_jinja_env.tests["one_line"] = _one_line

# A report's columns share the sheet by what is in them, and each is at
# least as wide as its longest word: six columns of words with a wide word
# in each were wider than the sheet. A word that may be wider than its
# column's share of the sheet is set in a .w element, which counts for no
# more than that share when the columns are measured (max-width, in ems of
# its own text); in a column narrower than the word it breaks inside, as a
# word longer than its line does everywhere. An ordinary word is narrower
# than the least share: it is not set in one, and the page's text is as it
# was. Which words may be wider is judged generously from their letters
# (``_em_width``): a word judged wide that is not is in a .w that changes
# nothing, since the element's max-width is the measure, not the judgment.
_CAP_MOST_EM = 13.0
_CAP_LEAST_EM = 9.0
_REPORT_EM_PX = 10.5
_REPORT_FIGURE_PX = 84.0
_REPORT_CELL_PAD_PX = 12.0
# the printing width of a report's sheet, in CSS pixels (_report_theme.html:
# 16 mm at each side)
_REPORT_SHEET_PX = {
    ("letter", False): 695.0,
    ("letter", True): 935.0,
    ("a4", False): 672.0,
    ("a4", True): 1001.0,
}


def _word_cap(section: dict, paper_size: str = "letter", landscape=False) -> float:
    """The most a word of one of a report section's columns counts for, in
    ems: the sheet's width, less what its columns of figures take, shared
    by its columns of words. A column with a figure in it that may be too
    wide for one line (``_one_line``) is a column of words."""
    columns = len(section.get("columns") or []) or 1
    rows = section.get("rows") or []
    words = set()
    for row in rows:
        for at, cell in enumerate(row.get("cells") or []):
            if at not in words and not _one_line(cell, _CAP_LEAST_EM):
                words.add(at)
    words.add(0)
    figures = max(0, columns - len(words))
    sheet = _REPORT_SHEET_PX[
        ("a4" if paper_size == "a4" else "letter", bool(landscape))
    ]
    room = sheet - figures * _REPORT_FIGURE_PX - columns * _REPORT_CELL_PAD_PX
    share = room / len(words) / _REPORT_EM_PX
    return round(max(_CAP_LEAST_EM, min(_CAP_MOST_EM, share)), 2)


_jinja_env.filters["word_cap"] = _word_cap


_NARROW = frozenset("ijlI.,;:'!|`()[]{}/\\-")
_FULL = frozenset("mwMW@%")


def _em_width(word: str) -> float:
    """The most a word may measure, in ems, whatever the font: each letter
    at the widest a sans-serif face sets its kind."""
    width = 0.0
    for char in word:
        if char in _NARROW:
            width += 0.45
        elif char in _FULL:
            width += 1.0
        elif char.isascii():
            width += 0.8 if char.isupper() else 0.68
        else:
            width += 1.3 if ord(char) >= 0x2E80 else 0.8
    return width


def _capped(value, cap: float = _CAP_MOST_EM):
    """A report's cell with each word that may be wider than ``cap`` ems in
    a .w element (see ``_word_cap``). A figure on one line is never in one:
    it keeps its width, and its column has it."""
    from markupsafe import Markup, escape

    text = "" if value is None else str(value)
    if hasattr(value, "__html__") or len(text) * 1.3 <= cap:
        return value
    if _one_line(value, cap):
        return value
    parts = re.split(r"(\s+)", text)
    if not any(_em_width(part) > cap for part in parts):
        return value
    return Markup(
        "".join(
            (
                f'<span class="w">{escape(part)}</span>'
                if _em_width(part) > cap
                else str(escape(part))
            )
            for part in parts
        )
    )


_jinja_env.filters["capped"] = _capped


def _joined_head(head: str, blanks: int = 0):
    """The first part of a cut line, set as the layout set it (no line of it
    stretched, NEW-271); a blank line the description has where the cut falls
    stays at its foot (a no-break space holds the line open in both
    engines)."""
    from markupsafe import Markup

    return _desc(head) + Markup("<br>&nbsp;") * blanks


@pass_context
def _line_cut(ctx, text):
    """``(head, end)`` of a long last line, as the layout chose
    (``last_line_cut`` in the template's context): "whole" (and "kept", which
    the templates print in the group with the totals) leaves it uncut,
    ``_Carried`` carries its last lines with the totals (an int, that many
    of its last words), and nothing chosen falls back on the character
    count.

    A cut falls between two of the layout's lines. When it falls where the
    description has a line break, the first part's last line is a short one
    of its own and is not set full; a blank line there opens the end, so
    none is lost (W-213)."""
    text = _plain_lines(text).rstrip()
    how = ctx.get("last_line_cut")
    if how in ("whole", "kept"):
        return text, ""
    # the layout's lines carried, with the blank line above them when the
    # layout counted it as one of the lines carried; an int, or (words, 1),
    # is the same in words
    carried = isinstance(how, _Carried)
    if carried:
        how, end_blanks = how.chars, how.blank
    elif isinstance(how, tuple):
        how, end_blanks = how
    else:
        end_blanks = 0
    if isinstance(how, int) and not isinstance(how, bool):
        from markupsafe import Markup

        head, end = (_cut_chars if carried else _cut_words)(text, how)
        if not head:
            return head, end
        breaks = text[len(head) : len(text) - len(end)].count("\n")
        if breaks:
            end_blanks = min(end_blanks, breaks - 1)
            return (
                _joined_head(head, breaks - 1 - end_blanks),
                Markup("&nbsp;<br>") * end_blanks + _desc(end),
            )
        return _joined_head(head), end
    return _tail_split(text, DOC_LINE_TAIL_KEEP, DOC_LINE_TAIL_MOST)


_jinja_env.globals["line_cut"] = _line_cut


def _box_classes(box) -> tuple:
    element = getattr(box, "element", None)
    if element is None:
        return (), None
    return tuple((element.get("class") or "").split()), element


def _own_text(text_box, cell) -> bool:
    """Whether a text box is the cell's own text: set straight in it, or a
    long word of it in the element that lets it break (LONG_WORD)."""
    element = text_box.element
    return element is cell.element or (
        element is not None and "long-word" in (element.get("class") or "").split()
    )


def _line_texts(box, own: bool = False) -> list[str]:
    """The text of each line box inside ``box``, in order. With ``own``,
    the cell's own text only: not a tag set after a description in an
    element of its own ("(non-taxable)", an accepted alternate's), which is
    no part of the description a cut divides."""
    from weasyprint.formatting_structure import boxes as wb

    out = []
    for line in box.descendants():
        if isinstance(line, wb.LineBox):
            out.append(
                "".join(
                    t.text
                    for t in line.descendants()
                    if isinstance(t, wb.TextBox) and not (own and not _own_text(t, box))
                )
            )
    return out


def _layout(html: str):
    """WeasyPrint's layout of ``html``, as the PDF prints it; None when it
    cannot be laid out."""
    try:
        HTML, _ = _weasyprint()
        return HTML(string=html, url_fetcher=_get_fetcher()).render()
    except Exception:  # pragma: no cover - no WeasyPrint: the fallback cut
        return None


def _last_line_layout(document):
    """What a layout says of the long last line: its lines by page
    ``[(page, text)]``, where its first part starts (page, the fraction of
    the page's height above it, whether a row of the table is above it on
    that page), and the totals' group's page, the room under it and the
    pages it spans."""
    from weasyprint.formatting_structure import boxes as wb

    lines, start, tail, tail_pages = [], None, None, set()
    for number, page in enumerate(document.pages):
        page_box = page._page_box
        top, height = page_box.content_box_y(), page_box.height
        rows_above = False
        for box in page_box.descendants():
            classes, element = _box_classes(box)
            if element is None:
                continue
            if isinstance(box, wb.TableRowGroupBox):
                if "doc-tail" in classes:
                    tail_pages.add(number)
                    if tail is None:
                        bottom = box.position_y + box.margin_height()
                        tail = (number, top + height - bottom)
                continue
            if not isinstance(box, wb.TableRowBox):
                continue
            if element.get("data-last-line") is None:
                rows_above = True
                continue
            cells = [c for c in box.children if isinstance(c, wb.TableCellBox)]
            if not cells:
                continue
            if start is None:
                start = (number, (box.position_y - top) / height, rows_above)
            lines.extend((number, t) for t in _line_texts(cells[0], own=True))
    return lines, start, tail, tail_pages


def _carry(lines, count):
    """The last ``count`` lines as ``_Carried``: the characters they hold,
    with the blank line flag when the first of them is a blank line (two
    line breaks in the description, counted as a line, W-213)."""
    kept = lines[-count:]
    chars = sum(len("".join(t.split())) for t in kept)
    if not chars:
        return None
    return _Carried(chars, 0 if kept[0].strip() else 1)


def choose_last_line(html_whole: str, keep: bool = True):
    """How a document's long last line prints (see DOC_TAIL_LINES): "whole",
    "kept" (whole, in the group with the totals), or the last lines to
    carry with the totals (``_Carried``), read from a layout of ``html_whole``
    (the line uncut). With ``keep`` False, "kept" is not answered (its
    layout did not hold). None when it cannot be laid out, and the
    character count decides."""
    document = _layout(html_whole)
    if document is None:
        return None
    found, start, tail, _pages = _last_line_layout(document)
    if tail is None or start is None or not found:
        return None
    page, room = tail
    head_pages = {p for p, t in found if t.strip()}
    if head_pages == {page} and room >= DOC_TAIL_SLACK:
        return "whole"
    # trailing empty line boxes are no lines of the description
    while found and not found[-1][1].strip():
        found.pop()
    lines = [t for _p, t in found]
    on_totals_page = sum(1 for p, _t in found if p == page)
    first_page, above, rows_above = start
    if (
        keep
        and on_totals_page
        and (
            # on the totals' page, with too little room under it
            (head_pages == {page} and rows_above)
            # or run over onto it from the page before, past its middle
            or (
                on_totals_page > DOC_TAIL_LINES
                and first_page == page - 1
                and above >= 0.5
            )
        )
    ):
        return "kept"
    return _carry(lines, max(DOC_TAIL_LINES, on_totals_page))


def kept_holds(html_kept: str) -> bool:
    """The kept line and the totals' group on one page, as laid out."""
    document = _layout(html_kept)
    if document is None:
        return False
    _l, _s, tail, pages = _last_line_layout(document)
    return tail is not None and len(pages) == 1


_jinja_env.filters["currency"] = _format_currency
_jinja_env.filters["rate"] = _format_rate
_jinja_env.filters["qty"] = _format_qty
_jinja_env.filters["tax_percent"] = _format_tax_percent
_jinja_env.filters["fdate"] = _format_date


def _css_string(value):
    """A value as a quoted CSS string, for a document's running page header
    (#1035). The value is user data (a document number). Autoescape would
    write a quote as an HTML entity, which a <style> block prints as itself,
    so the result is marked safe and quotes, backslashes, control characters
    and < > & become CSS hex escapes instead: nothing can end the string or
    the style block."""
    from markupsafe import Markup

    out = []
    for ch in "" if value is None else str(value):
        if ch in "\\\"<>&'" or ord(ch) < 0x20 or ord(ch) == 0x7F:
            out.append("\\%x " % ord(ch))
        else:
            out.append(ch)
    return Markup('"' + "".join(out) + '"')


_jinja_env.filters["css_string"] = _css_string


def _css_line(value):
    """A value as a CSS string on one line, for a report's page footer
    (#1483): runs of white space are one space and every character but a
    letter, digit or space is a hex escape (statements_pack.css_string),
    so nothing in it can end the string or the style block. Marked safe:
    autoescape would print an entity as itself inside <style>."""
    from markupsafe import Markup

    from app.services.statements_pack import css_string

    return Markup(css_string("" if value is None else str(value)))


_jinja_env.filters["css_line"] = _css_line


def _format_pct_label(value):
    """A markup percent as it reads on a label: 8, 1.5, 10 — the stored value
    (8 = 8%) with any trailing zeros dropped (#551)."""
    from decimal import Decimal, InvalidOperation

    try:
        s = format(Decimal(str(value or 0)), "f")
    except (InvalidOperation, ValueError):
        s = "0"
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


_jinja_env.filters["pct_label"] = _format_pct_label
_jinja_env.globals["document_currency_code"] = document_currency_code

from app.services.addresses import city_line, country_line  # noqa: E402

_jinja_env.globals["city_line"] = city_line
_jinja_env.globals["country_line"] = country_line

# Templates may call terms('Invoice'); a direct render without company
# settings gets the business words. _render() overrides this per call.
from app.services.terminology import Terms as _Terms  # noqa: E402

_jinja_env.globals["terms"] = _Terms()

# The construction estimate PDF (#551) groups and totals the bid through the
# same pure function the route and tests use.
from app.services.estimating import estimate_totals as _estimate_totals  # noqa: E402
from app.services.estimating import (  # noqa: E402
    presentation_style as _presentation_style,
)
from app.services.estimate_bid import (  # noqa: E402
    spread_markup_prices as _spread_markup_prices,
)

_jinja_env.globals["estimate_totals"] = _estimate_totals

# The line an exempt estimate, invoice or sales receipt prints under its
# totals (#864): "Sales tax exempt", with the certificate from the
# document's own copy when it has one, noted expired when the copy expired
# before the document's date.
from app.services.tax_exemption import exemption_line as _exemption_line  # noqa: E402

_jinja_env.globals["tax_exempt_line"] = _exemption_line
_jinja_env.globals["spread_markup_prices"] = _spread_markup_prices
# Which layout a construction estimate prints in (#774), as the form picks it.
_jinja_env.globals["presentation_style"] = _presentation_style


def paper_size_of(company_settings: dict) -> str:
    """'letter' or 'a4', from the pdf_paper_size setting (#807): every
    document's @page reads it, as the report PDFs always have. Checks,
    labels and the tax forms keep Letter, the stock they print on."""
    size = str((company_settings or {}).get("pdf_paper_size") or "letter").lower()
    return "a4" if size == "a4" else "letter"


# How big the company logo prints on the forms (Settings, Company Logo, Logo
# size when printed): its largest height and width, the width a limit only
# for a wide logo. Small is the size it always printed. A bigger size
# "yields": its width gives way to the document's title beside it
# (_print_text.html), so a wide logo never prints under SALES RECEIPT.
LOGO_SIZES = {
    "small": {"height": "60px", "width": "200px"},
    "medium": {"height": "0.9in", "width": "3in", "yields": True},
    "large": {"height": "1.25in", "width": "3.75in", "yields": True},
    "xlarge": {"height": "1.6in", "width": "4.25in", "yields": True},
}


def logo_size_of(company_settings) -> dict:
    """The logo's largest height and width for the size chosen; small for a
    company that has not chosen or an unknown value."""
    chosen = str((company_settings or {}).get("invoice_logo_size") or "").strip()
    return LOGO_SIZES.get(chosen, LOGO_SIZES["small"])


def _render(template_name: str, company_settings: dict, **context) -> str:
    """Render a template with the company settings and its vocabulary
    (``terms('Invoice')`` in a template reads Pledge for a nonprofit)."""
    from app.services.terminology import terms_for

    template = _jinja_env.get_template(template_name)
    # Every document carries the company logo when one is set (discussion
    # #108: only the analytics PDF and the new-hire report ever received it).
    if "company_logo_data_uri" not in context:
        context["company_logo_data_uri"] = _company_logo_data_uri(company_settings)
    # Letter or A4, from the setting (#807)
    context.setdefault("paper_size", paper_size_of(company_settings))
    # how big the logo prints, from the setting (invoice_logo_size)
    context.setdefault("logo_size", logo_size_of(company_settings))
    terms = terms_for(company_settings)
    if "last_line_cut" in context:
        return template.render(company=company_settings, terms=terms, **context)
    # a long last line: laid out whole first, then whole or cut at a line
    # boundary (choose_last_line, W-200, W-201)
    whole = template.render(
        company=company_settings, terms=terms, last_line_cut="whole", **context
    )
    if "data-last-line" not in whole:
        return whole
    how = choose_last_line(whole)
    if how == "whole":
        return whole
    if how == "kept":
        kept = template.render(
            company=company_settings, terms=terms, last_line_cut="kept", **context
        )
        if kept_holds(kept):
            return kept
        how = choose_last_line(whole, keep=False)
    return template.render(
        company=company_settings, terms=terms, last_line_cut=how, **context
    )


def customer_contact_names(customer, document: str, doc=None) -> dict:
    """The customer's contacts by name for a printed document (#1959):
    ``contact_name`` and ``contact1_name`` to ``contact3_name``, as an email
    template gets them (contacts.contact_variables). No built-in template
    prints them; a local template may. ``doc`` is the document when it
    carries an Attn contact of its own."""
    from app.services.contacts import contact_variables

    return contact_variables(
        customer, document, addressed_to=getattr(doc, "contact_name", None)
    )


def invoice_totals_discounts(invoice, taken=None, db=None) -> dict:
    """The discounts the printed invoice's totals show on rows of their own
    (#1009), so Subtotal - Discount + Tax = Total and Total - Early-payment
    discount - Paid = Balance Due, to the cent:

    - ``line_discount``: the discount lines (a negative line on an item
      that takes a negative price: one marked Discount or concession, or the
      item a QuickBooks Online discount came in on), as a positive amount; 0
      when there are none. inv.subtotal already has them taken off, so the
      printed Subtotal is inv.subtotal + line_discount. Any other negative
      line (an accepted deduct alternate carried over from an estimate, a
      pay application's deduct or deductive change order) is a smaller
      scope, not a discount, and stays netted in the Subtotal.
    - ``early_discount``: the early-payment discount taken (#664), which a
      credit applied to the invoice counts in amount_paid; never more than
      amount_paid, and 0 on a sales receipt or a pledge, or with none."""
    from decimal import Decimal

    from app.services.discount_items import negative_price_item_ids

    zero = Decimal("0")
    discount_items = negative_price_item_ids(db) if db is not None else set()
    line_discount = sum(
        (
            -Decimal(str(line.amount))
            for line in (invoice.lines or [])
            if line.amount is not None
            and Decimal(str(line.amount)) < 0
            and line.item_id in discount_items
        ),
        zero,
    )
    early = zero
    if (
        taken
        and not getattr(invoice, "is_sales_receipt", False)
        and not getattr(invoice, "is_pledge", False)
    ):
        paid = Decimal(str(invoice.amount_paid or 0))
        early = max(zero, min(Decimal(str(taken.get("amount") or 0)), paid))
    return {"line_discount": line_discount, "early_discount": early}


def render_invoice_html(invoice, company_settings: dict) -> str:
    """Use the same invoice face and logo preference for PDF and Print."""
    from sqlalchemy.orm import object_session

    from app.services.cost_categories import sections
    from app.services.donor_documents import invoice_pdf_context
    from app.services.pay_applications import (
        invoice_is_release_only,
        invoice_retainage_lines,
        pay_application_number,
    )
    from app.services.payment_terms import (
        document_discount_line,
        document_discount_taken,
    )

    _db = object_session(invoice)
    number = pay_application_number(_db, invoice)
    taken = document_discount_taken(_db, invoice) if _db is not None else None
    return _render(
        "invoice_pdf.html",
        company_settings,
        inv=invoice,
        release_only=invoice_is_release_only(invoice),
        pay_application_number=number,
        # what a line-less pay application invoice bills, in place of an
        # empty table (#815)
        retainage_lines=invoice_retainage_lines(invoice, number),
        # the lines by cost category (#1206); None prints them as ever
        cost_sections=sections(invoice.lines),
        discount_line=document_discount_line(invoice),
        # the discount already taken, shown in place of the offer (#664)
        discount_taken=taken,
        # the totals block's Discount and Early-payment discount rows (#1009)
        **invoice_totals_discounts(invoice, taken, _db),
        company_logo_data_uri=(
            _company_logo_data_uri(company_settings)
            if company_settings.get("invoice_show_logo", "true") != "false"
            else ""
        ),
        **customer_contact_names(
            getattr(invoice, "customer", None), "invoice", invoice
        ),
        **invoice_pdf_context(invoice, company_settings),
    )


def generate_invoice_pdf(invoice, company_settings: dict) -> bytes:
    return render_pdf(render_invoice_html(invoice, company_settings))


def render_deposit_html(deposit: dict, company_settings: dict) -> str:
    """A deposit slip (#260): the bank account, the date, each check or
    payment the deposit took (who, number, amount) and the total, for the
    envelope that walks to the bank. `deposit` is the deposit detail as
    GET /api/deposits/{id} answers it. With deposit slip stock set to
    pre-printed (#798) it is the figures alone, laid onto the bank's slip.

    A deposit with a fee taken off (#1689) is always SlowBooks' own slip: the
    bank's has no place for a fee, so its checks and cash would not add up
    to its total, and money a processor sent net never went to the teller."""
    if deposit_slip_stock(company_settings) == "preprinted" and not deposit.get("fee"):
        return render_deposit_slip_stock_html(deposit, company_settings)
    return _render("deposit_pdf.html", company_settings, deposit=deposit)


def deposit_slip_stock(company_settings: dict) -> str:
    """What the deposit slip prints on (#798): "plain" paper, SlowBooks'
    own slip (the default), or the bank's "preprinted" slip."""
    stock = company_settings.get("deposit_slip_stock")
    return "preprinted" if stock == "preprinted" else "plain"


def _slip_amount(value) -> str:
    """An amount as a deposit slip's box takes it: digits, commas and the
    cents, no dollar sign (the slip's box carries its own)."""
    from decimal import Decimal

    return f"{Decimal(str(value or 0)):,.2f}"


def _slip_inches(company_settings: dict, key: str) -> float:
    try:
        return float(company_settings.get(key) or 0)
    except (TypeError, ValueError):
        return 0.0


def _slip_date(value) -> str:
    """The date as a slip's small box takes it: 09/12/2026."""
    import datetime

    if isinstance(value, str) and value:
        try:
            value = datetime.date.fromisoformat(value[:10])
        except ValueError:
            return value
    return value.strftime("%m/%d/%Y") if hasattr(value, "strftime") else ""


# an amount's box: the amount ends at the field's x, inside this width
_SLIP_AMOUNT_WIDTH_IN = 2.5
# the room a figure of ten million takes at the left of its x, which the
# text at its left (a check number, the account's name) stops short of
_SLIP_FIGURE_ROOM_IN = 1.2
_SLIP_TEXT_LEAST_IN = 0.5
_SLIP_SHEET_IN = {"letter": 8.5, "a4": 8.27}


def _slip_kind(line: dict, other: bool) -> str:
    """Where a deposit line goes on a slip: "cash", "check", or "other"
    (ACH, card, ...). The method is compared without case (W-147): the
    forms send "Cash" and "Check" but Batch Payments and the API store
    "cash" and "check". An other line with a check number is a check line
    with that number (#883), whatever its method says."""
    if other and str(line.get("check_number") or "").strip():
        return "check"
    method = str(line.get("method") or "").strip().lower()
    if method in ("cash", "check"):
        return method
    return "other"


def deposit_slip_split(payments, others) -> dict:
    """The plain slip's summary rows: the deposit's check lines and its cash
    lines, payments first and then the other lines, by _slip_kind."""
    split = {"checks": [], "cash": []}
    for line, other in [(p, False) for p in payments or []] + [
        (o, True) for o in others or []
    ]:
        kind = _slip_kind(line, other)
        if kind == "check":
            split["checks"].append(line)
        elif kind == "cash":
            split["cash"].append(line)
    return split


_jinja_env.globals["deposit_slip_split"] = deposit_slip_split


def deposit_slip_pages(deposit: dict, company_settings: dict) -> list:
    """The figures of a deposit on pre-printed slip stock (#798), as pages
    of [{"field", "text", "left", "top", "size", "amount"}] in inches from
    the sheet's top-left, the nudges already added. The first page carries
    the date, the account, the cash, the first check lines, the checks
    subtotal and the total; checks past the slip's lines continue on more
    pages at the same lines, with the date and account, for the slip's back
    or a second slip. Every payment that is not cash goes on a check line.
    A deposit's other lines (#792) print with its payments, after them, by
    their method the same way (#883): one with a check number is a check
    line with that number. The total is the deposit's, which the figures
    add up to.
    A void deposit prints its date, its account and VOID in the total's
    box, no figures."""
    from decimal import Decimal

    from app.services.settings_service import (
        DEPOSIT_SLIP_AMOUNTS,
        deposit_slip_layout,
    )

    layout = deposit_slip_layout(company_settings.get("deposit_slip_layout"))
    nx = _slip_inches(company_settings, "deposit_slip_nudge_x_in")
    ny = _slip_inches(company_settings, "deposit_slip_nudge_y_in")

    def place(field, text, line=0):
        spot = layout[field]
        if not spot.get("show", True) or text in (None, ""):
            return None
        amount = field in DEPOSIT_SLIP_AMOUNTS
        x = float(spot["x"]) + nx
        y = float(spot["y"]) + ny + line * float(layout["check_lines"]["spacing"])
        return {
            "field": field,
            "text": str(text),
            "left": round(x - _SLIP_AMOUNT_WIDTH_IN if amount else x, 4),
            "top": round(y, 4),
            "size": float(spot["size"]),
            "amount": amount,
        }

    date_text = _slip_date(deposit.get("date"))
    head = [place("date", date_text), place("account", deposit.get("account_name"))]
    if deposit.get("voided"):
        return [[f for f in head + [place("total", "VOID")] if f]]
    # the slip's lines: the payments taken, then the other lines (#792,
    # #883) in deposit order, as the plain slip merges them
    payments = deposit.get("payments") or []
    others = deposit.get("other_lines") or []
    slip = [(p, False) for p in payments] + [(o, True) for o in others]

    # every line that is not cash goes on a check line (_slip_kind)
    cash = [p for p, other in slip if _slip_kind(p, other) == "cash"]
    checks = [p for p, other in slip if _slip_kind(p, other) != "cash"]
    cash_total = sum((Decimal(str(p.get("amount") or 0)) for p in cash), Decimal(0))
    checks_total = sum((Decimal(str(p.get("amount") or 0)) for p in checks), Decimal(0))
    per_page = int(layout["check_lines"]["count"])
    chunks = [checks[i : i + per_page] for i in range(0, len(checks), per_page)]
    pages = []
    for index, chunk in enumerate(chunks or [[]]):
        fields = list(head)
        if index == 0:
            fields.append(place("cash", _slip_amount(cash_total) if cash else ""))
        for line, p in enumerate(chunk):
            number = (
                p.get("check_number")
                or p.get("payment_reference")
                or p.get("reference")
                or ""
            )
            fields.append(place("check_number", number, line))
            fields.append(place("check_amount", _slip_amount(p.get("amount")), line))
        if index == 0:
            if checks:
                fields.append(place("checks_subtotal", _slip_amount(checks_total)))
            fields.append(place("total", _slip_amount(deposit.get("amount"))))
        pages.append([f for f in fields if f])
    return pages


def deposit_slip_text_room(company_settings: dict) -> dict:
    """The width, in inches, each line of text on a pre-printed deposit slip
    has (the date, the account's name, a check's number): from where the
    layout puts it to the figures at its right, or to the sheet's edge. A
    longer one is cut there, so it never prints over a figure or off the
    slip."""
    from app.services.settings_service import (
        DEPOSIT_SLIP_AMOUNTS,
        DEPOSIT_SLIP_FIELDS,
        deposit_slip_layout,
    )

    layout = deposit_slip_layout(company_settings.get("deposit_slip_layout"))
    sheet = _SLIP_SHEET_IN[paper_size_of(company_settings)]
    figures = [float(layout[f]["x"]) for f in DEPOSIT_SLIP_AMOUNTS]
    room = {}
    for field in DEPOSIT_SLIP_FIELDS:
        if field in DEPOSIT_SLIP_AMOUNTS:
            continue
        x = float(layout[field]["x"])
        right = [f - _SLIP_FIGURE_ROOM_IN for f in figures if f > x]
        edge = min(right) if right else sheet - 0.25
        room[field] = round(max(_SLIP_TEXT_LEAST_IN, edge - x), 4)
    return room


def deposit_slip_office_copy(company_settings: dict) -> dict | None:
    """Where the office copy of a pre-printed slip's figures goes (#1010):
    {"left", "top"}, inches right of and below the slip's own figures, or
    None when the layout leaves it off (the default). Every page prints
    its figures again at that offset, the same figures at the same sizes;
    a copy that runs past the sheet's edge is cut there."""
    from app.services.settings_service import deposit_slip_layout

    copy = deposit_slip_layout(company_settings.get("deposit_slip_layout"))[
        "office_copy"
    ]
    if not copy.get("show"):
        return None
    return {"left": float(copy["x"]), "top": float(copy["y"])}


def render_deposit_slip_stock_html(deposit: dict, company_settings: dict) -> str:
    """The deposit on the bank's pre-printed slip (#798): the figures alone,
    each at its place on the slip (deposit_slip_pages), with no labels, no
    logo, no MICR line and no routing or account digits, which the slip
    already carries; and, when the layout turns it on, the same figures again
    at the office copy's offset (#1010)."""
    return _jinja_env.get_template("deposit_slip_stock.html").render(
        pages=deposit_slip_pages(deposit, company_settings),
        office_copy=deposit_slip_office_copy(company_settings),
        text_room=deposit_slip_text_room(company_settings),
        paper_size=paper_size_of(company_settings),
        amount_width=_SLIP_AMOUNT_WIDTH_IN,
    )


# The test slip's figures (#798): two checks and some cash, made-up numbers
# on a made-up account, so a test print is never a real deposit.
SAMPLE_DEPOSIT = {
    "account_name": "Sample Checking",
    "voided": False,
    "payments": [
        {"method": "Check", "check_number": "1001", "amount": "1234.56"},
        {"method": "Check", "check_number": "1002", "amount": "250.00"},
        {"method": "Cash", "amount": "75.00"},
    ],
    "amount": "1559.56",
}


def generate_deposit_pdf(deposit: dict, company_settings: dict) -> bytes:
    return render_pdf(render_deposit_html(deposit, company_settings))


def render_labels_html(labels: list) -> str:
    """Avery 5160 labels, 30 to a Letter page (#436). `labels` is a flat
    list of {line1, line2, address1, address2, city_line}; the template
    breaks a page every 30 so a long list prints across sheets."""
    pages = [labels[i : i + 30] for i in range(0, len(labels), 30)] or [[]]
    template = _jinja_env.get_template("labels_5160_pdf.html")
    return template.render(pages=pages)


def generate_labels_pdf(labels: list) -> bytes:
    return render_pdf(render_labels_html(labels))


def render_credit_memo_html(credit_memo, company_settings: dict) -> str:
    """The credit memo's page, for the PDF and the print preview. Its "For
    Invoice #:" line names the original invoice by its own document on a
    nonprofit (a program-fee invoice is an Invoice, a pledge a Pledge, a
    donation receipt a Donation Receipt), as the window's line does; any
    other company's reads "Invoice", as it always has. One paid back to the
    customer (#1840) says how much, so its figures still add up."""
    from sqlalchemy.orm import object_session
    from sqlalchemy.orm.exc import UnmappedInstanceError

    from app.services.customer_refunds import CREDIT_MEMO_REFUND, refunded_amount
    from app.services.donor_documents import invoice_name
    from app.services.terminology import terms_for

    original = getattr(credit_memo, "original_invoice", None)
    try:
        db = object_session(credit_memo)
    except UnmappedInstanceError:
        db = None  # a sample memo, not a row
    return _render(
        "credit_memo_pdf.html",
        company_settings,
        cm=credit_memo,
        # a credit memo goes where invoices go
        **customer_contact_names(
            getattr(credit_memo, "customer", None), "invoice", credit_memo
        ),
        refunded=(
            refunded_amount(db, CREDIT_MEMO_REFUND, credit_memo.id) if db else None
        ),
        for_label=(
            invoice_name(original, terms_for(company_settings)) if original else None
        ),
    )


def generate_credit_memo_pdf(credit_memo, company_settings: dict) -> bytes:
    """A credit memo, printed the way an invoice is (credit memos had no
    PDF at all, so one could not be sent: 2.17.3 exploratory W-L19)."""
    return render_pdf(render_credit_memo_html(credit_memo, company_settings))


def render_estimate_html(estimate, company_settings: dict) -> str:
    """The estimate's page, for the PDF and the print preview."""
    return _render(
        "estimate_pdf.html",
        company_settings,
        est=estimate,
        **customer_contact_names(
            getattr(estimate, "customer", None), "estimate", estimate
        ),
    )


def generate_estimate_pdf(estimate, company_settings: dict) -> bytes:
    return render_pdf(render_estimate_html(estimate, company_settings))


def render_change_order_html(co, totals: dict, company_settings: dict) -> str:
    """The owner change order / PCO document (#554): title, description, the
    price (sell) per line and per cost type, and the total. Cost and markup
    stay in the app — not on the owner's document. Reuses the estimate PDF's
    face."""
    return _render("change_order_pdf.html", company_settings, co=co, totals=totals)


def generate_change_order_pdf(co, totals: dict, company_settings: dict) -> bytes:
    return render_pdf(render_change_order_html(co, totals, company_settings))


def render_pay_application_html(app, pa, job, company_settings: dict) -> str:
    """The owner payment application (#555): the header summary (contract
    sum, net change by change orders, completed to date, retainage, total
    earned less retainage, previous applications, current payment due,
    deposit applied, balance to finish) and the line detail (the line
    table). `pa` is the PayApplicationOut; `job` carries the owner."""

    from sqlalchemy.orm import object_session

    from app.services.contracts import application_contract_sums

    # Contract sums as of the application (#723): the snapshot taken at
    # approval, or the job as it stands for a draft; the net change is the
    # approved change orders, never a difference against a missing original.
    sums = application_contract_sums(object_session(app), app, job)
    header = {
        "owner": (job.customer.name if job and job.customer else ""),
        "job_name": (job.full_name if job else ""),
        "net_change": float(sums["net_change"]),
        "contract_sum_original": float(sums["original"]),
        "contract_sum_to_date": float(sums["to_date"]),
    }
    return _render(
        "pay_application_pdf.html",
        company_settings,
        app=app,
        pa=pa,
        job=job,
        header=header,
        totals=pa.totals,
    )


def generate_pay_application_pdf(app, pa, job, company_settings: dict) -> bytes:
    return render_pdf(render_pay_application_html(app, pa, job, company_settings))


# The lien waiver wording by type. {amount}, {through} and {owner} are filled
# from the payment; progress waivers cover work through a date, final waivers
# the whole job. Conditional waivers take effect only once the payment is
# received; unconditional ones say it has been.
LIEN_WAIVER_TITLES = {
    "conditional_progress": "Conditional Waiver and Release on Progress Payment",
    "unconditional_progress": "Unconditional Waiver and Release on Progress Payment",
    "conditional_final": "Conditional Waiver and Release on Final Payment",
    "unconditional_final": "Unconditional Waiver and Release on Final Payment",
}


def render_lien_waiver_html(waiver, payment, job, company_settings: dict) -> str:
    """One lien waiver (#555) for a payment: the type picks the title and the
    wording (conditional / unconditional, progress / final). `job` carries
    the owner and project."""
    wtype = waiver.waiver_type
    return _render(
        "lien_waiver_pdf.html",
        company_settings,
        waiver=waiver,
        payment=payment,
        job=job,
        title=LIEN_WAIVER_TITLES.get(wtype, "Waiver and Release"),
        conditional=wtype.startswith("conditional"),
        final=wtype.endswith("final"),
        owner=(job.customer.name if job and job.customer else ""),
        project=(job.full_name if job else ""),
    )


def generate_lien_waiver_pdf(waiver, payment, job, company_settings: dict) -> bytes:
    return render_pdf(render_lien_waiver_html(waiver, payment, job, company_settings))


def generate_statement_pdf(
    customer, activity: dict, company_settings: dict, as_of_date=None
) -> bytes:
    """`activity` is routes/reports/receivables.statement_activity(): the
    dated lines with a running balance, and the totals. The collection
    statements are this one too."""
    html_str = _render(
        "statement_pdf.html",
        company_settings,
        customer=customer,
        **customer_contact_names(customer, "statement"),
        activity=activity,
        as_of_date=as_of_date,
    )
    return render_pdf(html_str)


def generate_analytics_pdf(
    dashboard: dict, period: dict, company_settings: dict
) -> bytes:
    """Render the analytics dashboard snapshot as a printable PDF."""
    from app.services.terminology import terms_for

    template = _jinja_env.get_template("analytics_pdf.html")
    html_str = template.render(
        dashboard=dashboard,
        period=period,
        company=company_settings,
        terms=terms_for(company_settings),
        company_logo_data_uri=_company_logo_data_uri(company_settings),
        paper_size=paper_size_of(company_settings),
    )
    return render_pdf(html_str)


def _amount_to_words(amount) -> str:
    """Convert a decimal amount to words for check printing."""
    ones = [
        "",
        "One",
        "Two",
        "Three",
        "Four",
        "Five",
        "Six",
        "Seven",
        "Eight",
        "Nine",
        "Ten",
        "Eleven",
        "Twelve",
        "Thirteen",
        "Fourteen",
        "Fifteen",
        "Sixteen",
        "Seventeen",
        "Eighteen",
        "Nineteen",
    ]
    tens = [
        "",
        "",
        "Twenty",
        "Thirty",
        "Forty",
        "Fifty",
        "Sixty",
        "Seventy",
        "Eighty",
        "Ninety",
    ]

    def _int_to_words(n):
        if n == 0:
            return "Zero"
        if n < 0:
            return "Negative " + _int_to_words(-n)
        parts = []
        if n >= 1000000:
            parts.append(_int_to_words(n // 1000000) + " Million")
            n %= 1000000
        if n >= 1000:
            parts.append(_int_to_words(n // 1000) + " Thousand")
            n %= 1000
        if n >= 100:
            parts.append(ones[n // 100] + " Hundred")
            n %= 100
        if n >= 20:
            word = tens[n // 10]
            if n % 10:
                word += "-" + ones[n % 10]
            parts.append(word)
        elif n > 0:
            parts.append(ones[n])
        return " ".join(parts)

    amt = float(amount or 0)
    dollars = int(amt)
    cents = round((amt - dollars) * 100)
    return f"{_int_to_words(dollars)} and {cents:02d}/100"


def generate_collection_letter_pdf(
    customer, invoices, company_settings: dict, letter_type: str, total_due
) -> bytes:
    from datetime import date as _date

    html_str = _render(
        "collection_letter.html",
        company_settings,
        customer=customer,
        **customer_contact_names(customer, "collection"),
        invoices=invoices,
        letter_type=letter_type,
        total_due=total_due,
        today=_date.today(),
    )
    return render_pdf(html_str)


def generate_acknowledgment_letter_pdf(
    customer, gift: dict, irs: dict, company_settings: dict, body_html: str, today=None
) -> bytes:
    """A donor acknowledgment letter: letterhead, the rendered (sandboxed,
    autoescaped) body from the editable template, and the gift box with
    the IRS figures."""
    from datetime import date as _date

    html_str = _render(
        "acknowledgment_letter.html",
        company_settings,
        customer=customer,
        **customer_contact_names(customer, "acknowledgment"),
        gift=gift,
        irs=irs,
        body_html=body_html,
        today=today or _date.today(),
    )
    return render_pdf(html_str)


def generate_giving_statement_pdf(
    statements: list, company_settings: dict, year: int, opening_message: str = ""
) -> bytes:
    """Year-end giving statements, one per donor, a page break between
    them — one PDF prints as the January mailing.

    The ministry's own opening message and footer (#415) ride here for every
    output — the single PDF, the all-donors stack and the emailed copy all
    call this one function — so the three never drift. The opening message is
    the default giving-statement saved message (passed in, since this layer
    has no db); the footer is a company setting. Empty prints what printed
    before, minus the product-name footer."""
    return render_pdf(
        _render(
            "giving_statement_pdf.html",
            company_settings,
            statements=statements,
            year=year,
            opening_message=(opening_message or "").strip(),
            footer_text=(company_settings.get("giving_statement_footer") or "").strip(),
        )
    )


def check_print_options(company_settings: dict) -> dict:
    """The one reading of the check-printing settings (#440), shared by every
    check print path so none of them drift. `stock` is "plain" (the full
    voucher) or "preprinted" (values only, onto stock that carries the labels
    and lines); `nudge_x`/`nudge_y` are the inch shifts of the check portion,
    as floats so a zero nudge is falsy in the template (and emits no
    transform, keeping plain stock byte-for-byte unchanged)."""

    def _inches(key):
        try:
            return float(company_settings.get(key) or 0)
        except (TypeError, ValueError):
            return 0.0

    stock = company_settings.get("check_stock") or "plain"
    return {
        "stock": "preprinted" if stock == "preprinted" else "plain",
        "nudge_x": _inches("check_nudge_x_in"),
        "nudge_y": _inches("check_nudge_y_in"),
    }


def check_position(company_settings: dict) -> str:
    """Where the check face sits on the page (#727): "bottom" (stub / stub /
    check, the default) or "top" (check / voucher / voucher, QuickBooks
    Desktop's standard voucher stock). Read apart from check_print_options()
    so the stock and nudge options keep their shape; every check print path
    renders through render_checks_html(), which reads both."""
    return "top" if company_settings.get("check_position") == "top" else "bottom"


def blank_stock(company_settings: dict) -> dict:
    """The blank-stock options (#739): `on` prints the logo, the bank's name
    and city, the fractional routing number and the MICR line from each
    check's `bank_details`; `micr_amount` also encodes the amount in the
    MICR line. Read apart from check_print_options() so its shape holds."""
    return {
        "on": company_settings.get("check_blank_stock") == "true",
        "micr_amount": company_settings.get("check_micr_amount") == "true",
    }


def check_amount_figures(value, no_dollar_sign=False, asterisk_fill=False) -> str:
    """The amount in figures on the check face: "$1,234.56", or "1,234.56"
    when Settings -> Check Printing leaves the dollar sign off (#799), for
    stock that prints its own "$" beside the amount box. With the amount
    filled with asterisks (#1239) two asterisks lead the figures, after the
    sign when it prints ("$**1,234.56", "**1,234.56"), so nothing can be
    written in front of them. A negative amount keeps its minus sign first
    ("-$**25.00", "-**25.00"). Only the face's amount box reads it; the
    amount in words, the stubs and the vouchers print as they always have."""
    text = _format_currency(value)
    if no_dollar_sign:
        text = text.replace("$", "", 1)
    if asterisk_fill:
        # after the minus sign and the dollar sign, whichever print
        at = 1 if text.startswith("-") else 0
        if text.startswith("$", at):
            at += 1
        text = text[:at] + "**" + text[at:]
    return text


_jinja_env.filters["check_amount"] = check_amount_figures


def check_amount_no_dollar_sign(company_settings: dict) -> bool:
    """Whether the amount box prints without its dollar sign (#799). Read
    apart from check_print_options() so its shape holds; off unless the
    setting is "true"."""
    return company_settings.get("check_amount_no_dollar_sign") == "true"


def check_amount_asterisk_fill(company_settings: dict) -> bool:
    """Whether the amount box leads the figures with asterisks (#1239).
    Read apart from check_print_options() so its shape holds; off unless
    the setting is "true"."""
    return company_settings.get("check_amount_asterisk_fill") == "true"


# Where each field of the check layout (#749) sits on the face: the element
# an offset moves, and whether its size and weight go on a span around the
# value (the value's own line keeps its height, so nothing laid out after it
# moves and its baseline stays put) or on the element itself (the payee's
# address, several lines, last on the face).
_CHECK_FIELD_BOXES = {
    "payee": (".pay-to-line", True),
    "payee_address": (".payee-address", False),
    "date": (".check-date", True),
    "amount": (".amount-box", True),
    "amount_words": (".amount-words", True),
    "memo": (".memo-text", True),
}


def check_field_layout_css(company_settings: dict) -> tuple:
    """The per-field check layout (#749) as (css, wrapped): the rules that
    move, size and bold each field the layout names, and the fields whose
    value is printed in a span for its size and weight. ("", set()) when
    the layout is empty, so the face is exactly what it was before it."""
    from app.services.settings_service import check_field_layout

    layout = check_field_layout(company_settings.get("check_field_layout"))
    rules = []
    wrapped = set()
    for field, (box, wrap) in _CHECK_FIELD_BOXES.items():
        attrs = layout.get(field)
        if not attrs:
            continue
        x, y = attrs.get("x", 0), attrs.get("y", 0)
        if x or y:
            rules.append(
                f"    .check-area {box} {{ transform: translate({x:g}in, {y:g}in); }}"
            )
        look = []
        if "size" in attrs:
            look.append(f"font-size: {attrs['size']:g}pt;")
            if wrap:
                # one line at its own baseline: a wrapped second line would
                # sit on the first and push what follows down
                look.append("line-height: 0; white-space: nowrap;")
        if "bold" in attrs:
            look.append(f"font-weight: {'bold' if attrs['bold'] else 'normal'};")
        if look:
            target = f".check-field-{field}" if wrap else box
            rules.append(f"    .check-area {target} {{ {' '.join(look)} }}")
            if wrap:
                wrapped.add(field)
    if wrapped:
        # a value kept on one line may run past the face; the face keeps its
        # width (a flex item is otherwise as wide as its widest line)
        rules.insert(0, "    .check-area { min-width: 0; }")
    return "\n".join(rules), wrapped


# The check at the bottom, for check_payee_style(). Across the face, in
# inches: the face is letter's 8.5 in less the page's two 0.5 in margins and
# the body's 8 px each side, with 0.25 in of padding each side; the payee's
# line starts at that padding and is at least 4 in long; the amount box is
# right-aligned 0.25 in in from the face's right edge, its figures 14 pt,
# with 12 px of padding and a 2 px border each side (check_pdf.html).
_CHECK_FACE_WIDTH_IN = Decimal("7.5") - Decimal(16) / 96
_CHECK_FACE_PADDING_IN = Decimal("0.25")
_CHECK_PAYEE_MIN_WIDTH_IN = Decimal(4)
_CHECK_AMOUNT_INSET_IN = Decimal("0.25")
_CHECK_AMOUNT_SIZE_PT = Decimal(14)
_CHECK_AMOUNT_BOX_CHROME_IN = Decimal(28) / 96
_CHECK_PAYEE_SIZE_PT = Decimal(12)
# the face's fonts are monospaced, 0.6 em a letter (Courier New, Courier,
# Liberation Mono; DejaVu Sans Mono's 0.602 em is inside the clearance)
_CHECK_FACE_ADVANCE_EM = Decimal("0.6")
# what is left clear between the payee's last letter and the amount box's
# border: small, so that a name that already cleared the box keeps every
# letter (the letters are 0.1 in apart at 12 pt)
_CHECK_PAYEE_CLEARANCE_IN = Decimal("0.02")
# Down the face, in points, as WeasyPrint lays it out: the amount box's
# border runs 24.86 pt down from its top edge, whatever the size of its
# figures (a per-field size sets them in a span that takes no line height).
# The payee's baseline sits 15.36 pt below the box's top edge with no
# address line under the company's name, 27.6 pt with one and 36.48 pt with
# two, at any payee size up to 12 pt (a larger one moves it down). The
# lowest a name's letters reach above the baseline is a lowercase letter's
# height, a little over 0.5 em. Only a name whose letters reach at least a
# point into the box's height, and are at least a point below its top,
# prints over the box: with two address lines the name is clear of it.
_CHECK_AMOUNT_BOX_HEIGHT_PT = Decimal("24.86")
_CHECK_PAYEE_BASELINE_PT = (Decimal("15.36"), Decimal("27.6"), Decimal("36.48"))
_CHECK_PAYEE_LOW_TOP_EM = Decimal("0.5")
_CHECK_PAYEE_OVERLAP_PT = Decimal(1)
# A cut line clips to its own height, the 12 pt line's: a payee set larger
# than that would lose the tops and bottoms of its letters, so it is not cut
_CHECK_PAYEE_CUT_MAX_PT = Decimal(12)
# the company's name (11 pt) and each address line (8 pt) above the payee
# must surely take one line each for the face to know where the payee is;
# a logo on blank stock takes 1.25 in of their width
_CHECK_COMPANY_NAME_PT = Decimal(11)
_CHECK_COMPANY_ADDRESS_PT = Decimal(8)
_CHECK_LOGO_MARGIN_IN = Decimal("1.25")
_CHECK_LINE_SPARE_IN = Decimal("0.1")


# The characters the face's own font draws, each 0.6 em wide: the ones
# Courier New and Liberation Mono both have (Latin, the Greek and Cyrillic
# alphabets, and the punctuation a name is typed with). Any other character
# is drawn from whatever font the system falls back to, at a width the face
# cannot know: a circled digit (U+2460 on) prints about 1 em wide.
_CHECK_FACE_CHARACTERS = (
    (0x0020, 0x007E),
    (0x00A0, 0x017F),
    (0x0384, 0x03CE),
    (0x0400, 0x045F),
    (0x2013, 0x2014),
    (0x2018, 0x2019),
    (0x201C, 0x201D),
    (0x2022, 0x2022),
    (0x2026, 0x2026),
    (0x20AC, 0x20AC),
    (0x2122, 0x2122),
)


def _check_payee_letters(payee: str):
    """How many letter widths the payee's name takes in the face's
    monospaced font, a combining mark none; None when the name holds a
    character the face's font does not draw, whose width is not known."""
    letters = 0
    for ch in payee:
        if unicodedata.combining(ch):
            continue
        code = ord(ch)
        if unicodedata.category(ch) == "Cn" or not any(
            first <= code <= last for first, last in _CHECK_FACE_CHARACTERS
        ):
            return None
        letters += 1
    return letters


def _check_company_address_lines(company: dict, logo: bool):
    """How many address lines the face prints under the company's name (0,
    1 or 2), as check_pdf.html prints them; None when the face cannot be
    sure where the payee's line then sits: the name or a line may take two
    lines, or holds a character the face's font does not draw."""

    def text(key):
        # as the template prints it: a missing value is "", None is "None"
        return str(company[key]) if key in company else ""

    def one_line(value, size_pt):
        letters = _check_payee_letters(value)
        if letters is None or not value.strip():
            return False
        room = _CHECK_FACE_WIDTH_IN - 2 * _CHECK_FACE_PADDING_IN - _CHECK_LINE_SPARE_IN
        if logo:
            room -= _CHECK_LOGO_MARGIN_IN
        return letters * _CHECK_FACE_ADVANCE_EM * size_pt / 72 <= room

    if not one_line(text("company_name") or "Company", _CHECK_COMPANY_NAME_PT):
        return None
    lines = []
    if company.get("company_address1"):
        lines.append(text("company_address1"))
    if company.get("company_city"):
        lines.append(
            f"{text('company_city')}, {text('company_state')} {text('company_zip')}"
        )
    if not all(one_line(line, _CHECK_COMPANY_ADDRESS_PT) for line in lines):
        return None
    return len(lines)


def _check_payee_meets_the_box(layout: dict, company: dict, logo: bool) -> bool:
    """Whether a long payee's letters, with the check at the bottom, would
    surely print over the amount box: its line shares the box's height. Not
    when an address line or two under the company's name puts it below the
    box, or the per-field layout's offsets move it clear, or the face cannot
    be sure (see _check_company_address_lines), or the payee is set larger
    than a cut line holds whole."""
    payee_attrs = layout.get("payee") or {}
    amount = layout.get("amount") or {}
    size = Decimal(str(payee_attrs.get("size", _CHECK_PAYEE_SIZE_PT)))
    if size > _CHECK_PAYEE_CUT_MAX_PT:
        return False
    lines = _check_company_address_lines(company, logo)
    if lines is None:
        return False
    # the per-field layout's offsets move the payee and the box down
    baseline = (
        _CHECK_PAYEE_BASELINE_PT[lines]
        + Decimal(str(payee_attrs.get("y", 0))) * 72
        - Decimal(str(amount.get("y", 0))) * 72
    )
    top = baseline - _CHECK_PAYEE_LOW_TOP_EM * size
    return (
        top <= _CHECK_AMOUNT_BOX_HEIGHT_PT - _CHECK_PAYEE_OVERLAP_PT
        and baseline >= _CHECK_PAYEE_OVERLAP_PT
    )


def check_payee_style(
    position: str,
    amount_text: str,
    layout: dict,
    payee: str,
    company: dict,
    logo: bool = False,
) -> str:
    """The payee line's inline style on the check face: "" for a line that
    prints exactly as it always has; for a long name that would print over
    the amount box, the widest the line may run, a clearance short of the
    box's left edge. check_pdf.html cuts such a line there with an ellipsis
    (.payee-cut).

    Only the check at the bottom, and only where the payee's line shares
    the amount box's height (_check_payee_meets_the_box): a name the box
    is not beside prints whole, as it always has. With the check on top
    every line prints as it always has (cut at its own longest, 5.2 in).

    The amount box is right-aligned, so its left edge follows from the
    figures it holds (the dollar sign and the asterisks included), their
    size and the per-field layout's offsets (#749). The room is rounded
    down to 0.0001 in; a room narrower than the line's own minimum width
    takes the minimum down with it. A name within a letter of the room is
    cut by the same rule, so a name the estimate misjudges by a letter is
    still cut rather than printed over the box. A name with a character the
    face's font does not draw (a wide East Asian one, a symbol from a
    fallback font) always carries the room, so the line itself stops short
    of the box whatever its letters measure; such a name that fits prints
    where it would have."""
    payee = payee or ""
    if position == "top" or not any(ch.isalnum() for ch in payee):
        return ""
    if not _check_payee_meets_the_box(layout, company, logo):
        return ""
    amount = layout.get("amount") or {}
    payee_attrs = layout.get("payee") or {}
    size_pt = Decimal(str(amount.get("size", _CHECK_AMOUNT_SIZE_PT)))
    figures = Decimal(len(amount_text)) * _CHECK_FACE_ADVANCE_EM * size_pt / 72
    box_left = (
        _CHECK_FACE_WIDTH_IN
        - _CHECK_AMOUNT_INSET_IN
        - _CHECK_AMOUNT_BOX_CHROME_IN
        - figures
        + Decimal(str(amount.get("x", 0)))
    )
    room = (
        box_left
        - _CHECK_FACE_PADDING_IN
        - Decimal(str(payee_attrs.get("x", 0)))
        - _CHECK_PAYEE_CLEARANCE_IN
    )
    room = max(room, Decimal(0)).quantize(Decimal("0.0001"), rounding=ROUND_FLOOR)
    payee_size = Decimal(str(payee_attrs.get("size", _CHECK_PAYEE_SIZE_PT)))
    letter = _CHECK_FACE_ADVANCE_EM * payee_size / 72
    letters = _check_payee_letters(payee)
    if letters is not None and (letters + 1) * letter <= room:
        return ""
    width = f"{room.normalize():f}in"
    style = f"max-width: {width};"
    if room < _CHECK_PAYEE_MIN_WIDTH_IN:
        style += f" min-width: {width};"
    return style


def _blank_stock_fields(check_data: dict, micr_amount: bool) -> None:
    """The bank's lines and the MICR line of one check on blank stock, from
    its `bank_details`; a check without routing and account numbers prints
    no MICR line (the print routes refuse it before it gets here)."""
    from decimal import Decimal

    from app.services.micr import micr_line, micr_svg

    bank = check_data.get("bank_details") or {}
    check_data["bank_name"] = bank.get("bank_name", "")
    check_data["bank_city_state"] = bank.get("bank_city_state", "")
    check_data["fractional_routing"] = bank.get("fractional_routing", "")
    check_data["micr_svg"] = ""
    if bank.get("routing_number") and bank.get("account_number"):
        line = micr_line(
            bank["routing_number"],
            bank["account_number"],
            check_data.get("check_number", ""),
            check_data.get("amount") if micr_amount else None,
        )
        check_data["micr_line"] = line
        # the sheet's width; its height takes in the clear band
        check_data["micr_svg"] = micr_svg(line, Decimal("8.5"), Decimal("0.625"))


def render_check_html(check_data: dict, company_settings: dict, options=None) -> str:
    """The check face as HTML. Checks print on stock that already carries the
    bank's and the company's marks, so this is the one document that
    deliberately bypasses _render() and gets no logo, unless it prints on
    blank stock (#739, blank_stock()), which carries nothing. The stock choice and
    alignment nudge come from check_print_options(); pass ``options={}`` to
    render with none of that context (the pre-#440 face, for a byte-for-byte
    comparison)."""
    return render_checks_html([check_data], company_settings, options)


def render_checks_html(checks: list, company_settings: dict, options=None) -> str:
    """One or more checks, each on its own page of the 3-per-page stock
    (two stubs and the check, or the check and two vouchers when the check
    position is "top", #727), in the order given (#603)."""
    template = _jinja_env.get_template("check_pdf.html")
    for check_data in checks:
        check_data["amount_words"] = _amount_to_words(check_data.get("amount", 0))
    opts = check_print_options(company_settings) if options is None else options
    blank = blank_stock(company_settings)
    extra = {}
    if blank["on"]:
        # blank stock carries nothing, so the face prints its labels and
        # lines whatever the stock setting says
        opts = {**opts, "stock": "plain"}
        for check_data in checks:
            _blank_stock_fields(check_data, blank["micr_amount"])
        extra = {"blank": True, "logo": _company_logo_data_uri(company_settings)}
    field_css, field_wrap = check_field_layout_css(company_settings)
    position = check_position(company_settings)
    no_dollar_sign = check_amount_no_dollar_sign(company_settings)
    asterisk_fill = check_amount_asterisk_fill(company_settings)
    from app.services.settings_service import check_field_layout

    layout = check_field_layout(company_settings.get("check_field_layout"))
    logo = bool(extra.get("logo"))
    # where each check's payee line is cut, if it is: short of its amount box
    payee_styles = [
        check_payee_style(
            position,
            check_amount_figures(
                check_data.get("amount", 0), no_dollar_sign, asterisk_fill
            ),
            layout,
            str(check_data.get("payee") or ""),
            company_settings,
            logo,
        )
        for check_data in checks
    ]
    return template.render(
        checks=checks,
        company=company_settings,
        position=position,
        payee_styles=payee_styles,
        payee_cut=any(payee_styles),
        field_css=field_css,
        field_wrap=field_wrap,
        no_dollar_sign=no_dollar_sign,
        asterisk_fill=asterisk_fill,
        **opts,
        **extra,
    )


def generate_check_pdf(check_data: dict, company_settings: dict) -> bytes:
    return render_pdf(render_check_html(check_data, company_settings))


def generate_checks_pdf(checks: list, company_settings: dict) -> bytes:
    return render_pdf(render_checks_html(checks, company_settings))


def generate_report_pdf(
    sections: list, company_settings: dict, landscape: bool = False, pack=None
) -> bytes:
    """Render one or more financial-report sections into a single PDF.

    sections: [{title, period, columns: [...], rows: [{cells, style}]}]
    Paper size comes from the pdf_paper_size setting (letter | a4) so US
    and international installs both print natively; `landscape` turns the
    page on its side for a grid with a column per class or job (#232).
    `pack` is the Financial Statements Pack's front matter and legend
    (render_report_html); every other report leaves it out.
    """
    return render_pdf(
        render_report_html(sections, company_settings, landscape, pack=pack)
    )


def render_report_html(
    sections: list, company_settings: dict, landscape: bool = False, pack=None
) -> str:
    """The page a report PDF is rendered from (report_pdf.html), for a
    print page that has no PDF route of its own to run (the Budgets sheet
    and Budget vs Actual, NEW-208).

    `pack` (the Financial Statements Pack only, #1446): a dict with any of
    `cover` ({period, contents, basis_wording}), `letter`
    (statements_pack.letter), `legend` (a line printed at the foot of every
    statement page, beside the page number) and `basis_wording` (a line
    under each statement's title). Without it the page is as it always was.
    """
    from datetime import date

    from markupsafe import Markup

    from app.services.statements_pack import css_string

    legend = ((pack or {}).get("legend") or "").strip()
    return _render(
        "report_pdf.html",
        company_settings,
        sections=sections,
        paper_size=paper_size_of(company_settings),
        landscape=landscape,
        generated_on=date.today().isoformat(),
        pack=pack or None,
        # the legend as a CSS string for the margin box: every character
        # but a letter, digit or space hex-escaped (statements_pack.css_string)
        pack_legend_css=Markup(css_string(legend)) if legend else None,
    )
