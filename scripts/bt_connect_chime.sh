#!/bin/bash
# Play a short chime on the speakers whenever a Bluetooth device connects.
# Listens for BlueZ "Connected: true" property changes on the system bus.
#
# Installed to /usr/local/sbin/dispotify-bt-chime and run by
# dispotify-bt-chime.service (see scripts/setup_bluetooth_receiver.sh).

CHIME="${CHIME:-/usr/local/share/dispotify/bt-connect.wav}"
PCM="${PCM:-projector_out}"
MIN_INTERVAL=10  # Seconds; a flapping link should not chime repeatedly

last=0
connected_key=0

dbus-monitor --system \
    "type='signal',interface='org.freedesktop.DBus.Properties',member='PropertiesChanged',arg0='org.bluez.Device1'" |
while read -r line; do
    case "$line" in
        'string "Connected"') connected_key=1 ;;
        *'boolean true'*)
            if [ "$connected_key" = 1 ]; then
                now=$(date +%s)
                if [ $((now - last)) -ge "$MIN_INTERVAL" ]; then
                    last=$now
                    aplay -q -D "$PCM" "$CHIME" &
                fi
            fi
            connected_key=0
            ;;
        *) connected_key=0 ;;
    esac
done
