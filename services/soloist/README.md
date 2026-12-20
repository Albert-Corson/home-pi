# Spotify Soloist — the Pi's Spotify Connect receiver

Spotify's official headless Spotify Connect client, device **"Raspotify"** (name kept from Raspotify/librespot,
which it replaced on 2026-12-20 after a trial, together with a Web API play/pause service that is no longer
needed). Docs: https://developer.spotify.com/personal/documentation/soloist

Why it replaced Raspotify: official (librespot breaks when Spotify changes its protocol), a local control API
(WebSocket, here `127.0.0.1:8086`, no authentication: never expose it) with play/pause/next/volume/queue and
full now-playing metadata, lossless up to 24-bit/44.1 kHz on Premium.

Constraints found:
- **Audio only through PipeWire or PulseAudio.** The Pi is pure ALSA, so `soloist-pulse.service` runs a private
  PulseAudio (`pulse.pa`) that only opens the `multi_output` PCM (speakers + Discord loopback, shared dmix) and
  suspends it when idle. No card detection: it can't take the DAC from BlueALSA or the chime. The
  per-login PulseAudio user units are masked (`systemctl --global mask`).
- **Builds expire 90 days after their build date** (exit code 10; the unit doesn't restart on it).
  `soloist-update.timer` (Mondays ~04:30) runs `update.sh` (→ `/usr/local/sbin/soloist-update`): downloads
  Spotify's current build and restarts Soloist only if it changed. Spotify forbids redistributing it: it's
  downloaded, never committed. Check: `journalctl -u soloist-update`; the remaining days are logged at each start.
- The key-creating account needs Premium.

## Spotify page: http://home.local/spotify/

`www/index.html` (static, installed in `/opt/soloist/www`, served by `services/home`'s nginx) is Soloist's "head",
over its WebSocket API (`/_soloist/ws`): now playing with cover, seek bar and ±15 s, play/pause/previous/next,
shuffle, repeat (off → all → this song: two Soloist flags), volume, up next (tap a song to jump to it: Soloist
has no "skip to", so the page sends `skip_next` one at a time, waiting for each track change, ~1 s per song; the
rest of the queue is kept), recently played ("+ Queue" re-adds a song with `add_to_queue`: after the songs
already added, before the rest of the context), and "play a
link" (a pasted open.spotify.com link becomes a `spotify:` URI: play it, or queue a song/episode). The home page's
Spotify card is the short version. Both keep their socket open while hidden and reconnect with backoff.
Not possible: reordering or removing queued songs (the WebSocket API has no such command, only `add_to_queue`).

## Trial results (2026-12-20, Pi Zero 2 W, playing 320 kbps → speakers + Discord loopback)

- Memory: soloist ~22 MB resident (+ ~4 MB crashpad helper), private PulseAudio ~5 MB; ~45 MB RSS idle.
- CPU while playing: soloist ~10 %, PulseAudio ~15 % (resampling Soloist's 44.1 kHz to the DAC's 48 kHz).
- Local control works: `ctl pause/play/next` act at once; `now --json` gives title, artists, album, covers,
  position. Logs one "playing …" line every 10 s (volatile journal, ~7 MB).

## API key (once, by the user)

Create a key on https://developer.spotify.com/dashboard/soloist, then on the Mac:

```bash
ssh -t pihole.local 'sudo -u soloist /usr/local/bin/soloist setup-api-key --data-dir /var/lib/soloist && sudo systemctl start soloist'
```

Paste the key and press Enter. It's stored in `/var/lib/soloist/credentials` (dir mode 700, in the encrypted
backup with `settings/`, the Connect session), never on the command line. Then pick "Raspotify" in the Spotify app
once.

## Commands

- `sudo -u soloist soloist ctl --data-dir /var/lib/soloist now` (also `status`, `play`, `pause`, `next`, `volume N`)
- Logs: `journalctl -u soloist -u soloist-pulse -f`
