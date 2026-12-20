#!/bin/bash
# Shared audio setup of the Pi: ALSA loopback, /etc/asound.conf and Raspotify.
# Run on the Pi as the regular user, before the services (see docs/pi-rebuild.md):
#   ./system/install.sh
#
# Needs the USB DAC (ALSA card "Audio") plugged in. Safe to rerun.

set -e
cd "$(dirname "$0")"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

# ALSA loopback: Raspotify -> Discord bot
sudo modprobe snd-aloop
grep -q '^snd-aloop' /etc/modules || echo snd-aloop | sudo tee -a /etc/modules > /dev/null
echo "✓ snd-aloop loaded and in /etc/modules"

# Audio routing: multi_output = USB speakers (projector_dmix) + loopback_dmix.
# projector_dmix itself is defined by services/bluetooth/setup.sh.
sudo install -m 644 asound.conf /etc/asound.conf
echo "✓ /etc/asound.conf installed"

# Raspotify (Spotify Connect receiver "Raspotify")
if ! dpkg -s raspotify > /dev/null 2>&1; then
    curl -sL https://dtcooper.github.io/raspotify/install.sh | sh
fi
sudo install -m 755 raspotify-event.py /usr/local/lib/raspotify-event
sudo install -m 644 raspotify.conf /etc/raspotify/conf
sudo systemctl enable raspotify
sudo systemctl restart raspotify
echo "✓ Raspotify configured (device multi_output, 320 kbps, now-playing hook)"
