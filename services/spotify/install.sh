#!/bin/bash
# Install the Spotify playback controls on the Raspberry Pi.
# Run on the Pi from this directory: ./install.sh
# Listens on 127.0.0.1:8085 only; published as http://home.local/spotify/ by services/home's nginx.

set -e
cd "$(dirname "$0")"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

id spotify > /dev/null 2>&1 || sudo useradd --system --no-create-home --shell /usr/sbin/nologin spotify

sudo install -d /opt/spotify
sudo install -m 755 spotify.py /opt/spotify/
sudo install -m 644 index.html /opt/spotify/
sudo install -m 644 spotify.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable spotify
sudo systemctl restart spotify

sleep 2
if curl -fsS -o /dev/null http://127.0.0.1:8085/api/state; then
    echo "✓ spotify running: http://home.local/spotify/ (port 8085)"
else
    echo "✗ spotify failed to start: journalctl -u spotify -n 50"
    exit 1
fi
