"""Spotify OAuth authentication and token management"""

import logging
import spotipy
from spotipy.oauth2 import SpotifyOAuth
from spotipy.cache_handler import CacheFileHandler
from ..config import Config

logger = logging.getLogger("dispotify")


class SpotifyAuthManager:
    """
    Manages Spotify OAuth authentication with token caching.

    Uses SpotifyOAuth for Authorization Code Flow with PKCE.
    Tokens are cached to disk to avoid re-authentication.

    Required scopes:
    - user-read-playback-state: Read current playback state
    - user-modify-playback-state: Control playback
    - user-read-currently-playing: Read currently playing track
    """

    # Required Spotify API scopes for playback control
    SPOTIFY_SCOPES = [
        "user-read-playback-state",
        "user-modify-playback-state",
        "user-read-currently-playing",
    ]

    def __init__(self):
        """
        Initialize Spotify auth manager with cached tokens.

        Raises:
            ValueError: If Spotify credentials not configured
        """
        if not Config.SPOTIFY_CLIENT_ID or not Config.SPOTIFY_CLIENT_SECRET:
            raise ValueError(
                "Spotify credentials not configured. "
                "Please set SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET "
                "in your .env file."
            )

        self._client = None
        self._auth_manager = None
        logger.info("Spotify auth manager initialized")

    def _get_auth_manager(self) -> SpotifyOAuth:
        """
        Get or create SpotifyOAuth manager.

        Returns:
            SpotifyOAuth: Configured OAuth manager
        """
        if self._auth_manager is None:
            cache_handler = CacheFileHandler(cache_path=Config.SPOTIFY_CACHE_PATH)

            self._auth_manager = SpotifyOAuth(
                client_id=Config.SPOTIFY_CLIENT_ID,
                client_secret=Config.SPOTIFY_CLIENT_SECRET,
                redirect_uri=Config.SPOTIFY_REDIRECT_URI,
                scope=" ".join(self.SPOTIFY_SCOPES),
                cache_handler=cache_handler,
                open_browser=True,  # Auto-open browser for auth
            )

            logger.debug(f"OAuth manager created with redirect URI: {Config.SPOTIFY_REDIRECT_URI}")

        return self._auth_manager

    def get_spotify_client(self) -> spotipy.Spotify:
        """
        Get authenticated Spotify client.

        Creates client on first call and caches for subsequent calls.
        Spotipy handles automatic token refresh.

        Returns:
            spotipy.Spotify: Authenticated client instance

        Raises:
            Exception: If credentials invalid or auth fails
        """
        if self._client is None:
            try:
                auth_manager = self._get_auth_manager()
                self._client = spotipy.Spotify(auth_manager=auth_manager)

                # Test the connection
                self._client.current_user()
                logger.info("Spotify client authenticated successfully")

            except Exception as e:
                logger.error(f"Failed to authenticate with Spotify: {e}")
                raise Exception(
                    f"Spotify authentication failed: {e}. "
                    "Please run scripts/spotify_setup.py to authenticate."
                ) from e

        return self._client

    def clear_cache(self):
        """
        Clear cached tokens (for re-authentication).

        Use this if you need to re-authenticate with different credentials
        or if tokens become invalid.
        """
        import os

        if os.path.exists(Config.SPOTIFY_CACHE_PATH):
            os.remove(Config.SPOTIFY_CACHE_PATH)
            logger.info(f"Cleared token cache: {Config.SPOTIFY_CACHE_PATH}")

        # Reset client to force re-authentication
        self._client = None
        self._auth_manager = None
