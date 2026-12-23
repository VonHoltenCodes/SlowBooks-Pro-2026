"""Save As on a report (#1693): the desktop bridge asks where with the
system's Save dialog, and Save PDF and Save CSV are as they were."""

import base64
import types
from pathlib import Path

import pytest

import desktop_launcher as dl

DATA = base64.b64encode(b"new").decode()


class Window:
    def __init__(self, answer=None):
        self.answer, self.asked = answer, []

    def create_file_dialog(self, kind, **options):
        self.asked.append((kind, options))
        return self.answer


@pytest.fixture
def docs(monkeypatch, tmp_path):
    docs = tmp_path / "home" / "Documents"
    docs.mkdir(parents=True)
    monkeypatch.setattr(dl.Path, "home", lambda: tmp_path / "home")
    monkeypatch.setattr(dl, "_documents_dir", lambda: docs)
    monkeypatch.setattr(dl, "get_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(dl, "_SAVED_AS", set())
    monkeypatch.setattr(dl, "_last_save_as_folder", None)
    monkeypatch.setitem(
        dl.sys.modules,
        "webview",
        types.SimpleNamespace(SAVE_DIALOG="save", create_window=lambda *a, **k: None),
    )
    return docs


def bridge(window):
    api = dl.PickerApi.__new__(dl.PickerApi)
    api._window = window
    return api


@pytest.mark.parametrize(
    "method, name", [("save_document_file", "tb.csv"), ("open_document_pdf", "tb.pdf")]
)
def test_the_file_goes_where_the_dialog_says(docs, tmp_path, method, name):
    client = tmp_path / "Smith"
    client.mkdir()
    window = Window((str(client / name),))
    result = getattr(bridge(window), method)(name, DATA, "", True)
    assert result == {"success": True, "path": str(client / name)}
    assert (client / name).read_bytes() == b"new"
    kind, options = window.asked[0]
    suffix = Path(name).suffix
    assert kind == "save" and options["save_filename"] == name
    assert options["file_types"] == (f"{suffix[1:].upper()} file (*{suffix})",)
    assert not (docs / "SlowBooks Pro").exists()  # and nowhere else


@pytest.mark.parametrize("method", ["save_document_file", "open_document_pdf"])
def test_a_dismissed_dialog_writes_nothing(docs, tmp_path, method):
    result = getattr(bridge(Window(None)), method)("tb.pdf", DATA, "", True)
    assert result == {"success": False, "cancelled": True}
    assert not [f for f in tmp_path.rglob("*") if f.is_file()]


@pytest.mark.parametrize(
    "method, name", [("save_document_file", "tb.csv"), ("open_document_pdf", "tb.pdf")]
)
def test_without_save_as_nothing_is_asked_and_reports_is_the_folder(docs, method, name):
    window = Window("never")
    result = getattr(bridge(window), method)(name, DATA)
    assert Path(result["path"]) == docs / "SlowBooks Pro" / "Reports" / name
    assert window.asked == []


def test_the_dialog_opens_in_reports_then_where_the_last_one_went(docs, tmp_path):
    client = tmp_path / "Smith"
    client.mkdir()
    window = Window(str(client / "a.csv"))
    api = bridge(window)
    api.save_document_file("a.csv", DATA, "", True)
    api.save_document_file("b.csv", DATA, "", True)
    assert window.asked[0][1]["directory"] == str(docs)  # no Reports folder yet
    assert window.asked[1][1]["directory"] == str(client)
    # a folder that is gone is not offered, and nothing is kept on disk
    (client / "a.csv").unlink()
    client.rmdir()
    (docs / "SlowBooks Pro" / "Reports").mkdir(parents=True)
    window.answer = None
    api.save_document_file("c.csv", DATA, "", True)
    assert window.asked[2][1]["directory"] == str(docs / "SlowBooks Pro" / "Reports")
    assert not (tmp_path / "data").exists()


def test_a_name_with_dots_keeps_its_type_and_replaces_nothing(docs, tmp_path):
    (tmp_path / "TB 12.31.2025.csv").write_text("old")
    api = bridge(Window(str(tmp_path / "TB 12.31.2025")))
    result = api.save_document_file("tb.csv", DATA, "", True)
    assert Path(result["path"]).name == "TB 12.31.2025 (2).csv"
    assert (tmp_path / "TB 12.31.2025.csv").read_text() == "old"


def test_replacing_a_file_the_dialog_asked_about(docs, tmp_path):
    (tmp_path / "TB.CSV").write_text("old")
    result = bridge(Window(str(tmp_path / "TB.CSV"))).save_document_file(
        "tb.csv", DATA, "", True
    )
    assert Path(result["path"]).name == "TB.CSV"
    assert (tmp_path / "TB.CSV").read_bytes() == b"new"


def test_a_file_open_elsewhere_says_what_to_do(docs, tmp_path, monkeypatch):
    def locked(self, data):
        raise PermissionError(13, "Permission denied")

    monkeypatch.setattr(dl.Path, "write_bytes", locked)
    result = bridge(Window(str(tmp_path / "tb.csv"))).save_document_file(
        "tb.csv", DATA, "", True
    )
    assert result["success"] is False
    assert "tb.csv" in result["error"] and "open in another program" in result["error"]


def test_only_the_saved_file_can_be_opened_outside_the_apps_folders(docs, tmp_path):
    other = tmp_path / "other.pdf"
    other.write_bytes(b"x")
    mine = tmp_path / "mine.pdf"
    bridge(Window(str(mine))).open_document_pdf("mine.pdf", DATA, "", True)
    assert dl._openable_pdf(mine) == mine.resolve()
    assert dl._openable_pdf(other) is None
    assert dl._reveal(other)["success"] is False


@pytest.mark.parametrize("name", ["tb.bat", "tb.exe", "tb.html", "tb", "tb.csv.lnk"])
def test_save_as_writes_only_a_pdf_or_a_csv(docs, tmp_path, name):
    """The file's kind comes from the page, and Save As is the one save that
    can leave the app's own folders: anything but a report's PDF or CSV is
    refused before the Save window opens."""
    window = Window((str(tmp_path / name),))
    result = bridge(window).save_document_file(name, DATA, "", True)
    assert result == {
        "success": False,
        "error": "Save As saves a report as a PDF or a CSV file.",
    }
    assert window.asked == []
    assert not (tmp_path / name).exists()
    assert dl._SAVED_AS == set()


def test_save_as_takes_the_type_in_any_case(docs, tmp_path):
    window = Window((str(tmp_path / "TB.CSV"),))
    result = bridge(window).save_document_file("TB.CSV", DATA, "", True)
    assert result["success"] is True
    assert (tmp_path / "TB.CSV").read_bytes() == b"new"
