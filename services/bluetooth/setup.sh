#!/bin/bash
# Turn the Raspberry Pi into a Bluetooth audio receiver (A2DP sink).
# Audio sent from a Bluetooth source device (e.g. a TV) is played
# on the wired speakers.
#
# Usage: ./services/bluetooth/setup.sh <speaker_card> [bluetooth_name]
#   speaker_card    ALSA card name of the wired speakers (see `aplay -l`)
#   bluetooth_name  Name shown when pairing (default: Dispotify)

set -e

SPEAKER_CARD="$1"
BT_NAME="${2:-Dispotify}"
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== Dispotify Bluetooth Receiver Setup ==="
echo ""

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    echo "The script will prompt for sudo when needed"
    exit 1
fi

if [ -z "$SPEAKER_CARD" ]; then
    echo "Usage: $0 <speaker_card> [bluetooth_name]"
    echo ""
    echo "Pick the card name of your wired speakers (the word after 'card N:'):"
    aplay -l 2>/dev/null | grep '^card' || echo "  (aplay not found - install alsa-utils)"
    exit 1
fi

echo "Step 1: Installing Bluetooth packages..."
sudo apt-get update
sudo apt-get install -y bluez bluez-tools bluez-alsa-utils alsa-utils

# PipeWire/PulseAudio (desktop images) would grab the A2DP profile first
if systemctl --user is-active --quiet pipewire 2>/dev/null || pgrep -x pulseaudio >/dev/null; then
    echo "⚠ PipeWire/PulseAudio is running and may conflict with BlueALSA."
    echo "  On a headless Pi, use Raspberry Pi OS Lite or disable them."
fi

echo ""
echo "Step 2: Configuring BlueZ ($BT_NAME, audio sink class)..."
MAIN_CONF=/etc/bluetooth/main.conf

# Set "key = value" in [General], uncommenting it if present
set_general_key() {
    local key="$1" value="$2"
    if sudo grep -qE "^#?\s*${key}\s*=" "$MAIN_CONF"; then
        sudo sed -i -E "0,/^#?\s*${key}\s*=.*/s//${key} = ${value}/" "$MAIN_CONF"
    else
        sudo sed -i "/^\[General\]/a ${key} = ${value}" "$MAIN_CONF"
    fi
}

set_general_key Name "$BT_NAME"
set_general_key Class 0x200414              # Audio/Video: Loudspeaker
set_general_key DiscoverableTimeout 180     # Only discoverable while pairing
set_general_key FastConnectable true        # Faster reconnects from the source
set_general_key JustWorksRepairing always   # Accept re-pairing from a known device
echo "✓ Updated $MAIN_CONF"

echo ""
echo "Step 3: Enabling A2DP sink in BlueALSA..."
if systemctl cat bluealsa 2>/dev/null | grep -q '^ExecStart=.*a2dp-sink'; then
    echo "✓ bluealsa already runs with a2dp-sink"
else
    # bluez-alsa >= 4.3 renamed the daemon to bluealsad
    BLUEALSA_BIN="$(command -v bluealsad || command -v bluealsa)"
    sudo mkdir -p /etc/systemd/system/bluealsa.service.d
    # Keep a2dp-source so Bluetooth speakers (system/asound.conf) still work
    sudo tee /etc/systemd/system/bluealsa.service.d/dispotify.conf > /dev/null <<EOF
[Service]
ExecStart=
ExecStart=$BLUEALSA_BIN -S -p a2dp-source -p a2dp-sink
EOF
    echo "✓ bluealsa will run with a2dp-sink enabled"
fi

echo ""
echo "Step 4: Routing received audio to wired speakers ($SPEAKER_CARD)..."
sudo mkdir -p /etc/alsa/conf.d
sed "s/@SPEAKER_CARD@/$SPEAKER_CARD/" "$SCRIPT_DIR/alsa-projector.conf" \
    | sudo tee /etc/alsa/conf.d/60-projector.conf > /dev/null

sudo mkdir -p /etc/systemd/system/bluealsa-aplay.service.d
sudo tee /etc/systemd/system/bluealsa-aplay.service.d/dispotify.conf > /dev/null <<EOF
[Service]
ExecStart=
ExecStart=$(command -v bluealsa-aplay) -S --pcm=projector_out
EOF
echo "✓ Received audio will play on projector_out"

echo ""
echo "Step 5: Disabling Wi-Fi power saving..."
# On the Pi Zero 2 W, Wi-Fi and Bluetooth share one chip; with power saving
# on, the Bluetooth side freezes within seconds of A2DP streaming.
if [ -d /etc/NetworkManager/conf.d ]; then
    sudo tee /etc/NetworkManager/conf.d/99-wifi-powersave-off.conf > /dev/null <<EOF
# Dispotify: Wi-Fi power saving makes the Pi Zero 2 W Bluetooth chip freeze during A2DP streaming
[connection]
wifi.powersave = 2
EOF
    sudo nmcli general reload conf || true
fi
sudo apt-get install -y iw > /dev/null
sudo iw dev wlan0 set power_save off 2>/dev/null || true
echo "✓ Wi-Fi power saving off"

# The chip can still freeze occasionally; a watchdog resets it automatically
sudo install -m 755 "$SCRIPT_DIR/watchdog.sh" /usr/local/sbin/dispotify-bt-watchdog
sudo install -m 644 "$SCRIPT_DIR/dispotify-bt-watchdog.service" \
    "$SCRIPT_DIR/dispotify-bt-watchdog.timer" /etc/systemd/system/
echo "✓ Bluetooth watchdog installed"

# Gentle chime on the speakers when a device connects
sudo mkdir -p /usr/local/share/dispotify
sudo python3 "$SCRIPT_DIR/make_chime.py" /usr/local/share/dispotify/bt-connect.wav
sudo install -m 755 "$SCRIPT_DIR/chime.sh" /usr/local/sbin/dispotify-bt-chime
sudo install -m 644 "$SCRIPT_DIR/dispotify-bt-chime.service" /etc/systemd/system/
echo "✓ Connection chime installed"

echo ""
echo "Step 6: Restarting services..."
sudo rfkill unblock bluetooth || true
sudo systemctl daemon-reload
sudo systemctl enable bluetooth bluealsa bluealsa-aplay
sudo systemctl enable --now dispotify-bt-watchdog.timer
sudo systemctl enable dispotify-bt-chime.service
sudo systemctl restart dispotify-bt-chime.service
sudo systemctl restart bluetooth
sudo systemctl restart bluealsa bluealsa-aplay

# The adapter takes a moment to come back after the restart
for _ in 1 2 3 4 5; do
    bluetoothctl power on > /dev/null 2>&1 && break
    sleep 1
done
# BlueZ's hostname plugin overrides Name from main.conf, the alias wins
bluetoothctl system-alias "$BT_NAME" > /dev/null

if systemctl is-active --quiet bluealsa && systemctl is-active --quiet bluealsa-aplay; then
    echo "✓ bluealsa and bluealsa-aplay running"
else
    echo "✗ A service failed to start, check:"
    echo "  journalctl -u bluealsa -u bluealsa-aplay -n 50"
    exit 1
fi

echo ""
echo "Step 7: Testing speaker output..."
if speaker-test -D projector_out -c 2 -t sine -f 440 -l 1 > /dev/null 2>&1; then
    echo "✓ projector_out works (you should have heard a short tone)"
else
    echo "⚠ Could not play on projector_out - check the card name with 'aplay -l'"
    echo "  If Raspotify is playing on hw:$SPEAKER_CARD directly the device may be busy"
fi

echo ""
echo "=== Bluetooth Receiver Setup Complete ==="
echo ""
echo "Next step: install the web page (services/bluetooth/status/install.sh), then pair"
echo "the source device from it (Ajouter un appareil) and choose it as the target,"
echo "or run ./services/bluetooth/pair.sh and select '$BT_NAME' on the device."
