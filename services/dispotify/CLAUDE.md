# CLAUDE.md — Dispotify (Discord bot)

Bot-specific notes. Pi context and deploying: [../../CLAUDE.md](../../CLAUDE.md), [docs/pi-services.md](../../docs/pi-services.md).

**Pipeline**: Spotify app → Raspotify (`multi_output`) → ALSA loopback (`loopback_dmix`, `system/asound.conf`)
→ `ALSACapture` (`src/audio/capture.py`) → `ALSASource` buffer (`src/audio/stream.py`) → Discord Opus encoder.
Settings and their defaults: `.env.example`. Commands: `!join`, `!leave`, `!status`.

## Why it is built this way

- **Two-level buffering.** Raspotify's output and Discord's 50 Hz read cycle drift against each other; reading
  ALSA straight into Discord gave dropouts. The non-blocking ALSA read returns silence on underrun, and a small
  deque (`BUFFER_FRAMES`, 8 = 160 ms, pre-filled to 50 %) absorbs the jitter. More frames = steadier but more delay.
- **Fixed audio format**: 48 kHz, stereo, 960-sample (20 ms) frames, S16_LE. Discord requires it; `Config.validate()`
  enforces it. Don't change these.
- **Memory**: the whole Pi has ~416 MB and the unit caps the bot at 128 MB (~60 MB idle, ~90 MB streaming).
  Minimal intents and no message cache save ~30 MB. Avoid caches and extra buffering.
- **Opus**: `music` signal, full band, FEC on; bitrate auto-capped to the server's boost tier (96 kbps unboosted).

## Diagnosing audio

`!status` shows buffer level and two underrun counters:
- many **ALSA** underruns (>5 %), few buffer underruns → raise `BUFFER_FRAMES` (16), check Raspotify;
- few ALSA, many **buffer** underruns → CPU overload or network;
- both high → the Pi is overloaded.

No sound at all: play Spotify and run `venv/bin/python tests/test_loopback.py` (also `test_audio_capture.py`,
`test_voice_connection.py`, `diagnose_audio.py`: manual integration checks, they need the real ALSA devices);
check `arecord -l` shows Loopback and `/etc/raspotify/conf` has `LIBRESPOT_DEVICE="multi_output"`.

Logs: `journalctl -u dispotify -f` and `logs/dispotify.log`. Avoid logging in the 50 Hz read path
(periodic stats use `frame_count % 500`, every 10 s).
