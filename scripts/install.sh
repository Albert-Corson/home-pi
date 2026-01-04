#!/bin/bash
# Dispotify Installation Script
# For Raspberry Pi (tested on Pi Zero 2 W)

set -e

echo "=== Dispotify Installation ==="
echo ""

# Check if running on Raspberry Pi
if [ -f /proc/device-tree/model ]; then
    PI_MODEL=$(cat /proc/device-tree/model)
    echo "Detected: $PI_MODEL"
else
    echo "Warning: Not running on Raspberry Pi?"
    read -p "Continue anyway? (y/N) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

# Check if running as root
if [ "$EUID" -eq 0 ]; then
    echo "Please run as regular user (not root)"
    echo "The script will prompt for sudo when needed"
    exit 1
fi

# Confirm installation directory
INSTALL_DIR="$HOME/dispotify"
if [ "$PWD" != "$INSTALL_DIR" ]; then
    echo "Warning: Expected to be in $INSTALL_DIR but currently in $PWD"
    read -p "Continue anyway? (y/N) " -n 1 -r
    echo
    if [[ ! $REPLY =~ ^[Yy]$ ]]; then
        exit 1
    fi
fi

echo ""
echo "Step 1: Installing system dependencies..."
sudo apt-get update
sudo apt-get install -y \
    python3-dev \
    python3-pip \
    python3-venv \
    libasound2-dev \
    libopus0 \
    libopus-dev \
    libffi-dev \
    libsodium-dev \
    git

echo ""
echo "Step 2: Setting up ALSA loopback module..."
sudo modprobe snd-aloop

# Add to /etc/modules for persistence
if ! grep -q "^snd-aloop" /etc/modules 2>/dev/null; then
    echo "snd-aloop" | sudo tee -a /etc/modules > /dev/null
    echo "✓ snd-aloop will load on boot"
fi

# Verify module loaded
if lsmod | grep -q snd_aloop; then
    echo "✓ ALSA loopback module loaded"
else
    echo "✗ Failed to load ALSA loopback module"
    exit 1
fi

echo ""
echo "Step 3: Creating Python virtual environment..."
python3 -m venv venv
source venv/bin/activate

echo ""
echo "Step 4: Upgrading pip and setuptools..."
pip install --upgrade pip wheel setuptools

echo ""
echo "Step 5: Installing Python dependencies..."
pip install -r requirements.txt

echo ""
echo "Step 6: Creating environment file..."
if [ ! -f .env ]; then
    cp .env.example .env
    echo "✓ Created .env file"
    echo "⚠ IMPORTANT: Edit .env and add your Discord bot token!"
else
    echo "✓ .env file already exists"
fi

echo ""
echo "Step 7: Creating logs directory..."
mkdir -p logs

echo ""
echo "Step 8: Making scripts executable..."
chmod +x scripts/*.sh
chmod +x bot.py

echo ""
echo "=== Installation Complete ==="
echo ""
echo "Next steps:"
echo ""
echo "1. Create Discord Bot Application:"
echo "   Follow the guide in: scripts/setup_discord_bot.md"
echo ""
echo "2. Edit .env file and add your Discord token:"
echo "   nano .env"
echo ""
echo "3. Configure ALSA audio routing:"
echo "   a. Find your audio device:"
echo "      aplay -l"
echo "   b. Edit config/asound.conf and set hw:X,Y for your device"
echo "   c. Copy to system:"
echo "      sudo cp config/asound.conf /etc/asound.conf"
echo ""
echo "4. Configure Raspotify:"
echo "   sudo nano /etc/raspotify/conf"
echo "   Set: LIBRESPOT_DEVICE=\"multi_output\""
echo "   Set: LIBRESPOT_BACKEND=\"alsa\""
echo "   Then: sudo systemctl restart raspotify"
echo ""
echo "5. Test ALSA loopback (optional but recommended):"
echo "   source venv/bin/activate"
echo "   python tests/test_loopback.py"
echo "   (Play Spotify music while running this test)"
echo ""
echo "6. Test bot manually:"
echo "   source venv/bin/activate"
echo "   python bot.py"
echo "   (Check if bot appears online in Discord)"
echo ""
echo "7. Install as systemd service:"
echo "   sudo cp config/dispotify.service /etc/systemd/system/"
echo "   sudo systemctl daemon-reload"
echo "   sudo systemctl enable dispotify"
echo "   sudo systemctl start dispotify"
echo ""
echo "8. Check status:"
echo "   sudo systemctl status dispotify"
echo "   journalctl -u dispotify -f"
echo ""
echo "For detailed instructions, see README.md"
