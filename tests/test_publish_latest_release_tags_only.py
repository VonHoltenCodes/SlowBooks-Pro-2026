"""``scripts/publish-latest.sh`` publishes a release, never a pre-release.

The release candidates of the next version (``v2.33.0-rc.1``) sort above the
stable line's fix releases (``v2.32.1``), so "the newest tag" would have put a
release candidate in ``latest.json`` and offered it to every installed copy.
The script is run here against a throwaway repository, with a stand-in for
``rsync`` that keeps the file it was asked to send.
"""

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


def _run(tmp_path, *args, tags=TAGS):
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
