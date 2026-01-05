"""Discord voice commands for joining/leaving channels and streaming audio"""

import logging
import discord
from discord.ext import commands
import psutil
import os
from ..audio import ALSACapture, ALSASource

logger = logging.getLogger("dispotify")


class VoiceCommands(commands.Cog):
    """
    Discord voice channel commands.

    Provides join, leave, and status commands for controlling
    the bot's voice connection and audio streaming.
    """

    def __init__(self, bot):
        """
        Initialize voice commands cog.

        Args:
            bot: Discord bot instance
        """
        self.bot = bot
        self.audio_source = None
        logger.info("Voice commands cog initialized")

    def _select_optimal_bitrate(self, guild):
        """
        Select optimal bitrate based on Discord server boost level.

        Args:
            guild: Discord Guild object

        Returns:
            int: Optimal bitrate in kbps
        """
        from ..config import Config

        if not Config.OPUS_AUTO_BITRATE:
            # Manual mode: use configured bitrate
            return Config.OPUS_BITRATE

        # Auto mode: detect server boost tier and select appropriate bitrate
        # premium_tier: 0 (none), 1 (tier 1), 2 (tier 2), 3 (tier 3)
        tier_bitrate_map = {
            0: 96,   # Non-boosted: 96 kbps max
            1: 128,  # Tier 1: 128 kbps max
            2: 256,  # Tier 2: 256 kbps max
            3: 384,  # Tier 3: 384 kbps max
        }

        server_tier = guild.premium_tier
        max_bitrate = tier_bitrate_map.get(server_tier, 96)

        # Use configured bitrate, but cap at server's max
        selected_bitrate = min(Config.OPUS_BITRATE, max_bitrate)

        # Warn if configured bitrate exceeds server capability
        if Config.OPUS_BITRATE > max_bitrate:
            logger.warning(
                f"Configured bitrate {Config.OPUS_BITRATE} kbps exceeds server limit "
                f"{max_bitrate} kbps (tier {server_tier})"
            )
            logger.warning(f"Using capped bitrate: {selected_bitrate} kbps")

        logger.info(f"Server boost tier {server_tier}: max {max_bitrate} kbps, using {selected_bitrate} kbps")

        return selected_bitrate

    @commands.command(name="join")
    async def join(self, ctx):
        """
        Join user's current voice channel and start streaming audio.

        Usage: !join

        The bot will connect to your voice channel and begin streaming
        audio from the Raspotify loopback device.
        """
        # Check if user is in a voice channel
        if not ctx.author.voice:
            await ctx.send("❌ You're not in a voice channel!")
            logger.warning(f"Join command failed: {ctx.author} not in voice channel")
            return

        channel = ctx.author.voice.channel
        logger.info(f"Join command from {ctx.author} in {channel.name}")

        # Check bot permissions in the voice channel
        permissions = channel.permissions_for(ctx.guild.me)
        logger.info(f"Bot permissions in {channel.name}: "
                   f"connect={permissions.connect}, "
                   f"speak={permissions.speak}, "
                   f"use_voice_activation={permissions.use_voice_activation}")

        if not permissions.connect:
            await ctx.send(f"❌ I don't have permission to connect to **{channel.name}**!")
            logger.error(f"Missing 'Connect' permission in {channel.name}")
            return

        if not permissions.speak:
            await ctx.send(f"❌ I don't have permission to speak in **{channel.name}**!")
            logger.error(f"Missing 'Speak' permission in {channel.name}")
            return

        try:
            # IMPORTANT: Always force disconnect any existing voice client first
            # This prevents "Session is no longer valid" (error 4006) from stale connections
            if ctx.voice_client:
                logger.info(f"Existing voice client found, forcing disconnect to clear state")
                try:
                    await ctx.voice_client.disconnect(force=True)
                    logger.info("Old voice client disconnected")
                except Exception as e:
                    logger.warning(f"Error disconnecting old client: {e}")

                # Wait a moment for Discord to process the disconnect
                import asyncio
                await asyncio.sleep(0.5)

            # Now connect fresh with clean session
            logger.info(f"Connecting to {channel.name} with clean session")
            voice_client = await channel.connect(timeout=30.0, reconnect=False)
            logger.info(f"Connected to {channel.name}")

            # Log voice client state for debugging
            logger.info(f"Voice client state: connected={voice_client.is_connected()}, "
                       f"channel={voice_client.channel.name if voice_client.channel else 'None'}")

            # Log internal voice client state for debugging
            if hasattr(voice_client, 'ws') and voice_client.ws:
                ws_open = getattr(voice_client.ws, 'open', 'unknown')
                logger.info(f"Voice WS state: {ws_open}")
            if hasattr(voice_client, 'socket') and voice_client.socket:
                logger.info(f"Voice UDP socket exists")

            # Log endpoint information
            if hasattr(voice_client, 'endpoint'):
                logger.info(f"Voice endpoint: {voice_client.endpoint}")

            # Ensure we have a valid voice client
            if not voice_client:
                raise Exception("Voice client is None after connection attempt")

            # Check connection status (allow a moment for connection to establish)
            if not voice_client.is_connected():
                # Wait briefly and check again
                import asyncio
                await asyncio.sleep(0.5)

                if not voice_client.is_connected():
                    logger.error(f"Voice client not connected after connection attempt")
                    raise Exception("Voice client reports as not connected")

            # Create ALSA capture and audio source
            logger.info("Creating ALSA capture and audio source")
            capture = ALSACapture()
            self.audio_source = ALSASource(capture)

            # Select optimal bitrate based on server boost level
            from ..config import Config
            bitrate = self._select_optimal_bitrate(ctx.guild)

            # Start playing audio with high-quality encoder settings
            logger.info(f"Starting playback: {bitrate} kbps, {Config.OPUS_SIGNAL_TYPE} mode")
            logger.info(f"Encoder config: bandwidth=full, fec=True, packet_loss={Config.OPUS_PACKET_LOSS}")
            voice_client.play(
                self.audio_source,
                after=lambda e: logger.error(f"Playback error: {e}") if e else None,
                bitrate=bitrate,                           # Auto-selected based on server boost
                application='audio',                        # Audio mode (not VOIP)
                signal_type=Config.OPUS_SIGNAL_TYPE,       # Music-optimized
                bandwidth='full',                           # Full 20 kHz bandwidth
                fec=True,                                   # Forward error correction
                expected_packet_loss=Config.OPUS_PACKET_LOSS,  # Low packet loss expectation
            )

            await ctx.send(
                f"✅ Joined **{channel.name}** - streaming Raspotify audio!\n"
                f"🎵 Audio quality: **{bitrate} kbps** Opus ({Config.OPUS_SIGNAL_TYPE} mode)\n"
                f"Control playback from your Spotify app."
            )
            logger.info("Audio streaming started successfully")

        except Exception as e:
            error_msg = f"Failed to join voice channel: {e}"
            logger.error(error_msg)
            await ctx.send(f"❌ Error: {error_msg}")

            # Cleanup on error
            if self.audio_source:
                self.audio_source.cleanup()
                self.audio_source = None

    @commands.command(name="leave")
    async def leave(self, ctx):
        """
        Leave voice channel and stop streaming.

        Usage: !leave

        The bot will disconnect from the voice channel and stop
        streaming audio.
        """
        logger.info(f"Leave command from {ctx.author}")

        if ctx.voice_client:
            # Stop playback and cleanup audio source
            if ctx.voice_client.is_playing():
                ctx.voice_client.stop()

            if self.audio_source:
                self.audio_source.cleanup()
                self.audio_source = None

            # Disconnect from voice
            await ctx.voice_client.disconnect()
            await ctx.send("👋 Disconnected from voice channel")
            logger.info("Disconnected from voice channel")
        else:
            await ctx.send("❌ Not in a voice channel!")
            logger.warning("Leave command failed: not in voice channel")

    @commands.command(name="status")
    async def status(self, ctx):
        """
        Show bot status and resource usage.

        Usage: !status

        Displays connection status, memory usage, and streaming state.
        """
        logger.debug(f"Status command from {ctx.author}")

        # Get system-wide metrics
        system_cpu = psutil.cpu_percent(interval=0.1)
        system_memory = psutil.virtual_memory()
        system_memory_used_mb = system_memory.used / 1024 / 1024
        system_memory_total_mb = system_memory.total / 1024 / 1024
        system_memory_percent = system_memory.percent

        # Get bot process info
        process = psutil.Process(os.getpid())
        bot_memory_mb = process.memory_info().rss / 1024 / 1024
        bot_cpu_percent = process.cpu_percent(interval=0.1)

        # Build status message
        voice_status = "Connected" if ctx.voice_client else "Disconnected"
        streaming_status = (
            ctx.voice_client.is_playing() if ctx.voice_client else False
        )

        # Get channel name if connected
        channel_name = (
            ctx.voice_client.channel.name if ctx.voice_client else "None"
        )

        status_msg = f"""
**🎵 Dispotify Status**

Voice Channel: {channel_name}
Connection: {voice_status}
Streaming: {'🟢 Yes' if streaming_status else '🔴 No'}

**📊 System Resources (Raspberry Pi):**
CPU: {system_cpu:.1f}%
RAM: {system_memory_used_mb:.0f} MB / {system_memory_total_mb:.0f} MB ({system_memory_percent:.1f}%)

**🤖 Bot Resources:**
CPU: {bot_cpu_percent:.1f}%
RAM: {bot_memory_mb:.1f} MB
        """

        # Add buffer health if audio source is active
        if self.audio_source:
            from ..config import Config

            buffer_level = len(self.audio_source.buffer)
            buffer_max = Config.BUFFER_FRAMES
            buffer_pct = 100 * buffer_level / max(1, buffer_max)

            # Determine buffer health status
            if buffer_pct >= 50:
                buffer_status = "🟢 Excellent"
            elif buffer_pct >= 25:
                buffer_status = "🟡 Warning"
            else:
                buffer_status = "🔴 Poor"

            status_msg += f"""

**🎧 Audio Buffer Health:**
Level: {buffer_level}/{buffer_max} frames ({buffer_pct:.0f}%) - {buffer_status}
Buffer Underruns: {self.audio_source.buffer_underruns}
ALSA Underruns: {self.audio_source.capture.alsa_underruns}
Frames Streamed: {self.audio_source.frames_read}
"""

        await ctx.send(status_msg.strip())
        logger.debug(f"Status: System CPU={system_cpu:.1f}%, System RAM={system_memory_percent:.1f}%, "
                    f"Bot CPU={bot_cpu_percent:.1f}%, Bot RAM={bot_memory_mb:.1f}MB")

    def _count_human_members(self, channel):
        """
        Count number of human (non-bot) members in a voice channel.

        Args:
            channel: VoiceChannel to check

        Returns:
            int: Number of human members (excludes bots)
        """
        if not channel:
            return 0
        return sum(1 for member in channel.members if not member.bot)

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """
        Handle voice state updates for bot state tracking and auto-leave.

        Monitors:
        1. Bot's own state changes (disconnect, move)
        2. Users joining/leaving channels where bot is connected
        3. Triggers auto-leave when bot is alone in a channel

        Args:
            member: Member whose voice state changed
            before: VoiceState before the change
            after: VoiceState after the change
        """
        from ..config import Config

        # Handle bot's own state changes
        if member == self.bot.user:
            # Log detailed state info for debugging
            logger.debug(f"Voice state update - Before: {before.channel}, After: {after.channel}")
            logger.debug(f"Before deaf={before.deaf}, mute={before.mute}, self_deaf={before.self_deaf}, self_mute={before.self_mute}")
            logger.debug(f"After deaf={after.deaf}, mute={after.mute}, self_deaf={after.self_deaf}, self_mute={after.self_mute}")

            # Bot was disconnected
            if before.channel and not after.channel:
                logger.warning(f"Bot was disconnected from {before.channel.name}")
                logger.warning(f"Disconnect details - deaf={before.deaf}, mute={before.mute}, suppress={before.suppress}")
                if self.audio_source:
                    self.audio_source.cleanup()
                    self.audio_source = None

            # Bot was moved to different channel
            elif before.channel and after.channel and before.channel != after.channel:
                logger.info(f"Bot moved from {before.channel.name} to {after.channel.name}")

            return  # Done processing bot's own state

        # Handle other users' state changes (only if auto-leave enabled)
        if not Config.AUTO_LEAVE_ENABLED:
            return

        # Check if bot is connected to a voice channel in this guild
        voice_client = member.guild.voice_client
        if not voice_client or not voice_client.is_connected():
            return  # Bot not in voice, nothing to do

        bot_channel = voice_client.channel

        # Detect if a human user left the bot's channel
        user_left_bot_channel = (before.channel == bot_channel and after.channel != bot_channel)

        if user_left_bot_channel and not member.bot:
            logger.debug(f"Human user {member.name} left {bot_channel.name}")

            # Count remaining humans
            human_count = self._count_human_members(bot_channel)
            logger.debug(f"{human_count} human(s) remaining in {bot_channel.name}")

            if human_count == 0:
                logger.info(f"Bot is now alone in {bot_channel.name}, auto-leaving")

                # Stop playback and cleanup audio source
                if voice_client.is_playing():
                    voice_client.stop()

                if self.audio_source:
                    self.audio_source.cleanup()
                    self.audio_source = None

                # Disconnect from voice
                await voice_client.disconnect()
                logger.info(f"Auto-left {bot_channel.name} successfully")
