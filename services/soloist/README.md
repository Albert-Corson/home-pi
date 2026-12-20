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

## Spotify page: https://home.local/spotify/

`www/index.html` (static, installed in `/opt/soloist/www`, served by `services/home`'s nginx) is Soloist's "head",
over its WebSocket API (`/_soloist/ws`). It exposes **every native Soloist feature**, no Spotify developer app:
now playing (cover, album, context, explicit / autoplay / smart-shuffle / podcast tags), seek bar and the
`available_actions` steps (±15 s), play/pause/previous/next, shuffle, repeat (off → all → this song: two Soloist
flags), volume and mute, "play the album" / "restart this playlist", open or copy the song's link, play a pasted
link or queue a song, up next (whole queue on "Show all"; tap a song to jump to it: no native "skip to", so the page
sends `skip_next` one at a time waiting for each track change, ~1 s per song, the rest of the queue is kept),
recently played (▶ play now, "+ Queue"), recent playlists (below), take or release the speakers (`activate` / `deactivate`), keyboard
shortcuts. The home page's Spotify card is the short version. Both keep their socket open while hidden and
reconnect with backoff.

Not in Soloist's API, so not possible without the Spotify Web API (a developer app, refused by the user on
2026-12-20): your playlists and liked songs, search, reordering or removing queued songs, playback speed,
smart shuffle on/off, playing an artist or a whole podcast. `available_actions` was seen listing `play`
without `pause` (meaning undocumented): play/pause is never disabled from it.

### Recent playlists (`history.py`, `soloist-history.service`)

Soloist forgets which playlists were played, and listing them otherwise needs the Web API. `history.py` follows
Soloist's events through `soloist ctl trace` (stdlib only, ~11 MB) and keeps the last 10 contexts (playlists,
albums, liked songs…) in `/var/lib/soloist-history/recent.json`, which nginx serves at `/spotify/recent.json`.
A context counts as soon as it starts, from any Spotify app, finished or not. Soloist gives no playlist cover:
the first song heard from it stands in. The list isn't backed up (losing it costs nothing).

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
