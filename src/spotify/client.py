"""Spotify API client wrapper with device management and caching"""

import logging
from typing import Optional, Dict
import time
from .auth import SpotifyAuthManager

logger = logging.getLogger("dispotify")


class SpotifyClient:
    """
    Wrapper for Spotify API with device caching and error handling.

    Optimized for Pi Zero 2 W with minimal API calls and memory usage.
    """

    def __init__(self, device_name: str):
        """
        Initialize Spotify client wrapper.

        Args:
            device_name: Target device name (e.g., "raspotify")
        """
        self.device_name = device_name
        self.auth_manager = SpotifyAuthManager()
        self.client = self.auth_manager.get_spotify_client()

        # Device caching (5 minute TTL)
        self._device_cache = {
            "device_id": None,
            "expires_at": 0,
        }

        # Rate limiting
        self._last_api_call = 0
        self._min_interval = 0.5  # 500ms between API calls

        logger.info(f"Spotify client initialized for device: {device_name}")

    def _check_rate_limit(self):
        """Enforce minimum interval between API calls"""
        now = time.time()
        elapsed = now - self._last_api_call

        if elapsed < self._min_interval:
            sleep_time = self._min_interval - elapsed
            time.sleep(sleep_time)

        self._last_api_call = time.time()

    def find_device(self) -> Optional[str]:
        """
        Find Raspotify device by name.

        Uses cached device ID if valid (5 min TTL).
        Falls back to device list API call if cache miss.

        Returns:
            str: Device ID if found, None otherwise
        """
        # Check cache first
        now = time.time()
        if self._device_cache["device_id"] and now < self._device_cache["expires_at"]:
            logger.debug(f"Using cached device ID: {self._device_cache['device_id']}")
            return self._device_cache["device_id"]

        # Cache miss - fetch from API
        try:
            self._check_rate_limit()
            devices = self.client.devices()

            for device in devices.get("devices", []):
                if device["name"].lower() == self.device_name.lower():
                    device_id = device["id"]

                    # Cache device ID for 5 minutes
                    self._device_cache["device_id"] = device_id
                    self._device_cache["expires_at"] = now + 300  # 5 minutes

                    logger.info(f"Found device: {device['name']} (ID: {device_id})")
                    return device_id

            logger.warning(f"Device '{self.device_name}' not found in {len(devices.get('devices', []))} available devices")
            return None

        except Exception as e:
            logger.error(f"Error finding device: {e}")
            return None

    def get_current_playback(self) -> Optional[Dict]:
        """
        Get current playback state with error handling.

        Returns:
            Dict: Playback state or None if no active playback
        """
        try:
            self._check_rate_limit()
            playback = self.client.current_playback()
            return playback

        except Exception as e:
            logger.error(f"Error getting playback state: {e}")
            return None

    def start_playback(self, uri: str, device_id: Optional[str] = None):
        """
        Start playback of track/album/playlist.

        Args:
            uri: Spotify URI (spotify:track:xxx, spotify:album:xxx, etc.)
            device_id: Target device ID (uses find_device() if None)

        Raises:
            Exception: If playback fails
        """
        if device_id is None:
            device_id = self.find_device()
            if not device_id:
                raise Exception(f"Device '{self.device_name}' not found")

        try:
            self._check_rate_limit()

            # Determine context type
            if uri.startswith("spotify:track:"):
                # Play single track
                self.client.start_playback(device_id=device_id, uris=[uri])
            else:
                # Play album or playlist context
                self.client.start_playback(device_id=device_id, context_uri=uri)

            logger.info(f"Started playback: {uri}")

        except Exception as e:
            logger.error(f"Failed to start playback: {e}")
            raise

    def pause_playback(self, device_id: Optional[str] = None):
        """
        Pause playback.

        Args:
            device_id: Target device ID (uses find_device() if None)
        """
        if device_id is None:
            device_id = self.find_device()
            if not device_id:
                raise Exception(f"Device '{self.device_name}' not found")

        try:
            self._check_rate_limit()
            self.client.pause_playback(device_id=device_id)
            logger.info("Playback paused")

        except Exception as e:
            logger.error(f"Failed to pause playback: {e}")
            raise

    def resume_playback(self, device_id: Optional[str] = None):
        """
        Resume playback.

        Args:
            device_id: Target device ID (uses find_device() if None)
        """
        if device_id is None:
            device_id = self.find_device()
            if not device_id:
                raise Exception(f"Device '{self.device_name}' not found")

        try:
            self._check_rate_limit()
            self.client.start_playback(device_id=device_id)
            logger.info("Playback resumed")

        except Exception as e:
            logger.error(f"Failed to resume playback: {e}")
            raise

    def next_track(self, device_id: Optional[str] = None):
        """
        Skip to next track.

        Args:
            device_id: Target device ID (uses find_device() if None)
        """
        if device_id is None:
            device_id = self.find_device()
            if not device_id:
                raise Exception(f"Device '{self.device_name}' not found")

        try:
            self._check_rate_limit()
            self.client.next_track(device_id=device_id)
            logger.info("Skipped to next track")

        except Exception as e:
            logger.error(f"Failed to skip track: {e}")
            raise

    def previous_track(self, device_id: Optional[str] = None):
        """
        Go to previous track.

        Args:
            device_id: Target device ID (uses find_device() if None)
        """
        if device_id is None:
            device_id = self.find_device()
            if not device_id:
                raise Exception(f"Device '{self.device_name}' not found")

        try:
            self._check_rate_limit()
            self.client.previous_track(device_id=device_id)
            logger.info("Went to previous track")

        except Exception as e:
            logger.error(f"Failed to go to previous track: {e}")
            raise

    def add_to_queue(self, uri: str, device_id: Optional[str] = None):
        """
        Add track to queue.

        Args:
            uri: Spotify track URI (spotify:track:xxx)
            device_id: Target device ID (uses find_device() if None)

        Raises:
            Exception: If URI is not a track or queue fails
        """
        if not uri.startswith("spotify:track:"):
            raise Exception("Queue only accepts track URIs")

        if device_id is None:
            device_id = self.find_device()
            if not device_id:
                raise Exception(f"Device '{self.device_name}' not found")

        try:
            self._check_rate_limit()
            self.client.add_to_queue(uri=uri, device_id=device_id)
            logger.info(f"Added to queue: {uri}")

        except Exception as e:
            logger.error(f"Failed to add to queue: {e}")
            raise

    def set_volume(self, volume: int, device_id: Optional[str] = None):
        """
        Set volume (0-100).

        Args:
            volume: Volume level (0-100)
            device_id: Target device ID (uses find_device() if None)

        Raises:
            ValueError: If volume out of range
        """
        if not 0 <= volume <= 100:
            raise ValueError("Volume must be between 0 and 100")

        if device_id is None:
            device_id = self.find_device()
            if not device_id:
                raise Exception(f"Device '{self.device_name}' not found")

        try:
            self._check_rate_limit()
            self.client.volume(volume_percent=volume, device_id=device_id)
            logger.info(f"Volume set to {volume}%")

        except Exception as e:
            logger.error(f"Failed to set volume: {e}")
            raise

    def set_shuffle(self, state: bool, device_id: Optional[str] = None):
        """
        Toggle shuffle mode.

        Args:
            state: True to enable shuffle, False to disable
            device_id: Target device ID (uses find_device() if None)
        """
        if device_id is None:
            device_id = self.find_device()
            if not device_id:
                raise Exception(f"Device '{self.device_name}' not found")

        try:
            self._check_rate_limit()
            self.client.shuffle(state=state, device_id=device_id)
            logger.info(f"Shuffle set to {state}")

        except Exception as e:
            logger.error(f"Failed to set shuffle: {e}")
            raise

    def set_repeat(self, state: str, device_id: Optional[str] = None):
        """
        Set repeat mode.

        Args:
            state: Repeat mode ('track', 'context', 'off')
            device_id: Target device ID (uses find_device() if None)

        Raises:
            ValueError: If state is invalid
        """
        if state not in ["track", "context", "off"]:
            raise ValueError("Repeat state must be 'track', 'context', or 'off'")

        if device_id is None:
            device_id = self.find_device()
            if not device_id:
                raise Exception(f"Device '{self.device_name}' not found")

        try:
            self._check_rate_limit()
            self.client.repeat(state=state, device_id=device_id)
            logger.info(f"Repeat mode set to {state}")

        except Exception as e:
            logger.error(f"Failed to set repeat mode: {e}")
            raise
