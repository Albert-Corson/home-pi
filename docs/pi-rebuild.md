# Rebuilding the Pi from scratch

How to wipe the SD card and get back the Pi exactly as it runs today (state of **2026-12-20**).
Secrets, pairings and Pi-hole's state are backed up **in this repo**, encrypted, in `secrets.tar.age`, by
[`system/backup.sh`](../system/backup.sh) (date in `secrets/BACKUP_DATE` once decrypted). If they are missing or stale, the
steps still work; the "no backup" notes say what has to be redone by hand.

## 0. Before wiping

1. **Back up** (from the Mac, Pi online): `./system/backup.sh`, then commit and push `secrets.tar.age`.
2. The code is on GitHub (`origin`); nothing else is needed from the Pi.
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
sudo apt-get update && sudo apt-get full-upgrade -y && sudo apt-get install -y git
```

Decrypt the backup and copy it to the Pi, from the Mac at the repo root (needs the user's private key and
`brew install age`):

```bash
age -d -i ~/.config/home-pi/age-key.txt secrets.tar.age | tar xf -      # → secrets/ (git-ignored)
tar czf - -C secrets/files etc var home | ssh pihole.local 'cat > pi-files.tgz'
scp secrets/pihole-teleporter.zip pihole.local: && rm -rf secrets
```

Then on the Pi:

```bash
# SSH host keys: the Mac's known_hosts stays valid
sudo tar xzf ~/pi-files.tgz -C / etc/ssh && sudo systemctl restart ssh
# Wi-Fi with the static IP (Pi-hole needs it), as a NetworkManager keyfile: no netplan files
sudo tar xzf ~/pi-files.tgz -C / etc/NetworkManager/system-connections
sudo rm -f /etc/netplan/*.yaml
sudo nmcli con reload && sudo nmcli con up "Lakaz mama feat. WiFi"   # SSH drops if the IP changed: reconnect
```

Without the backup: fill in [`system/wifi.nmconnection.example`](../system/wifi.nmconnection.example) and install it the
same way.

## 3. Put the code on the Pi

On the Pi, recreate the repo that the Mac pushes to, and the deploy checkout everything is installed from:

```bash
git init -q --bare ~/home-pi.git
```

From the Mac (repo root): `git push pi master` (`master` is what runs on the Pi).
Back on the Pi:

```bash
git clone -q ~/home-pi.git ~/home-pi
```

All installers below run from `~/home-pi`, as `acorson` (they call `sudo` themselves). On a new Mac clone, enable
the repo's git hooks once: `git config core.hooksPath .githooks`.

## 4. Install, in this order

Order matters: the Bluetooth setup defines `projector_dmix`, which `/etc/asound.conf` and Soloist's PulseAudio use;
Pi-hole must have left port 80 before nginx is installed; the dashboard, then `services/home` (HTTPS), then
`services/reminders` (Web Push needs HTTPS) go last. **Restore the CA before `services/home`**: otherwise its installer
makes a new one, and every iPhone and Mac has to trust it again (setup page) and re-enable notifications.

```bash
cd ~/home-pi
./services/bluetooth/setup.sh Audio        # BlueZ/BlueALSA sink, projector_dmix, watchdog, chime, Wi-Fi powersave off
./system/install.sh                        # snd-aloop, /etc/asound.conf
./system/slim.sh                           # masks ModemManager, udisks2, … and turns cloud-init off (after first boot)
curl -sSL https://install.pi-hole.net | bash   # interactive: interface wlan0, upstream Cloudflare, keep the static IP
```

**Pi-hole settings** — with the backup: `sudo pihole-FTL --teleporter ~/pihole-teleporter.zip`
(settings, lists, admin password), then `sudo pihole -g`. Without it: `./system/pihole.sh` then
`sudo pihole setpassword`. Either way, check `sudo pihole-FTL --config webserver.port` says `…8084…` (not 80).

```bash
./services/bluetooth/status/install.sh     # https://home.local/bluetooth/ (port 8081)
./services/dispotify/install.sh            # venv + packages; then .env (below) and the unit
./services/wizlight/install.sh             # port 8080
./services/robovac/install.sh              # port 8082 (Pillow builds slowly on the Zero)
./services/soloist/install.sh              # Spotify Connect "Raspotify" (Soloist + private PulseAudio); API key: its README
./services/dashboard/install.sh            # port 8083
# With a backup from 2026-12-20 or later: the CA and home.local's certificate first (the installer reuses them)
sudo tar xzf ~/pi-files.tgz -C / etc/home-ca etc/nginx/home-tls
./services/home/install.sh                 # nginx: https://home.local (+ /light/ /bluetooth/ /vacuum/ /pihole/ …), http://home.local/setup/
# Remote access: the tunnel's key and the phones first, else every phone has to scan a new code
sudo tar xzf ~/pi-files.tgz -C / etc/wireguard etc/home-remote.conf
./services/remote/install.sh               # WireGuard on UDP 51820; the B-box must forward its port here (services/remote/README.md)
./services/reminders/install.sh            # port 8087, https://home.local/reminders/
./services/healthcheck/install.sh          # pi-check + its 5-min timer (notifies through reminders)
```

Dispotify unit (after its `.env` exists):

```bash
sudo install -m 644 services/dispotify/dispotify.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now dispotify
```

The bot was off on the old Pi (turned off from `home.local/system/`, not backed up): turn it off there again if still unused.

## 5. Restore state and secrets

With `~/pi-files.tgz` on the Pi (tar paths have no leading `/`):

```bash
sudo systemctl stop bluetooth wizlight robovac soloist dispotify reminders
# Bluetooth pairings (source devices, Edifier speaker) and BlueALSA volumes. Same Pi = same adapter address.
# The target source (/var/lib/btstatus/target) is not backed up: pick it again on the Bluetooth page.
sudo tar xzf ~/pi-files.tgz -C / var/lib/bluetooth var/lib/bluealsa
# wizlight: config and the phone list used for presence
sudo tar xzf ~/pi-files.tgz -C / etc/wizlight.json var/lib/wizlight
sudo chown -R --reference=/var/lib/wizlight /var/lib/wizlight
# robovac: Roborock session and device key
sudo tar xzf ~/pi-files.tgz -C / var/lib/robovac
sudo chown -R robovac:robovac /var/lib/robovac && sudo chmod 600 /var/lib/robovac/auth.json
# reminders: the VAPID key the devices' subscriptions are tied to, the reminders and the device list
sudo tar xzf ~/pi-files.tgz -C / var/lib/reminders && sudo chown -R reminders:reminders /var/lib/reminders
# Soloist: API key and Spotify session
sudo tar xzf ~/pi-files.tgz -C / var/lib/soloist && sudo chown -R soloist:soloist /var/lib/soloist
# Discord token (the backup may hold it under either path)
sudo tar xzf ~/pi-files.tgz -C /tmp home/acorson
find /tmp/home -name .env -exec install -m 600 -o acorson -g acorson {} ~/home-pi/services/dispotify/.env \;
sudo rm -rf /tmp/home ~/pi-files.tgz ~/pihole-teleporter.zip
sudo systemctl start bluetooth wizlight robovac soloist dispotify reminders
sudo systemctl restart bluealsa bluealsa-aplay
```

Without a backup:
- **Bluetooth**: on https://home.local/bluetooth/, "Open pairing", pick "Dispotify" on the source device
  (TV…) and "Set as target"; same window for the Edifier speaker (or `./services/bluetooth/pair.sh`).
- **wizlight**: add the phone again on https://home.local/light/ (presence list).
- **robovac**: log in once on https://home.local/vacuum/ (Roborock e-mail + code).
- **Soloist**: its API key (`services/soloist/README.md`), then pick "Raspotify" once in the Spotify app.
- **HTTPS / reminders**: a new CA was made: on each iPhone and Mac, remove the old "Home Pi" profile
  (Settings → General → VPN & Device Management) or certificate (Keychain Access), go through
  http://home.local/setup/ again, then enable notifications again on the Reminders page.
- **Remote access**: B-box port, `home-remote endpoint`, then a new code per phone (`services/remote/README.md`).
- **Discord**: token from the Discord developer portal (`services/dispotify/setup_discord_bot.md`) into
  `services/dispotify/.env` (template `.env.example`).

## 6. Check

```bash
/usr/local/sbin/pi-check                    # OK: units, every home.local page (http + https), DNS, RAM, disk, power
sudo openssl x509 -in /etc/home-ca/ca.crt -noout -fingerprint -sha256   # same CA as before the wipe (devices still trust it)
sudo pihole-FTL --config dns.hosts          # mabbox.bytel.fr + home.local
bluetoothctl devices Paired                 # XGIMI MoGo 2 Pro, EDIFIER R1280DBs
free -m                                     # ~280 MB used of 416 with everything running
```

Then from the Mac: https://home.local opens without a warning and the System page shows every service green (and its top bar opens each app); play something on the "Raspotify" Spotify
Connect device (speakers), `!join` in Discord, connect the Bluetooth source device, "Send a test" on the Reminders page.

## What differs from the pre-wipe Pi

Nothing.
Python packages are pinned to the versions that ran on 2026-12-09 (`requirements.txt` of each service).
