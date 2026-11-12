# Dispotify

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
   chmod +x scripts/install.sh
   ./scripts/install.sh
   ```

3. **Create Discord bot** (follow `scripts/setup_discord_bot.md`)

4. **Configure environment**:
   ```bash
   cp .env.example .env
   nano .env  # Add your DISCORD_TOKEN
   ```

5. **Configure ALSA**:
   ```bash
   sudo cp config/asound.conf /etc/asound.conf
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
   sudo cp config/dispotify.service /etc/systemd/system/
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

1. Invite the bot to your Discord server (see `scripts/setup_discord_bot.md`)
2. Join a voice channel in Discord
3. Send `!join` command to the bot
4. Play music on Spotify via Raspotify
5. Audio streams to Discord voice channel!

## Commands

- `!join` - Join your current voice channel and start streaming
- `!leave` - Leave voice channel and stop streaming
- `!status` - Show bot status, CPU/memory usage, and audio buffer health

## Bluetooth Receiver (Projector Audio)

The Pi can also act as a Bluetooth speaker (A2DP sink): audio from a Bluetooth source such as a video projector is played on the wired speakers.

```bash
# Find the card name of the wired speakers (word after "card N:")
aplay -l

# Install and configure (BlueALSA sink + output to the speakers)
./scripts/setup_bluetooth_receiver.sh <speaker_card> [bluetooth_name]

# Open a 2-minute pairing window, then pick the Pi in the projector's Bluetooth menu
./scripts/pair_bluetooth.sh
```

The Pi is only discoverable during the pairing window; paired devices are trusted and reconnect automatically. A short, quiet chime plays on the speakers when a device connects (`dispotify-bt-chime.service`; regenerate the sound with `scripts/make_chime.py`). Received audio goes to the `projector_out` ALSA device (`/etc/alsa/conf.d/60-projector.conf`), which uses `dmix` so it can share the speakers. It is not sent to Discord.

Logs: `journalctl -u bluealsa -u bluealsa-aplay -f`

### Status page

```bash
./scripts/install_bt_status.sh [hostname]   # default: bluetooth.local
```

Serves http://bluetooth.local:8081 (`btstatus/`, `btstatus.service`): projector connection, audio delay reported by BlueALSA, Bluetooth reception (received vs. expected codec bitrate), dropouts, RSSI/link quality, a 30-minute history and recent events. Its **reset** button reloads the Bluetooth chip and calls the projector back (`dispotify-bt-reset.service`, i.e. `dispotify-bt-watchdog --force`). The name is added to Pi-hole's local DNS and announced over mDNS (`btstatus-mdns.service`) for Apple devices.

Notes (Pi Zero 2 W):
- Wi-Fi and Bluetooth share one chip. With Wi-Fi power saving on, Bluetooth freezes a few seconds into streaming (`dmesg` shows `hci0: command tx timeout`), so the setup script turns it off.
- The chip can still freeze occasionally. The Pi then still shows the projector as connected and the projector can't reconnect. `dispotify-bt-watchdog.timer` checks the chip every 30 s and reloads `hci_uart` when it stops responding, then reconnects the devices that were connected (`journalctl -t dispotify-bt-watchdog`). Sources only reconnect by themselves at power-on, so without this a mid-session freeze needs a manual reconnect. Manual recovery: `sudo modprobe -r hci_uart && sudo modprobe hci_uart`, then restart `bluetooth bluealsa bluealsa-aplay`.
- A paired source such as a projector reconnects by itself when it powers on.
- If the sound becomes choppy, disconnect and reconnect from the source. Keeping the Pi away from the Wi-Fi router helps.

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

The `config/asound.conf` file creates a virtual multi-output device that duplicates audio to both speakers and the loopback device. This allows simultaneous local playback and Discord streaming without file storage.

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
dispotify/
├── bot.py                        # Main entry point
├── src/
│   ├── config.py                # Configuration management
│   ├── logger.py                # Logging setup
│   ├── audio/
│   │   ├── capture.py           # ALSA audio capture
│   │   └── stream.py            # Discord AudioSource adapter
│   └── commands/
│       └── voice.py             # Voice commands
├── config/
│   ├── asound.conf              # ALSA configuration template
│   └── dispotify.service        # systemd service file
├── scripts/
│   ├── setup_alsa.sh            # ALSA loopback setup
│   ├── setup_discord_bot.md     # Discord bot creation guide
│   └── install.sh               # Installation script
└── tests/
    └── test_loopback.py         # ALSA loopback verification
```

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
