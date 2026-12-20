# Spotify Soloist (trial)

Spotify's official headless Spotify Connect client, on trial **next to Raspotify** as the device
**"Soloist (test)"**, to decide whether it replaces Raspotify (librespot) and `services/spotify`
(play/pause through the Web API). Docs: https://developer.spotify.com/personal/documentation/soloist

Why it could be better: official (librespot breaks when Spotify changes its protocol), a local control API
(WebSocket, here `127.0.0.1:8086`, no authentication: never expose it) with play/pause/next/volume/queue and
full now-playing metadata, lossless up to 24-bit/44.1 kHz on Premium.

Constraints found:
- **Audio only through PipeWire or PulseAudio.** The Pi is pure ALSA, so `soloist-pulse.service` runs a private
  PulseAudio (`pulse.pa`) that only opens the `multi_output` PCM (speakers + Discord loopback, shared dmix) and
  suspends it when idle. No card detection: it can't take the DAC from Raspotify, BlueALSA or the chime. The
  per-login PulseAudio user units are masked (`systemctl --global mask`).
- **Builds expire 90 days after their build date** (exit code 10; the unit doesn't restart on it). Rerun
  `./install.sh` to fetch the current build. Spotify forbids redistributing it: it's downloaded, never committed.
- The key-creating account needs Premium.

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

Paste the key and press Enter. It's stored in `/var/lib/soloist` (mode 700, in the encrypted backup), never on
the command line. Then pick "Soloist (test)" in the Spotify app once (Connect login, stored too).

## Commands

- `sudo -u soloist soloist ctl --data-dir /var/lib/soloist now` (also `status`, `play`, `pause`, `next`, `volume N`)
- Logs: `journalctl -u soloist -u soloist-pulse -f`
