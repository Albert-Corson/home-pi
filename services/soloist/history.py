#!/usr/bin/env python3
"""Remembers the last 10 playlists (and albums, liked songs…) played on Soloist, for https://home.local/spotify/.

Follows Soloist's events through `soloist ctl trace` (one "<timestamp_ms> <json>" line per WebSocket event: no
WebSocket library needed) and writes recent.json in $STATE_DIRECTORY, which nginx serves read-only. A context
moves to the top each time it starts; the file is only written when the list changes. Stdlib only.
"""
import json, os, subprocess, sys, time

KEEP = 10
PATH = os.path.join(os.environ.get("STATE_DIRECTORY", "."), "recent.json")


def load():
    try:
        with open(PATH) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def save(entries):
    tmp = PATH + ".tmp"
    with open(tmp, "w") as f:
        json.dump(entries, f)
    os.chmod(tmp, 0o644)
    os.replace(tmp, PATH)


def cover(item):
    covers = ((((item or {}).get("decorations") or {}).get("visual_identity") or {}).get("cover")) or []
    small = [c for c in covers if c.get("size") == "small"] or covers
    return small[0].get("url", "") if small else ""


def main():
    entries = load()
    proc = subprocess.Popen(["soloist", "ctl", "-w", "127.0.0.1:8086", "trace"], stdout=subprocess.PIPE, text=True)
    for line in proc.stdout:
        _, _, payload = line.partition(" ")
        try:
            event = json.loads(payload)
        except ValueError:
            continue
        ctx = event.get("context") if isinstance(event, dict) else None
        uri = isinstance(ctx, dict) and ctx.get("uri")
        if not uri or uri.startswith("spotify:track:"):
            continue
        name = ((ctx.get("decorations") or {}).get("identity") or {}).get("name", "")
        top = entries[0] if entries else {}
        if top.get("uri") == uri:
            # Same context: fill in the name if it came late, and take the cover of the song that plays first
            # (the event announcing a new context can still carry the previous song)
            changed = False
            if name and not top.get("name"):
                top["name"], changed = name, True
            img = cover(event.get("item"))
            if img and img != top.get("cover") and time.time() - top.get("played_at", 0) < 15:
                top["cover"], changed = img, True
            if changed:
                save(entries)
            continue
        old = next((e for e in entries if e["uri"] == uri), {})
        entry = {"uri": uri, "type": ctx.get("entity_type", ""), "name": name or old.get("name", ""),
                 # Soloist gives no playlist cover: the first song heard from it stands in
                 "cover": cover(event.get("item")) or old.get("cover", ""), "played_at": int(time.time())}
        entries = [entry] + [e for e in entries if e["uri"] != uri][:KEEP - 1]
        save(entries)
    sys.exit(proc.wait() or 1)  # trace ended (Soloist restarted): systemd restarts us


if __name__ == "__main__":
    main()
