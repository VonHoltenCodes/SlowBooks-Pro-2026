"""Automatic updates (#1991): a record that cannot be saved does not make
the server try again every minute.

"Not tonight" is kept in memory as well as in the record, so when the
record cannot be written the night is still over for this server, the
installer is downloaded once, and the Audit Log has one line for it.
"""

import pytest

from app.services import app_update, auto_update
from tests.test_auto_update_1991 import _Steps
from tests.test_auto_update_server_1991 import NEW, _World


class _Counted(_Steps):
    def __init__(self, **kw):
        super().__init__(**kw)
        self.downloads = 0

    def fetch_file(self, plan, dest, job):
        self.downloads += 1
        super().fetch_file(plan, dest, job)


def _world(tmp_path, **kw):
    w = _World(tmp_path, steps=_Counted(**kw))
    w.on()
    w.seen(4)
    return w


@pytest.fixture
def unsaved(monkeypatch):
    """From here on the record cannot be written (a full disk, a file
    another program holds)."""
    tries = []

    def refuse(path, state):
        tries.append(1)
        raise PermissionError(13, "Access is denied")

    def arm():
        monkeypatch.setattr(auto_update, "save_state", refuse)
        return tries

    return arm


def test_a_failed_download_is_not_repeated_when_the_record_cannot_be_saved(
    tmp_path, unsaved
):
    refused = app_update.UpdateRefused("download", "The download did not finish.")
    w = _world(tmp_path, fail_download=refused)
    unsaved()
    assert w.tick() == "download-failed"
    for _ in range(5):
        w.later(minutes=1)
        assert w.tick() == "done"
    assert w.steps.downloads == 1
    assert w.audited.count(("download", "failed")) == 1
    assert w.audited.count(("record", "failed")) == 1


def test_a_staged_installer_is_not_downloaded_again_each_minute(tmp_path, unsaved):
    w = _world(tmp_path)
    w.meter.since = 10.0  # someone is working: it would wait, tick after tick
    unsaved()
    assert w.tick() == "busy"
    for _ in range(5):
        w.later(minutes=1)
        assert w.tick() == "done"
    assert w.steps.downloads == 1
    assert w.audited.count(("download", "staged")) == 1
    assert w.audited.count(("record", "failed")) == 1
    assert not w.handed


def test_nothing_is_handed_over_without_its_record_on_disk(tmp_path, unsaved):
    w = _world(tmp_path)
    w.meter.since = 10.0
    assert w.tick() == "busy"  # staged, and that much is saved
    w.meter.since = 5000.0
    w.later(minutes=1)
    unsaved()
    assert w.tick() == "handover-failed"
    assert not w.handed
    assert w.audited.count(("handover", "failed")) == 1
    for _ in range(3):
        w.later(minutes=1)
        assert w.tick() == "done"
    assert w.audited.count(("handover", "failed")) == 1
    assert w.backups_made == [NEW]


def test_the_next_night_it_tries_again(tmp_path, unsaved, monkeypatch):
    refused = app_update.UpdateRefused("download", "The download did not finish.")
    w = _world(tmp_path, fail_download=refused)
    real = auto_update.save_state
    unsaved()
    assert w.tick() == "download-failed"
    w.later(minutes=1)
    assert w.tick() == "done"
    monkeypatch.setattr(auto_update, "save_state", real)
    w.later(hours=24)
    assert w.tick() == "download-failed"
    assert w.steps.downloads == 2


def test_a_night_that_was_saved_needs_no_memory(tmp_path):
    refused = app_update.UpdateRefused("download", "The download did not finish.")
    w = _world(tmp_path, fail_download=refused)
    assert w.tick() == "download-failed"
    w.later(minutes=1)
    assert w.tick() == "done"
    assert ("record", "failed") not in w.audited
