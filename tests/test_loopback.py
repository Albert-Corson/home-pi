#!/usr/bin/env python3
"""
Test ALSA loopback device.

This script verifies that the ALSA loopback is working correctly by
attempting to capture audio from the loopback device. Run this while
playing music via Raspotify to verify audio is being captured.

Usage:
    python tests/test_loopback.py

Expected behavior:
    - If Spotify is playing: You'll see captured frames with data
    - If Spotify is not playing: You'll see mostly empty/zero frames
    - If loopback not configured: Script will fail with device error
"""

import sys
import time
try:
    import alsaaudio
except ImportError:
    print("Error: alsaaudio not installed")
    print("Install with: pip install pyalsaaudio")
    sys.exit(1)


def test_loopback(device="plughw:Loopback,1,0", duration=10):
    """
    Test ALSA loopback capture.

    Args:
        device: ALSA device to capture from
        duration: How long to capture (seconds)
    """
    print("=== ALSA Loopback Test ===")
    print(f"Device: {device}")
    print(f"Duration: {duration} seconds")
    print(f"Sample rate: 48000 Hz")
    print(f"Channels: 2 (stereo)")
    print(f"Period size: 960 samples (20ms)")
    print()

    try:
        # Open PCM device for capture
        pcm = alsaaudio.PCM(
            alsaaudio.PCM_CAPTURE,
            alsaaudio.PCM_NONBLOCK,
            device=device
        )

        # Configure audio parameters
        pcm.setchannels(2)
        pcm.setrate(48000)
        pcm.setformat(alsaaudio.PCM_FORMAT_S16_LE)
        pcm.setperiodsize(960)

        print("✓ ALSA device opened successfully")
        print()
        print("Capturing audio... (play Spotify music to test)")
        print("Press Ctrl+C to stop early")
        print()

        frames_captured = 0
        frames_with_data = 0
        start_time = time.time()

        # Capture for specified duration
        while time.time() - start_time < duration:
            length, data = pcm.read()

            if length > 0:
                frames_captured += 1

                # Check if frame contains audio (not just silence)
                # Simple heuristic: check if any bytes are non-zero
                has_audio = any(b != 0 for b in data[:100])  # Check first 100 bytes

                if has_audio:
                    frames_with_data += 1
                    status = "🔊 Audio"
                else:
                    status = "🔇 Silence"

                # Print every 50 frames (1 second)
                if frames_captured % 50 == 0:
                    elapsed = time.time() - start_time
                    print(f"[{elapsed:5.1f}s] Frames: {frames_captured:4d}, "
                          f"With audio: {frames_with_data:4d}, "
                          f"Status: {status}")

            # Sleep briefly to avoid busy loop
            time.sleep(0.01)

        # Print summary
        print()
        print("=== Test Complete ===")
        print(f"Total frames captured: {frames_captured}")
        print(f"Frames with audio: {frames_with_data}")
        print(f"Frames with silence: {frames_captured - frames_with_data}")

        if frames_with_data > 0:
            print()
            print("✓ SUCCESS: Audio captured from loopback!")
            print("  The ALSA loopback is working correctly.")
        else:
            print()
            print("⚠ WARNING: No audio detected")
            print("  Possible causes:")
            print("  - Spotify is not playing music")
            print("  - Raspotify is not configured to use multi_output device")
            print("  - ALSA configuration incorrect")

        pcm.close()

    except alsaaudio.ALSAAudioError as e:
        print(f"✗ ALSA Error: {e}")
        print()
        print("Troubleshooting:")
        print("1. Check if loopback module is loaded:")
        print("   lsmod | grep snd_aloop")
        print("2. Load module if missing:")
        print("   sudo modprobe snd-aloop")
        print("3. Check available capture devices:")
        print("   arecord -l")
        print("4. Verify device name is correct")
        sys.exit(1)

    except KeyboardInterrupt:
        print()
        print("Test interrupted by user")
        sys.exit(0)


if __name__ == "__main__":
    # Parse command line arguments
    device = "plughw:Loopback,1,0"
    duration = 10

    if len(sys.argv) > 1:
        device = sys.argv[1]
    if len(sys.argv) > 2:
        duration = int(sys.argv[2])

    test_loopback(device, duration)
