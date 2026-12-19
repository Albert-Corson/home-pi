#!/bin/bash
# Reset the Bluetooth chip when it stops answering.
# On the Pi Zero 2 W the BCM43436 can freeze during or after A2DP streaming:
# the link stays "connected" on the Pi, the source can no longer reconnect, and
# every HCI command times out. Reloading hci_uart brings the chip back.
#
# Installed to /usr/local/sbin/dispotify-bt-watchdog and run by
# dispotify-bt-watchdog.timer (see services/bluetooth/setup.sh).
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

# Sources only reconnect by themselves at power-on, so call devices back after the
# reset (bluetoothd still answers from its cache while the chip is frozen).
# The target source chosen on the status page (TARGET_FILE, one MAC address) is the
# one to call: other sources that were connected are not, a speaker connected as an
# output (Audio Sink only) is. Without a target: whatever was connected.
TARGET_FILE=/var/lib/btstatus/target
UUID_AUDIO_SOURCE=0000110a-0000-1000-8000-00805f9b34fb
target=$(grep -m1 -xE '([0-9A-F]{2}:){5}[0-9A-F]{2}' "$TARGET_FILE" 2>/dev/null)
was_connected=$(timeout 5 bluetoothctl devices Connected < /dev/null | awk '{print $2}')
is_source() { timeout 5 bluetoothctl info "$1" < /dev/null | grep -q "Audio Source"; }
if [ -n "$target" ]; then
    connected="$target"
    for addr in $was_connected; do
        [ "$addr" = "$target" ] || is_source "$addr" || connected="$connected $addr"
    done
else
    connected="$was_connected"
    if [ -z "$connected" ] && [ "$1" = "--force" ]; then
        # A manual reset usually means the source can't get through: call the
        # trusted audio sources instead of waiting for them
        for addr in $(timeout 5 bluetoothctl devices Trusted < /dev/null | awk '{print $2}'); do
            is_source "$addr" && connected="$connected $addr"
        done
    fi
fi
# Remember who has the source profile now: the cache may be gone after the reload
sources=
for addr in $connected; do
    is_source "$addr" && sources="$sources $addr"
done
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
    # A source that is also a sink (the projector is both) must come in the
    # source role only: connect its A2DP source profile, not all its profiles
    profile=
    case " $sources " in *" $addr "*) profile=$UUID_AUDIO_SOURCE ;; esac
    ok=
    for _ in 1 2 3; do
        if timeout 20 bluetoothctl connect "$addr" $profile < /dev/null > /dev/null 2>&1; then
            logger -t dispotify-bt-watchdog "reconnected $addr"
            ok=1
            break
        fi
        sleep 5
    done
    [ -n "$ok" ] || logger -t dispotify-bt-watchdog "could not reconnect $addr"
done
