#!/usr/bin/python3 -I
"""librespot --onevent hook: keeps /run/raspotify/now.json up to date for the home page's Spotify card.

librespot runs it once per playback event with the details in environment variables (PLAYER_EVENT, NAME,
ARTISTS, POSITION_MS…). Installed by system/install.sh as /usr/local/lib/raspotify-event and set as
LIBRESPOT_ONEVENT in /etc/raspotify/conf. nginx serves the file at /_spotify/now.json. /run/raspotify is
Raspotify's RuntimeDirectory: it goes away when the service stops, which the page reads as "not running".
"""
import json
import os
import time

PATH = "/run/raspotify/now.json"
env = os.environ.get
event = env("PLAYER_EVENT", "")


def lines(name):
    return [v for v in (env(name) or "").split("\n") if v]


try:
    with open(PATH) as f:
        state = json.load(f)
except (OSError, ValueError):
    state = {}

now = time.time()
if event == "track_changed":
    state.update({
        "track_id": env("TRACK_ID"), "uri": env("URI"), "name": env("NAME"),
        "artists": lines("ARTISTS") or ([env("SHOW_NAME")] if env("SHOW_NAME") else []),
        "album": env("ALBUM"), "cover": (lines("COVERS") or [None])[0],
        "duration_ms": int(env("DURATION_MS") or 0) or None,
    })
elif event in ("playing", "paused", "seeked", "position_correction"):
    if event in ("playing", "paused"):
        state["status"] = event
    if env("POSITION_MS"):
        state["position_ms"] = int(env("POSITION_MS"))
        state["position_at"] = now
elif event == "stopped":
    state["status"] = "stopped"
elif event == "volume_changed" and env("VOLUME"):
    state["volume"] = round(int(env("VOLUME")) * 100 / 65535)
elif event == "session_client_changed":
    state["client"] = env("CLIENT_NAME")
elif event == "session_disconnected":
    state.update({"status": "stopped", "client": None})
else:
    raise SystemExit(0)  # Other events change nothing shown

state["updated"] = now
tmp = PATH + ".tmp"
with open(tmp, "w") as f:
    json.dump(state, f)
os.chmod(tmp, 0o644)
os.replace(tmp, PATH)
