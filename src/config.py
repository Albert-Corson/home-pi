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
    BUFFER_FRAMES = int(os.getenv("BUFFER_FRAMES", "4"))

    # Logging
    LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")

    # Resource limits
    MAX_MEMORY_MB = int(os.getenv("MAX_MEMORY_MB", "100"))

    # Auto-leave configuration
    AUTO_LEAVE_ENABLED = os.getenv("AUTO_LEAVE_ENABLED", "true").lower() == "true"

    # Spotify Configuration
    SPOTIFY_CLIENT_ID = os.getenv("SPOTIFY_CLIENT_ID")
    SPOTIFY_CLIENT_SECRET = os.getenv("SPOTIFY_CLIENT_SECRET")
    SPOTIFY_REDIRECT_URI = os.getenv("SPOTIFY_REDIRECT_URI", "http://localhost:8888/callback")
    SPOTIFY_DEVICE_NAME = os.getenv("SPOTIFY_DEVICE_NAME", "raspotify")
    SPOTIFY_CACHE_PATH = os.getenv("SPOTIFY_CACHE_PATH", ".spotify_cache")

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

        return True


# Validate configuration on import
Config.validate()
