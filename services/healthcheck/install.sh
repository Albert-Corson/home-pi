#!/bin/bash
# Install the Pi health check: /usr/local/sbin/pi-check (run by hand or by Claude after a deploy) and
# pi-check.timer, which notifies the household's devices through reminders (install that first).
# Run on the Pi from this directory: ./install.sh

set -e
cd "$(dirname "$0")"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

if ! id pi-check > /dev/null 2>&1; then
    sudo useradd --system --no-create-home --shell /usr/sbin/nologin pi-check
fi

sudo install -m 755 check.sh /usr/local/sbin/pi-check
sudo install -m 644 pi-check.service pi-check.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable --now pi-check.timer

/usr/local/sbin/pi-check && echo "✓ pi-check installed, every check passes" ||
    echo "✓ pi-check installed; the problems above are real (or a check to fix)"
