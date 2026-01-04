"""Discord AudioSource adapter for ALSA audio"""

import logging
import discord
from .capture import ALSACapture

logger = logging.getLogger("dispotify")


class ALSASource(discord.AudioSource):
    """
    Adapt ALSA audio capture to discord.py AudioSource interface.

    Discord.py calls read() 50 times per second (every 20ms) to get
    audio frames. This adapter pulls from ALSACapture and provides
    PCM data in the format Discord expects.
    """

    def __init__(self, capture: ALSACapture):
        """
        Initialize Discord audio source from ALSA capture.

        Args:
            capture: ALSACapture instance to read audio from
        """
        self.capture = capture
        self.frames_read = 0
        logger.info("Discord audio source initialized")

    def read(self):
        """
        Read 20ms of audio for Discord.

        Called by discord.py approximately 50 times per second.
        Must return exactly 3840 bytes of PCM data (960 samples * 2 channels * 2 bytes).

        Returns:
            bytes: PCM audio data, or empty bytes to stop playback
        """
        data = self.capture.read_frame()
        self.frames_read += 1

        # Log progress periodically (every 10 seconds = 500 frames)
        if self.frames_read % 500 == 0:
            logger.debug(f"Streamed {self.frames_read} frames ({self.frames_read // 50}s)")

        return data

    def cleanup(self):
        """Cleanup audio source and underlying ALSA capture"""
        logger.info(f"Cleaning up audio source (streamed {self.frames_read} frames)")
        if self.capture:
            self.capture.cleanup()
        self.frames_read = 0

    def is_opus(self):
        """
        Return False to indicate this is PCM audio.

        Discord.py will handle Opus encoding internally.
        """
        return False
