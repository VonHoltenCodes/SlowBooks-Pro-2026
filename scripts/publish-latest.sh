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
# Update now (#765): latest.json also names each platform's installer and its
# SHA-256 (windows_installer_url / _sha256, macos_installer_url / _sha256),
# which the desktop app downloads and checks when an administrator turned on
# "Install updates from inside the app". The script downloads the release's
# own assets with `gh` and computes each SHA-256 from the downloaded file,
# and checks it against the release's SHA256SUMS.<platform> file. It refuses
# to publish when the Windows installer or its checksum file is missing, or a
# checksum disagrees. A release with no macOS asset is published without the
# macOS fields (the Mac then shows the download link, as before).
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

REPO="VonHoltenCodes/SlowBooks-Pro-2026"
WIN_ASSET="SlowBooksPro-Setup-x64.exe"
MAC_ASSET="SlowBooksPro-macos-arm64.dmg"

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/assets"

command -v gh >/dev/null || { echo "ERROR: gh (GitHub CLI) is needed to read the release's assets" >&2; exit 1; }
ASSETS="$(gh release view "$TAG" --repo "$REPO" --json assets --jq '.assets[].name')" \
    || { echo "ERROR: could not read release $TAG on $REPO" >&2; exit 1; }
has_asset() { printf '%s\n' "$ASSETS" | grep -Fqx -- "$1"; }

# The SHA-256 of a release asset: computed from the downloaded file, and
# checked against the release's own checksum file.
asset_sha256() {
    local name="$1" sums="$2"
    has_asset "$name" || { echo "ERROR: release $TAG has no $name" >&2; return 1; }
    has_asset "$sums" || { echo "ERROR: release $TAG has no $sums" >&2; return 1; }
    gh release download "$TAG" --repo "$REPO" --dir "$TMP/assets" --clobber \
        --pattern "$name" --pattern "$sums" >&2 \
        || { echo "ERROR: could not download $name from release $TAG" >&2; return 1; }
    [ -s "$TMP/assets/$name" ] || { echo "ERROR: $name from release $TAG is missing or empty" >&2; return 1; }
    local got listed
    got="$(sha256sum "$TMP/assets/$name" | cut -d' ' -f1)"
    listed="$(awk -v n="$name" '$2 == n || $2 == "*" n { print tolower($1) }' "$TMP/assets/$sums" | head -1)"
    [ -n "$listed" ] || { echo "ERROR: $sums does not list $name" >&2; return 1; }
    [ "$got" = "$listed" ] || { echo "ERROR: $name's SHA-256 ($got) is not the one $sums lists ($listed)" >&2; return 1; }
    printf '%s' "$got"
}

WIN_SHA="$(asset_sha256 "$WIN_ASSET" SHA256SUMS.windows)" || exit 1
WIN_URL="https://github.com/$REPO/releases/download/$TAG/$WIN_ASSET"
MAC_FIELDS=""
if has_asset "$MAC_ASSET"; then
    MAC_SHA="$(asset_sha256 "$MAC_ASSET" SHA256SUMS.macos)" || exit 1
    MAC_FIELDS="$(printf ',\n  "macos_installer_url": "%s",\n  "macos_installer_sha256": "%s"' \
        "https://github.com/$REPO/releases/download/$TAG/$MAC_ASSET" "$MAC_SHA")"
else
    echo ">> release $TAG has no $MAC_ASSET: latest.json names no macOS installer"
fi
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
  "notes_url": "https://github.com/$REPO/releases/tag/$TAG",
  "windows_installer_url": "$WIN_URL",
  "windows_installer_sha256": "$WIN_SHA"$MAC_FIELDS
}
JSON

echo ">> publishing latest.json ($VER) to $SSH_HOST:$WEBROOT ..."
rsync -avz "$TMP/latest.json" "$SSH_HOST:$WEBROOT/"
echo ">> done — live at https://dl.slowbookspro.com/latest.json"
