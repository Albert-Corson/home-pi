---
name: pi-health
description: Check the Raspberry Pi's health and diagnose what is wrong. Use when the user asks whether the Pi or a home.local service works, reports something broken (no music, light, Bluetooth, page down), gets a "Home Pi" problem notification, or types /pi-health.
---

# Pi health

Read-only until the cause is known: diagnose before acting (CLAUDE.md).

1. `ssh pihole.local /usr/local/sbin/pi-check`: one line per problem (checks in `services/healthcheck/check.sh`).
   Unreachable → "If the Pi is unreachable" in `CLAUDE.md`.
2. For each problem, gather evidence in one SSH call where possible: `systemctl status <unit>`,
   `journalctl -u <unit> -n 80 --no-pager` (the journal is volatile: about a day, lost on reboot), `free -m`,
   `vcgencmd get_throttled`; the dashboard's `curl -s http://home.local/system/api/state` gives every service's
   state, CPU and RAM at once.
3. Match against what is already known before inventing a cause: "Per-service notes" and "Shared resources" in
   `docs/pi-services.md` (e.g. the Wi-Fi/Bluetooth chip freezing, DNS at boot), then `docs/pi-changes.md` for a
   recent change that could explain it.
4. Report: what is broken, the cause with its evidence, and the fix. A fix that restarts or stops something needs
   the user's yes (say what goes down and for how long), unless it only redeploys a change they asked for. After
   fixing, run `pi-check` again; record a new cause or gotcha in `docs/pi-services.md`.
5. A user-visible symptom `pi-check` did not catch → add a check for it to `services/healthcheck/check.sh`
   (and deploy it), so the timer catches it next time.
