"""ALSA audio capture from loopback device"""

import logging
import alsaaudio
from ..config import Config

logger = logging.getLogger("dispotify")


class ALSACapture:
    """
    Capture audio from ALSA loopback device.

    Captures PCM audio at 48kHz, 16-bit, stereo from the ALSA loopback
    device where Raspotify outputs audio. Handles buffer underruns
    gracefully by returning silence.
    """

    def __init__(
        self,
        device=None,
        rate=None,
        channels=None,
        period_size=None,
    ):
        """
        Initialize ALSA audio capture.

        Args:
            device: ALSA device string (default: from config)
            rate: Sample rate in Hz (default: 48000 from config)
            channels: Number of channels (default: 2 from config)
            period_size: Period size in frames (default: 960 from config)
        """
        self.device = device or Config.ALSA_DEVICE
        self.rate = rate or Config.AUDIO_SAMPLE_RATE
        self.channels = channels or Config.AUDIO_CHANNELS
        self.period_size = period_size or Config.AUDIO_PERIOD_SIZE

        # Calculate frame size in bytes (period_size * channels * 2 bytes per sample)
        self.frame_size = self.period_size * self.channels * 2

        # Track underruns and frames read for diagnostics
        self.alsa_underruns = 0
        self.frames_read = 0

        logger.info(f"Initializing ALSA capture from device: {self.device}")
        logger.info(
            f"Audio config: {self.rate}Hz, {self.channels}ch, "
            f"{self.period_size} samples/period"
        )

        try:
            # Initialize PCM capture device
            self.pcm = alsaaudio.PCM(
                alsaaudio.PCM_CAPTURE, alsaaudio.PCM_NONBLOCK, device=self.device
            )

            # Configure PCM parameters
            self.pcm.setchannels(self.channels)
            self.pcm.setrate(self.rate)
            self.pcm.setformat(alsaaudio.PCM_FORMAT_S16_LE)
            self.pcm.setperiodsize(self.period_size)

            logger.info("ALSA capture initialized successfully")

        except alsaaudio.ALSAAudioError as e:
            logger.error(f"Failed to initialize ALSA device: {e}")
            logger.error(
                f"Make sure the loopback module is loaded: sudo modprobe snd-aloop"
            )
            logger.error(
                f"Check available devices with: arecord -l"
            )
            raise

    def read_frame(self):
        """
        Read one audio frame from ALSA device.

        Reads exactly one period (20ms @ 48kHz = 960 samples).
        Returns silence on buffer underrun instead of raising exception.

        Returns:
            bytes: PCM audio data (3840 bytes = 960 samples * 2 channels * 2 bytes)
                   or silence if no audio available
        """
        try:
            length, data = self.pcm.read()

            if length > 0:
                # Successfully read audio data
                self.frames_read += 1
                return data
            elif length == 0:
                # No data available (underrun), return silence
                self.alsa_underruns += 1
                # Log warning every 100 underruns with percentage
                if self.alsa_underruns % 100 == 0:
                    total_attempts = self.frames_read + self.alsa_underruns
                    underrun_pct = 100 * self.alsa_underruns / max(1, total_attempts)
                    logger.warning(
                        f"ALSA underruns: {self.alsa_underruns}/{total_attempts} "
                        f"({underrun_pct:.1f}%)"
                    )
                return b"\x00" * self.frame_size
            else:
                # Negative length indicates error
                logger.warning(f"ALSA read error: {length}")
                return b"\x00" * self.frame_size

        except alsaaudio.ALSAAudioError as e:
            # Device error, return silence
            logger.warning(f"ALSA read exception: {e}")
            return b"\x00" * self.frame_size

    def cleanup(self):
        """Close ALSA device and cleanup resources"""
        try:
            if hasattr(self, "pcm"):
                self.pcm.close()
                total_attempts = self.frames_read + self.alsa_underruns
                if total_attempts > 0:
                    underrun_pct = 100 * self.alsa_underruns / total_attempts
                    logger.info(
                        f"ALSA capture closed: {self.frames_read} frames read, "
                        f"{self.alsa_underruns} underruns ({underrun_pct:.1f}%)"
                    )
                else:
                    logger.info("ALSA capture closed")
        except Exception as e:
            logger.error(f"Error closing ALSA device: {e}")
        finally:
            # Reset counters
            self.frames_read = 0
            self.alsa_underruns = 0

    def __enter__(self):
        """Context manager enter"""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit"""
        self.cleanup()
        return False
