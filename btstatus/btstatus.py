#!/usr/bin/env python3
"""Status page for the Bluetooth receiver (projector audio).

- Shows whether the projector is connected and streaming, the audio delay,
  how well the Bluetooth stream keeps up and the recent dropouts.
- Has a button that resets the Bluetooth chip (dispotify-bt-reset.service),
  then reconnects the projector.

Standard library only, so it runs on the Pi without a virtualenv.
Runs as root: RSSI/link quality, the journal and the reset all need it.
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

PORT = int(os.environ.get("BTSTATUS_PORT", "8081"))
STATIC_DIR = os.path.dirname(os.path.abspath(__file__))
RESET_UNIT = "dispotify-bt-reset.service"

POLL_INTERVAL = 2       # seconds between status samples
CHIP_CHECK_INTERVAL = 10
HISTORY_SECONDS = 30 * 60
SAMPLE_EVERY = 10       # one history point every 10 s (180 points for 30 min)

log = logging.getLogger("btstatus")


def run(*cmd, timeout=5):
    """Run a command, return its stdout ("" on any failure)."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_fields(text):
    """'Key: value' lines -> dict."""
    fields = {}
    for line in text.splitlines():
        key, sep, value = line.strip().partition(": ")
        if sep:
            fields[key] = value.strip()
    return fields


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
        self.rx_last = None                         # (time, bytes)
        self.rx_window = deque()                    # (time, bytes) over the last 10 s
        self.last_reset = None
        self.reset_phase = None                     # "reload" / "reconnect" while resetting

    # --- journal: dropouts, stream start/stop, resets

    def journal_loop(self):
        # "+" ORs the matches (-u and -t together would AND them)
        cmd = ["journalctl", "-f", "-o", "json", "--since", "-30min",
               "_SYSTEMD_UNIT=bluealsa.service", "+",
               "_SYSTEMD_UNIT=bluealsa-aplay.service", "+",
               "SYSLOG_IDENTIFIER=dispotify-bt-watchdog"]
        while True:
            try:
                with subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True) as proc:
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
        with self.lock:
            if "PCM underrun" in message:
                self.dropouts.append(when)
            elif "SBC setup" in message:
                match = re.search(r"=> (\d+) bps", message)
                if match:
                    self.expected_bps = int(match.group(1))
            elif "Starting transport" in message:
                self.events.append((when, "info", "Le projecteur a commencé à envoyer du son"))
            elif "Closing A2DP transport" in message:
                self.events.append((when, "info", "Le projecteur a arrêté d'envoyer du son"))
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
                self.events.append((when, "good", "Projecteur reconnecté après le reset"))
                self.reset_phase = None
            elif message.startswith("could not reconnect"):
                self.events.append((when, "warn", "Projecteur injoignable : est-il allumé ?"))
                self.reset_phase = None

    # --- periodic sampling

    def poll_loop(self):
        last_sample = 0.0
        while True:
            try:
                self.poll()
            except Exception:
                log.exception("poll failed")
            now = time.time()
            if now - last_sample >= SAMPLE_EVERY:
                last_sample = now
                self.sample_history(now)
            time.sleep(POLL_INTERVAL)

    def poll(self):
        now = time.time()

        connected = []
        for line in run("bluetoothctl", "devices", "Connected").splitlines():
            parts = line.split(" ", 2)
            if len(parts) == 3 and parts[0] == "Device":
                connected.append({"address": parts[1], "name": parts[2]})

        stream = None
        for path in run("bluealsa-cli", "list-pcms").split():
            if "a2dpsnk" not in path:
                continue
            info = parse_fields(run("bluealsa-cli", "info", path))
            delay = re.match(r"([\d.]+)", info.get("Delay", ""))
            stream = {
                "running": info.get("Running") == "true",
                "delay_ms": float(delay.group(1)) if delay else None,
                "rate": info.get("Sampling"),
                "codec": info.get("Selected codec") or info.get("Codec"),
            }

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

        rssi = link_quality = None
        if connected and self.chip_ok:
            address = connected[0]["address"]
            match = re.search(r"RSSI return value: (-?\d+)", run("hcitool", "rssi", address))
            rssi = int(match.group(1)) if match else None
            match = re.search(r"Link quality: (\d+)", run("hcitool", "lq", address))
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
            return {
                **self.status,
                "history": list(self.history),
                "events": [{"time": t, "kind": k, "text": x} for t, k, x in reversed(self.events)],
            }

    def reset(self):
        if self.snapshot().get("resetting"):
            return False
        subprocess.run(["systemctl", "start", "--no-block", RESET_UNIT], check=False)
        with self.lock:
            self.status["resetting"] = True
        return True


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

    def do_GET(self):
        if self.path == "/api/status":
            return self.send_json(200, self.monitor.snapshot())
        if self.path in ("/", "/index.html"):
            with open(os.path.join(STATIC_DIR, "index.html"), "rb") as f:
                body = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self):
        if self.path == "/api/reset":
            started = self.monitor.reset()
            return self.send_json(202 if started else 409, {"started": started})
        self.send_error(404)


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    monitor = Monitor()
    threading.Thread(target=monitor.journal_loop, daemon=True).start()
    threading.Thread(target=monitor.poll_loop, daemon=True).start()
    Handler.monitor = monitor
    server = ThreadingHTTPServer(("", PORT), Handler)
    log.info("Serving on port %d", PORT)
    server.serve_forever()


if __name__ == "__main__":
    main()
