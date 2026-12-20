#!/bin/bash
# Install Spotify Soloist, the Pi's Spotify Connect receiver (device "Raspotify"), on the Raspberry Pi.
# Run on the Pi from this directory: ./install.sh
# Soloist builds expire 90 days after their build date and Spotify forbids redistributing them: the binary is
# downloaded from Spotify (update.sh, also run weekly by soloist-update.timer), never kept in this repo.
# The API key is set once by the user: see README.md.

set -e
cd "$(dirname "$0")"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

# PulseAudio: Soloist only plays through PipeWire or PulseAudio. Only the server is used, as its own
# instance (soloist-pulse.service); the per-login user units are masked so nothing else starts one.
# (dpkg -s alone isn't enough: a package removed earlier, state "rc", still answers it)
if [ "$(dpkg-query -W -f='${Status}' pulseaudio 2>/dev/null)" != "install ok installed" ]; then
    sudo apt-get update -q && sudo apt-get install -y --no-install-recommends pulseaudio
fi
sudo systemctl --global mask pulseaudio.service pulseaudio.socket > /dev/null 2>&1 || true

id soloist > /dev/null 2>&1 || sudo useradd --system --home-dir /var/lib/soloist --no-create-home \
    --shell /usr/sbin/nologin --groups audio soloist

sudo install -m 755 update.sh /usr/local/sbin/soloist-update
sudo /usr/local/sbin/soloist-update
echo "✓ $(/usr/local/bin/soloist --version)"

# Raspotify (librespot) was the receiver until 2026-12-20: off, so there's only one "Raspotify" device
if systemctl list-unit-files raspotify.service > /dev/null 2>&1; then
    sudo systemctl disable --now raspotify > /dev/null 2>&1 || true
fi

sudo install -d /opt/soloist
sudo install -m 644 pulse.pa /opt/soloist/
sudo install -m 755 history.py /opt/soloist/  # recent playlists for the page (soloist-history.service)
sudo install -d /opt/soloist/www
sudo install -m 644 www/index.html /opt/soloist/www/  # https://home.local/spotify/ (served by services/home's nginx)
sudo install -m 644 soloist-pulse.service soloist.service soloist-history.service soloist-update.service soloist-update.timer \
    /etc/systemd/system/
sudo install -d -o soloist -g soloist -m 700 /var/lib/soloist
sudo systemctl daemon-reload
sudo systemctl enable soloist-pulse soloist soloist-history soloist-update.timer > /dev/null 2>&1
sudo systemctl start soloist-update.timer
sudo systemctl restart soloist-history  # retries every 10 s until Soloist answers

if sudo test -d /var/lib/soloist/credentials; then  # API key saved (README.md)
    sudo systemctl restart soloist-pulse soloist
    sleep 3
    systemctl is-active --quiet soloist && echo "✓ Soloist running: pick \"Raspotify\" in Spotify" \
        || { echo "✗ soloist failed: journalctl -u soloist -n 50"; exit 1; }
else
    sudo systemctl restart soloist-pulse
    echo "• No API key yet: see README.md (soloist setup-api-key), then: sudo systemctl start soloist"
fi
