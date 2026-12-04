#!/usr/bin/env bash
# ============================================================================
# Publish the update manifest for SlowBooks Pro desktop installs.
#
# Writes latest.json for the given release tag and rsyncs it to the static
# host at dl.slowbookspro.com (starbase1). Desktop installs poll it (via
# /api/system/update-check) and light the footer "Update available" badge;
# the www.slowbookspro.com download page reads it client-side to show the
# current version. Same pattern as EasyAmp's publish-flatpak.sh.
#
# Run AFTER the GitHub release is verified on a real Windows machine —
# publishing is what lights up the badge on existing installs.
#
# Only a release is ever published: a pre-release tag (v2.33.0-rc.1,
# v2.32.0-beta.3) is skipped when the newest tag is looked up and refused when
# it is named, so the update check never offers a release candidate. (The
# candidates of the next version sort ABOVE the stable line's fix releases.)
#
# Usage:
#   scripts/publish-latest.sh [vX.Y.Z]          # default: newest vX.Y.Z tag
#   SSH_HOST=starbase2-lan is the default; SB2 is LAN-only — publish on-LAN
# ============================================================================
set -euo pipefail

RELEASE_TAG='v[0-9]+\.[0-9]+\.[0-9]+'   # matched against the whole tag (grep -x)
TAG="${1:-$(git tag -l 'v*' --sort=-v:refname | grep -Ex -- "$RELEASE_TAG" | head -1 || true)}"
[ -n "$TAG" ] || { echo "ERROR: no vX.Y.Z release tag found and none given" >&2; exit 1; }
if ! printf '%s\n' "$TAG" | grep -Eqx -- "$RELEASE_TAG"; then
    echo "ERROR: $TAG is not a release tag (vX.Y.Z). A release candidate or a beta is never published to the update check." >&2
    exit 1
fi
VER="${TAG#v}"
SSH_HOST="${SSH_HOST:-starbase2-lan}"
WEBROOT="/var/www/dl.slowbookspro.com"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
# The lowest macOS the release's Mac app opens on (its LSMinimumSystemVersion,
# set by the build runner's Homebrew libraries). Installs from 2.26.0 on skip
# an update their Mac can't open; older ones go to the install page, which
# says it.
MACOS_MINIMUM="${MACOS_MINIMUM:-15.0}"

cat > "$TMP/latest.json" <<JSON
{
  "version": "$VER",
  "macos_minimum": "$MACOS_MINIMUM",
  "download_url": "https://www.slowbookspro.com/#install",
  "notes_url": "https://github.com/VonHoltenCodes/SlowBooks-Pro-2026/releases/tag/$TAG"
}
JSON

echo ">> publishing latest.json ($VER) to $SSH_HOST:$WEBROOT ..."
rsync -avz "$TMP/latest.json" "$SSH_HOST:$WEBROOT/"
echo ">> done — live at https://dl.slowbookspro.com/latest.json"
