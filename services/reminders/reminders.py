#!/usr/bin/env python3
"""Household lists (shopping, chores…) whose items can expire and send a Web Push notification to the
devices that enabled them (https://home.local/reminders/, behind nginx; user doc and data model in README.md).

  GET  /                      the page (static/index.html)
  GET  /api/state             lists, items, notification history, subscribed devices, VAPID public key
  POST /api/lists             {"name"}                       a new list
  POST /api/lists/update      {"id", "name"}                 rename
  POST /api/lists/move        {"id", "dir": -1|1}            reorder
  POST /api/lists/delete      {"id"}                         the list and its items (not the last list)
  POST /api/items             {"list", "text", "life"?, "due"?, "time"?, "since"?, "remind"?}
  POST /api/items/update      {"id", any field of /api/items}   a field present replaces (null clears)
  POST /api/items/check       {"id"}  done: an item with a lifetime restarts it, any other item is removed
  POST /api/items/undo        {"id"}  undoes that item's last check/delete (kept 15 min, in memory)
  POST /api/items/delete      {"id"}
  POST /api/subscribe         {"subscription": PushSubscription JSON, "label"?, "old_endpoint"?}
  POST /api/unsubscribe       {"endpoint"} or {"id"}
  POST /api/test              {"endpoint"?}  a test notification to that device (default: all)
  POST /api/notify            {"title", "body", "url"?}  for the Pi's own services, on 127.0.0.1:8087 only
                              (refused through nginx): sends at once to every device
  POST /api/diag              {"event", ...}  what a device's page sees (permission, standalone…), to the journal:
                              lets us debug a phone's notification setup with journalctl, without asking the user

Item fields: "life" {"n", "unit": d|w|m} = a lifetime counted in days from "since" (its last check), expiring
at "time" (HH:MM) on its last day; or "due" "YYYY-MM-DDTHH:MM" = a one-off date. "due" is always the effective
expiry (computed for a lifetime). "remind" sends a notification at "due", once per expiry ("notified" = the
"due" already handled). Times are wall-clock times in Europe/Paris. A notification due while the service was
down is sent late if less than an hour late, else recorded as missed. Runs as the "reminders" system user;
state in /var/lib/reminders (data.json, vapid.pem). Standard library plus Debian's python3-cryptography.
"""

import calendar
import copy
import json
import logging
import os
import secrets
import shutil
import threading
import time
import urllib.parse
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

import webpush

PORT = int(os.environ.get("REMINDERS_PORT", "8087"))
STATE_DIR = os.environ.get("STATE_DIRECTORY", "/var/lib/reminders")
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TZ = ZoneInfo(os.environ.get("REMINDERS_TZ", "Europe/Paris"))
# VAPID "sub" claim: a contact for the push services. Apple rejects some values (403 BadJwtToken)
SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:home-pi@example.com")
VERSION = 2
LATE = timedelta(hours=1)          # due longer ago than this (service down): missed, not sent
RETRY = 30                         # s before retrying when no device could be reached (network down)
KEEP_HISTORY = 30                  # sent/missed notifications kept for the page
UNDO_FOR = 15 * 60                 # s an undo stays possible
DEFAULT_TIME = "09:00"             # when a lifetime expires on its last day
DEFAULT_LISTS = ("Shopping", "Chores")
UNITS = {"d": 730, "w": 104, "m": 24}   # lifetime unit → largest count
MAX_LISTS, MAX_ITEMS = 30, 1000
# Push services a subscription may point to (the Pi POSTs to the endpoint: not to any host on the internet)
PUSH_HOSTS = ("push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com")

log = logging.getLogger("reminders")


def parse_local(text):
    """'YYYY-MM-DDTHH:MM' (wall-clock time in TZ) → aware datetime."""
    return datetime.strptime(text, "%Y-%m-%dT%H:%M").replace(tzinfo=TZ)


def fmt_local(dt):
    return dt.strftime("%Y-%m-%dT%H:%M")


def new_id():
    return secrets.token_hex(4)


def add_life(day, life):
    """Calendar date `life` after `day` (months: same day of the month, clamped to its length)."""
    n, unit = life["n"], life["unit"]
    if unit == "d":
        return day + timedelta(days=n)
    if unit == "w":
        return day + timedelta(weeks=n)
    y, m = divmod(day.month - 1 + n, 12)
    y, m = day.year + y, m + 1
    return date(y, m, min(day.day, calendar.monthrange(y, m)[1]))


def life_due(item):
    """Expiry of a lifetime: its last day (since + lifetime), at the item's time."""
    since = datetime.strptime(item["since"][:10], "%Y-%m-%d").date()
    return f"{add_life(since, item['life']).isoformat()}T{item.get('time') or DEFAULT_TIME}"


# ---- validation of what the page sends ----
def v_text(value, what="Write something", limit=200):
    text = str(value or "").strip()
    if not text or len(text) > limit:
        raise ValueError(f"{what} ({limit} characters at most)")
    return text


def v_life(value):
    if value is None:
        return None
    try:
        n, unit = int(value["n"]), value["unit"]
    except (KeyError, TypeError, ValueError):
        raise ValueError("Bad lifetime")
    if unit not in UNITS or not 1 <= n <= UNITS[unit]:
        raise ValueError("Bad lifetime")
    return {"n": n, "unit": unit}


def v_datetime(value, what):
    try:
        return fmt_local(datetime.strptime(str(value), "%Y-%m-%dT%H:%M"))
    except ValueError:
        raise ValueError(f"Pick a {what}")


def v_time(value):
    if value in (None, ""):
        return DEFAULT_TIME
    try:
        return datetime.strptime(str(value), "%H:%M").strftime("%H:%M")
    except ValueError:
        raise ValueError("Pick a time")


def migrate(data, now):
    """Any older data.json → the current version. v1 = {"reminders": [...], "subscriptions": [...]}:
    one-off reminders still to come → dated items, daily/weekly ones → lifetime items of 1 d / 1 w (same time of
    day), all with a notification, in a "Reminders" list; sent/missed ones → history."""
    if data.get("version") == VERSION:
        return data
    out = {"version": VERSION, "lists": [], "items": [], "history": [],
           "subscriptions": data.get("subscriptions", [])}
    for name in DEFAULT_LISTS:
        out["lists"].append({"id": new_id(), "name": name, "kind": "list", "created": fmt_local(now)})
    old = data.get("reminders", [])
    upcoming = [r for r in old if r.get("state") == "upcoming"]
    if upcoming:
        lst = {"id": new_id(), "name": "Reminders", "kind": "list", "created": fmt_local(now)}
        out["lists"].append(lst)
        for r in sorted(upcoming, key=lambda r: r["at"]):
            item = {"id": r.get("id") or new_id(), "list": lst["id"], "text": r["text"],
                    "created": r.get("created") or fmt_local(now), "remind": True, "notified": None}
            if r.get("repeat") in ("daily", "weekly"):
                n = 1 if r["repeat"] == "daily" else 7
                at = datetime.strptime(r["at"], "%Y-%m-%dT%H:%M")
                # since = the day before the next occurrence: the lifetime ends exactly on it
                item.update(life={"n": n, "unit": "d"}, time=r["at"][11:],
                            since=fmt_local(at - timedelta(days=n)))
                item["due"] = life_due(item)
            else:
                item.update(life=None, due=r["at"])
            out["items"].append(item)
    for r in sorted((r for r in old if r.get("state") in ("sent", "missed")), key=lambda r: r["at"]):
        out["history"].append({"at": r["at"], "text": r["text"], "list": "Reminders", "state": r["state"],
                               "delivered": r.get("delivered", 0)})
    out["history"] = out["history"][-KEEP_HISTORY:]
    return out


class Store:
    """data.json (see migrate() and README.md), rewritten whole on each change."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        try:
            with open(path) as f:
                data = json.load(f)
        except FileNotFoundError:
            data = {"version": VERSION}
        if data.get("version") != VERSION:
            if os.path.exists(path):
                # The old file stays next to it: rolling the code back means putting it back as data.json
                shutil.copyfile(path, f"{path[:-5]}.v{data.get('version', 1)}.json")
            data = migrate(data, datetime.now(TZ))
            log.info("data.json migrated to version %d", VERSION)
        for key in ("lists", "items", "history", "subscriptions"):
            data.setdefault(key, [])
        if not data["lists"]:
            data["lists"] = [{"id": new_id(), "name": n, "kind": "list", "created": fmt_local(datetime.now(TZ))}
                             for n in DEFAULT_LISTS]
        self.data = data
        self.save()

    def save(self):
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f, indent=1, ensure_ascii=False)
        os.replace(tmp, self.path)

    @property
    def lists(self):
        return self.data["lists"]

    @property
    def items(self):
        return self.data["items"]

    @property
    def subscriptions(self):
        return self.data["subscriptions"]

    def get_list(self, lid):
        lst = next((x for x in self.lists if x["id"] == lid), None)
        if not lst:
            raise LookupError("No such list")
        return lst

    def get_item(self, iid):
        item = next((x for x in self.items if x["id"] == iid), None)
        if not item:
            raise LookupError("No such item (deleted on another device?)")
        return item


class Reminders:
    def __init__(self):
        self.store = Store(os.path.join(STATE_DIR, "data.json"))
        self.key = webpush.load_or_create_key(os.path.join(STATE_DIR, "vapid.pem"))
        self.public_key = webpush.b64u(webpush.public_bytes(self.key))
        self.wake = threading.Event()
        self.send_lock = threading.Lock()   # one batch of pushes at a time
        self.undo = {}                      # item id → (time, item before, index): in memory only

    # ---- sending ----
    def push(self, payload, only_endpoint=None):
        """Send to every subscribed device (or one). Returns [{label, status, reason}].
        Drops subscriptions the push service says are gone (404/410)."""
        with self.store.lock:
            subs = [dict(s) for s in self.store.subscriptions if not only_endpoint or s["endpoint"] == only_endpoint]
        results = []
        with self.send_lock:
            for sub in subs:
                status, reason = webpush.send(self.key, SUBJECT, sub, payload)
                results.append({"label": sub["label"], "status": status, "reason": reason})
                with self.store.lock:
                    live = next((s for s in self.store.subscriptions if s["endpoint"] == sub["endpoint"]), None)
                    if not live:
                        continue
                    if 200 <= status < 300:
                        live["last_ok"] = fmt_local(datetime.now(TZ))
                        live.pop("last_error", None)
                    elif status in (404, 410):
                        self.store.subscriptions.remove(live)
                        log.info("%s: subscription gone (%d), removed", sub["label"], status)
                    else:
                        live["last_error"] = f"{status or 'network'}: {reason}"[:200]
                        log.warning("%s: push failed: %s %s", sub["label"], status, reason)
                    self.store.save()
        return results

    # ---- scheduler ----
    def loop(self):
        while True:
            try:
                wait = self.tick()
            except Exception:
                log.exception("scheduler")
                wait = RETRY
            self.wake.wait(max(1, min(wait, 60)))
            self.wake.clear()

    def tick(self):
        """Send the notifications that are due; returns seconds until the next thing to do."""
        now = datetime.now(TZ)
        wait = 60
        with self.store.lock:
            names = {x["id"]: x["name"] for x in self.store.lists}
            due = [dict(i) for i in self.store.items
                   if i.get("remind") and i.get("due") and i.get("notified") != i["due"]]
        for item in due:
            at = parse_local(item["due"])
            if at > now:
                wait = min(wait, (at - now).total_seconds())
                continue
            late = now - at
            list_name = names.get(item["list"], "")
            if late > LATE:
                outcome, delivered = "missed", 0
                log.info("missed (%s late): %s", late, item["text"])
            else:
                what = "expired" if item.get("life") else f"due {item['due'][11:]}"
                body = f"{list_name} · {what}"
                if late > timedelta(minutes=2):
                    body += f" (sent {int(late.total_seconds() // 60)} min late)"
                results = self.push({"title": item["text"], "body": body, "tag": f"item-{item['id']}",
                                     "url": f"/reminders/#list={item['list']}"})
                delivered = sum(1 for x in results if 200 <= x["status"] < 300)
                if results and all(x["status"] == 0 for x in results):
                    wait = min(wait, RETRY)           # network down (boot, Wi-Fi): try again shortly
                    continue
                outcome = "sent"
                log.info("sent to %d/%d device(s): %s", delivered, len(results), item["text"])
            with self.store.lock:
                live = next((x for x in self.store.items if x["id"] == item["id"]), None)
                if not live or live.get("due") != item["due"]:
                    continue                          # checked, changed or deleted meanwhile
                live["notified"] = item["due"]
                live["last"] = {"at": item["due"], "state": outcome, "delivered": delivered}
                hist = self.store.data["history"]
                hist.append({"at": item["due"], "text": item["text"], "list": list_name,
                             "state": outcome, "delivered": delivered})
                del hist[:-KEEP_HISTORY]
                self.store.save()
        return wait

    # ---- API: lists ----
    def state(self):
        with self.store.lock:
            return {
                "now": fmt_local(datetime.now(TZ)),
                "lists": self.store.lists,
                "items": self.store.items,
                "history": list(reversed(self.store.data["history"])),
                "devices": [{k: s.get(k) for k in ("id", "label", "created", "endpoint", "last_ok", "last_error")}
                            for s in self.store.subscriptions],
                "vapid_public_key": self.public_key,
            }

    def add_list(self, data):
        name = v_text(data.get("name"), "Name the list", 40)
        with self.store.lock:
            if len(self.store.lists) >= MAX_LISTS:
                raise ValueError("Too many lists")
            lst = {"id": new_id(), "name": name, "kind": "list", "created": fmt_local(datetime.now(TZ))}
            self.store.lists.append(lst)
            self.store.save()
        return lst

    def update_list(self, data):
        name = v_text(data.get("name"), "Name the list", 40)
        with self.store.lock:
            lst = self.store.get_list(data.get("id"))
            lst["name"] = name
            self.store.save()
        return lst

    def move_list(self, data):
        with self.store.lock:
            lists = self.store.lists
            lst = self.store.get_list(data.get("id"))
            i = lists.index(lst)
            j = i + (1 if data.get("dir") == 1 else -1)
            if 0 <= j < len(lists):
                lists[i], lists[j] = lists[j], lists[i]
                self.store.save()
        return {"ok": True}

    def delete_list(self, data):
        with self.store.lock:
            lst = self.store.get_list(data.get("id"))
            if len(self.store.lists) == 1:
                raise ValueError("Keep at least one list")
            self.store.lists.remove(lst)
            self.store.data["items"] = [i for i in self.store.items if i["list"] != lst["id"]]
            self.store.save()
        return {"ok": True}

    # ---- API: items ----
    def _apply(self, item, data, now):
        """Fields of `data` onto `item` (a field present replaces), then its due date. Raises ValueError."""
        had_life, had_remind = bool(item.get("life")), bool(item.get("remind"))
        if "list" in data:
            item["list"] = self.store.get_list(data["list"])["id"]
        if "text" in data:
            item["text"] = v_text(data["text"])
        if "remind" in data:
            item["remind"] = bool(data["remind"])
        if "life" in data:
            item["life"] = v_life(data["life"])
        if item.get("life"):
            if "time" in data or not item.get("time"):
                item["time"] = v_time(data.get("time"))
            if data.get("since"):
                item["since"] = v_datetime(f"{str(data['since'])[:10]}T00:00", "start date")
            item.setdefault("since", fmt_local(now))
            due = life_due(item)
        else:
            for k in ("time", "since"):
                item.pop(k, None)
            due = None if had_life else item.get("due")
            if "due" in data:
                due = None if data["due"] in (None, "") else v_datetime(data["due"], "date and a time")
        changed = due != item.get("due")
        if changed:
            item["due"] = due
            item["notified"] = None
            item.pop("last", None)
        # Already past when set (an old start date, a past date, the bell turned on late): shown as overdue,
        # never notified
        if due and (changed or item.get("remind") and not had_remind) and parse_local(due) <= now - timedelta(minutes=1):
            item["notified"] = due
        return item

    def add_item(self, data):
        now = datetime.now(TZ)
        with self.store.lock:
            if len(self.store.items) >= MAX_ITEMS:
                raise ValueError("Too many items")
            item = {"id": new_id(), "list": None, "text": "", "created": fmt_local(now), "life": None,
                    "due": None, "remind": False, "notified": None}
            data = {"remind": False, **data}
            data.setdefault("list", None)
            data.setdefault("text", "")
            self._apply(item, data, now)
            self.store.items.append(item)
            self.store.save()
        self.wake.set()
        return item

    def update_item(self, data):
        now = datetime.now(TZ)
        with self.store.lock:
            live = self.store.get_item(data.get("id"))
            item = self._apply(copy.deepcopy(live), {k: v for k, v in data.items() if k != "id"}, now)
            live.clear()
            live.update(item)
            self.store.save()
        self.wake.set()
        return live

    def _keep_undo(self, item, index):
        cutoff = time.monotonic() - UNDO_FOR
        self.undo = {k: v for k, v in self.undo.items() if v[0] > cutoff}
        self.undo[item["id"]] = (time.monotonic(), copy.deepcopy(item), index)

    def check_item(self, data):
        """Done: a lifetime restarts from now (the item stays), anything else leaves the list."""
        now = datetime.now(TZ)
        with self.store.lock:
            item = self.store.get_item(data.get("id"))
            self._keep_undo(item, self.store.items.index(item))
            if item.get("life"):
                item["since"] = fmt_local(now)
                item["due"] = life_due(item)
                item["notified"] = None
                item.pop("last", None)
                removed = False
            else:
                self.store.items.remove(item)
                removed = True
            self.store.save()
        self.wake.set()
        return {"removed": removed, "item": item}

    def delete_item(self, data):
        with self.store.lock:
            item = self.store.get_item(data.get("id"))
            self._keep_undo(item, self.store.items.index(item))
            self.store.items.remove(item)
            self.store.save()
        return {"ok": True}

    def undo_item(self, data):
        with self.store.lock:
            entry = self.undo.pop(data.get("id"), None)
            if not entry or entry[0] < time.monotonic() - UNDO_FOR:
                raise LookupError("Too late to undo")
            _, before, index = entry
            if not any(x["id"] == before["list"] for x in self.store.lists):
                raise LookupError("Its list was deleted")
            live = next((x for x in self.store.items if x["id"] == before["id"]), None)
            if live:
                live.clear()
                live.update(before)
            else:
                self.store.items.insert(min(index, len(self.store.items)), before)
            self.store.save()
        self.wake.set()
        return before

    # ---- API: devices ----
    def subscribe(self, data):
        sub = data.get("subscription") or {}
        endpoint = str(sub.get("endpoint", ""))
        keys = sub.get("keys") or {}
        url = urllib.parse.urlsplit(endpoint)
        host = url.hostname or ""
        if url.scheme != "https" or not any(host == h or host.endswith("." + h) for h in PUSH_HOSTS):
            raise ValueError("Unknown push service")
        try:
            if len(webpush.unb64u(keys["p256dh"])) != 65 or len(webpush.unb64u(keys["auth"])) != 16:
                raise ValueError
        except (KeyError, TypeError, ValueError):
            raise ValueError("Bad subscription keys")
        label = str(data.get("label") or "").strip()[:40]
        old = data.get("old_endpoint")
        with self.store.lock:
            live = next((s for s in self.store.subscriptions if s["endpoint"] in (endpoint, old)), None)
            if live:
                live.update(endpoint=endpoint, keys={"p256dh": keys["p256dh"], "auth": keys["auth"]})
                if label:
                    live["label"] = label
                live.pop("last_error", None)
            else:
                live = {"id": new_id(), "label": label or "Device", "endpoint": endpoint,
                        "keys": {"p256dh": keys["p256dh"], "auth": keys["auth"]},
                        "created": fmt_local(datetime.now(TZ))}
                self.store.subscriptions.append(live)
                log.info("new device: %s (%s)", live["label"], host)
            self.store.save()
        return {"id": live["id"], "label": live["label"]}

    def unsubscribe(self, data):
        with self.store.lock:
            subs = self.store.subscriptions
            keep = [s for s in subs if s["endpoint"] != data.get("endpoint") and s["id"] != data.get("id")]
            self.store.data["subscriptions"] = keep
            self.store.save()
        return {"ok": True}


class Handler(BaseHTTPRequestHandler):
    app: Reminders = None
    server_version = "reminders"

    def log_message(self, fmt, *args):
        pass

    def send_json(self, data, status=200):
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/":
            with open(os.path.join(STATIC_DIR, "index.html"), "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/state":
            self.send_json(self.app.state())
        else:
            self.send_json({"error": "not found"}, 404)

    def do_POST(self):
        # JSON only: a cross-site form can't send it without a CORS preflight, which we never accept
        if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
            return self.send_json({"error": "expected JSON"}, 415)
        try:
            length = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(min(length, 8192)) or b"{}")
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            return self.send_json({"error": "bad JSON"}, 400)
        app = self.app
        routes = {
            "/api/lists": app.add_list, "/api/lists/update": app.update_list, "/api/lists/move": app.move_list,
            "/api/lists/delete": app.delete_list, "/api/items": app.add_item, "/api/items/update": app.update_item,
            "/api/items/check": app.check_item, "/api/items/undo": app.undo_item,
            "/api/items/delete": app.delete_item, "/api/subscribe": app.subscribe,
            "/api/unsubscribe": app.unsubscribe,
        }
        try:
            if self.path in routes:
                return self.send_json(routes[self.path](data))
            if self.path == "/api/diag":
                # Short, flat, printable values only (it's for the journal)
                items = list(data.items())[:12]
                log.info("diag %s", " ".join(f"{str(k)[:20]}={str(v)[:120]!r}" for k, v in items))
            elif self.path == "/api/test":
                results = app.push({"title": "Test notification", "body": "Notifications work on this device.",
                                    "tag": "test", "url": "/reminders/"}, data.get("endpoint"))
                return self.send_json({"results": results})
            elif self.path == "/api/notify":
                # The Pi's own services only: nginx adds X-Forwarded-For to everything it proxies
                if self.client_address[0] not in ("127.0.0.1", "::1") or "X-Forwarded-For" in self.headers:
                    return self.send_json({"error": "local services only"}, 403)
                title = str(data.get("title", "")).strip()[:100]
                if not title:
                    raise ValueError("title is required")
                payload = {"title": title, "body": str(data.get("body", ""))[:300],
                           "tag": "notify-" + secrets.token_hex(3), "url": str(data.get("url") or "/")[:200]}
                return self.send_json({"results": app.push(payload)})
            else:
                return self.send_json({"error": "not found"}, 404)
        except ValueError as e:
            return self.send_json({"error": str(e)}, 400)
        except LookupError as e:
            return self.send_json({"error": str(e)}, 404)
        self.send_json({"ok": True})


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    app = Reminders()
    Handler.app = app
    threading.Thread(target=app.loop, daemon=True).start()
    # Loopback only: nginx is the way in (https://home.local/reminders/), and /api/notify trusts local callers
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.daemon_threads = True
    log.info("listening on 127.0.0.1:%d, %d device(s), %d list(s), %d item(s)", PORT,
             len(app.store.subscriptions), len(app.store.lists), len(app.store.items))
    server.serve_forever()


if __name__ == "__main__":
    main()
