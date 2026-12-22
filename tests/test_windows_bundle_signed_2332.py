"""Every program file in the Windows bundle is signed (2.33.2).

Only SlowBooksPro.exe and the installer were signed. More than half of the
DLLs and .pyd files inside the app carried no signature, and Windows Smart
App Control checks each one as it loads: once it was enforcing on a user's
PC, the app could not start ("An Application Control policy has blocked this
file"). The build now signs every program file that has no signature, checks
that none is left without one, starts the signed bundle, and only then makes
the portable archive and the installer from it.
"""

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
WINDOWS_YML = ROOT / ".github" / "workflows" / "windows.yml"


def _steps():
    doc = yaml.safe_load(WINDOWS_YML.read_text(encoding="utf-8"))
    (job,) = [j for j in doc["jobs"].values() if "steps" in j][:1]
    return job["steps"]


def _named(steps, name):
    (step,) = [s for s in steps if s.get("name") == name]
    return step


def _at(steps, name):
    return [s.get("name") for s in steps].index(name)


def test_the_bundle_is_signed_checked_and_started_before_it_is_packaged():
    steps = _steps()
    order = [
        "Build the bundle (PyInstaller)",
        "Smoke test the frozen bundle",
        "Azure login (OIDC for Trusted Signing)",
        "List the bundle's unsigned program files",
        "Sign the bundle's program files (Trusted Signing)",
        "Verify every program file in the bundle is signed",
        "Smoke test the signed bundle",
        "Package the portable .zip",
        "Build the installer (Inno Setup)",
        "Sign installer SlowBooksPro-Setup-x64.exe (Trusted Signing)",
        "Publish checksums (SHA256SUMS.windows)",
    ]
    places = [_at(steps, name) for name in order]
    assert places == sorted(places), list(zip(order, places))


def test_every_kind_of_program_file_is_listed_and_only_the_unsigned_are_signed():
    step = _named(_steps(), "List the bundle's unsigned program files")
    assert step["id"] == "unsigned"
    run = step["run"]
    # the whole bundle, not its top folder: most of them are under _internal
    assert "-Recurse" in run
    assert "'.exe', '.dll', '.pyd'" in run
    # a file its own publisher signed (Python's, Microsoft's) keeps that
    assert "Status -eq 'NotSigned'" in run
    assert "SlowBooksPro.exe is not on the list to sign" in run
    assert "\"files=$($unsigned.FullName -join ',')\"" in run
    sign = _named(_steps(), "Sign the bundle's program files (Trusted Signing)")
    assert sign["uses"].startswith("azure/trusted-signing-action@")
    assert sign["with"]["files"] == "${{ steps.unsigned.outputs.files }}"
    assert "files-folder" not in sign["with"]
    assert sign["with"]["trusted-signing-account-name"] == "easyamp-signing"
    assert sign["with"]["certificate-profile-name"] == "easyamp-public-trust"
    # a signature outlives its three-day certificate only with a timestamp
    assert sign["with"]["timestamp-rfc3161"].startswith("http://timestamp.")


def test_a_bundle_with_an_unsigned_file_stops_the_build():
    run = _named(_steps(), "Verify every program file in the bundle is signed")["run"]
    assert "-Recurse" in run and "'.exe', '.dll', '.pyd'" in run
    assert "$_.Status -in 'NotSigned', 'HashMismatch' -or -not $_.Signer" in run
    assert "carry no good signature" in run and "exit 1" in run
    # what was signed here is timestamped, and the exe is this publisher's
    assert "-not $_.Stamped" in run
    assert "SlowBooksPro.exe is not signed by this publisher" in run


def test_the_signed_bundle_is_the_one_that_has_to_start():
    run = _named(_steps(), "Smoke test the signed bundle")["run"]
    assert "--smoke-test" in run
    assert "slowbooks-smoke-signed" in run  # its own folder, not the first run's
    assert "$p.ExitCode -ne 0" in run
    assert '"smoke: PASS"' in run


def test_the_installer_is_still_signed_by_the_folder_it_is_alone_in():
    sign = _named(
        _steps(), "Sign installer SlowBooksPro-Setup-x64.exe (Trusted Signing)"
    )
    assert sign["with"]["files-folder"] == "${{ github.workspace }}"
    assert sign["with"]["files-folder-filter"] == "exe"
