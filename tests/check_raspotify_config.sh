#!/bin/bash
# Check Raspotify and ALSA configuration

echo "╔═══════════════════════════════════════════════════════╗"
echo "║  Raspotify & ALSA Configuration Check                ║"
echo "╚═══════════════════════════════════════════════════════╝"
echo ""

echo "=== 1. Check ALSA Loopback Module ==="
if lsmod | grep -q snd_aloop; then
    echo "✓ snd-aloop module is loaded"
    lsmod | grep snd_aloop
else
    echo "✗ snd-aloop module NOT loaded"
    echo "  Fix: sudo modprobe snd-aloop"
fi
echo ""

echo "=== 2. List ALSA Playback Devices ==="
aplay -l
echo ""

echo "=== 3. List ALSA Capture Devices ==="
arecord -l
echo ""

echo "=== 4. Check Raspotify Configuration ==="
if [ -f /etc/raspotify/conf ]; then
    echo "Raspotify config file exists:"
    echo "---"
    grep -v "^#" /etc/raspotify/conf | grep -v "^$"
    echo "---"
    echo ""

    # Check for LIBRESPOT_DEVICE setting
    if grep -q "LIBRESPOT_DEVICE" /etc/raspotify/conf; then
        device=$(grep "LIBRESPOT_DEVICE" /etc/raspotify/conf | grep -v "^#" | cut -d'=' -f2 | tr -d '"')
        echo "✓ LIBRESPOT_DEVICE is set to: $device"

        if [ "$device" = "multi_output" ]; then
            echo "  ✓ Configured to use multi_output (correct!)"
        else
            echo "  ⚠ NOT using multi_output! This is likely the problem."
            echo "    Change to: LIBRESPOT_DEVICE=\"multi_output\""
        fi
    else
        echo "⚠ LIBRESPOT_DEVICE not set in config"
        echo "  Add: LIBRESPOT_DEVICE=\"multi_output\""
    fi
else
    echo "✗ Raspotify config file not found at /etc/raspotify/conf"
fi
echo ""

echo "=== 5. Test ALSA multi_output Device ==="
echo "Testing if multi_output device exists..."
if aplay -L | grep -q "multi_output"; then
    echo "✓ multi_output device found"
else
    echo "⚠ multi_output device not found in aplay -L"
    echo "  Check /etc/asound.conf configuration"
fi
echo ""

echo "=== 6. Check /etc/asound.conf ==="
if [ -f /etc/asound.conf ]; then
    echo "✓ /etc/asound.conf exists"
    echo "---"
    cat /etc/asound.conf
    echo "---"
else
    echo "✗ /etc/asound.conf not found"
    echo "  You need to copy config/asound.conf to /etc/asound.conf"
fi
echo ""

echo "=== 7. Raspotify Service Status ==="
systemctl status raspotify --no-pager -l
echo ""

echo "=== RECOMMENDATIONS ==="
echo ""
echo "1. Make sure Raspotify is using multi_output:"
echo "   Edit: /etc/raspotify/conf"
echo "   Set: LIBRESPOT_DEVICE=\"multi_output\""
echo ""
echo "2. Restart Raspotify after any config changes:"
echo "   sudo systemctl restart raspotify"
echo ""
echo "3. Test multi_output device:"
echo "   speaker-test -D multi_output -c 2 -t wav"
echo "   (You should hear test tones on Bluetooth AND loopback should receive audio)"
echo ""
echo "4. Test loopback capture while playing Spotify:"
echo "   python tests/test_loopback.py"
echo ""
