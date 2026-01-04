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
            # Check if we have an existing voice client
            if ctx.voice_client:
                logger.info(f"Existing voice client found: connected={ctx.voice_client.is_connected()}")

                # If existing client is not connected, disconnect it first
                if not ctx.voice_client.is_connected():
                    logger.warning("Existing voice client not connected, disconnecting stale client")
                    await ctx.voice_client.disconnect(force=True)
                    # Now connect fresh
                    logger.info(f"Connecting to {channel.name}")
                    voice_client = await channel.connect()
                    logger.info(f"Connected to {channel.name}")
                else:
                    # Move to the new channel
                    logger.info(f"Moving to {channel.name}")
                    await ctx.voice_client.move_to(channel)
                    voice_client = ctx.voice_client
                    logger.info(f"Moved to {channel.name}")
            else:
                logger.info(f"No voice client, connecting to {channel.name}")
                voice_client = await channel.connect()
                logger.info(f"Connected to {channel.name}")

            # Log voice client state for debugging
            logger.info(f"Voice client state: connected={voice_client.is_connected()}, "
                       f"channel={voice_client.channel.name if voice_client.channel else 'None'}")

            # Log internal voice client state for debugging
            if hasattr(voice_client, 'ws') and voice_client.ws:
                logger.info(f"Voice WS connected: {voice_client.ws.open}")
            if hasattr(voice_client, 'socket') and voice_client.socket:
                logger.info(f"Voice UDP socket: {voice_client.socket}")

            # Log endpoint information
            if hasattr(voice_client, 'endpoint'):
                logger.info(f"Voice endpoint: {voice_client.endpoint}")

            # Ensure we have a valid voice client
            if not voice_client:
                raise Exception("Voice client is None after connection attempt")

            if not voice_client.is_connected():
                logger.error(f"Voice client not connected after connection attempt")
                logger.error(f"This usually means UDP voice connection failed (firewall/NAT issue)")
                logger.error(f"Voice client details: ws={hasattr(voice_client, 'ws')}, "
                           f"socket={hasattr(voice_client, 'socket')}")
                raise Exception("Voice client reports as not connected - likely UDP/firewall issue")

            # Create ALSA capture and audio source
            logger.info("Creating ALSA capture and audio source")
            capture = ALSACapture()
            self.audio_source = ALSASource(capture)

            # Start playing audio
            logger.info("Starting audio playback")
            voice_client.play(
                self.audio_source,
                after=lambda e: logger.error(f"Playback error: {e}") if e else None,
            )

            await ctx.send(
                f"✅ Joined **{channel.name}** - streaming Raspotify audio!\n"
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

        # Get process info
        process = psutil.Process(os.getpid())
        memory_mb = process.memory_info().rss / 1024 / 1024
        cpu_percent = process.cpu_percent(interval=0.1)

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
Memory: {memory_mb:.1f} MB
CPU: {cpu_percent:.1f}%
        """

        await ctx.send(status_msg.strip())
        logger.debug(f"Status: Memory={memory_mb:.1f}MB, CPU={cpu_percent:.1f}%")

    @commands.Cog.listener()
    async def on_voice_state_update(self, member, before, after):
        """
        Handle voice state updates for auto-reconnection.

        Detects when bot is disconnected or moved and logs the event.
        Future enhancement: implement auto-reconnect logic here.
        """
        # Only handle updates for the bot itself
        if member != self.bot.user:
            return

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
