# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repo is

The code and configuration of every service deployed on the home Raspberry Pi Zero 2 W
(`ssh pihole.local`, 192.168.1.200). The repo is still named "dispotify" for history, but the Discord bot
is only one of the services.

```
services/
  dispotify/   Discord bot streaming Raspotify to a voice channel (has its own CLAUDE.md)
  bluetooth/   Bluetooth receiver for the projector: setup, watchdog, chime, status/ page (bluetooth.local:8081)
  wizlight/    WiZ light control (light.local:8080)
  robovac/     Roborock vacuum web control (vacuum.local:8082)
  dashboard/   Home dashboard: links, Pi health, service status, logs and restarts (dashboard.local:8083)
system/        Shared Pi configuration owned by no single service (/etc/asound.conf, ALSA loopback setup)
docs/
  pi-services.md   Inventory of the Pi: services, ports, shared resources, conventions, known issues
  pi-changes.md    Log of system changes made on the Pi, with revert steps
```

Pi-hole and Raspotify also run on the Pi but are third-party: only their configuration is documented
(in `docs/pi-services.md`), there's no code for them here.

## Before any work on the Pi — read first

**Read [docs/pi-services.md](docs/pi-services.md).** The services share one audio card, one Wi-Fi/Bluetooth
chip, the house's DNS server (Pi-hole) and ~416 MB of RAM, so a change to one can break another.
Then read the README / CLAUDE.md of the service you're working on.

When you deploy or change something on the Pi:
- record system changes (files in `/etc`, packages, units) in `docs/pi-changes.md`, with how to revert;
- update `docs/pi-services.md` (inventory, ports, shared resources).

## Layout rules

- One folder per service in `services/<name>/`, self-contained: code, systemd units, `install.sh` and a README.
  Install scripts locate their files relative to themselves (`$(dirname "$0")`), so they work from any checkout.
- A new service follows the conventions in `docs/pi-services.md` ("Conventions for a new service").
- Configuration shared by several services goes in `system/`, not in a service folder.
- Secrets never go in the repo (`.env` files are git-ignored; the bot's lives in `services/dispotify/.env`).

## Deploying

There's no CI: files are copied to the Pi and installed by each service's `install.sh` (run on the Pi as
the regular user). The repo's `origin` is a clone on the Pi (`ssh://pihole.local/home/acorson/dispotify`).
The Discord bot runs from a separate checkout on the Pi, `~/dispotify.instance` — see
`docs/pi-services.md` for its state and how to update it.
