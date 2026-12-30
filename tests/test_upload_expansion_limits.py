"""Limits on what an upload may expand to once it is opened.

The size caps of test_upload_limits.py are on the bytes sent. A workbook
and a zip are compressed, a sheet states its own size, and an image states
its pixels, so each is also held to what it becomes when read
(app/services/upload_limits.py). Every test here makes a small file and,
where a limit is tested, lowers the limit: nothing large is built.

Each refusal is paired with the ordinary file that still imports.
"""

import asyncio
import io
import zipfile

import openpyxl
import pytest
from fastapi import HTTPException
from PIL import Image

from app.routes import attachments as attachments_route
from app.routes import csv as csv_route
from app.routes import migration as migration_route
from app.routes import uploads as uploads_route
from app.services import ocr_regions, ocr_service, upload_limits

NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006"
_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


def _cell(ref: str, text: str) -> str:
    return f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>'


def _raw_workbook(
    sheet_data: str,
    dimension: str | None = None,
    after: str = "",
    strings: str = "",
    styles: str | None = None,
    prolog: str = "",
) -> bytes:
    """A one-sheet .xlsx written part by part, so a test says exactly what
    the sheet states about itself and what it holds."""
    stated = f'<dimension ref="{dimension}"/>' if dimension else ""
    parts = {
        "[Content_Types].xml": (
            f'<Types xmlns="{_PKG}/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            f'<Override PartName="/xl/workbook.xml" ContentType="{_TYPE}.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            f'ContentType="{_TYPE}.worksheet+xml"/>'
            '<Override PartName="/xl/sharedStrings.xml" '
            f'ContentType="{_TYPE}.sharedStrings+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            f'<Relationships xmlns="{_PKG}/relationships"><Relationship Id="rId1" '
            f'Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": (
            f'<workbook {NS} xmlns:r="{_REL}"><sheets>'
            '<sheet name="S" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            f'<Relationships xmlns="{_PKG}/relationships"><Relationship Id="rId1" '
            f'Type="{_REL}/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'
        ),
        "xl/worksheets/sheet1.xml": (
            f"{prolog}<worksheet {NS}>{stated}<sheetData>{sheet_data}</sheetData>"
            f"{after}</worksheet>"
        ),
        "xl/sharedStrings.xml": f"<sst {NS}>{strings}</sst>",
    }
    if styles is not None:
        parts["xl/styles.xml"] = styles
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, text in parts.items():
            archive.writestr(name, text)
    return out.getvalue()


def _names(names, dimension=None) -> bytes:
    rows = '<row r="1">' + _cell("A1", "name") + "</row>"
    for n, name in enumerate(names, start=2):
        rows += f'<row r="{n}">' + _cell(f"A{n}", name) + "</row>"
    return _raw_workbook(rows, dimension)


def _saved_workbook(rows) -> bytes:
    book = openpyxl.Workbook()
    for row in rows:
        book.active.append(row)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def _upload(raw: bytes, name: str = "list.xlsx"):
    return {"file": (name, io.BytesIO(raw), XLSX)}


def _png(width: int, height: int, fmt: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new("L", (width, height), 255).save(out, format=fmt)
    return out.getvalue()


def _size(png: bytes) -> tuple[int, int]:
    with Image.open(io.BytesIO(png)) as img:
        return img.size


# ── workbooks: ordinary files read as they always did ──────────────────────


def test_an_ordinary_workbook_imports(client, seed_accounts):
    raw = _saved_workbook([["name", "email"], ["Acme Supply", "ap@acme.example"]])
    r = client.post("/api/csv/import/customers", files=_upload(raw))
    assert r.status_code == 200, r.text
    assert not r.json().get("errors"), r.text
    assert client.get("/api/customers").json()[0]["name"] == "Acme Supply"


def test_a_saved_workbook_reads_the_same_through_both_readers():
    raw = _saved_workbook([["name", "amount"], ["Acme", 12.5], ["Bolt", None]])
    assert csv_route._xlsx_first_sheet_as_csv(raw) == "name,amount\nAcme,12.5\nBolt,\n"
    assert migration_route._sheet_as_csv(raw) == "name,amount\nAcme,12.5\nBolt,\n"


def test_a_row_is_still_filled_out_to_the_width_the_sheet_states():
    """A believable stated size is kept: short rows and the rows between
    are filled out to it, as the importers have always been handed them."""
    rows = '<row r="1">' + _cell("A1", "a") + '</row><row r="3">'
    rows += _cell("B3", "b") + "</row>"
    raw = _raw_workbook(rows, "A1:C3")
    assert migration_route._sheet_as_csv(raw) == "a,,\n,,\n,b,\n"


@pytest.mark.parametrize("dimension", [None, "A1", "A1:A2"])
def test_a_sheet_that_states_no_size_or_too_small_a_size_loses_nothing(dimension):
    """Some exporters write a size smaller than the data, or none: every
    row and every column still comes in."""
    rows = "".join(
        f'<row r="{n}">' + _cell(f"A{n}", f"a{n}") + _cell(f"C{n}", f"c{n}") + "</row>"
        for n in range(1, 6)
    )
    raw = _raw_workbook(rows, dimension)
    expected = "".join(f"a{n},,c{n}\n" for n in range(1, 6))
    assert csv_route._xlsx_first_sheet_as_csv(raw) == expected
    assert migration_route._sheet_as_csv(raw) == expected


def test_a_sheet_that_states_a_far_larger_size_reads_what_it_holds():
    """The stated size is not walked: the rows the file holds are read."""
    raw = _names(["Acme", "Bolt"], dimension="A1:XFD1048576")
    assert csv_route._xlsx_first_sheet_as_csv(raw) == "name\nAcme\nBolt\n"
    assert migration_route._sheet_as_csv(raw) == "name\nAcme\nBolt\n"


def test_a_formula_report_reads_its_computed_values():
    rows = '<row r="1"><c r="A1"><f>1+1</f><v>2</v></c>' + _cell("B1", "x") + "</row>"
    raw = _raw_workbook(rows, "A1:B1")
    assert migration_route._sheet_as_csv(raw, computed=True) == "2,x\n"
    assert migration_route._sheet_as_csv(raw) == "=1+1,x\n"


# ── workbooks: what is refused, and how ────────────────────────────────────


def _refused(call, status: int = 413) -> str:
    with pytest.raises(HTTPException) as caught:
        call()
    assert caught.value.status_code == status
    return caught.value.detail


def test_a_workbook_that_expands_past_the_limit_is_refused(client, monkeypatch):
    raw = _names(["Acme"])
    monkeypatch.setattr(upload_limits, "MAX_WORKBOOK_EXPANDED_BYTES", 500)
    r = client.post("/api/csv/import/customers", files=_upload(raw))
    assert r.status_code == 413
    assert "workbook is too large" in r.json()["detail"]
    assert "save the sheet as CSV" in r.json()["detail"]
    assert "too large" in _refused(lambda: migration_route._sheet_as_csv(raw))


def test_a_workbook_with_one_part_past_the_limit_is_refused(monkeypatch):
    raw = _names(["Acme"])
    monkeypatch.setattr(upload_limits, "MAX_WORKBOOK_PART_BYTES", 300)
    assert "too large" in _refused(lambda: csv_route._xlsx_first_sheet_as_csv(raw))


def test_a_part_the_reader_takes_whole_is_held_to_its_own_limit(monkeypatch):
    raw = _names(["Acme"])
    monkeypatch.setattr(upload_limits, "MAX_WORKBOOK_WHOLE_PART_BYTES", 100)
    assert "too large" in _refused(lambda: migration_route._sheet_as_csv(raw))


def test_cells_are_counted_blank_ones_too(client, monkeypatch):
    """Two real cells far apart are every cell between them to the reader:
    past the limit the read stops and says what to do."""
    rows = '<row r="1">' + _cell("A1", "name") + '</row><row r="400">'
    rows += _cell("ZZ400", "x") + "</row>"
    raw = _raw_workbook(rows)
    monkeypatch.setattr(upload_limits, "MAX_WORKBOOK_CELLS", 500)
    r = client.post("/api/csv/import/customers", files=_upload(raw))
    assert r.status_code == 413
    assert "more than 500 cells" in r.json()["detail"]
    assert "unused rows and columns" in r.json()["detail"]
    assert "cells" in _refused(lambda: migration_route._sheet_as_csv(raw))
    assert "cells" in _refused(lambda: migration_route._sheet_as_csv(raw, True))


def test_a_stated_size_past_the_limit_is_read_as_no_size(monkeypatch):
    raw = _names(["Acme"], dimension="A1:Z100")
    monkeypatch.setattr(upload_limits, "MAX_WORKBOOK_CELLS", 500)
    assert csv_route._xlsx_first_sheet_as_csv(raw) == "name\nAcme\n"


@pytest.mark.parametrize(
    "limit, workbook",
    [
        ("MAX_SHEET_ROWS", lambda: _names(["a", "b", "c", "d"])),
        (
            "MAX_SHARED_STRINGS",
            lambda: _raw_workbook("<row/>", strings="<si><t>a</t></si>" * 4),
        ),
        (
            "MAX_ELEMENTS_IN_A_ROW",
            lambda: _raw_workbook('<row r="1">' + '<c r="A1"/>' * 4 + "</row>"),
        ),
        (
            "MAX_ELEMENTS_OUTSIDE_ROWS",
            lambda: _raw_workbook(
                "<row/>",
                after="<mergeCells>"
                + '<mergeCell ref="A1:B2"/>' * 40
                + "</mergeCells>",
            ),
        ),
        (
            "MAX_ELEMENTS_OUTSIDE_ROWS",
            lambda: _raw_workbook(
                "<row/>",
                styles=f"<styleSheet {NS}><cellXfs>{'<xf/>' * 40}</cellXfs></styleSheet>",
            ),
        ),
    ],
)
def test_what_a_part_holds_is_counted_as_it_is_read(monkeypatch, limit, workbook):
    """Rows, shared strings, the cells of one row, and everything outside
    the rows (formats, merged ranges) each have a count a real workbook
    stays under; here the count is lowered to a handful."""
    raw = workbook()
    assert isinstance(csv_route._xlsx_first_sheet_as_csv(raw), str)
    monkeypatch.setattr(upload_limits, limit, 30 if "OUTSIDE" in limit else 3)
    assert "too large" in _refused(lambda: csv_route._xlsx_first_sheet_as_csv(raw))
    assert "too large" in _refused(lambda: migration_route._sheet_as_csv(raw))


def test_one_row_is_held_to_a_size(monkeypatch):
    raw = _names(["x" * 300_000])
    assert csv_route._xlsx_first_sheet_as_csv(raw).startswith("name\nxxx")
    monkeypatch.setattr(upload_limits, "MAX_ROW_BYTES", 100_000)
    assert "too large" in _refused(lambda: csv_route._xlsx_first_sheet_as_csv(raw))


def test_a_part_with_a_document_type_declaration_is_not_read():
    raw = _raw_workbook("<row/>", prolog="<!DOCTYPE worksheet [<!ENTITY a 'b'>]>")
    detail = _refused(lambda: csv_route._xlsx_first_sheet_as_csv(raw), 400)
    assert "could not" in detail.lower()
    detail = _refused(lambda: migration_route._sheet_as_csv(raw), 400)
    assert "could not be read" in detail


def test_a_report_sheet_is_held_to_a_text_size(client, monkeypatch):
    raw = _names(["Acme Supply Company"] * 20)
    monkeypatch.setattr(upload_limits, "MAX_WORKBOOK_TEXT_CHARS", 100)
    detail = _refused(lambda: migration_route._sheet_as_csv(raw))
    assert "its text comes to more than" in detail
    r = client.post(
        "/api/csv/import/qb-report?dry_run=true", files=_upload(raw, "report.xlsx")
    )
    assert r.status_code == 413, r.text


def test_not_a_workbook_is_still_the_400_it_was(client):
    r = client.post("/api/csv/import/customers", files=_upload(b"PK\x03\x04 nope"))
    assert r.status_code == 400
    assert r.json()["detail"] == "Could not read the .xlsx file as an Excel workbook."
    detail = _refused(lambda: migration_route._sheet_as_csv(b"not a zip"), 400)
    assert detail == "The .xlsx file could not be read as a workbook"


# ── workbooks and zips are read off the event loop ─────────────────────────


def _not_on_the_event_loop(seen: list, real):
    def reader(*args, **kwargs):
        try:
            asyncio.get_running_loop()
            seen.append("event loop")
        except RuntimeError:
            seen.append("worker thread")
        return real(*args, **kwargs)

    return reader


def test_a_list_import_reads_its_file_in_a_worker_thread(client, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(
        csv_route,
        "_read_tabular_upload",
        _not_on_the_event_loop(seen, csv_route._read_tabular_upload),
    )
    for entity in ("customers", "vendors", "items", "accounts", "invoices"):
        client.post(f"/api/csv/import/{entity}", files=_upload(_names(["Acme"])))
    assert seen == ["worker thread"] * 5


def test_a_report_and_a_migration_read_their_files_in_a_worker_thread(
    client, monkeypatch
):
    seen: list[str] = []
    for name in ("_sheet_as_csv", "_members"):
        real = getattr(migration_route, name)
        monkeypatch.setattr(migration_route, name, _not_on_the_event_loop(seen, real))
    raw = _names(["Acme"])
    client.post("/api/csv/import/qb-report?dry_run=true", files=_upload(raw, "r.xlsx"))
    assert seen == ["worker thread"]
    client.post(
        "/api/migration/qbo_export/dry-run",
        files=[("files", ("Journal.xlsx", io.BytesIO(raw), XLSX))],
    )
    assert seen == ["worker thread"] * 3


def test_reads_take_turns_past_the_allowance(monkeypatch):
    """No more than MAX_READS_AT_ONCE reads run together; the rest wait."""
    import threading
    import time

    monkeypatch.setattr(upload_limits, "MAX_READS_AT_ONCE", 2)
    monkeypatch.setattr(upload_limits, "_reads_at_once", None)
    lock = threading.Lock()
    running: list[int] = []
    most: list[int] = []

    def read(n):
        with lock:
            running.append(n)
            most.append(len(running))
        time.sleep(0.05)
        with lock:
            running.remove(n)
        return n

    async def five():
        return await asyncio.gather(
            *(upload_limits.read_in_worker(read, n) for n in range(5))
        )

    assert asyncio.run(five()) == [0, 1, 2, 3, 4]
    assert max(most) == 2


# ── migration zips ─────────────────────────────────────────────────────────


def _zip(members: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return out.getvalue()


def _kind(name: str):
    return "gl" if "journal" in name.lower() else None


def test_a_zip_gives_the_files_the_source_reads_and_names_the_rest():
    raw = _zip({"Journal.csv": b"a,b\n1,2\n", "Notes.txt": b"x" * 5000})
    assert migration_route._members("Export.zip", raw, _kind) == [
        ("Journal.csv", b"a,b\n1,2\n"),
        ("Notes.txt", None),
    ]
    # with no source to ask, every member is read, as before
    assert migration_route._members("Export.zip", raw)[1] == ("Notes.txt", b"x" * 5000)


def test_a_member_the_source_does_not_use_is_not_read_or_counted(monkeypatch):
    raw = _zip({"Journal.csv": b"a,b\n1,2\n", "Notes.txt": b"x" * 5000})
    monkeypatch.setattr(upload_limits, "MAX_ZIP_EXPANDED_BYTES", 1000)
    assert migration_route._members("Export.zip", raw, _kind)[0][1] == b"a,b\n1,2\n"


def test_a_zip_that_unzips_past_the_limit_is_refused(client, monkeypatch):
    raw = _zip({"Journal.csv": b"a,b\n" + b"1,2\n" * 1000})
    monkeypatch.setattr(upload_limits, "MAX_ZIP_EXPANDED_BYTES", 1000)
    r = client.post(
        "/api/migration/qbo_export/dry-run",
        files=[("files", ("Export.zip", io.BytesIO(raw), "application/zip"))],
    )
    assert r.status_code == 413
    assert r.json()["detail"].startswith("Export.zip is too large once unzipped")


def test_the_unzipped_limit_is_for_the_whole_request(client, monkeypatch):
    raw = _zip({"Journal.csv": b"a,b\n" + b"1,2\n" * 150})
    monkeypatch.setattr(upload_limits, "MAX_ZIP_EXPANDED_BYTES", 1000)
    one = [("files", ("One.zip", io.BytesIO(raw), "application/zip"))]
    two = one + [("files", ("Two.zip", io.BytesIO(raw), "application/zip"))]
    assert (
        client.post("/api/migration/qbo_export/dry-run", files=one).status_code != 413
    )
    r = client.post("/api/migration/qbo_export/dry-run", files=two)
    assert r.status_code == 413
    assert r.json()["detail"].startswith("Two.zip is too large once unzipped")


def test_a_zip_of_too_many_files_is_refused(client, monkeypatch):
    raw = _zip({f"Notes {n}.txt": b"x" for n in range(6)})
    monkeypatch.setattr(upload_limits, "MAX_ZIP_MEMBERS", 5)
    r = client.post(
        "/api/migration/qbo_export/dry-run",
        files=[("files", ("Export.zip", io.BytesIO(raw), "application/zip"))],
    )
    assert r.status_code == 413
    assert r.json()["detail"].startswith("Export.zip holds too many files")


def test_a_member_is_read_no_further_than_the_limit():
    raw = _zip({"Journal.csv": b"1,2\n" * 100})
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        info = archive.infolist()[0]
        assert upload_limits.read_zip_member(archive, info, 400) == b"1,2\n" * 100
        assert upload_limits.read_zip_member(archive, info, 399) is None


# ── images ─────────────────────────────────────────────────────────────────


def test_a_page_image_is_enlarged_as_before():
    png, factor = ocr_service.preprocess_page(_png(300, 600))
    assert factor == 3
    assert _size(png) == (900, 1800)
    png, factor = ocr_service.preprocess_page(_png(400, 2000))
    assert factor == 1
    assert _size(png) == (400, 2000)


def test_the_enlargement_is_held_to_a_factor_and_a_size(monkeypatch):
    """A short, wide image is enlarged less: it is not refused, and what
    it becomes stays within the limit."""
    png, factor = ocr_service.preprocess_page(_png(3000, 2))
    assert factor == ocr_service.MAX_UPSCALE_FACTOR
    assert _size(png) == (3000 * factor, 2 * factor)
    monkeypatch.setattr(upload_limits, "MAX_ENLARGED_PIXELS", 60_000)
    png, factor = ocr_service.preprocess_page(_png(3000, 2))
    assert factor == 3
    assert _size(png) == (9000, 6)
    monkeypatch.setattr(upload_limits, "MAX_ENLARGED_PIXELS", 10)
    assert ocr_service.preprocess_page(_png(3000, 2))[1] == 1


def test_an_image_past_the_pixel_limit_is_not_decoded(client, monkeypatch):
    monkeypatch.setattr(upload_limits, "MAX_IMAGE_PIXELS", 10_000)
    big = _png(200, 100)
    with pytest.raises(ocr_service.OCRRuntimeError, match="200 x 100 pixels"):
        ocr_service.preprocess_page(big)
    with pytest.raises(ocr_regions.RegionError, match="too large to read"):
        ocr_regions._load_image(big)
    r = client.post("/api/ocr/receipt", files={"file": ("r.png", big, "image/png")})
    assert r.status_code == 413
    assert "The image is too large to read: 200 x 100 pixels" in r.json()["detail"]
    # an image within the limit is not refused for its size
    ok = client.post(
        "/api/ocr/receipt", files={"file": ("r.png", _png(100, 100), "image/png")}
    )
    assert ok.status_code != 413


def test_a_region_is_enlarged_less_when_it_is_large(monkeypatch):
    img = ocr_regions._load_image(_png(200, 100))
    assert _size(ocr_regions._prepare_region(img, 0, 0, 200, 100)) == (600, 300)
    monkeypatch.setattr(upload_limits, "MAX_ENLARGED_PIXELS", 90_000)
    assert _size(ocr_regions._prepare_region(img, 0, 0, 200, 100)) == (400, 200)
    monkeypatch.setattr(upload_limits, "MAX_ENLARGED_PIXELS", 10)
    assert _size(ocr_regions._prepare_region(img, 0, 0, 200, 100)) == (200, 100)


def test_only_the_scan_formats_are_opened():
    """A file of another image format under a .png name is not decoded:
    the page pass hands it on untouched, the region read refuses it."""
    other = _png(40, 40, "BMP")
    assert ocr_service.preprocess_page(other) == (other, 1)
    with pytest.raises(ocr_regions.RegionError, match="Could not read"):
        ocr_regions._load_image(other)
    assert ocr_regions._load_image(_png(40, 40, "JPEG")).size == (40, 40)


def test_the_logo_upload_opens_only_its_own_formats(client, monkeypatch):
    ok = client.post(
        "/api/uploads/logo", files={"file": ("l.png", _png(60, 40), "image/png")}
    )
    assert ok.status_code == 200, ok.text
    other = client.post(
        "/api/uploads/logo",
        files={"file": ("l.png", _png(60, 40, "BMP"), "image/png")},
    )
    assert other.status_code == 400
    assert other.json()["detail"] == uploads_route.DAMAGED_IMAGE
    monkeypatch.setattr(upload_limits, "MAX_IMAGE_PIXELS", 1000)
    big = client.post(
        "/api/uploads/logo", files={"file": ("l.png", _png(60, 40), "image/png")}
    )
    assert big.status_code == 400
    assert "too large to read: 60 x 40 pixels" in big.json()["detail"]


# ── a file past the size cap is not read whole first ───────────────────────


class _CountingFile(io.BytesIO):
    """An upload that notes the most it was asked for in one read."""

    asked: list = []

    def read(self, size=-1):
        type(self).asked.append(size)
        return super().read(size)


def test_an_attachment_is_read_to_its_limit_and_no_further(client, monkeypatch):
    monkeypatch.setattr(attachments_route, "_MAX_ATTACHMENT_BYTES", 2000)
    ok = client.post(
        "/api/attachments/pending",
        files={"file": ("paper.pdf", b"%PDF-1.4\n" + b"x" * 500, "application/pdf")},
    )
    assert ok.status_code == 201, ok.text
    r = client.post(
        "/api/attachments/pending",
        files={"file": ("paper.pdf", b"%PDF-1.4\n" + b"x" * 5000, "application/pdf")},
    )
    assert r.status_code == 400
    assert r.json()["detail"] == "File too large (max 50MB)"


def test_the_logo_is_read_to_its_limit_and_no_further(client, monkeypatch):
    monkeypatch.setattr(uploads_route, "_LOGO_MAX_BYTES", 4096)
    r = client.post(
        "/api/uploads/logo",
        files={"file": ("l.png", b"\x89PNG" + b"x" * 8188, "image/png")},
    )
    assert r.status_code == 400
    assert r.json()["detail"] == "Logo is too large (8 KB). Maximum 0 MB."
    empty = client.post(
        "/api/uploads/logo", files={"file": ("l.png", b"", "image/png")}
    )
    assert empty.status_code == 400
    assert empty.json()["detail"] == "Uploaded file is empty."


@pytest.mark.parametrize(
    "route, limit",
    [(attachments_route._read_upload, 50 * 1024 * 1024), (None, 5 * 1024 * 1024)],
)
def test_the_read_asks_for_one_byte_past_the_limit(route, limit):
    """Neither route asks the upload for everything it has."""
    from starlette.datastructures import Headers, UploadFile

    _CountingFile.asked = []
    name, kind = ("paper.pdf", "application/pdf") if route else ("l.png", "image/png")
    upload = UploadFile(
        _CountingFile(b"%PDF-1.4 small"),
        filename=name,
        headers=Headers({"content-type": kind}),
    )
    if route:
        asyncio.run(route(upload))
    else:
        asyncio.run(upload_limits.read_limited(upload, uploads_route._LOGO_MAX_BYTES))
    assert _CountingFile.asked == [limit + 1]
