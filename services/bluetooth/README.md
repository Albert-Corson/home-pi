# Bluetooth receiver (projector audio)

The Pi acts as a Bluetooth speaker (A2DP sink) named "Dispotify": audio from a Bluetooth source such as the video projector is played on the wired speakers. Run the scripts from the repo root, on the Pi.

```bash
# Find the card name of the wired speakers (word after "card N:")
aplay -l

# Install and configure (BlueALSA sink + output to the speakers)
./services/bluetooth/setup.sh <speaker_card> [bluetooth_name]

# Open a 2-minute pairing window, then pick the Pi in the projector's Bluetooth menu
./services/bluetooth/pair.sh
```

The Pi is only discoverable during the pairing window; paired devices are trusted and reconnect automatically. A short, quiet chime plays on the speakers when a device connects (`dispotify-bt-chime.service`; regenerate the sound with `make_chime.py`). Received audio goes to the `projector_out` ALSA device (`/etc/alsa/conf.d/60-projector.conf`), which uses `dmix` so it can share the speakers. It is not sent to Discord.

Logs: `journalctl -u bluealsa -u bluealsa-aplay -f`

## Status page

```bash
./services/bluetooth/status/install.sh [hostname]   # default: bluetooth.local
```

Serves http://bluetooth.local:8081 (`status/`, `btstatus.service`): projector connection, audio delay reported by BlueALSA, Bluetooth reception (received vs. expected codec bitrate), dropouts, RSSI/link quality, a 30-minute history and recent events. Its **reset** button reloads the Bluetooth chip and calls the projector back (`dispotify-bt-reset.service`, i.e. `dispotify-bt-watchdog --force`). The name is added to Pi-hole's local DNS and announced over mDNS (`btstatus-mdns.service`) for Apple devices.

Notes (Pi Zero 2 W):
- Wi-Fi and Bluetooth share one chip. With Wi-Fi power saving on, Bluetooth freezes a few seconds into streaming (`dmesg` shows `hci0: command tx timeout`), so the setup script turns it off.
- The chip can still freeze occasionally. The Pi then still shows the projector as connected and the projector can't reconnect. `dispotify-bt-watchdog.timer` checks the chip every 30 s and reloads `hci_uart` when it stops responding, then reconnects the devices that were connected (`journalctl -t dispotify-bt-watchdog`). Sources only reconnect by themselves at power-on, so without this a mid-session freeze needs a manual reconnect. Manual recovery: `sudo modprobe -r hci_uart && sudo modprobe hci_uart`, then restart `bluetooth bluealsa bluealsa-aplay`.
- A paired source such as a projector reconnects by itself when it powers on.
- If the sound becomes choppy, disconnect and reconnect from the source. Keeping the Pi away from the Wi-Fi router helps.

## Files

| File | Installed as |
|---|---|
| `setup.sh` | Installs everything below except the status page |
| `pair.sh` | Opens a pairing window (run by hand) |
| `alsa-projector.conf` | `/etc/alsa/conf.d/60-projector.conf` |
| `watchdog.sh`, `dispotify-bt-watchdog.{service,timer}` | `/usr/local/sbin/dispotify-bt-watchdog`, `/etc/systemd/system/` |
| `chime.sh`, `make_chime.py`, `dispotify-bt-chime.service` | `/usr/local/sbin/dispotify-bt-chime`, `/usr/local/share/dispotify/bt-connect.wav`, `/etc/systemd/system/` |
| `status/` (`btstatus.py`, `index.html`, `install.sh`, units) | `/opt/btstatus/`, `/etc/systemd/system/{btstatus,btstatus-mdns,dispotify-bt-reset}.service` |

Every system change made by this setup, and how to revert it: [docs/pi-changes.md](../../docs/pi-changes.md).
