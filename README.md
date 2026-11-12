# Raspberry Pi home services

Code and configuration of the services running on the home Raspberry Pi Zero 2 W (`pihole.local`).
The repo started as Dispotify, the Discord bot, and now holds everything deployed on the Pi.

| Service | What it does | Where | Docs |
|---|---|---|---|
| Dispotify | Discord bot that streams whatever Raspotify (Spotify Connect) plays into a voice channel | Discord `!join` | [services/dispotify](services/dispotify/README.md) |
| Bluetooth receiver | The Pi is a Bluetooth speaker for the projector, with a watchdog, a connect chime and a status page | http://bluetooth.local:8081 | [services/bluetooth](services/bluetooth/README.md) |
| WiZ light | Light control, auto-on at dusk, dims when the projector connects | http://light.local:8080 | [services/wizlight](services/wizlight/README.md) |
| Roborock vacuum | Vacuum status, map and commands | http://vacuum.local:8082 | [services/robovac](services/robovac/) |
| Dashboard | Links to all of the above, Pi health, every service's state and logs, restart buttons | http://home.local | [services/dashboard](services/dashboard/README.md) |

Also on the Pi (third-party, not in this repo): Pi-hole (DNS/DHCP for the house, admin on http://pihole.local:8084/admin) and Raspotify.

## Layout

```
services/<name>/   one self-contained folder per service (code, systemd units, install.sh, README)
system/            shared Pi configuration (ALSA: /etc/asound.conf, loopback module)
docs/              Pi inventory (pi-services.md) and system change log (pi-changes.md)
```

Before changing anything on the Pi, read [docs/pi-services.md](docs/pi-services.md): the services share the
audio card, the Wi-Fi/Bluetooth chip, the DNS server and ~416 MB of RAM.
