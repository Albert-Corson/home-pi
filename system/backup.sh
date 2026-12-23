#!/bin/bash
# Back up everything the code can't recreate (secrets, pairings, Pi-hole state) into
# secrets.tar.age at the repo root, encrypted to the public key in system/age-recipient.txt,
# so a wiped Pi can be rebuilt exactly (docs/pi-rebuild.md). Needs `age` (brew install age).
# Run from the Mac, at any time (read-only on the Pi), then commit secrets.tar.age:
#   ./system/backup.sh
# Decrypting needs the user's private key (~/.config/home-pi/age-key.txt, copy in their
# password manager):  age -d -i ~/.config/home-pi/age-key.txt secrets.tar.age | tar x
# gives secrets/files/<absolute path> and secrets/pihole-teleporter.zip.

set -e
cd "$(dirname "$0")/.."
PI="${PI:-pihole.local}"
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
mkdir -p "$TMP/secrets/files"

# Files and state, under their absolute path (paths that don't exist are skipped)
ssh "$PI" 'sudo tar czf - --ignore-failed-read -C / \
    etc/NetworkManager/system-connections \
    etc/ssh/ssh_host_ed25519_key etc/ssh/ssh_host_ed25519_key.pub \
    etc/ssh/ssh_host_ecdsa_key etc/ssh/ssh_host_ecdsa_key.pub \
    etc/ssh/ssh_host_rsa_key etc/ssh/ssh_host_rsa_key.pub \
    var/lib/bluetooth var/lib/bluealsa \
    etc/wizlight.json var/lib/wizlight \
    var/lib/robovac \
    var/lib/soloist/credentials var/lib/soloist/settings var/lib/soloist/.device_id \
    etc/home-ca etc/nginx/home-tls \
    var/lib/reminders \
    etc/wireguard etc/home-remote.conf \
    home/acorson/home-pi/services/dispotify/.env \
    2>/dev/null' | tar xzf - -C "$TMP/secrets/files"

# Pi-hole: settings, lists, admin password hash (teleporter zip)
NAME="$(ssh "$PI" 'cd /tmp && sudo pihole-FTL --teleporter 2>/dev/null | tail -1')"
ssh "$PI" "sudo cat '/tmp/$NAME' && sudo rm -f '/tmp/$NAME'" > "$TMP/secrets/pihole-teleporter.zip"

date '+%Y-%m-%d %H:%M %Z' > "$TMP/secrets/BACKUP_DATE"
tar cf - -C "$TMP" secrets | age -R system/age-recipient.txt -o secrets.tar.age
echo "✓ secrets.tar.age ($(find "$TMP/secrets" -type f | wc -l | tr -d " ") files, $(cat "$TMP/secrets/BACKUP_DATE"))"
