#!/bin/bash
# Install the home dashboard on the Raspberry Pi.
# Run on the Pi from this directory: ./install.sh
# It listens on port 8083; nginx (services/home) serves it as https://home.local/system/.
#
# Rerun after adding a service to GROUPS in dashboard.py: the polkit rule that
# allows the restarts is generated from that list.

set -e
cd "$(dirname "$0")"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

if ! id dashboard > /dev/null 2>&1; then
    sudo useradd --system --no-create-home --shell /usr/sbin/nologin \
        --groups systemd-journal,video dashboard
fi

sudo install -d /opt/dashboard
sudo install -m 644 dashboard.py index.html /opt/dashboard/

# polkit: let the dashboard user restart the listed units, nothing else
python3 dashboard.py --polkit-rules | sudo tee /etc/polkit-1/rules.d/50-dashboard.rules > /dev/null
sudo chmod 644 /etc/polkit-1/rules.d/50-dashboard.rules
echo "✓ Files and polkit rule installed"

sudo install -m 644 dashboard.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable dashboard
sudo systemctl restart dashboard

sleep 3
if systemctl is-active --quiet dashboard; then
    echo "✓ dashboard running on port 8083 (https://home.local/system/ once services/home is installed)"
else
    echo "✗ dashboard failed to start: journalctl -u dashboard -n 50"
    exit 1
fi
