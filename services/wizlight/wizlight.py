#!/usr/bin/env python3
"""Control a WiZ bulb from the Raspberry Pi.

- Finds the bulb by its MAC address (its IP can change).
- Serves a small web app to control it.
- Turns it on (warm white, 100%) when the apartment gets dark, estimated from
  the weather forecast (solar radiation) and the time of day.
- Dims it to 10% when the projector connects over Bluetooth, if it was on.

Standard library only, so it runs on the Pi without a virtualenv.
"""

import bisect
import json
import logging
import math
import os
import socket
import subprocess
import threading
import time
import urllib.parse
import urllib.request
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

CONFIG_PATH = os.environ.get("WIZLIGHT_CONFIG", "/etc/wizlight.json")
STATE_DIR = os.environ.get("STATE_DIRECTORY", "/var/lib/wizlight")
STATIC_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")

DEFAULT_CONFIG = {
    "bulb_mac": "d8a01136f084",
    "latitude": 48.8534,   # Paris
    "longitude": 2.3488,
    "port": 8080,
    "projector": "50:E4:78:60:99:55",
}
DEFAULT_SETTINGS = {
    "schedule_enabled": True,
    "threshold": 50,          # Outdoor solar radiation (W/m²) below which it is dark inside
    "window_start": "07:00",  # Only turn on automatically between these times
    "window_end": "23:00",
}

WIZ_PORT = 38899
WARM_WHITE = {"temp": 2700, "dimming": 100}
MOVIE_LIGHT = {"temp": 2700, "dimming": 10}
HYSTERESIS = 1.5            # Dark ends only above threshold * 1.5, so passing clouds don't flap
TICK_SECONDS = 60
FORECAST_REFRESH = 30 * 60
FORECAST_RETRY = 5 * 60
RECONNECT_GRACE = 120       # A reconnect this soon after a disconnect (watchdog reset) is not a new session

log = logging.getLogger("wizlight")


class BulbError(Exception):
    pass


# ---------------------------------------------------------------- bulb


class Bulb:
    """WiZ local UDP API (JSON on port 38899), addressed by MAC."""

    def __init__(self, mac):
        self.mac = mac.lower().replace(":", "")
        self.ip = None
        self.lock = threading.Lock()

    def _discover(self):
        msg = json.dumps({"method": "getPilot", "params": {}}).encode()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        s.settimeout(0.5)
        try:
            deadline = time.monotonic() + 4
            next_send = 0.0
            while time.monotonic() < deadline:
                if time.monotonic() >= next_send:
                    s.sendto(msg, ("255.255.255.255", WIZ_PORT))
                    next_send = time.monotonic() + 1
                try:
                    data, addr = s.recvfrom(4096)
                    result = json.loads(data).get("result", {})
                except (socket.timeout, ValueError):
                    continue
                if str(result.get("mac", "")).lower() == self.mac:
                    if addr[0] != self.ip:
                        log.info("Bulb %s found at %s", self.mac, addr[0])
                    self.ip = addr[0]
                    return True
        finally:
            s.close()
        log.warning("Bulb %s not found on the network", self.mac)
        return False

    def _send(self, method, params):
        msg = json.dumps({"method": method, "params": params}).encode()
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.6)
        try:
            for _ in range(3):  # UDP: the bulb sometimes misses a packet
                s.sendto(msg, (self.ip, WIZ_PORT))
                try:
                    while True:
                        data, addr = s.recvfrom(4096)
                        if addr[0] != self.ip:
                            continue
                        reply = json.loads(data)
                        if reply.get("method") == method:
                            return reply
                except (socket.timeout, ValueError):
                    continue
        finally:
            s.close()
        return None

    def call(self, method, params=None):
        with self.lock:
            for _ in range(2):
                if self.ip is None and not self._discover():
                    break
                reply = self._send(method, params or {})
                if reply is not None:
                    if "error" in reply:
                        raise BulbError(reply["error"].get("message", "bulb error"))
                    return reply.get("result", {})
                self.ip = None  # Not answering: its address may have changed
            raise BulbError("bulb not reachable")

    def get(self):
        return self.call("getPilot")

    def set(self, **params):
        return self.call("setPilot", params)


# ---------------------------------------------------------------- daylight


def solar_elevation(lat, lon, t):
    """Sun elevation in degrees at epoch t (NOAA approximation)."""
    utc = datetime.fromtimestamp(t, timezone.utc)
    hour = utc.hour + utc.minute / 60 + utc.second / 3600
    g = 2 * math.pi / 365 * (utc.timetuple().tm_yday - 1 + (hour - 12) / 24)
    decl = (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g)
            - 0.006758 * math.cos(2 * g) + 0.000907 * math.sin(2 * g)
            - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))
    eqtime = 229.18 * (0.000075 + 0.001868 * math.cos(g) - 0.032077 * math.sin(g)
                       - 0.014615 * math.cos(2 * g) - 0.040849 * math.sin(2 * g))
    hour_angle = math.radians((hour * 60 + eqtime + 4 * lon) / 4 - 180)
    lat = math.radians(lat)
    cos_zenith = (math.sin(lat) * math.sin(decl)
                  + math.cos(lat) * math.cos(decl) * math.cos(hour_angle))
    return math.degrees(math.asin(max(-1.0, min(1.0, cos_zenith))))


def clear_sky_radiation(elevation):
    """Haurwitz clear-sky model (W/m²), used when there is no forecast."""
    if elevation <= 0:
        return 0.0
    s = math.sin(math.radians(elevation))
    return 1098 * s * math.exp(-0.057 / s)


class Forecast:
    """15-minute solar radiation forecast from Open-Meteo (free, no API key).

    Shortwave radiation already combines the sun's position and the cloud cover,
    which is what decides how much daylight comes through the windows.
    """

    def __init__(self, lat, lon):
        self.lat, self.lon = lat, lon
        self.times, self.values = [], []
        self.updated = None
        self.error = None

    def refresh(self):
        query = urllib.parse.urlencode({
            "latitude": self.lat,
            "longitude": self.lon,
            "minutely_15": "shortwave_radiation",
            "past_days": 1,
            "forecast_days": 2,
            "timeformat": "unixtime",
        })
        url = "https://api.open-meteo.com/v1/forecast?" + query
        try:
            with urllib.request.urlopen(url, timeout=20) as resp:
                data = json.load(resp)["minutely_15"]
            points = [(t - 450, v) for t, v in zip(data["time"], data["shortwave_radiation"])
                      if v is not None]  # Each value is the mean of the preceding 15 min: centre it
            if not points:
                raise ValueError("empty forecast")
            self.times = [p[0] for p in points]
            self.values = [p[1] for p in points]
            self.updated = time.time()
            self.error = None
            return True
        except Exception as exc:  # Network down, DNS not ready at boot, bad reply...
            self.error = str(exc)
            log.warning("Weather forecast refresh failed: %s", exc)
            return False

    def radiation(self, t):
        """Forecast radiation at t, or None outside the forecast range."""
        if not self.times or t < self.times[0] or t > self.times[-1]:
            return None
        i = bisect.bisect_right(self.times, t)
        if i >= len(self.times):
            return self.values[-1]
        t0, t1 = self.times[i - 1], self.times[i]
        v0, v1 = self.values[i - 1], self.values[i]
        return v0 + (v1 - v0) * (t - t0) / (t1 - t0)


# ---------------------------------------------------------------- app


def parse_hhmm(value):
    h, m = value.split(":")
    h, m = int(h), int(m)
    if not (0 <= h < 24 and 0 <= m < 60):
        raise ValueError(value)
    return h * 60 + m


class App:
    def __init__(self, config):
        self.config = config
        self.bulb = Bulb(config["bulb_mac"])
        self.forecast = Forecast(config["latitude"], config["longitude"])
        self.lock = threading.RLock()
        self.refresh_lock = threading.Lock()
        self.next_refresh = 0.0
        self.state_path = os.path.join(STATE_DIR, "state.json")
        self.settings = dict(DEFAULT_SETTINGS)
        self.dark = False
        self.want_on = False
        self.events = deque(maxlen=15)
        self.projector_connected = False
        self.last_projector_disconnect = 0.0
        self._load()

    # --- persistence

    def _load(self):
        try:
            with open(self.state_path) as f:
                saved = json.load(f)
        except (OSError, ValueError):
            return
        self.settings.update({k: v for k, v in saved.get("settings", {}).items()
                              if k in DEFAULT_SETTINGS})
        self.dark = bool(saved.get("dark", False))
        self.want_on = bool(saved.get("want_on", False))
        self.events.extend(saved.get("events", []))

    def _save(self):
        data = {"settings": self.settings, "dark": self.dark, "want_on": self.want_on,
                "events": list(self.events)}
        tmp = self.state_path + ".tmp"
        try:
            with open(tmp, "w") as f:
                json.dump(data, f)
            os.replace(tmp, self.state_path)
        except OSError as exc:
            log.warning("Could not save state: %s", exc)

    def event(self, text):
        log.info(text)
        with self.lock:
            self.events.appendleft({"time": time.time(), "text": text})
            self._save()

    # --- daylight schedule

    def light_level(self, t):
        value = self.forecast.radiation(t)
        if value is not None:
            return value, "forecast"
        elev = solar_elevation(self.config["latitude"], self.config["longitude"], t)
        return clear_sky_radiation(elev), "clear-sky estimate"

    def in_window(self, t):
        local = datetime.fromtimestamp(t)
        now = local.hour * 60 + local.minute
        start = parse_hhmm(self.settings["window_start"])
        end = parse_hhmm(self.settings["window_end"])
        if start <= end:
            return start <= now < end
        return now >= start or now < end  # Window crosses midnight

    def is_dark(self, light, was_dark):
        threshold = self.settings["threshold"]
        return light < threshold * HYSTERESIS if was_dark else light < threshold

    def next_turn_on(self, now):
        """First time in the next 24 h where the schedule would turn the light on."""
        dark, want = self.dark, self.want_on
        step = 5 * 60
        t = now - now % step + step
        while t < now + 24 * 3600:
            dark = self.is_dark(self.light_level(t)[0], dark)
            new_want = dark and self.in_window(t)
            if new_want and not want:
                return t
            want = new_want
            t += step
        return None

    def tick(self):
        now = time.time()
        with self.lock:
            light, _ = self.light_level(now)
            self.dark = self.is_dark(light, self.dark)
            want = self.dark and self.in_window(now)
            if not want or self.want_on:
                self.want_on = want
                self._save()
                return
            # It just got dark (inside the window): act once, then wait for the next time
            if not self.settings["schedule_enabled"]:
                self.want_on = True
                self._save()
                return
        if self.projector_connected:
            self.event("Got dark, but the projector is connected: left the light as it is")
        else:
            try:
                if self.bulb.get().get("state"):
                    self.event("Got dark: light already on, left as it is")
                else:
                    self.bulb.set(state=True, **WARM_WHITE)
                    self.event("Got dark: turned the light on (warm white, 100%)")
            except BulbError as exc:
                log.warning("Schedule could not reach the bulb, retrying next minute: %s", exc)
                return  # want_on stays False, so the next tick tries again
        with self.lock:
            self.want_on = True
            self._save()

    def refresh_forecast(self):
        with self.refresh_lock:  # The loop and the web app may both ask at once
            ok = self.forecast.refresh()
            self.next_refresh = time.time() + (FORECAST_REFRESH if ok else FORECAST_RETRY)
        return ok

    def schedule_loop(self):
        while True:
            if time.time() >= self.next_refresh:
                self.refresh_forecast()
            try:
                self.tick()
            except Exception:
                log.exception("Schedule tick failed")
            time.sleep(TICK_SECONDS)

    def schedule_status(self):
        now = time.time()
        with self.lock:
            light, source = self.light_level(now)
            return {
                **self.settings,
                "light": round(light),
                "source": source,
                "dark": self.dark,
                "in_window": self.in_window(now),
                "triggered": self.want_on,
                "next_on": self.next_turn_on(now),
                "forecast_updated": self.forecast.updated,
                "forecast_error": self.forecast.error,
                "events": list(self.events),
            }

    def update_settings(self, changes):
        new = dict(self.settings)
        if "schedule_enabled" in changes:
            new["schedule_enabled"] = bool(changes["schedule_enabled"])
        if "threshold" in changes:
            threshold = float(changes["threshold"])
            if not 1 <= threshold <= 1000:
                raise ValueError("threshold must be between 1 and 1000 W/m²")
            new["threshold"] = threshold
        for key in ("window_start", "window_end"):
            if key in changes:
                parse_hhmm(changes[key])
                new[key] = changes[key]
        with self.lock:
            self.settings = new
            self._save()
        threading.Thread(target=self.tick, daemon=True).start()

    # --- projector

    def on_projector(self, connected):
        now = time.time()
        was_connected = self.projector_connected
        self.projector_connected = connected
        if not connected:
            if was_connected:
                self.last_projector_disconnect = now
                log.info("Projector disconnected")
            return
        if was_connected:
            return
        if now - self.last_projector_disconnect < RECONNECT_GRACE:
            log.info("Projector reconnected shortly after a disconnect: light left as it is")
            return
        for attempt in range(2):
            try:
                if self.bulb.get().get("state"):
                    self.bulb.set(**MOVIE_LIGHT)
                    self.event("Projector connected: dimmed the light (warm white, 10%)")
                else:
                    self.event("Projector connected: light is off, left as it is")
                return
            except BulbError as exc:
                if attempt:
                    self.event(f"Projector connected, but the bulb did not answer ({exc})")
                else:
                    time.sleep(3)

    def projector_loop(self):
        address = self.config["projector"].upper()
        path = "/org/bluez/hci0/dev_" + address.replace(":", "_")
        match = ("type='signal',interface='org.freedesktop.DBus.Properties',"
                 f"member='PropertiesChanged',path='{path}'")
        while True:
            # Start watching before reading the current state, so no change is missed
            proc = subprocess.Popen(["dbus-monitor", "--system", match],
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
            try:
                out = subprocess.run(
                    ["busctl", "get-property", "org.bluez", path, "org.bluez.Device1", "Connected"],
                    capture_output=True, text=True, timeout=10).stdout.strip()
                connected = out == "b true"
                if connected != self.projector_connected:
                    # Already connected at startup: not a new session, don't touch the light
                    self.projector_connected = connected
                    log.info("Projector is %s", "connected" if connected else "not connected")
            except (subprocess.TimeoutExpired, OSError):
                pass
            key = False
            for line in proc.stdout:
                line = line.strip()
                if line == 'string "Connected"':
                    key = True
                    continue
                if key and "boolean" in line:
                    threading.Thread(target=self.on_projector,
                                     args=("boolean true" in line,), daemon=True).start()
                key = False
            proc.wait()
            log.warning("dbus-monitor exited, restarting in 5 s")
            time.sleep(5)


# ---------------------------------------------------------------- web


def light_params(body):
    """Translate a web app request into setPilot parameters."""
    if body.get("on") is False:
        return {"state": False}
    params = {"state": True}
    if "dimming" in body:
        params["dimming"] = max(10, min(100, int(body["dimming"])))
    if "temp" in body:
        params["temp"] = max(2200, min(6500, int(body["temp"])))
    elif "color" in body:
        for channel in ("r", "g", "b"):
            params[channel] = max(0, min(255, int(body["color"][channel])))
    return params  # A plain {"on": true} keeps the last colour and brightness


def make_handler(app):
    with open(os.path.join(STATIC_DIR, "index.html"), "rb") as f:
        index_html = f.read()

    class Handler(BaseHTTPRequestHandler):
        server_version = "wizlight"

        def log_message(self, fmt, *args):
            pass  # Polled every few seconds: keep the journal quiet

        def _json(self, code, data):
            body = json.dumps(data).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _state(self):
            try:
                bulb = app.bulb.get()
                bulb["ip"] = app.bulb.ip
            except BulbError as exc:
                bulb = {"error": str(exc)}
            return {"bulb": bulb, "schedule": app.schedule_status(),
                    "projector": {"connected": app.projector_connected}}

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(index_html)))
                self.end_headers()
                self.wfile.write(index_html)
            elif self.path == "/api/state":
                self._json(200, self._state())
            else:
                self._json(404, {"error": "not found"})

        def do_POST(self):
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/api/light":
                    app.bulb.set(**light_params(body))
                elif self.path == "/api/settings":
                    app.update_settings(body)
                elif self.path == "/api/weather/refresh":
                    if not app.refresh_forecast():
                        return self._json(502, {"error": "Weather update failed: " + app.forecast.error})
                    app.tick()  # Apply the new forecast right away
                else:
                    return self._json(404, {"error": "not found"})
            except BulbError as exc:
                return self._json(502, {"error": str(exc)})
            except (ValueError, KeyError, TypeError) as exc:
                return self._json(400, {"error": str(exc)})
            self._json(200, self._state())

    return Handler


def load_config():
    config = dict(DEFAULT_CONFIG)
    try:
        with open(CONFIG_PATH) as f:
            config.update(json.load(f))
    except FileNotFoundError:
        log.info("No %s, using defaults", CONFIG_PATH)
    return config


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    os.makedirs(STATE_DIR, exist_ok=True)
    app = App(load_config())
    threading.Thread(target=app.schedule_loop, daemon=True).start()
    threading.Thread(target=app.projector_loop, daemon=True).start()
    server = ThreadingHTTPServer(("", int(app.config["port"])), make_handler(app))
    server.daemon_threads = True
    log.info("Web app on port %s", app.config["port"])
    server.serve_forever()


if __name__ == "__main__":
    main()
