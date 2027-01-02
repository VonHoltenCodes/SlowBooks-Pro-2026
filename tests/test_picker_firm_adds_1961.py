"""On a firm's install the app's company list makes no company (#1961).

The Mac lap of the 2.35.0-rc.1 gate made a company from the company list
with nobody signed in, on an install with a firm profile: only a firm
administrator adds a company there. The list now offers none and the
launcher refuses one; a company is added from inside one, by a firm
administrator who has signed in. An install with no company to open still
makes its first from the list."""

import json
from pathlib import Path

import pytest

import desktop_launcher as dl
from app.services import company_service, firm_store

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    data = tmp_path / "data"
    (data / "companies").mkdir(parents=True)
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(data))
    return data


def _companies(data: Path, *files: str, there=True) -> None:
    for name in files:
        if there:
            (data / "companies" / name).write_bytes(b"books")
    (data / "companies.json").write_text(
        json.dumps(
            {
                "companies": [
                    {"name": f.removesuffix(".db").title(), "file": f} for f in files
                ],
                "last_opened": None,
            }
        ),
        encoding="utf-8",
    )


def _firm(monkeypatch, answer):
    def load(assume_supported=False):
        assert assume_supported is True  # the launcher has no database URL
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setattr(firm_store, "load", load)


def _made(monkeypatch) -> list:
    made = []

    def create(name, company_type="business"):
        made.append((name, company_type))
        return {"success": True, "file": "new.db"}

    monkeypatch.setattr(company_service, "manifest_create_company", create)
    return made


def test_with_no_firm_profile_the_list_makes_a_company_as_before(data_dir, monkeypatch):
    _companies(data_dir, "alpha.db")
    _firm(monkeypatch, None)
    made = _made(monkeypatch)
    api = dl.PickerApi(port=0)
    assert api.list_companies()["firm_adds"] == ""
    assert api.create_company("Bravo", "nonprofit")["success"] is True
    assert made == [("Bravo", "nonprofit")]


@pytest.mark.parametrize(
    "profile",
    [{"firm_id": "f", "people": {}}, firm_store.FirmError("cannot be read")],
    ids=["a firm profile", "one that cannot be read"],
)
def test_on_a_firms_install_the_list_makes_none(data_dir, monkeypatch, profile):
    _companies(data_dir, "alpha.db")
    _firm(monkeypatch, profile)
    made = _made(monkeypatch)
    api = dl.PickerApi(port=0)
    assert api.list_companies()["firm_adds"] == dl.FIRM_ADDS_COMPANIES
    assert api.create_company("Bravo") == {
        "success": False,
        "error": dl.FIRM_ADDS_COMPANIES,
    }
    assert made == []
    assert "firm administrator adds a company" in dl.FIRM_ADDS_COMPANIES
    assert "+ New Company" in dl.FIRM_ADDS_COMPANIES


@pytest.mark.parametrize("files", [(), ("gone.db",)], ids=["none", "file missing"])
def test_a_firms_install_with_no_company_to_open_still_makes_its_first(
    data_dir, monkeypatch, files
):
    _companies(data_dir, *files, there=False)
    _firm(monkeypatch, {"firm_id": "f", "people": {}})
    made = _made(monkeypatch)
    api = dl.PickerApi(port=0)
    assert api.list_companies()["firm_adds"] == ""
    assert api.create_company("Alpha")["success"] is True
    assert made == [("Alpha", "business")]


def test_the_list_hides_its_new_company_boxes_and_says_why():
    page = dl.PICKER_HTML if hasattr(dl, "PICKER_HTML") else ""
    source = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    page = page or source
    assert '<p class="hint" id="firm-adds" hidden></p>' in page
    refresh = source[source.index("async function refresh()") :]
    refresh = refresh[: refresh.index("if (!info.companies.length)")]
    assert "firmAdds.textContent = info.firm_adds || ''" in refresh
    assert "['newname', 'newtype', 'createbtn']" in refresh
    assert "hidden = !!info.firm_adds" in refresh
    # Open a backup stays: a backup is a company of its own
    assert "'backupbtn'" not in refresh


def test_the_guide_is_named_once_where_the_list_says_why_not():
    """The Mac's first window read "The guide has the steps. The Server
    Edition guide has the steps." (2.35.0-rc.1 gate)."""
    from app.services import office_serving

    source = (ROOT / "desktop_launcher.py").read_text(encoding="utf-8")
    assert r"refusal.replace(/\s*The guide has the steps\.\s*$/, '')" in source
    for sentence in office_serving.ELSEWHERE.values():
        assert sentence.endswith("guide has the steps.")
