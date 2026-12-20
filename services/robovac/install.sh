#!/bin/bash
# Install the Roborock vacuum web control on the Raspberry Pi.
# Run on the Pi from this directory: ./install.sh
# The page is then on https://home.local/vacuum/ (port 8082 behind nginx, see services/home).
# First visit asks for the Roborock account e-mail and the code it receives.

set -e
cd "$(dirname "$0")"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

if ! id robovac > /dev/null 2>&1; then
    sudo useradd --system --no-create-home --shell /usr/sbin/nologin robovac
fi

sudo install -d /opt/robovac
sudo install -m 644 robovac.py index.html /opt/robovac/
if [ ! -x /opt/robovac/venv/bin/python ]; then
    sudo python3 -m venv /opt/robovac/venv
fi
# Retries: pip downloads are flaky over the Pi Zero's Wi-Fi
sudo /opt/robovac/venv/bin/pip install --retries 10 -q -r requirements.txt
echo "✓ Files and Python dependencies installed"

sudo install -m 644 robovac.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable robovac
sudo systemctl restart robovac

sleep 4
if systemctl is-active --quiet robovac; then
    echo "✓ robovac running: https://home.local/vacuum/"
else
    echo "✗ robovac failed to start: journalctl -u robovac -n 50"
    exit 1
fi
