#!/bin/bash
# Install the WiZ light service on the Raspberry Pi.
# Run on the Pi from this directory: ./install.sh
# The web app is then on http://<pi>:8080 (port 80 is the home dashboard's).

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
    echo "Created /etc/wizlight.json (bulb MAC, location, port, projector address)"
fi

sudo install -m 644 wizlight.service wizlight-mdns.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable wizlight wizlight-mdns
sudo systemctl restart wizlight wizlight-mdns

# light.local: Bonjour (above) for Apple devices, Pi-hole local DNS for the others
dpkg -s avahi-utils > /dev/null 2>&1 || sudo apt-get install -y avahi-utils
sudo systemctl restart wizlight-mdns
if command -v pihole-FTL > /dev/null; then
    PI_IP="$(hostname -I | cut -d' ' -f1)"
    HOSTS="$(sudo python3 - "$PI_IP light.local" <<'EOF'
import json, sys, tomllib
entry = sys.argv[1]
with open("/etc/pihole/pihole.toml", "rb") as f:
    hosts = tomllib.load(f).get("dns", {}).get("hosts", [])
hosts = [h for h in hosts if h.split()[1:] != ["light.local"]] + [entry]
print(json.dumps(hosts))
EOF
)"
    sudo pihole-FTL --config dns.hosts "$HOSTS" > /dev/null
    echo "✓ Pi-hole: light.local -> $PI_IP"
fi

sleep 3
if systemctl is-active --quiet wizlight; then
    echo "✓ wizlight running: http://light.local:$(python3 -c 'import json;print(json.load(open("/etc/wizlight.json")).get("port", 8080))')"
else
    echo "✗ wizlight failed to start: journalctl -u wizlight -n 50"
    exit 1
fi
