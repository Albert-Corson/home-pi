"""Configuration management for Dispotify bot"""

import os
from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()


class Config:
    """Configuration constants for the bot"""

    # Discord Configuration
    DISCORD_TOKEN = os.getenv("DISCORD_TOKEN")
    if not DISCORD_TOKEN:
        raise ValueError("DISCORD_TOKEN environment variable is required")

    COMMAND_PREFIX = os.getenv("COMMAND_PREFIX", "!")

    # Audio Configuration (Discord requires 48kHz, 16-bit PCM, stereo)
    AUDIO_SAMPLE_RATE = int(os.getenv("AUDIO_SAMPLE_RATE", "48000"))
    AUDIO_CHANNELS = int(os.getenv("AUDIO_CHANNELS", "2"))
    AUDIO_PERIOD_SIZE = int(os.getenv("AUDIO_PERIOD_SIZE", "960"))  # 20ms @ 48kHz

    # ALSA device for audio capture
    ALSA_DEVICE = os.getenv("ALSA_DEVICE", "plughw:Loopback,1,0")

    # Buffer configuration (4 frames = 80ms latency, ~15KB memory)
    BUFFER_FRAMES = int(os.getenv("BUFFER_FRAMES", "8"))

    # Discord Opus encoder configuration
    OPUS_BITRATE = int(os.getenv("OPUS_BITRATE", "96"))  # Default 96 kbps for non-boosted servers
    OPUS_SIGNAL_TYPE = os.getenv("OPUS_SIGNAL_TYPE", "music")
    OPUS_PACKET_LOSS = float(os.getenv("OPUS_PACKET_LOSS", "0.01"))  # Default 1% for stable networks
    OPUS_AUTO_BITRATE = os.getenv("OPUS_AUTO_BITRATE", "true").lower() == "true"

    # Logging
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

    # Resource limits
    MAX_MEMORY_MB = int(os.getenv("MAX_MEMORY_MB", "100"))

    # Auto-leave configuration
    AUTO_LEAVE_ENABLED = os.getenv("AUTO_LEAVE_ENABLED", "true").lower() == "true"

    @classmethod
    def validate(cls):
        """Validate configuration settings"""
        if cls.AUDIO_SAMPLE_RATE != 48000:
            raise ValueError("Discord requires AUDIO_SAMPLE_RATE=48000")

        if cls.AUDIO_CHANNELS != 2:
            raise ValueError("Discord requires AUDIO_CHANNELS=2 (stereo)")

        if cls.AUDIO_PERIOD_SIZE != 960:
            raise ValueError(
                "AUDIO_PERIOD_SIZE should be 960 (20ms @ 48kHz) for Discord"
            )

        if not 16 <= cls.OPUS_BITRATE <= 512:
            raise ValueError("OPUS_BITRATE must be between 16 and 512 kbps")

        if cls.OPUS_SIGNAL_TYPE not in ['auto', 'voice', 'music']:
            raise ValueError("OPUS_SIGNAL_TYPE must be 'auto', 'voice', or 'music'")

        if not 0.0 <= cls.OPUS_PACKET_LOSS <= 1.0:
            raise ValueError("OPUS_PACKET_LOSS must be between 0.0 and 1.0")

        return True


# Validate configuration on import
Config.validate()
