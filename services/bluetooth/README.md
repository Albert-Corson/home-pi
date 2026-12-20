# Bluetooth receiver (source device audio)

The Pi acts as a Bluetooth speaker (A2DP sink) named "Dispotify": audio from a Bluetooth source device (a TV, a projector, a phone) is played on the wired speakers. Everything day to day — which device is connected, adding a device, choosing which one the Pi calls — is done from the web page at https://home.local/bluetooth/. Install from the repo root, on the Pi:

```bash
# Find the card name of the wired speakers (word after "card N:")
aplay -l

# Install and configure (BlueALSA sink + output to the speakers)
./services/bluetooth/setup.sh <speaker_card> [bluetooth_name]

# The web page (below); pairing can then be done from it
./services/bluetooth/status/install.sh

# Command-line fallback: a 2-minute pairing window, then pick the Pi on the device
./services/bluetooth/pair.sh
```

The Pi is only discoverable during a pairing window; paired devices are trusted and may reconnect by themselves. A short, quiet chime plays on the speakers when a device connects (`dispotify-bt-chime.service`; regenerate the sound with `make_chime.py`). Received audio goes to the `projector_out` ALSA device (`/etc/alsa/conf.d/60-projector.conf`, named after the first source; other services use these names, keep them), which uses `dmix` so it can share the speakers. It is not sent to Discord.

Logs: `journalctl -u bluealsa -u bluealsa-aplay -u btstatus -f`

## Web page

`status/` (`btstatus.service`, port 8081, served by the home.local proxy under `/bluetooth/`, so the page only uses relative URLs; its look and top bar come from the proxy's `/_shared/` files):
- Which device is connected and streaming, audio delay reported by BlueALSA, Bluetooth reception (received vs. expected codec bitrate), dropouts, RSSI/link quality, a 30-minute history and recent events.
- **Target source**: the one device the Pi calls by itself. While it is away the page tries to connect it, every 30 s at first, backing off to every 10 min; not while something is streaming, a pairing window is open or a reset runs. Disconnecting the target by hand pauses this until it comes back or is connected again from the page. Stored in `/var/lib/btstatus/target` (one MAC address; empty = no target).
- **Paired devices**: connect, disconnect, forget (unpair). Nothing is ever forgotten automatically. Speakers declared as Bluetooth outputs in `/etc/asound.conf` (the Edifier, `pcm.bluetooth`) are marked protected and can't be forgotten from the page.
- **Add a device**: opens a 2-minute pairing window (the same as `pair.sh`: discoverable + pairable, PIN-less `bt-agent`), trusts what pairs, and offers to make it the target.
- **Reset** reloads the Bluetooth chip and calls the target back (`dispotify-bt-reset.service`, i.e. `dispotify-bt-watchdog --force`).

Notes (Pi Zero 2 W):
- Wi-Fi and Bluetooth share one chip. With Wi-Fi power saving on, Bluetooth freezes a few seconds into streaming (`dmesg` shows `hci0: command tx timeout`), so the setup script turns it off.
- The chip can still freeze occasionally. The Pi then still shows the source as connected and the source can't reconnect. `dispotify-bt-watchdog.timer` checks the chip every 30 s and reloads `hci_uart` when it stops responding, then calls back the target (or, with no target, the devices that were connected) plus any connected speaker (`journalctl -t dispotify-bt-watchdog`). Manual recovery: `sudo modprobe -r hci_uart && sudo modprobe hci_uart`, then restart `bluetooth bluealsa bluealsa-aplay`.
- Sources are connected in the A2DP source profile only (`bluetoothctl connect <mac> 0000110a-…`): the projector is also a Bluetooth sink and must not be connected as one.
- If the sound becomes choppy, disconnect and reconnect from the source. Keeping the Pi away from the Wi-Fi router helps.

Every system change made by this setup, and how to revert it: [docs/pi-changes.md](../../docs/pi-changes.md).
