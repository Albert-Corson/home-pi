#!/usr/bin/env python3
"""Generate the gentle two-note chime played when a Bluetooth device connects.

Usage: python3 services/bluetooth/make_chime.py <output.wav>

Written as 48kHz stereo S16_LE so it plays on projector_out without resampling.
"""
import math
import struct
import sys
import wave

RATE = 48000
VOLUME = 0.12  # Quiet: about -18 dBFS
# (frequency Hz, start s, duration s): E5 then A5, a soft rising interval
NOTES = [(659.25, 0.0, 0.9), (880.0, 0.18, 1.1)]
LENGTH = 1.35


def sample(t):
    value = 0.0
    for freq, start, duration in NOTES:
        dt = t - start
        if 0 <= dt < duration:
            attack = min(dt / 0.015, 1.0)       # 15ms fade-in, no click
            decay = math.exp(-dt * 4.0)         # bell-like fade-out
            release = min((duration - dt) / 0.05, 1.0)
            # A little second harmonic makes it sound like a chime, not a beep
            tone = math.sin(2 * math.pi * freq * dt) + 0.2 * math.sin(4 * math.pi * freq * dt)
            value += tone * attack * decay * release
    return value * VOLUME


def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    frames = bytearray()
    for i in range(int(RATE * LENGTH)):
        s = int(max(-1.0, min(1.0, sample(i / RATE))) * 32767)
        frames += struct.pack("<hh", s, s)
    with wave.open(sys.argv[1], "wb") as out:
        out.setnchannels(2)
        out.setsampwidth(2)
        out.setframerate(RATE)
        out.writeframes(bytes(frames))


if __name__ == "__main__":
    main()
