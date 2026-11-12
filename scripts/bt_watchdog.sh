#!/bin/bash
# Reset the Bluetooth chip when it stops answering.
# On the Pi Zero 2 W the BCM43436 can freeze during or after A2DP streaming:
# the link stays "connected" on the Pi, the source can no longer reconnect, and
# every HCI command times out. Reloading hci_uart brings the chip back.
#
# Installed to /usr/local/sbin/dispotify-bt-watchdog and run by
# dispotify-bt-watchdog.timer (see scripts/setup_bluetooth_receiver.sh).
# With --force (the status page's reset button), resets even a responsive chip.

PATH="$PATH:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"

if [ "$1" = "--force" ]; then
    logger -t dispotify-bt-watchdog "manual reset requested, reloading hci_uart"
else
    # Read Local Name is a harmless HCI command that a frozen chip never answers
    if timeout 10 hciconfig hci0 name > /dev/null 2>&1; then
        exit 0
    fi

    # No adapter at all (e.g. still booting): nothing to recover yet
    [ -e /sys/class/bluetooth/hci0 ] || exit 0

    logger -t dispotify-bt-watchdog "hci0 not responding, reloading hci_uart"
fi

# Sources only reconnect by themselves at power-on, so remember who was connected
# (bluetoothd still answers from its cache while the chip is frozen)
connected=$(timeout 5 bluetoothctl devices Connected | awk '{print $2}')
if [ -z "$connected" ] && [ "$1" = "--force" ]; then
    # A manual reset usually means the source can't get through: call the
    # trusted audio sources (e.g. the projector) instead of waiting for them
    for addr in $(timeout 5 bluetoothctl devices Trusted | awk '{print $2}'); do
        timeout 5 bluetoothctl info "$addr" | grep -q "Audio Source" && connected="$connected $addr"
    done
fi
systemctl stop bluealsa-aplay bluealsa bluetooth
modprobe -r hci_uart
sleep 2
modprobe hci_uart
sleep 4
systemctl start bluetooth
systemctl start bluealsa bluealsa-aplay

# The adapter takes a moment to come back
for _ in 1 2 3 4 5; do
    bluetoothctl power on > /dev/null 2>&1 && break
    sleep 1
done
logger -t dispotify-bt-watchdog "hci0 reset done"

for addr in $connected; do
    ok=
    for _ in 1 2 3; do
        if timeout 20 bluetoothctl connect "$addr" > /dev/null 2>&1; then
            logger -t dispotify-bt-watchdog "reconnected $addr"
            ok=1
            break
        fi
        sleep 5
    done
    [ -n "$ok" ] || logger -t dispotify-bt-watchdog "could not reconnect $addr"
done
