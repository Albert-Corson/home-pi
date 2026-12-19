#!/usr/bin/env python3
"""Control a WiZ bulb from the Raspberry Pi.

- Finds the bulb by its MAC address (its IP can change).
- Serves a small web app to control it.
- Turns it on (warm white, brightness set in the app) when the apartment gets dark, estimated from
  the weather forecast (solar radiation) and the time of day.
- Optionally dims it when a chosen Bluetooth device (e.g. a TV) connects to the Pi, if it was on,
  and then doesn't turn it on by itself while that device is connected. Set up in the web app.
- Only turns it on when someone is home: presence = one of the listed phones
  answered on the Wi-Fi recently (unicast ARP checks by the kernel).

Standard library only, so it runs on the Pi without a virtualenv.
"""

import bisect
import json
import logging
import math
import os
import re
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
    # A locked iPhone can stay silent for minutes: only call it gone after this long
    "away_after_minutes": 15,
}
DEFAULT_SETTINGS = {
    "schedule_enabled": True,
    "threshold": 50,          # Outdoor solar radiation (W/m²) below which it is dark inside
    "window_start": "07:00",  # Only turn on automatically between these times
    "window_end": "23:00",
    "auto_dimming": 100,      # Brightness (%) when it turns on by itself
    "phones": [],             # [{"name", "mac"}]; empty = presence not used, always "home"
    "bt_enabled": True,       # React to the Bluetooth device below at all
    "bt_device": "",          # Its address (AA:BB:...); "" = none chosen
    "bt_dimming": 10,         # Brightness (%) set when it connects
}

WIZ_PORT = 38899
WARM_WHITE_TEMP = 2700
HYSTERESIS = 1.5            # Dark ends only above threshold * 1.5, so passing clouds don't flap
TICK_SECONDS = 60
FORECAST_REFRESH = 30 * 60
FORECAST_RETRY = 5 * 60
RECONNECT_GRACE = 120       # A reconnect this soon after a disconnect (watchdog reset) is not a new session
PRESENCE_INTERVAL = 30      # Seconds between phone checks
SWEEP_INTERVAL = 5 * 60     # At most one subnet sweep this often, to find a phone's new address
MAC_RE = re.compile(r"^([0-9a-f]{2}:){5}[0-9a-f]{2}$")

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


# ---------------------------------------------------------------- presence


def norm_mac(mac):
    mac = str(mac).strip().lower().replace("-", ":")
    if not MAC_RE.match(mac):
        raise ValueError(f"not a valid address: {mac!r} (expected aa:bb:cc:dd:ee:ff)")
    return mac


def neighbors():
    """The kernel's ARP table: {mac: [(ip, state), ...]}."""
    try:
        out = subprocess.run(["ip", "-4", "neigh", "show"], capture_output=True,
                             text=True, timeout=5).stdout
    except (subprocess.TimeoutExpired, OSError):
        return {}
    table = {}
    for line in out.splitlines():
        parts = line.split()
        if "lladdr" in parts:
            mac = parts[parts.index("lladdr") + 1].lower()
            table.setdefault(mac, []).append((parts[0], parts[-1]))
    return table


def poke(ips):
    """Send an empty UDP packet to each address. For an address the kernel already knows
    (STALE), this makes it re-check the device with *unicast* ARP after ~5 s. A locked
    iPhone answers unicast ARP but ignores broadcast ARP (arping) and ping."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        for ip in ips:
            try:
                s.sendto(b"", (ip, 9))  # Discard port; only the ARP check matters
            except OSError:
                pass
    finally:
        s.close()


def reachable_ip(table, mac):
    """Address at which `mac` was just confirmed by the kernel, or None."""
    return next((ip for ip, state in table.get(mac, []) if state == "REACHABLE"), None)


def sweep():
    """Make the kernel resolve every address of the /24, so phones appear in the ARP table."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # Picks the outgoing interface; sends nothing
        own = s.getsockname()[0]
        prefix = own.rsplit(".", 1)[0]
        for i in range(1, 255):
            ip = f"{prefix}.{i}"
            if ip != own:
                try:
                    s.sendto(b"", (ip, 9))  # Discard port; only the ARP lookup matters
                except OSError:
                    pass
    except OSError as exc:
        log.warning("Network sweep failed: %s", exc)
    finally:
        s.close()
    time.sleep(4)


_hostnames = {}


def hostname(ip):
    """Name Pi-hole/the router knows the device by (e.g. iPhone.lan), or ''."""
    if ip not in _hostnames:
        try:
            _hostnames[ip] = socket.gethostbyaddr(ip)[0].removesuffix(".lan")
        except OSError:
            _hostnames[ip] = ""
    return _hostnames[ip]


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
        # Before 2026-12-19 the device was the "projector" key of /etc/wizlight.json: it is the
        # initial value until the web app saves a choice to state.json
        if config.get("projector"):
            self.settings["bt_device"] = config["projector"].upper()
        self.dark = False
        self.dusk = False       # Dark and inside the active hours
        self.want_on = False    # Dusk and someone home: the light should have been turned on
        self.events = deque(maxlen=30)
        self.bt_connected = False
        self.bt_name = None     # The device's name in BlueZ, None if BlueZ doesn't know it
        self.last_bt_disconnect = 0.0
        self.bt_generation = 0  # Bumped when the Bluetooth settings change: stale events are ignored
        self.bt_wake = threading.Event()
        self.bt_proc = None
        self.seen = {}          # mac -> {"ip", "last_seen"}
        self.phone_present = {}
        self.last_sweep = 0.0
        self._load()
        self.phone_present = {p["mac"]: p["present"] for p in self.presence()[1]}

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
        self.dusk = bool(saved.get("dusk", self.want_on))
        self.seen = saved.get("seen", {})
        self.events.extend(saved.get("events", []))

    def _save(self):
        data = {"settings": self.settings, "dark": self.dark, "want_on": self.want_on,
                "dusk": self.dusk, "seen": self.seen, "events": list(self.events)}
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
        """Next time in 24 h that it gets dark inside the active hours (presence not counted)."""
        dark, want = self.dark, self.dusk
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
        """Turn the light on once when it gets dark with someone home, or when someone
        comes home after dark. Turning it off by hand then sticks until the next time."""
        now = time.time()
        with self.lock:
            light, _ = self.light_level(now)
            self.dark = self.is_dark(light, self.dark)
            prev_dusk = self.dusk
            self.dusk = self.dark and self.in_window(now)
            got_dark = self.dusk and not prev_dusk
            home, _ = self.presence(now)
            want = self.dusk and home is not False
            enabled = self.settings["schedule_enabled"]
            if not want or self.want_on or not enabled:
                self.want_on = want
                self._save()
                if got_dark and home is False and enabled:
                    self.event("Got dark, but nobody is home: "
                               "the light will turn on when someone comes back")
                return
            reason = "Got dark" if got_dark else "Someone came home after dark"
        if self.settings["bt_enabled"] and self.bt_connected:
            self.event(f"{reason}, but {self.bt_label()} is connected: left the light as it is")
        else:
            try:
                if self.bulb.get().get("state"):
                    self.event(f"{reason}: light already on, left as it is")
                else:
                    dimming = self.settings["auto_dimming"]
                    self.bulb.set(state=True, temp=WARM_WHITE_TEMP, dimming=dimming)
                    self.event(f"{reason}: turned the light on (warm white, {dimming}%)")
            except BulbError as exc:
                log.warning("Schedule could not reach the bulb, retrying next minute: %s", exc)
                with self.lock:
                    self.dusk = prev_dusk  # Retry next tick, with the same reason
                return  # want_on stays False, so the next tick tries again
        with self.lock:
            self.want_on = True
            self._save()

    def resync(self):
        """Accept the current situation without acting, after a settings change that
        would otherwise look like 'someone came home' (e.g. removing the last phone)."""
        with self.lock:
            home, _ = self.presence()
            self.want_on = self.dusk and home is not False
            self._save()

    # --- presence

    def presence(self, now=None):
        """(home, phones): home is None when no phone is listed (presence not used)."""
        now = now or time.time()
        away = float(self.config["away_after_minutes"]) * 60
        rows = []
        for phone in self.settings["phones"]:
            seen = self.seen.get(phone["mac"], {})
            last = seen.get("last_seen")
            rows.append({**phone, "ip": seen.get("ip"), "last_seen": last,
                         "present": bool(last and now - last < away)})
        if not rows:
            return None, rows
        return any(r["present"] for r in rows), rows

    def check_presence(self):
        macs = [p["mac"] for p in self.settings["phones"]]
        if not macs:
            return
        found = {}

        def collect(table):
            for mac in macs:
                if mac not in found and (ip := reachable_ip(table, mac)):
                    found[mac] = ip

        table = neighbors()
        collect(table)  # Recent traffic (e.g. DNS queries to Pi-hole) already confirmed them
        missing = [mac for mac in macs if mac not in found]
        if missing:
            ips = [ip for mac in missing for ip, _ in table.get(mac, [])]
            ips += [self.seen[mac]["ip"] for mac in missing if self.seen.get(mac, {}).get("ip")]
            poke(dict.fromkeys(ips))
            time.sleep(7)  # Kernel waits ~5 s (DELAY) before its unicast probe
            collect(neighbors())
        missing = [mac for mac in macs if mac not in found]
        if missing and time.time() - self.last_sweep > SWEEP_INTERVAL:
            # The phone may have a new address: look for it on the whole network
            self.last_sweep = time.time()
            sweep()
            collect(neighbors())
        now = time.time()
        changed = False
        with self.lock:
            for mac, ip in found.items():
                self.seen[mac] = {"ip": ip, "last_seen": now}
            for phone in self.presence()[1]:
                was = self.phone_present.get(phone["mac"])
                if was is not None and was != phone["present"]:
                    changed = True
                    if phone["present"]:
                        self.event(f"{phone['name']} came home")
                    else:
                        self.event(f"{phone['name']} left (not seen for "
                                   f"{self.config['away_after_minutes']} min)")
                self.phone_present[phone["mac"]] = phone["present"]
            self._save()
        if changed:
            self.tick()  # React to an arrival right away

    def presence_loop(self):
        while True:
            try:
                self.check_presence()
            except Exception:
                log.exception("Presence check failed")
            time.sleep(PRESENCE_INTERVAL)

    def devices(self):
        """Devices currently on the network, to pick phones from."""
        if time.time() - self.last_sweep > 60:
            self.last_sweep = time.time()
            sweep()
        listed = {p["mac"] for p in self.settings["phones"]}
        rows = []
        for mac, entries in neighbors().items():
            if mac == ":".join(self.bulb.mac[i:i + 2] for i in range(0, 12, 2)):
                continue
            ip = entries[0][0]
            rows.append({"mac": mac, "ip": ip, "name": hostname(ip), "listed": mac in listed})
        phone_words = ("iphone", "android", "pixel", "galaxy", "phone", "xiaomi", "oneplus")
        rows.sort(key=lambda r: (not any(w in r["name"].lower() for w in phone_words),
                                 r["name"] == "", r["name"].lower(), r["ip"]))
        return rows

    def add_phone(self, mac, name):
        mac = norm_mac(mac)
        name = str(name or "").strip()[:40] or hostname(self.seen.get(mac, {}).get("ip", "")) or mac
        with self.lock:
            phones = [p for p in self.settings["phones"] if p["mac"] != mac]
            self.settings = {**self.settings, "phones": phones + [{"name": name, "mac": mac}]}
            # Assume it's here: it's normally added from home, and an unknown phone
            # must not look like an arrival a minute later
            self.seen.setdefault(mac, {})["last_seen"] = time.time()
            self.phone_present[mac] = True
            self.resync()
        self.event(f"Phone added: {name}")

    def remove_phone(self, mac):
        mac = norm_mac(mac)
        with self.lock:
            phones = self.settings["phones"]
            name = next((p["name"] for p in phones if p["mac"] == mac), mac)
            self.settings = {**self.settings,
                             "phones": [p for p in phones if p["mac"] != mac]}
            self.seen.pop(mac, None)
            self.phone_present.pop(mac, None)
            self.resync()
        self.event(f"Phone removed: {name}")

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
            home, phones = self.presence(now)
            return {
                **self.settings,
                "light": round(light),
                "source": source,
                "dark": self.dark,
                "in_window": self.in_window(now),
                "triggered": self.want_on,
                "home": home,
                "phones": phones,
                "away_after_minutes": self.config["away_after_minutes"],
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
        if "auto_dimming" in changes:
            dimming = int(changes["auto_dimming"])
            if not 10 <= dimming <= 100:
                raise ValueError("brightness must be between 10 and 100%")
            new["auto_dimming"] = dimming
        for key in ("window_start", "window_end"):
            if key in changes:
                parse_hhmm(changes[key])
                new[key] = changes[key]
        if "bt_enabled" in changes:
            new["bt_enabled"] = bool(changes["bt_enabled"])
        if "bt_device" in changes:
            new["bt_device"] = norm_mac(changes["bt_device"]).upper() if changes["bt_device"] else ""
        if "bt_dimming" in changes:
            dimming = int(changes["bt_dimming"])
            if not 10 <= dimming <= 100:
                raise ValueError("brightness must be between 10 and 100%")
            new["bt_dimming"] = dimming
        with self.lock:
            old = self.settings
            self.settings = new
            self._save()
        if (old["bt_enabled"], old["bt_device"]) != (new["bt_enabled"], new["bt_device"]):
            self.restart_bt_watch()
            if not new["bt_enabled"]:
                self.event("Bluetooth device: no longer watched")
            elif new["bt_device"]:
                self.event(f"Bluetooth device: now watching {new['bt_device']}")
        threading.Thread(target=self.tick, daemon=True).start()

    # --- Bluetooth device

    def bt_label(self):
        return self.bt_name or self.settings["bt_device"] or "the Bluetooth device"

    def bt_status(self):
        return {"enabled": self.settings["bt_enabled"], "address": self.settings["bt_device"],
                "name": self.bt_name, "dimming": self.settings["bt_dimming"],
                "connected": self.settings["bt_enabled"] and self.bt_connected}

    def restart_bt_watch(self):
        """Apply new Bluetooth settings: the watcher starts over with them."""
        with self.lock:
            self.bt_generation += 1
            self.bt_connected = False
            self.last_bt_disconnect = 0.0
            self.bt_wake.set()
            proc = self.bt_proc
        if proc:
            proc.terminate()

    def on_bt(self, connected, generation):
        now = time.time()
        with self.lock:
            if generation != self.bt_generation:
                return  # Settings changed since this event was read
            was_connected = self.bt_connected
            self.bt_connected = connected
        label = self.bt_label()
        if not connected:
            if was_connected:
                self.last_bt_disconnect = now
                log.info("%s disconnected", label)
            return
        if was_connected:
            return
        if now - self.last_bt_disconnect < RECONNECT_GRACE:
            log.info("%s reconnected shortly after a disconnect: light left as it is", label)
            return
        dimming = self.settings["bt_dimming"]
        for attempt in range(2):
            try:
                if self.bulb.get().get("state"):
                    self.bulb.set(temp=WARM_WHITE_TEMP, dimming=dimming)
                    self.event(f"{label} connected: dimmed the light (warm white, {dimming}%)")
                else:
                    self.event(f"{label} connected: light is off, left as it is")
                return
            except BulbError as exc:
                if attempt:
                    self.event(f"{label} connected, but the bulb did not answer ({exc})")
                else:
                    time.sleep(3)

    def bt_loop(self):
        """Watch the chosen device's connection in BlueZ. Idle (no dbus-monitor) when the
        feature is off or no device is chosen; restarts whenever the settings change."""
        while True:
            with self.lock:
                self.bt_wake.clear()
                generation = self.bt_generation
                address = self.settings["bt_device"] if self.settings["bt_enabled"] else ""
            if not address:
                self.bt_name = None
                self.bt_wake.wait()
                continue
            path = "/org/bluez/hci0/dev_" + address.replace(":", "_")
            match = ("type='signal',interface='org.freedesktop.DBus.Properties',"
                     f"member='PropertiesChanged',path='{path}'")
            # Start watching before reading the current state, so no change is missed
            try:
                proc = subprocess.Popen(["dbus-monitor", "--system", match], text=True,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            except OSError as exc:
                log.warning("Cannot watch Bluetooth (%s), retrying in 60 s", exc)
                self.bt_wake.wait(60)
                continue
            with self.lock:
                self.bt_proc = proc
                if self.bt_wake.is_set():
                    proc.terminate()  # Settings changed meanwhile
            device = next((d for d in bluetooth_devices() if d["address"] == address), None)
            with self.lock:
                if generation == self.bt_generation:
                    self.bt_name = device["name"] if device else None
                    connected = bool(device and device["connected"])
                    if connected != self.bt_connected:
                        # Already connected when the watch starts: not a new session, don't
                        # touch the light
                        self.bt_connected = connected
                        log.info("%s is %s", self.bt_label(),
                                 "connected" if connected else "not connected")
            key = False
            for line in proc.stdout:
                line = line.strip()
                if line == 'string "Connected"':
                    key = True
                    continue
                if key and "boolean" in line:
                    threading.Thread(target=self.on_bt, args=("boolean true" in line, generation),
                                     daemon=True).start()
                key = False
            proc.wait()
            with self.lock:
                self.bt_proc = None
            if self.bt_wake.is_set():
                continue
            log.warning("dbus-monitor exited, restarting in 5 s")
            self.bt_wake.wait(5)


def bluetooth_devices():
    """Devices BlueZ knows (paired or seen): [{"address", "name", "paired", "connected"}]."""
    try:
        out = subprocess.run(
            ["busctl", "--json=short", "call", "org.bluez", "/",
             "org.freedesktop.DBus.ObjectManager", "GetManagedObjects"],
            capture_output=True, text=True, timeout=10).stdout
        objects = json.loads(out)["data"][0]
    except (subprocess.TimeoutExpired, OSError, ValueError, KeyError, IndexError):
        return []
    rows = []
    for interfaces in objects.values():
        dev = interfaces.get("org.bluez.Device1")
        if not dev or "Address" not in dev:
            continue
        value = lambda key, default: dev.get(key, {}).get("data", default)
        rows.append({"address": value("Address", "").upper(),
                     "name": value("Alias", "") or value("Name", ""),
                     "paired": bool(value("Paired", False)),
                     "connected": bool(value("Connected", False))})
    rows.sort(key=lambda r: (not r["connected"], not r["paired"], r["name"].lower()))
    return rows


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
                    "bluetooth": app.bt_status()}

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(index_html)))
                self.end_headers()
                self.wfile.write(index_html)
            elif self.path == "/api/state":
                self._json(200, self._state())
            elif self.path == "/api/devices":
                self._json(200, {"devices": app.devices()})
            elif self.path == "/api/bluetooth/devices":
                chosen = app.settings["bt_device"]
                devices = [d for d in bluetooth_devices() if d["paired"] or d["address"] == chosen]
                app.bt_name = next((d["name"] for d in devices if d["address"] == chosen),
                                   app.bt_name)
                self._json(200, {"devices": devices})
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
                elif self.path == "/api/phones":
                    if "add" in body:
                        app.add_phone(body["add"].get("mac"), body["add"].get("name"))
                    elif "remove" in body:
                        app.remove_phone(body["remove"])
                    else:
                        raise ValueError("expected 'add' or 'remove'")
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
    threading.Thread(target=app.bt_loop, daemon=True).start()
    threading.Thread(target=app.presence_loop, daemon=True).start()
    server = ThreadingHTTPServer(("", int(app.config["port"])), make_handler(app))
    server.daemon_threads = True
    log.info("Web app on port %s", app.config["port"])
    server.serve_forever()


if __name__ == "__main__":
    main()
