#!/usr/bin/env python3
"""Spotify playback controls for Raspotify, through the Spotify Web API (http://home.local/spotify/).

librespot has no local control API, so play/pause/next/previous go through Spotify's servers with the user's
account: OAuth "authorization code with PKCE" (no client secret), a Client ID from the user's own Spotify
developer app, and a refresh token kept in /var/lib/spotify/state.json (mode 600). Spotify only accepts http
redirect URIs on a loopback address, and home.local is plain http: the login therefore ends on
http://127.0.0.1:8085/callback, which the user's browser can't open, and the user pastes that address back
into the page. What Raspotify plays is not read from here but from its --onevent hook (system/raspotify-event.py).

  GET  /                 setup page (index.html)
  GET  /api/state        {configured, connected, redirect_uri, client_id}
  POST /api/config       {client_id}
  POST /api/login        → {url}: the Spotify authorization page
  POST /api/callback     {url}: the address the login ended on (or just its code)
  POST /api/logout
  POST /api/player       {action: play|pause|next|previous} on the Raspotify device
"""
import base64
import hashlib
import json
import logging
import os
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("SPOTIFY_PORT", "8085"))
STATE_FILE = os.environ.get("SPOTIFY_STATE", "/var/lib/spotify/state.json")
DEVICE_NAME = os.environ.get("SPOTIFY_DEVICE", "Raspotify")  # LIBRESPOT_NAME in system/raspotify.conf
REDIRECT_URI = f"http://127.0.0.1:{PORT}/callback"
SCOPES = "user-read-playback-state user-modify-playback-state"
HERE = os.path.dirname(os.path.abspath(__file__))
log = logging.getLogger("spotify")


class SpotifyError(Exception):
    def __init__(self, message, status=502):
        super().__init__(message)
        self.status = status


class Store:
    """state.json: client_id, refresh_token, access_token, expires_at, pending login (verifier, state)."""

    def __init__(self, path):
        self.path = path
        self.lock = threading.Lock()
        try:
            with open(path) as f:
                self.data = json.load(f)
        except (OSError, ValueError):
            self.data = {}

    def get(self, key, default=None):
        return self.data.get(key, default)

    def update(self, **values):
        with self.lock:
            for k, v in values.items():
                if v is None:
                    self.data.pop(k, None)
                else:
                    self.data[k] = v
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                json.dump(self.data, f)
            os.replace(tmp, self.path)


def http(method, url, data=None, headers=None, form=False):
    """One HTTPS call; returns (status, parsed JSON or None)."""
    body = None
    headers = dict(headers or {})
    if data is not None:
        if form:
            body = urllib.parse.urlencode(data).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        else:
            body = json.dumps(data).encode()
            headers["Content-Type"] = "application/json"
    elif method in ("PUT", "POST"):
        body = b""
    req = urllib.request.Request(url, data=body, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            raw = r.read()
            status = r.status
    except urllib.error.HTTPError as e:
        raw, status = e.read(), e.code
    except OSError as e:
        raise SpotifyError(f"Can't reach Spotify: {e}")
    try:
        return status, json.loads(raw) if raw else None
    except ValueError:
        return status, None


class Spotify:
    def __init__(self, store):
        self.store = store

    # --- login (PKCE)
    def login_url(self):
        client_id = self.store.get("client_id")
        if not client_id:
            raise SpotifyError("Enter your app's Client ID first", 400)
        verifier = secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        state = secrets.token_urlsafe(16)
        self.store.update(pending={"verifier": verifier, "state": state})
        return "https://accounts.spotify.com/authorize?" + urllib.parse.urlencode({
            "client_id": client_id, "response_type": "code", "redirect_uri": REDIRECT_URI, "scope": SCOPES,
            "code_challenge_method": "S256", "code_challenge": challenge, "state": state,
        })

    def finish_login(self, pasted):
        pending = self.store.get("pending")
        if not pending:
            raise SpotifyError("Start with \"Connect to Spotify\"", 400)
        pasted = pasted.strip()
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(pasted).query) if "?" in pasted else {}
        if "error" in query:
            raise SpotifyError("Spotify refused: " + query["error"][0], 400)
        code = query.get("code", [None])[0] if query else pasted
        if not code:
            raise SpotifyError("No code in that address", 400)
        if query and query.get("state", [None])[0] != pending["state"]:
            raise SpotifyError("That address is from an older attempt: connect again", 400)
        self.token_request({
            "grant_type": "authorization_code", "code": code, "redirect_uri": REDIRECT_URI,
            "code_verifier": pending["verifier"],
        })
        self.store.update(pending=None)

    def token_request(self, params):
        params["client_id"] = self.store.get("client_id")
        status, data = http("POST", "https://accounts.spotify.com/api/token", params, form=True)
        if status != 200 or not data or "access_token" not in data:
            reason = (data or {}).get("error_description") or (data or {}).get("error") or f"HTTP {status}"
            if params["grant_type"] == "refresh_token" and (data or {}).get("error") == "invalid_grant":
                self.store.update(refresh_token=None, access_token=None, expires_at=None)
                raise SpotifyError("Spotify access was revoked: connect again", 401)
            raise SpotifyError("Spotify login failed: " + reason, 400)
        self.store.update(access_token=data["access_token"], expires_at=time.time() + data.get("expires_in", 3600) - 60,
                          refresh_token=data.get("refresh_token") or self.store.get("refresh_token"))

    def token(self, force=False):
        if not self.store.get("refresh_token"):
            raise SpotifyError("Not connected to Spotify", 401)
        if force or not self.store.get("access_token") or time.time() > self.store.get("expires_at", 0):
            self.token_request({"grant_type": "refresh_token", "refresh_token": self.store.get("refresh_token")})
        return self.store.get("access_token")

    def api(self, method, path, data=None, retry=True):
        status, body = http(method, "https://api.spotify.com/v1" + path, data,
                            headers={"Authorization": "Bearer " + self.token()})
        if status == 401 and retry:
            self.token(force=True)
            return self.api(method, path, data, retry=False)
        if status >= 400:
            message = ((body or {}).get("error") or {}).get("message") or f"HTTP {status}"
            if status == 403:
                message = "Spotify refused (Premium needed, or the account isn't added to the app): " + message
            elif status == 404:
                message = f"{DEVICE_NAME} isn't active: " + message
            elif status == 429:
                message = "Too many requests to Spotify, try again in a moment"
            raise SpotifyError(message, 502 if status >= 500 else 409)
        return body

    # --- player
    def device(self):
        devices = (self.api("GET", "/me/player/devices") or {}).get("devices", [])
        for d in devices:
            if d.get("name") == DEVICE_NAME:
                return d
        raise SpotifyError(f"{DEVICE_NAME} isn't in your Spotify devices: pick it once in the Spotify app", 409)

    def player(self, action):
        d = self.device()
        q = "?device_id=" + urllib.parse.quote(d["id"])
        if action == "play":
            if d.get("is_active"):
                self.api("PUT", "/me/player/play" + q)
            else:  # Move playback from the phone to the speakers and start it
                self.api("PUT", "/me/player", {"device_ids": [d["id"]], "play": True})
        elif action == "pause":
            self.api("PUT", "/me/player/pause" + q)
        elif action in ("next", "previous"):
            self.api("POST", f"/me/player/{action}" + q)
        else:
            raise SpotifyError("Unknown action", 400)


def make_handler(spotify, store):
    with open(os.path.join(HERE, "index.html"), "rb") as f:
        index_html = f.read()

    class Handler(BaseHTTPRequestHandler):
        server_version = "spotify"

        def log_message(self, fmt, *args):
            pass

        def send_json(self, status, data):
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
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(index_html)))
                self.end_headers()
                self.wfile.write(index_html)
            elif path == "/api/state":
                self.send_json(200, {
                    "configured": bool(store.get("client_id")), "client_id": store.get("client_id"),
                    "connected": bool(store.get("refresh_token")), "redirect_uri": REDIRECT_URI,
                    "login_pending": bool(store.get("pending")), "device": DEVICE_NAME,
                })
            else:
                self.send_json(404, {"error": "not found"})

        def do_POST(self):
            path = urllib.parse.urlsplit(self.path).path
            try:
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length) or b"{}")
                if path == "/api/config":
                    client_id = str(body.get("client_id", "")).strip()
                    if not client_id.isalnum() or len(client_id) != 32:
                        raise SpotifyError("A Client ID is 32 letters and digits", 400)
                    if client_id != store.get("client_id"):
                        store.update(client_id=client_id, refresh_token=None, access_token=None,
                                     expires_at=None, pending=None)
                    return self.send_json(200, {})
                if path == "/api/login":
                    return self.send_json(200, {"url": spotify.login_url()})
                if path == "/api/callback":
                    spotify.finish_login(str(body.get("url", "")))
                    log.info("Connected to Spotify")
                    return self.send_json(200, {})
                if path == "/api/logout":
                    store.update(refresh_token=None, access_token=None, expires_at=None, pending=None)
                    return self.send_json(200, {})
                if path == "/api/player":
                    spotify.player(body.get("action"))
                    return self.send_json(200, {})
                self.send_json(404, {"error": "not found"})
            except SpotifyError as e:
                log.warning("%s: %s", path, e)
                self.send_json(e.status, {"error": str(e)})
            except (ValueError, KeyError) as e:
                self.send_json(400, {"error": f"Bad request: {e}"})

    return Handler


def main():
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    store = Store(STATE_FILE)
    server = ThreadingHTTPServer(("127.0.0.1", PORT), make_handler(Spotify(store), store))
    log.info("Listening on 127.0.0.1:%d", PORT)
    server.serve_forever()


if __name__ == "__main__":
    main()
