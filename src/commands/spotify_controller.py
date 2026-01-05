"""Discord Spotify control commands for Raspotify"""

import logging
import discord
from discord.ext import commands
import re
from typing import Optional
from ..spotify import SpotifyClient
from ..config import Config

logger = logging.getLogger("dispotify")


class SpotifyCommands(commands.Cog):
    """
    Discord commands for controlling Raspotify via Spotify API.

    Provides playback control, queue management, and status display.
    Optimized for Raspberry Pi Zero 2 W with minimal resource usage.
    """

    def __init__(self, bot):
        """
        Initialize Spotify commands cog.

        Args:
            bot: Discord bot instance
        """
        self.bot = bot
        self.spotify_client = None  # Lazy initialization
        logger.info("Spotify commands cog initialized")

    def _get_spotify_client(self) -> SpotifyClient:
        """
        Lazy-load Spotify client to avoid initialization errors.

        Returns:
            SpotifyClient: Authenticated Spotify client

        Raises:
            Exception: If Spotify not configured
        """
        if self.spotify_client is None:
            if not Config.SPOTIFY_CLIENT_ID or not Config.SPOTIFY_CLIENT_SECRET:
                raise Exception(
                    "Spotify not configured. Please add SPOTIFY_CLIENT_ID and "
                    "SPOTIFY_CLIENT_SECRET to your .env file and run scripts/spotify_setup.py"
                )

            self.spotify_client = SpotifyClient(Config.SPOTIFY_DEVICE_NAME)
            logger.info("Spotify client created")

        return self.spotify_client

    def _parse_spotify_uri(self, url: str) -> Optional[str]:
        """
        Parse Spotify URL/URI to extract URI.

        Supports:
        - spotify:track:xxxxx
        - https://open.spotify.com/track/xxxxx
        - https://open.spotify.com/track/xxxxx?si=xxxxx
        - https://open.spotify.com/album/xxxxx
        - https://open.spotify.com/playlist/xxxxx

        Args:
            url: Spotify URL or URI

        Returns:
            str: Spotify URI (spotify:type:id) or None if invalid
        """
        # Already a URI
        if url.startswith("spotify:"):
            return url

        # Match open.spotify.com URLs
        pattern = r"https?://open\.spotify\.com/(track|album|playlist)/([a-zA-Z0-9]+)"
        match = re.search(pattern, url)

        if match:
            item_type, item_id = match.groups()
            return f"spotify:{item_type}:{item_id}"

        return None

    @commands.command(name="play")
    async def play(self, ctx, *, link: str):
        """
        Start playback on Raspotify device.

        Usage: !play <spotify_link>

        Supports tracks, albums, and playlists.
        """
        logger.info(f"Play command from {ctx.author.name}: {link}")

        try:
            # Parse Spotify URI
            uri = self._parse_spotify_uri(link)
            if not uri:
                await ctx.send(
                    "❌ Invalid Spotify link! Please provide a valid track, album, or playlist URL.\n"
                    "Examples:\n"
                    "• https://open.spotify.com/track/...\n"
                    "• https://open.spotify.com/album/...\n"
                    "• https://open.spotify.com/playlist/..."
                )
                logger.warning(f"Invalid Spotify link: {link}")
                return

            # Get Spotify client
            client = self._get_spotify_client()

            # Find device
            device_id = client.find_device()
            if not device_id:
                await ctx.send(
                    f"❌ Raspotify device '{Config.SPOTIFY_DEVICE_NAME}' not found!\n"
                    "Make sure:\n"
                    "• Raspotify is running (`sudo systemctl status raspotify`)\n"
                    "• You've played something on it from the Spotify app recently"
                )
                logger.error(f"Device {Config.SPOTIFY_DEVICE_NAME} not found")
                return

            # Start playback
            client.start_playback(uri, device_id)

            # Get friendly type name
            uri_type = uri.split(":")[1]
            await ctx.send(f"✅ Started playback of {uri_type} on Raspotify!")
            logger.info(f"Playback started: {uri}")

        except Exception as e:
            error_msg = f"Failed to start playback: {e}"
            logger.error(error_msg, exc_info=True)
            await ctx.send(f"❌ Error: {e}")

    @commands.command(name="pause")
    async def pause(self, ctx):
        """
        Pause playback.

        Usage: !pause
        """
        logger.info(f"Pause command from {ctx.author.name}")

        try:
            client = self._get_spotify_client()
            device_id = client.find_device()

            if not device_id:
                await ctx.send(f"❌ Raspotify device not found!")
                return

            client.pause_playback(device_id)
            await ctx.send("⏸️ Playback paused")
            logger.info("Playback paused")

        except Exception as e:
            logger.error(f"Pause error: {e}", exc_info=True)
            await ctx.send(f"❌ Error: {e}")

    @commands.command(name="resume")
    async def resume(self, ctx):
        """
        Resume playback.

        Usage: !resume
        """
        logger.info(f"Resume command from {ctx.author.name}")

        try:
            client = self._get_spotify_client()
            device_id = client.find_device()

            if not device_id:
                await ctx.send(f"❌ Raspotify device not found!")
                return

            client.resume_playback(device_id)
            await ctx.send("▶️ Playback resumed")
            logger.info("Playback resumed")

        except Exception as e:
            logger.error(f"Resume error: {e}", exc_info=True)
            await ctx.send(f"❌ Error: {e}")

    @commands.command(name="skip", aliases=["next"])
    async def skip(self, ctx):
        """
        Skip to next track.

        Usage: !skip or !next
        """
        logger.info(f"Skip command from {ctx.author.name}")

        try:
            client = self._get_spotify_client()
            device_id = client.find_device()

            if not device_id:
                await ctx.send(f"❌ Raspotify device not found!")
                return

            client.next_track(device_id)
            await ctx.send("⏭️ Skipped to next track")
            logger.info("Skipped to next track")

        except Exception as e:
            logger.error(f"Skip error: {e}", exc_info=True)
            await ctx.send(f"❌ Error: {e}")

    @commands.command(name="previous", aliases=["prev", "back"])
    async def previous(self, ctx):
        """
        Go to previous track.

        Usage: !previous, !prev, or !back
        """
        logger.info(f"Previous command from {ctx.author.name}")

        try:
            client = self._get_spotify_client()
            device_id = client.find_device()

            if not device_id:
                await ctx.send(f"❌ Raspotify device not found!")
                return

            client.previous_track(device_id)
            await ctx.send("⏮️ Previous track")
            logger.info("Went to previous track")

        except Exception as e:
            logger.error(f"Previous error: {e}", exc_info=True)
            await ctx.send(f"❌ Error: {e}")

    # Story 3: Enhanced Features

    @commands.command(name="np", aliases=["nowplaying", "current"])
    async def now_playing(self, ctx):
        """
        Display current track information.

        Usage: !np, !nowplaying, or !current

        Shows track name, artist, album, progress, and album artwork.
        """
        logger.debug(f"Now playing command from {ctx.author.name}")

        try:
            client = self._get_spotify_client()
            playback = client.get_current_playback()

            if not playback or not playback.get("item"):
                await ctx.send("🔇 Nothing is currently playing on Raspotify.")
                return

            # Extract track info
            track = playback["item"]
            track_name = track["name"]
            artists = ", ".join([artist["name"] for artist in track["artists"]])
            album_name = track["album"]["name"]
            duration_ms = track["duration_ms"]
            progress_ms = playback.get("progress_ms", 0)
            is_playing = playback.get("is_playing", False)

            # Format duration and progress
            duration = self._format_duration(duration_ms)
            progress = self._format_duration(progress_ms)

            # Create progress bar
            progress_bar = self._create_progress_bar(progress_ms, duration_ms)

            # Get album artwork
            album_art_url = track["album"]["images"][0]["url"] if track["album"]["images"] else None

            # Create rich embed
            embed = discord.Embed(
                title="🎵 Now Playing" if is_playing else "⏸️ Paused",
                color=discord.Color.green() if is_playing else discord.Color.orange(),
            )

            embed.add_field(name="Track", value=track_name, inline=False)
            embed.add_field(name="Artist", value=artists, inline=True)
            embed.add_field(name="Album", value=album_name, inline=True)
            embed.add_field(name="Progress", value=f"{progress} / {duration}", inline=False)
            embed.add_field(name="Position", value=progress_bar, inline=False)

            if album_art_url:
                embed.set_thumbnail(url=album_art_url)

            # Add playback modes
            shuffle = "🔀 On" if playback.get("shuffle_state") else "➡️ Off"
            repeat = self._format_repeat_mode(playback.get("repeat_state", "off"))
            embed.add_field(name="Shuffle", value=shuffle, inline=True)
            embed.add_field(name="Repeat", value=repeat, inline=True)

            await ctx.send(embed=embed)
            logger.debug("Now playing info sent")

        except Exception as e:
            logger.error(f"Now playing error: {e}", exc_info=True)
            await ctx.send(f"❌ Error: {e}")

    @commands.command(name="queue", aliases=["q", "addqueue"])
    async def add_to_queue(self, ctx, *, link: str):
        """
        Add track to playback queue.

        Usage: !queue <spotify_link> or !q <spotify_link>

        Only supports individual tracks (not albums or playlists).
        """
        logger.info(f"Queue command from {ctx.author.name}: {link}")

        try:
            uri = self._parse_spotify_uri(link)
            if not uri:
                await ctx.send("❌ Invalid Spotify link!")
                return

            # Verify it's a track (queue only accepts tracks)
            if not uri.startswith("spotify:track:"):
                await ctx.send(
                    "❌ Queue only accepts individual tracks, not albums or playlists!\n"
                    "Provide a link to a single track."
                )
                return

            client = self._get_spotify_client()
            device_id = client.find_device()

            if not device_id:
                await ctx.send(f"❌ Raspotify device not found!")
                return

            client.add_to_queue(uri, device_id)
            await ctx.send("✅ Added to queue!")
            logger.info(f"Track queued: {uri}")

        except Exception as e:
            logger.error(f"Queue error: {e}", exc_info=True)
            await ctx.send(f"❌ Error: {e}")

    @commands.command(name="volume", aliases=["vol", "v"])
    async def set_volume(self, ctx, volume: int = None):
        """
        Control Raspotify volume.

        Usage:
        - !volume - Show current volume
        - !volume <0-100> - Set volume
        """
        try:
            client = self._get_spotify_client()

            # Show current volume if no argument
            if volume is None:
                playback = client.get_current_playback()
                if playback and playback.get("device"):
                    current_volume = playback["device"].get("volume_percent", 0)
                    volume_bar = "▰" * (current_volume // 5) + "▱" * (20 - current_volume // 5)
                    await ctx.send(f"🔊 Current volume: {current_volume}%\n{volume_bar}")
                else:
                    await ctx.send("❌ No active playback found!")
                return

            # Validate volume range
            if not 0 <= volume <= 100:
                await ctx.send("❌ Volume must be between 0 and 100!")
                return

            device_id = client.find_device()
            if not device_id:
                await ctx.send("❌ Raspotify device not found!")
                return

            client.set_volume(volume, device_id)

            # Visual volume indicator
            volume_bar = "▰" * (volume // 5) + "▱" * (20 - volume // 5)
            await ctx.send(f"🔊 Volume set to {volume}%\n{volume_bar}")
            logger.info(f"Volume set to {volume}%")

        except Exception as e:
            logger.error(f"Volume error: {e}", exc_info=True)
            await ctx.send(f"❌ Error: {e}")

    @commands.command(name="shuffle")
    async def toggle_shuffle(self, ctx, state: str = None):
        """
        Toggle shuffle mode.

        Usage:
        - !shuffle - Toggle current state
        - !shuffle on/off - Set explicitly
        """
        try:
            client = self._get_spotify_client()

            # Get current state if toggling
            if state is None:
                playback = client.get_current_playback()
                current_shuffle = playback.get("shuffle_state", False) if playback else False
                new_state = not current_shuffle
            else:
                new_state = state.lower() in ["on", "true", "1", "yes"]

            device_id = client.find_device()
            if not device_id:
                await ctx.send("❌ Raspotify device not found!")
                return

            client.set_shuffle(new_state, device_id)

            emoji = "🔀 On" if new_state else "➡️ Off"
            await ctx.send(f"Shuffle: {emoji}")
            logger.info(f"Shuffle set to {new_state}")

        except Exception as e:
            logger.error(f"Shuffle error: {e}", exc_info=True)
            await ctx.send(f"❌ Error: {e}")

    @commands.command(name="repeat")
    async def set_repeat_mode(self, ctx, mode: str = None):
        """
        Set repeat mode.

        Usage:
        - !repeat - Cycle through modes (off → playlist → track → off)
        - !repeat off/track/playlist - Set explicitly
        """
        try:
            client = self._get_spotify_client()

            # Cycle through modes if no argument
            if mode is None:
                playback = client.get_current_playback()
                current_mode = playback.get("repeat_state", "off") if playback else "off"
                mode_cycle = {"off": "context", "context": "track", "track": "off"}
                new_mode = mode_cycle[current_mode]
            else:
                # Normalize mode names
                mode_map = {
                    "off": "off",
                    "playlist": "context",
                    "context": "context",
                    "track": "track",
                    "song": "track",
                    "one": "track",
                }
                new_mode = mode_map.get(mode.lower(), "off")

            device_id = client.find_device()
            if not device_id:
                await ctx.send("❌ Raspotify device not found!")
                return

            client.set_repeat(new_mode, device_id)

            mode_display = {"off": "🔁 Off", "track": "🔂 Track", "context": "🔁 Playlist"}
            await ctx.send(f"Repeat: {mode_display[new_mode]}")
            logger.info(f"Repeat mode set to {new_mode}")

        except Exception as e:
            logger.error(f"Repeat error: {e}", exc_info=True)
            await ctx.send(f"❌ Error: {e}")

    # Helper methods

    def _format_duration(self, ms: int) -> str:
        """Format milliseconds to MM:SS"""
        seconds = ms // 1000
        minutes = seconds // 60
        seconds = seconds % 60
        return f"{minutes}:{seconds:02d}"

    def _create_progress_bar(self, progress_ms: int, duration_ms: int, width: int = 20) -> str:
        """Create ASCII progress bar"""
        if duration_ms == 0:
            return "▱" * width
        progress = int((progress_ms / duration_ms) * width)
        return "▰" * progress + "▱" * (width - progress)

    def _format_repeat_mode(self, mode: str) -> str:
        """Format repeat mode for display"""
        modes = {"off": "🔁 Off", "track": "🔂 Track", "context": "🔁 Playlist"}
        return modes.get(mode, "🔁 Off")
