#!/bin/bash
# Setup ALSA loopback module for Dispotify

set -e

echo "=== Dispotify ALSA Loopback Setup ==="
echo ""

# Check if running as root
if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    echo "The script will prompt for sudo when needed"
    exit 1
fi

# Load the snd-aloop kernel module
echo "Loading ALSA loopback module..."
sudo modprobe snd-aloop

# Check if module loaded successfully
if lsmod | grep -q snd_aloop; then
    echo "✓ ALSA loopback module loaded successfully"
else
    echo "✗ Failed to load ALSA loopback module"
    exit 1
fi

# Make module load persistent across reboots
if ! grep -q "^snd-aloop" /etc/modules 2>/dev/null; then
    echo "Adding snd-aloop to /etc/modules for auto-load on boot..."
    echo "snd-aloop" | sudo tee -a /etc/modules > /dev/null
    echo "✓ Module will load automatically on boot"
else
    echo "✓ snd-aloop already in /etc/modules"
fi

# Display available capture devices
echo ""
echo "=== Available ALSA Capture Devices ==="
arecord -l

echo ""
echo "=== Available ALSA Playback Devices ==="
aplay -l

echo ""
echo "=== Loopback Setup Complete ==="
echo ""
echo "Next steps:"
echo "1. Edit system/asound.conf and set your physical audio device (hw:X,Y)"
echo "2. Copy system/asound.conf to /etc/asound.conf:"
echo "   sudo cp system/asound.conf /etc/asound.conf"
echo "3. Configure Raspotify to use 'multi_output' device"
echo "4. Test with: python services/dispotify/tests/test_loopback.py"
