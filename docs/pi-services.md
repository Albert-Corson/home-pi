# Raspberry Pi — deployed services

Inventory of everything running on the Pi, as of **2026-12-09** (checked live over SSH).
Read this before changing anything on the Pi: the services share one small machine,
one audio card, one Wi-Fi/Bluetooth chip and the house's DNS server.

`docs/pi-changes.md` is the log of system changes (what changed in `/etc`, how to revert);
`docs/pi-rebuild.md` rebuilds the Pi from a blank SD card. This file is the map of the whole machine.

## The machine

| | |
|---|---|
| Hardware | Raspberry Pi Zero 2 W Rev 1.0, ~416 MB usable RAM + 415 MB swap (zram), 29 GB SD (5.5 GB used) |
| OS | Debian 13 (trixie), kernel 6.12 rpt, aarch64 |
| Network name | `pihole` / `pihole.local`, **192.168.1.200** (Wi-Fi, 2.4 GHz ch. 1), plus a public IPv6 (SLAAC, derived from the MAC; prefix `2001:861:3cc0:3930::/64` since the 2026-12 move) |
| Network config | NetworkManager connection `netplan-wlan0-Lakaz mama feat. WiFi`, stored by NetworkManager as **`/etc/netplan/90-NM-<uuid>.yaml`** (static IP, gateway 192.168.1.254, DNS 127.0.0.1 + 1.1.1.1); `/etc/NetworkManager/system-connections/` is empty. Never pull the power without `sudo poweroff`: a cut on 2026-12-04 left the Wi-Fi file empty and the Pi offline (see `pi-changes.md`) |
| Access | `ssh pihole.local` (user `acorson`, key auth works, `sudo` without password) |
| Router | Bouygues B-box, admin at `mabbox.bytel.fr` (192.168.1.254), hands out `.lan` names. Pi-hole is the house DNS server and runs DHCP (range .1–.200), **but the B-box's DHCP is on too** (seen 2026-12-09): devices get whichever answers first; a box lease gives them the box as DNS, bypassing Pi-hole. The user chose to leave it so |
| Audio | USB DAC "AB13X USB Audio" (ALSA card `Audio`, only takes 48 kHz S16_LE) on the single USB port; `snd-aloop` loopback (card `Loopback`) for the Discord bot |
| Journal | Volatile (no `/var/log/journal`), ~7 MB in RAM: logs are lost on reboot and only go back about a day |

Memory is the tightest resource: ~280 MB used of 416 with everything running. Check `free -m`
before adding anything, and set `MemoryMax=` on every new unit.

## Service map

| Service | What it does | Units | Port / name | Code (repo → Pi) | Runs as | RAM |
|---|---|---|---|---|---|---|
| **Pi-hole** | DNS ad-blocking + DHCP for the whole house, upstream Cloudflare | `pihole-FTL` | 53, 67, **8084** + 443 (admin: `pihole.local:8084/admin`) | not ours (`/opt/pihole`, `/etc/pihole`) — v6 core 6.3 / FTL 6.4.1 | pihole | ~30 MB |
| **Raspotify** | Spotify Connect receiver "Raspotify" (librespot, 320 kbps) | `raspotify` | Spotify Connect (dynamic TCP port) | not ours, config `/etc/raspotify/conf` (`LIBRESPOT_DEVICE="multi_output"`) | raspotify | ~4 MB |
| **Dispotify** (this repo) | Discord bot streaming Raspotify to a voice channel | `dispotify` | — | `services/dispotify/` → `~/dispotify.instance` (separate checkout, own venv and `.env`) | acorson | ≤128 MB |
| **Bluetooth receiver** | Pi is an A2DP sink "Dispotify"; projector audio → USB speakers | `bluetooth`, `bluealsa`, `bluealsa-aplay` (+ drop-in) | BT | `services/bluetooth/` (`setup.sh`, `alsa-projector.conf`) | root / bluealsa | small |
| **BT watchdog** | Every 30 s, reloads `hci_uart` if the chip stops answering, then reconnects the devices that were connected | `dispotify-bt-watchdog.timer` / `.service` | — | `services/bluetooth/watchdog.sh` → `/usr/local/sbin/dispotify-bt-watchdog` | root | — |
| **BT chime** | Plays a chime on the speakers when a BT device connects | `dispotify-bt-chime` | — | `services/bluetooth/chime.sh` → `/usr/local/sbin/dispotify-bt-chime`, WAV from `services/bluetooth/make_chime.py` → `/usr/local/share/dispotify/bt-connect.wav` | root | ~8 MB |
| **btstatus** | Status page of the BT receiver + "reset Bluetooth" button | `btstatus`, `btstatus-mdns`, `dispotify-bt-reset` (oneshot, = watchdog `--force`) | **8081**, `bluetooth.local` | `services/bluetooth/status/` → `/opt/btstatus`, installer `status/install.sh` | root | ≤40 MB |
| **wizlight** | WiZ bulb control: web app, auto-on at dusk when someone is home (phone presence), dims when the projector connects | `wizlight`, `wizlight-mdns` | **8080**, `light.local` | `services/wizlight/` → `/opt/wizlight`, config `/etc/wizlight.json`, state `/var/lib/wizlight/` | `wizlight` (system user, in group `bluetooth`) | ~26 MB, ≤50 MB |
| **robovac** | Roborock vacuum web control (status, map, commands) | `robovac`, `robovac-mdns` | **8082**, `vacuum.local` | `services/robovac/` → `/opt/robovac` (+ venv), state `/var/lib/robovac/` | `robovac` (system user) | 74–93 MB, ≤160 MB |
| **dashboard** | Home page: links to the web apps, Pi health, every service's state/CPU/RAM/logs, restart buttons | `dashboard`, `dashboard-mdns` | **80**, `home.local` | `services/dashboard/` → `/opt/dashboard`, polkit rule `/etc/polkit-1/rules.d/50-dashboard.rules` | `dashboard` (system user, groups `systemd-journal`, `video`) | ~20 MB, ≤40 MB |

Other enabled system services: `avahi-daemon` (mDNS, used by every `*-mdns` unit), `ssh`, `NetworkManager`,
`cron`, `ModemManager`, `cloud-init`. `/etc/systemd/system/pulseaudio.service` exists but is **disabled**
(leftover; BlueALSA is used instead — don't enable it, it would fight over the audio card).

Port allocation: 80 is the home dashboard (`home.local`, the entry point to everything). Pi-hole's web
server was moved off 80 on 2026-11-12: admin on 8084, HTTPS still on 443 (`webserver.port` in
`/etc/pihole/pihole.toml`). Web apps go on 808x: 8080 wizlight, 8081 btstatus, 8082 robovac, 8084 Pi-hole.
**Next free: 8083.**

## Per-service notes

### Pi-hole (DNS/DHCP for the house)
- Local DNS records live in `dns.hosts` (read: `sudo pihole-FTL --config dns.hosts`). Currently:
  `mabbox.bytel.fr`, `light.local`, `bluetooth.local`, `vacuum.local`, `home.local` → 192.168.1.200.
  Installers add their entry by rewriting the whole list — keep the others when you add one.
- **Restarting or rebooting the Pi cuts DNS (and DHCP renewals) for the whole house** for about a minute.
  Avoid reboots without warning the user; prefer restarting individual units.
- Apple devices resolve `.local` names only via mDNS (avahi), never via Pi-hole. That's why each web app has
  a `*-mdns` unit running `avahi-publish -a -R <name> <ip>`. The Pi-hole records are for other devices and
  were not confirmed to answer (a direct `dig` returned nothing during the robovac work).
- Both the mDNS units and the Pi-hole records are bound to 192.168.1.200 at install time: if the Pi's IP
  changes, rerun each installer.

### Raspotify + Dispotify (Discord bot)
- Audio chain and ALSA devices: see `services/dispotify/CLAUDE.md` and `system/asound.conf`. Since the BT work, Raspotify's
  `multi_output` goes to `projector_dmix` (speakers) **and** `loopback_dmix` (Discord), so Spotify and the
  projector can play at the same time. `system/asound.conf` is the Pi's exact `/etc/asound.conf` and
  `system/raspotify.conf` its `/etc/raspotify/conf` (both installed by `system/install.sh`).
- `dispotify.service` runs from `~/dispotify.instance` (deploy checkout, last commit `ad12177`), not from
  `~/dispotify` (bare-ish clone used as this repo's `origin`).
- Was down 2026-10-25 → 2026-11-12: at boot it started before Pi-hole's DNS was ready
  (`ClientConnectorDNSError … discord.com`), hit the restart limit (5 in 300 s) and gave up.
  Fixed 2026-11-12 in `services/dispotify/dispotify.service`: `After=pihole-FTL.service`, an `ExecStartPre` that waits up
  to 2 min for `discord.com` to resolve, and no restart limit (`StartLimitIntervalSec=0`, retry every 30 s).
  Not yet tested across a real reboot. Log file: `~/dispotify.instance/logs/dispotify.log`.

### Bluetooth receiver (projector audio)
Full change log and revert steps: `docs/pi-changes.md`. Key facts:
- Source: XGIMI MoGo 2 Pro projector `50:E4:78:60:99:55` (paired, trusted). Also paired, must be kept:
  Edifier speaker `64:68:76:03:A5:7F`.
- `bluealsa-aplay` plays to `projector_out` (plug → `projector_dmix` on `hw:Audio,0`, 170 ms buffer ≈ +85 ms delay).
- The Wi-Fi and Bluetooth share one chip (BCM43436/CYW). It **freezes silently** during A2DP: BlueZ still
  says "connected" but every HCI command times out, and the projector can't reconnect. Wi-Fi power saving was
  the main trigger (now off via `/etc/NetworkManager/conf.d/99-wifi-powersave-off.conf`); the watchdog covers
  the remaining freezes. Next step if it gets worse: `krnbt_baudrate` in `config.txt` (needs a reboot).
- The Pi sits right next to the router (Wi-Fi at -11 dBm, 2.4 GHz ch. 1, the band Bluetooth uses).
  Moving it 1–2 m away was suggested, not done.
- The projector reconnects on its own only at power-on, not after a drop: hence the watchdog reconnecting
  previously-connected devices. The projector can also act as a BT sink — connect in the source role only.
- Netflix drops more than Spotify (likely the projector's own Wi-Fi competing with its BT).
- `bt-agent` ignores SIGTERM (needs SIGKILL). Pairing right after removing a device can fail while BlueZ is busy: retry.
- Leftovers safe to delete once the user agrees: `/var/tmp/pi-snapshot` (~1 GB, needed for revert),
  `/var/tmp/btmon*`, `~/bt-setup`.

### wizlight
User docs in `services/wizlight/README.md`. Cross-service points:
- Bulb: WiZ `d8a01136f084` (currently 192.168.1.125, found by MAC broadcast on UDP 38899, no cloud).
- Reads the projector's connection from BlueZ over D-Bus → depends on the Bluetooth stack and the
  `bluetooth` group. A reconnect within 2 min (watchdog reset) is ignored on purpose.
- Fetches Open-Meteo every 30 min (needs internet + DNS).
- Presence (added 2026-11-15): only auto-turns on when a listed phone is home. Every 30 s it reads the ARP
  table (`ip -4 neigh`) and pokes the phones' addresses with empty UDP packets so the kernel re-checks them
  with unicast ARP; locked iPhones ignore ping and broadcast ARP (`arping` failed for the iPhone). Every
  5 min at most it pokes all of 192.168.1.1–254 to find a phone's new address. No capability needed
  (`CapabilityBoundingSet=` is empty). Phone list is in `/var/lib/wizlight/state.json`; currently
  "Albert's iPhone" `52:08:33:af:a6:1d` (iPhone.lan, 192.168.1.158), the user's phone.
- Projector dimming never tested with a real connection; not tested on iPhone.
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
- The biggest RAM user on the Pi (map parsing with numpy/Pillow).
- Not done: remote-control pad (manual mode accepted, movement unconfirmed); creating schedules (page only
  toggles existing ones); optional water-distance slider (`water_box_mode` 207, `distance_off` 60).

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
| USB speaker `hw:Audio,0` | Raspotify, bluealsa-aplay, chime | Always open it through `projector_dmix` / `projector_out`, never `hw:` directly (else "device busy"). 48 kHz S16_LE only |
| Loopback `hw:Loopback,0,0` | Raspotify → Dispotify | Through `loopback_dmix`; `multi` only works when both slaves are dmix with identical params |
| BT chip (`hci0`) | BT receiver, watchdog, btstatus, wizlight (reads), Wi-Fi | Anything that restarts `bluetooth` may trigger reconnect logic in wizlight/chime. The watchdog reloads `hci_uart` and restarts `bluetooth`, `bluealsa`, `bluealsa-aplay` |
| Wi-Fi (same chip) | everything networked | Keep power saving off. Heavy Wi-Fi traffic can cause BT dropouts |
| DNS / Pi-hole | whole house + every service needing internet | Units needing DNS at boot: `After=pihole-FTL.service` is not enough (it's `Type=simple`); wait for resolution or retry without a start limit (see `services/dispotify/dispotify.service`) |
| System D-Bus | wizlight, chime, avahi-publish | `DynamicUser=` units **can't** reach the system bus on this Pi → use a real system user (`useradd --system`) |
| RAM (~416 MB) | all | Set `MemoryMax=`; robovac ~90 MB, Pi-hole ~30 MB, wizlight ~26 MB |

## Conventions for a new service

Follow the wizlight/robovac pattern:
- Code in its own folder `services/<name>/` with an `install.sh` run **on the Pi as the regular user**
  (sync with `rsync -a --exclude __pycache__ services/<name>/ pihole.local:<name>/`).
- Install to `/opt/<name>`, config in `/etc/<name>.json`, state via `StateDirectory=` (`/var/lib/<name>`).
- Dedicated system user, hardening (`NoNewPrivileges`, `ProtectSystem=strict`, `ProtectHome`, `PrivateTmp`), `MemoryMax=`.
- Standard library only when possible (no venv); otherwise a venv in `/opt/<name>/venv`.
- Web UI on the next free 808x port (port 80 is the dashboard), `<name>.local` published by a `<name>-mdns` unit + Pi-hole `dns.hosts` entry.
- Log changes to `/etc` in `docs/pi-changes.md` and add the service to this file.
- Add its units (and its URL) to `GROUPS` in `services/dashboard/dashboard.py`, then rerun the dashboard's `install.sh`.

## Working on the Pi safely
- `pkill -f <pattern>` over SSH kills your own SSH session (the pattern is in its command line). Use `systemctl` or `pgrep` + exact PID.
- Don't reboot or restart `pihole-FTL` casually (house DNS). Don't restart `bluetooth` while the user is watching something.
- Snapshot what you change (as done in `/var/tmp/pi-snapshot`) and record it in `docs/pi-changes.md`.

## Security state (known, not fixed)
- `secrets/` in this repo holds the Pi's secrets in clear (user's choice, for rebuilds): the repo must stay private.
  Its only remote is the clone on the Pi itself.
- No web app has a password: anyone on the home Wi-Fi can use them (btstatus can reset Bluetooth, runs as root;
  the dashboard can restart the services listed in its polkit rule, including Pi-hole).
- SSH: `PasswordAuthentication yes`, `PermitRootLogin without-password`. Recommended (not done): password login off, root login `no`.
- Every service listens on IPv6 too and the Pi has a public IPv6; there is no firewall on the Pi (no ufw/nftables).
  Only the B-box IPv6 firewall protects them, and it hasn't been checked.
- Remote access: a Tailscale setup was discussed, **nothing deployed**. Plan if done: no port opened on the B-box,
  `*.home.arpa` names in Pi-hole with Tailscale split DNS (`.local` doesn't work over Tailscale),
  `--advertise-routes=192.168.1.200/32`, ACL limited to the phone, `tailscale serve` only (never `funnel`).
  User wish: a self-built, VPN-only web page to drive the Pi through the Claude API with per-command approval
  (Claude Code itself is too heavy for the Pi's RAM). Not started.

## Deployed copies vs. this repo

Checked 2026-12-09: every installed file (`/opt/*`, units, `/usr/local/sbin/*`) matches the repo, except
comments and paths. The copies on the Pi predate the 2026-11-12 reorganisation into `services/`:
- `~/dispotify.instance` (the bot) is a git checkout at `ad12177` (same code as now), with `bot.py`, `venv/`, `.env`
  and `logs/` at its root, and the installed unit points there. To update it to the new layout: `git pull`, move
  `.env`, `venv/` and `logs/` into `services/dispotify/`, then install `services/dispotify/dispotify.service`
  (its paths already use `~/dispotify.instance/services/dispotify`), `daemon-reload` and restart.
- `~/wizlight`, `~/robovac-src`, `~/dashboard` and `~/bt-setup` are rsync'd copies used to run the installers;
  installed code lives in `/opt/<name>` and `/usr/local/sbin`, so the repo layout doesn't matter to running services.
- `~/dispotify` is the repo's `origin` (the Mac pushes there). It is the only remote: a wiped SD card loses it.
