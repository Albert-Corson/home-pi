#!/usr/bin/env python3
"""
Comprehensive audio diagnostic script.

This script helps diagnose why the bot is playing buzzing noise instead of music.
It tests various ALSA configurations and sample rates to identify the issue.

Usage:
    python tests/diagnose_audio.py
"""

import sys
import time
import struct

try:
    import alsaaudio
except ImportError:
    print("Error: alsaaudio not installed")
    print("Install with: pip install pyalsaaudio")
    sys.exit(1)


def list_alsa_devices():
    """List all available ALSA capture devices."""
    print("=== Available ALSA Capture Devices ===")
    try:
        devices = alsaaudio.pcms(alsaaudio.PCM_CAPTURE)
        for i, device in enumerate(devices):
            print(f"  {i+1}. {device}")
        print()
        return devices
    except Exception as e:
        print(f"Error listing devices: {e}")
        return []


def analyze_audio_data(data, sample_format='S16_LE'):
    """
    Analyze captured audio data to determine if it's real audio or noise.

    Returns:
        dict with analysis results
    """
    if not data:
        return {"type": "empty", "description": "No data"}

    # Convert bytes to samples (S16_LE = signed 16-bit little-endian)
    num_samples = len(data) // 2
    samples = struct.unpack(f'<{num_samples}h', data[:num_samples * 2])

    # Calculate statistics
    max_val = max(samples)
    min_val = min(samples)
    avg_abs = sum(abs(s) for s in samples) / num_samples if num_samples > 0 else 0

    # Detect patterns
    all_zero = all(s == 0 for s in samples)
    all_same = len(set(samples)) == 1

    # Check for reasonable audio levels
    # Real music typically has average absolute values > 1000
    # Noise/buzzing might have different patterns

    result = {
        "max": max_val,
        "min": min_val,
        "avg_abs": avg_abs,
        "num_samples": num_samples,
        "all_zero": all_zero,
        "all_same": all_same
    }

    if all_zero:
        result["type"] = "silence"
        result["description"] = "Complete silence (all zeros)"
    elif all_same:
        result["type"] = "constant"
        result["description"] = f"Constant value: {samples[0]}"
    elif avg_abs < 100:
        result["type"] = "very_quiet"
        result["description"] = "Very quiet audio (might be noise floor)"
    elif avg_abs > 10000:
        result["type"] = "loud"
        result["description"] = "Loud audio (might be clipping or noise)"
    else:
        result["type"] = "normal"
        result["description"] = "Normal audio levels"

    return result


def test_device_configuration(device, rate, channels=2, period_size=960):
    """
    Test a specific ALSA device configuration.

    Returns:
        True if audio captured successfully, False otherwise
    """
    print(f"\n--- Testing: {device} @ {rate}Hz ---")

    try:
        # Open PCM device
        pcm = alsaaudio.PCM(
            alsaaudio.PCM_CAPTURE,
            alsaaudio.PCM_NONBLOCK,
            device=device
        )

        # Configure
        pcm.setchannels(channels)
        pcm.setrate(rate)
        pcm.setformat(alsaaudio.PCM_FORMAT_S16_LE)
        pcm.setperiodsize(period_size)

        print(f"  ✓ Device opened: {channels}ch, {rate}Hz, period={period_size}")

        # Capture a few frames
        print("  Capturing 5 seconds of audio...")
        frames_captured = 0
        audio_detected = False

        start_time = time.time()
        sample_data = None

        while time.time() - start_time < 5:
            length, data = pcm.read()

            if length > 0:
                frames_captured += 1

                # Analyze first captured frame
                if frames_captured == 1:
                    sample_data = data

                # Check if this frame has audio
                if data and any(b != 0 for b in data[:100]):
                    audio_detected = True

            time.sleep(0.01)

        pcm.close()

        # Analyze the sample data
        if sample_data:
            analysis = analyze_audio_data(sample_data)
            print(f"  Audio analysis: {analysis['description']}")
            print(f"    - Type: {analysis['type']}")
            print(f"    - Avg absolute value: {analysis['avg_abs']:.1f}")
            print(f"    - Range: {analysis['min']} to {analysis['max']}")

        print(f"  Frames captured: {frames_captured}")
        print(f"  Audio detected: {'YES' if audio_detected else 'NO'}")

        return audio_detected, analysis if sample_data else None

    except alsaaudio.ALSAAudioError as e:
        print(f"  ✗ ALSA Error: {e}")
        return False, None
    except Exception as e:
        print(f"  ✗ Error: {e}")
        return False, None


def main():
    """Run comprehensive audio diagnostics."""
    print("╔═══════════════════════════════════════════════════════╗")
    print("║  Dispotify Audio Diagnostic Tool                     ║")
    print("╚═══════════════════════════════════════════════════════╝")
    print()

    # List available devices
    devices = list_alsa_devices()

    if not devices:
        print("No capture devices found!")
        return

    # Test configurations
    print("\n=== Testing Different Configurations ===")
    print()
    print("INSTRUCTIONS:")
    print("  1. Make sure Spotify is playing music via Raspotify")
    print("  2. Verify you can hear music on your Bluetooth speaker")
    print("  3. This script will test different ALSA configurations")
    print()
    input("Press Enter when music is playing...")
    print()

    # Common configurations to test
    test_configs = [
        # (device, sample_rate, description)
        ("hw:Loopback,1,0", 48000, "Loopback subdevice 1 @ 48kHz (current config)"),
        ("hw:Loopback,1,0", 44100, "Loopback subdevice 1 @ 44.1kHz"),
        ("hw:Loopback,0,0", 48000, "Loopback subdevice 0 @ 48kHz"),
        ("hw:Loopback,0,0", 44100, "Loopback subdevice 0 @ 44.1kHz"),
        ("plughw:Loopback,1,0", 48000, "Loopback with plug plugin @ 48kHz"),
    ]

    results = []

    for device, rate, description in test_configs:
        print(f"\nTesting: {description}")
        success, analysis = test_device_configuration(device, rate)
        results.append({
            "device": device,
            "rate": rate,
            "description": description,
            "success": success,
            "analysis": analysis
        })
        time.sleep(0.5)  # Brief pause between tests

    # Summary
    print("\n\n=== DIAGNOSTIC SUMMARY ===")
    print()

    working_configs = [r for r in results if r["success"]]

    if not working_configs:
        print("❌ NO WORKING CONFIGURATIONS FOUND")
        print()
        print("Possible causes:")
        print("  1. Raspotify is not outputting to the loopback device")
        print("  2. ALSA multi_output configuration is incorrect")
        print("  3. snd-aloop module not configured correctly")
        print()
        print("Next steps:")
        print("  1. Check Raspotify config: /etc/raspotify/conf")
        print("     Should have: LIBRESPOT_DEVICE=\"multi_output\"")
        print("  2. Check ALSA config: /etc/asound.conf")
        print("  3. Restart Raspotify: sudo systemctl restart raspotify")
        print("  4. Test with: speaker-test -D multi_output -c 2")
    else:
        print("✓ FOUND WORKING CONFIGURATIONS:")
        print()
        for r in working_configs:
            print(f"  • {r['description']}")
            print(f"    Device: {r['device']}, Rate: {r['rate']}Hz")
            if r['analysis']:
                print(f"    Audio type: {r['analysis']['type']}")
                print(f"    Avg level: {r['analysis']['avg_abs']:.1f}")
            print()

        # Recommend best configuration
        best = working_configs[0]
        if best['device'] != "hw:Loopback,1,0" or best['rate'] != 48000:
            print("⚠ RECOMMENDED FIX:")
            print()
            print(f"  Update your bot configuration to use:")
            print(f"    ALSA_DEVICE=\"{best['device']}\"")
            print(f"    AUDIO_SAMPLE_RATE={best['rate']}")
            print()
            print("  Edit: /home/acorson/dispotify.instance/services/dispotify/.env")
        else:
            print("✓ Current configuration should work!")
            print()
            print("  If you're still getting buzzing, the issue might be:")
            print("  1. Raspotify not sending audio to loopback")
            print("  2. Wrong ALSA device in bot config")
            print("  3. Sample rate mismatch")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nDiagnostic interrupted by user")
        sys.exit(0)
