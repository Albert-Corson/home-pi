#!/bin/bash
# Install the home dashboard on the Raspberry Pi.
# Run on the Pi from this directory: ./install.sh
# The page is then on http://pidash.local (port 80; Pi-hole's admin is on 8084).
#
# Rerun after adding a service to GROUPS in dashboard.py: the polkit rule that
# allows the restarts is generated from that list.

set -e
cd "$(dirname "$0")"
HOST_NAME="pidash.local"
OLD_NAMES="dashboard.local home.local"   # previous names, removed from Pi-hole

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

sudo install -m 644 dashboard.service dashboard-mdns.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable dashboard dashboard-mdns
sudo systemctl restart dashboard dashboard-mdns

# pidash.local: Bonjour (above) for Apple devices, Pi-hole local DNS for the others
dpkg -s avahi-utils > /dev/null 2>&1 || sudo apt-get install -y avahi-utils
if command -v pihole-FTL > /dev/null; then
    PI_IP="$(hostname -I | cut -d' ' -f1)"
    HOSTS="$(sudo python3 - "$PI_IP $HOST_NAME" "$HOST_NAME" $OLD_NAMES <<'PY'
import json, sys, tomllib
entry, names = sys.argv[1], sys.argv[2:]
with open("/etc/pihole/pihole.toml", "rb") as f:
    hosts = tomllib.load(f).get("dns", {}).get("hosts", [])
hosts = [h for h in hosts if h.split()[1:2] not in [[n] for n in names]] + [entry]
print(json.dumps(hosts))
PY
)"
    sudo pihole-FTL --config dns.hosts "$HOSTS" > /dev/null
    echo "✓ Pi-hole: $HOST_NAME -> $PI_IP"
fi

sleep 3
if systemctl is-active --quiet dashboard; then
    echo "✓ dashboard running: http://$HOST_NAME"
else
    echo "✗ dashboard failed to start: journalctl -u dashboard -n 50"
    exit 1
fi
