#!/bin/bash
# Install the Roborock vacuum web control on the Raspberry Pi.
# Run on the Pi from this directory: ./install.sh
# The page is then on http://vacuum.local:8082 (port 80 is the home dashboard's).
# First visit asks for the Roborock account e-mail and the code it receives.

set -e
cd "$(dirname "$0")"
HOST_NAME="vacuum.local"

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

sudo install -m 644 robovac.service robovac-mdns.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable robovac robovac-mdns
sudo systemctl restart robovac robovac-mdns

# vacuum.local: Bonjour (above) for Apple devices, Pi-hole local DNS for the others
dpkg -s avahi-utils > /dev/null 2>&1 || sudo apt-get install -y avahi-utils
if command -v pihole-FTL > /dev/null; then
    PI_IP="$(hostname -I | cut -d' ' -f1)"
    HOSTS="$(sudo python3 - "$PI_IP $HOST_NAME" "$HOST_NAME" <<'EOF'
import json, sys, tomllib
entry, name = sys.argv[1], sys.argv[2]
with open("/etc/pihole/pihole.toml", "rb") as f:
    hosts = tomllib.load(f).get("dns", {}).get("hosts", [])
hosts = [h for h in hosts if h.split()[1:] != [name]] + [entry]
print(json.dumps(hosts))
EOF
)"
    sudo pihole-FTL --config dns.hosts "$HOSTS" > /dev/null
    echo "✓ Pi-hole: $HOST_NAME -> $PI_IP"
fi

sleep 4
if systemctl is-active --quiet robovac; then
    echo "✓ robovac running: http://$HOST_NAME:8082"
else
    echo "✗ robovac failed to start: journalctl -u robovac -n 50"
    exit 1
fi
