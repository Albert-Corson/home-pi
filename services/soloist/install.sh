#!/bin/bash
# Install Spotify Soloist (trial, alongside Raspotify) on the Raspberry Pi.
# Run on the Pi from this directory: ./install.sh
# Also updates it: Soloist builds expire 90 days after their build date, and Spotify forbids redistributing
# them, so the archive is downloaded from Spotify each time and never kept in this repo.
# The API key is set once by the user: see README.md.

set -e
cd "$(dirname "$0")"
URL="https://soloist-builds.spotifycdn.com/soloist_release_arm64.tar.gz"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

# PulseAudio: Soloist only plays through PipeWire or PulseAudio. Only the server is used, as its own
# instance (soloist-pulse.service); the per-login user units are masked so nothing else starts one.
# (dpkg -s alone isn't enough: a package removed earlier, state "rc", still answers it)
if [ "$(dpkg-query -W -f='${Status}' pulseaudio 2>/dev/null)" != "install ok installed" ]; then
    sudo apt-get update -q && sudo apt-get install -y --no-install-recommends pulseaudio
fi
sudo systemctl --global mask pulseaudio.service pulseaudio.socket > /dev/null 2>&1 || true

id soloist > /dev/null 2>&1 || sudo useradd --system --home-dir /var/lib/soloist --no-create-home \
    --shell /usr/sbin/nologin --groups audio soloist

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
curl -sS --fail --location -o "$tmp/soloist.tar.gz" "$URL"
tar -xzf "$tmp/soloist.tar.gz" -C "$tmp" soloist
sudo install -m 755 "$tmp/soloist" /usr/local/bin/soloist
echo "✓ $(/usr/local/bin/soloist --version)"

sudo install -d /opt/soloist
sudo install -m 644 pulse.pa /opt/soloist/
sudo install -m 644 soloist-pulse.service soloist.service /etc/systemd/system/
sudo install -d -o soloist -g soloist -m 700 /var/lib/soloist
sudo systemctl daemon-reload
sudo systemctl enable soloist-pulse soloist > /dev/null 2>&1

if sudo test -n "$(sudo ls /var/lib/soloist 2>/dev/null | grep -i key)"; then
    sudo systemctl restart soloist-pulse soloist
    sleep 3
    systemctl is-active --quiet soloist && echo "✓ Soloist running: pick \"Soloist (test)\" in Spotify" \
        || { echo "✗ soloist failed: journalctl -u soloist -n 50"; exit 1; }
else
    sudo systemctl restart soloist-pulse
    echo "• No API key yet: see README.md (soloist setup-api-key), then: sudo systemctl start soloist"
fi
