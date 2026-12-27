"""Where the signing secrets can be read. Plain files, so it runs on every
platform (tests/test_macos_release.py is skipped off a Mac's tooling)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_only_jobs_in_the_release_environment_read_signing_secrets():
    """The Developer ID certificate, its password and the notary password
    are secrets of the `release` environment, so a job reads them only
    under that environment's protection rules. Every job in a workflow that
    names one of them, or signs in to Azure for Windows signing, is bound
    to that environment, and no other workflow names them at all."""
    import re

    import yaml

    names = re.compile(
        r"secrets\.(MACOS_CERT_P12|MACOS_CERT_PASSWORD|APPLE_APP_PASSWORD"
        r"|APPLE_ID|APPLE_TEAM_ID|AZURE_CLIENT_ID)\b"
    )
    workflows = ROOT / ".github/workflows"
    readers = []
    for path in sorted(workflows.glob("*.yml")):
        for job, body in yaml.safe_load(path.read_text(encoding="utf-8"))[
            "jobs"
        ].items():
            if names.search(yaml.safe_dump(body)):
                readers.append((path.name, job))
                assert body.get("environment") == "release", (path.name, job)
    assert readers == [("macos.yml", "sign"), ("windows.yml", "build")]
