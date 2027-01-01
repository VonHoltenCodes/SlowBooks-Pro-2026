"""Automatic updates (#1991): where an automatic update's installer may
come from, and which installer it accepts.

An automatic update runs with nobody watching, so it is held to more than
Update now: the installer comes only from the published version's own
release on the release host, a redirect goes only to that host's asset
storage, and the installer's own version is the published one exactly.

Nothing here contacts any address: the transport is a stand-in.
"""

import hashlib
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest

from app.services import app_update, auto_update

ROOT = Path(__file__).resolve().parents[1]
GH = "https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/download"
DL = "https://dl.slowbookspro.com/releases"
WIN = "SlowBooksPro-Setup-x64.exe"
ASSET_HOST = "https://release-assets.githubusercontent.com"
ASSET_URL = f"{ASSET_HOST}/github-production-release-asset/1207963651/abc?sig=x"
BYTES = b"installer bytes " * 300
SHA = hashlib.sha256(BYTES).hexdigest()
T0 = datetime(2027, 1, 4, 8, 0, tzinfo=timezone.utc)


def _manifest(version="99.0.0", **extra):
    data = {
        "version": version,
        "download_url": "https://www.slowbookspro.com/#install",
        "windows_installer_url": f"{GH}/v{version}/{WIN}",
        "windows_installer_sha256": SHA,
    }
    data.update(extra)
    return data


def _transport(monkeypatch, handler):
    seen = []

    def wrapped(request):
        seen.append(str(request.url))
        return handler(request)

    def client():
        return httpx.Client(
            transport=httpx.MockTransport(wrapped), follow_redirects=False
        )

    monkeypatch.setattr(app_update, "_client", client)
    return seen


def _automatic(version="99.0.0"):
    return auto_update.stable_plan(_manifest(version), "windows", "2.34.5")


def _job():
    return app_update.Job(who="automatic update")


# ---------------------------------------------------------------------------
# The source
# ---------------------------------------------------------------------------


def test_the_plan_of_an_automatic_update_says_it_is_one():
    assert _automatic().automatic is True
    assert app_update.plan_from(_manifest(), "windows", "2.34.5").automatic is False


@pytest.mark.parametrize("folder", ["v99.0.0", "99.0.0"])
def test_an_automatic_update_is_not_taken_from_the_lists_own_host(folder):
    manifest = _manifest(windows_installer_url=f"{DL}/{folder}/{WIN}")
    # Update now, which a person starts and clicks through, still reads it
    assert app_update.plan_from(manifest, "windows", "2.34.5").version == "99.0.0"
    with pytest.raises(app_update.UpdateRefused) as refused:
        auto_update.stable_plan(manifest, "windows", "2.34.5")
    assert refused.value.check == "address"


def test_a_computer_on_a_release_candidate_keeps_to_the_release_host_too():
    manifest = _manifest("2.35.0", windows_installer_url=f"{DL}/v2.35.0/{WIN}")
    with pytest.raises(app_update.UpdateRefused) as refused:
        auto_update.stable_plan(manifest, "windows", "2.35.0-rc.1")
    assert refused.value.check == "address"


def test_a_kept_record_from_the_lists_own_host_is_no_plan():
    state = auto_update.new_state()
    state["staged"] = {
        "version": "99.0.0",
        "sha256": SHA,
        "url": f"{DL}/v99.0.0/{WIN}",
        "plat": "windows",
        "size": len(BYTES),
    }
    assert auto_update.staged_plan(state) is None
    state["staged"]["url"] = f"{GH}/v99.0.0/{WIN}"
    kept = auto_update.staged_plan(state)
    assert kept is not None and kept.automatic is True


# ---------------------------------------------------------------------------
# Redirects
# ---------------------------------------------------------------------------


def test_an_automatic_download_follows_the_release_host_to_its_storage(
    monkeypatch, tmp_path
):
    def handler(request):
        if request.url.host == "github.com":
            return httpx.Response(302, headers={"location": ASSET_URL})
        return httpx.Response(200, content=BYTES)

    seen = _transport(monkeypatch, handler)
    dest = tmp_path / WIN
    app_update.download(_automatic(), dest, _job())
    assert dest.read_bytes() == BYTES
    assert seen == [f"{GH}/v99.0.0/{WIN}", ASSET_URL]


@pytest.mark.parametrize(
    "location",
    [
        f"{GH}/v99.0.1/{WIN}",
        f"{GH}/v99.0.0-rc.1/{WIN}",
        f"{GH}/v99.0.0/{WIN}",
        f"{DL}/v99.0.0/{WIN}",
    ],
)
def test_an_automatic_download_is_redirected_only_to_the_asset_storage(
    monkeypatch, tmp_path, location
):
    seen = _transport(
        monkeypatch, lambda r: httpx.Response(302, headers={"location": location})
    )
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.download(_automatic(), tmp_path / WIN, _job())
    assert refused.value.check == "address"
    # refused before it was asked for
    assert seen == [f"{GH}/v99.0.0/{WIN}"]
    assert not (tmp_path / WIN).exists()


def test_an_automatic_download_never_starts_at_the_lists_own_host(
    monkeypatch, tmp_path
):
    seen = _transport(monkeypatch, lambda r: httpx.Response(200, content=BYTES))
    plan = app_update.Plan(
        version="99.0.0",
        url=f"{DL}/v99.0.0/{WIN}",
        sha256=SHA,
        plat="windows",
        automatic=True,
    )
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.download(plan, tmp_path / WIN, _job())
    assert refused.value.check == "address"
    assert seen == []


@pytest.mark.parametrize(
    "location", [f"{GH}/v99.0.1/{WIN}", f"{DL}/v98.0.0/{WIN}", f"{DL}/{WIN}"]
)
def test_update_now_is_never_redirected_to_another_releases_file(
    monkeypatch, tmp_path, location
):
    plan = app_update.plan_from(
        _manifest(windows_installer_url=f"{DL}/v99.0.0/{WIN}"), "windows", "2.34.5"
    )
    seen = _transport(
        monkeypatch, lambda r: httpx.Response(302, headers={"location": location})
    )
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.download(plan, tmp_path / WIN, app_update.Job(who="admin"))
    assert refused.value.check == "address"
    assert seen == [f"{DL}/v99.0.0/{WIN}"]


def test_update_now_still_follows_its_own_releases_redirects(monkeypatch, tmp_path):
    def handler(request):
        if request.url.host == "dl.slowbookspro.com":
            return httpx.Response(302, headers={"location": f"{GH}/v99.0.0/{WIN}"})
        if request.url.host == "github.com":
            return httpx.Response(302, headers={"location": ASSET_URL})
        return httpx.Response(200, content=BYTES)

    plan = app_update.plan_from(
        _manifest(windows_installer_url=f"{DL}/v99.0.0/{WIN}"), "windows", "2.34.5"
    )
    _transport(monkeypatch, handler)
    dest = tmp_path / WIN
    app_update.download(plan, dest, app_update.Job(who="admin"))
    assert dest.read_bytes() == BYTES


# ---------------------------------------------------------------------------
# The installer's own version
# ---------------------------------------------------------------------------


def _windows(monkeypatch, version):
    monkeypatch.setattr(app_update, "_windows_trust_status", lambda p: 0)
    monkeypatch.setattr(
        app_update,
        "_windows_signer_subject",
        lambda p: app_update.WINDOWS_SIGNER_SUBJECT,
    )
    monkeypatch.setattr(app_update, "_windows_product_version", lambda p: version)


@pytest.mark.parametrize("found", ["99.0.1", "99.1.0", "100.0.0", "98.9.9"])
def test_an_automatic_update_takes_the_published_version_and_no_other(
    monkeypatch, tmp_path, found
):
    _windows(monkeypatch, found)
    path = tmp_path / WIN
    path.write_bytes(BYTES)
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.verify(path, _automatic())
    assert refused.value.check == "version"


def test_an_automatic_update_takes_the_published_version(monkeypatch, tmp_path):
    _windows(monkeypatch, "99.0.0")
    path = tmp_path / WIN
    path.write_bytes(BYTES)
    app_update.verify(path, _automatic())


def test_update_now_still_takes_an_installer_newer_than_the_published_number(
    monkeypatch, tmp_path
):
    _windows(monkeypatch, "99.0.1")
    path = tmp_path / WIN
    path.write_bytes(BYTES)
    app_update.verify(path, app_update.plan_from(_manifest(), "windows", "2.34.5"))


def test_the_mac_check_is_exact_for_an_automatic_update(monkeypatch, tmp_path):
    seen = []
    monkeypatch.setattr(
        app_update, "verify_macos", lambda path, version, **kw: seen.append(kw)
    )
    path = tmp_path / "SlowBooksPro-macos-arm64.dmg"
    path.write_bytes(BYTES)
    plan = app_update.Plan(
        version="99.0.0",
        url=f"{GH}/v99.0.0/{path.name}",
        sha256=SHA,
        plat="macos",
        automatic=True,
    )
    app_update.verify(path, plan)
    assert seen == [{"exact": True}]


def test_the_version_rule_in_words():
    app_update.check_installer_version("2.35.0", "2.35.0", exact=True)
    app_update.check_installer_version("2.35.1", "2.35.0")
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.check_installer_version("2.35.1", "2.35.0", exact=True)
    assert "not the published 2.35.0" in refused.value.sentence


def test_the_apply_script_takes_the_planned_version_and_no_other():
    text = ROOT.joinpath("scripts", "windows", "auto-update-apply.ps1").read_text(
        encoding="ascii"
    )
    assert "[version]$product -ne [version]$ToVersion" in text
    assert "-lt [version]$ToVersion" not in text
