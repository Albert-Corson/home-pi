# Rebuilding the Pi from scratch

How to wipe the SD card and get back the Pi exactly as it runs today (state of **2026-12-09**).
Secrets, pairings and Pi-hole's state are backed up **in this repo**, in [`secrets/`](../secrets/), by
[`system/backup.sh`](../system/backup.sh) (date in `secrets/BACKUP_DATE`). If they are missing or stale, the
steps still work; the "no backup" notes say what has to be redone by hand.

## 0. Before wiping

1. **Back up** (from the Mac, Pi online): `./system/backup.sh`, then commit `secrets/`.
2. **The repo's `origin` is a clone on the Pi** (`ssh://pihole.local/home/acorson/dispotify`): wiping the Pi
   deletes it. Make sure the Mac's working copy has every commit (`git log origin/master..` is empty and the
   working tree is committed), or push to another remote first.
3. Note what the backup can't hold: the Pi user's password (your choice), Pi-hole's admin password
   (its hash is in the teleporter backup).

## 1. Flash the OS

Raspberry Pi Imager → **Raspberry Pi OS Lite (64-bit)**, Debian 13 trixie (the running image is
"Raspberry Pi reference 2025-12-04"; a newer trixie Lite image is fine). OS customisation:

| Setting | Value |
|---|---|
| Hostname | `pihole` |
| User | `acorson` (sudo without password is the image default) |
| Wi-Fi | SSID `Lakaz mama feat. WiFi`, its password, country **FR** |
| Locale | Time zone `Europe/Paris`, keyboard `gb` |
| SSH | Enabled, public key = the Mac's `~/.ssh/id_ed25519.pub` (password login is also on today) |

Hardware: USB DAC ("AB13X USB Audio") on the single USB port, power on PWR. The Pi takes a minute or two
on first boot (cloud-init applies the settings above).

## 2. Network and base system

From the Mac: `ssh-keygen -R pihole.local` (unless you restore the host keys below), then `ssh pihole.local`.

```bash
# Static IP (Pi-hole needs it). NetworkManager stores it in /etc/netplan/90-NM-<uuid>.yaml.
CON="$(nmcli -t -f NAME,TYPE con show | awk -F: '$2 ~ /wireless/ {print $1; exit}')"
sudo nmcli con modify "$CON" ipv4.method manual ipv4.addresses 192.168.1.200/24 \
    ipv4.gateway 192.168.1.254 ipv4.dns "127.0.0.1 1.1.1.1"
sudo nmcli con up "$CON"      # SSH drops if the IP changed: reconnect to pihole.local
sudo apt-get update && sudo apt-get full-upgrade -y && sudo apt-get install -y git rsync
```

Copy the backup to the Pi, from the Mac at the repo root:

```bash
tar czf - -C secrets/files etc var home | ssh pihole.local 'cat > pi-files.tgz'
scp secrets/pihole-teleporter.zip pihole.local:
```

Then on the Pi:

```bash
# SSH host keys: the Mac's known_hosts stays valid
sudo tar xzf ~/pi-files.tgz -C / etc/ssh && sudo systemctl restart ssh
```

The backed-up `secrets/files/etc/netplan/*.yaml` is the reference for the Wi-Fi settings; [`system/wifi.yaml.example`](../system/wifi.yaml.example)
is the same thing as a template.

## 3. Put the code on the Pi

On the Pi, recreate the repo that the Mac pushes to, and the deploy checkout everything is installed from:

```bash
git init -q --bare ~/dispotify
```

From the Mac (repo root): `git push origin <branch>` (the branch holding the current state, then `master`).
Back on the Pi:

```bash
git clone -q ~/dispotify ~/dispotify.instance && cd ~/dispotify.instance && git checkout <branch>
```

All installers below run from `~/dispotify.instance`, as `acorson` (they call `sudo` themselves).

## 4. Install, in this order

Order matters: the Bluetooth setup defines `projector_dmix`, which `/etc/asound.conf` and Raspotify use;
Pi-hole must exist before the web apps register their names; the dashboard goes last.

```bash
cd ~/dispotify.instance
./services/bluetooth/setup.sh Audio        # BlueZ/BlueALSA sink, projector_dmix, watchdog, chime, Wi-Fi powersave off
./system/install.sh                        # snd-aloop, /etc/asound.conf, Raspotify + its conf
curl -sSL https://install.pi-hole.net | bash   # interactive: interface wlan0, upstream Cloudflare, keep the static IP
```

**Pi-hole settings** — with the backup: `sudo pihole-FTL --teleporter ~/pihole-teleporter.zip`
(settings, lists, DHCP, admin password), then `sudo pihole -g`. Without it: `./system/pihole.sh` then
`sudo pihole setpassword`. Either way, check `sudo pihole-FTL --config webserver.port` says `8084…`.

```bash
./services/bluetooth/status/install.sh     # http://bluetooth.local:8081
./services/dispotify/install.sh            # venv + packages; then .env (below) and the unit
./services/wizlight/install.sh             # http://light.local:8080
./services/robovac/install.sh              # http://vacuum.local:8082 (Pillow builds slowly on the Zero)
./services/dashboard/install.sh            # http://home.local
```

Dispotify unit (after its `.env` exists):

```bash
sudo install -m 644 services/dispotify/dispotify.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now dispotify
```

## 5. Restore state and secrets

With `~/pi-files.tgz` on the Pi (tar paths have no leading `/`):

```bash
sudo systemctl stop bluetooth wizlight robovac dispotify
# Bluetooth pairings (projector, Edifier speaker) and BlueALSA volumes. Same Pi = same adapter address.
sudo tar xzf ~/pi-files.tgz -C / var/lib/bluetooth var/lib/bluealsa
# wizlight: config and the phone list used for presence
sudo tar xzf ~/pi-files.tgz -C / etc/wizlight.json var/lib/wizlight
sudo chown -R --reference=/var/lib/wizlight /var/lib/wizlight
# robovac: Roborock session and device key
sudo tar xzf ~/pi-files.tgz -C / var/lib/robovac
sudo chown -R robovac:robovac /var/lib/robovac && sudo chmod 600 /var/lib/robovac/auth.json
# Discord token (the backup may hold it under either path)
sudo tar xzf ~/pi-files.tgz -C /tmp home/acorson/dispotify.instance
find /tmp/home -name .env -exec install -m 600 -o acorson -g acorson {} ~/dispotify.instance/services/dispotify/.env \;
sudo rm -rf /tmp/home ~/pi-files.tgz ~/pihole-teleporter.zip
sudo systemctl start bluetooth wizlight robovac dispotify
sudo systemctl restart bluealsa bluealsa-aplay
```

Without a backup:
- **Bluetooth**: `./services/bluetooth/pair.sh`, then pick "Dispotify" on the projector; same for the Edifier speaker.
- **wizlight**: add the phone again on http://light.local:8080 (presence list).
- **robovac**: log in once on http://vacuum.local:8082 (Roborock e-mail + code).
- **Discord**: token from the Discord developer portal (`services/dispotify/setup_discord_bot.md`) into
  `services/dispotify/.env` (template `.env.example`).

## 6. Check

```bash
systemctl --failed                          # nothing
systemctl is-active pihole-FTL raspotify dispotify bluetooth bluealsa bluealsa-aplay \
    btstatus wizlight robovac dashboard dispotify-bt-watchdog.timer
sudo pihole-FTL --config dns.hosts          # mabbox.bytel.fr + bluetooth/vacuum/home/light.local
dig +short @127.0.0.1 example.com           # Pi-hole answers
bluetoothctl devices Paired                 # XGIMI MoGo 2 Pro, EDIFIER R1280DBs
free -m                                     # ~280 MB used of 416 with everything running
```

Then from the Mac: http://home.local shows every service green; play something on the "Raspotify" Spotify
Connect device (speakers), `!join` in Discord, connect the projector.

## What differs from the pre-wipe Pi

Nothing functional. Cosmetic differences: the bot runs from the repo's current layout
(`~/dispotify.instance/services/dispotify/`) instead of the old flat one, and the `~/wizlight`, `~/robovac-src`,
`~/dashboard` and `~/bt-setup` copies no longer exist (installers run from `~/dispotify.instance`).
Python packages are pinned to the versions that ran on 2026-12-09 (`requirements.txt` of each service).
