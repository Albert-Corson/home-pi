# System dashboard

The technical page of **http://home.local/system/** (served by nginx, see `services/home/`; the home page `/`
holds the everyday controls).

- **Pi health**: CPU, load, memory, swap (zram), temperature and throttling (`vcgencmd`), storage, Wi-Fi signal,
  with a 30-minute history.
- **Services**, grouped by app: state, uptime, CPU, RAM / `MemoryMax`, swapped memory, automatic restarts,
  the last journal lines, and a **Restart** button. The Bluetooth group also has **Reset Bluetooth**
  (`dispotify-bt-reset.service`, the same as the button on the Bluetooth status page).
- **Processes**: the top processes by CPU or memory, with the service they belong to.

The page refreshes every 5 s while it's open. Services and processes are only sampled while someone is looking
(the Pi health history is always recorded, every 10 s).

## How restarts are allowed

The service runs as the unprivileged system user `dashboard`. `systemctl restart` goes through polkit, and
`/etc/polkit-1/rules.d/50-dashboard.rules` allows that user to restart exactly the units marked restartable in
`GROUPS` (in `dashboard.py`) and to start `dispotify-bt-reset.service` — nothing else. The rule is generated
from `GROUPS` by `python3 dashboard.py --polkit-rules`, so the code and the rule can't drift apart.

Not restartable from here on purpose: `bluetooth`, `bluealsa`, `bluealsa-aplay` (use **Reset Bluetooth**,
which restarts them in the right order and reconnects the Bluetooth source device), and `ssh`.

**On/off switch** (units marked `SWITCH` in `GROUPS`, today only the Discord bot): **Turn off** writes
`/var/lib/dashboard/off/<unit>` (the service's `StateDirectory`) and stops the unit; the unit has
`ConditionPathExists=!/var/lib/dashboard/off/<unit>`, so it stays off after a reboot. **Turn on** removes the file and
starts it. The polkit rule allows `start`/`stop` for those units. A new switchable unit needs the same `Condition` line.

Restarts that affect other people ask for confirmation with a warning (Pi-hole cuts DNS for devices using it,
Raspotify stops the music, the bot leaves the voice channel).

## Adding a service

Add it to `GROUPS` in `dashboard.py` (unit, whether it can be restarted, an optional warning), then rerun `./install.sh` on the Pi so the polkit rule is regenerated.

## Install / update

See Deploying in the root `CLAUDE.md` (installer: `services/dashboard/install.sh`).

- Code: `/opt/dashboard`. No configuration or state files.
- Logs: `journalctl -u dashboard -f`
- Standard library only; about 20 MB of RAM (`MemoryMax=40M`).
- Port 8083, behind nginx (it had port 80 itself until 2026-12-19). Uses the shared look (`/_shared/`), and
  relative URLs like every app behind the proxy.
- Groups `systemd-journal` (read the logs) and `video` (`vcgencmd`).
- Listens on IPv4 only (also reachable directly on :8083). No password: anyone on the home network can restart the listed services.
- The journal on this Pi is kept in memory with a small size cap, so logs only go back about a day.
