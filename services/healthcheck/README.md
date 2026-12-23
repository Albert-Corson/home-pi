# healthcheck — pi-check

One command that says whether the Pi is healthy: `ssh pihole.local /usr/local/sbin/pi-check` prints `OK` (exit 0)
or one line per problem (exit 1). Claude runs it after every deploy (`/deploy`) and to start a diagnosis
(`/pi-health`); `pi-check.timer` runs it every 5 minutes with `--notify`.

- **Notifications**: through reminders' `/api/notify` (every device that enabled notifications on the Reminders
  page), tapping opens the System page. A problem must be seen on two runs in a row (≥ 5 min) before it notifies,
  so a deploy's restart stays quiet; one notification per change of the problem set, and one "all good again".
  If reminders itself is down nothing can be sent: the timer retries every run, the System page still shows it.
- **Switched-off units** (dashboard on/off, `/var/lib/dashboard/off/`) are not problems: the Discord bot is off.
- **Public IP** (`/etc/home-remote.conf`, services/remote): a change is a problem until the phones' WireGuard apps are
  edited and `home-remote endpoint <new IP>:<port>` is run; the notification gives the new address.
- What it doesn't see: whether the B-box still forwards the tunnel's port (only a phone away from home can tell),
  sound actually reaching the speakers, Bluetooth audio, the bulb and the vacuum answering
  (pages return 200 even when their device is away). A symptom it missed → add a check to `check.sh`.
- Runs as system user `pi-check` (group `video` for `vcgencmd`), state in `/var/lib/pi-check` (`last`: last
  run's problems, `sent`: what was last notified). About 2 s per run on the Zero.
