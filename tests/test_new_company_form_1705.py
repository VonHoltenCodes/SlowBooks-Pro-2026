"""+ New Company and the desktop's company picker make a company of the type
chosen, as Settings would, and under the file name typed (#1705)."""

import re
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

import desktop_launcher as dl
from app.models.accounts import Account
from app.models.cost_codes import CostCode
from app.models.settings import Settings
from app.routes import construction, nonprofit
from app.routes import settings as settings_routes
from app.services import company_service, company_type

JS = Path(__file__).resolve().parents[1] / "app" / "static" / "js"


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    data = tmp_path / "data"
    monkeypatch.setenv("SLOWBOOKS_DATA_DIR", str(data))
    return data


def _open(data, filename):
    path = data / "companies" / filename
    return create_engine("sqlite:///" + path.as_posix())


def _books(data, filename, act=None) -> dict:
    engine = _open(data, filename)
    try:
        with Session(engine) as db:
            if act:
                act(db)
            return {
                "settings": {
                    s.key: s.value
                    for s in db.query(Settings).all()
                    if s.key != "company_name"
                },
                "accounts": sorted(
                    (
                        a.account_number,
                        a.name,
                        a.account_type.value,
                        a.detail_type or "",
                        a.is_system,
                    )
                    for a in db.query(Account).all()
                ),
                "codes": sorted(c.code for c in db.query(CostCode).all()),
            }
    finally:
        engine.dispose()


def _switch_in_settings(kind):
    """What Settings → Company Type does: the save, then the type's setup."""

    def act(db):
        settings_routes.update_settings(
            settings_routes.SettingsUpdate(company_type=kind),
            SimpleNamespace(state=SimpleNamespace()),
            db,
        )
        {"nonprofit": nonprofit.setup_accounts, "construction": construction.setup}[
            kind
        ](db)

    return act


@pytest.mark.parametrize("kind", ["nonprofit", "construction"])
def test_a_company_made_as_a_type_is_one_switched_to_it(client, data_dir, kind):
    r = client.post(
        "/api/companies", json={"name": "Lantern Hill Arts", "company_type": kind}
    )
    assert r.status_code == 201, r.text
    made = _books(data_dir, r.json()["file"])
    other = company_service.manifest_create_company("Juniper Row Arts")
    before = _books(data_dir, other["file"])
    switched = _books(data_dir, other["file"], _switch_in_settings(kind))
    assert made["settings"]["company_type"] == kind
    assert made == switched
    assert len(made["accounts"]) > len(before["accounts"])


def test_a_company_made_as_real_estate_is_one_switched_to_it(client, data_dir):
    """Real Estate (#1696) sets up nothing of its own: the type is saved, the
    chart is the business one, and Brokerage waits under Features."""
    r = client.post(
        "/api/companies",
        json={"name": "Lantern Hill Homes", "company_type": "real_estate"},
    )
    assert r.status_code == 201, r.text
    made = _books(data_dir, r.json()["file"])
    other = company_service.manifest_create_company("Juniper Row Homes")
    before = _books(data_dir, other["file"])

    def switch(db):
        settings_routes.update_settings(
            settings_routes.SettingsUpdate(company_type="real_estate"),
            SimpleNamespace(state=SimpleNamespace()),
            db,
        )

    switched = _books(data_dir, other["file"], switch)
    assert made["settings"]["company_type"] == "real_estate"
    assert made == switched
    assert made["accounts"] == before["accounts"]
    assert "feature_brokerage" not in made["settings"]


def test_the_picker_makes_a_company_of_the_type_chosen(data_dir):
    made = dl.PickerApi(port=0).create_company("Lantern Hill Arts", "nonprofit")
    assert made["success"], made
    books = _books(data_dir, made["file"])
    assert books["settings"]["company_type"] == "nonprofit"
    assert "3400" in [a[0] for a in books["accounts"]]


def test_a_company_with_no_type_chosen_is_what_it_was(client, data_dir):
    plain = client.post("/api/companies", json={"name": "Alder Street Books"}).json()
    chosen = client.post(
        "/api/companies",
        json={"name": "Alder Street Toys", "company_type": "business"},
    ).json()
    books = _books(data_dir, plain["file"])
    assert "company_type" not in books["settings"]
    assert books == _books(data_dir, chosen["file"])


def test_an_unknown_type_makes_no_company(client, data_dir):
    r = client.post(
        "/api/companies", json={"name": "Alder Street", "company_type": "club"}
    )
    assert r.status_code == 400
    assert r.json()["detail"] == (
        "company_type must be one of: business, construction, nonprofit, real_estate"
    )
    assert company_service.manifest_list_companies() == []


def test_a_type_that_cannot_be_set_up_leaves_no_file(data_dir, monkeypatch):
    def fails(db, kind):
        raise RuntimeError("no")

    monkeypatch.setattr(company_type, "give", fails)
    made = company_service.manifest_create_company("Alder", company_type="nonprofit")
    assert made["success"] is False
    assert company_service.manifest_list_companies() == []
    assert not (data_dir / "companies" / "alder.db").exists()


def test_every_list_of_company_types_is_the_same():
    want = list(company_type.COMPANY_TYPES.items())
    found = r'<option value="(\w+)"[^>]*>([^<]+)</option>'
    picker = dl.PICKER_HTML
    picker = picker[picker.index('<select id="newtype">') :]
    assert re.findall(found, picker[: picker.index("</select>")]) == want
    js = (JS / "settings.js").read_text(encoding="utf-8")
    js = js[js.index("companyTypeOptions(current) {") :]
    assert re.findall(found, js[: js.index("`;")]) == want
    assert settings_routes.ENUM_SETTINGS["company_type"] == {k for k, _ in want}


def test_the_file_name_typed_is_the_files_name(client, data_dir):
    r = client.post(
        "/api/companies",
        json={"name": "Lantern Hill Pottery", "database_name": "lantern_2027"},
    )
    assert r.status_code == 201, r.text
    assert r.json()["file"] == "lantern_2027.db"
    assert (data_dir / "companies" / "lantern_2027.db").exists()


def test_a_file_name_no_company_can_have_is_refused(client, data_dir):
    for bad in ("../outside", "a b", "é"):
        r = client.post(
            "/api/companies", json={"name": "Lantern", "database_name": bad}
        )
        assert r.status_code == 400
        assert r.json()["detail"] == (
            "Invalid file name. Use only letters, numbers, underscores, and hyphens."
        )


def test_another_file_name_does_not_make_a_second_company_of_one_name(client, data_dir):
    first = {"name": "Lantern Hill", "database_name": "lantern_a"}
    assert client.post("/api/companies", json=first).status_code == 201
    for body in ({"database_name": "lantern_b"}, {}):
        r = client.post("/api/companies", json={"name": "lantern hill", **body})
        assert r.status_code == 400
        assert r.json()["detail"] == (
            "Another company file (lantern_a.db) is already named 'lantern hill'. "
            "Choose a name that tells the two apart."
        )


def test_a_server_that_needs_the_name_asks_for_it_in_the_forms_words(
    client, monkeypatch
):
    monkeypatch.setattr(company_service, "_is_sqlite", lambda: False)
    r = client.post("/api/companies", json={"name": "Lakeside"})
    assert r.status_code == 400
    assert r.json()["detail"] == "File name is required"


def test_a_file_name_already_taken_says_to_choose_another(client, data_dir):
    first = {"name": "Lantern Hill", "database_name": "lantern-a"}
    assert client.post("/api/companies", json=first).status_code == 201
    r = client.post(
        "/api/companies", json={"name": "Cedar Bend", "database_name": "Lantern-A"}
    )
    assert r.status_code == 400, r.text
    assert r.json()["detail"] == (
        "A company file named 'lantern-a.db' already exists. Choose another file name."
    )
