"""Save PDF says when its folder is synced to the cloud (#1708).

Documents is a OneDrive folder on many Windows PCs, so a saved invoice went
to the cloud and nothing said so. The launcher tells the page, and only when
OneDrive's own folder variables (or, with none set, the folder's name) say
it is; the page adds the sentence (tests/js/saved_where_1708.test.cjs).
"""

import base64
import os
import sys
import types
from pathlib import Path

import pytest

import desktop_launcher as dl

VARIABLES = ("OneDrive", "OneDriveConsumer", "OneDriveCommercial")


def _synced(folder, **environ):
    return dl._cloud_sync_service(Path(folder), environ, "win32")


@pytest.mark.parametrize("name", VARIABLES)
def test_a_folder_inside_onedrives_own_is_synced(tmp_path, name):
    root = tmp_path / "Cloud Files"  # the name says nothing
    folder = root / "Documents" / "SlowBooks Pro" / "Documents"
    folder.mkdir(parents=True)
    assert _synced(folder, **{name: str(root)}) == "OneDrive"


def test_the_real_paths_are_compared(tmp_path):
    root = tmp_path / "cloud"
    (root / "Documents").mkdir(parents=True)
    link = tmp_path / "Documents"
    try:
        link.symlink_to(root / "Documents", target_is_directory=True)
    except OSError:
        pytest.skip("this account cannot make links")
    assert _synced(link, OneDrive=str(root)) == "OneDrive"


def test_a_folder_elsewhere_is_not(tmp_path):
    root = tmp_path / "OneDrive"
    for other in ("Documents", "OneDrive Backup", "OneDrive - Old"):
        (tmp_path / other).mkdir()
        # OneDrive names its folder, so a likeness in a name decides nothing
        assert _synced(tmp_path / other, OneDrive=str(root)) == ""


def test_with_no_variable_the_folders_name_is_read():
    assert _synced(r"C:\Users\pat\OneDrive\Documents\SlowBooks Pro") == "OneDrive"
    assert _synced(r"C:\Users\pat\OneDrive - Harbor Light\Documents") == "OneDrive"
    assert _synced(r"C:\Users\pat\Documents\My OneDrive notes") == ""
    assert _synced(r"C:\Users\pat\Documents", OneDrive="  ") == ""


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_nothing_is_said_off_windows(tmp_path, platform):
    folder = tmp_path / "OneDrive" / "Documents"
    folder.mkdir(parents=True)
    environ = {"OneDrive": str(tmp_path / "OneDrive")}
    assert dl._cloud_sync_service(folder, environ, platform) == ""


@pytest.fixture
def desk(tmp_path, monkeypatch):
    """PickerApi saving into a stand-in Documents folder."""
    for name in VARIABLES:
        monkeypatch.delenv(name, raising=False)
    documents = tmp_path / "Cloud Files" / "Documents"
    documents.mkdir(parents=True)
    monkeypatch.setattr(dl, "_documents_dir", lambda: documents)
    monkeypatch.setattr(dl, "get_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(dl.sys, "platform", "win32")
    monkeypatch.setattr(dl, "_default_pdf_app", lambda pdf: None)
    opened = []
    monkeypatch.setitem(
        sys.modules,
        "webview",
        types.SimpleNamespace(create_window=lambda *a, **k: opened.append(a)),
    )
    return types.SimpleNamespace(api=dl.PickerApi(port=0), documents=documents)


PDF = base64.b64encode(b"%PDF-1.7 invoice").decode()


def test_saving_tells_the_page_the_folder_is_synced(desk, monkeypatch):
    monkeypatch.setitem(os.environ, "OneDrive", str(desk.documents.parent))
    out = desk.api.open_document_pdf("Invoice_1002.pdf", PDF)
    # where it goes, its name and its bytes are as they were
    dest = desk.documents / "SlowBooks Pro" / "Documents" / "Invoice_1002.pdf"
    assert out == {"success": True, "path": str(dest), "synced_by": "OneDrive"}
    assert dest.read_bytes() == b"%PDF-1.7 invoice"
    out = desk.api.save_document_file("customers.csv", PDF)
    assert out["success"] is True and out["synced_by"] == "OneDrive"


def test_saving_elsewhere_says_only_the_path(desk, monkeypatch):
    monkeypatch.setitem(os.environ, "OneDrive", str(desk.documents / "not here"))
    out = desk.api.open_document_pdf("Invoice_1002.pdf", PDF)
    assert set(out) == {"success", "path"}
