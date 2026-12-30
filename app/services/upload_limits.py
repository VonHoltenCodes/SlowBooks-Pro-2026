# ============================================================================
# Upload size limits — shared guard for every file-upload endpoint.
#
# Reading `await file.read()` unbounded lets one authenticated request
# buffer an arbitrarily large body into memory. Every upload route reads
# through read_limited() instead, with a cap matched to what the endpoint
# actually ingests. Logo uploads (app/routes/uploads.py) and attachments
# (app/routes/attachments.py) had their own caps first; the constants
# here centralize the policy for the import endpoints.
#
# Ported concept from the joelmacklow fork's upload_limits service.
# ============================================================================

import io
import zipfile

from fastapi import HTTPException, UploadFile

# Text imports (CSV/IIF/OFX bank files) are far smaller than binary media;
# 20 MB is orders of magnitude above any real statement or ledger export.
MAX_IMPORT_BYTES = 20 * 1024 * 1024


async def read_limited(
    file: UploadFile, max_bytes: int = MAX_IMPORT_BYTES, label: str = "File"
) -> bytes:
    """Read an UploadFile, rejecting bodies over max_bytes with a 413.

    Reads max_bytes + 1 so oversize detection doesn't require buffering
    the whole oversized body.
    """
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413,
            # label + ...: a label built with said() keeps the file's name
            detail=label + f" is too large (limit {max_bytes // (1024 * 1024)} MB).",
        )
    return content


# ----------------------------------------------------------------------------
# What an upload may expand to once it is opened.
#
# The caps above are on the bytes sent. A workbook or a zip is compressed,
# a sheet says how large it is, and an image says how many pixels it has, so
# each is also held to what it becomes when read. Every limit sits well
# above what a real export, bank file or phone photo comes to.
# ----------------------------------------------------------------------------

# An .xlsx is a zip of XML parts. A workbook whose upload fits the 20 MB cap
# holds real data of perhaps ten times that, so 250 MB for all its parts and
# 200 MB for any one part is beyond what a real workbook reaches. A part the
# reader takes whole (styles, the workbook's own list of sheets) is held to
# 32 MB; only sheets and the shared strings are ever larger, and those are
# read in pieces.
MAX_WORKBOOK_EXPANDED_BYTES = 250 * 1024 * 1024
MAX_WORKBOOK_PART_BYTES = 200 * 1024 * 1024
MAX_WORKBOOK_WHOLE_PART_BYTES = 32 * 1024 * 1024

# What one part's XML may hold, counted as it is read (_CheckedPart): the
# rows Excel has, more shared strings than an upload of 20 MB can carry,
# every column of one row with room to spare, and far more formats, links
# and merged ranges than Excel writes.
MAX_SHEET_ROWS = 1_048_576
MAX_SHARED_STRINGS = 3_000_000
MAX_ELEMENTS_IN_A_ROW = 200_000
MAX_ELEMENTS_OUTSIDE_ROWS = 500_000
MAX_ROW_BYTES = 16 * 1024 * 1024

# Workbooks and zips read at one time, each in a worker thread: one more
# waits its turn, so what the reads hold in memory together has a ceiling.
MAX_READS_AT_ONCE = 2
_reads_at_once = None

# Cells one sheet may hold, blank ones counted: every row Excel has
# (1,048,576) at about 24 columns. A sheet's own statement of its size is
# not taken on trust (bounded_rows).
MAX_WORKBOOK_CELLS = 25_000_000

# Characters a sheet may come to as CSV text where the route has no smaller
# limit of its own.
MAX_WORKBOOK_TEXT_CHARS = 128 * 1024 * 1024

# A zip of export files (the migration page): the files it may hold, and
# what the ones that are read may come to unzipped, for the whole request.
MAX_ZIP_MEMBERS = 2000
MAX_ZIP_EXPANDED_BYTES = 250 * 1024 * 1024

# Pixels an uploaded image may have before it is decoded. A phone photo is
# 12 to 50 megapixels; 100 leaves room above the largest.
MAX_IMAGE_PIXELS = 100_000_000
# An image enlarged for reading is enlarged to at most this many pixels.
MAX_ENLARGED_PIXELS = 40_000_000

SCAN_IMAGE_FORMATS = ("PNG", "JPEG", "WEBP")
LOGO_IMAGE_FORMATS = ("PNG", "JPEG", "GIF", "WEBP")


def _megabytes(count: int) -> int:
    return count // (1024 * 1024)


def workbook_too_large() -> HTTPException:
    return HTTPException(
        status_code=413,
        detail=(
            "The workbook is too large to open: more than "
            f"{_megabytes(MAX_WORKBOOK_EXPANDED_BYTES)} MB of contents once "
            "unzipped, or more rows, text or formats than a workbook of that "
            "size holds. Split it into smaller files, or "
            "save the sheet as CSV and upload that."
        ),
    )


def sheet_too_large() -> HTTPException:
    return HTTPException(
        status_code=413,
        detail=(
            f"The sheet is too large to read: more than {MAX_WORKBOOK_CELLS:,} "
            "cells, blank ones included. Delete the unused rows and columns "
            "past the data and save it again, or save the sheet as CSV and "
            "upload that."
        ),
    )


def sheet_text_too_large() -> HTTPException:
    return HTTPException(
        status_code=413,
        detail=(
            "The sheet is too large to read: its text comes to more than "
            f"{_megabytes(MAX_WORKBOOK_TEXT_CHARS)} MB. Split it into smaller "
            "files and upload those."
        ),
    )


async def read_in_worker(reader, *args, **kwargs):
    """Run a workbook or zip read off the event loop, in a worker thread of
    its own allowance (MAX_READS_AT_ONCE at a time, apart from the threads
    the other routes run on), and answer with what it returns or raises."""
    import functools

    import anyio

    global _reads_at_once
    if _reads_at_once is None:
        _reads_at_once = anyio.CapacityLimiter(MAX_READS_AT_ONCE)
    return await anyio.to_thread.run_sync(
        functools.partial(reader, *args, **kwargs), limiter=_reads_at_once
    )


class _CheckedPart:
    """One part of a workbook as the reader reads it, its XML counted on
    the way through: the reader is handed nothing past a limit, and nothing
    that is not plain XML (a part with a document type declaration, or in an
    encoding or shape the strict parser does not take, is not read).

    A row (or one shared string) is what the reader holds at a time, so the
    counts are rows, strings, the elements inside one of them, the elements
    outside all of them, and the bytes that pass without one ending."""

    def __init__(self, member, size: int):
        from xml.parsers import expat

        self._member = member
        self._size = size
        self._fed = 0
        self._mark = 0
        self._depth = 0
        self._record_depth = 0
        self._inside = 0
        self._outside = 0
        self._records = {"row": 0, "si": 0}
        self._error = expat.ExpatError
        self._parser = expat.ParserCreate()
        self._parser.StartElementHandler = self._start
        self._parser.EndElementHandler = self._end
        self._parser.StartDoctypeDeclHandler = self._doctype

    def _doctype(self, *args):
        raise OSError("a workbook part with a document type declaration is not read")

    def _start(self, name, attrs):
        self._depth += 1
        if self._record_depth:
            self._inside += 1
            if self._inside > MAX_ELEMENTS_IN_A_ROW:
                raise workbook_too_large()
            return
        self._mark = self._parser.CurrentByteIndex
        kind = name.rpartition(":")[2]
        if kind in self._records:
            self._records[kind] += 1
            if (
                self._records["row"] > MAX_SHEET_ROWS
                or self._records["si"] > MAX_SHARED_STRINGS
            ):
                raise workbook_too_large()
            self._record_depth = self._depth
            self._inside = 0
            return
        self._outside += 1
        if self._outside > MAX_ELEMENTS_OUTSIDE_ROWS:
            raise workbook_too_large()

    def _end(self, name):
        if self._depth == self._record_depth:
            self._record_depth = 0
        if not self._record_depth:
            self._mark = self._parser.CurrentByteIndex
        self._depth -= 1

    def read(self, size=-1):
        if size is None or size < 0:
            if self._size > MAX_WORKBOOK_WHOLE_PART_BYTES:
                raise workbook_too_large()
            data = self._member.read(MAX_WORKBOOK_WHOLE_PART_BYTES + 1)
        else:
            data = self._member.read(size)
        if not data:
            return data
        self._fed += len(data)
        try:
            self._parser.Parse(data, False)
        except self._error as exc:
            raise OSError("a workbook part is not XML the reader takes") from exc
        if self._fed - self._mark > MAX_ROW_BYTES:
            raise workbook_too_large()
        return data

    def close(self):
        self._member.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class _CheckedArchive(zipfile.ZipFile):
    """The workbook's zip as the reader opens its parts: each one comes
    through _CheckedPart."""

    def open(self, name, mode="r", pwd=None, *, force_zip64=False):
        member = super().open(name, mode, pwd, force_zip64=force_zip64)
        if mode != "r":
            return member
        info = name if isinstance(name, zipfile.ZipInfo) else self.getinfo(name)
        return _CheckedPart(member, info.file_size)


def open_workbook(raw: bytes, *, data_only: bool):
    """The uploaded .xlsx opened read-only, held to the limits above. Every
    route that reads a workbook opens it here.

    The sizes its parts say they expand to are added up before anything is
    read, and each part is then counted as the reader takes it. Over a
    limit is a 413 that says so. Anything else that keeps the file from
    opening (not a zip, not a workbook) is raised as it comes, for the
    caller to answer in its own words."""
    from openpyxl.reader.excel import ExcelReader

    total = 0
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        for info in archive.infolist():
            total += info.file_size
            if (
                info.file_size > MAX_WORKBOOK_PART_BYTES
                or total > MAX_WORKBOOK_EXPANDED_BYTES
            ):
                raise workbook_too_large()
    # load_workbook(read_only=True), with the reader's zip replaced by the
    # one that counts what is read from it
    reader = ExcelReader(io.BytesIO(raw), read_only=True, data_only=data_only)
    reader.archive.close()
    reader.archive = _CheckedArchive(io.BytesIO(raw))
    reader.read()
    return reader.wb


def bounded_rows(sheet):
    """A read-only sheet's rows as tuples of values, as iter_rows gives
    them, with the cells counted as they are read (blank ones too) and the
    read stopped with a 413 past MAX_WORKBOOK_CELLS.

    The rows and columns the file holds are what is read, not the size the
    sheet states: a stated size smaller than the data loses nothing, and a
    row is filled out to the stated width only when that size is one the
    limit allows."""
    limit = MAX_WORKBOOK_CELLS
    width = sheet.max_column or 0
    if width * (sheet.max_row or 0) > limit:
        width = 0
    sheet.reset_dimensions()
    seen = 0
    rows = sheet.iter_rows(values_only=True)
    while True:
        try:
            row = next(rows, None)
        except OSError:
            # what _CheckedPart says of a sheet it does not hand on
            raise HTTPException(
                status_code=400,
                detail="The .xlsx file could not be read as an Excel workbook.",
            )
        if row is None:
            return
        row = tuple(row)
        if len(row) < width:
            row += (None,) * (width - len(row))
        seen += len(row) or 1
        if seen > limit:
            raise sheet_too_large()
        yield row


def zip_too_large(filename: str | None) -> HTTPException:
    from app.services.terminology import said

    return HTTPException(
        status_code=413,
        detail=said("{}", filename or "The zip file")
        + (
            " is too large once unzipped (limit "
            f"{_megabytes(MAX_ZIP_EXPANDED_BYTES)} MB for the files in one "
            "upload). Upload its files a few at a time."
        ),
    )


def zip_too_many(filename: str | None) -> HTTPException:
    from app.services.terminology import said

    return HTTPException(
        status_code=413,
        detail=said("{}", filename or "The zip file")
        + (
            f" holds too many files (limit {MAX_ZIP_MEMBERS:,}). Upload only "
            "the export's own files."
        ),
    )


def read_zip_member(archive, info, limit: int) -> bytes | None:
    """One member of a zip, or None when it comes to more than `limit`
    bytes unzipped. The size the zip states is checked first and the read
    itself stops at the limit, whatever the zip states."""
    if info.file_size > limit:
        return None
    with archive.open(info) as member:
        data = member.read(limit + 1)
    return None if len(data) > limit else data


class ImageTooLarge(ValueError):
    """An image with more pixels than the limit; str() is for the person."""


def open_image(data: bytes, formats, max_pixels: int | None = None):
    """The image opened (its header read, no pixels decoded) by one of the
    named formats only, or ImageTooLarge when it has more pixels than
    `max_pixels` (MAX_IMAGE_PIXELS when not given). Any other failure is
    Pillow's own exception."""
    from PIL import Image

    limit = MAX_IMAGE_PIXELS if max_pixels is None else max_pixels
    megapixels = max(1, limit // 1_000_000)
    try:
        img = Image.open(io.BytesIO(data), formats=list(formats))
    except Image.DecompressionBombError as exc:
        raise ImageTooLarge(
            f"The image is too large to read (limit {megapixels} megapixels). "
            "Save a smaller copy and upload that."
        ) from exc
    if img.width * img.height > limit:
        size = f"{img.width:,} x {img.height:,}"
        img.close()
        raise ImageTooLarge(
            f"The image is too large to read: {size} pixels (limit "
            f"{megapixels} megapixels). Save a smaller copy and upload that."
        )
    return img


def enlargement(width: int, height: int, wanted: int, max_factor: int) -> int:
    """The whole-number factor an image of this size is enlarged by: the
    one wanted, held to `max_factor` and to MAX_ENLARGED_PIXELS for the
    result, and never below 1 (an image is not refused for being small or
    for being large already)."""
    factor = max(1, min(int(wanted), max_factor))
    while factor > 1 and width * height * factor * factor > MAX_ENLARGED_PIXELS:
        factor -= 1
    return factor
