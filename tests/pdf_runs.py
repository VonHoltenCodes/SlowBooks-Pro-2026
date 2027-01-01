"""Reading a rendered PDF's text runs back with pypdf, for the tests that
check where a word printed.

``page.extract_text(visitor_text=...)`` hands over each run with the text
matrix at the run's start. Its text is not only what the page shows: where
two runs on a line are apart, pypdf adds a space of its own for the gap.
Through pypdf 7.1 that space came as a run by itself, which a reader that
skips blank runs never saw. From 7.2.0 it is put on the front of the run
that follows, whose matrix is still where that run's first shown glyph is.
So a run that reads " Oct 24, 2026" is one of two things: a string shown
with a space glyph first (the letter O is one glyph further right than the
matrix), or the string "Oct 24, 2026" with pypdf's space in front (the O
is at the matrix). The text alone cannot say which.

``extract_runs`` can: it counts the character codes the page really shows
between one run and the next (the Tj and TJ operands), and whatever the
run's text has beyond that count is pypdf's own. It gives the visitor one
more argument, ``lead``: how many space glyphs the run truly starts with.
The same on every pypdf the suite runs on, 5.x through 7.x.
"""

_SHOW = (b"Tj", b"TJ", b"'", b'"')


def _raw(item) -> bytes | None:
    """The bytes of a shown string, or None for a TJ array's number."""
    original = getattr(item, "get_original_bytes", None)
    if original is not None:
        return original()
    if isinstance(item, (bytes, bytearray)):
        return bytes(item)
    return None


def extract_runs(page, visit) -> None:
    """Call ``visit(text, cm, tm, font, size, lead)`` for every run of the
    page, ``lead`` being the number of leading spaces the page itself
    shows as glyphs (0 when the run's leading space is only pypdf's word
    for the gap before it)."""
    fonts = {}
    try:
        fonts = dict(page["/Resources"]["/Font"])
    except (KeyError, TypeError):
        pass
    state = {"shown": 0, "width": 1}

    def operand(operator, args, _cm, _tm):
        if operator == b"Tf" and args:
            font = fonts.get(args[0])
            subtype = font.get_object().get("/Subtype") if font is not None else None
            # a composite font's codes are two bytes each (WeasyPrint's
            # fonts are all Identity-H); a simple font's are one
            state["width"] = 2 if subtype == "/Type0" else 1
        elif operator in _SHOW and args:
            strings = args[0] if operator == b"TJ" else [args[-1]]
            for item in strings:
                raw = _raw(item)
                if raw is not None:
                    state["shown"] += len(raw) // state["width"]

    def text(run, cm, tm, font, size):
        shown, state["shown"] = state["shown"], 0
        added = max(0, len(run) - shown)
        lead = max(0, len(run) - len(run.lstrip()) - added)
        visit(run, cm, tm, font, size, lead)

    page.extract_text(visitor_operand_before=operand, visitor_text=text)
