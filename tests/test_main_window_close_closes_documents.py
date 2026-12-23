"""Closing the main window closes the app (2.33.3 round 2, N2-1).

A saved PDF, a W-2, a pay stub and a printed page each open a window of
their own, and the window loop runs until the last window closes. With one
left open, closing the main window left the app running with its server up
and no window to come back to, and the next start answered "already
running". The document windows now close with the main one.
"""

import types

import desktop_launcher as dl


class Event:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def fire(self):
        for handler in self.handlers:
            handler()


class Window:
    def __init__(self, name, broken=False):
        self.name, self.broken, self.destroyed = name, broken, 0
        self.events = types.SimpleNamespace(closed=Event())

    def destroy(self):
        if self.broken:
            raise RuntimeError("already closing")
        self.destroyed += 1


def _windows(monkeypatch, *windows):
    monkeypatch.setitem(
        dl.sys.modules, "webview", types.SimpleNamespace(windows=list(windows))
    )


def test_the_document_windows_close_and_the_main_one_is_left(monkeypatch):
    main, pdf, w2 = Window("main"), Window("a saved PDF"), Window("a W-2")
    _windows(monkeypatch, main, pdf, w2)
    dl._close_document_windows(main)
    assert (pdf.destroyed, w2.destroyed, main.destroyed) == (1, 1, 0)


def test_one_that_will_not_close_does_not_keep_the_rest_open(monkeypatch, capsys):
    main, stuck, stub = Window("main"), Window("stuck", broken=True), Window("stub")
    _windows(monkeypatch, main, stuck, stub)
    dl._close_document_windows(main)
    assert stub.destroyed == 1
    assert "did not close with the main window" in capsys.readouterr().out


def test_with_no_other_window_nothing_happens(monkeypatch):
    main = Window("main")
    _windows(monkeypatch, main)
    dl._close_document_windows(main)
    assert main.destroyed == 0


def test_it_happens_when_the_main_window_has_closed(monkeypatch):
    main, pdf = Window("main"), Window("a saved PDF")
    _windows(monkeypatch, main, pdf)
    dl._close_documents_with(main)
    assert pdf.destroyed == 0  # not before
    main.events.closed.fire()
    assert pdf.destroyed == 1
    # a document window's own close closes nothing else
    assert pdf.events.closed.handlers == []


def test_the_window_loop_is_given_the_rule():
    """run_window subscribes it for the main window, beside the watch for
    the window having opened."""
    import inspect

    source = inspect.getsource(dl.run_window)
    assert "_close_documents_with(api._window)" in source
    assert source.index("_close_documents_with(api._window)") < source.index(
        "webview.start("
    )


def test_the_already_running_sentence_names_this_systems_process_list():
    """It said Task Manager on a Mac too (2.33.3 round 2, PM2-1)."""
    names = {
        "win32": "Task Manager",
        "darwin": "Activity Monitor",
        "linux": "your system monitor",
    }
    for platform, name in names.items():
        sentence = dl.port_taken_message(platform)
        assert f"in {name} if no window is visible" in sentence
        assert not any(other in sentence for other in set(names.values()) - {name})
    assert dl.PORT_TAKEN_MESSAGE == dl.port_taken_message(dl.sys.platform)
