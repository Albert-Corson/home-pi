#!/bin/bash
# Manage the phones allowed into home.local from outside (WireGuard, services/remote/README.md).
# Installed as /usr/local/sbin/home-remote. On the Pi, as root:
#   home-remote endpoint IP:PORT   the house's public address and the port the B-box forwards
#   home-remote add NAME           new phone: shows its QR code, once (the phone's private key is not kept)
#   home-remote remove NAME        lost or replaced phone: cut off at once
#   home-remote list               phones, tunnel address, last connection
set -euo pipefail

DIR=/etc/wireguard
CONF=/etc/home-remote.conf      # world-readable: pi-check compares its IP with the house's current one
PEERS=$DIR/peers.conf
IFACE=wg0
NET=10.66.66
PI_IP=192.168.1.200             # what the phones open: https://192.168.1.200, the same address as at home

die() { echo "✗ $*" >&2; exit 1; }
[ "$EUID" -eq 0 ] || die "Run as root: sudo home-remote $*"
umask 077

# "name public-key address" for each phone (blocks written by add, below)
peers() {
    awk '/^# peer: / {name = $3} /^PublicKey = / {key = $3} /^AllowedIPs = / {sub("/32", "", $3); print name, key, $3}' "$PEERS"
}
check_name() {
    [[ "${1:-}" =~ ^[a-z0-9-]+$ ]] || die "Give the phone a name: a-z, 0-9 and - only (albert-iphone)"
}

case "${1:-}" in
endpoint)
    [[ "${2:-}" =~ ^[0-9]+(\.[0-9]+){3}:[0-9]+$ ]] || die "Usage: home-remote endpoint 203.0.113.7:51820"
    echo "ENDPOINT=$2" > "$CONF"
    chmod 644 "$CONF"
    echo "✓ Endpoint: $2. Phones added before keep the old one: change it in their WireGuard app."
    ;;
add)
    name="${2:-}"; check_name "$name"
    [ -s "$CONF" ] || die "First: home-remote endpoint IP:PORT"
    endpoint="$(sed -n 's/^ENDPOINT=//p' "$CONF")"
    list="$(peers)"
    if grep -q "^$name " <<< "$list"; then die "$name already exists: home-remote remove $name first"; fi
    ip=""
    for n in $(seq 2 254); do
        if ! grep -q " $NET\.$n\$" <<< "$list"; then ip="$NET.$n"; break; fi
    done
    [ -n "$ip" ] || die "No address left"
    key="$(wg genkey)"
    pub="$(wg pubkey <<< "$key")"
    wg set "$IFACE" peer "$pub" allowed-ips "$ip/32"
    printf '# peer: %s\n[Peer]\nPublicKey = %s\nAllowedIPs = %s/32\n\n' "$name" "$pub" "$ip" >> "$PEERS"
    # Only the Pi goes through the tunnel; the rest of the phone's traffic is untouched
    qrencode -t ansiutf8 <<QR
[Interface]
PrivateKey = $key
Address = $ip/32

[Peer]
PublicKey = $(wg show "$IFACE" public-key)
AllowedIPs = $PI_IP/32
Endpoint = $endpoint
QR
    echo "✓ $name ($ip). In the WireGuard app: + > Create from QR code. This code is not shown again."
    ;;
remove)
    name="${2:-}"; check_name "$name"
    pub="$(peers | awk -v n="$name" '$1 == n {print $2}')"
    [ -n "$pub" ] || die "No phone named $name (home-remote list)"
    tmp="$(mktemp "$DIR/peers.XXXXXX")"
    awk -v n="$name" '/^# peer: / {skip = ($3 == n)} !skip' "$PEERS" > "$tmp"
    mv "$tmp" "$PEERS"
    wg set "$IFACE" peer "$pub" remove
    echo "✓ $name removed"
    ;;
list)
    [ -s "$CONF" ] && cat "$CONF"
    handshakes="$(wg show "$IFACE" latest-handshakes)"
    peers | while read -r name pub ip; do
        t="$(awk -v k="$pub" '$1 == k {print $2}' <<< "$handshakes")"
        if [ "${t:-0}" -gt 0 ]; then seen="last connection $(date -d "@$t" '+%Y-%m-%d %H:%M')"; else seen="not seen since the tunnel started"; fi
        echo "$name  $ip  $seen"
    done
    ;;
*)
    sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'
    exit 1
    ;;
esac
