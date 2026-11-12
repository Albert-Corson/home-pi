# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

Dispotify streams audio from Raspotify (Spotify Connect) to Discord voice channels on Raspberry Pi. It's optimized for Raspberry Pi Zero 2 W with strict resource constraints (512MB RAM, limited CPU).

**Audio Pipeline**: Spotify App → Raspotify → ALSA Loopback → ALSACapture → ALSASource (buffered) → Discord Opus Encoder → Discord Voice Channel

## Other services on the same Pi — read first

Dispotify is one of several services on the Pi (`ssh pihole.local`): Pi-hole (house DNS/DHCP), Raspotify,
a Bluetooth audio receiver for the projector (+ watchdog, chime, status page `btstatus/`), WiZ light control
(`wizlight/`) and Roborock vacuum control (`robovac/`). They share the audio card, the Wi-Fi/Bluetooth chip,
DNS and ~416 MB of RAM.

**Before any work on the Pi, read [PI_SERVICES.md](PI_SERVICES.md)** (inventory, ports, shared resources,
conventions for new services, known issues). [PI_CHANGES.md](PI_CHANGES.md) logs every system change made
for the Bluetooth receiver and how to revert it. When you deploy or change something on the Pi, update both.

## Development Commands

### Setup and Installation
```bash
# Install dependencies (creates venv automatically)
./scripts/install.sh

# Activate virtual environment
source venv/bin/activate

# Install dependencies manually
pip install -r requirements.txt
```

### Running the Bot
```bash
# Run locally (development)
python bot.py

# Run as systemd service (production)
sudo systemctl start dispotify
sudo systemctl status dispotify
journalctl -u dispotify -f  # View live logs
```

### Testing
```bash
# Test ALSA loopback (run while Spotify is playing)
python tests/test_loopback.py

# Test specific ALSA device
python tests/test_loopback.py plughw:Loopback,1,0 10

# Run audio capture tests
python tests/test_audio_capture.py

# Run voice connection tests
python tests/test_voice_connection.py

# Diagnose audio configuration
python tests/diagnose_audio.py
```

### Configuration
```bash
# Create .env from template
cp .env.example .env

# Edit configuration
nano .env

# Required: DISCORD_TOKEN (get from Discord Developer Portal)
# Key settings: BUFFER_FRAMES, OPUS_BITRATE, OPUS_PACKET_LOSS, ALSA_DEVICE
```

## Architecture

### Audio Buffering System (Critical for Stability)

The audio pipeline uses a **two-level buffering architecture** to handle timing jitter:

1. **ALSA Hardware Buffer** (kernel-level)
   - Ring buffer in the ALSA loopback device
   - Configured with period size = 960 samples (20ms @ 48kHz)
   - Non-blocking reads to avoid blocking Discord's audio thread

2. **Application Buffer** (`src/audio/stream.py`)
   - `collections.deque` with configurable size (`BUFFER_FRAMES`, default 8 = 160ms)
   - Pre-fills to 50% before streaming starts
   - Read-ahead strategy: continuously fills from ALSA while serving Discord
   - Tracks two types of underruns:
     - **ALSA underruns**: Hardware/timing issues at kernel level
     - **Buffer underruns**: Application buffer exhausted (indicates system overload)

**Why buffering matters**: Direct ALSA-to-Discord streaming causes audio dropouts due to timing jitter between Raspotify output and Discord's 50Hz read cycle. The buffer absorbs these variations.

### Audio Flow

```
ALSACapture (src/audio/capture.py)
├── Opens ALSA device in non-blocking mode
├── Reads 960 samples (20ms) per frame
├── Returns silence on underrun (graceful degradation)
└── Tracks ALSA-level underrun statistics

ALSASource (src/audio/stream.py)
├── Implements discord.AudioSource interface
├── Maintains deque buffer (BUFFER_FRAMES capacity)
├── Pre-fills buffer to 50% before playback
├── Read-ahead: fills buffer from ALSA continuously
├── Serves Discord at 50Hz (every 20ms)
└── Tracks buffer-level underrun statistics

VoiceCommands (src/commands/voice.py)
├── Manages voice connections (!join, !leave, !status)
├── Selects optimal Opus bitrate based on server boost tier
├── Configures Opus encoder (music mode, FEC, full bandwidth)
└── Auto-leave when alone in channel (if enabled)
```

### Discord Configuration

**Minimal Intents** (for memory efficiency):
- `message_content = True` (read commands)
- `voice_states = True` (required for voice)
- `members = False`, `presences = False`, `max_messages = None`
- Saves ~30MB RAM vs default intents

**Opus Encoder Settings**:
- Signal type: `music` (optimized for full-spectrum audio, not voice)
- Bandwidth: `full` (20 kHz, not narrowband)
- FEC: `true` (forward error correction for packet loss)
- Bitrate: Auto-selected based on Discord server boost tier (0=96kbps, 1=128kbps, 2=256kbps, 3=384kbps)
- Packet loss expectation: Default 1% (configurable via `OPUS_PACKET_LOSS`)

### Resource Constraints

**Hard Limits** (enforced by systemd):
- Memory: 100MB max (`MemoryMax=100M` in systemd service)
- Typical usage: ~60MB idle, ~90MB streaming

**Discord Requirements** (non-negotiable):
- Sample rate: exactly 48000 Hz
- Channels: exactly 2 (stereo)
- Period size: 960 samples (20ms frames)
- Format: S16_LE (signed 16-bit little-endian)

These are validated in `Config.validate()` - changing them will break Discord compatibility.

## Key Configuration Parameters

### Audio Buffer (`BUFFER_FRAMES`)
- Default: `8` (160ms latency)
- Range: 1-32 frames recommended
- Trade-off: Higher = more stable but increased latency
- 4 frames = 80ms (low latency, less stable)
- 8 frames = 160ms (balanced, recommended)
- 16 frames = 320ms (high stability, noticeable delay)

### Opus Bitrate (`OPUS_BITRATE`)
- Default: `96` kbps (matches non-boosted servers)
- Range: 16-512 kbps
- Capped automatically by `OPUS_AUTO_BITRATE` to match server tier
- Higher bitrate requires Discord Nitro server boosts

### Packet Loss (`OPUS_PACKET_LOSS`)
- Default: `0.01` (1%, for stable networks)
- Range: 0.0-1.0 (0-100%)
- Higher values increase FEC overhead but protect against network issues
- Set to 0.05 (5%) for unstable networks

## Troubleshooting Audio Issues

### Understanding Underrun Metrics

Use `!status` command in Discord to see:
- **Buffer Level**: Current frames in application buffer (should be >50% for "Excellent")
- **Buffer Underruns**: Application buffer exhausted (should be 0)
- **ALSA Underruns**: Hardware timing issues (acceptable if <5%)
- **Frames Streamed**: Total frames sent to Discord

**Diagnosis**:
- High ALSA underruns (>5%) + Low buffer underruns → Increase `BUFFER_FRAMES`, check Raspotify config
- Low ALSA underruns + High buffer underruns → CPU overload or network issues
- Both high → System severely overloaded

### Common Issues

**No audio in Discord**:
1. Verify ALSA loopback: `python tests/test_loopback.py` (play Spotify while testing)
2. Check ALSA device: `arecord -l` (should show Loopback device)
3. Verify Raspotify config: `LIBRESPOT_DEVICE="multi_output"` in `/etc/raspotify/conf`

**Audio dropouts/gaps**:
1. Check `!status` for underrun counts
2. Increase `BUFFER_FRAMES` in `.env` (try 16)
3. Verify CPU <50%: `!status` or `top`
4. Check ALSA device configuration

**Bot won't start**:
1. Check logs: `journalctl -u dispotify -f`
2. Verify `DISCORD_TOKEN` in `.env`
3. Test ALSA device: `arecord -D plughw:Loopback,1,0 -f S16_LE -r 48000 -c 2 test.wav`

## Code Modification Guidelines

### When Changing Audio Code

- **Do not modify Discord audio requirements** (48kHz, 2ch, 960 samples, S16_LE) - these are validated and enforced
- **Buffer size changes**: Update both `BUFFER_FRAMES` config and consider latency impact
- **ALSA device changes**: Update `ALSA_DEVICE` in config, test with `test_loopback.py`
- **Opus settings**: Respect server boost tier limits (see `_select_optimal_bitrate()`)

### Memory Optimization

This project is memory-constrained (100MB hard limit). When adding features:
- Avoid caching or buffering beyond what's necessary
- Use generators instead of lists where possible
- Check memory impact: `!status` command shows real-time usage
- Test on Raspberry Pi Zero 2 W if possible

### Logging

- Use existing logger: `logger = logging.getLogger("dispotify")`
- Levels: DEBUG for periodic stats, INFO for events, WARNING for recoverable errors, ERROR for failures
- Avoid excessive logging in hot paths (e.g., `read()` called 50x/sec)
- Periodic logging pattern: `if frame_count % 500 == 0:` (every 10 seconds)

## Discord Bot Commands

- `!join` - Join user's voice channel and start streaming
- `!leave` - Leave voice channel and stop streaming
- `!status` - Show bot status, CPU/RAM usage, buffer health
- `!help` - Show available commands (built-in Discord.py help)

## External Dependencies

- **Raspotify**: Must be configured with `LIBRESPOT_DEVICE="multi_output"` to output to both speakers and loopback
- **ALSA loopback**: Kernel module `snd-aloop` must be loaded (`sudo modprobe snd-aloop`)
- **ALSA configuration**: `/etc/asound.conf` must define `multi_output` device (see `config/asound.conf`)

## Testing Strategy

Manual testing workflow:
1. Run `python tests/test_loopback.py` to verify ALSA capture
2. Start bot: `python bot.py`
3. In Discord: `!join` to connect
4. Play Spotify music via Raspotify
5. Monitor: `!status` for buffer health
6. Check logs for underrun warnings

No automated unit tests exist yet - all tests are integration tests requiring real ALSA hardware.
