#!/bin/bash
# Make the Pi discoverable for a limited time so a Bluetooth source
# (e.g. a TV) can pair. The web page (status/) does the same with a button
# and lets you pick the new device as the target source. Pairing is accepted without a PIN,
# and paired devices are trusted so they can reconnect automatically.
#
# Usage: ./services/bluetooth/pair.sh [seconds]   (default: 120)

set -e

DURATION="${1:-120}"

paired_devices() {
    # bluez >= 5.65 uses "devices Paired", older versions "paired-devices"
    bluetoothctl devices Paired 2>/dev/null | grep '^Device' \
        || bluetoothctl paired-devices 2>/dev/null | grep '^Device' \
        || true
}

cleanup() {
    bluetoothctl discoverable off > /dev/null 2>&1 || true
    bluetoothctl pairable off > /dev/null 2>&1 || true
    # bt-agent ignores SIGTERM
    [ -n "$AGENT_PID" ] && kill -9 "$AGENT_PID" 2>/dev/null || true
    echo ""
    echo "Pairing window closed."
}
trap cleanup EXIT
trap 'exit 1' INT TERM HUP  # Run cleanup (stop agent) when interrupted too

bluetoothctl power on > /dev/null
bluetoothctl pairable on > /dev/null
bluetoothctl discoverable-timeout "$DURATION" > /dev/null
bluetoothctl discoverable on > /dev/null

# Headless agent: accepts pairing requests without a PIN
bt-agent --capability=NoInputNoOutput > /dev/null 2>&1 &
AGENT_PID=$!

NAME=$(bluetoothctl show | sed -n 's/^\s*Alias: //p')
echo "Discoverable as '$NAME' for ${DURATION}s."
echo "Select it in the source device's Bluetooth audio menu now..."

KNOWN="$(paired_devices)"
END=$((SECONDS + DURATION))
while [ $SECONDS -lt $END ]; do
    while read -r _ MAC DEVICE_NAME; do
        [ -z "$MAC" ] && continue
        if ! grep -q "$MAC" <<< "$KNOWN"; then
            bluetoothctl trust "$MAC" > /dev/null
            echo "✓ Paired and trusted: $DEVICE_NAME ($MAC)"
            KNOWN="$KNOWN"$'\n'"$MAC"
        fi
    done <<< "$(paired_devices)"
    sleep 2
done
