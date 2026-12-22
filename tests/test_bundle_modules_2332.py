"""A packaged build carries every module of the app (2.33.2 gate, W1-1).

The Pennsylvania register was reached only by name, through import_module.
Both specs asked PyInstaller for the app's modules by name too, but ran from
their own folder with the repository off the import path, so that collection
came back empty and said nothing: the bundle held only what the scanner could
follow from the launcher. The Windows build shipped without the register,
and adding a local tax jurisdiction answered 500.

Now the register is a plain import, the specs take the app's modules from
the source files (packaging/app_modules.py, which needs no import and stops
the build when it finds none), the list ships as app/BUILD_MODULES, and the
bundle's smoke test asks for every name on it.
"""

import ast
import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import build_info  # noqa: E402

WIN_SPEC = ROOT / "packaging" / "windows" / "SlowBooksPro.spec"
MAC_SPEC = ROOT / "packaging" / "macos" / "SlowBooksPro-mac.spec"

_spec = importlib.util.spec_from_file_location(
    "app_modules_2332", ROOT / "packaging" / "app_modules.py"
)
app_modules = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(app_modules)


def _list_at(monkeypatch, tmp_path, names):
    path = tmp_path / build_info.MODULES_FILE_NAME
    if names is not None:
        path.write_text("\n".join(names) + "\n", encoding="utf-8")
    monkeypatch.setattr(
        build_info, "_build_file_candidates", lambda name=None: [tmp_path / name]
    )
    return path


# --- the list a build carries ---------------------------------------------------


def test_a_source_run_has_no_module_list(monkeypatch, tmp_path):
    _list_at(monkeypatch, tmp_path, None)
    assert build_info.baked_modules() is None
    assert build_info.missing_modules() is None


def test_the_list_is_read_as_the_spec_wrote_it(monkeypatch, tmp_path):
    _list_at(monkeypatch, tmp_path, ["app.main", "app.build_info", ""])
    assert build_info.baked_modules() == ["app.main", "app.build_info"]


def test_a_module_that_is_there_is_found_and_one_that_is_not_is_named(
    monkeypatch, tmp_path
):
    gone = "app.services.state_tax.a_register_nobody_bundled"
    _list_at(
        monkeypatch,
        tmp_path,
        ["app.build_info", "app.services.state_tax.pa_local_register_2027", gone],
    )
    assert build_info.missing_modules() == [gone]


def test_a_module_is_looked_up_and_never_run(monkeypatch, tmp_path):
    """Looking must not import the module: one that needs a library the
    desktop build leaves out would count as missing when it is there."""
    name = "app.services.state_tax.pa_local_register_2027"
    monkeypatch.delitem(sys.modules, name, raising=False)
    assert build_info.missing_modules([name]) == []
    assert name not in sys.modules


def test_a_name_under_a_package_that_is_not_there_is_missing():
    assert build_info.missing_modules(["app.no_such_package.thing"]) == [
        "app.no_such_package.thing"
    ]


# --- the smoke test ---------------------------------------------------------------


@pytest.fixture
def launcher():
    import desktop_launcher

    return desktop_launcher


def test_the_smoke_test_passes_a_bundle_with_every_module(
    launcher, monkeypatch, tmp_path, capsys
):
    _list_at(monkeypatch, tmp_path, ["app.main", "app.build_info"])
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert launcher._smoke_modules() is True
    assert "smoke: modules 2 of 2" in capsys.readouterr().out


def test_the_smoke_test_fails_a_bundle_missing_a_module_and_names_it(
    launcher, monkeypatch, tmp_path, capsys
):
    gone = "app.services.state_tax.a_register_nobody_bundled"
    _list_at(monkeypatch, tmp_path, ["app.main", gone])
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert launcher._smoke_modules() is False
    out = capsys.readouterr().out
    assert "smoke: modules 1 of 2" in out
    assert "smoke: FAIL the bundle is missing " + gone in out


def test_the_smoke_test_fails_a_bundle_with_no_list(
    launcher, monkeypatch, tmp_path, capsys
):
    _list_at(monkeypatch, tmp_path, None)
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    assert launcher._smoke_modules() is False
    assert "app/BUILD_MODULES" in capsys.readouterr().out


def test_a_source_run_passes_with_no_list(launcher, monkeypatch, tmp_path, capsys):
    _list_at(monkeypatch, tmp_path, None)
    monkeypatch.delattr(sys, "frozen", raising=False)
    assert launcher._smoke_modules() is True
    assert "a source run" in capsys.readouterr().out


def test_the_smoke_test_checks_the_modules_before_it_makes_a_company():
    src = (ROOT / "desktop_launcher.py").read_text("utf-8")
    body = src[src.index("def run_smoke_test(") :]
    assert body.index("_smoke_modules()") < body.index("create_company")
    # and asks the registers, the call that answered 500 on the Windows build
    assert body.index("local_tax_register.registers()") < body.index("create_company")
    assert "smoke: FAIL the bundle carries no local tax register" in body


# --- the list the specs make ---------------------------------------------------------


def test_the_list_names_every_source_file_of_the_app():
    listed = app_modules.names(ROOT)
    assert listed == sorted(set(listed))
    assert {"app", "app.main", "app.build_info"} <= set(listed)
    assert "app.services.state_tax.pa_local_register_2027" in listed
    files = [
        p
        for p in (ROOT / "app").rglob("*.py")
        if "__pycache__" not in p.parts and p.name != "__init__.py"
    ]
    packages = [
        p for p in (ROOT / "app").rglob("__init__.py") if "__pycache__" not in p.parts
    ]
    assert len(listed) == len(files) + len(packages)


def test_every_module_on_the_list_can_be_found():
    """What the bundle's smoke test asks of a build, asked of the source."""
    assert build_info.missing_modules(app_modules.names(ROOT)) == []


def test_every_folder_of_modules_is_a_package():
    """A folder of .py files with no __init__.py would be named on the list
    and found by nobody."""
    for folder in [ROOT / "app", *(ROOT / "app").rglob("*")]:
        if not folder.is_dir() or "__pycache__" in folder.parts:
            continue
        if any(folder.glob("*.py")):
            assert (folder / "__init__.py").is_file(), folder


def test_a_folder_with_no_app_stops_the_build(tmp_path):
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "__init__.py").write_text("", encoding="utf-8")
    with pytest.raises(SystemExit) as stop:
        app_modules.names(tmp_path)
    assert "app.main" in str(stop.value)
    with pytest.raises(SystemExit):
        app_modules.names(tmp_path / "nowhere")


def test_the_list_is_written_as_the_bundle_reads_it(tmp_path, monkeypatch):
    out = app_modules.write(["app", "app.main"], tmp_path / "build-identity")
    assert Path(out).name == build_info.MODULES_FILE_NAME == app_modules.FILE_NAME
    assert Path(out).read_bytes() == b"app\napp.main\n"
    monkeypatch.setattr(
        build_info, "_build_file_candidates", lambda name=None: [Path(out)]
    )
    assert build_info.baked_modules() == ["app", "app.main"]


# --- the specs and the workflows ----------------------------------------------------


@pytest.mark.parametrize("spec", [WIN_SPEC, MAC_SPEC], ids=["windows", "macos"])
def test_each_spec_names_the_apps_modules_from_the_source_files(spec):
    src = spec.read_text("utf-8")
    ast.parse(src)
    # not from collect_submodules, which needs the app importable from the
    # spec's own folder and returned nothing when it was not
    assert 'collect_submodules("app")' not in src
    assert "APP_MODULES = _app_modules.names(ROOT)" in src
    # the list goes into the bundle and into the hidden imports, before the
    # analysis reads either
    assert 'datas += [(BUILD_MODULES_FILE, "app")]' in src
    assert src.index("BUILD_MODULES_FILE =") < src.index("hiddenimports = (")
    hidden = src[src.index("hiddenimports = (") : src.index("Analysis(")]
    assert "APP_MODULES" in hidden
    # and the analysis can find what the list names
    assert "pathex=[ROOT]" in src


def test_both_workflows_refuse_a_smoke_test_that_never_looked():
    win = (ROOT / ".github" / "workflows" / "windows.yml").read_text("utf-8")
    assert "smoke: modules \\d+ of \\d+" in win
    mac = (ROOT / ".github" / "workflows" / "macos.yml").read_text("utf-8")
    assert 'grep -E "smoke: modules [0-9]+ of [0-9]+" "$log"' in mac


# --- the register that was left out ---------------------------------------------------


def test_the_register_is_loaded_by_a_plain_import():
    """Not by name: a plain import is one the builds' scanner follows by
    itself, whatever the spec collects."""
    path = ROOT / "app" / "services" / "local_tax_register.py"
    tree = ast.parse(path.read_text("utf-8"))
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    attrs = {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    assert "import_module" not in names | attrs
    assert "__import__" not in names
    imported = {
        alias.name
        for n in ast.walk(tree)
        if isinstance(n, ast.ImportFrom) and n.module == "app.services.state_tax"
        for alias in n.names
    }
    assert "pa_local_register_2027" in imported


def test_every_register_the_app_names_loads():
    from app.services import local_tax_register

    listed = local_tax_register.registers()
    assert [r["state"] for r in listed] == ["PA"]
    for state, years in local_tax_register._MODULES.items():
        for year, load in years.items():
            assert load().SOURCE["state"] == state
            assert load().SOURCE["year"] == year
