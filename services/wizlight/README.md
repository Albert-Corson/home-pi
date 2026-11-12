# WiZ light control

Controls the WiZ bulb from the Pi, with no WiZ account or cloud (local UDP API on port 38899). The Wiz app on the phone keeps working alongside it.

- **Web app:** `http://light.local:8080` (port 80 belongs to the home dashboard, http://home.local). The name is announced over Bonjour/mDNS by `wizlight-mdns.service` (iPhones and Macs only look up `.local` names that way) and is also a Pi-hole local DNS record for other devices. Both point to the Pi's current address at install time; rerun `install.sh` if the Pi's address changes. On/off, brightness, white temperature, colour, and the status of the automatic turn-on.
- **Automatic turn-on:** when the apartment gets dark, the light turns on in warm white (2700 K) at 100%. It turns on once each time it gets dark, so turning it off by hand sticks. It never turns the light off, and it leaves the light alone if it is already on or the projector is connected.
- **Projector:** when the XGIMI projector connects over Bluetooth and the light is on, it is set to warm white at 10%. A reconnect within 2 minutes of a disconnect (e.g. the Bluetooth watchdog resetting the chip) is ignored.
- **Bulb lookup by MAC:** the bulb is found by broadcast and its address is looked up again whenever it stops answering, so a new DHCP address doesn't matter.

## How "dark" is decided

Every 30 minutes the Pi downloads a 15-minute forecast of solar radiation from [Open-Meteo](https://open-meteo.com) (free, no key). This value combines the sun's height (time of day, season) and the cloud cover, which together decide how much daylight comes through the windows. Without a forecast (no internet), a clear-sky estimate from the sun's position is used.

- It is **dark** when the radiation drops below the threshold (default 50 W/m²), and stays dark until it rises above 1.5× the threshold, so passing clouds don't toggle it.
- The light only turns on automatically between the active hours (default 07:00–23:00). Arriving at 07:00 while it's still dark counts as getting dark, so on winter mornings the light turns on at 07:00.

Threshold and hours are set in the web app (Settings). If the light comes on while the room is still bright, lower the threshold; if it comes on too late, raise it.

## Install / update

```bash
# From the Mac
rsync -a --exclude __pycache__ services/wizlight/ pihole.local:wizlight/
# On the Pi
cd ~/wizlight && ./install.sh
```

- Code: `/opt/wizlight`, config: `/etc/wizlight.json` (bulb MAC, location for the weather, port, projector address; restart after editing), state and settings: `/var/lib/wizlight/state.json`.
- Logs: `journalctl -u wizlight -f`
- Standard library only; uses about 20 MB of RAM.
- The web app has no password: anyone on the home network can use it.
