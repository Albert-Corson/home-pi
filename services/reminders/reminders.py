#!/usr/bin/env python3
"""Reminders for the household, sent as Web Push notifications to the devices that enabled them
(https://home.local/reminders/, behind nginx; user doc in README.md).

  GET  /                      the page (static/index.html)
  GET  /api/state             reminders, past ones, subscribed devices, VAPID public key
  POST /api/reminders         {"text", "date": "YYYY-MM-DD", "time": "HH:MM", "repeat": "none|daily|weekly"}
  POST /api/reminders/delete  {"id"}
  POST /api/subscribe         {"subscription": PushSubscription JSON, "label"?, "old_endpoint"?}
  POST /api/unsubscribe       {"endpoint"} or {"id"}
  POST /api/test              {"endpoint"?}  a test notification to that device (default: all)
  POST /api/notify            {"title", "body", "url"?}  for the Pi's own services, on 127.0.0.1:8087 only
  POST /api/diag              {"event", ...}  what a device's page sees (permission, standalone…), to the journal:
                              lets us debug a phone's notification setup with journalctl, without asking the user
                              (refused through nginx): sends at once to every device

Times are wall-clock times in Europe/Paris. A reminder due while the service was down is sent late if
less than an hour late, else marked missed. Runs as the "reminders" system user; state in
/var/lib/reminders (data.json, vapid.pem). Standard library plus Debian's python3-cryptography.
"""

import json
import logging
import os
import secrets
import threading
import urllib.parse
from datetime import datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from zoneinfo import ZoneInfo

import webpush

PORT = int(os.environ.get("REMINDERS_PORT", "8087"))
STATE_DIR = os.environ.get("STATE_DIRECTORY", "/var/lib/reminders")
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
TZ = ZoneInfo(os.environ.get("REMINDERS_TZ", "Europe/Paris"))
# VAPID "sub" claim: a contact for the push services. Apple rejects some values (403 BadJwtToken)
SUBJECT = os.environ.get("VAPID_SUBJECT", "mailto:home-pi@example.com")
LATE = timedelta(hours=1)          # due longer ago than this (service down): missed, not sent
RETRY = 30                         # s before retrying when no device could be reached (network down)
KEEP_PAST = 20                     # sent/missed reminders kept for the page
REPEATS = {"none": None, "daily": timedelta(days=1), "weekly": timedelta(days=7)}
# Push services a subscription may point to (the Pi POSTs to the endpoint: not to any host on the internet)
PUSH_HOSTS = ("push.apple.com", "fcm.googleapis.com", "push.services.mozilla.com", "notify.windows.com")

log = logging.getLogger("reminders")


def parse_local(text):
    """'YYYY-MM-DDTHH:MM' (wall-clock time in TZ) → aware datetime."""
    return datetime.strptime(text, "%Y-%m-%dT%H:%M").replace(tzinfo=TZ)


def fmt_local(dt):
    return dt.strftime("%Y-%m-%dT%H:%M")


def add_period(at_text, period):
    # On the wall clock: a daily 08:00 stays at 08:00 across daylight saving changes
    return fmt_local(datetime.strptime(at_text, "%Y-%m-%dT%H:%M") + period)


class Store:
    """data.json: {"reminders": [...], "subscriptions": [...]}, rewritten whole on each change."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.RLock()
        try:
            with open(path) as f:
                self.data = json.load(f)
        except FileNotFoundError:
            self.data = {}
        self.data.setdefault("reminders", [])
        self.data.setdefault("subscriptions", [])

    def save(self):
        tmp = self.path + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            json.dump(self.data, f, indent=1, ensure_ascii=False)
        os.replace(tmp, self.path)

    @property
    def reminders(self):
        return self.data["reminders"]

    @property
    def subscriptions(self):
        return self.data["subscriptions"]


class Reminders:
    def __init__(self):
        self.store = Store(os.path.join(STATE_DIR, "data.json"))
        self.key = webpush.load_or_create_key(os.path.join(STATE_DIR, "vapid.pem"))
        self.public_key = webpush.b64u(webpush.public_bytes(self.key))
        self.wake = threading.Event()
        self.send_lock = threading.Lock()   # one batch of pushes at a time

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
        """Send what is due; returns seconds until the next thing to do."""
        now = datetime.now(TZ)
        wait = 60
        with self.store.lock:
            due = [dict(r) for r in self.store.reminders if r["state"] == "upcoming"]
        for r in due:
            at = parse_local(r["at"])
            if at > now:
                wait = min(wait, (at - now).total_seconds())
                continue
            period = REPEATS.get(r["repeat"])
            occ = r["at"]
            while period and parse_local(add_period(occ, period)) <= now:   # latest occurrence that is due
                occ = add_period(occ, period)
            late = now - parse_local(occ)
            if late > LATE:
                outcome, delivered = "missed", 0
                log.info("missed (%s late): %s", late, r["text"])
            else:
                hhmm = occ[11:]
                body = f"{hhmm} (sent {int(late.total_seconds() // 60)} min late)" if late > timedelta(minutes=2) else hhmm
                if period:
                    body += f" · {r['repeat']}"
                results = self.push({"title": r["text"], "body": body, "tag": f"reminder-{r['id']}",
                                     "url": "/reminders/"})
                delivered = sum(1 for x in results if 200 <= x["status"] < 300)
                if results and all(x["status"] == 0 for x in results):
                    wait = min(wait, RETRY)           # network down (boot, Wi-Fi): try again shortly
                    continue
                outcome = "sent"
                log.info("sent to %d/%d device(s): %s", delivered, len(results), r["text"])
            with self.store.lock:
                live = next((x for x in self.store.reminders if x["id"] == r["id"]), None)
                if not live or live["at"] != r["at"]:
                    continue                          # deleted or changed meanwhile
                if period:
                    live["at"] = add_period(occ, period)
                    live["last"] = {"at": occ, "state": outcome, "delivered": delivered}
                else:
                    live.update(state=outcome, delivered=delivered, done_at=fmt_local(now))
                past = [x for x in self.store.reminders if x["state"] != "upcoming"]
                for old in sorted(past, key=lambda x: x["at"])[:-KEEP_PAST]:
                    self.store.reminders.remove(old)
                self.store.save()
            if period:
                wait = min(wait, max(1, (parse_local(add_period(occ, period)) - now).total_seconds()))
        return wait

    # ---- API ----
    def state(self):
        with self.store.lock:
            rs = sorted(self.store.reminders, key=lambda r: r["at"])
            return {
                "now": fmt_local(datetime.now(TZ)),
                "upcoming": [r for r in rs if r["state"] == "upcoming"],
                "past": [r for r in reversed(rs) if r["state"] != "upcoming"],
                "devices": [{k: s.get(k) for k in ("id", "label", "created", "endpoint", "last_ok", "last_error")}
                            for s in self.store.subscriptions],
                "vapid_public_key": self.public_key,
            }

    def add(self, data):
        text = str(data.get("text", "")).strip()
        repeat = data.get("repeat", "none")
        if not text or len(text) > 200:
            raise ValueError("Write the reminder (200 characters at most)")
        if repeat not in REPEATS:
            raise ValueError("Unknown repeat")
        try:
            at = fmt_local(datetime.strptime(f"{data.get('date')}T{data.get('time')}", "%Y-%m-%dT%H:%M"))
        except (TypeError, ValueError):
            raise ValueError("Pick a date and a time")
        now = datetime.now(TZ)
        if parse_local(at) <= now - timedelta(minutes=1):
            if not REPEATS[repeat]:
                raise ValueError("That time has passed")
            while parse_local(at) <= now:
                at = add_period(at, REPEATS[repeat])
        r = {"id": secrets.token_hex(4), "text": text, "at": at, "repeat": repeat, "state": "upcoming",
             "created": fmt_local(now)}
        with self.store.lock:
            self.store.reminders.append(r)
            self.store.save()
        self.wake.set()
        return r

    def delete(self, rid):
        with self.store.lock:
            before = len(self.store.reminders)
            self.store.data["reminders"] = [r for r in self.store.reminders if r["id"] != rid]
            if len(self.store.reminders) == before:
                raise LookupError("No such reminder")
            self.store.save()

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
                live = {"id": secrets.token_hex(4), "label": label or "Device", "endpoint": endpoint,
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
        try:
            if self.path == "/api/reminders":
                return self.send_json(app.add(data))
            if self.path == "/api/reminders/delete":
                app.delete(data.get("id"))
            elif self.path == "/api/subscribe":
                return self.send_json(app.subscribe(data))
            elif self.path == "/api/unsubscribe":
                app.unsubscribe(data)
            elif self.path == "/api/diag":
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
    log.info("listening on 127.0.0.1:%d, %d device(s), %d reminder(s)", PORT,
             len(app.store.subscriptions), len(app.store.reminders))
    server.serve_forever()


if __name__ == "__main__":
    main()
