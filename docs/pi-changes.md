# Changes made on the Pi

Log of system changes on `pihole.local` (files in `/etc`, packages, units, state), newest first, with how to
revert. What an installer does is in the installer itself: entries here record why, when, and what isn't
obvious from the code. Files replaced by hand are kept as `/var/tmp/<name>.bak-<date>`.

## DATE-OF-DEPLOY — Remote access for the iPhones (WireGuard)

Why and how: `services/remote/README.md`. New `services/remote/install.sh`: packages `wireguard-tools`, `nftables`
(its service stays disabled), `qrencode`; `/etc/wireguard/`, `/etc/home-remote.conf`, `/usr/local/sbin/home-remote`, unit
`wg-quick@wg0`. `home-mdns` now publishes only the LAN address (with wg0 it could have picked the tunnel's).
Outside the Pi: a UDP port forwarded on the B-box. `pi-check` watches the tunnel and the house's public IP.

Revert: remove the B-box rule, `sudo systemctl disable --now wg-quick@wg0`, `sudo rm -r /etc/wireguard
/etc/home-remote.conf /usr/local/sbin/home-remote`, `sudo apt-get purge wireguard-tools qrencode`; reinstall the dashboard and
healthcheck from the commit before this entry.

## 2026-12-20 — Notebook: recipes (data.json version 3)

`services/reminders` reinstalled (restart): recipes with scaled ingredients, steps and timers kept on the Pi
(notification at the end). `/var/lib/reminders/data.json` migrated to version 3; the version 2 file is kept as
`data.v2.json`. Tab renamed "Notebook" (nav.js, dashboard restarted). Revert: stop `reminders`, put `data.v2.json`
back as `data.json`, reinstall `services/reminders`, `services/home`, `services/dashboard` from the commit before
this entry (recipes made since are lost).

## 2026-12-20 — Shell: every page in an iframe, swipe without reload

`/opt/home/shared/` gains `shell.html`, `shell.js`; nginx serves the shell at each bar page's URL to top-level
navigations (`map $home_shell` in `sites-available/home`, `if` in `snippets/home-apps.conf`); nginx restarted,
`wizlight` restarted (reads its page at startup), Bluetooth page recopied. Revert: reinstall `services/home`,
`services/wizlight`, `services/bluetooth/status` from the commit before this entry.

## 2026-12-20 — Health check with notifications (pi-check)

New `services/healthcheck/install.sh`: system user `pi-check`, `/usr/local/sbin/pi-check`, units `pi-check.service`
+ `pi-check.timer` (every 5 min, notifies through reminders' `/api/notify`), state `/var/lib/pi-check`. Dashboard:
the timer is listed in the System group. Why: one command that proves a deploy worked, and the household hears of a
broken service without opening the System page.

Revert: `sudo systemctl disable --now pi-check.timer`, `sudo rm /etc/systemd/system/pi-check.* /usr/local/sbin/pi-check`,
`sudo rm -r /var/lib/pi-check`, `sudo userdel pi-check`, `sudo systemctl daemon-reload`; reinstall the dashboard from
the commit before this entry.

## 2026-12-20 — Reminders become lists (data.json version 2)

`services/reminders` reinstalled (restart): lists with items that have an optional lifetime (checking resets it)
or due date, notification at expiry. `/var/lib/reminders/data.json` migrated to version 2 at start; the old file is
kept as `/var/lib/reminders/data.v1.json`. Revert: stop `reminders`, put `data.v1.json` back as `data.json`,
reinstall `services/reminders` from the commit before this entry (changes made since are lost).

## 2026-12-20 — Swipe library: every page, target and current page emphasised

`swipe.js` and `home.css` replaced in `/opt/home/shared/` (static, no restart). Revert: reinstall them from the
commit before this entry.

## 2026-12-20 — HTTPS for home.local (own CA), setup page, reminders with Web Push

For notifications on the iPhones (iOS only delivers Web Push to a Home Screen web app from https). Free option:
our own CA, trusted once per device from http://home.local/setup/.
- `services/home/install.sh`: new `/usr/local/sbin/home-tls` (`tls.sh`), CA in `/etc/home-ca/` (EC P-256, 10 years,
  name-constrained to home.local / 192.168.1.200), certificate in `/etc/nginx/home-tls/` (800 days), units
  `home-tls-renew.service` + `.timer` (monthly), `/opt/home/setup/` (page, `home-pi-ca.crt`, `home-pi.mobileconfig`),
  `/etc/nginx/snippets/home-setup.conf` and `home-apps.conf`; nginx site rewritten: **443** (HTTP/2) added, both
  ports serve the whole web app. (First deployed with port 80 redirecting to https; the same day the user asked
  for guests to keep plain http without installing anything: no redirect.) Pages rebuild the Soloist WebSocket
  URL from the page's scheme (`wss:`). To get notifications, a device re-adds its web app from https.
- New service `reminders` (`services/reminders/`): system user `reminders`, `/opt/reminders`, unit `reminders`
  (127.0.0.1:8087), state `/var/lib/reminders` (VAPID key, data); `python3-cryptography` (already installed);
  nginx `/reminders/` and `/sw.js`. nav.js gains Reminders; Pi-hole leaves the phone's tab bar (linked from the
  System page). Dashboard: Reminders group, `home-tls-renew.timer`, links; polkit rule regenerated.
- `system/backup.sh` now also saves `/etc/home-ca`, `/etc/nginx/home-tls`, `/var/lib/reminders` (rerun after deploy).

Revert: `sudo systemctl disable --now reminders home-tls-renew.timer`, `sudo rm /etc/systemd/system/reminders.service
/etc/systemd/system/home-tls-renew.* /usr/local/sbin/home-tls /etc/nginx/snippets/home-setup.conf /etc/nginx/snippets/home-apps.conf`,
`sudo rm -r /opt/reminders /opt/home/setup /var/lib/reminders`, `sudo userdel reminders`, then reinstall
`services/home` and `services/dashboard` from the commit before this entry (nginx back to plain HTTP only).
Keep `/etc/home-ca` unless the devices' trust is to be dropped too (then also remove the "Home Pi" profile on
each iPhone and the certificate in each Mac's Keychain Access).

## 2026-12-20 — Swipe: library as a stack of horizontal rows

`swipe.js` and `home.css` replaced in `/opt/home/shared/` (static, no restart). Revert: reinstall them from the
commit before this entry.

## 2026-12-20 — Swipe: library of book spines revealed behind the page

`swipe.js` and `home.css` replaced in `/opt/home/shared/` (static, no restart). Revert: reinstall them from the
commit before this entry.

## 2026-12-20 — Smoother swipe, shelf of pages, entrance of the new page

`swipe.js` and `home.css` replaced in `/opt/home/shared/`; every page recopied (swipe.js now a blocking `<head>`
script), `wizlight` restarted (it reads its page at startup). Revert: reinstall them from the commit before this
entry.

## 2026-12-20 — Swipe follows the finger, sliders protected

`/opt/home/shared/swipe.js` replaced (no restart: static file). Revert: reinstall it from the commit before this
entry.

## 2026-12-20 — Phone: bottom tab bar, swipe between pages

New `/opt/home/shared/swipe.js`; `home.css`, `nav.js` and every page's HTML recopied, nginx reloaded, `wizlight`
restarted (it reads its page at startup). Revert: reinstall them from the commit before this entry.

## 2026-12-20 — Web pages as a web app (phone and Mac)

`/opt/home/shared/` gains `manifest.webmanifest`, `icon.svg`, `icon-180.png`, `icon-512.png`; nginx gets a
`location = /_shared/manifest.webmanifest` (MIME type). Every page's HTML was recopied to its `/opt/<app>/`, nginx reloaded;
only `wizlight` was restarted (it reads its page once at startup, the other apps on each request). Revert: reinstall the pages and `services/home` from
commit `6590e5b`.

## 2026-12-20 — Recent playlists on the Spotify page (`soloist-history.service`)

New unit `soloist-history` (`/opt/soloist/history.py`, user `soloist`, state `/var/lib/soloist-history`) and an nginx
location `= /spotify/recent.json`. Revert: `sudo systemctl disable --now soloist-history`, remove
`/etc/systemd/system/soloist-history.service`, `/opt/soloist/history.py` and `/var/lib/soloist-history`, reinstall
`services/home` and `services/soloist/www` from an earlier commit.

## 2026-12-20 — Spotify Soloist replaces Raspotify; Web API service and now-playing hook removed

After the trial (measurements in `services/soloist/README.md`): Soloist renamed to the device "Raspotify",
`soloist-update.timer` added (weekly build refresh), `raspotify` **disabled and stopped but still installed** for a
rollback (`/etc/raspotify/conf` and `/usr/local/lib/raspotify-event` left in place; **purge on or after 2027-01-30**,
the user's choice:
`sudo apt-get purge raspotify`, `sudo rm /usr/local/lib/raspotify-event`). A one-time scheduled task on the user's
Mac, `home-pi-raspotify-purge-reminder` (Claude desktop app, 2027-01-30 9:00), reminds them and deletes itself;
if it's still listed after that date, delete it. `dispotify.service` no longer
`Requires=raspotify`. Removed `services/spotify` (unit, `/opt/spotify`, `/var/lib/spotify`, user `spotify`) and the
nginx routes `/spotify/` and `/_spotify/now.json`; added `/_soloist/ws`. Rollback: `sudo systemctl disable --now
soloist`, `sudo systemctl enable --now raspotify`, and redeploy `services/home` + `services/dashboard` from commit
`734bd14` (the last with the Raspotify card; `system/raspotify.conf` and `services/spotify` are in that commit too).

## 2026-12-20 — Spotify Soloist trial (`services/soloist/`)

Installed `pulseaudio` (`--no-install-recommends`; it was in state `rc`, removed earlier) and masked its per-login
user units (`systemctl --global mask pulseaudio.service pulseaudio.socket`); `/etc/systemd/system/pulseaudio.service`
(old, disabled) untouched. New system user `soloist` (group `audio`), `/usr/local/bin/soloist`, `/opt/soloist/pulse.pa`,
units `soloist-pulse` and `soloist`, state `/var/lib/soloist`. Revert: `sudo systemctl disable --now soloist
soloist-pulse`, `sudo rm /etc/systemd/system/soloist*.service /usr/local/bin/soloist`, `sudo rm -r /opt/soloist
/var/lib/soloist /var/cache/soloist`, `sudo userdel soloist`, `sudo systemctl --global unmask pulseaudio.service
pulseaudio.socket`, `sudo apt-get purge pulseaudio`.

## 2026-12-20 — Slimming: bot off, idle robovac, one nginx worker, short Pi-hole history, unneeded units off

Measured before: ~262 MB used, 153 MB available; after: ~204 MB used, 211 MB available.
- **Discord bot off** through the new dashboard switch (`/var/lib/dashboard/off/dispotify.service`; `dispotify.service`
  gains `ConditionPathExists=!…`, `dashboard.service` gains `StateDirectory=dashboard`, polkit rule regenerated with
  `start`/`stop dispotify.service`). Revert: **Turn on** in `home.local/system/`.
- **robovac** polls every 60 s (map 30 min) when no page has asked for its state for 60 s. Revert: previous `robovac.py`.
- **nginx** `worker_processes auto` → `1` in `/etc/nginx/nginx.conf` (sed in `services/home/install.sh`). Revert: set it back
  to `auto`, `sudo systemctl reload nginx`.
- **Pi-hole** `database.maxDBdays` 91 → 7; queries older than 7 days deleted and the database vacuumed (74 MB → 6.7 MB),
  FTL stopped ~5 s for it. Revert: `sudo pihole-FTL --config database.maxDBdays 91` (the deleted history is gone).
- **`system/slim.sh`**: masked `ModemManager`, `udisks2`, `rpi-eeprom-update`, `serial-getty@ttyS0`, `man-db.timer`;
  created `/etc/cloud/cloud-init.disabled`. Revert: `sudo systemctl unmask <unit>` then `enable --now`;
  `sudo rm /etc/cloud/cloud-init.disabled`.

## 2026-12-20 — Spotify playback controls (`services/spotify/`)

New service `spotify` (system user `spotify`, `/opt/spotify`, state `/var/lib/spotify`, port 8085 on loopback),
behind nginx at `/spotify/`; added to the dashboard's restartable units (polkit rule regenerated) and to the
encrypted backup. Revert: `sudo systemctl disable --now spotify`, `sudo rm /etc/systemd/system/spotify.service`,
`sudo rm -r /opt/spotify /var/lib/spotify`, `sudo userdel spotify`, then deploy the previous `services/home/` and
`services/dashboard/` and rerun their installers.

## 2026-12-20 — Raspotify now-playing hook for the home page

`/etc/raspotify/conf` gains `LIBRESPOT_ONEVENT=/usr/local/lib/raspotify-event` (from `system/raspotify-event.py`,
installed by `system/install.sh`); nginx serves its `/run/raspotify/now.json` at `/_spotify/now.json`. Raspotify
restarted once. Revert: remove the line from `system/raspotify.conf`, rerun `system/install.sh`,
`sudo rm /usr/local/lib/raspotify-event`.

## 2026-12-19 — Home page with each app's controls; dashboard moved to /system/

`http://home.local/` is now a static page (`/opt/home/www/index.html`, served by nginx) with the core actions of
each app; the technical dashboard moved to `/system/` (still port 8083). Other unknown paths return 404 instead of
reaching the dashboard. Revert: deploy the previous `services/home/` and `services/dashboard/`, rerun both installers,
`sudo rm -r /opt/home/www`.

## 2026-12-19 — One name for every web app: http://home.local (nginx)

New `services/home/`: Debian's `nginx` on port 80 (site
`/etc/nginx/sites-available/home`, Debian's `default` site link removed, `MemoryMax` drop-in
`/etc/systemd/system/nginx.service.d/home.conf`), shared look in `/opt/home/shared/`, `home-mdns` unit, Pi-hole
record `home.local`. Paths: `/` dashboard, `/light/`, `/bluetooth/`, `/vacuum/`, `/pihole/`.
- Dashboard moved from port 80 to 8083 (no more `CAP_NET_BIND_SERVICE`).
- Pi-hole: `webserver.paths.prefix` `""` → `"/pihole"`, `webserver.port` `8084o,443os,[::]:8084o,[::]:443os` →
  `127.0.0.1:8084o,[::1]:8084o` (admin only through nginx, no HTTPS). The `pihole` CLI's API commands broke as
  expected ("API not available", confirmed on deploy; see `services/home/README.md`).
- Removed: units `dashboard-mdns`, `robovac-mdns`, `wizlight-mdns`, `btstatus-mdns` (disabled, files deleted from
  `/etc/systemd/system`) and the Pi-hole records `pidash.local`, `light.local`, `bluetooth.local`, `vacuum.local`.
- Previous Pi-hole config: `/var/tmp/pihole.toml.bak-<deploy date>-home` (saved by the installer).

Revert: `git revert` the commit, then on the Pi `sudo systemctl disable --now nginx home-mdns`,
`sudo rm /etc/systemd/system/home-mdns.service /etc/systemd/system/nginx.service.d/home.conf`,
`sudo apt-get purge nginx nginx-common`, restore the Pi-hole values above with `sudo pihole-FTL --config …`
(prefix first), and rerun the dashboard, robovac, wizlight and btstatus installers of the reverted checkout
(they recreate their names and `*-mdns` units).

## 2026-12-19 — wizlight: Bluetooth device set in the web app

The projector coupling (dim on connect, no auto-on while connected) became the optional "Bluetooth device"
(on/off, device, dim level) stored in `/var/lib/wizlight/state.json` (`bt_enabled`, `bt_device`,
`bt_dimming`). At the first start of the new code, `bt_device` is taken from `/etc/wizlight.json`'s
`projector` key, so the behaviour is unchanged until the user changes it; that key is then unused and can be
deleted. Revert: deploy the previous `services/wizlight/` and remove the three `bt_*` keys from `state.json`
(harmless if left: the old code ignores them).

## 2026-12-19 — Bluetooth receiver managed from its page, target source

After the move the projector is no longer in the speakers' room and a TV will be the source: the page
(`services/bluetooth/status/`) now manages paired devices, pairing and the **target source**
(`/var/lib/btstatus/target`, created by `StateDirectory=` in `btstatus.service`), which the watchdog reads to
call that device back after a reset instead of "whatever was connected". Sources are now connected with the A2DP
source profile only. The page moved behind the home.local proxy (`/bluetooth/`): `btstatus-mdns.service` and
the `bluetooth.local` Pi-hole record are no longer created by `status/install.sh` (removed by the proxy work).
No target is set at install: until one is chosen the watchdog behaves as before.

Revert: check out the previous `services/bluetooth/` and rerun `status/install.sh` (restores the units, the
watchdog and the page), then `sudo rm -r /var/lib/btstatus`. Pairings made from the page stay until forgotten.

## 2026-12-14 — Repo moved to GitHub as `home-pi`

`~/dispotify` (the Mac's push target) replaced by the bare repo `~/home-pi.git`; the deploy checkout
`~/dispotify.instance` moved to `~/home-pi` (its `.env`, `venv/`, `logs/` with it) and `dispotify.service` points
there; bot restarted. The secrets backup is now encrypted (`secrets.tar.age`) and the clear-text copies were
purged from git history, which rewrote every commit hash.

## 2026-12-14 — Wi-Fi moved from netplan to a NetworkManager keyfile

After a power cut on 2026-12-13 the Pi stayed off the Wi-Fi again. The netplan file was intact this time, but
NetworkManager had rewritten it at the 2026-12-09 boot with `key-management: psk-sha256`; the next boot (this one)
loaded that and never associated with the B-box. Fixed with the SD card in the Mac (`debugfs -w`): removed
`/etc/netplan/90-NM-79fe77d9-….yaml`, wrote `/etc/NetworkManager/system-connections/wifi.nmconnection`
(same SSID, PSK, IP; `key-mgmt=wpa-psk`, `autoconnect-retries=0`). NetworkManager no longer rewrites it by itself.
Revert: rebuild the netplan file from the keyfile's values (`system/wifi.nmconnection.example`).

## 2026-12-09 — Dashboard renamed to http://pidash.local

mDNS name and Pi-hole `dns.hosts` entry `home.local` → `pidash.local` (the installer removes the old name).
Revert: set `HOST_NAME` back in `services/dashboard/install.sh` and the name in `dashboard-mdns.service`, rerun it.

## 2026-12-09 — Pi-hole DHCP turned off

`dhcp.active = false` (applied live, DNS kept answering). The B-box's DHCP, already on, now serves the house
alone; it hands out the box as DNS, so devices no longer use Pi-hole (user's decision). Previous config:
`/var/tmp/pihole.toml.bak-20261209-dhcp`. Revert: `sudo pihole-FTL --config dhcp.active true` (two DHCP servers
again unless the box's is turned off).

## 2026-12-09 — Bot deploy checkout moved to `master`

`~/dispotify.instance` fast-forwarded from `ad12177` to `master` (same bot code, new `services/` layout); its
origin is now the local path `/home/acorson/dispotify`. `.env`, `venv/` and `logs/` moved into
`services/dispotify/`; `/etc/systemd/system/dispotify.service` replaced by `services/dispotify/dispotify.service`
(paths only) and the bot restarted. Previous unit: `/var/tmp/dispotify.service.bak-20261209`. Revert: move the
three back to the checkout root, `git checkout ad12177`, restore the unit, `daemon-reload`, restart.

## 2026-12-09 — Wi-Fi config lost in a power cut, rewritten offline

After the move the Pi no longer joined the Wi-Fi. Cause: it was unplugged without shutdown and
`/etc/netplan/90-NM-79fe77d9-f3ac-31cb-9d1d-8fa3441a8c65.yaml` (the only netplan file, holding the Wi-Fi
connection with the static IP; NetworkManager writes it there when a connection is changed with `nmcli`)
was left **empty (0 bytes)**, last written 2026-12-04 04:00. `/etc/NetworkManager/system-connections/`
is empty on this Pi: connections come from netplan.

Fixed with the SD card in a Mac (e2fsprogs from Homebrew): `e2fsck -p -f` (journal replay, free counts),
then `debugfs -w` removed the empty file and wrote **`/etc/netplan/60-wifi.yaml`** (root, 0600):
NetworkManager renderer, `wlan0`, SSID `Lakaz mama feat. WiFi` with the PSK from the boot partition's
`network-config`, static `192.168.1.200/24`, default route `192.168.1.254`, DNS `127.0.0.1, 1.1.1.1`,
regulatory domain FR. At the next boot NetworkManager rewrote it as
`/etc/netplan/90-NM-79fe77d9-f3ac-31cb-9d1d-8fa3441a8c65.yaml` (same settings, `60-wifi.yaml` removed): that's
how NetworkManager stores netplan connections here. The connection is `netplan-wlan0-Lakaz mama feat. WiFi`.
USB gadget mode (`dtoverlay=dwc2`, `modules-load=dwc2,g_ether`) was enabled on the boot partition to reach
the Pi over USB, did not work (the Pi never raised the link) and was reverted.

Change it with `nmcli con modify "netplan-wlan0-Lakaz mama feat. WiFi" …` (NetworkManager updates the yaml).
Template: `system/wifi.yaml.example`.

## 2026-11-12 — Dashboard moved to http://home.local (port 80), Pi-hole admin to 8084

- Pi-hole: `webserver.port` changed from `80o,443os,[::]:80o,[::]:443os` to `8084o,443os,[::]:8084o,[::]:443os`
  (applied live by FTL, no restart, no DNS interruption). Admin now on http://pihole.local:8084/admin.
  Blocking mode is `NULL`, so nothing relied on Pi-hole answering on port 80. Previous config saved as
  `/var/tmp/pihole.toml.bak-20261112-port`.
- Dashboard: port 80 (`AmbientCapabilities=CAP_NET_BIND_SERVICE`), mDNS and Pi-hole name `home.local`;
  the `dashboard.local` Pi-hole entry was removed.

Revert: `sudo pihole-FTL --config webserver.port "80o,443os,[::]:80o,[::]:443os"` after setting the
dashboard back to another port (`DASHBOARD_PORT` in `/etc/systemd/system/dashboard.service`).

## 2026-11-12 — Home dashboard

New service `services/dashboard/` (http://dashboard.local:8083), installed by its `install.sh`:
system user `dashboard` (groups `systemd-journal`, `video`), `/opt/dashboard/`,
`/etc/systemd/system/dashboard{,-mdns}.service` (enabled), polkit rule
`/etc/polkit-1/rules.d/50-dashboard.rules`, Pi-hole `dns.hosts` entry `192.168.1.200 dashboard.local`,
install copy in `~/dashboard`. Revert:

```bash
sudo systemctl disable --now dashboard dashboard-mdns
sudo rm -r /opt/dashboard /etc/systemd/system/dashboard{,-mdns}.service /etc/polkit-1/rules.d/50-dashboard.rules
sudo userdel dashboard && sudo systemctl daemon-reload && rm -r ~/dashboard
# then remove "192.168.1.200 dashboard.local" from: sudo pihole-FTL --config dns.hosts
```

## 2026-11-12 — Discord bot boot fix

`/etc/systemd/system/dispotify.service` replaced by `services/dispotify/dispotify.service` (waits for DNS, no restart
limit), bot restarted (it had been failed since 2026-10-25). Previous unit saved as
`/var/tmp/dispotify.service.bak-20261112`.

## 2026-11-01 → 11-11 — Bluetooth receiver for the projector

Installed by `services/bluetooth/setup.sh Audio` (2026-11-01/02) and `services/bluetooth/status/install.sh`
(2026-11-11). Beyond what the scripts show:
- `bluez` / `libbluetooth3` upgraded `rpt1 → rpt2`; `bluez-tools` pulled in `bluez-obexd` and ~25 GNOME
  libraries (+38 MB), harmless (the OBEX user service only starts on demand).
- `/etc/asound.conf` changed so the USB speakers and the Discord loopback go through `dmix` (Spotify and the
  projector can play at once): the result is `system/asound.conf`.
- Bluetooth was rfkill soft-blocked before; now unblocked and powered, alias `Dispotify`.
- Pairings: XGIMI MoGo 2 Pro `50:E4:78:60:99:55` (new), Edifier `64:68:76:03:A5:7F` (already there, kept).
- The chip froze twice during setup (`hci0: command tx timeout`) until Wi-Fi power saving was turned off;
  it froze again on 2026-11-01 20:00 with power saving off, hence the watchdog (2026-11-02).
- `pihole.toml` `dns.hosts` gained `bluetooth.local`.

Revert (the 2026-11-01 snapshot in `/var/tmp/pi-snapshot` no longer exists):

```bash
sudo systemctl disable --now btstatus btstatus-mdns dispotify-bt-chime dispotify-bt-watchdog.timer
sudo rm -r /opt/btstatus /etc/systemd/system/{btstatus,btstatus-mdns,dispotify-bt-reset,dispotify-bt-chime,dispotify-bt-watchdog}.service \
    /etc/systemd/system/dispotify-bt-watchdog.timer /usr/local/sbin/dispotify-bt-{watchdog,chime} /usr/local/share/dispotify \
    /etc/alsa/conf.d/60-projector.conf /etc/systemd/system/bluealsa-aplay.service.d \
    /etc/NetworkManager/conf.d/99-wifi-powersave-off.conf
# /etc/bluetooth/main.conf: comment out Name, Class, DiscoverableTimeout, FastConnectable, JustWorksRepairing
# /etc/asound.conf: point multi_output back at the raw speaker and loopback (no dmix) — breaks Spotify + projector together
bluetoothctl remove 50:E4:78:60:99:55
sudo apt-get purge bluez-tools iw && sudo apt-get autoremove
sudo systemctl daemon-reload && sudo systemctl restart bluetooth bluealsa bluealsa-aplay raspotify
# then remove "bluetooth.local" from: sudo pihole-FTL --config dns.hosts
```
