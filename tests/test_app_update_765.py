"""Update now (#765): download, verify and open the installer from inside the
desktop app.

Off by default, an administrator's setting, the installed desktop app on
Windows and macOS only. These tests inject the manifest, the download and the
verifier as stand-ins; the Windows trust checks themselves run against real
files on a Windows runner at the end of this file.
"""

import ast
import hashlib
import os
import secrets
import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient

from app import __version__
from app.main import app
from app.models.audit import AuditLog
from app.models.users import User
from app.routes import system as system_routes
from app.services import app_update
from app.services import auth as auth_service

ROOT = Path(__file__).resolve().parents[1]
GH = "https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/download"
WIN_URL = f"{GH}/v99.0.0/SlowBooksPro-Setup-x64.exe"
MAC_URL = f"{GH}/v99.0.0/SlowBooksPro-macos-arm64.dmg"
ASSET_HOST = "https://release-assets.githubusercontent.com"
ASSET_URL = f"{ASSET_HOST}/github-production-release-asset/1207963651/abc?sig=x"
BYTES = b"installer bytes " * 1000
SHA = hashlib.sha256(BYTES).hexdigest()


def _manifest(**extra):
    data = {
        "version": "99.0.0",
        "download_url": "https://www.slowbookspro.com/#install",
        "windows_installer_url": WIN_URL,
        "windows_installer_sha256": SHA,
        "macos_installer_url": MAC_URL,
        "macos_installer_sha256": SHA,
    }
    data.update(extra)
    return data


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    system_routes._cache["at"] = 0.0
    system_routes._cache["result"] = None
    monkeypatch.setattr(app_update, "_current", None)
    yield
    system_routes._cache["at"] = 0.0
    system_routes._cache["result"] = None


# ---------------------------------------------------------------------------
# Fixed in code: the manifest address, the allow-list, the expected signers
# ---------------------------------------------------------------------------


def test_the_addresses_and_signers_are_constants():
    assert app_update.MANIFEST_URL == "https://dl.slowbookspro.com/latest.json"
    assert system_routes.LATEST_URL == app_update.MANIFEST_URL
    assert app_update.INSTALLER_SOURCES == (
        ("github.com", "/VonHoltenCodes/SlowBooks-Pro-2026/releases/download/"),
        (
            "release-assets.githubusercontent.com",
            "/github-production-release-asset/1207963651/",
        ),
        (
            "objects.githubusercontent.com",
            "/github-production-release-asset-2e65be/1207963651/",
        ),
        ("dl.slowbookspro.com", "/releases/"),
    )
    assert app_update.WINDOWS_SIGNER_SUBJECT.startswith("CN=")
    assert app_update.WINDOWS_SIGNER_SUBJECT.endswith(", C=US")
    assert app_update.MACOS_TEAM_ID == "A98UX34Y88"


def test_nothing_in_the_update_code_reads_the_environment_but_the_installer_env():
    """No environment variable can change the manifest address, the
    allow-list or the signer: the only read of the environment is the copy
    handed to the installer (with the app's own variables taken out)."""
    tree = ast.parse((ROOT / "app/services/app_update.py").read_text("utf-8"))
    readers = []
    for fn in ast.walk(tree):
        if not isinstance(fn, ast.FunctionDef):
            continue
        for node in ast.walk(fn):
            if isinstance(node, ast.Attribute) and node.attr in ("environ", "getenv"):
                readers.append(fn.name)
    assert set(readers) == {"_installer_env"}
    # the HTTP clients do not take proxies or certificate files from it
    assert "trust_env=False" in (ROOT / "app/services/app_update.py").read_text()


def test_setting_look_alike_variables_changes_nothing(monkeypatch):
    for name in ("SLOWBOOKS_UPDATE_URL", "SLOWBOOKS_MANIFEST_URL", "SSL_CERT_FILE"):
        monkeypatch.setenv(name, "https://example.invalid/latest.json")
    with app_update._client() as client:
        assert client._trust_env is False
    assert app_update.MANIFEST_URL == "https://dl.slowbookspro.com/latest.json"


# ---------------------------------------------------------------------------
# The allow-list
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        WIN_URL,
        "https://dl.slowbookspro.com/releases/2.34.0/SlowBooksPro-Setup-x64.exe",
        "https://github.com:443/VonHoltenCodes/SlowBooks-Pro-2026/releases/download/v9.0.0/SlowBooksPro-Setup-x64.exe",
    ],
)
def test_an_allowed_installer_address(url):
    assert app_update.address_refusal(url, "windows") == ""


@pytest.mark.parametrize(
    "url",
    [
        WIN_URL.replace("https://", "http://"),
        WIN_URL.replace("github.com", "github.com.example.invalid"),
        WIN_URL.replace("github.com", "example.invalid"),
        WIN_URL.replace("SlowBooks-Pro-2026", "Another-Repo"),
        WIN_URL.replace("https://", "https://someone@"),
        WIN_URL.replace("github.com", "github.com:8443"),
        WIN_URL + "?x=1",
        WIN_URL + "#x",
        WIN_URL.replace("SlowBooksPro-Setup-x64.exe", "Other.exe"),
        f"{GH}/v99.0.0/../../../../other/SlowBooksPro-Setup-x64.exe",
        f"{GH}/v99.0.0/%2e%2e/SlowBooksPro-Setup-x64.exe",
        "https://dl.slowbookspro.com/SlowBooksPro-Setup-x64.exe",
        "javascript:alert(1)",
        "file:///C:/Windows/System32/cmd.exe",
        "",
        # GitHub's storage host only as a redirect, never named outright
        ASSET_URL,
    ],
)
def test_an_installer_address_off_the_list_is_refused(url):
    assert app_update.address_refusal(url, "windows") != ""


def test_the_storage_host_is_accepted_only_as_a_redirect_for_this_repo():
    assert app_update.address_refusal(ASSET_URL, "windows", redirect=True) == ""
    other = ASSET_URL.replace("1207963651", "1")
    assert app_update.address_refusal(other, "windows", redirect=True) != ""


def test_the_mac_installer_must_be_named_for_the_mac():
    assert app_update.address_refusal(MAC_URL, "macos") == ""
    assert app_update.address_refusal(WIN_URL, "macos") != ""


# ---------------------------------------------------------------------------
# The manifest
# ---------------------------------------------------------------------------


def test_a_plan_from_a_good_manifest():
    plan = app_update.plan_from(_manifest(), "windows", "2.33.0")
    assert (plan.version, plan.url, plan.sha256) == ("99.0.0", WIN_URL, SHA)


@pytest.mark.parametrize(
    "extra, check",
    [
        ({"version": "2.33.0"}, "version"),  # the same version
        ({"version": "2.32.9"}, "version"),  # older
        ({"version": "99.0.0-rc.1"}, "version"),
        ({"version": ""}, "version"),
        ({"windows_installer_sha256": "nothex"}, "manifest"),
        ({"windows_installer_sha256": ""}, "manifest"),
        ({"windows_installer_url": ""}, "manifest"),
        ({"windows_installer_url": "https://example.invalid/x.exe"}, "address"),
    ],
)
def test_a_manifest_that_does_not_pass_is_refused(extra, check):
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.plan_from(_manifest(**extra), "windows", "2.33.0")
    assert refused.value.check == check


@pytest.mark.parametrize(
    "url",
    [
        WIN_URL,
        "https://dl.slowbookspro.com/releases/99.0.0/SlowBooksPro-Setup-x64.exe",
        "https://dl.slowbookspro.com/releases/v99.0.0/SlowBooksPro-Setup-x64.exe",
    ],
)
def test_an_address_in_the_published_versions_own_release(url):
    assert app_update.release_refusal(url, "99.0.0") == ""
    plan = app_update.plan_from(
        _manifest(windows_installer_url=url), "windows", "2.33.0"
    )
    assert plan.url == url


@pytest.mark.parametrize(
    "url",
    [
        # a release candidate is signed alike and carries the release's number
        WIN_URL.replace("v99.0.0", "v99.0.0-rc.1"),
        # another release, older or newer
        WIN_URL.replace("v99.0.0", "v98.0.0"),
        WIN_URL.replace("v99.0.0", "v99.0.1"),
        WIN_URL.replace("v99.0.0", "v99.0.00"),
        # the version's folder somewhere other than directly under the host's
        f"{GH}/v98.0.0/v99.0.0/SlowBooksPro-Setup-x64.exe",
        f"{GH}/v99.0.0/extra/SlowBooksPro-Setup-x64.exe",
        "https://dl.slowbookspro.com/releases/SlowBooksPro-Setup-x64.exe",
        "https://dl.slowbookspro.com/releases/2.34.0/SlowBooksPro-Setup-x64.exe",
    ],
)
def test_an_address_in_another_release_is_refused(url):
    assert app_update.release_refusal(url, "99.0.0") != ""
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.plan_from(_manifest(windows_installer_url=url), "windows", "2.33.0")
    assert refused.value.check == "address"


def test_the_manifest_version_must_be_newer_than_the_running_one():
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.plan_from(_manifest(), "windows", "99.0.0")
    assert refused.value.check == "version"
    assert "not newer" in refused.value.sentence


def test_a_mac_below_the_minimum_is_refused(monkeypatch):
    monkeypatch.setattr(system_routes, "_this_macos", lambda: "14.0")
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.plan_from(_manifest(macos_minimum="15.0"), "macos", "2.33.0")
    assert refused.value.check == "version"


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


def test_the_manifest_is_read_from_its_address_only(monkeypatch):
    seen = _transport(monkeypatch, lambda r: httpx.Response(200, json=_manifest()))
    assert app_update.fetch_manifest()["version"] == "99.0.0"
    assert seen == [app_update.MANIFEST_URL]


def test_a_manifest_redirect_is_not_followed(monkeypatch):
    seen = _transport(
        monkeypatch,
        lambda r: httpx.Response(302, headers={"location": "https://example.invalid/"}),
    )
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.fetch_manifest()
    assert refused.value.check == "manifest"
    assert seen == [app_update.MANIFEST_URL]


def test_an_oversized_manifest_is_refused(monkeypatch):
    big = b"{" + b" " * (app_update.MAX_MANIFEST_BYTES + 10) + b"}"
    _transport(monkeypatch, lambda r: httpx.Response(200, content=big))
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.fetch_manifest()
    assert refused.value.check == "manifest"


# ---------------------------------------------------------------------------
# The download
# ---------------------------------------------------------------------------


def _plan(plat="windows", url=WIN_URL):
    return app_update.Plan(version="99.0.0", url=url, sha256=SHA, plat=plat)


def _job():
    return app_update.Job(who="admin", from_version="2.33.0")


def test_a_download_follows_a_redirect_on_the_list(monkeypatch, tmp_path):
    def handler(request):
        if request.url.host == "github.com":
            return httpx.Response(302, headers={"location": ASSET_URL})
        return httpx.Response(200, content=BYTES)

    seen = _transport(monkeypatch, handler)
    job = _job()
    dest = tmp_path / "SlowBooksPro-Setup-x64.exe"
    app_update.download(_plan(), dest, job)
    assert dest.read_bytes() == BYTES
    assert seen == [WIN_URL, ASSET_URL]
    assert job.received == len(BYTES)


def test_a_redirect_off_the_list_is_refused_before_it_is_asked_for(
    monkeypatch, tmp_path
):
    seen = _transport(
        monkeypatch,
        lambda r: httpx.Response(
            302, headers={"location": "https://example.invalid/x.exe"}
        ),
    )
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.download(_plan(), tmp_path / "f.exe", _job())
    assert refused.value.check == "address"
    assert seen == [WIN_URL]


def test_too_many_redirects_are_refused(monkeypatch, tmp_path):
    _transport(
        monkeypatch, lambda r: httpx.Response(302, headers={"location": WIN_URL})
    )
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.download(_plan(), tmp_path / "f.exe", _job())
    assert refused.value.check == "download"


def test_an_announced_size_over_the_cap_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(app_update, "MAX_INSTALLER_BYTES", 100)
    _transport(monkeypatch, lambda r: httpx.Response(200, content=BYTES))
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.download(_plan(), tmp_path / "f.exe", _job())
    assert refused.value.check == "download"


def test_a_body_over_the_cap_is_cut_off(monkeypatch, tmp_path):
    monkeypatch.setattr(app_update, "MAX_INSTALLER_BYTES", 100)

    _transport(
        monkeypatch, lambda r: httpx.Response(200, content=httpx.ByteStream(BYTES))
    )
    with pytest.raises(app_update.UpdateRefused):
        app_update.download(_plan(), tmp_path / "f.exe", _job())


def test_a_download_past_its_time_limit_is_refused(monkeypatch, tmp_path):
    monkeypatch.setattr(app_update, "DOWNLOAD_DEADLINE_SECONDS", -1)
    _transport(monkeypatch, lambda r: httpx.Response(200, content=BYTES))
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.download(_plan(), tmp_path / "f.exe", _job())
    assert "too long" in refused.value.sentence


def test_a_server_error_is_refused(monkeypatch, tmp_path):
    _transport(monkeypatch, lambda r: httpx.Response(404))
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.download(_plan(), tmp_path / "f.exe", _job())
    assert refused.value.check == "download"


def test_a_cancelled_download_stops(monkeypatch, tmp_path):
    _transport(monkeypatch, lambda r: httpx.Response(200, content=BYTES))
    job = _job()
    job.cancel.set()
    with pytest.raises(app_update.Cancelled):
        app_update.download(_plan(), tmp_path / "f.exe", job)


def test_a_download_never_overwrites_a_file(monkeypatch, tmp_path):
    _transport(monkeypatch, lambda r: httpx.Response(200, content=BYTES))
    dest = tmp_path / "f.exe"
    dest.write_bytes(b"there first")
    with pytest.raises(app_update.UpdateRefused):
        app_update.download(_plan(), dest, _job())
    assert dest.read_bytes() == b"there first"


# ---------------------------------------------------------------------------
# The whole run, with stand-ins
# ---------------------------------------------------------------------------


class _Fakes:
    def __init__(self, manifest=None, body=BYTES, verify_error=None, launch_error=None):
        self.manifest = manifest or _manifest()
        self.body = body
        self.verify_error = verify_error
        self.launch_error = launch_error
        self.downloaded = None
        self.verified = None
        self.launched = None
        self.recorded = []

    def fetch(self):
        return self.manifest

    def fetch_file(self, plan, dest, job):
        self.downloaded = dest
        dest.write_bytes(self.body)

    def check(self, path, plan):
        self.verified = path
        if self.verify_error:
            raise self.verify_error
        if not app_update.hmac.compare_digest(app_update.sha256_of(path), plan.sha256):
            raise app_update.UpdateRefused("checksum", "mismatch")

    def open_installer(self, path, plat):
        if self.launch_error:
            raise self.launch_error
        self.launched = (path, plat)

    def run(self, plat="windows", job=None):
        job = job or _job()
        return app_update.run(
            job,
            plat=plat,
            fetch=self.fetch,
            fetch_file=self.fetch_file,
            check=self.check,
            open_installer=self.open_installer,
            record=self.recorded.append,
        )


@pytest.mark.parametrize("plat", ["windows", "macos"])
def test_a_verified_installer_is_opened_from_a_private_folder(plat):
    fakes = _Fakes()
    job = fakes.run(plat)
    assert job.state == "launched", job.message
    path, launched_plat = fakes.launched
    assert launched_plat == plat
    assert path.name == app_update.INSTALLER_NAMES[plat]
    assert path.parent.name.startswith("slowbooks-update-")
    if os.name == "posix":
        assert (path.parent.stat().st_mode & 0o777) == 0o700
    assert "again" in job.message
    assert fakes.recorded == [job]
    assert app_update.result_words(job) == "installer opened"
    path.unlink()
    path.parent.rmdir()


def test_a_checksum_that_does_not_match_deletes_the_file_and_opens_nothing():
    fakes = _Fakes(body=b"something else")
    job = fakes.run()
    assert job.state == "failed"
    assert job.check == "checksum"
    assert fakes.launched is None
    assert not fakes.downloaded.exists()
    assert not fakes.downloaded.parent.exists()
    assert job.download_url == "https://www.slowbookspro.com/#install"
    assert app_update.result_words(job).startswith("refused: ")


@pytest.mark.parametrize("check", ["signature", "signer", "gatekeeper", "version"])
def test_a_failed_verification_deletes_the_file_and_says_which_check(check):
    fakes = _Fakes(verify_error=app_update.UpdateRefused(check, "It failed."))
    job = fakes.run()
    assert job.state == "failed"
    assert job.check == check
    assert "It failed." in job.message
    assert fakes.launched is None
    assert not fakes.downloaded.parent.exists()


def test_an_installer_that_will_not_open_leaves_nothing_behind():
    fakes = _Fakes(launch_error=app_update.UpdateRefused("launch", "No."))
    job = fakes.run()
    assert (job.state, job.check) == ("failed", "launch")
    assert not fakes.downloaded.parent.exists()


def test_a_cancelled_run_leaves_nothing_behind():
    fakes = _Fakes()
    job = _job()

    def fetch_file(plan, dest, j):
        fakes.downloaded = dest
        dest.write_bytes(BYTES[:10])
        j.cancel.set()
        raise app_update.Cancelled()

    fakes.fetch_file = fetch_file
    fakes.run(job=job)
    assert job.state == "cancelled"
    assert fakes.launched is None
    assert not fakes.downloaded.parent.exists()
    assert app_update.result_words(job) == "cancelled"


def test_a_manifest_link_that_is_not_https_is_never_offered():
    fakes = _Fakes(manifest=_manifest(download_url="javascript:alert(1)"))
    fakes.verify_error = app_update.UpdateRefused("signer", "No.")
    job = fakes.run()
    assert job.download_url == "https://www.slowbookspro.com/#install"


def test_the_real_verify_checks_the_sha256_first(monkeypatch, tmp_path):
    path = tmp_path / "SlowBooksPro-Setup-x64.exe"
    path.write_bytes(b"not the published bytes")
    called = []
    monkeypatch.setattr(app_update, "verify_windows", lambda *a: called.append(a))
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.verify(path, _plan())
    assert refused.value.check == "checksum"
    assert called == []
    path.write_bytes(BYTES)
    app_update.verify(path, _plan())
    assert called == [(path, "99.0.0")]


# ---------------------------------------------------------------------------
# Windows verifier (logic; the trust calls are stood in for here)
# ---------------------------------------------------------------------------


def _windows(monkeypatch, status=0, subject=None, version="99.0.0"):
    monkeypatch.setattr(app_update, "_windows_trust_status", lambda p: status)
    monkeypatch.setattr(
        app_update,
        "_windows_signer_subject",
        lambda p: app_update.WINDOWS_SIGNER_SUBJECT if subject is None else subject,
    )
    monkeypatch.setattr(app_update, "_windows_product_version", lambda p: version)


def test_windows_accepts_a_valid_signature_by_the_publisher(monkeypatch, tmp_path):
    _windows(monkeypatch)
    app_update.verify_windows(tmp_path / "x.exe", "99.0.0")


@pytest.mark.parametrize("status", [-2146762496, -2146762487, -2146869232, 1])
def test_windows_refuses_a_signature_windows_does_not_trust(monkeypatch, status):
    _windows(monkeypatch, status=status)
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.verify_windows(Path("x.exe"), "99.0.0")
    assert refused.value.check == "signature"


@pytest.mark.parametrize(
    "subject",
    [
        "",
        "CN=Another Publisher, O=Another Publisher, C=US",
        app_update.WINDOWS_SIGNER_SUBJECT.upper(),
        app_update.WINDOWS_SIGNER_SUBJECT + " ",
        app_update.WINDOWS_SIGNER_SUBJECT.replace(", C=US", ", C=CA"),
    ],
)
def test_windows_refuses_any_other_signer_exactly(monkeypatch, subject):
    _windows(monkeypatch, subject=subject)
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.verify_windows(Path("x.exe"), "99.0.0")
    assert refused.value.check == "signer"


@pytest.mark.parametrize("version", ["98.9.9", "", "unknown"])
def test_windows_refuses_an_installer_older_or_unreadable(monkeypatch, version):
    _windows(monkeypatch, version=version)
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.verify_windows(Path("x.exe"), "99.0.0")
    assert refused.value.check == "version"


def test_windows_accepts_an_installer_newer_than_the_manifest(monkeypatch):
    _windows(monkeypatch, version="99.0.1")
    app_update.verify_windows(Path("x.exe"), "99.0.0")


# ---------------------------------------------------------------------------
# macOS verifier, with a stand-in for the system tools
# ---------------------------------------------------------------------------


class _Mac:
    def __init__(
        self,
        strict=0,
        assess=0,
        source="Notarized Developer ID",
        dmg_team="A98UX34Y88",
        app_team="A98UX34Y88",
        version="99.0.0",
        attach=0,
    ):
        self.strict, self.assess, self.source = strict, assess, source
        self.dmg_team, self.app_team, self.version = dmg_team, app_team, version
        self.attach = attach
        self.calls = []
        self.mount = None

    def __call__(self, args):
        assert isinstance(args, list) and args[0].startswith("/usr/")
        self.calls.append(args)
        done = SimpleNamespace(returncode=0, stdout="", stderr="")
        tool, target = args[0], args[-1]
        is_app = target.endswith(".app")
        if tool == "/usr/bin/codesign" and "--verify" in args:
            done.returncode = self.strict
        elif tool == "/usr/sbin/spctl":
            done.returncode = self.assess
            done.stderr = f"{target}: accepted\nsource={self.source}\n"
        elif tool == "/usr/bin/codesign":
            team = self.app_team if is_app else self.dmg_team
            done.stderr = f"Identifier=x\nTeamIdentifier={team}\n"
        elif tool == "/usr/bin/hdiutil" and args[1] == "attach":
            done.returncode = self.attach
            self.mount = Path(args[args.index("-mountpoint") + 1])
            contents = self.mount / app_update.MAC_APP_NAME / "Contents"
            contents.mkdir(parents=True)
            import plistlib

            (contents / "Info.plist").write_bytes(
                plistlib.dumps({"CFBundleShortVersionString": self.version})
            )
        return done


def test_mac_accepts_a_notarized_image_and_app_by_the_publisher(tmp_path):
    mac = _Mac()
    app_update.verify_macos(tmp_path / "x.dmg", "99.0.0", run=mac)
    tools = [c[0] for c in mac.calls]
    assert "/usr/sbin/spctl" in tools
    assert ["/usr/bin/hdiutil", "detach"] == mac.calls[-1][:2]
    assert not mac.mount.exists()
    # the image is assessed as a download is, and the app as a program
    assert ["--type", "open"] == mac.calls[1][2:4]
    assert any(
        c[:4] == ["/usr/sbin/spctl", "--assess", "--type", "execute"] for c in mac.calls
    )


@pytest.mark.parametrize(
    "kwargs, check",
    [
        ({"strict": 1}, "signature"),
        ({"assess": 3}, "gatekeeper"),
        ({"source": "Unnotarized Developer ID"}, "gatekeeper"),
        ({"dmg_team": "ZZZZZZZZZZ"}, "signer"),
        ({"dmg_team": ""}, "signer"),
        ({"app_team": "ZZZZZZZZZZ"}, "signer"),
        ({"version": "98.0.0"}, "version"),
        ({"version": ""}, "version"),
        ({"attach": 1}, "signature"),
    ],
)
def test_mac_refuses(tmp_path, kwargs, check):
    mac = _Mac(**kwargs)
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.verify_macos(tmp_path / "x.dmg", "99.0.0", run=mac)
    assert refused.value.check == check
    if mac.mount is not None:
        assert not mac.mount.exists()


# ---------------------------------------------------------------------------
# Opening the installer: a fixed argument list
# ---------------------------------------------------------------------------


def test_the_installer_is_opened_with_its_path_alone(monkeypatch, tmp_path):
    seen = []

    class Popen:
        def __init__(self, args, **kw):
            seen.append((args, kw))

    monkeypatch.setattr(app_update.subprocess, "Popen", Popen)
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    monkeypatch.setenv("PAYROLL_ENCRYPTION_SECRET", secrets.token_urlsafe(8))
    exe = tmp_path / "SlowBooksPro-Setup-x64.exe"
    app_update.launch(exe, "windows")
    app_update.launch(tmp_path / "SlowBooksPro-macos-arm64.dmg", "macos")
    (win_args, win_kw), (mac_args, mac_kw) = seen
    assert win_args == [str(exe)]
    assert mac_args == ["/usr/bin/open", str(tmp_path / "SlowBooksPro-macos-arm64.dmg")]
    for kw in (win_kw, mac_kw):
        assert not kw.get("shell")
        assert "SLOWBOOKS_DESKTOP" not in kw["env"]
        assert "PAYROLL_ENCRYPTION_SECRET" not in kw["env"]


def test_linux_has_no_installer_to_open(tmp_path):
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.launch(tmp_path / "x", "")
    assert refused.value.check == "launch"


# ---------------------------------------------------------------------------
# Where it is offered
# ---------------------------------------------------------------------------


def _installed(monkeypatch, platform_name="win32", frozen=True, server=False):
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    if server:
        monkeypatch.setenv("SLOWBOOKS_SERVER_MODE", "1")
    else:
        monkeypatch.delenv("SLOWBOOKS_SERVER_MODE", raising=False)
    monkeypatch.setattr(app_update.sys, "platform", platform_name)
    monkeypatch.setattr(app_update.sys, "frozen", frozen, raising=False)


@pytest.mark.parametrize("platform_name", ["win32", "darwin"])
def test_offered_in_the_installed_desktop_app(monkeypatch, platform_name):
    _installed(monkeypatch, platform_name)
    assert system_routes._in_app_update_offered() is True


@pytest.mark.parametrize(
    "kwargs",
    [
        {"platform_name": "linux"},
        {"frozen": False},  # run from the source: the development server
        {"server": True},  # Server Edition
    ],
)
def test_not_offered_elsewhere(monkeypatch, kwargs):
    _installed(monkeypatch, **kwargs)
    assert system_routes._in_app_update_offered() is False


def test_not_offered_without_the_desktop_flag(monkeypatch):
    monkeypatch.delenv("SLOWBOOKS_DESKTOP", raising=False)
    monkeypatch.setattr(app_update.sys, "frozen", True, raising=False)
    assert system_routes._in_app_update_offered() is False


def test_the_setting_is_off_by_default():
    from app.models.settings import DEFAULT_SETTINGS

    assert DEFAULT_SETTINGS["install_updates_in_app"] == "false"


# ---------------------------------------------------------------------------
# The routes
# ---------------------------------------------------------------------------


def _turn_on(client):
    r = client.put("/api/settings", json={"install_updates_in_app": "true"})
    assert r.status_code == 200, r.text


class _Inline:
    """Runs the update thread's target at once, with stand-ins."""

    def __init__(self, monkeypatch, fakes):
        self.fakes = fakes
        monkeypatch.setattr(app_update, "fetch_manifest", fakes.fetch)
        monkeypatch.setattr(app_update, "download", fakes.fetch_file)
        monkeypatch.setattr(app_update, "verify", fakes.check)
        monkeypatch.setattr(app_update, "launch", fakes.open_installer)
        monkeypatch.setattr(system_routes, "_record", fakes.recorded.append)
        monkeypatch.setattr(
            system_routes, "threading", SimpleNamespace(Thread=self.thread)
        )

    def thread(self, target, args, **kw):
        return SimpleNamespace(start=lambda: target(*args))


def test_start_runs_the_update_from_the_manifest(client, monkeypatch):
    _installed(monkeypatch)
    _turn_on(client)
    fakes = _Fakes()
    _Inline(monkeypatch, fakes)
    r = client.post("/api/system/app-update/start")
    assert r.status_code == 200, r.text
    status = client.get("/api/system/app-update/status").json()
    assert status["state"] == "launched"
    assert status["to_version"] == "99.0.0"
    assert status["from_version"] == __version__
    fakes.launched[0].unlink()
    fakes.launched[0].parent.rmdir()


def test_start_takes_no_address_path_or_checksum_from_the_browser(client, monkeypatch):
    _installed(monkeypatch)
    _turn_on(client)
    fakes = _Fakes()
    plans = []
    fetch_file = fakes.fetch_file

    def watching(plan, dest, job):
        plans.append(plan)
        fetch_file(plan, dest, job)

    fakes.fetch_file = watching
    _Inline(monkeypatch, fakes)
    r = client.post(
        "/api/system/app-update/start?url=https://example.invalid/x.exe&sha256=00",
        json={
            "url": "https://example.invalid/x.exe",
            "path": "C:/x.exe",
            "sha256": "0",
        },
    )
    assert r.status_code == 200, r.text
    assert [p.url for p in plans] == [WIN_URL]
    # and the route declares no parameter that could carry one
    for route in app.routes:
        if getattr(route, "path", "").startswith("/api/system/app-update"):
            dep = route.dependant
            assert not dep.query_params and not dep.body_params, route.path
    fakes.launched[0].unlink()
    fakes.launched[0].parent.rmdir()


def test_start_is_refused_with_the_setting_off(client, monkeypatch):
    _installed(monkeypatch)
    r = client.post("/api/system/app-update/start")
    assert r.status_code == 403
    assert "Users and security, Updates" in r.json()["detail"]


@pytest.mark.parametrize(
    "kwargs", [{"platform_name": "linux"}, {"frozen": False}, {"server": True}]
)
def test_start_is_refused_where_it_is_not_offered(client, monkeypatch, kwargs):
    _installed(monkeypatch)
    _turn_on(client)
    _installed(monkeypatch, **kwargs)
    r = client.post("/api/system/app-update/start")
    assert r.status_code == 403


def _signed_in(db_session, role):
    password = secrets.token_urlsafe(16)
    name = f"{role}-{secrets.token_hex(3)}"
    db_session.add(
        User(
            username=name,
            display_name=name,
            password_hash=auth_service.hash_password(password),
            role=role,
            is_active=True,
        )
    )
    db_session.commit()
    c = TestClient(app)
    r = c.post("/api/auth/login", json={"username": name, "password": password})
    assert r.status_code == 200, r.text
    return c


@pytest.mark.parametrize("role", ["bookkeeper", "accountant", "readonly"])
def test_start_is_an_administrators(client, db_session, monkeypatch, role):
    _installed(monkeypatch)
    _turn_on(client)
    other = _signed_in(db_session, role)
    assert other.post("/api/system/app-update/start").status_code == 403
    assert other.get("/api/system/app-update/status").status_code == 403


def test_an_api_token_is_refused_whatever_its_role(client, monkeypatch):
    _installed(monkeypatch)
    _turn_on(client)
    r = client.post(
        "/api/tokens", json={"label": f"t-{secrets.token_hex(3)}", "role": "bookkeeper"}
    )
    assert r.status_code == 201, r.text
    token = TestClient(app)
    token.headers["Authorization"] = f"Bearer {r.json()['token']}"
    assert token.post("/api/system/app-update/start").status_code == 403
    assert token.get("/api/system/app-update/status").status_code == 403
    assert token.post("/api/system/app-update/cancel").status_code == 403


def test_a_token_is_refused_even_where_the_role_check_would_pass(monkeypatch):
    request = SimpleNamespace(
        state=SimpleNamespace(token_principal={"role": "admin", "username": "t"}),
        session={},
    )
    assert system_routes._signed_in_admin(request) is False


def test_one_update_at_a_time(client, monkeypatch):
    _installed(monkeypatch)
    _turn_on(client)
    never = SimpleNamespace(start=lambda: None)
    monkeypatch.setattr(
        system_routes,
        "threading",
        SimpleNamespace(Thread=lambda target, args, **kw: never),
    )
    first = client.post("/api/system/app-update/start")
    assert first.status_code == 200, first.text
    second = client.post("/api/system/app-update/start")
    assert second.status_code == 409
    assert "already under way" in second.json()["detail"]
    # cancel asks the one under way to stop
    client.post("/api/system/app-update/cancel")
    assert app_update.current().cancel.is_set()


def test_an_update_writes_an_audit_row(client, db_session, monkeypatch, TestSession):
    import app.database as database

    monkeypatch.setattr(database, "SessionLocal", TestSession)
    job = app_update.Job(who="admin", from_version="2.33.0")
    job.to_version = "99.0.0"
    job.state = "failed"
    job.check = "signer"
    system_routes._record(job)
    row = (
        db_session.query(AuditLog)
        .filter(AuditLog.table_name == "app_updates")
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert row.action == "INSTALL"
    assert row.username == "admin"
    assert row.new_values == {
        "from_version": "2.33.0",
        "to_version": "99.0.0",
        "result": "refused: " + app_update.CHECKS["signer"],
    }


def test_the_route_records_who_started_it(client, monkeypatch):
    _installed(monkeypatch)
    _turn_on(client)
    fakes = _Fakes(verify_error=app_update.UpdateRefused("signer", "No."))
    _Inline(monkeypatch, fakes)
    assert client.post("/api/system/app-update/start").status_code == 200
    (job,) = fakes.recorded
    assert job.who and job.state == "failed" and job.to_version == "99.0.0"


# ---------------------------------------------------------------------------
# The update check: what the banner is told
# ---------------------------------------------------------------------------


def _manifest_served(monkeypatch, payload):
    async def fake_get(self, url, **kwargs):
        return httpx.Response(200, json=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)


def test_the_banner_offers_update_now_when_everything_says_so(client, monkeypatch):
    _installed(monkeypatch)
    _turn_on(client)
    _manifest_served(monkeypatch, _manifest())
    body = client.get("/api/system/update-check").json()
    assert body["update_available"] is True
    assert body["in_app_update"] is True
    assert "installers" not in body


def test_the_banner_keeps_the_link_with_the_setting_off(client, monkeypatch):
    _installed(monkeypatch)
    _manifest_served(monkeypatch, _manifest())
    assert client.get("/api/system/update-check").json()["in_app_update"] is False


def test_the_banner_keeps_the_link_on_linux(client, monkeypatch):
    _installed(monkeypatch, "linux")
    _turn_on(client)
    _manifest_served(monkeypatch, _manifest())
    body = client.get("/api/system/update-check").json()
    assert body["update_available"] is True and body["in_app_update"] is False


def test_the_banner_keeps_the_link_when_no_installer_is_listed(client, monkeypatch):
    _installed(monkeypatch)
    _turn_on(client)
    _manifest_served(
        monkeypatch,
        {"version": "99.0.0", "download_url": "https://www.slowbookspro.com/#install"},
    )
    assert client.get("/api/system/update-check").json()["in_app_update"] is False


def test_the_banner_keeps_the_link_for_another_role(client, db_session, monkeypatch):
    _installed(monkeypatch)
    _turn_on(client)
    _manifest_served(monkeypatch, _manifest())
    other = _signed_in(db_session, "bookkeeper")
    body = other.get("/api/system/update-check").json()
    assert body["update_available"] is True and body["in_app_update"] is False


def test_the_check_is_still_on_with_the_setting_off(client, monkeypatch):
    """The setting is Update now's; the check itself has no off switch."""
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    client.put("/api/settings", json={"install_updates_in_app": "false"})
    assert client.get("/api/system").json()["update_check_enabled"] is True
    _manifest_served(monkeypatch, _manifest())
    assert client.get("/api/system/update-check").json()["update_available"] is True


# The weakness in the existing check: the manifest's links went into the
# banner's link as they were, so a link of another kind than an https page
# reached the screen. Now only an https page of the product's site or this
# repository does; anything else becomes the known download page.
@pytest.mark.parametrize(
    "link",
    [
        "javascript:alert(1)",
        "data:text/html,x",
        "http://www.slowbookspro.com/",
        "https://example.invalid/download",
        "https://www.slowbookspro.com.example.invalid/",
    ],
)
def test_a_manifest_link_that_is_not_ours_never_reaches_the_banner(
    client, monkeypatch, link
):
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    _manifest_served(
        monkeypatch, {"version": "99.0.0", "download_url": link, "notes_url": link}
    )
    body = client.get("/api/system/update-check").json()
    assert body["update_available"] is True
    assert body["download_url"] == "https://www.slowbookspro.com/#install"
    assert body["notes_url"] == ""


def test_a_version_that_is_not_a_release_number_is_not_offered(client, monkeypatch):
    monkeypatch.setenv("SLOWBOOKS_DESKTOP", "1")
    _manifest_served(
        monkeypatch,
        {"version": "99.0.0<b>", "download_url": "https://www.slowbookspro.com/"},
    )
    assert client.get("/api/system/update-check").json() == {"update_available": False}


# ---------------------------------------------------------------------------
# On a Windows runner: the real trust calls against real files. What CI can
# prove: a validly signed file that is not ours is refused at the signer
# check (so the trust call answers "valid" and the subject is read and
# compared); an unsigned file is refused at the signature check; a version
# resource is read. What it cannot: that our own installer passes, since no
# newer signed release exists while this one is tested (the release gate
# does that, see the feature's notes).
# ---------------------------------------------------------------------------

windows_only = pytest.mark.skipif(
    sys.platform != "win32", reason="the Windows trust API is on Windows only"
)


def _signed_not_ours():
    windir = Path(os.environ.get("SystemRoot", r"C:\Windows"))
    candidates = [
        Path(sys.executable),
        Path(getattr(sys, "_base_executable", sys.executable)),
        windir / "explorer.exe",
        windir / "System32" / "ntoskrnl.exe",
        windir / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe",
        windir / "System32" / "msiexec.exe",
    ]
    for path in candidates:
        if path.is_file() and app_update._windows_trust_status(path) == 0:
            return path
    return None


@windows_only
def test_windows_a_signed_file_that_is_not_ours_is_refused_at_the_signer():
    path = _signed_not_ours()
    assert path is not None, "no file with a valid embedded signature was found"
    subject = app_update._windows_signer_subject(path)
    assert subject.startswith("CN=") and subject != app_update.WINDOWS_SIGNER_SUBJECT
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.verify_windows(path, "99.0.0")
    assert refused.value.check == "signer"


@windows_only
def test_windows_an_unsigned_file_is_refused_at_the_signature(tmp_path):
    path = tmp_path / "SlowBooksPro-Setup-x64.exe"
    path.write_bytes(b"MZ" + b"\0" * 1024)
    with pytest.raises(app_update.UpdateRefused) as refused:
        app_update.verify_windows(path, "99.0.0")
    assert refused.value.check == "signature"
    assert app_update._windows_signer_subject(path) == ""


@windows_only
def test_windows_reads_a_version_resource():
    found = app_update._windows_product_version(Path(sys.executable))
    assert found.startswith(f"{sys.version_info.major}.{sys.version_info.minor}")
