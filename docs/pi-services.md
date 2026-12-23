# Raspberry Pi — deployed services

Inventory of everything running on the Pi, as of **2026-12-09** (checked live over SSH; home.local added 2026-12-19, HTTPS, reminders and healthcheck 2026-12-20).
Read this before changing anything on the Pi: the services share one small machine,
one audio card, one Wi-Fi/Bluetooth chip and ~416 MB of RAM.

`docs/pi-changes.md` is the log of system changes (what changed in `/etc`, how to revert);
`docs/pi-rebuild.md` rebuilds the Pi from a blank SD card. This file is the map of the whole machine.

## The machine

| | |
|---|---|
| Hardware | Raspberry Pi Zero 2 W Rev 1.0, ~416 MB usable RAM + 415 MB swap (zram), 29 GB SD (5.5 GB used) |
| OS | Debian 13 (trixie), kernel 6.12 rpt, aarch64 |
| Network name | `pihole` / `pihole.local`, **192.168.1.200** (Wi-Fi, 2.4 GHz ch. 1), plus a public IPv6 (SLAAC, derived from the MAC; prefix `2001:861:3cc0:3930::/64` since the 2026-12 move) |
| Network config | NetworkManager keyfile **`/etc/NetworkManager/system-connections/wifi.nmconnection`** (WPA2-PSK, static IP, gateway 192.168.1.254, DNS 127.0.0.1 + 1.1.1.1, retries forever); `/etc/netplan/` must stay empty: NetworkManager rewrote netplan files on its own, which broke the Wi-Fi twice (see `pi-changes.md`). Never pull the power without `sudo poweroff` |
| Access | `ssh pihole.local` (user `acorson`, key auth works, `sudo` without password) |
| Router | Bouygues B-box, admin at `mabbox.bytel.fr` (192.168.1.254), hands out `.lan` names. **The B-box is the house's DHCP server and gives itself as DNS**, so devices don't use Pi-hole unless set to it by hand (Pi-hole's DHCP was turned off on 2026-12-09) |
| Audio | USB DAC "AB13X USB Audio" (ALSA card `Audio`, only takes 48 kHz S16_LE) on the single USB port; `snd-aloop` loopback (card `Loopback`) for the Discord bot |
| Journal | Volatile (no `/var/log/journal`), ~7 MB in RAM: logs are lost on reboot and only go back about a day |

Memory is the tightest resource: ~205 MB used of 416 after the 2026-12-20 slimming (bot off), ~280 MB before. Check `free -m`
before adding anything, and set `MemoryMax=` on every new unit.

## Service map

| Service | What it does | Units | Port / name | Code (repo → Pi) | Runs as | RAM |
|---|---|---|---|---|---|---|
| **Pi-hole** | DNS ad-blocking (for devices set to use it; DHCP off), upstream Cloudflare | `pihole-FTL` | 53, **8084** on loopback (admin: `home.local/pihole/`) | not ours (`/opt/pihole`, `/etc/pihole`) — v6 core 6.3 / FTL 6.4.1 | pihole | ~30 MB |
| **Dispotify** (this repo) | Discord bot streaming the Pi's Spotify audio (Soloist) to a voice channel. **Off since 2026-12-20** (unused since October): turned on/off from `home.local/system/` | `dispotify` | — | `services/dispotify/` → `~/home-pi/services/dispotify` (own venv and `.env`) | acorson | ≤128 MB |
| **Bluetooth receiver** | Pi is an A2DP sink "Dispotify"; a source device's audio → USB speakers | `bluetooth`, `bluealsa`, `bluealsa-aplay` (+ drop-in) | BT | `services/bluetooth/` (`setup.sh`, `alsa-projector.conf`) | root / bluealsa | small |
| **BT watchdog** | Every 30 s, reloads `hci_uart` if the chip stops answering, then calls back the target source (no target: the devices that were connected) | `dispotify-bt-watchdog.timer` / `.service` | — | `services/bluetooth/watchdog.sh` → `/usr/local/sbin/dispotify-bt-watchdog` | root | — |
| **BT chime** | Plays a chime on the speakers when a BT device connects | `dispotify-bt-chime` | — | `services/bluetooth/chime.sh` → `/usr/local/sbin/dispotify-bt-chime`, WAV from `services/bluetooth/make_chime.py` → `/usr/local/share/dispotify/bt-connect.wav` | root | ~8 MB |
| **btstatus** | BT receiver page: status, paired devices, pairing, target source, "reset Bluetooth" button | `btstatus`, `dispotify-bt-reset` (oneshot, = watchdog `--force`) | **8081**, `home.local/bluetooth/` | `services/bluetooth/status/` → `/opt/btstatus`, state `/var/lib/btstatus/target`, installer `status/install.sh` | root | ≤40 MB |
| **wizlight** | WiZ bulb control: web app, auto-on at dusk when someone is home (phone presence), optionally dims when a chosen Bluetooth device connects (set in the web app) | `wizlight` | **8080**, `home.local/light/` | `services/wizlight/` → `/opt/wizlight`, config `/etc/wizlight.json`, state `/var/lib/wizlight/` | `wizlight` (system user, in group `bluetooth`) | ~26 MB, ≤50 MB |
| **robovac** | Roborock vacuum web control (status, map, commands) | `robovac` | **8082**, `home.local/vacuum/` | `services/robovac/` → `/opt/robovac` (+ venv), state `/var/lib/robovac/` | `robovac` (system user) | 74–93 MB, ≤160 MB |
| **home** | https://home.local: home page with each app's main controls, nginx reverse proxy (one path per app), shared look `/_shared/`, the `home.local` name, HTTPS with our own CA and its setup page | `nginx` (+ drop-in), `home-mdns`, `home-tls-renew.timer` | **443**, **80** (setup page + redirects), `home.local` | `services/home/` → `/etc/nginx/sites-available/home`, `/etc/nginx/snippets/home-setup.conf`, `/opt/home/shared`, `/opt/home/www`, `/opt/home/setup`; CA `/etc/home-ca`, certificate `/etc/nginx/home-tls` (`tls.sh` → `/usr/local/sbin/home-tls`) | root + www-data | ~10 MB, ≤40 MB |
| **reminders** | "Notebook": household lists (shopping, chores…) whose items have an optional lifetime or due date, and recipes (scaled ingredients, steps, timers run on the Pi); Web Push notification at expiry or timer end to the devices that enabled them; `/api/notify` for the Pi's services | `reminders` | **8087** (127.0.0.1), `home.local/reminders/`, service worker `/sw.js` | `services/reminders/` → `/opt/reminders`, state `/var/lib/reminders` (`data.json`, VAPID key `vapid.pem`) | `reminders` (system user) | ~25 MB, ≤50 MB |
| **Soloist** | Spotify Connect receiver "Raspotify" (Spotify Soloist, the official client; replaced Raspotify/librespot on 2026-12-20) | `soloist`, `soloist-pulse` (private PulseAudio → `multi_output`), `soloist-history` (last 10 playlists for the page), `soloist-update.timer` | WebSocket **8086** (127.0.0.1), page `home.local/spotify/` | `services/soloist/` → `/usr/local/bin/soloist` (downloaded from Spotify, expires after 90 days: `soloist-update.timer` refreshes it weekly), `/opt/soloist/pulse.pa`, state `/var/lib/soloist`, `/var/lib/soloist-history` | `soloist` (system user, group `audio`) | pulse ~5 MB, soloist ~26 MB, history ~12 MB; ~25 % CPU while playing |
| **dashboard** | System page: Pi health, every service's state/CPU/RAM/logs, restart buttons | `dashboard` | **8083**, `home.local/system/` | `services/dashboard/` → `/opt/dashboard`, polkit rule `/etc/polkit-1/rules.d/50-dashboard.rules` | `dashboard` (system user, groups `systemd-journal`, `video`) | ~20 MB, ≤40 MB |
| **remote** | home.local away from home for the iPhones: WireGuard tunnel limited to nginx, `home-remote` command (add/remove phones) | `wg-quick@wg0` | **51820/udp** (forwarded by the B-box), `https://192.168.1.200` | `services/remote/` → `/etc/wireguard`, `/usr/local/sbin/home-remote`; endpoint `/etc/home-remote.conf` | kernel | ~0 |
| **healthcheck** | `pi-check`: one health check (units, every home.local page over http and https, DNS, RAM, disk, power); every 5 min, Web Push to the household when a problem lasts 5 min | `pi-check.timer` / `.service` | — | `services/healthcheck/check.sh` → `/usr/local/sbin/pi-check`, state `/var/lib/pi-check` | `pi-check` (system user, group `video`) | — |

Other enabled system services: `avahi-daemon` (mDNS, used by `home-mdns`), `ssh`, `NetworkManager`,
`cron`. Masked by `system/slim.sh` (2026-12-20, unneeded here): `ModemManager`, `udisks2`, `rpi-eeprom-update`,
`serial-getty@ttyS0`, `man-db.timer`; cloud-init is off (`/etc/cloud/cloud-init.disabled`). `/etc/systemd/system/pulseaudio.service` exists but is **disabled**
(leftover; BlueALSA is used instead — don't enable it, it would fight over the audio card).

**One name for every web app: home.local** (since 2026-12-19), over http for anyone and over https (since
2026-12-20, our own CA that each device trusts once from http://home.local/setup/) for notifications. nginx on
ports 80 and 443 maps paths to apps
(`/` home page with each app's main controls, `/light/`, `/spotify/`, `/bluetooth/`, `/vacuum/`, `/reminders/`, `/pihole/`, `/system/` dashboard)
and strips the prefix; details and the rules
for apps behind it in `services/home/README.md`. The per-app names (`light.local`, `bluetooth.local`,
`vacuum.local`, `pidash.local`) and their `*-mdns` units are gone. `pihole.local` is the Pi's hostname (SSH).
Web apps go on 808x: 8080 wizlight, 8081 btstatus, 8082 robovac, 8083 dashboard, 8084 Pi-hole (loopback only,
`webserver.port` in `/etc/pihole/pihole.toml`; no HTTPS since 2026-12-19). 8086 Soloist's WebSocket (loopback; 8085 was the removed Web API service),
8087 reminders (loopback). **Next free: 8088.** Ports 80 and 443 are nginx's.

## Per-service notes

### Pi-hole
- Query history kept 7 days (`database.maxDBdays`, since 2026-12-20; the database was 74 MB at the default 91).
  Since the B-box serves DNS, only the Pi itself and 192.168.1.133 (unidentified, set by hand) query it.
- Local DNS records live in `dns.hosts` (read: `sudo pihole-FTL --config dns.hosts`): `mabbox.bytel.fr`
  (192.168.1.254) and `home.local` → 192.168.1.200. Installers rewrite the whole list — keep the others when you add one.
- Admin UI at https://home.local/pihole/ through nginx (`webserver.paths.prefix = "/pihole"`). Side effect: the
  `pihole` CLI commands that use the API (`enable`/`disable`, list edits, `-q`, `arpflush`) fail ("API not available", confirmed 2026-12-19; use the web UI or `curl 127.0.0.1:8084/api/…`); see
  `services/home/README.md`.
- Since 2026-12-09 the house gets DHCP and DNS from the B-box: only the Pi itself (and devices set by hand)
  queries Pi-hole, so a Pi outage no longer cuts the house's internet. Its DHCP range (.1–.200) is still set, inactive.
- Apple devices resolve `.local` names only via mDNS (avahi), never via Pi-hole. That's why `home.local` is
  published by `home-mdns` (`avahi-publish -a -R home.local <ip>`). The Pi-hole record is for other devices and
  was not confirmed to answer (a direct `dig` returned nothing during the robovac work).
- Both are bound to 192.168.1.200 at install time: if the Pi's IP changes, rerun `services/home/install.sh`.

### Spotify (Soloist) + Dispotify (Discord bot)
- Spotify Connect is **Spotify Soloist** since 2026-12-20 (device name kept: "Raspotify"); details, setup and the
  trial measurements in `services/soloist/README.md`. Raspotify (librespot) is disabled but still installed, for a
  rollback; **purge it on or after 2027-01-30** (user's date; commands in `docs/pi-changes.md`).
- Audio chain and ALSA devices: see `services/dispotify/CLAUDE.md` and `system/asound.conf`. Soloist only plays
  through PulseAudio/PipeWire, so its private PulseAudio (`soloist-pulse`) plays to `multi_output`, which goes to
  `projector_dmix` (speakers) **and** `loopback_dmix` (Discord), so Spotify and the Bluetooth source can play at
  the same time. `system/asound.conf` is the Pi's exact `/etc/asound.conf` (installed by `system/install.sh`).
- The home page's Spotify card talks to Soloist's local WebSocket API (`127.0.0.1:8086`, proxied at
  `/_soloist/ws`): now playing and play/pause/next/previous (checked by the user 2026-12-20), no Spotify account setup beyond
  Soloist's API key.
- **The bot is off** since 2026-12-20 (last streamed 2026-10-11). On/off from the dashboard: off = flag file
  `/var/lib/dashboard/off/dispotify.service` + stop, and the unit's `ConditionPathExists=!…` keeps it off across
  reboots. Soloist itself stays on (Spotify on the speakers); the loopback output just gets no reader.
- `dispotify.service` runs from `~/home-pi/services/dispotify` (deploy checkout of `master`, own `venv/` and `.env` there).
- Was down 2026-10-25 → 2026-11-12: at boot it started before Pi-hole's DNS was ready
  (`ClientConnectorDNSError … discord.com`), hit the restart limit (5 in 300 s) and gave up.
  Fixed 2026-11-12 in `services/dispotify/dispotify.service`: `After=pihole-FTL.service`, an `ExecStartPre` that waits up
  to 2 min for `discord.com` to resolve, and no restart limit (`StartLimitIntervalSec=0`, retry every 30 s).
  Not yet tested across a real reboot. Log file: `~/home-pi/services/dispotify/logs/dispotify.log`.

### Bluetooth receiver (source device audio)
Full change log and revert steps: `docs/pi-changes.md`. Key facts:
- Managed from its page (`home.local/bluetooth/`): connected device, pairing, connect/disconnect/forget, and the
  **target source** (`/var/lib/btstatus/target`, one MAC), the only device the Pi calls by itself (btstatus
  auto-connect with backoff, watchdog call-back). No target = old behaviour (call back whatever was connected).
- Paired: XGIMI MoGo 2 Pro projector `50:E4:78:60:99:55` (the source until the 2026-12 move; a TV will replace
  it), Edifier R1280DBs speaker `64:68:76:03:A5:7F`. **Keep the Edifier**: it is the BlueALSA output device in
  `/etc/asound.conf` (`pcm.bluetooth`, `defaults.bluealsa.device`; why bluealsa keeps `-p a2dp-source`). The page
  reads `/etc/asound.conf` and refuses to forget any device named there.
- `bluealsa-aplay` plays to `projector_out` (plug → `projector_dmix` on `hw:Audio,0`, 170 ms buffer ≈ +85 ms
  delay). The ALSA names keep "projector" (other services use them); they mean "BT receiver output".
- The Wi-Fi and Bluetooth share one chip (BCM43436/CYW). It **freezes silently** during A2DP: BlueZ still
  says "connected" but every HCI command times out, and the source can't reconnect. Wi-Fi power saving was
  the main trigger (now off via `/etc/NetworkManager/conf.d/99-wifi-powersave-off.conf`); the watchdog covers
  the remaining freezes. Next step if it gets worse: `krnbt_baudrate` in `config.txt` (needs a reboot).
- The Pi sits right next to the router (Wi-Fi at -11 dBm, 2.4 GHz ch. 1, the band Bluetooth uses).
  Moving it 1–2 m away was suggested, not done.
- The projector reconnected on its own only at power-on, not after a drop: hence the call-backs. It can also act
  as a BT sink, so sources are connected with the A2DP source profile only (`bluetoothctl connect <mac> 0000110a-…`).
  Whether a TV accepts a connection started by the Pi is unknown until it arrives.
- Netflix drops more than Spotify (likely the projector's own Wi-Fi competing with its BT).
- `bt-agent` ignores SIGTERM (needs SIGKILL; btstatus kills it, `TimeoutStopSec=5`). Pairing right after removing
  a device can fail while BlueZ is busy: retry. Always give one-shot `bluetoothctl` a non-terminal stdin and a
  `timeout`: otherwise it stays interactive and never exits.

### wizlight
User docs in `services/wizlight/README.md`. Cross-service points:
- Bulb: WiZ `d8a01136f084` (currently 192.168.1.125, found by MAC broadcast on UDP 38899, no cloud).
- Bluetooth device (was "projector" until 2026-12-19; on/off, device and dim level set in the web app,
  stored in `state.json`): lists paired devices (`busctl --json=short ... GetManagedObjects`) and watches
  the chosen one with `dbus-monitor` on BlueZ → depends on the Bluetooth stack and the `bluetooth` group.
  Switched off = no `dbus-monitor` running. A reconnect within 2 min (watchdog reset) is ignored on purpose.
  Initially the projector `50:E4:78:60:99:55` (migrated from `/etc/wizlight.json`'s `projector` key);
  the user moved and plans to switch it off or to the TV.
- Fetches Open-Meteo every 30 min (needs internet + DNS).
- Presence (added 2026-11-15): only auto-turns on when a listed phone is home. Every 30 s it reads the ARP
  table (`ip -4 neigh`) and pokes the phones' addresses with empty UDP packets so the kernel re-checks them
  with unicast ARP; locked iPhones ignore ping and broadcast ARP (`arping` failed for the iPhone). Every
  5 min at most it pokes all of 192.168.1.1–254 to find a phone's new address. No capability needed
  (`CapabilityBoundingSet=` is empty). Phone list is in `/var/lib/wizlight/state.json`; currently
  "Albert's iPhone" `52:08:33:af:a6:1d` (iPhone.lan, 192.168.1.158), the user's phone, and
  "Cindy's iPhone" `82:fa:a1:08:9e:bf`.
- Bluetooth dimming never tested with a real connection (only with faked BlueZ); not tested on iPhone.
- The user wants it movable to its own repo later.

### robovac
- Roborock Q7 Max "Robbie" (`roborock.vacuum.a38`, fw 02.09.18, 192.168.1.80 `roborock-vacuum-a38.lan`),
  auto-empty dock. Local V1 protocol on TCP 58867 (UDP 54321 closed), MQTT cloud as fallback.
- `python-roborock==7.22.0` in `/opt/robovac/venv`. Source copy also in `~/robovac-src` on the Pi.
- **Secrets**: Roborock session + device `local_key` in `/var/lib/robovac/auth.json` (mode 600) and `cache.json`.
  The user logged in once through the page (e-mail + code). Never print these files.
- Gotchas: the library's pickle `FileCache` fails → JSON cache; an empty/corrupt cache used to crash startup;
  `in_cleaning == complete` means idle; mode-list `cached_property`s must be read only after connect;
  `pip install Pillow` on the Zero is very slow (installer retries).
- Polls the robot every 5 s only while a page (vacuum page or home page card) asked for its state in the last
  60 s; otherwise every 60 s, map every 30 min (since 2026-12-20: it used ~3 % CPU and Wi-Fi airtime around the clock).
  Slow mode not yet seen live (a Chrome tab kept it watched during the check): `status_age` in `/api/state`
  stays under 5 s while watched; check it with no home.local page open anywhere (but that request itself wakes it).
  The vacuum page stops polling while its tab is hidden.
- The biggest RAM user on the Pi (map parsing with numpy/Pillow).
- Not done: remote-control pad (manual mode accepted, movement unconfirmed); creating schedules (page only
  toggles existing ones); optional water-distance slider (`water_box_mode` 207, `distance_off` 60).

### home (nginx)
User docs and the contract for apps behind it in `services/home/README.md`.
- Debian's `nginx` package, not pinned to a Debian revision (security updates remove old ones from the archive).
  Its default site is disabled; the Pi-hole admin, previously on `pihole.local:8084/admin`, is only reachable
  through it.
- `/_shared/home.css`, `/_shared/nav.js` and `/_shared/swipe.js` give every page the same look, nav bar (bottom tab bar
  on a phone) and swipe between pages; Pi-hole only gets a link. A **shell** (`/_shared/shell.html`, served by nginx
  at each page's own URL) keeps every page loaded in its own iframe: switching pages never reloads (README, Shell).
  Pages are used on phone and desktop, as a web app (home-screen / Dock shortcut): see "Phone, desktop and web app"
  in `services/home/README.md`.

- **HTTPS with our own CA** (2026-12-20, for Web Push): "Home Pi CA" (`/etc/home-ca`, name-constrained to
  `home.local` and 192.168.1.200) signs home.local's certificate (800 days, renewed by `home-tls-renew.timer`
  under 60 days left). Each device trusts the CA once from http://home.local/setup/ (both ports serve the whole web app:
  guests use http, nothing to install). The CA key is in `secrets.tar.age`: **restore it before reinstalling**, or every device
  must trust a new CA. Details in `services/home/README.md`, HTTPS.

### remote
Choice, first deployment and gotchas in `services/remote/README.md`.
- The Pi has a second address, 10.66.66.1 (`wg0`): never take the first of `hostname -I` for the LAN address.
- The nftables table `inet home_remote` exists only for wg0; the Pi still has no general firewall.

### reminders
User docs and gotchas in `services/reminders/README.md`.
- Web Push by hand (VAPID + RFC 8291 encryption with `python3-cryptography`; Debian has no `pywebpush`). The
  Pi POSTs to Apple's/Google's/Mozilla's push services: needs internet and DNS (it retries for an hour).
- iOS: only the Home Screen web app opened from https gets notifications, and each device enables them itself.
- The VAPID key (`/var/lib/reminders/vapid.pem`) and the device list are backed up: a new key = every device
  must enable notifications again.
- `POST http://127.0.0.1:8087/api/notify {"title", "body", "url"}` lets any service on the Pi notify every
  device (refused through nginx). Used by `pi-check.timer` (services/healthcheck).

### dashboard
User docs in `services/dashboard/README.md`.
- Runs unprivileged; restarts are authorised by a polkit rule generated from `GROUPS` in `dashboard.py`
  (`dashboard.py --polkit-rules`). Only the units listed there can be restarted, plus starting
  `dispotify-bt-reset.service`. `bluetooth`/`bluealsa*` and `ssh` are deliberately not restartable.
- Memory per service is the sum of its processes' RSS (+ swapped memory): systemd memory accounting
  (`MemoryCurrent`) is off on this Pi.
- Services and processes are sampled only while the page is open; Pi health every 10 s (30 min history).

## Shared resources and cross-service rules

| Resource | Shared by | Rule |
|---|---|---|
| USB speaker `hw:Audio,0` | Soloist (via its PulseAudio), bluealsa-aplay, chime | Always open it through `projector_dmix` / `projector_out`, never `hw:` directly (else "device busy"). 48 kHz S16_LE only |
| Loopback `hw:Loopback,0,0` | Soloist → Dispotify | Through `loopback_dmix`; `multi` only works when both slaves are dmix with identical params |
| BT chip (`hci0`) | BT receiver, watchdog, btstatus (pairing, connects), wizlight (reads), Wi-Fi | Anything that restarts `bluetooth` may trigger reconnect logic in wizlight/chime. The watchdog reloads `hci_uart` and restarts `bluetooth`, `bluealsa`, `bluealsa-aplay`. btstatus pages the target at most every 30 s → 10 min while it is away |
| Wi-Fi (same chip) | everything networked | Keep power saving off. Heavy Wi-Fi traffic can cause BT dropouts |
| DNS / Pi-hole | whole house + every service needing internet | Units needing DNS at boot: `After=pihole-FTL.service` is not enough (it's `Type=simple`); wait for resolution or retry without a start limit (see `services/dispotify/dispotify.service`) |
| System D-Bus | wizlight, chime, avahi-publish | `DynamicUser=` units **can't** reach the system bus on this Pi → use a real system user (`useradd --system`) |
| RAM (~416 MB) | all | Set `MemoryMax=`; robovac ~90 MB, Pi-hole ~30 MB, wizlight ~26 MB, reminders ~12 MB, nginx ~7 MB (one worker) |

## Conventions for a new service

Follow the wizlight/robovac pattern:
- Code in its own folder `services/<name>/` with an `install.sh` run **on the Pi as the regular user**,
  from `~/home-pi` after `git pull` (see Deploying in `CLAUDE.md`).
- Install to `/opt/<name>`, config in `/etc/<name>.json`, state via `StateDirectory=` (`/var/lib/<name>`).
- Dedicated system user, hardening (`NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`), `MemoryMax=`.
- Standard library only when possible (no venv); otherwise a venv in `/opt/<name>/venv`.
- Web UI on the next free 808x port, served at `https://home.local/<path>/`: add a `location` to
  `services/home/nginx-home.conf` and a link (with an icon) to `LINKS` in `services/home/shared/nav.js`. No per-app name.
- Its pages use relative URLs (`api/x`, never `/api/x`), include the shared head (viewport, manifest, icon,
  `/_shared/home.css`, `/_shared/nav.js`, `/_shared/swipe.js`: contract in `services/home/README.md`) and work on a phone as a web app, inside the shell's iframe (add the page's path to `LINKS` and to nginx's `$home_shell` map).
- Log changes to `/etc` in `docs/pi-changes.md` and add the service to this file.
- Add its units to `GROUPS` in `services/dashboard/dashboard.py`, then rerun the dashboard's `install.sh`.
- Add its link to `services/home/shared/nav.js` and, if it has everyday actions, a card to the home page `services/home/www/index.html`.

## Working on the Pi safely
- `pkill -f <pattern>` over SSH kills your own SSH session (the pattern is in its command line). Use `systemctl` or `pgrep` + exact PID.
- Don't restart `bluetooth` while the user is watching something; the Pi's own services need `pihole-FTL` for DNS.
- Keep a copy of any file you replace (`/var/tmp/<name>.bak-<date>`) and record the change in `docs/pi-changes.md`.

## Security state (known, not fixed)
- The repo is on GitHub (private) with the Pi's secrets only in `secrets.tar.age`, encrypted to the user's key.
- No web app has a password: anyone on the home Wi-Fi can use them (btstatus can reset Bluetooth, open a pairing window
  and forget devices, runs as root;
  the dashboard can restart the services listed in its polkit rule, including Pi-hole).
- SSH: `PasswordAuthentication yes`, `PermitRootLogin without-password`. Recommended (not done): password login off, root login `no`.
- nginx (home.local, ports 80 and 443) listens on IPv4 only on purpose. Other services listen on IPv6 too and the Pi has a public IPv6; there is no general firewall on the Pi (nftables only filters the WireGuard tunnel).
  Only the B-box IPv6 firewall protects them, and it hasn't been checked.
- Our CA is trusted by the household's devices: whoever gets its key (`/etc/home-ca/ca.key`, root-only, and the
  backup) could impersonate home.local to them. Its name constraints keep it from vouching for any other site
  (enforced by Apple's trust evaluation, checked with `security verify-cert` on 2026-12-20).
- Reminders' `/api/notify` trusts any local process (loopback, no `X-Forwarded-For`).
- Remote access (`services/remote`): one UDP port of the B-box leads to WireGuard on the Pi, which only answers known
  phones and only lets them reach nginx. A phone in the wrong hands, unlocked, controls the apps: `home-remote remove`.
- User wish: a self-built, VPN-only web page to drive the Pi through the Claude API with per-command approval
  (Claude Code itself is too heavy for the Pi's RAM). Not started.

## Deployed copies vs. this repo

Checked 2026-12-09: every installed file (`/opt/*`, units, `/usr/local/sbin/*`) matches `master`, except comments
and paths.
- `~/home-pi` is a checkout of `master` (origin: the local bare repo `~/home-pi.git`, which the Mac pushes to as
  `pi`). The bot runs from its `services/dispotify/` folder (`venv/`, `.env`, `logs/` live there, git-ignored).
