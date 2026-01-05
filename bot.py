#!/usr/bin/env python3
"""
Dispotify - Discord bot for streaming Raspotify audio

Streams audio from Raspotify (via ALSA loopback) to Discord voice channels.
Optimized for Raspberry Pi Zero 2 W with minimal resource usage.
"""

import asyncio
import discord
from discord.ext import commands
import signal
import sys
from src.config import Config
from src.logger import setup_logger
from src.commands import VoiceCommands

# Setup logging
logger = setup_logger()


def create_bot():
    """
    Create and configure Discord bot instance.

    Uses minimal intents to reduce memory usage:
    - No message content caching
    - No member list caching
    - No presence tracking
    - Only voice states (required for voice channels)

    Returns:
        commands.Bot: Configured Discord bot instance
    """
    # Configure minimal intents for resource efficiency
    intents = discord.Intents.default()
    intents.message_content = True  # Required to read messages in server channels
    intents.members = False  # Don't cache member lists
    intents.presences = False  # Don't track presences
    intents.voice_states = True  # Required for voice (default enabled)

    # Create bot with minimal resource settings
    bot = commands.Bot(
        command_prefix=Config.COMMAND_PREFIX,
        intents=intents,
        max_messages=None,  # Don't cache any messages
        chunk_guilds_at_startup=False,  # Don't fetch all members
        help_command=commands.DefaultHelpCommand(
            no_category="Commands"
        ),  # Keep default help
    )

    return bot


# Create bot instance
bot = create_bot()


# Signal handlers for graceful shutdown
def signal_handler(sig, frame):
    """Handle SIGINT and SIGTERM for graceful shutdown"""
    logger.info(f"Received signal {sig}, shutting down gracefully...")

    # Schedule bot shutdown on event loop
    if bot.loop and not bot.loop.is_closed():
        bot.loop.create_task(shutdown())
    else:
        sys.exit(0)


async def shutdown():
    """Gracefully shutdown bot and cleanup resources"""
    logger.info("Starting graceful shutdown...")

    try:
        # Disconnect from all voice channels
        for voice_client in bot.voice_clients:
            logger.info(f"Disconnecting from {voice_client.channel.name}")
            await voice_client.disconnect()

        # Close bot connection
        await bot.close()
        logger.info("Bot shutdown complete")

    except Exception as e:
        logger.error(f"Error during shutdown: {e}")

    finally:
        sys.exit(0)


# Register signal handlers
signal.signal(signal.SIGINT, signal_handler)
signal.signal(signal.SIGTERM, signal_handler)


# Bot events
@bot.event
async def on_ready():
    """Called when bot successfully connects to Discord"""
    logger.info("=" * 50)
    logger.info(f"Bot connected: {bot.user.name} (ID: {bot.user.id})")
    logger.info(f"Discord.py version: {discord.__version__}")
    logger.info(f"Connected to {len(bot.guilds)} guild(s)")
    logger.info(f"Command prefix: {Config.COMMAND_PREFIX}")
    logger.info("=" * 50)

    # Add voice commands cog
    await bot.add_cog(VoiceCommands(bot))
    logger.info("Voice commands loaded")

    # Add Spotify commands cog (if configured)
    if Config.SPOTIFY_CLIENT_ID and Config.SPOTIFY_CLIENT_SECRET:
        from src.commands import SpotifyCommands
        await bot.add_cog(SpotifyCommands(bot))
        logger.info("Spotify commands loaded")
    else:
        logger.info("Spotify not configured, skipping Spotify commands")

    # Log first guild info
    if bot.guilds:
        guild = bot.guilds[0]
        logger.info(f"Primary guild: {guild.name} ({guild.id})")
        logger.info(f"Members: {guild.member_count}")


@bot.event
async def on_command_error(ctx, error):
    """Handle command errors gracefully"""
    if isinstance(error, commands.CommandNotFound):
        await ctx.send(f"❌ Unknown command. Use `{Config.COMMAND_PREFIX}help` for help.")
        logger.warning(f"Unknown command from {ctx.author}: {ctx.message.content}")

    elif isinstance(error, commands.MissingRequiredArgument):
        await ctx.send(f"❌ Missing argument: {error.param}")
        logger.warning(f"Missing argument in command: {ctx.message.content}")

    elif isinstance(error, commands.CommandInvokeError):
        # Log the actual error for debugging
        logger.error(f"Command error: {error.original}", exc_info=True)
        await ctx.send(f"❌ Command failed: {str(error.original)}")

    else:
        # Generic error handler
        logger.error(f"Unhandled command error: {error}", exc_info=True)
        await ctx.send(f"❌ Error: {str(error)}")


@bot.event
async def on_guild_join(guild):
    """Called when bot joins a new guild"""
    logger.info(f"Joined new guild: {guild.name} ({guild.id})")


@bot.event
async def on_guild_remove(guild):
    """Called when bot is removed from a guild"""
    logger.info(f"Removed from guild: {guild.name} ({guild.id})")


@bot.event
async def on_disconnect():
    """Called when bot disconnects from Discord"""
    logger.warning("Bot disconnected from Discord")


@bot.event
async def on_resumed():
    """Called when bot resumes connection to Discord"""
    logger.info("Bot resumed connection to Discord")


def main():
    """Main entry point"""
    logger.info("Starting Dispotify bot...")
    logger.info(f"Python version: {sys.version}")
    logger.info(f"Discord.py version: {discord.__version__}")
    logger.info(f"ALSA device: {Config.ALSA_DEVICE}")
    logger.info(f"Audio: {Config.AUDIO_SAMPLE_RATE}Hz, {Config.AUDIO_CHANNELS}ch")

    # Load opus library for voice support
    if not discord.opus.is_loaded():
        logger.warning("Opus library not loaded, attempting to load...")
        try:
            # Try common opus library paths on Raspberry Pi
            opus_paths = [
                '/usr/lib/aarch64-linux-gnu/libopus.so.0',
                '/usr/lib/arm-linux-gnueabihf/libopus.so.0',
                '/usr/lib/libopus.so.0',
                'libopus.so.0',
                'opus',
            ]
            for path in opus_paths:
                try:
                    discord.opus.load_opus(path)
                    if discord.opus.is_loaded():
                        logger.info(f"✓ Opus loaded from: {path}")
                        break
                except Exception:
                    continue

            if not discord.opus.is_loaded():
                logger.error("✗ Failed to load opus library!")
                logger.error("Install with: sudo apt-get install libopus0")
                sys.exit(1)
        except Exception as e:
            logger.error(f"Error loading opus: {e}")
            sys.exit(1)
    else:
        logger.info("✓ Opus library already loaded")

    try:
        # Run bot
        bot.run(Config.DISCORD_TOKEN, log_handler=None)  # We handle logging ourselves

    except discord.LoginFailure:
        logger.error("Failed to login: Invalid Discord token")
        logger.error("Check your .env file and ensure DISCORD_TOKEN is correct")
        sys.exit(1)

    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
