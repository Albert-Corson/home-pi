# WiZ light control

Controls the WiZ bulb from the Pi, with no WiZ account or cloud (local UDP API on port 38899). The Wiz app on the phone keeps working alongside it.

- **Web app:** `https://home.local/light/` (the home page's reverse proxy forwards it to port 8080, so the page only uses relative URLs, plus the shared `/_shared/home.css` and `nav.js` served by the proxy). On/off, brightness, white temperature, colour, the automatic turn-on and the Bluetooth device.
- **Automatic turn-on:** when the apartment gets dark and someone is home, the light turns on in warm white (2700 K), at the brightness set in the web app (Settings, default 100%). If nobody is home, it turns on when someone comes back (while it's still dark). It acts once each time, so turning it off by hand sticks. It never turns the light off, and it leaves the light alone if it is already on or the Bluetooth device is connected.
- **Presence:** someone is home when one of the phones listed in the web app (Phones) was seen on the Wi-Fi in the last 15 minutes. With no phone listed, it acts as if someone is always home.
- **Bluetooth device** (optional, card "Bluetooth device" in the web app): when the chosen device (one of those paired with the Pi, e.g. a TV) connects to the Pi and the light is on, it is set to warm white at the chosen brightness (default 10%); while it stays connected, the automatic turn-on leaves the light alone. A reconnect within 2 minutes of a disconnect (e.g. the Bluetooth watchdog resetting the chip) is ignored, and so is a device already connected when it is chosen or when wizlight starts. Switched off, wizlight doesn't watch Bluetooth at all. Changes apply at once, no restart.
- **Bulb lookup by MAC:** the bulb is found by broadcast and its address is looked up again whenever it stops answering, so a new DHCP address doesn't matter.

## How "dark" is decided

Every 30 minutes the Pi downloads a 15-minute forecast of solar radiation from [Open-Meteo](https://open-meteo.com) (free, no key). This value combines the sun's height (time of day, season) and the cloud cover, which together decide how much daylight comes through the windows. Without a forecast (no internet), a clear-sky estimate from the sun's position is used.

- It is **dark** when the radiation drops below the threshold (default 50 W/m²), and stays dark until it rises above 1.5× the threshold, so passing clouds don't toggle it.
- The light only turns on automatically between the active hours (default 07:00–23:00). Arriving at 07:00 while it's still dark counts as getting dark, so on winter mornings the light turns on at 07:00.

Threshold, hours and brightness are set in the web app (Settings). If the light comes on while the room is still bright, lower the threshold; if it comes on too late, raise it.

## How presence is detected

Every 30 s the Pi checks each listed phone by its Wi-Fi (MAC) address:

1. If the kernel's ARP table already shows it `REACHABLE`, it was just active (e.g. a DNS query to Pi-hole).
2. Otherwise the Pi sends an empty UDP packet to its last known address. The kernel then re-checks that address with a **unicast** ARP request about 5 s later; if the phone answers, it's home. A locked iPhone answers unicast ARP but ignores ping and broadcast ARP (`arping`), which is why `arping` isn't used.
3. If it still isn't found, at most every 5 minutes the Pi probes the whole 192.168.1.x network, in case the phone got a new address.

A phone counts as gone only after 15 minutes without an answer (`away_after_minutes` in `/etc/wizlight.json`), so short sleeps don't count as leaving. Arrivals and departures are listed under Recent activity.

Limits:
- The iPhone's "Private Wi-Fi Address" must be **Fixed** (Settings → Wi-Fi → ⓘ), not **Rotating**, or its address changes and it looks gone.
- A phone that is off or in airplane mode counts as away, and so does a phone whose owner is home but whose battery died.
- If a phone stays silent for more than 15 minutes while its owner is home, its next answer looks like an arrival and can turn the light on. Raise `away_after_minutes` if that happens.

## Install / update

See Deploying in the root `CLAUDE.md` (installer: `services/wizlight/install.sh`).

- Code: `/opt/wizlight`, config: `/etc/wizlight.json` (bulb MAC, location for the weather, port, `away_after_minutes`; restart after editing). Everything set in the web app (schedule, phones, Bluetooth device) is in `/var/lib/wizlight/state.json`. A `projector` key left in `/etc/wizlight.json` (the Bluetooth device before 2026-12-19) is only read as the initial device when `state.json` has none.
- Logs: `journalctl -u wizlight -f`
- Standard library only; uses about 20 MB of RAM.
- The web app has no password: anyone on the home network can use it.
