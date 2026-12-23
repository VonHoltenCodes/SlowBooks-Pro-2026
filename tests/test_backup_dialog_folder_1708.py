"""Open a backup… starts in the app's own backups folder (#1708).

The first screen's dialog started in Downloads, and the app keeps its
backups in its data folder, which is hidden. The folder is the launcher's
choice: the page's call carries none.
"""

import inspect
import sys
import types
from pathlib import Path

import pytest

import desktop_launcher as dl

SETTINGS = (
    Path(__file__).resolve().parent.parent / "app" / "static" / "js" / "settings.js"
).read_text(encoding="utf-8")


class _Window:
    def __init__(self):
        self.folder = None

    def create_file_dialog(self, kind, directory="", **kwargs):
        self.folder = Path(directory)
        return None  # dismissed


@pytest.fixture
def place(tmp_path, monkeypatch):
    data, home = tmp_path / "data", tmp_path / "home"
    data.mkdir()
    (home / "Downloads").mkdir(parents=True)
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(data))
    monkeypatch.setattr(dl.Path, "home", classmethod(lambda cls: home))
    monkeypatch.setitem(sys.modules, "webview", types.SimpleNamespace(OPEN_DIALOG=10))
    return types.SimpleNamespace(data=data, home=home, backups=data / "backups")


def _started_in():
    api = dl.PickerApi(port=0)
    api._window = _Window()
    assert api.open_backup("") == {"success": False, "cancelled": True}
    return api._window.folder


def test_the_dialog_starts_with_this_computers_backups(place):
    place.backups.mkdir()
    (place.backups / "harbor-light-bakery_20261222_093000.db").write_bytes(b"x")
    assert _started_in() == place.backups.resolve()


def test_with_no_backup_here_yet_it_starts_in_downloads(place):
    assert _started_in() == place.home / "Downloads"  # no folder at all
    place.backups.mkdir()
    # what a close leaves beside the backups is not a backup
    (place.backups / ".at-close-harbor-light.last").write_text("{}")
    (place.backups / ".harbor-light_20261222-at-close.db").write_bytes(b"x")
    assert _started_in() == place.home / "Downloads"
    (place.home / "Downloads").rmdir()
    assert _started_in() == place.home


def test_the_page_cannot_name_the_folder():
    assert list(inspect.signature(dl.PickerApi.open_backup).parameters) == [
        "self",
        "recovery_key",
    ]
    assert not inspect.signature(dl._backup_dialog_folder).parameters


def test_the_screens_say_what_the_dialog_is_for():
    assert (
        "It starts with the backups made on this computer, if there are any. "
        "The backup you open, from here or from another computer, is added to "
        "the list as a company of its own." in dl.PICKER_HTML
    )
    words = " ".join(SETTINGS.split())
    assert (
        "To restore a backup in the list below, press Restore… beside it. "
        '<span id="restore-file-note">Restore from a file… is for a backup from '
        "somewhere else, such as another computer.</span>" in words
    )
