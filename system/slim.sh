#!/bin/bash
# Turn off the base system's services this Pi doesn't need, to save RAM, CPU and boot time.
# Run on the Pi as the regular user (see docs/pi-rebuild.md): ./system/slim.sh. Safe to rerun.
# Revert: sudo systemctl unmask/enable --now the unit; for cloud-init, sudo rm /etc/cloud/cloud-init.disabled.

set -e

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

# ModemManager: no modem. udisks2: no desktop automount. rpi-eeprom-update: the Zero 2 W has no EEPROM.
# serial-getty@ttyS0: login console on the GPIO serial pins, unused. man-db.timer: rebuilds the man index daily.
for unit in ModemManager.service udisks2.service rpi-eeprom-update.service serial-getty@ttyS0.service man-db.timer; do
    sudo systemctl disable --now "$unit" > /dev/null 2>&1 || true
    sudo systemctl mask "$unit" > /dev/null
    echo "✓ $unit off"
done

# cloud-init only configures the first boot (Raspberry Pi Imager's settings); it reruns at every boot otherwise
sudo touch /etc/cloud/cloud-init.disabled
echo "✓ cloud-init off (/etc/cloud/cloud-init.disabled)"
