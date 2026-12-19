#!/usr/bin/env python3
"""Web page of the Bluetooth receiver (a source device's audio on the speakers).

- Shows which device is connected and streaming, the audio delay, how well the
  Bluetooth stream keeps up and the recent dropouts.
- Manages the paired devices: pairing window for a new one, connect, disconnect,
  forget, and the *target*: the source the receiver calls by itself (auto-connect
  here, call-back after a chip reset in the watchdog). The target is stored in
  STATE_DIR/target (one MAC address), which watchdog.sh reads too.
- Has a button that resets the Bluetooth chip (dispotify-bt-reset.service).

Standard library only, so it runs on the Pi without a virtualenv.
Runs as root: RSSI/link quality, the journal, the reset and pairing all need it.
Served behind the home.local proxy under /bluetooth/: the page uses relative URLs.
"""

import json
import logging
import os
import re
import subprocess
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

PORT = int(os.environ.get("BTSTATUS_PORT", "8081"))
STATIC_DIR = os.path.dirname(os.path.abspath(__file__))
# systemd's StateDirectory= sets STATE_DIRECTORY
STATE_DIR = os.environ.get("STATE_DIRECTORY", "/var/lib/btstatus")
TARGET_FILE = os.path.join(STATE_DIR, "target")
RESET_UNIT = "dispotify-bt-reset.service"
# Bluetooth speakers used as *outputs* are declared here (pcm.bluetooth): never forget them
ASOUND_CONF = "/etc/asound.conf"

POLL_INTERVAL = 2       # seconds between status samples
CHIP_CHECK_INTERVAL = 10
HISTORY_SECONDS = 30 * 60
SAMPLE_EVERY = 10       # one history point every 10 s (180 points for 30 min)
PAIRING_SECONDS = 120
AUTOCONNECT_BACKOFF = (30, 60, 120, 300, 600)   # seconds between tries while the target is away

UUID_AUDIO_SOURCE = "0000110a-0000-1000-8000-00805f9b34fb"   # the device can send audio to us
UUID_AUDIO_SINK = "0000110b-0000-1000-8000-00805f9b34fb"     # the device is a speaker
MAC_RE = re.compile(r"^[0-9A-F]{2}(:[0-9A-F]{2}){5}$")

log = logging.getLogger("btstatus")


def run(*cmd, timeout=5):
    """Run a command, return its stdout ("" on any failure)."""
    try:
        # stdin=DEVNULL: bluetoothctl turns interactive (never exits) on a terminal-like stdin
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout,
                              stdin=subprocess.DEVNULL).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def bluetoothctl(*args, timeout=10, success=None):
    """Run a one-shot bluetoothctl command, return (ok, output)."""
    try:
        proc = subprocess.run(["bluetoothctl", *args], capture_output=True, text=True,
                              timeout=timeout, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return False, "timeout"
    except OSError as exc:
        return False, str(exc)
    out = re.sub(r"\x1b\[[0-9;]*m", "", proc.stdout + proc.stderr)
    ok = proc.returncode == 0 and not re.search(r"\bFailed\b|not available|Error", out)
    if success and success in out:
        ok = True
    return ok, out.strip()


def parse_fields(text):
    """'Key: value' lines -> dict."""
    fields = {}
    for line in text.splitlines():
        key, sep, value = line.strip().partition(": ")
        if sep:
            fields[key] = value.strip()
    return fields


def bluez_objects():
    """BlueZ's whole object tree in one D-Bus call (read-only, ~50 ms)."""
    out = run("busctl", "--json=short", "call", "org.bluez", "/",
              "org.freedesktop.DBus.ObjectManager", "GetManagedObjects")
    try:
        return json.loads(out)["data"][0]
    except (ValueError, KeyError, IndexError, TypeError):
        return None


def prop(ifaces, iface, name, default=None):
    value = ifaces.get(iface, {}).get(name)
    return value["data"] if isinstance(value, dict) and "data" in value else default


def protected_devices():
    """MAC -> reason for the paired devices that must never be forgotten."""
    try:
        with open(ASOUND_CONF) as f:
            text = f.read()
    except OSError:
        return {}
    reason = "Enceinte Bluetooth déclarée comme sortie audio dans /etc/asound.conf"
    return {mac.upper(): reason
            for mac in re.findall(r'device\s+"([0-9A-Fa-f:]{17})"', text)}


def read_target():
    try:
        with open(TARGET_FILE) as f:
            value = f.read().strip().upper()
    except OSError:
        return None
    return value if MAC_RE.match(value) else None


def write_target(address):
    os.makedirs(STATE_DIR, exist_ok=True)
    tmp = TARGET_FILE + ".tmp"
    with open(tmp, "w") as f:
        f.write((address or "") + "\n")
    os.replace(tmp, TARGET_FILE)


class Monitor:
    def __init__(self):
        self.lock = threading.Lock()
        self.events = deque(maxlen=50)              # (time, kind, text) shown on the page
        self.dropouts = deque()                     # timestamps of playback underruns
        self.history = deque(maxlen=HISTORY_SECONDS // SAMPLE_EVERY)
        self.expected_bps = None                    # from BlueALSA's "SBC setup" log line
        self.chip_ok = True
        self.chip_checked = 0.0
        self.status = {}
        self.rx_window = deque()                    # (time, bytes) over the last 10 s
        self.last_reset = None
        self.reset_phase = None                     # "reload" / "reconnect" while resetting
        self.devices = []                           # paired devices, from BlueZ
        self.names = {}                             # MAC -> name, for event texts
        self.adapter = {}
        self.protected = {}
        self.protected_read = 0.0
        self.target = read_target()
        # One device action (connect, disconnect, forget, auto-connect) at a time
        self.action = None                          # {"kind", "address", "started"}
        self.action_lock = threading.Lock()
        # Auto-connect to the target
        self.auto_paused = None                     # when the user disconnected the target by hand
        self.auto_next = 0.0
        self.auto_failures = 0
        # Pairing window
        self.pairing_until = None
        self.pairing_new = []                       # MACs paired during the current/last window
        self.pairing_stop = threading.Event()

    def name_of(self, address):
        return self.names.get(address, address)

    def event(self, kind, text, when=None):
        with self.lock:
            self.events.append((when or time.time(), kind, text))

    # --- journal: dropouts, stream start/stop, resets

    def journal_loop(self):
        # "+" ORs the matches (-u and -t together would AND them)
        cmd = ["journalctl", "-f", "-o", "json", "--since", "-30min",
               "_SYSTEMD_UNIT=bluealsa.service", "+",
               "_SYSTEMD_UNIT=bluealsa-aplay.service", "+",
               "SYSLOG_IDENTIFIER=dispotify-bt-watchdog"]
        while True:
            try:
                with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True,
                                      stdin=subprocess.DEVNULL) as proc:
                    for line in proc.stdout:
                        self.on_journal(json.loads(line))
            except (OSError, ValueError) as exc:
                log.warning("journal reader stopped: %s", exc)
            time.sleep(5)

    def on_journal(self, entry):
        message = entry.get("MESSAGE")
        if not isinstance(message, str):
            return
        when = int(entry.get("__REALTIME_TIMESTAMP", "0")) / 1e6
        mac = re.search(r"([0-9A-F]{2}(?::[0-9A-F]{2}){5})", message.upper())
        who = self.name_of(mac.group(1)) if mac else "La source"
        with self.lock:
            if "PCM underrun" in message:
                self.dropouts.append(when)
            elif "SBC setup" in message:
                match = re.search(r"=> (\d+) bps", message)
                if match:
                    self.expected_bps = int(match.group(1))
            elif "Starting transport" in message:
                self.events.append((when, "info", "La source a commencé à envoyer du son"))
            elif "Closing A2DP transport" in message:
                self.events.append((when, "info", "La source a arrêté d'envoyer du son"))
            elif "not responding" in message:
                self.events.append((when, "bad", "Puce Bluetooth bloquée : reset automatique"))
                self.last_reset = when
                self.reset_phase = "reload"
            elif "manual reset requested" in message:
                self.events.append((when, "warn", "Reset manuel de la puce Bluetooth"))
                self.last_reset = when
                self.reset_phase = "reload"
            elif "hci0 reset done" in message:
                self.events.append((when, "info", "Puce Bluetooth redémarrée"))
                self.reset_phase = "reconnect"
            elif message.startswith("reconnected"):
                self.events.append((when, "good", f"{who} reconnecté après le reset"))
                self.reset_phase = None
            elif message.startswith("could not reconnect"):
                self.events.append((when, "warn", f"{who} injoignable après le reset : est-il allumé ?"))
                self.reset_phase = None

    # --- periodic sampling

    def poll_loop(self):
        last_sample = 0.0
        while True:
            try:
                self.poll()
                self.maybe_autoconnect()
            except Exception:
                log.exception("poll failed")
            now = time.time()
            if now - last_sample >= SAMPLE_EVERY:
                last_sample = now
                self.sample_history(now)
            time.sleep(POLL_INTERVAL)

    def read_devices(self, now):
        if now - self.protected_read >= 60:
            self.protected_read = now
            self.protected = protected_devices()
        objects = bluez_objects()
        if objects is None:
            return None
        devices, adapter = [], {}
        for path, ifaces in objects.items():
            if path == "/org/bluez/hci0":
                adapter = {key: prop(ifaces, "org.bluez.Adapter1", key)
                           for key in ("Powered", "Discoverable", "Pairable", "Alias")}
            if "org.bluez.Device1" not in ifaces or not path.startswith("/org/bluez/hci0/"):
                continue
            get = lambda key, default=None: prop(ifaces, "org.bluez.Device1", key, default)
            if not (get("Paired") or get("Bonded")):
                continue                            # only seen nearby, not paired
            address = get("Address", "").upper()
            uuids = [u.lower() for u in get("UUIDs", [])]
            devices.append({
                "address": address,
                "name": get("Alias") or get("Name") or address,
                "connected": bool(get("Connected")),
                "trusted": bool(get("Trusted")),
                "icon": get("Icon"),
                # Unknown services (empty list): let the user try it as a source anyway
                "source": UUID_AUDIO_SOURCE in uuids or not uuids,
                "a2dp_source": UUID_AUDIO_SOURCE in uuids,
                "speaker": UUID_AUDIO_SINK in uuids and UUID_AUDIO_SOURCE not in uuids,
                "protected": self.protected.get(address),
            })
        devices.sort(key=lambda d: (not d["connected"], d["name"].lower()))
        return devices, adapter

    def poll(self):
        now = time.time()

        result = self.read_devices(now)
        if result is not None:
            devices, adapter = result
            with self.lock:
                self.devices, self.adapter = devices, adapter
                self.names.update({d["address"]: d["name"] for d in devices})
        devices = self.devices
        connected = [{"address": d["address"], "name": d["name"]} for d in devices if d["connected"]]

        stream = None
        for path in run("bluealsa-cli", "list-pcms").split():
            if "a2dpsnk" not in path:
                continue
            info = parse_fields(run("bluealsa-cli", "info", path))
            delay = re.match(r"([\d.]+)", info.get("Delay", ""))
            dev = re.search(r"/dev_([0-9A-Fa-f_]{17})/", path)
            address = dev.group(1).replace("_", ":").upper() if dev else None
            candidate = {
                "address": address,
                "name": self.name_of(address) if address else None,
                "running": info.get("Running") == "true",
                "delay_ms": float(delay.group(1)) if delay else None,
                "rate": info.get("Sampling"),
                "codec": info.get("Selected codec") or info.get("Codec"),
            }
            if stream is None or (candidate["running"] and not stream["running"]):
                stream = candidate

        # Incoming Bluetooth data (kernel counter, no HCI command involved)
        rx = re.search(r"RX bytes:(\d+)", run("hciconfig", "hci0"))
        rx_bps = None
        if rx:
            self.rx_window.append((now, int(rx.group(1))))
            while self.rx_window and now - self.rx_window[0][0] > 10:
                self.rx_window.popleft()
            (t0, b0), (t1, b1) = self.rx_window[0], self.rx_window[-1]
            if t1 - t0 >= 4 and b1 >= b0:
                rx_bps = (b1 - b0) * 8 / (t1 - t0)

        if now - self.chip_checked >= CHIP_CHECK_INTERVAL:
            self.chip_checked = now
            # Read Local Name: a frozen chip never answers (same probe as the watchdog)
            self.chip_ok = "Name:" in run("hciconfig", "hci0", "name", timeout=10)

        # Signal of the device we hear from: the streaming one, else the target, else any
        rssi = link_quality = None
        measured = None
        if connected and self.chip_ok:
            addresses = [c["address"] for c in connected]
            if stream and stream["running"] and stream["address"] in addresses:
                measured = stream["address"]
            elif self.target in addresses:
                measured = self.target
            else:
                measured = addresses[0]
            match = re.search(r"RSSI return value: (-?\d+)", run("hcitool", "rssi", measured))
            rssi = int(match.group(1)) if match else None
            match = re.search(r"Link quality: (\d+)", run("hcitool", "lq", measured))
            link_quality = int(match.group(1)) if match else None

        resetting = run("systemctl", "is-active", RESET_UNIT).strip() in ("active", "activating")

        with self.lock:
            while self.dropouts and now - self.dropouts[0] > HISTORY_SECONDS:
                self.dropouts.popleft()
            streaming = bool(stream and stream["running"])
            ratio = None
            if streaming and rx_bps is not None and self.expected_bps:
                ratio = rx_bps / self.expected_bps
            self.status = {
                "time": now,
                "chip_ok": self.chip_ok,
                "resetting": resetting,
                "reset_phase": self.reset_phase if resetting else None,
                "connected": connected,
                "stream": stream,
                "streaming": streaming,
                "rx_kbps": round(rx_bps / 1000) if rx_bps is not None else None,
                "expected_kbps": round(self.expected_bps / 1000) if self.expected_bps else None,
                "rx_ratio": round(ratio, 2) if ratio is not None else None,
                "rssi": rssi,
                "link_quality": link_quality,
                "signal_of": self.name_of(measured) if measured else None,
                "dropouts_1min": sum(1 for t in self.dropouts if now - t <= 60),
                "dropouts_5min": sum(1 for t in self.dropouts if now - t <= 300),
                "last_reset": self.last_reset,
            }
            self.status["quality"] = self.rate(self.status)

    @staticmethod
    def rate(status):
        """Overall health: good / warn / bad / idle."""
        if not status["chip_ok"]:
            return "bad"
        if not status["streaming"]:
            return "idle"
        level = "good"
        if status["dropouts_1min"] > 5 or (status["rx_ratio"] is not None and status["rx_ratio"] < 0.8):
            return "bad"
        if status["dropouts_5min"] > 0 or (status["rx_ratio"] is not None and status["rx_ratio"] < 0.95):
            level = "warn"
        return level

    def sample_history(self, now):
        with self.lock:
            s = self.status
            if not s:
                return
            self.history.append({
                "time": now,
                "dropouts": sum(1 for t in self.dropouts if now - t <= SAMPLE_EVERY),
                "rx_ratio": s["rx_ratio"],
                "streaming": s["streaming"],
            })

    def snapshot(self):
        with self.lock:
            target = None
            if self.target:
                device = next((d for d in self.devices if d["address"] == self.target), None)
                target = {
                    "address": self.target,
                    "name": device["name"] if device else None,
                    "paired": device is not None,
                    "connected": bool(device and device["connected"]),
                    "auto_paused": self.auto_paused is not None,
                    "next_try": self.auto_next if self.auto_paused is None and self.auto_next else None,
                }
            return {
                **self.status,
                "devices": [{**d, "target": d["address"] == self.target} for d in self.devices],
                "target": target,
                "action": self.action,
                "pairing": {
                    "active": self.pairing_until is not None,
                    "until": self.pairing_until,
                    "new": [{"address": a, "name": self.name_of(a)} for a in self.pairing_new],
                },
                "history": list(self.history),
                "events": [{"time": t, "kind": k, "text": x} for t, k, x in reversed(self.events)],
            }

    # --- actions

    def reset(self):
        if self.snapshot().get("resetting"):
            return False
        subprocess.run(["systemctl", "start", "--no-block", RESET_UNIT], check=False)
        with self.lock:
            self.status["resetting"] = True
        return True

    def device(self, address):
        return next((d for d in self.devices if d["address"] == address), None)

    def set_target(self, address):
        if address is not None:
            device = self.device(address)
            if device is None:
                return "Appareil inconnu"
            if not device["source"]:
                return "Cet appareil n'envoie pas de son (c'est une enceinte)"
        write_target(address)
        with self.lock:
            self.target = address
            self.auto_paused = None
            self.auto_failures = 0
            self.auto_next = 0.0
        if address:
            self.event("info", f"Source cible : {self.name_of(address)}")
        else:
            self.event("info", "Plus de source cible : le Pi n'appelle plus aucun appareil")
        return None

    def start_action(self, kind, address):
        """Run a device action in the background. Returns an error text or None."""
        device = self.device(address)
        if device is None:
            return "Appareil inconnu"
        if kind == "forget" and device["protected"]:
            return device["protected"] + " : il ne peut pas être oublié d'ici"
        if not self.action_lock.acquire(blocking=False):
            return "Une autre action est en cours"
        with self.lock:
            self.action = {"kind": kind, "address": address, "started": time.time()}
        threading.Thread(target=self._do_action, args=(kind, device), daemon=True).start()
        return None

    def _do_action(self, kind, device):
        address, name = device["address"], device["name"]
        try:
            if kind == "connect":
                ok, out = self.connect(device)
                if address == self.target:
                    with self.lock:
                        self.auto_paused = None
                        self.auto_failures = 0
                self.event("good" if ok else "warn",
                           f"{name} connecté" if ok else f"Connexion à {name} impossible : est-il allumé et à portée ?")
            elif kind == "disconnect":
                ok, out = bluetoothctl("disconnect", address, success="Successful disconnected")
                if address == self.target:
                    # Don't call it back: the user wants it off (until it comes back by itself)
                    with self.lock:
                        self.auto_paused = time.time()
                self.event("info" if ok else "warn",
                           f"{name} déconnecté" if ok else f"Déconnexion de {name} impossible")
            elif kind == "forget":
                ok, out = bluetoothctl("remove", address, success="Device has been removed")
                if ok and address == self.target:
                    write_target(None)
                    with self.lock:
                        self.target = None
                self.event("info" if ok else "warn",
                           f"{name} oublié (désappairé)" if ok else f"Impossible d'oublier {name}")
            else:
                ok, out = False, "unknown action"
            if not ok:
                log.warning("%s %s failed: %s", kind, address, out[-300:])
        finally:
            with self.lock:
                self.action = None
            self.action_lock.release()

    @staticmethod
    def connect(device):
        # A source that is also a sink (the projector is both) must come in the
        # source role only: ask for the A2DP source profile when it has one
        if device["a2dp_source"]:
            return bluetoothctl("connect", device["address"], UUID_AUDIO_SOURCE,
                                timeout=25, success="Connection successful")
        return bluetoothctl("connect", device["address"], timeout=25, success="Connection successful")

    def maybe_autoconnect(self):
        """Call the target back while it is away, with a growing delay between tries."""
        now = time.time()
        with self.lock:
            target, status = self.target, self.status
            device = next((d for d in self.devices if d["address"] == target), None)
            if device and device["connected"] and self.auto_paused and now - self.auto_paused > 10:
                self.auto_paused = None             # it came back by itself: resume watching it
            busy = (self.auto_paused is not None or self.pairing_until is not None or self.action is not None
                    or not status or status["resetting"] or self.reset_phase is not None
                    or not status["chip_ok"] or status["streaming"]
                    or (self.last_reset and now - self.last_reset < 60))
            if device is None or busy:
                return
            if device["connected"]:
                self.auto_failures = 0
                self.auto_next = 0.0
                return
            if self.auto_next == 0.0:
                self.auto_next = now + AUTOCONNECT_BACKOFF[0]
                return
            if now < self.auto_next:
                return
        if not self.action_lock.acquire(blocking=False):
            return
        try:
            with self.lock:
                self.action = {"kind": "autoconnect", "address": target, "started": now}
            ok, out = self.connect(device)
            with self.lock:
                if ok:
                    self.auto_failures = 0
                    self.auto_next = 0.0
                    self.events.append((time.time(), "good", f"{device['name']} reconnecté automatiquement"))
                else:
                    self.auto_failures += 1
                    step = AUTOCONNECT_BACKOFF[min(self.auto_failures, len(AUTOCONNECT_BACKOFF) - 1)]
                    self.auto_next = time.time() + step
        finally:
            with self.lock:
                self.action = None
            self.action_lock.release()

    # --- pairing window (what pair.sh does)

    def start_pairing(self, seconds=PAIRING_SECONDS):
        with self.lock:
            if self.pairing_until is not None:
                return False
            self.pairing_until = time.time() + seconds
            self.pairing_new = []
        self.pairing_stop.clear()
        threading.Thread(target=self._pairing, args=(seconds,), daemon=True).start()
        return True

    def stop_pairing(self):
        self.pairing_stop.set()

    def _pairing(self, seconds):
        current = self.read_devices(time.time())
        known = {d["address"] for d in (current[0] if current else self.devices)}
        agent = None
        try:
            # Headless agent: accepts pairing requests without a PIN
            agent = subprocess.Popen(["bt-agent", "--capability=NoInputNoOutput"],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                     stderr=subprocess.DEVNULL)
            bluetoothctl("power", "on")
            bluetoothctl("pairable", "on")
            bluetoothctl("discoverable-timeout", str(seconds))
            bluetoothctl("discoverable", "on")
            self.event("info", f"Appairage ouvert pour {seconds // 60} min")
            end = time.time() + seconds
            while time.time() < end and not self.pairing_stop.wait(2):
                for device in list(self.devices):
                    if device["address"] in known:
                        continue
                    known.add(device["address"])
                    # Trusted: it may reconnect by itself later without asking
                    bluetoothctl("trust", device["address"])
                    with self.lock:
                        self.pairing_new.append(device["address"])
                    self.event("good", f"Nouvel appareil appairé : {device['name']}")
        except Exception:
            log.exception("pairing window failed")
        finally:
            bluetoothctl("discoverable", "off")
            bluetoothctl("pairable", "off")
            if agent:
                agent.kill()                        # bt-agent ignores SIGTERM
                agent.wait()
            with self.lock:
                self.pairing_until = None
            self.event("info", "Appairage fermé")


class Handler(BaseHTTPRequestHandler):
    monitor = None

    def log_message(self, fmt, *args):
        pass  # 1 request every 2 s per open page: keep the journal clean

    def send_json(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
            data = json.loads(self.rfile.read(min(length, 4096)) or b"{}")
            return data if isinstance(data, dict) else {}
        except ValueError:
            return {}

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/status":
            return self.send_json(200, self.monitor.snapshot())
        if path in ("/", "/index.html"):
            with open(os.path.join(STATIC_DIR, "index.html"), "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self):
        path = urlsplit(self.path).path
        monitor = self.monitor
        if path == "/api/reset":
            started = monitor.reset()
            return self.send_json(202 if started else 409, {"started": started})

        data = self.read_json()
        address = data.get("address")
        if isinstance(address, str):
            address = address.upper()
        valid = isinstance(address, str) and MAC_RE.match(address)

        if path == "/api/target":
            if address is not None and not valid:
                return self.send_json(400, {"error": "Adresse invalide"})
            error = monitor.set_target(address)
            return self.send_json(400 if error else 200, {"error": error})
        if path == "/api/device":
            action = data.get("action")
            if not valid or action not in ("connect", "disconnect", "forget"):
                return self.send_json(400, {"error": "Requête invalide"})
            error = monitor.start_action(action, address)
            return self.send_json(409 if error else 202, {"error": error})
        if path == "/api/pairing":
            if data.get("action") == "stop":
                monitor.stop_pairing()
                return self.send_json(202, {})
            started = monitor.start_pairing()
            return self.send_json(202 if started else 409, {"started": started})
        self.send_error(404)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    monitor = Monitor()
    # A pairing window left open by a crash or a restart: close it
    bluetoothctl("discoverable", "off")
    bluetoothctl("pairable", "off")
    threading.Thread(target=monitor.journal_loop, daemon=True).start()
    threading.Thread(target=monitor.poll_loop, daemon=True).start()
    Handler.monitor = monitor
    server = ThreadingHTTPServer(("", PORT), Handler)
    log.info("Serving on port %d (target: %s)", PORT, monitor.target or "none")
    server.serve_forever()


if __name__ == "__main__":
    main()
