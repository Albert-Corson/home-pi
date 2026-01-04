#!/usr/bin/env python3
"""
Test Dispotify audio capture module.

This script tests the ALSACapture class to ensure it properly
initializes and captures audio frames. Useful for debugging
audio issues without running the full Discord bot.

Usage:
    python tests/test_audio_capture.py
"""

import sys
import os
import time

# Add parent directory to path to import src modules
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

try:
    from src.audio.capture import ALSACapture
    from src.config import Config
except ImportError as e:
    print(f"Error importing modules: {e}")
    print("Make sure you're running from the project root directory")
    sys.exit(1)


def test_capture(duration=5):
    """
    Test ALSACapture class.

    Args:
        duration: How long to capture (seconds)
    """
    print("=== Dispotify Audio Capture Test ===")
    print(f"Configuration:")
    print(f"  Device: {Config.ALSA_DEVICE}")
    print(f"  Sample rate: {Config.AUDIO_SAMPLE_RATE} Hz")
    print(f"  Channels: {Config.AUDIO_CHANNELS}")
    print(f"  Period size: {Config.AUDIO_PERIOD_SIZE} samples")
    print()

    try:
        # Create ALSACapture instance
        print("Initializing ALSACapture...")
        capture = ALSACapture()
        print("✓ ALSACapture initialized")
        print()

        print(f"Capturing for {duration} seconds...")
        print("Play Spotify music to test audio capture")
        print()

        frames_captured = 0
        frames_with_audio = 0
        start_time = time.time()

        # Capture frames
        while time.time() - start_time < duration:
            frame = capture.read_frame()

            frames_captured += 1

            # Check if frame contains audio
            has_audio = any(b != 0 for b in frame[:100])

            if has_audio:
                frames_with_audio += 1
                status = "🔊"
            else:
                status = "🔇"

            # Print every second
            if frames_captured % 50 == 0:
                elapsed = time.time() - start_time
                print(f"[{elapsed:5.1f}s] Frames: {frames_captured:4d}, "
                      f"Audio: {frames_with_audio:4d} {status}")

            # 20ms delay (matching Discord frame rate)
            time.sleep(0.02)

        # Print summary
        print()
        print("=== Test Complete ===")
        print(f"Total frames: {frames_captured}")
        print(f"Frames with audio: {frames_with_audio}")
        print(f"Frames with silence: {frames_captured - frames_with_audio}")

        if frames_with_audio > 0:
            print()
            print("✓ SUCCESS: Audio capture working!")
        else:
            print()
            print("⚠ WARNING: No audio detected")
            print("  Make sure Spotify is playing music")

        # Cleanup
        capture.cleanup()
        print()
        print("✓ Cleanup complete")

    except Exception as e:
        print(f"✗ Error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

    except KeyboardInterrupt:
        print()
        print("Test interrupted by user")
        if 'capture' in locals():
            capture.cleanup()
        sys.exit(0)


if __name__ == "__main__":
    # Check if .env file exists
    if not os.path.exists('.env'):
        print("Warning: .env file not found")
        print("Creating from .env.example...")
        os.system("cp .env.example .env")
        print()

    duration = 5
    if len(sys.argv) > 1:
        duration = int(sys.argv[1])

    test_capture(duration)
