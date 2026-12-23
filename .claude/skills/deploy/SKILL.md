---
name: deploy
description: Deploy committed home-pi work to the Raspberry Pi and prove it works. Use whenever a change to this repo is ready to go live on the Pi (after editing a service, a page, system config), or when the user types /deploy, optionally with a service name.
---

# Deploy to the Pi

Deploying a change the user asked for needs no approval (CLAUDE.md); anything else that restarts a service does.

1. **Commit only this work.** Other sessions may have uncommitted edits in this checkout: `git status`, then
   `git add <your files>` by path, never `-A`. The pre-commit hook (`.githooks`) refuses secrets in clear and
   system files (units, installers, `.conf`, `system/`) without a `docs/pi-changes.md` entry: write the entry,
   don't bypass it (`PI_CHANGES_SKIP=1` only when the commit changes nothing on the Pi).
2. **Push both remotes**: `git push origin master && git push pi master`. Rejected → `git pull --rebase origin master`,
   then push again.
3. **Update the Pi's checkout**: `ssh pihole.local 'git -C ~/home-pi pull --ff-only'`.
4. **Install what changed**, from `~/home-pi` on the Pi, for each folder the commits touched:
   `services/<name>/install.sh`; Bluetooth page `services/bluetooth/status/install.sh`, Bluetooth stack
   `services/bluetooth/setup.sh`; `system/install.sh`, `system/slim.sh`, `system/pihole.sh` for `system/`.
   Dispotify updates: `sudo systemctl restart dispotify` (only if it is not switched off). A new or renamed unit
   or page also goes into `services/healthcheck/check.sh` and `services/dashboard/dashboard.py` (`GROUPS`).
5. **Prove it**: `ssh pihole.local /usr/local/sbin/pi-check` must print `OK` (the checks are in
   `services/healthcheck/check.sh`; if that file changed, rerun its `install.sh` first). Then check the change
   itself, by its effect: `curl` the page or API it changed, read the unit's journal for its startup lines. A
   problem → diagnose and fix before reporting, never report "deployed" on a red check.
6. **Backup** if the change touched what `secrets.tar.age` holds (Wi-Fi, pairings, tokens, Pi-hole settings,
   CA, reminders, WireGuard phones): `./system/backup.sh`, commit `secrets.tar.age`, push.
7. **Report** in a line or two: what changed, what restarted (and for how long it was down), the check result.
