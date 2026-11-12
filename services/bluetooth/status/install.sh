#!/bin/bash
# Install the Bluetooth receiver status page: http://bluetooth.local:8081
# Shows the projector connection, audio delay, reception and dropouts, with a
# button to reset the Bluetooth chip. Run after services/bluetooth/setup.sh.
#
# Usage: ./services/bluetooth/status/install.sh [hostname]   (default: bluetooth.local)

set -e

HOST_NAME="${1:-bluetooth.local}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
IP="$(hostname -I | cut -d' ' -f1)"

echo "=== Bluetooth status page ==="

sudo install -d /opt/btstatus
sudo install -m 644 "$SCRIPT_DIR/btstatus.py" "$SCRIPT_DIR/index.html" /opt/btstatus/
sudo install -m 755 "$SCRIPT_DIR/../watchdog.sh" /usr/local/sbin/dispotify-bt-watchdog
sed "s/bluetooth\.local/$HOST_NAME/g" "$SCRIPT_DIR/btstatus.service" \
    | sudo tee /etc/systemd/system/btstatus.service > /dev/null
sed "s/bluetooth\.local/$HOST_NAME/g" "$SCRIPT_DIR/btstatus-mdns.service" \
    | sudo tee /etc/systemd/system/btstatus-mdns.service > /dev/null
sudo install -m 644 "$SCRIPT_DIR/dispotify-bt-reset.service" /etc/systemd/system/
echo "✓ Files installed"

# Pi-hole local DNS record, for devices that use Pi-hole as their DNS server
if command -v pihole-FTL > /dev/null; then
    # dns.hosts prints as "[ 1.2.3.4 a.lan, 5.6.7.8 b.lan ]"
    new="$(sudo pihole-FTL --config dns.hosts | python3 -c 'import sys, json
items = [h.strip() for h in sys.stdin.read().strip().strip("[]").split(",") if h.strip()]
if any(h.split()[1:] == [sys.argv[2]] for h in items):
    sys.exit(0)
print(json.dumps(items + [sys.argv[1] + " " + sys.argv[2]]))' "$IP" "$HOST_NAME")"
    if [ -n "$new" ]; then
        sudo pihole-FTL --config dns.hosts "$new" > /dev/null
        echo "✓ Pi-hole: $HOST_NAME → $IP"
    else
        echo "✓ $HOST_NAME already in Pi-hole"
    fi
fi

sudo systemctl daemon-reload
sudo systemctl enable btstatus.service btstatus-mdns.service
sudo systemctl restart btstatus.service btstatus-mdns.service
echo "✓ Running: http://$HOST_NAME:8081"
