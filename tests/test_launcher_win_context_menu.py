"""Windows WebView2 right-click context menu (#1861).

pywebview disables ``AreDefaultContextMenusEnabled`` when ``debug=False``, so
right-clicking a misspelled word inside an editable field did nothing. The
launcher hooks ``EdgeChrome.on_webview_ready`` (which applies to the main
window and every secondary report, print-preview, and PDF viewer window) to
enable native context menus and filter them through a strict allow-list of
spelling and edit commands. Driven here with stand-ins for WebView2; the live
right-click check runs on Windows 11.
"""

import sys
import types

import pytest

import desktop_launcher as dl


class _MenuItem:
    def __init__(self, name, kind="Command"):
        self.Name = name
        self.Kind = kind


class _MenuItems:
    def __init__(self, items):
        self._items = list(items)

    @property
    def Count(self):
        return len(self._items)

    def __getitem__(self, idx):
        return self._items[idx]

    def RemoveAt(self, idx):
        self._items.pop(idx)

    def names(self):
        return [item.Name for item in self._items]


class _Event:
    def __init__(self):
        self.handlers = []

    def __iadd__(self, handler):
        self.handlers.append(handler)
        return self

    def fire(self, sender, args):
        for handler in self.handlers:
            handler(sender, args)


class _Settings:
    def __init__(self):
        self.AreDefaultContextMenusEnabled = False
        self.AreDevToolsEnabled = False
        self.AreBrowserAcceleratorKeysEnabled = False


class _CoreWebView2:
    def __init__(self):
        self.Settings = _Settings()
        self.ContextMenuRequested = _Event()


class _Sender:
    def __init__(self):
        self.CoreWebView2 = _CoreWebView2()


def _make_args(is_editable=False, has_selection=False, items=()):
    return types.SimpleNamespace(
        ContextMenuTarget=types.SimpleNamespace(
            IsEditable=is_editable, HasSelection=has_selection
        ),
        MenuItems=_MenuItems(items),
        Handled=False,
    )


@pytest.fixture
def win_edge(monkeypatch):
    """A Windows WebView2 environment as far as install_win_context_menu sees."""
    originals = []

    class EdgeChrome:
        def on_webview_ready(self, sender, args):
            originals.append((self, sender, args))

    edgechromium = types.ModuleType("webview.platforms.edgechromium")
    edgechromium.EdgeChrome = EdgeChrome
    platforms = types.ModuleType("webview.platforms")
    platforms.edgechromium = edgechromium
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setitem(sys.modules, "webview.platforms", platforms)
    monkeypatch.setitem(sys.modules, "webview.platforms.edgechromium", edgechromium)
    return types.SimpleNamespace(EdgeChrome=EdgeChrome, originals=originals)


def test_it_is_a_windows_thing(monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert dl.install_win_context_menu() is False
    monkeypatch.setattr(sys, "platform", "linux")
    assert dl.install_win_context_menu() is False


def test_non_editable_without_selection_is_suppressed(win_edge):
    assert dl.install_win_context_menu() is True
    sender = _Sender()
    win_edge.EdgeChrome().on_webview_ready(
        sender, types.SimpleNamespace(IsSuccess=True)
    )
    args = _make_args(
        is_editable=False,
        has_selection=False,
        items=[_MenuItem("back"), _MenuItem("reload"), _MenuItem("inspectElement")],
    )
    sender.CoreWebView2.ContextMenuRequested.fire(sender, args)
    assert args.Handled is True


def test_editable_field_keeps_only_allow_listed_items_and_cleans_separators(win_edge):
    assert dl.install_win_context_menu() is True
    sender = _Sender()
    win_edge.EdgeChrome().on_webview_ready(
        sender, types.SimpleNamespace(IsSuccess=True)
    )
    args = _make_args(
        is_editable=True,
        has_selection=True,
        items=[
            _MenuItem("back"),
            _MenuItem("separator", kind="Separator"),
            _MenuItem("spellCheck"),
            _MenuItem("addToDictionary"),
            _MenuItem("ignoreAll"),
            _MenuItem("separator", kind=4),
            _MenuItem("reload"),
            _MenuItem("futureAiSidebar"),
            _MenuItem("separator", kind="Separator"),
            _MenuItem("undo"),
            _MenuItem("redo"),
            _MenuItem("cut"),
            _MenuItem("copy"),
            _MenuItem("paste"),
            _MenuItem("pasteAndMatchStyle"),
            _MenuItem("delete"),
            _MenuItem("selectAll"),
            _MenuItem("separator", kind="Separator"),
            _MenuItem("saveAs"),
            _MenuItem("print"),
            _MenuItem("inspectElement"),
        ],
    )
    sender.CoreWebView2.ContextMenuRequested.fire(sender, args)
    assert args.Handled is False
    assert args.MenuItems.names() == [
        "spellCheck",
        "addToDictionary",
        "ignoreAll",
        "separator",
        "undo",
        "redo",
        "cut",
        "copy",
        "paste",
        "pasteAndMatchStyle",
        "delete",
        "selectAll",
    ]


def test_selected_read_only_text_keeps_only_copy_and_select_all(win_edge):
    assert dl.install_win_context_menu() is True
    sender = _Sender()
    win_edge.EdgeChrome().on_webview_ready(
        sender, types.SimpleNamespace(IsSuccess=True)
    )
    args = _make_args(
        is_editable=False,
        has_selection=True,
        items=[
            _MenuItem("spellCheck"),
            _MenuItem("cut"),
            _MenuItem("copy"),
            _MenuItem("paste"),
            _MenuItem("selectAll"),
            _MenuItem("print"),
            _MenuItem("saveAs"),
            _MenuItem("inspectElement"),
            _MenuItem("futureAiSidebar"),
        ],
    )
    sender.CoreWebView2.ContextMenuRequested.fire(sender, args)
    assert args.Handled is False
    assert args.MenuItems.names() == ["copy", "selectAll"]


def test_editable_with_only_disallowed_items_is_suppressed(win_edge):
    assert dl.install_win_context_menu() is True
    sender = _Sender()
    win_edge.EdgeChrome().on_webview_ready(
        sender, types.SimpleNamespace(IsSuccess=True)
    )
    args = _make_args(
        is_editable=True,
        has_selection=False,
        items=[
            _MenuItem("back"),
            _MenuItem("separator", kind="Separator"),
            _MenuItem("futureAiSidebar"),
        ],
    )
    sender.CoreWebView2.ContextMenuRequested.fire(sender, args)
    assert args.MenuItems.Count == 0
    assert args.Handled is True


def test_main_and_secondary_windows_get_hook_and_failed_init_is_skipped(win_edge):
    assert dl.install_win_context_menu() is True
    main_sender = _Sender()
    report_sender = _Sender()
    failed_sender = _Sender()

    win_edge.EdgeChrome().on_webview_ready(
        main_sender, types.SimpleNamespace(IsSuccess=True)
    )
    win_edge.EdgeChrome().on_webview_ready(
        report_sender, types.SimpleNamespace(IsSuccess=True)
    )
    win_edge.EdgeChrome().on_webview_ready(
        failed_sender, types.SimpleNamespace(IsSuccess=False)
    )

    for sender in (main_sender, report_sender):
        assert sender.CoreWebView2.Settings.AreDefaultContextMenusEnabled is True
        assert sender.CoreWebView2.Settings.AreDevToolsEnabled is False
        assert sender.CoreWebView2.Settings.AreBrowserAcceleratorKeysEnabled is False
        assert len(sender.CoreWebView2.ContextMenuRequested.handlers) == 1

    assert failed_sender.CoreWebView2.Settings.AreDefaultContextMenusEnabled is False
    assert failed_sender.CoreWebView2.ContextMenuRequested.handlers == []
    assert len(win_edge.originals) == 3


def test_installing_twice_wraps_once(win_edge):
    assert dl.install_win_context_menu() is True
    first = win_edge.EdgeChrome.on_webview_ready
    assert dl.install_win_context_menu() is True
    assert win_edge.EdgeChrome.on_webview_ready is first


def test_the_launcher_installs_it_before_the_window_starts():
    src = open(dl.__file__, encoding="utf-8").read()
    at = src.index("        webview.start(")
    assert src.rindex("install_win_context_menu()", 0, at) > 0
