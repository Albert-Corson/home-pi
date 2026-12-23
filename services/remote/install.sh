#!/bin/bash
# Install the phones' access to home.local from outside: a WireGuard tunnel (wg-quick@wg0) limited to the Pi's web
# pages (wg0.nft), and the home-remote command that adds and removes phones. Run on the Pi from this directory:
# ./install.sh. Safe to rerun: keys and phones are kept (a rerun cuts the tunnel for a second, nothing else).
# On a rebuild, restore /etc/wireguard and /etc/home-remote.conf first (docs/pi-rebuild.md): a new key means every
# phone has to scan a new code. Then README.md: B-box port, endpoint, phones.

set -e
cd "$(dirname "$0")"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

# WireGuard itself is in the kernel. Debian's nftables.service stays disabled: only wg0's own table is loaded
if ! dpkg -s wireguard-tools nftables qrencode > /dev/null 2>&1; then
    sudo apt-get update -q
    sudo apt-get install -y --no-install-recommends wireguard-tools nftables qrencode
fi

sudo install -d -m 700 /etc/wireguard
sudo install -m 600 wg0.conf wg0.nft /etc/wireguard/
sudo sh -c 'umask 077; cd /etc/wireguard
    [ -s wg0.key ] || wg genkey > wg0.key
    [ -s peers.conf ] || echo "# Phones, written by home-remote" > peers.conf'
sudo install -m 755 remote.sh /usr/local/sbin/home-remote
sudo nft -c -f /etc/wireguard/wg0.nft
sudo systemctl enable wg-quick@wg0
sudo systemctl restart wg-quick@wg0

# The tunnel must not exist without its firewall
if sudo wg show wg0 listen-port > /dev/null && sudo nft list table inet home_remote | grep -q 'iifname != "wg0" accept'; then
    echo "✓ Tunnel up on UDP $(sudo wg show wg0 listen-port), limited to the Pi's web pages. Phones:"
    sudo home-remote list
else
    sudo systemctl stop wg-quick@wg0
    echo "✗ Tunnel or its firewall missing (stopped): journalctl -u wg-quick@wg0 -n 50"
    exit 1
fi
