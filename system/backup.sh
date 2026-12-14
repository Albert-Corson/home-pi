#!/bin/bash
# Back up everything the code can't recreate (secrets, pairings, Pi-hole state) into
# secrets/ in this repo, so a wiped Pi can be rebuilt exactly (docs/pi-rebuild.md).
# Run from the Mac, at any time (read-only on the Pi), then commit secrets/:
#   ./system/backup.sh
#
# secrets/ holds the Wi-Fi PSK, Discord token, Roborock session, Bluetooth link keys,
# SSH host keys and Pi-hole's password hash IN CLEAR: this repo must never be pushed
# anywhere public.

set -e
cd "$(dirname "$0")/.."
DEST=secrets
PI="${PI:-pihole.local}"

rm -rf "$DEST/files" && mkdir -p "$DEST/files" && chmod 700 "$DEST"

# Files and state, under their absolute path (paths that don't exist are skipped)
ssh "$PI" 'sudo tar czf - --ignore-failed-read -C / \
    etc/NetworkManager/system-connections \
    etc/ssh/ssh_host_ed25519_key etc/ssh/ssh_host_ed25519_key.pub \
    etc/ssh/ssh_host_ecdsa_key etc/ssh/ssh_host_ecdsa_key.pub \
    etc/ssh/ssh_host_rsa_key etc/ssh/ssh_host_rsa_key.pub \
    var/lib/bluetooth var/lib/bluealsa \
    etc/wizlight.json var/lib/wizlight \
    var/lib/robovac \
    home/acorson/dispotify.instance/.env \
    home/acorson/dispotify.instance/services/dispotify/.env \
    2>/dev/null' | tar xzf - -C "$DEST/files"
echo "✓ $DEST/files"

# Pi-hole: settings, lists, admin password hash (teleporter zip)
NAME="$(ssh "$PI" 'cd /tmp && sudo pihole-FTL --teleporter 2>/dev/null | tail -1')"
ssh "$PI" "sudo cat '/tmp/$NAME' && sudo rm -f '/tmp/$NAME'" > "$DEST/pihole-teleporter.zip"
echo "✓ $DEST/pihole-teleporter.zip"

date '+%Y-%m-%d %H:%M %Z' > "$DEST/BACKUP_DATE"
find "$DEST" -type f | sort
