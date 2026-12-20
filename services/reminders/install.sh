#!/bin/bash
# Install the reminders service (the Notebook: household lists, recipes, Web Push notifications) on the Raspberry Pi.
# Run on the Pi from this directory, after services/home/install.sh (HTTPS, which Web Push needs): ./install.sh
# Listens on 127.0.0.1:8087, published as https://home.local/reminders/ by nginx (services/home), which
# also serves its service worker at /sw.js.

set -e
cd "$(dirname "$0")"

if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    exit 1
fi

# Debian's package (VAPID signing, message encryption): not pinned to a Debian revision, like nginx
dpkg -s python3-cryptography > /dev/null 2>&1 || { sudo apt-get update -q && sudo apt-get install -y python3-cryptography; }

if ! id reminders > /dev/null 2>&1; then
    sudo useradd --system --no-create-home --shell /usr/sbin/nologin reminders
fi

sudo install -d /opt/reminders/static
sudo install -m 644 reminders.py webpush.py /opt/reminders/
sudo install -m 644 static/index.html static/sw.js /opt/reminders/static/

sudo install -m 644 reminders.service /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable reminders
sudo systemctl restart reminders

# Python + cryptography take a few seconds to start on the Zero
for _ in 1 2 3 4 5 6 7 8 9 10; do
    curl -fsS -o /dev/null http://127.0.0.1:8087/api/state 2> /dev/null && break
    sleep 1
done
if systemctl is-active --quiet reminders && curl -fsS -o /dev/null http://127.0.0.1:8087/api/state; then
    echo "✓ reminders running: https://home.local/reminders/ (port 8087)"
else
    echo "✗ reminders failed to start: journalctl -u reminders -n 50"
    exit 1
fi
