# Dispotify (Discord bot)

Stream audio from Raspotify (Spotify Connect) to Discord voice channels on Raspberry Pi.

## Overview

Dispotify allows you to stream music playing on your Raspotify-enabled Raspberry Pi to Discord voice channels. Control playback from any Spotify client (phone, desktop, web), and the bot passively streams whatever is playing.

**Architecture**: Spotify App → Raspotify → ALSA Loopback → Discord Bot → Discord Voice Channel

## Features

- **Minimal resource usage** - Optimized for Raspberry Pi Zero 2 W (512MB RAM)
- **Simple commands** - Join, leave, and status commands only
- **Passive streaming** - Control music from Spotify app, bot just streams
- **Buffered audio streaming** - Intelligent buffering prevents dropouts from timing jitter
- **Audio health monitoring** - Real-time buffer and underrun statistics via `!status`
- **Auto-reconnection** - Automatically reconnects on disconnect
- **systemd service** - Auto-start on boot with resource limits

## Requirements

- Raspberry Pi Zero 2 W or newer
- Raspotify installed and configured
- Discord bot application (see setup guide)
- Python 3.9+
- ALSA loopback support

## Quick Start

1. **Clone repository** to your Raspberry Pi:
   ```bash
   cd ~
   git clone ssh://pihole.local/home/acorson/dispotify
   cd dispotify
   ```

2. **Run installation script**:
   ```bash
   ./services/dispotify/install.sh
   ```

3. **Create Discord bot** (follow [setup_discord_bot.md](setup_discord_bot.md))

4. **Configure environment**:
   ```bash
   cd services/dispotify && cp .env.example .env
   nano .env  # Add your DISCORD_TOKEN
   ```

5. **Configure ALSA**:
   ```bash
   sudo cp ../../system/asound.conf /etc/asound.conf
   # Edit /etc/asound.conf and set correct audio device (hw:X,Y)
   # Find your device with: aplay -l
   ```

6. **Configure Raspotify**:
   ```bash
   sudo nano /etc/raspotify/conf
   # Set: LIBRESPOT_DEVICE="multi_output"
   # Set: LIBRESPOT_BACKEND="alsa"
   sudo systemctl restart raspotify
   ```

7. **Test loopback** (optional but recommended):
   ```bash
   source venv/bin/activate
   python tests/test_loopback.py
   # Play music on Spotify while running this test
   ```

8. **Install and start service**:
   ```bash
   sudo cp dispotify.service /etc/systemd/system/
   sudo systemctl daemon-reload
   sudo systemctl enable dispotify
   sudo systemctl start dispotify
   ```

9. **Check status**:
   ```bash
   sudo systemctl status dispotify
   journalctl -u dispotify -f
   ```

## Usage

1. Invite the bot to your Discord server (see [setup_discord_bot.md](setup_discord_bot.md))
2. Join a voice channel in Discord
3. Send `!join` command to the bot
4. Play music on Spotify via Raspotify
5. Audio streams to Discord voice channel!

## Commands

- `!join` - Join your current voice channel and start streaming
- `!leave` - Leave voice channel and stop streaming
- `!status` - Show bot status, CPU/memory usage, and audio buffer health

## How It Works

1. **You control music from Spotify app** - Play, pause, skip, volume control
2. **Raspotify receives Spotify Connect commands** - Acts as a Spotify device
3. **Audio is duplicated** - Goes to both physical speakers AND ALSA loopback device
4. **Bot captures from loopback** - Reads PCM audio from ALSA in 20ms frames
5. **Audio is buffered** - 8-frame buffer (160ms) smooths timing jitter and prevents dropouts
6. **Bot streams to Discord** - Encodes with Opus and sends to voice channel

## Resource Usage

**Measured on Raspberry Pi Zero 2 W (512MB RAM):**

- **Memory**: ~60MB idle, ~90MB streaming
- **CPU**: ~5% idle, ~20% streaming
- **Latency**: ~160ms end-to-end (includes 160ms buffer, acceptable for music)

## Troubleshooting

### Bot won't start
- Check logs: `journalctl -u dispotify -f`
- Verify Discord token in `.env` file
- Ensure Python dependencies installed: `source venv/bin/activate && pip list`

### No audio in Discord
- Test ALSA loopback: `python tests/test_loopback.py`
- Verify Raspotify is playing: Check speakers
- Check ALSA device: `aplay -l` and `arecord -l`
- Ensure bot has permissions in Discord (Connect, Speak)

### Choppy audio / dropouts
- Default buffer: `BUFFER_FRAMES=8` (160ms latency, good for most setups)
- For more stability: Increase to `BUFFER_FRAMES=16` in `.env` (320ms latency)
- For lower latency: Decrease to `BUFFER_FRAMES=4` in `.env` (80ms latency)
- Monitor health: Use `!status` command to see buffer level and underrun counts
- High ALSA underruns = hardware timing issues, increase buffer size
- High buffer underruns = system overloaded or network issues
- Check CPU usage: `!status` command (should be <50% during streaming)
- Check temperature: `vcgencmd measure_temp` (add heatsink if >80°C)

### Memory issues
- Check usage: `!status` command or `free -m`
- Verify systemd limits: `systemctl show dispotify | grep Memory`
- Review logs for memory warnings

### Permission errors
- Add user to audio group: `sudo usermod -a -G audio pi`
- Log out and back in for group changes to take effect

## Architecture Details

### ALSA Multi-Output Configuration

The [system/asound.conf](../../system/asound.conf) file creates a virtual multi-output device that duplicates audio to both speakers and the loopback device. This allows simultaneous local playback and Discord streaming without file storage.

### Audio Buffering Architecture

Dispotify uses a two-level buffering system to prevent audio dropouts:

1. **ALSA Hardware Buffer** - Kernel-level ring buffer in the loopback device
2. **Application Buffer** - Configurable frame buffer (default 8 frames = 160ms) that absorbs timing jitter

The application buffer tracks two types of underruns:
- **ALSA Underruns** - Hardware/kernel timing issues (acceptable if <5%)
- **Buffer Underruns** - Application buffer exhausted (should be 0 in normal operation)

Use `!status` command to monitor buffer health in real-time.

### Resource Optimization

- **Minimal Discord intents** - Only voice_states enabled, saves ~30MB
- **Configurable audio buffers** - Default 8 frames (160ms latency), ~30KB memory
- **Direct ALSA access** - No FFmpeg/GStreamer overhead
- **systemd resource limits** - Hard caps prevent OOM on low-memory devices

## Project Structure

```
services/dispotify/
├── bot.py                   # Main entry point
├── src/
│   ├── config.py            # Configuration management
│   ├── logger.py            # Logging setup
│   ├── audio/
│   │   ├── capture.py       # ALSA audio capture
│   │   └── stream.py        # Discord AudioSource adapter
│   └── commands/
│       └── voice.py         # Voice commands
├── tests/                   # Integration tests (need real ALSA hardware)
├── dispotify.service        # systemd unit
├── install.sh               # Installation script (venv, dependencies, .env)
├── setup_discord_bot.md     # Discord bot creation guide
└── .env.example             # Configuration template (copy to .env)
```

Shared Pi configuration used by the bot lives outside this folder: [system/asound.conf](../../system/asound.conf)
(ALSA multi-output + loopback) and [system/setup_alsa.sh](../../system/setup_alsa.sh) (loads `snd-aloop`).

## Security

- **Never commit `.env` file** - Contains Discord bot token
- **Regenerate token if compromised** - Discord Developer Portal
- **Use private Discord server** - For legal/ToS compliance
- **systemd security hardening** - NoNewPrivileges, PrivateTmp enabled

## License

MIT License - See LICENSE file for details

## Contributing

This is a personal project for streaming Raspotify to Discord. Feel free to fork and adapt for your own use.

## Acknowledgments

- Built with [discord.py](https://github.com/Rapptz/discord.py)
- Uses [Raspotify](https://github.com/dtcooper/raspotify) for Spotify Connect
- Inspired by the need to share music on Raspberry Pi to Discord
