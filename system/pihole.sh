#!/bin/bash
# Apply this Pi's Pi-hole settings to a fresh Pi-hole v6 install.
# Run on the Pi as the regular user, after the Pi-hole installer (see docs/pi-rebuild.md):
#   ./system/pihole.sh
#
# Covers every setting changed from Pi-hole's defaults, the blocklists and the regex rule.
# Not covered: the admin password (`sudo pihole setpassword`) and the home.local record
# (services/home/install.sh adds it to dns.hosts).
# A teleporter backup (system/backup.sh) restores all of this at once instead.

set -e

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

set_cfg() { sudo pihole-FTL --config "$1" "$2" > /dev/null && echo "✓ $1 = $2"; }

# DNS: listen on Wi-Fi only, Cloudflare upstream
set_cfg dns.interface wlan0
set_cfg dns.upstreams '["1.1.1.1", "1.0.0.1", "2606:4700:4700::1111", "2606:4700:4700::1001"]'

# DHCP: off since 2026-12-09, the B-box serves the house (range kept for reference)
set_cfg dhcp.active false
set_cfg dhcp.start 192.168.1.1
set_cfg dhcp.end 192.168.1.200
set_cfg dhcp.router 192.168.1.254

# Admin only through nginx at https://home.local/pihole/ (ports 80 and 443 are nginx's): loopback port 8084,
# links prefixed with /pihole. services/home/install.sh sets the same two values.
set_cfg webserver.port '127.0.0.1:8084o,[::1]:8084o'
set_cfg webserver.paths.prefix /pihole
set_cfg webserver.interface.theme default-darker

# Query history: 7 days instead of 91 (the long-term database had grown to 74 MB on the SD card)
set_cfg database.maxDBdays 7

# Router admin name; keep the entries the installers added
HOSTS="$(sudo python3 - <<'PY'
import json, tomllib
with open("/etc/pihole/pihole.toml", "rb") as f:
    hosts = tomllib.load(f).get("dns", {}).get("hosts", [])
hosts = [h for h in hosts if h.split()[1:] != ["mabbox.bytel.fr"]]
print(json.dumps(["192.168.1.254 mabbox.bytel.fr"] + hosts))
PY
)"
set_cfg dns.hosts "$HOSTS"

# Blocklists (StevenBlack + HaGeZi Pro) and a regex deny rule for Hulu ads
DB=/etc/pihole/gravity.db
for url in \
    https://raw.githubusercontent.com/StevenBlack/hosts/master/hosts \
    https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/domains/pro.txt \
    https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/hosts/pro.txt \
    https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/hosts/pro-compressed.txt \
    https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/adblock/pro.txt \
    https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/dnsmasq/pro.txt \
    https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/pro.txt \
    https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/wildcard/pro-onlydomains.txt \
    https://cdn.jsdelivr.net/gh/hagezi/dns-blocklists@latest/rpz/pro.txt
do
    sudo pihole-FTL sqlite3 "$DB" "INSERT OR IGNORE INTO adlist (address, enabled) VALUES ('$url', 1);"
done
# type 3 = regex deny
sudo pihole-FTL sqlite3 "$DB" \
    "INSERT OR IGNORE INTO domainlist (type, domain, enabled) VALUES (3, 'diproton-ads-[^\.]*\.hulu\.com\.akadns\.net', 1);"
echo "✓ Blocklists and regex rule"

sudo pihole -g
echo "✓ Gravity updated. Set the admin password with: sudo pihole setpassword"
