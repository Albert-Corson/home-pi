# Changes made on pihole.local — Bluetooth receiver setup (2026-11-01)

Baseline taken at 14:20 CET before any change, final state at 14:33 CET, updated at 14:53 with the
Bluetooth stability fixes (Wi-Fi power saving, larger mixer buffers).
Both snapshots are on the Pi in `/var/tmp/pi-snapshot/{before,after}` (full copy of
`/etc`, `/var/lib/bluetooth`, package list, unit files, rfkill and Bluetooth state).
Every file on `/` modified after the baseline was also swept (`find -newer`) to make
sure nothing is missing below.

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
`/var/tmp/dispotify.service.bak-20261112`. Revert:
`sudo cp /var/tmp/dispotify.service.bak-20261112 /etc/systemd/system/dispotify.service && sudo systemctl daemon-reload`.

## Summary

| Area | Change |
|---|---|
| Packages | `bluez-tools` installed (+25 dependencies), `iw` installed, `bluez` / `libbluetooth3` upgraded `rpt1 → rpt2` |
| `/etc/asound.conf` | USB speaker and Discord loopback now go through `dmix` so Spotify and the projector can play at the same time |
| `/etc/alsa/conf.d/60-projector.conf` | **New** — `projector_dmix` (shared USB speaker) and `projector_out` |
| `/etc/NetworkManager/conf.d/99-wifi-powersave-off.conf` | **New** — Wi-Fi power saving off. With it on, the shared Wi-Fi/Bluetooth chip froze ~1.5 s into A2DP streaming |
| `/etc/bluetooth/main.conf` | Name, loudspeaker class, discoverable timeout, fast connect, re-pairing |
| `/etc/systemd/system/bluealsa-aplay.service.d/dispotify.conf` | **New** — play received Bluetooth audio on `projector_out` |
| `/usr/local/sbin/dispotify-bt-watchdog`, `/etc/systemd/system/dispotify-bt-watchdog.{service,timer}` | **New** (2026-11-02) — every 30 s, reloads `hci_uart` if the Bluetooth chip stops answering, then reconnects the devices that were connected. The chip froze on 2026-11-01 20:00 even with power saving off, leaving the projector unable to reconnect |
| `/usr/local/sbin/dispotify-bt-chime`, `/usr/local/share/dispotify/bt-connect.wav`, `/etc/systemd/system/dispotify-bt-chime.service` | **New** (2026-11-02) — plays a quiet chime on `projector_out` when a Bluetooth device connects |
| `/opt/btstatus/`, `/etc/systemd/system/{btstatus,btstatus-mdns,dispotify-bt-reset}.service` | **New** (2026-11-11) — status page http://bluetooth.local:8081 with a Bluetooth reset button (runs as root, port 8081) |
| Pi-hole `dns.hosts` (`/etc/pihole/pihole.toml`, `/etc/pihole/hosts/custom.list`) | **Added** `192.168.1.200 bluetooth.local` (2026-11-11) |
| `/etc/systemd/user/dbus-org.bluez.obex.service` | **New** symlink, created by the `bluez-obexd` package |
| Bluetooth radio | rfkill soft block removed (was blocked), adapter powered on, alias `Dispotify` |
| Pairings | `XGIMI MoGo 2 Pro` (50:E4:78:60:99:55) paired and trusted (re-paired at 14:46 after the projector forgot it). Existing Edifier pairing untouched |
| `~/bt-setup/` | **New** — copy of the setup/pairing scripts (used to pair new devices) |
| Services | `dispotify-bt-watchdog.timer` and `dispotify-bt-chime.service` enabled (2026-11-02), `btstatus.service` and `btstatus-mdns.service` enabled (2026-11-11). Otherwise no unit enabled/disabled (`bluetooth`, `bluealsa`, `bluealsa-aplay` were already enabled). `bluetooth`, `bluealsa`, `bluealsa-aplay`, `raspotify` were restarted |

## Packages

```diff
- bluez          5.82-1.1+rpt1
+ bluez          5.82-1.1+rpt2
- libbluetooth3  5.82-1.1+rpt1
+ libbluetooth3  5.82-1.1+rpt2
+ bluez-tools    2.0~20170911.0.7cb788c-4+b2   (manual: provides bt-agent for headless pairing)
+ iw             6.9-1+b1                      (manual: used to turn Wi-Fi power saving off)
+ bluez-obexd 5.82-1.1+rpt2
+ dconf-gsettings-backend 0.40.0-5
+ dconf-service 0.40.0-5
+ evolution-data-server-common 3.56.2-0+deb13u1
+ glib-networking 2.80.1-1
+ glib-networking-common 2.80.1-1
+ glib-networking-services 2.80.1-1
+ gsettings-desktop-schemas 48.0-1+rpt1
+ libabsl20240722 20240722.0-4
+ libcamel-1.2-64t64 3.56.2-0+deb13u1
+ libebackend-1.2-11t64 3.56.2-0+deb13u1
+ libebook-1.2-21t64 3.56.2-0+deb13u1
+ libebook-contacts-1.2-4t64 3.56.2-0+deb13u1
+ libedata-book-1.2-27t64 3.56.2-0+deb13u1
+ libedataserver-1.2-27t64 3.56.2-0+deb13u1
+ libjson-glib-1.0-0 1.10.6+ds-2
+ libjson-glib-1.0-common 1.10.6+ds-2
+ libphonenumber8 8.13.51+ds-4.2
+ libprotobuf32t64 3.21.12-11+deb13u1
+ libproxy1v5 0.5.9-1
+ libsecret-1-0 0.21.7-1
+ libsecret-common 0.21.7-1
+ libsoup-3.0-0 3.6.5-3
+ libsoup-3.0-common 3.6.5-3
```

`alsa-utils` (already installed) is now marked as manually installed. Disk use: +38 MB.
The dependencies are pulled in by `bluez-tools → bluez-obexd`; nothing runs from them
except the OBEX user service, which only starts on demand.

## Config files

```diff
--- a/etc/asound.conf
+++ b/etc/asound.conf
@@ -26,11 +26,8 @@
 # Define the USB audio output
 pcm.usb_speaker {
     type plug
-    slave.pcm {
-        type hw
-        card Audio  # Change this to your USB card number from aplay -l
-        device 0
-    }
+    # Shared with the Bluetooth receiver (projector_dmix in /etc/alsa/conf.d/60-projector.conf)
+    slave.pcm "projector_dmix"
     hint {
         show on
         description "USB Audio Speaker"
@@ -48,6 +45,22 @@
     }
 }
 
+# Shared (dmix) loopback output, so multi_output can mix with projector_dmix.
+# ALSA multi only works here when both slaves are dmix with identical params.
+pcm.loopback_dmix {
+    type dmix
+    ipc_key 4243
+    ipc_perm 0666
+    slave {
+        pcm "hw:Loopback,0,0"
+        rate 48000
+        channels 2
+        format S16_LE
+        period_size 1024
+        buffer_size 8192
+    }
+}
+
 # Define capture device with automatic rate conversion
 # Raspotify outputs 44.1kHz, but Discord needs 48kHz
 # This device captures from loopback and resamples to 48kHz
@@ -75,14 +88,14 @@
         slaves {
             # Bluetooth audio via BlueALSA
             a {
-                pcm "usb_speaker"
+                pcm "projector_dmix"  # USB speaker, shared with the Bluetooth receiver
                 channels 2
             }
 
 
             # Loopback for Discord bot capture
              b {
-                pcm "loopback"
+                pcm "loopback_dmix"
                 channels 2
             }
         }
--- a/etc/bluetooth/main.conf
+++ b/etc/bluetooth/main.conf
@@ -3,16 +3,16 @@
-#Name = BlueZ
+Name = Dispotify
 
-#Class = 0x000100
+Class = 0x200414
 
-#DiscoverableTimeout = 0
+DiscoverableTimeout = 180
@@ -68,7 +68,7 @@
-#FastConnectable = false
+FastConnectable = true
@@ -101,7 +101,7 @@
-#JustWorksRepairing = never
+JustWorksRepairing = always
--- /dev/null
+++ b/etc/alsa/conf.d/60-projector.conf
@@ -0,0 +1,32 @@
+# ALSA output for the Bluetooth receiver (video projector audio)
+# Installed to /etc/alsa/conf.d/60-projector.conf by services/bluetooth/setup.sh
+#
+# bluealsa-aplay plays incoming A2DP audio to "projector_out", which mixes
+# (dmix) into the wired speakers. Using dmix lets other programs opening
+# "projector_dmix" share the speakers instead of failing with "device busy".
+#
+# Audio is replaced by the ALSA card name of the wired speakers
+# (see `aplay -l`, e.g. "Headphones", "Device", "sndrpihifiberry").
+
+pcm.projector_dmix {
+    type dmix
+    ipc_key 4242
+    ipc_perm 0666          # bluealsa-aplay runs as its own user
+    slave {
+        pcm "hw:Audio,0"
+        rate 48000
+        channels 2
+        format S16_LE
+        period_size 1024
+        buffer_size 8192   # ~170ms, absorbs Bluetooth retransmission gaps
+    }
+}
+
+pcm.projector_out {
+    type plug              # resamples 44.1kHz Bluetooth streams to 48kHz
+    slave.pcm "projector_dmix"
+    hint {
+        show on
+        description "Wired speakers (Bluetooth receiver output)"
+    }
+}
--- /dev/null
+++ b/etc/systemd/system/bluealsa-aplay.service.d/dispotify.conf
@@ -0,0 +1,3 @@
+[Service]
+ExecStart=
+ExecStart=/usr/bin/bluealsa-aplay -S --pcm=projector_out
--- /dev/null
+++ b/etc/NetworkManager/conf.d/99-wifi-powersave-off.conf
@@ -0,0 +1,3 @@
+# Dispotify: Wi-Fi power saving makes the Pi Zero 2 W Bluetooth chip freeze during A2DP streaming
+[connection]
+wifi.powersave = 2
--- /dev/null
+++ b/etc/systemd/user/dbus-org.bluez.obex.service
+-> /usr/lib/systemd/user/obex.service   (symlink, from bluez-obexd package)
--- /dev/null
+++ b/usr/local/sbin/dispotify-bt-watchdog
+(copy of services/bluetooth/watchdog.sh)
--- /dev/null
+++ b/etc/systemd/system/dispotify-bt-watchdog.service
+(copy of services/bluetooth/dispotify-bt-watchdog.service)
--- /dev/null
+++ b/etc/systemd/system/dispotify-bt-watchdog.timer
+(copy of services/bluetooth/dispotify-bt-watchdog.timer)
--- /dev/null
+++ b/etc/systemd/system/timers.target.wants/dispotify-bt-watchdog.timer
+-> /etc/systemd/system/dispotify-bt-watchdog.timer   (symlink, systemctl enable)
--- /dev/null
+++ b/usr/local/sbin/dispotify-bt-chime
+(copy of services/bluetooth/chime.sh)
--- /dev/null
+++ b/usr/local/share/dispotify/bt-connect.wav
+(generated by services/bluetooth/make_chime.py)
--- /dev/null
+++ b/etc/systemd/system/dispotify-bt-chime.service
+(copy of services/bluetooth/dispotify-bt-chime.service)
--- /dev/null
+++ b/etc/systemd/system/multi-user.target.wants/dispotify-bt-chime.service
+-> /etc/systemd/system/dispotify-bt-chime.service   (symlink, systemctl enable)
```

## Bluetooth state (`/var/lib/bluetooth`, `/var/lib/systemd/rfkill`)

`/var/lib/systemd/rfkill/platform-soc-amba-3f201000.serial:bluetooth` now holds `0` (unblocked).
This file was not in the baseline copy, but `rfkill list` showed Bluetooth soft-blocked before.

```diff
--- a/var/lib/bluetooth/B8:27:EB:21:DF:0E/settings
+++ b/var/lib/bluetooth/B8:27:EB:21:DF:0E/settings
+[General]
+Discoverable=false
+DiscoverableTimeout=600
+Alias=Dispotify
+++ b/var/lib/bluetooth/B8:27:EB:21:DF:0E/50:E4:78:60:99:55/info        (new: XGIMI pairing, Trusted=true, link keys)
+++ b/var/lib/bluetooth/B8:27:EB:21:DF:0E/50:E4:78:60:99:55/attributes  (new)
+++ b/var/lib/bluetooth/B8:27:EB:21:DF:0E/cache/50:E4:78:60:99:55       (new)
```

`64:68:76:03:A5:7F/info` (Edifier) has a new mtime but identical content
(bluetoothd rewrites it on start).

Adapter, before → after:

```diff
-Alias: pihole           Class: 0x000000  Powered: no   PowerState: off-blocked
+Alias: Dispotify        Class: 0x4c0414  Powered: yes  PowerState: on
```

Also new: `/var/lib/bluealsa/50:E4:78:60:99:55` (BlueALSA remembers the projector's volume).

## Debug captures (safe to delete)

`/var/tmp/btmon.snoop`, `/var/tmp/btmon.log`, `/var/tmp/btmon2.snoop`: Bluetooth packet
captures used to find the chip freeze and the radio gaps. `btmon2` stops on its own at ~15:04.

## Runtime-only actions (nothing persisted)

- The Bluetooth chip froze twice (14:38 and 14:46, `hci0: command tx timeout`) and was
  reset by reloading the `hci_uart` driver. The cause was Wi-Fi power saving, now off.
- `bluetooth`, `bluealsa`, `bluealsa-aplay` and `raspotify` were restarted several times.
- Two tests ran from `/run/systemd/system/*.service.d/` (player buffer times, `--sbc-quality=medium`).
  Neither helped and both were removed; the `bluealsa` process running right now was started
  with `--sbc-quality=medium` (no effect when receiving) until its next restart.

## Other files touched (bookkeeping only)

Package manager and caches: `/var/lib/dpkg/{status,status-old,info/*.list,…}`,
`/var/lib/apt/extended_states`, `/var/cache/apt/*.bin`, `/var/cache/ldconfig/aux-cache`,
`/etc/ld.so.cache`, `/var/cache/man/index.db`,
`/usr/lib/aarch64-linux-gnu/gio/modules/giomodule.cache`,
`/usr/share/glib-2.0/schemas/gschemas.compiled`,
`/var/lib/systemd/deb-systemd-{helper,user-helper}-enabled/*` (package postinst).

Not caused by this work: `/etc/pihole/pihole-FTL.db-{shm,wal}` (Pi-hole's live DB),
`/var/lib/systemd/timesync/clock`.

## Reverting

```bash
sudo systemctl disable --now btstatus.service btstatus-mdns.service
sudo rm -r /opt/btstatus /etc/systemd/system/{btstatus,btstatus-mdns,dispotify-bt-reset}.service
sudo pihole-FTL --config dns.hosts '["192.168.1.254 mabbox.bytel.fr", "192.168.1.200 light.local"]'
sudo systemctl disable --now dispotify-bt-chime.service
sudo rm -r /usr/local/sbin/dispotify-bt-chime /usr/local/share/dispotify /etc/systemd/system/dispotify-bt-chime.service
sudo systemctl disable --now dispotify-bt-watchdog.timer
sudo rm /usr/local/sbin/dispotify-bt-watchdog /etc/systemd/system/dispotify-bt-watchdog.{service,timer}
sudo cp /var/tmp/pi-snapshot/before/etc/asound.conf /etc/asound.conf
sudo cp /var/tmp/pi-snapshot/before/etc/bluetooth/main.conf /etc/bluetooth/main.conf
sudo rm -r /etc/alsa/conf.d/60-projector.conf /etc/systemd/system/bluealsa-aplay.service.d
sudo rm /etc/NetworkManager/conf.d/99-wifi-powersave-off.conf && sudo nmcli general reload conf
bluetoothctl remove 50:E4:78:60:99:55
sudo apt-get purge bluez-tools iw && sudo apt-get autoremove
sudo rfkill block bluetooth
sudo systemctl daemon-reload && sudo systemctl restart bluetooth bluealsa bluealsa-aplay raspotify
rm -r ~/bt-setup
sudo rm /var/tmp/btmon*
```
