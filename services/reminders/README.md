# Notebook: lists, recipes, reminders (Web Push notifications)

**https://home.local/reminders/** (the path, unit and port kept their first name, "reminders"): the household's
**Notebook**, two parts switched at the top (**Lists | Recipes**):

- **Lists** (Shopping, Chores, any list you add). An item can get a **lifetime** (milk: 1 week) or a **date**
  (dentist: Tuesday 18:00), and optionally a notification when it expires.
- **Recipes**: ingredients with quantities that scale with the servings, steps to check off with timers that
  notify when they end, and the ingredients to the shopping list in two taps.

Notifications go to every device that turned them on. The service is also the way for the Pi's services to notify
the household (`/api/notify`, below).

Name: "Notebook" (2026-12-20, when recipes came) covers lists and recipes, and fits the phone tab bar's 10 px
label (8 characters); "Lists" or "Kitchen" would each leave half of it out.

## Using it

- **Lists**: switcher under the Lists | Recipes control (tap **+** for a new list), the items, and an add field at the
  bottom (Enter adds and keeps the keyboard up). The ⏱ button next to it, or a tap on an item, opens the editor:
  list, **No date / Lifetime / Date**, notification on or off.
- **Checking an item** (the circle): an item with a lifetime restarts it from today and stays; any other item
  (no date, or a one-off date) leaves the list. Both can be undone from the toast for a few seconds (the Pi keeps
  the undo 15 min, in memory).
- Order: what needs doing on top (expired/overdue and due today, oldest first), then the undated items in the
  order they were added, then **Later**: items due after today (lifetimes still running), soonest first.
- **Later → now**: an item due after today has a grip (≡) on its right: drag it to the top (or tap it) to do it
  now without changing its date (milk to buy before it runs out); drag or tap it again to send it back. Checking
  it, or giving it another date, ends that (a lifetime restarts and goes back to Later). Undated or due-today items
  have no grip: they are on top already.
- **Reminders** (the 🔔 chip, icon only, first of the list switcher, `#reminders`): every list's items that notify, by due date,
  each with its list's name. Its add field opens the editor on Date with the notification on (list: the last one
  shown).
- **Recipes**: cards sorted by name (a search field shows from 9 recipes); type a name in the bottom field and
  **Add** to open the editor. A title starting with an emoji uses it as the card's picture, else its initial.
  - **Editor** (✎ in a recipe): name, the servings the quantities are for, ingredients (quantity, unit, name; ↑ ↓ ✕),
    steps (text, optional timer in minutes: `5`, `1.5` or `5:30`), notes. **Paste a list…** turns lines like
    `200 g flour`, `2 eggs`, `1 tbsp olive oil`, `salt` into ingredients (best effort: check them).
  - **Cooking**: the servings stepper (− n +) scales every quantity; tick the ingredients as you gather them and
    the steps as you go; a step's ⏱ starts its timer (tap again: pause/resume, ✕ cancels; a step without a timer
    asks for a length). Several timers can run at once. The bottom bar shows the next timer (tap: scroll to its
    step). Everything is kept on the Pi: a reload or another phone shows the same checks and timers (synced every
    10 s while cooking), and the screen stays on while cooking (where the browser allows it).
  - A timer that ends sends a notification to every device ("Crêpes · Step 2 done (60 min timer) — Rest the
    batter"; a tap opens the recipe), even with the phone locked, plus a beep and a vibration on a page that shows it.
  - **🛒 / Add to a list…**: tick the ingredients to buy (scaled to the servings shown, none ticked at first), pick
    the list (Shopping by default, then the last one used). **Finish**: the same sheet, then the recipe starts over
    (checks, timers, servings back to the recipe's).
  - Merge rule: an ingredient goes in as `flour — 200 g`. If the list already has an item of that name without a
    lifetime or date, it is updated instead: same unit → amounts added up (`flour — 300 g`), another unit →
    appended (`flour — 200 g + 1 cup`), an item with no amount (`Flour`) is left as it is. Lifetime/dated items are
    never touched (a new item is added next to them).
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

Every notification goes to every enabled device; a tap opens the item's list (`/reminders/#list=<id>`) or the
recipe (`/reminders/#recipe=<id>`). The page's views are in its hash: `#list=<id>`, `#recipes`, `#recipe=<id>`.

## Data model (`/var/lib/reminders/data.json`, version 3)

```
{"version": 3,
 "lists": [{"id", "name", "kind": "list", "created"}],
 "items": [{"id", "list", "text", "created",
            "life": {"n", "unit": "d|w|m"} | null,  "since", "time",   lifetime: since = last check
            "due": "YYYY-MM-DDTHH:MM" | null,       the expiry: the one-off date, or computed for a lifetime
            "remind": bool, "notified": <due already handled> | null, "last": {"at", "state", "delivered"},
            "now": true (optional: shown on top though due later; cleared by a check or another due)}],
 "recipes": [{"id", "title", "servings": base, "notes", "created", "updated",
              "ingredients": [{"id", "name", "qty": number | null (to taste), "unit": free text}],
              "steps": [{"id", "text", "timer_s": int | null}],
              "session": {"servings": chosen | null, "ingredients": [checked ids], "steps": [checked ids],
                          "timers": {stepId: {"duration", "ends_at": epoch s | null, "left": s (paused) | null,
                                              "done": null | "sent" | "missed", "delivered"}}}}],
 "history": [{"at", "text", "list", "state": "sent|missed", "delivered"}],   last 30, items and timers, for ⚙
 "subscriptions": [{"id", "label", "endpoint", "keys", "created", "last_ok", "last_error"}]}
```

- A lifetime counts **days**, not hours: it expires on its last day (start date + n days/weeks/months; a month
  keeps the day of the month, clamped: 31 Jan + 1 month = 28 Feb) at `time` (default 09:00, set next to the
  notification switch). So "every 7 days" checked Sunday night expires next Sunday at 09:00.
- **Once per expiry**: `notified` holds the `due` already notified (or missed). Checking a lifetime item moves its
  `due`, so the next expiry notifies again; an unchecked expired item doesn't notify again. A date or start date
  set in the past, or the bell turned on after the due time, marks it handled at once (shown overdue, never a
  late notification).
- **Scaling** (`scale_qty`, same function in the page's JS: keep both in step, the tests compare them): quantity ×
  chosen / base, rounded to what a cook measures: spoons (tsp, tbsp, cup) to ¼, counts (no unit, pcs, pinch, clove,
  slice, can…) to ½, anything else (g, ml, kg…) to 5 from 100, to 1 from 10, else to 0.1 (0.01 under 1). The
  recipe's own servings show the quantities as typed. Shown with ¼ ½ ¾ for spoons and counts.
- **Timers** run on the Pi (`ends_at` is a Unix time; the page corrects for its clock with `ts` from
  `/api/state`): the scheduler sends one notification at the end (`done`), same late rule as items. Editing a
  recipe keeps the ingredient/step ids it sends, so the session keeps what still exists.
- Versions are migrated one step at a time when the service starts, the old file kept as `data.v<n>.json`: **to
  roll the code back, put the matching one back as `data.json`** (changes made since are lost). v2 → v3
  (2026-12-20): `"recipes": []` added, nothing else changes. Items' optional `"now"` (2026-12-21) needed no new
  version: older code ignores it.
- Version 1 (until 2026-12-20: `{"reminders", "subscriptions"}`) is migrated when the service starts: devices
  kept, upcoming one-off reminders → dated items, daily/weekly ones → lifetime items of 1 d / 7 d (same time of
  day), all notifying, in a "Reminders" list; sent/missed ones → history. The old file is kept as
  `data.v1.json` next to it.

## How it works

- `reminders.py` (standard library + Debian's `python3-cryptography`), user `reminders`, `127.0.0.1:8087` only,
  behind nginx at `/reminders/`. API in the module docstring. State in `/var/lib/reminders/`: `data.json` and
  `vapid.pem`, the VAPID key the devices' subscriptions are tied to: **both are in `secrets.tar.age`**
  (`system/backup.sh`). A new key = every device must enable notifications again.
- `webpush.py`: VAPID (RFC 8292, ES256 JWT) and aes128gcm encryption (RFC 8291) by hand, since Debian has no
  `pywebpush`; checked against RFC 8291's worked example. Sends straight to Apple's / Google's / Mozilla's push
  service; endpoints on other hosts are refused (the Pi would POST to them).
- `static/sw.js` is served by nginx at **`/sw.js`** (root scope, so it covers every page of the web app). It only
  shows notifications and, on a tap, focuses the top-level window (frames are clients too: skipped) and posts it
  `{type: "home-go", url}`, which the home.local shell handles without a reload (this page handles it itself when
  it runs alone); a window on `/pihole/` or `/setup/` (no shell) is navigated, none at all → a new window. No caching.
- In the shell, this page is a same-origin frame: notification permission, service worker registration and
  push subscription go through `window.top` (iOS grants them to the top-level document; alone, top is the page).
- Scheduler: sends what is due. Due while the service was down: sent late if under 1 h late, else recorded as
  **missed**. If no device can be reached (network down at boot), it retries every 30 s for that hour. The push
  service answering 404/410 removes that device (app deleted, permission withdrawn).
- The page updates at once and sends the change after (an error toast and a reload of the Pi's state if the Pi
  doesn't answer); it reloads the state every 30 s while visible (10 s on a recipe being cooked). Request bodies:
  64 KB for `/api/recipes*`, 8 KB for the rest (413 beyond). Limits: 200 recipes, 60 ingredients and 40 steps
  each, title 100 characters, step 500, notes 2000, timer 24 h.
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
  `data-no-swipe`, and so is the items' grip, which has `touch-action: none` so that a drag on it moves the item
  instead of scrolling the page (pointer events, not HTML drag and drop, which iOS barely supports).
- No password, like every app here: anyone on the Wi-Fi can edit the lists or register a device.
