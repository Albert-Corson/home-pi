#!/usr/bin/env python3
"""
One-time Spotify authentication setup script.

Run this once on the Pi to generate cached tokens.
"""

import os
import sys
from pathlib import Path

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from src.spotify.auth import SpotifyAuthManager
from src.spotify.client import SpotifyClient
from src.config import Config


def main():
    print("=" * 60)
    print("Dispotify Spotify Authentication Setup")
    print("=" * 60)
    print()

    # Check credentials configured
    if not Config.SPOTIFY_CLIENT_ID or not Config.SPOTIFY_CLIENT_SECRET:
        print("ERROR: Spotify credentials not configured!")
        print()
        print("Please add to your .env file:")
        print("  SPOTIFY_CLIENT_ID=your_client_id")
        print("  SPOTIFY_CLIENT_SECRET=your_client_secret")
        print()
        print("Get credentials from: https://developer.spotify.com/dashboard")
        sys.exit(1)

    print("Credentials found in .env")
    print(f"Client ID: {Config.SPOTIFY_CLIENT_ID[:10]}...")
    print(f"Redirect URI: {Config.SPOTIFY_REDIRECT_URI}")
    print(f"Device Name: {Config.SPOTIFY_DEVICE_NAME}")
    print()

    try:
        print("Starting authentication...")
        print("A browser window will open for Spotify login.")
        print("After logging in, you'll be redirected to localhost.")
        print("Copy the full URL from your browser and paste it here.")
        print()

        auth_manager = SpotifyAuthManager()
        client_obj = auth_manager.get_spotify_client()

        print("✓ Authentication successful!")
        print()

        # Test device discovery
        print("Testing device discovery...")
        spotify_client = SpotifyClient(Config.SPOTIFY_DEVICE_NAME)

        device_id = spotify_client.find_device()

        if device_id:
            print(f"✓ Found device: {Config.SPOTIFY_DEVICE_NAME}")
        else:
            print(f"⚠ Device '{Config.SPOTIFY_DEVICE_NAME}' not found.")
            print()
            print("To make your device discoverable:")
            print("1. Make sure Raspotify is running:")
            print("   sudo systemctl status raspotify")
            print("2. Play something on Raspotify from the Spotify app")
            print("3. The device will then appear in the API")

        print()

        # Show all available devices
        print("Available Spotify devices:")
        devices = client_obj.devices()

        if devices.get("devices"):
            for device in devices["devices"]:
                active = "🟢" if device.get("is_active") else "⚪"
                print(f"  {active} {device['name']} ({device['type']})")
        else:
            print("  No devices found. Play something on Spotify to see devices.")

        print()

        # Set token cache permissions
        cache_path = Config.SPOTIFY_CACHE_PATH
        if os.path.exists(cache_path):
            os.chmod(cache_path, 0o600)  # Owner read/write only
            print(f"✓ Token cache permissions set: {cache_path}")

        print()
        print("=" * 60)
        print("Setup complete! You can now use Spotify commands in Discord.")
        print("=" * 60)

    except KeyboardInterrupt:
        print()
        print("Setup cancelled.")
        sys.exit(1)

    except Exception as e:
        print(f"✗ Authentication failed: {e}")
        print()
        print("Troubleshooting:")
        print("1. Verify your credentials in .env")
        print("2. Check the redirect URI matches your Spotify app settings")
        print("3. Make sure port 8888 is not in use")
        sys.exit(1)


if __name__ == "__main__":
    main()
