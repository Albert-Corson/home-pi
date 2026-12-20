#!/bin/bash
# Install the Bluetooth receiver page, served at https://home.local/bluetooth/ by the
# home.local proxy (port 8081 on the Pi). Shows the connection, audio delay,
# reception and dropouts; manages paired devices, pairing and the target source;
# resets the Bluetooth chip. Run after services/bluetooth/setup.sh.
#
# Usage: ./services/bluetooth/status/install.sh

set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== Bluetooth status page ==="

sudo install -d /opt/btstatus
sudo install -m 644 "$SCRIPT_DIR/btstatus.py" "$SCRIPT_DIR/index.html" /opt/btstatus/
sudo install -m 755 "$SCRIPT_DIR/../watchdog.sh" /usr/local/sbin/dispotify-bt-watchdog
sudo install -m 644 "$SCRIPT_DIR/btstatus.service" "$SCRIPT_DIR/dispotify-bt-reset.service" \
    /etc/systemd/system/
echo "✓ Files installed"

sudo systemctl daemon-reload
sudo systemctl enable btstatus.service
sudo systemctl restart btstatus.service
echo "✓ Running on port 8081 (https://home.local/bluetooth/)"
