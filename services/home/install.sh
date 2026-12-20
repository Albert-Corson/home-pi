#!/bin/bash
# Install http://home.local, the single entry point to the Pi's web apps: nginx on port 80
# (paths → apps, shared look at /_shared/), the home.local mDNS name and Pi-hole record, and
# Pi-hole's admin behind /pihole/. Also removes the per-app names used before (light.local, …).
# Run on the Pi from this directory, after the dashboard's installer (it frees port 80): ./install.sh

set -e
cd "$(dirname "$0")"
HOST_NAME="home.local"
# Names and mDNS units from before home.local (2026-12-19): removed if still there
OLD_NAMES="pidash.local light.local bluetooth.local vacuum.local dashboard.local"
OLD_UNITS="dashboard-mdns robovac-mdns wizlight-mdns btstatus-mdns"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

# Port 80 must be free or nginx's: the Debian package starts nginx as soon as it's installed
holder="$(sudo ss -Hltnp 'sport = :80' | grep -o 'users:(("[^"]*' | head -1 | cut -d'"' -f2)"
if [ -n "$holder" ] && [ "$holder" != nginx ]; then
    echo "✗ Port 80 is used by $holder. Free it first (dashboard: rerun services/dashboard/install.sh;"
    echo "  Pi-hole: system/pihole.sh or this script's webserver.port below)."
    exit 1
fi

# Debian trixie's nginx (1.26). Not pinned to a Debian revision: security updates replace it in the
# archive, so a pinned revision would stop installing. Same for avahi-utils, like the other installers.
# apt-get update first: stale package lists point at security revisions the mirror no longer has (404)
dpkg -s nginx > /dev/null 2>&1 || { sudo apt-get update -q && sudo apt-get install -y nginx; }
dpkg -s avahi-utils > /dev/null 2>&1 || sudo apt-get install -y avahi-utils

sudo install -d /opt/home/shared
sudo install -m 644 shared/home.css shared/nav.js shared/swipe.js shared/manifest.webmanifest shared/icon.svg shared/icon-180.png shared/icon-512.png /opt/home/shared/
sudo install -d /opt/home/www
sudo install -m 644 www/index.html /opt/home/www/
sudo install -m 644 nginx-home.conf /etc/nginx/sites-available/home
sudo ln -sf ../sites-available/home /etc/nginx/sites-enabled/home
sudo rm -f /etc/nginx/sites-enabled/default
sudo install -d /etc/systemd/system/nginx.service.d
sudo install -m 644 nginx-limits.conf /etc/systemd/system/nginx.service.d/home.conf
sudo install -m 644 home-mdns.service /etc/systemd/system/
# One worker is plenty for a home page and saves ~12 MB (Debian's default "auto" = one per core)
sudo sed -i 's/^worker_processes .*/worker_processes 1;/' /etc/nginx/nginx.conf
sudo systemctl daemon-reload
sudo nginx -t -q
sudo systemctl enable nginx home-mdns
sudo systemctl restart nginx home-mdns
echo "✓ nginx and home-mdns installed"

for unit in $OLD_UNITS; do
    if [ -e "/etc/systemd/system/$unit.service" ]; then
        sudo systemctl disable --now "$unit" 2> /dev/null || true
        sudo rm -f "/etc/systemd/system/$unit.service"
        echo "✓ Removed $unit"
    fi
done
sudo systemctl daemon-reload

if command -v pihole-FTL > /dev/null; then
    sudo cp -n /etc/pihole/pihole.toml "/var/tmp/pihole.toml.bak-$(date +%Y%m%d)-home"
    # Admin at http://home.local/pihole/: Pi-hole prefixes its links, nginx strips the prefix.
    # Loopback only: without the prefix its pages would be broken anyway (and no more :443).
    sudo pihole-FTL --config webserver.paths.prefix /pihole > /dev/null
    sudo pihole-FTL --config webserver.port '127.0.0.1:8084o,[::1]:8084o' > /dev/null
    echo "✓ Pi-hole admin behind /pihole/"

    # home.local for devices that ask Pi-hole (Apple devices use mDNS, above); old names out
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

sleep 2
if curl -fsS -o /dev/null http://127.0.0.1/ && curl -fsS -o /dev/null http://127.0.0.1/_shared/nav.js; then
    echo "✓ http://$HOST_NAME is up"
else
    echo "✗ http://127.0.0.1/ doesn't answer: journalctl -u nginx -n 50, and is the dashboard running?"
    exit 1
fi
