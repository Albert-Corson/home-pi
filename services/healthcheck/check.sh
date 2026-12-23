#!/bin/bash
# Pi health check: prints one line per problem and exits 1 if there is any, else prints "OK" and exits 0.
# Run on the Pi. Installed as /usr/local/sbin/pi-check (see install.sh); from the Mac:
#   ssh pihole.local /usr/local/sbin/pi-check
# --notify (used by pi-check.timer): also sends a Web Push notification through reminders' /api/notify when
# the set of problems that persisted over two runs in a row changes, and one when everything is back.
#
# What "healthy" means is the list below: add a service's units and page here when you add the service.

UNITS="pihole-FTL bluetooth bluealsa bluealsa-aplay dispotify-bt-chime btstatus wizlight robovac nginx home-mdns
       avahi-daemon wg-quick@wg0 reminders soloist soloist-pulse soloist-history dashboard dispotify NetworkManager
       dispotify-bt-watchdog.timer home-tls-renew.timer soloist-update.timer pi-check.timer"
PAGES="/ /light/ /spotify/ /bluetooth/ /vacuum/ /reminders/ /system/ /setup/ /pihole/"
OFF_DIR=/var/lib/dashboard/off              # units switched off from the dashboard: not a problem
CA=/opt/home/setup/home-pi-ca.crt
CERT=/etc/nginx/home-tls/home.crt

problems=()
add() { problems+=("$*"); }

# Units: one systemctl call for all (the Zero is slow to start processes)
read -r -a units <<< "$(echo $UNITS)"
mapfile -t states < <(systemctl is-active "${units[@]}" 2> /dev/null)
for i in "${!units[@]}"; do
    u=${units[$i]}; [[ $u == *.* ]] || u=$u.service
    [ -e "$OFF_DIR/$u" ] && continue
    [ "${states[$i]}" = active ] || add "$u is ${states[$i]:-unknown}"
done
while read -r u _; do
    [ -n "$u" ] && [ ! -e "$OFF_DIR/$u" ] && add "$u failed"
done < <(systemctl list-units --state=failed --no-legend --plain 2> /dev/null)

# Pages through nginx, over http and https (checks the certificate against our CA)
for p in $PAGES; do
    code=$(curl -s -L -m 10 -o /dev/null -w '%{http_code}' -H 'Host: home.local' "http://127.0.0.1$p")
    [ "$code" = 200 ] || add "http://home.local$p answers $code"
    code=$(curl -s -L -m 10 -o /dev/null -w '%{http_code}' --cacert "$CA" \
        --resolve home.local:443:127.0.0.1 "https://home.local$p")
    [ "$code" = 200 ] || add "https://home.local$p answers $code"
done
openssl x509 -in "$CERT" -noout -checkend $((30 * 86400)) > /dev/null 2>&1 ||
    add "home.local certificate expires within 30 days (home-tls-renew.timer should have renewed it)"

# DNS through Pi-hole (also tells whether the Pi has internet)
[ -n "$(dig +short +time=3 +tries=2 @127.0.0.1 example.com A 2> /dev/null)" ] ||
    add "Pi-hole does not resolve example.com"

# Remote access: the phones hold the house's public IPv4 (services/remote). No answer: skipped, the check above
# already covers a dead internet connection
home_ip=$(sed -n 's/^ENDPOINT=\(.*\):.*/\1/p' /etc/home-remote.conf 2> /dev/null)
if [ -n "$home_ip" ]; then
    now_ip=$(dig -4 +short +time=3 +tries=2 ch txt whoami.cloudflare @1.1.1.1 2> /dev/null | tr -d '"')
    [[ ! $now_ip =~ ^[0-9]+(\.[0-9]+){3}$ ]] || [ "$now_ip" = "$home_ip" ] ||
        add "The house's public IP is now $now_ip: put it in the WireGuard app (was $home_ip)"
fi

# Resources
avail=$(awk '/^MemAvailable/ {print int($2 / 1024)}' /proc/meminfo)
[ "$avail" -ge 40 ] || add "only $avail MB of RAM available"
disk=$(df --output=pcent / | tail -1 | tr -dc 0-9)
[ "$disk" -lt 90 ] || add "root filesystem $disk% full"
temp=$(($(cat /sys/class/thermal/thermal_zone0/temp) / 1000))
[ "$temp" -lt 75 ] || add "CPU at $temp °C"
# Current state bits of get_throttled (0x1 under-voltage, 0x2 capped, 0x4 throttled, 0x8 temperature limit)
thr=$(vcgencmd get_throttled 2> /dev/null | cut -d= -f2)
[ -z "$thr" ] || [ $((thr & 0xF)) -eq 0 ] || add "power or temperature limit now (get_throttled=$thr)"

if [ ${#problems[@]} -eq 0 ]; then echo OK; else printf '%s\n' "${problems[@]}"; fi

if [ "$1" = --notify ]; then
    state=${STATE_DIRECTORY:-/var/lib/pi-check}
    now=$(printf '%s\n' "${problems[@]}" | sort -u | sed '/^$/d')
    prev=$(cat "$state/last" 2> /dev/null)
    sent=$(cat "$state/sent" 2> /dev/null)
    # Only problems seen on two runs in a row (5 min apart): a deploy's restart doesn't notify
    confirmed=$(comm -12 <(echo "$now") <(echo "$prev") | sed '/^$/d')
    echo "$now" > "$state/last"
    if [ "$confirmed" != "$sent" ]; then
        if [ -n "$confirmed" ]; then
            title="Home Pi: $(echo "$confirmed" | wc -l) problem(s)"; body=$(echo "$confirmed" | head -5)
        else
            title="Home Pi: all good again"; body="Every check passes."
        fi
        if python3 -c 'import json, sys; print(json.dumps({"title": sys.argv[1], "body": sys.argv[2], "url": "/system/"}))' \
            "$title" "$body" | curl -fsS -m 10 -o /dev/null -X POST -H 'Content-Type: application/json' \
            --data-binary @- http://127.0.0.1:8087/api/notify; then
            echo "$confirmed" > "$state/sent"
        else
            echo "notification failed (reminders down?): will retry next run" >&2
        fi
    fi
fi

[ ${#problems[@]} -eq 0 ]
