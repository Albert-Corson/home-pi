"""Discord AudioSource adapter for ALSA audio"""

import logging
from collections import deque
import discord
from .capture import ALSACapture
from ..config import Config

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
        self.buffer_underruns = 0

        # Initialize frame buffer for smoothing timing jitter
        self.buffer = deque(maxlen=Config.BUFFER_FRAMES)

        logger.info(f"Discord audio source initialized with {Config.BUFFER_FRAMES}-frame buffer")

        # Pre-fill buffer before playback starts
        self._prefill_buffer()

    def _prefill_buffer(self):
        """
        Pre-fill buffer to minimum threshold before playback starts.

        Fills buffer to 50% capacity to provide initial protection
        against timing jitter without introducing excessive latency.
        """
        min_frames = max(1, Config.BUFFER_FRAMES // 2)  # 50% threshold, minimum 1
        while len(self.buffer) < min_frames:
            frame = self.capture.read_frame()
            self.buffer.append(frame)
        logger.info(f"Buffer pre-filled: {len(self.buffer)}/{Config.BUFFER_FRAMES} frames")

    def read(self):
        """
        Read 20ms of audio for Discord.

        Called by discord.py approximately 50 times per second.
        Must return exactly 3840 bytes of PCM data (960 samples * 2 channels * 2 bytes).

        Uses buffering to smooth ALSA timing jitter:
        1. Read-ahead: Continuously fill buffer from ALSA
        2. Pop oldest frame from buffer for Discord
        3. Return silence only when buffer is completely empty (true underrun)

        Returns:
            bytes: PCM audio data, or empty bytes to stop playback
        """
        # Try to read-ahead: add new frame to buffer if not full
        if len(self.buffer) < Config.BUFFER_FRAMES:
            frame = self.capture.read_frame()
            self.buffer.append(frame)

        # Pop oldest frame from buffer for Discord
        if self.buffer:
            data = self.buffer.popleft()
        else:
            # True underrun: buffer completely empty
            self.buffer_underruns += 1
            data = b'\x00' * self.capture.frame_size
            logger.warning(f"Buffer underrun #{self.buffer_underruns}")

        self.frames_read += 1

        # Log progress periodically with buffer health (every 10 seconds = 500 frames)
        if self.frames_read % 500 == 0:
            buffer_pct = 100 * len(self.buffer) / Config.BUFFER_FRAMES
            logger.debug(
                f"Streamed {self.frames_read} frames ({self.frames_read // 50}s), "
                f"Buffer: {len(self.buffer)}/{Config.BUFFER_FRAMES} ({buffer_pct:.0f}%), "
                f"Underruns: {self.buffer_underruns}"
            )

        return data

    def cleanup(self):
        """Cleanup audio source and underlying ALSA capture"""
        logger.info(
            f"Cleaning up audio source (streamed {self.frames_read} frames, "
            f"{self.buffer_underruns} buffer underruns)"
        )
        if self.capture:
            self.capture.cleanup()
        self.buffer.clear()
        self.frames_read = 0
        self.buffer_underruns = 0

    def is_opus(self):
        """
        Return False to indicate this is PCM audio.

        Discord.py will handle Opus encoding internally.
        """
        return False
