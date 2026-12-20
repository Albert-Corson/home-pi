#!/bin/bash
# Install the WiZ light service on the Raspberry Pi.
# Run on the Pi from this directory: ./install.sh
# The web app listens on port 8080 and is published as https://home.local/light/ by the
# home page's reverse proxy.

set -e
cd "$(dirname "$0")"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

if ! id wizlight > /dev/null 2>&1; then
    sudo useradd --system --no-create-home --shell /usr/sbin/nologin --groups bluetooth wizlight
fi

sudo install -d /opt/wizlight/static
sudo install -m 755 wizlight.py /opt/wizlight/
sudo install -m 644 static/index.html /opt/wizlight/static/

if [ ! -f /etc/wizlight.json ]; then
    sudo install -m 644 wizlight.example.json /etc/wizlight.json
    echo "Created /etc/wizlight.json (bulb MAC, location, port)"
fi

sudo install -m 644 wizlight.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable wizlight
sudo systemctl restart wizlight

sleep 3
if systemctl is-active --quiet wizlight; then
    echo "✓ wizlight running: https://home.local/light/ (port $(python3 -c 'import json;print(json.load(open("/etc/wizlight.json")).get("port", 8080))'))"
else
    echo "✗ wizlight failed to start: journalctl -u wizlight -n 50"
    exit 1
fi
