"""``scripts/publish-latest.sh`` publishes a release, never a pre-release.

The release candidates of the next version (``v2.33.0-rc.1``) sort above the
stable line's fix releases (``v2.32.1``), so "the newest tag" would have put a
release candidate in ``latest.json`` and offered it to every installed copy.
The script is run here against a throwaway repository, with a stand-in for
``rsync`` that keeps the file it was asked to send.
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "publish-latest.sh"

if sys.platform == "win32" or not shutil.which("bash") or not shutil.which("git"):
    pytest.skip(
        "the publish script is bash and is run from a Linux box",
        allow_module_level=True,
    )

TAGS = ["v2.32.0-beta.3", "v2.32.0", "v2.32.1", "v2.33.0-rc.1", "v2.33.0-rc.2"]


WIN = "SlowBooksPro-Setup-x64.exe"
MAC = "SlowBooksPro-macos-arm64.dmg"

# A stand-in for `gh`: `release view` lists the files in $ASSETS_DIR as the
# release's assets, `release download` copies the named ones.
FAKE_GH = r"""#!/usr/bin/env bash
if [ "$1 $2" = "release view" ]; then
    ls -1 "$ASSETS_DIR"
    exit 0
fi
if [ "$1 $2" = "release download" ]; then
    dir=""; pats=()
    shift 3
    while [ $# -gt 0 ]; do
        case "$1" in
            --dir) dir="$2"; shift 2 ;;
            --pattern) pats+=("$2"); shift 2 ;;
            *) shift ;;
        esac
    done
    for p in "${pats[@]}"; do cp "$ASSETS_DIR/$p" "$dir/" || exit 1; done
    exit 0
fi
exit 2
"""


def _assets(tmp_path, *, mac=True, win=True, bad_sum=False):
    """A release's assets: the installers (made-up bytes) and their
    checksum files, as the build workflows write them."""
    d = tmp_path / "assets"
    d.mkdir(exist_ok=True)
    sums = {}
    for name, data, sums_name, wanted in (
        (WIN, b"windows installer bytes", "SHA256SUMS.windows", win),
        (MAC, b"mac disk image bytes", "SHA256SUMS.macos", mac),
    ):
        if not wanted:
            continue
        (d / name).write_bytes(data)
        digest = hashlib.sha256(data).hexdigest()
        if bad_sum:
            digest = "0" * 64
        sums[name] = hashlib.sha256(data).hexdigest()
        (d / sums_name).write_text(f"{digest}  {name}\n")
    return d, sums


def _run(tmp_path, *args, tags=TAGS, assets=None):
    repo = tmp_path / "repo"
    repo.mkdir()
    sent = tmp_path / "sent"
    sent.mkdir()
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    rsync = fake_bin / "rsync"
    # rsync -avz <file> <host:path>: keep the file, send nothing anywhere
    rsync.write_text('#!/usr/bin/env bash\ncp "$2" "$SENT_DIR/latest.json"\n')
    rsync.chmod(0o755)
    gh = fake_bin / "gh"
    gh.write_text(FAKE_GH)
    gh.chmod(0o755)
    if assets is None:
        assets, _ = _assets(tmp_path)

    def git(*cmd):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *cmd],
            cwd=repo,
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    for tag in tags:
        git("commit", "-q", "--allow-empty", "-m", tag)
        git("tag", tag)
    env = dict(os.environ, PATH=f"{fake_bin}{os.pathsep}{os.environ['PATH']}")
    env["SENT_DIR"] = str(sent)
    env["ASSETS_DIR"] = str(assets)
    done = subprocess.run(
        ["bash", str(SCRIPT), *args], cwd=repo, env=env, capture_output=True, text=True
    )
    published = sent / "latest.json"
    return done, json.loads(published.read_text()) if published.exists() else None


def test_the_newest_tag_published_is_the_newest_release(tmp_path):
    done, published = _run(tmp_path)
    assert done.returncode == 0, done.stderr
    assert published["version"] == "2.32.1"
    assert published["notes_url"].endswith("/releases/tag/v2.32.1")


def test_a_named_release_tag_is_published(tmp_path):
    done, published = _run(tmp_path, "v2.32.0")
    assert done.returncode == 0, done.stderr
    assert published["version"] == "2.32.0"


@pytest.mark.parametrize("tag", ["v2.33.0-rc.1", "v2.32.0-beta.3", "2.32.1", "v2.32"])
def test_a_tag_that_is_not_a_release_is_refused_and_nothing_is_sent(tmp_path, tag):
    done, published = _run(tmp_path, tag)
    assert done.returncode != 0
    assert "not a release tag" in done.stderr
    assert published is None


def test_only_pre_release_tags_is_an_error_not_a_publish(tmp_path):
    done, published = _run(tmp_path, tags=["v2.33.0-rc.1"])
    assert done.returncode != 0
    assert published is None


# ---------------------------------------------------------------------------
# Update now (#765): each platform's installer address and SHA-256
# ---------------------------------------------------------------------------


def test_the_installers_and_their_sha256_are_published(tmp_path):
    assets, sums = _assets(tmp_path)
    done, published = _run(tmp_path, "v2.32.1", assets=assets)
    assert done.returncode == 0, done.stderr
    base = "https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/download"
    assert published["windows_installer_url"] == f"{base}/v2.32.1/{WIN}"
    assert published["windows_installer_sha256"] == sums[WIN]
    assert published["macos_installer_url"] == f"{base}/v2.32.1/{MAC}"
    assert published["macos_installer_sha256"] == sums[MAC]
    # the link the banner has always shown stays as it was
    assert published["download_url"] == "https://www.slowbookspro.com/#install"


def test_a_release_with_no_macos_asset_is_published_without_its_fields(tmp_path):
    assets, sums = _assets(tmp_path, mac=False)
    done, published = _run(tmp_path, "v2.32.1", assets=assets)
    assert done.returncode == 0, done.stderr
    assert published["windows_installer_sha256"] == sums[WIN]
    assert "macos_installer_url" not in published
    assert "macos_installer_sha256" not in published


def test_a_release_with_no_windows_installer_is_not_published(tmp_path):
    assets, _ = _assets(tmp_path, win=False)
    done, published = _run(tmp_path, "v2.32.1", assets=assets)
    assert done.returncode != 0
    assert f"has no {WIN}" in done.stderr
    assert published is None


def test_a_missing_checksum_file_is_not_published(tmp_path):
    assets, _ = _assets(tmp_path)
    (assets / "SHA256SUMS.windows").unlink()
    done, published = _run(tmp_path, "v2.32.1", assets=assets)
    assert done.returncode != 0
    assert published is None


def test_a_checksum_file_that_disagrees_is_not_published(tmp_path):
    assets, _ = _assets(tmp_path, bad_sum=True)
    done, published = _run(tmp_path, "v2.32.1", assets=assets)
    assert done.returncode != 0
    assert "is not the one" in done.stderr
    assert published is None
