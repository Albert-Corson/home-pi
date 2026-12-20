# Lists and reminders (Web Push notifications)

**https://home.local/reminders/**: the household's lists (Shopping, Chores, any list you add). An item can get a
**lifetime** (milk: 1 week) or a **date** (dentist: Tuesday 18:00), and optionally a notification when it
expires, sent to every device that turned notifications on. Also the way for the Pi's services to notify the
household (`/api/notify`, below). Recipes and other kinds of lists are planned on the same base (`kind` below).

## Using it

- The page opens on a list: switcher at the top (tap **+** for a new list), the items, and an add field at the
  bottom (Enter adds and keeps the keyboard up). The ⏱ button next to it, or a tap on an item, opens the editor:
  list, **No date / Lifetime / Date**, notification on or off.
- **Checking an item** (the circle): an item with a lifetime restarts it from today and stays; any other item
  (no date, or a one-off date) leaves the list. Both can be undone from the toast for a few seconds (the Pi keeps
  the undo 15 min, in memory).
- Order: what needs doing on top (expired/overdue and due today, oldest first), then the undated items in the
  order they were added, then **Later**: items due after today (lifetimes still running), soonest first.
- Everything else is under the **⚙** (top right): this device's notifications, the devices, the lists (rename,
  reorder, delete), past notifications. The main view only shows a one-line hint when some item notifies and
  this device doesn't get notifications.

### Notifications on a device

1. Once per device: **http://home.local/setup/** (trust the Home Pi CA, re-add the web app from https). The rest
   of the web app also works over plain http (guests), without notifications.
   Gotcha (seen 2026-12-20): a Home Screen icon added from **http://** opens the http origin, where iOS reports
   notifications as refused and the app isn't listed in Settings → Notifications. Delete it and re-add the app
   from **https://home.local**. `journalctl -u reminders | grep diag` shows what each device's page sees
   (protocol, standalone, permission).
2. On iPhone/iPad, open the **Home Screen app** (not a Safari tab), go to the lists, ⚙, set the device's name,
   tap **Enable notifications** and allow them. On the Mac, Safari (tab or Dock app) works.
3. **Send a test** checks the whole chain for that device.

Every notification goes to every enabled device; a tap opens the item's list (`/reminders/#list=<id>`).

## Data model (`/var/lib/reminders/data.json`, version 2)

```
{"version": 2,
 "lists": [{"id", "name", "kind": "list", "created"}],          kind: room for recipes etc. later
 "items": [{"id", "list", "text", "created",
            "life": {"n", "unit": "d|w|m"} | null,  "since", "time",   lifetime: since = last check
            "due": "YYYY-MM-DDTHH:MM" | null,       the expiry: the one-off date, or computed for a lifetime
            "remind": bool, "notified": <due already handled> | null, "last": {"at", "state", "delivered"}}],
 "history": [{"at", "text", "list", "state": "sent|missed", "delivered"}],   last 30, for ⚙
 "subscriptions": [{"id", "label", "endpoint", "keys", "created", "last_ok", "last_error"}]}
```

- A lifetime counts **days**, not hours: it expires on its last day (start date + n days/weeks/months; a month
  keeps the day of the month, clamped: 31 Jan + 1 month = 28 Feb) at `time` (default 09:00, set next to the
  notification switch). So "every 7 days" checked Sunday night expires next Sunday at 09:00.
- **Once per expiry**: `notified` holds the `due` already notified (or missed). Checking a lifetime item moves its
  `due`, so the next expiry notifies again; an unchecked expired item doesn't notify again. A date or start date
  set in the past, or the bell turned on after the due time, marks it handled at once (shown overdue, never a
  late notification).
- Version 1 (until 2026-12-20: `{"reminders", "subscriptions"}`) is migrated when the service starts: devices
  kept, upcoming one-off reminders → dated items, daily/weekly ones → lifetime items of 1 d / 7 d (same time of
  day), all notifying, in a "Reminders" list; sent/missed ones → history. The old file is kept as
  `data.v1.json` next to it: **to roll back the code, put it back as `data.json`** (v2 changes made since are lost).

## How it works

- `reminders.py` (standard library + Debian's `python3-cryptography`), user `reminders`, `127.0.0.1:8087` only,
  behind nginx at `/reminders/`. API in the module docstring. State in `/var/lib/reminders/`: `data.json` and
  `vapid.pem`, the VAPID key the devices' subscriptions are tied to: **both are in `secrets.tar.age`**
  (`system/backup.sh`). A new key = every device must enable notifications again.
- `webpush.py`: VAPID (RFC 8292, ES256 JWT) and aes128gcm encryption (RFC 8291) by hand, since Debian has no
  `pywebpush`; checked against RFC 8291's worked example. Sends straight to Apple's / Google's / Mozilla's push
  service; endpoints on other hosts are refused (the Pi would POST to them).
- `static/sw.js` is served by nginx at **`/sw.js`** (root scope, so it covers every page of the web app). It only
  shows notifications and opens the page on a tap (in a top-level window, not a page's iframe); no caching.
- Scheduler: sends what is due. Due while the service was down: sent late if under 1 h late, else recorded as
  **missed**. If no device can be reached (network down at boot), it retries every 30 s for that hour. The push
  service answering 404/410 removes that device (app deleted, permission withdrawn).
- The page updates at once and sends the change after (an error toast and a reload of the Pi's state if the Pi
  doesn't answer); it reloads the state every 30 s while visible.
- ~12 MB RAM (`MemoryMax=50M`).

### `/api/notify` for other services

```bash
curl -s -X POST http://127.0.0.1:8087/api/notify -H 'Content-Type: application/json' \
     -d '{"title": "Vacuum stuck", "body": "Robbie needs help", "url": "/vacuum/"}'
```

Sends at once to every device; `url` is opened on a tap. Only from the Pi itself: refused through nginx (404 there,
and the service rejects any request carrying `X-Forwarded-For`). No service uses it yet.

## Gotchas

- **iOS delivers Web Push only to a Home Screen web app opened from https** (iOS 16.4+), with permission given
  from a tap. In a Safari tab the ⚙ explains this instead of offering the button.
- Permission and subscription are **per device and per web app**: re-adding the Home Screen app, or moving it
  from http to https, needs notifications enabled again (the old entry disappears from Devices at the first
  push, when Apple answers 410).
- The VAPID `sub` claim is `mailto:home-pi@example.com` (`VAPID_SUBJECT` in the unit to change it). If Apple
  answers **403 BadJwtToken** (shown as the device's last error), that claim is the first suspect.
- iOS shows nothing for a push that doesn't display a notification and may revoke the subscription: `sw.js`
  always shows one.
- Nothing on the page scrolls or drags sideways: a horizontal swipe changes page (`swipe.js`). The dialogs are
  `data-no-swipe`.
- No password, like every app here: anyone on the Wi-Fi can edit the lists or register a device.
