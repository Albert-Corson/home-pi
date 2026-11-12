# Home dashboard

One page for the whole Pi: **http://home.local**

- **Links** to the web apps: Pi-hole admin (`pihole.local:8084/admin`), Bluetooth status, WiZ light, vacuum.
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
which restarts them in the right order and reconnects the projector), and `ssh`.

Restarts that affect other people ask for confirmation with a warning (Pi-hole cuts DNS for the house,
Raspotify stops the music, the bot leaves the voice channel).

## Adding a service

Add it to `GROUPS` in `dashboard.py` (unit, whether it can be restarted, an optional warning), then rerun
`./install.sh` on the Pi so the polkit rule is regenerated.

## Install / update

```bash
# From the Mac, at the repo root
rsync -a --exclude __pycache__ services/dashboard/ pihole.local:dashboard/
# On the Pi
cd ~/dashboard && ./install.sh
```

- Code: `/opt/dashboard`. No configuration or state files.
- Logs: `journalctl -u dashboard -f`
- Standard library only; about 20 MB of RAM (`MemoryMax=40M`).
- Port 80 as a non-root user via `AmbientCapabilities=CAP_NET_BIND_SERVICE`. Pi-hole's web server was moved off
  port 80 to make room (admin on 8084, HTTPS still on 443).
- Groups `systemd-journal` (read the logs) and `video` (`vcgencmd`).
- Listens on IPv4 only. No password: anyone on the home network can restart the listed services.
- The journal on this Pi is kept in memory with a small size cap, so logs only go back about a day.
