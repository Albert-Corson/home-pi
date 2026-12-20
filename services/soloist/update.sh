#!/bin/bash
# Weekly (soloist-update.timer, as root): fetch Spotify's current Soloist build and swap it in if it changed.
# Builds expire 90 days after their build date and Spotify forbids redistributing them, hence the download.
# Restarts soloist only when the build changed (music stops for a few seconds, at night).
set -euo pipefail
URL="https://soloist-builds.spotifycdn.com/soloist_release_arm64.tar.gz"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
curl -sS --fail --location --retry 3 -o "$tmp/soloist.tar.gz" "$URL"
tar -xzf "$tmp/soloist.tar.gz" -C "$tmp" soloist
new="$("$tmp/soloist" --version)"
old="$(/usr/local/bin/soloist --version 2>/dev/null || true)"
if [ "$new" = "$old" ]; then
    echo "Up to date: $old"
    exit 0
fi
install -m 755 "$tmp/soloist" /usr/local/bin/soloist
systemctl try-restart soloist.service
echo "Updated: ${old:-none} -> $new"
