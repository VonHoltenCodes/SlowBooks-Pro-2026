"""The product's name is fixed; the edition year is set once, at a release.

app/__init__.py holds both. PRODUCT_NAME is the product's name and does not
change with an edition: the window's title, the picker, the sign-in pages,
the pay page and the portal, the launcher's dialogs, the exe's version
resource and the Windows installer say it. EDITION_YEAR is never read from
the clock; it goes beside the version number (the splash, the sidebar) and
into EDITION_NAME, the name printed at the foot of every document and PDF.

index.html, the scripts beside it and the Windows installer script are
static text, so these tests keep each of them equal to the definitions and
name the file that is not.
"""

import re
from pathlib import Path

import app as app_pkg
from app import EDITION_NAME, EDITION_YEAR, PRODUCT_NAME

ROOT = Path(__file__).resolve().parents[1]
NAMED_YEAR = re.compile(r"SlowBooks Pro (20\d\d)")
EDITION_LINE = re.compile(r"(20\d\d) Edition")
VENDORED = {"app/static/js/chart.umd.js"}
ISS = ROOT / "packaging/windows/SlowBooksPro.iss"


def _read(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def test_the_definition():
    assert re.fullmatch(r"20\d\d", EDITION_YEAR), EDITION_YEAR
    assert EDITION_NAME == f"SlowBooks Pro {EDITION_YEAR}"
    # the name is the product's own and no edition moves it
    assert PRODUCT_NAME == "SlowBooks Pro 2026"


def test_nothing_reads_the_year_from_the_clock():
    src = _read("app/__init__.py")
    assert not re.search(r"\b(datetime|date|time)\b", src.split("EDITION_YEAR =")[1])
    assert not re.search(
        r"^\s*(import|from)\s", src, re.M
    ), "app/__init__.py imports nothing"


def test_python_and_the_templates_do_not_spell_the_year_out():
    """Code and templates take the names from the definitions, so a new
    edition is one line. A literal year here would be left behind."""
    left = []
    files = [ROOT / "desktop_launcher.py", ROOT / "packaging/windows/version_info.py"]
    files += sorted(
        p for p in (ROOT / "app").rglob("*.py") if p != ROOT / "app/__init__.py"
    )
    files += sorted((ROOT / "app/templates").rglob("*.html"))
    for p in files:
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            if NAMED_YEAR.search(line) or EDITION_LINE.search(line):
                left.append(
                    f"{p.relative_to(ROOT).as_posix()}:{n}: {line.strip()[:90]}"
                )
    assert not left, "\n".join(left)


def test_the_static_page_and_scripts_carry_the_name_and_this_edition():
    wrong, names, editions = [], 0, 0
    files = [ROOT / "index.html"] + sorted((ROOT / "app/static/js").glob("*.js"))
    for p in files:
        rel = p.relative_to(ROOT).as_posix()
        if rel in VENDORED:
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            for m in NAMED_YEAR.finditer(line):
                names += 1
                if m.group(0) != PRODUCT_NAME:
                    wrong.append(f"{rel}:{n}: {line.strip()[:90]}")
            for m in EDITION_LINE.finditer(line):
                editions += 1
                if m.group(1) != EDITION_YEAR:
                    wrong.append(f"{rel}:{n}: {line.strip()[:90]}")
    assert not wrong, "not the name, or not this edition:\n" + "\n".join(wrong)
    assert names >= 6, names  # the title, the footer, and the scripts' own
    assert editions == 2, editions  # the splash and the sidebar


def test_the_page_says_the_edition_where_a_person_looks():
    shell = _read("index.html")
    assert f"<title>{PRODUCT_NAME}</title>" in shell
    assert f'<div class="splash-subtitle">{EDITION_YEAR} Edition</div>' in shell
    assert f'<div class="sidebar-edition">{EDITION_YEAR} Edition · ' in shell
    assert f'<span id="app-version-footer">{PRODUCT_NAME}</span>' in shell
    assert f"document.title = `${{name}} — {PRODUCT_NAME}`;" in _read(
        "app/static/js/app.js"
    )
    assert f"Set up {PRODUCT_NAME}" in _read("app/static/js/auth.js")


def test_the_launcher_takes_the_name_from_the_definition():
    import desktop_launcher as dl

    assert dl.PRODUCT_NAME == PRODUCT_NAME
    assert dl.WINDOW_TITLE == PRODUCT_NAME
    assert (
        dl.window_title_for("Harbor Light Bakery")
        == f"Harbor Light Bakery — {PRODUCT_NAME}"
    )
    assert f"<title>{PRODUCT_NAME}</title>" in dl.PICKER_HTML
    assert f"<h1>{PRODUCT_NAME}</h1>" in dl.PICKER_HTML
    assert "@PRODUCT_NAME@" not in dl.PICKER_HTML


def test_every_template_environment_knows_the_name():
    """A printed document says the edition; the pay page and the portal are
    pages on a screen and say the product's name."""
    from app.routes import portal, public
    from app.services import pdf_service

    assert pdf_service._jinja_env.globals["product_name"] == EDITION_NAME
    assert pdf_service._jinja_env.globals["edition_year"] == EDITION_YEAR
    for env in (public._jinja_env, portal._jinja_env):
        assert env.globals["product_name"] == PRODUCT_NAME


def test_every_template_that_names_the_product_is_rendered_by_such_an_environment():
    """A template that says {{ product_name }} in an environment without it
    would print "Generated by" and nothing after."""
    users = {
        p.relative_to(ROOT / "app/templates").as_posix()
        for p in (ROOT / "app/templates").rglob("*.html")
        if "product_name" in p.read_text(encoding="utf-8")
        or "edition_year" in p.read_text(encoding="utf-8")
    }
    assert "invoice_pdf.html" in users and "public_pay.html" in users
    from app.routes import portal, public
    from app.services import pdf_service

    for name in sorted(users):
        if name.startswith("portal/"):
            env = portal._jinja_env
        elif name == "public_pay.html":
            env = public._jinja_env
        else:
            env = pdf_service._jinja_env
        assert "product_name" in env.globals, name
    # the invoice email and the 1099 forms have their own environment and
    # do not name the product
    assert not {"invoice_email.html"} & users


def test_the_name_renders_in_each_environment():
    from app.routes import portal, public
    from app.services import pdf_service

    out = pdf_service._jinja_env.from_string("Generated by {{ product_name }}").render()
    assert out == f"Generated by {EDITION_NAME}"
    for env in (public._jinja_env, portal._jinja_env):
        out = env.from_string("Powered by {{ product_name }}").render()
        assert out == f"Powered by {PRODUCT_NAME}"


def test_the_exe_properties_say_the_name():
    import sys

    sys.path.insert(0, str(ROOT / "packaging/windows"))
    try:
        import version_info
    finally:
        sys.path.pop(0)
    assert version_info.read_product_name(Path(app_pkg.__file__)) == PRODUCT_NAME
    assert version_info.PRODUCT_NAME == PRODUCT_NAME
    assert f"StringStruct('ProductName', '{PRODUCT_NAME}')" in version_info.render(
        "1.2.3"
    )


def test_the_installer_shows_the_name_and_no_edition():
    """Setup's pages, its messages and Windows' list of installed apps say
    the product's name, as every Setup before this one did."""
    iss = ISS.read_text(encoding="utf-8")
    assert f'#define ProductName "{PRODUCT_NAME}"' in iss
    assert "EditionYear" not in iss
    assert EDITION_NAME not in iss
    assert "\nAppName={#ProductName}\n" in iss
    assert 'Description: "Launch {#ProductName}"' in iss


def test_the_installer_keeps_what_is_on_disk_where_it_was():
    """An upgrade is the same AppId, in the same folder and Start-menu
    group. The shortcuts are named for the product alone, with no year; a
    shortcut given a new name is made beside the old one, so the script
    removes the old files first: one Start-menu entry and one desktop icon
    after an upgrade, not two."""
    iss = ISS.read_text(encoding="utf-8")
    assert "AppId={{f67ccf1c-2072-4f4a-9102-4e3897758a97}" in iss
    assert '#define InstallName "SlowBooks Pro 2026"' in iss
    assert "\nDefaultDirName={autopf}\\{#InstallName}\n" in iss
    assert "\nDefaultGroupName={#InstallName}\n" in iss
    icons = iss.split("[Icons]", 1)[1].split("\n[", 1)[0]
    names = re.findall(r'^Name: "([^"]+)"', icons, re.M)
    assert names == [
        r"{group}\SlowBooks Pro",
        r"{group}\Uninstall SlowBooks Pro",
        r"{autodesktop}\SlowBooks Pro",
    ], names
    # every shortcut an earlier Setup made is removed before the new ones
    deletes = iss.split("[InstallDelete]", 1)[1].split("\n[", 1)[0]
    old = re.findall(r'^Type: files; Name: "([^"]+)"', deletes, re.M)
    assert old == [
        r"{group}\SlowBooks Pro 2026.lnk",
        r"{group}\Uninstall SlowBooks Pro 2026.lnk",
        r"{autodesktop}\SlowBooks Pro 2026.lnk",
    ], old
    # the year is spelled out nowhere else in the script
    rest = [
        line
        for line in iss.splitlines()
        if NAMED_YEAR.search(line)
        and not line.startswith(
            ("#define InstallName", "#define ProductName", "Type: files; Name: ")
        )
    ]
    assert not rest, rest
