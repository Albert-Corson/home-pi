# Reminders (Web Push notifications)

**https://home.local/reminders/**: reminders (text, date, time, once / every day / every week) sent as
notifications to every device that turned them on. Also the way for the Pi's services to notify the household
(`/api/notify`, below).

## Using it

1. Once per device: **http://home.local/setup/** (trust the Home Pi CA, re-add the web app from https). The rest
   of the web app also works over plain http (guests), without notifications.
   Gotcha (seen 2026-12-20): a Home Screen icon added from **http://** opens the http origin, where iOS reports
   notifications as refused and the app isn't listed in Settings → Notifications. Delete it and re-add the app
   from **https://home.local**. `journalctl -u reminders | grep diag` shows what each device's page sees
   (protocol, standalone, permission).
2. On iPhone/iPad, open the **Home Screen app** (not a Safari tab), go to Reminders, set the device's name, tap
   **Enable notifications** and allow them. On the Mac, Safari (tab or Dock app) works.
3. **Send a test** checks the whole chain for that device.

Every reminder goes to every enabled device. Times are Paris wall-clock times (a daily 08:00 stays at 08:00
across daylight saving changes).

## How it works

- `reminders.py` (standard library + Debian's `python3-cryptography`), user `reminders`, `127.0.0.1:8087` only,
  behind nginx at `/reminders/`. State in `/var/lib/reminders/`: `data.json` (reminders, devices) and
  `vapid.pem`, the VAPID key the devices' subscriptions are tied to: **both are in `secrets.tar.age`**
  (`system/backup.sh`). A new key = every device must enable notifications again.
- `webpush.py`: VAPID (RFC 8292, ES256 JWT) and aes128gcm encryption (RFC 8291) by hand, since Debian has no
  `pywebpush`; checked against RFC 8291's worked example. Sends straight to Apple's / Google's / Mozilla's push
  service; endpoints on other hosts are refused (the Pi would POST to them).
- `static/sw.js` is served by nginx at **`/sw.js`** (root scope, so it covers every page of the web app). It only
  shows notifications and opens the page on a tap; no caching.
- Scheduler: sends what is due, then moves a repeating reminder to its next time. Due while the service was down:
  sent late if under 1 h late, else marked **missed** (repeating ones: only the latest occurrence counts). If no
  device can be reached (network down at boot), it retries every 30 s for that hour. The push service answering
  404/410 removes that device (app deleted, permission withdrawn). The page keeps the last 20 past reminders.
- ~25 MB RAM (`MemoryMax=50M`).

### `/api/notify` for other services

```bash
curl -s -X POST http://127.0.0.1:8087/api/notify -H 'Content-Type: application/json' \
     -d '{"title": "Vacuum stuck", "body": "Robbie needs help", "url": "/vacuum/"}'
```

Sends at once to every device; `url` is opened on a tap. Only from the Pi itself: refused through nginx (404 there,
and the service rejects any request carrying `X-Forwarded-For`). No service uses it yet.

## Gotchas

- **iOS delivers Web Push only to a Home Screen web app opened from https** (iOS 16.4+), with permission given
  from a tap. In a Safari tab the page explains this instead of offering the button.
- Permission and subscription are **per device and per web app**: re-adding the Home Screen app, or moving it
  from http to https, needs notifications enabled again (the old entry disappears from Devices at the first
  push, when Apple answers 410).
- The VAPID `sub` claim is `mailto:home-pi@example.com` (`VAPID_SUBJECT` in the unit to change it). If Apple
  answers **403 BadJwtToken** (shown as the device's last error), that claim is the first suspect.
- iOS shows nothing for a push that doesn't display a notification and may revoke the subscription: `sw.js`
  always shows one.
- No password, like every app here: anyone on the Wi-Fi can add reminders or register a device.
