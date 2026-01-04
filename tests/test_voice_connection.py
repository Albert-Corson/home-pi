#!/usr/bin/env python3
"""
Minimal test to check if Discord voice connection works at all.
This removes all ALSA/audio code to isolate the connection issue.

Usage:
    python tests/test_voice_connection.py
"""

import discord
from discord.ext import commands
import os
import sys
from dotenv import load_dotenv

# Load environment
load_dotenv()
TOKEN = os.getenv('DISCORD_TOKEN')

if not TOKEN:
    print("ERROR: DISCORD_TOKEN not found in .env file")
    sys.exit(1)

# Minimal intents
intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True

bot = commands.Bot(command_prefix='!', intents=intents)

@bot.event
async def on_ready():
    print(f"✓ Bot connected: {bot.user}")
    print(f"Discord.py version: {discord.__version__}")

    # Check opus
    if discord.opus.is_loaded():
        print("✓ Opus loaded")
    else:
        print("✗ Opus NOT loaded")

@bot.command()
async def testjoin(ctx):
    """Test voice connection without audio"""
    if not ctx.author.voice:
        await ctx.send("You need to be in a voice channel!")
        return

    channel = ctx.author.voice.channel
    print(f"\n=== Attempting to join {channel.name} ===")

    try:
        # Connect without playing anything
        voice_client = await channel.connect()
        print(f"✓ connect() returned: {voice_client}")
        print(f"✓ is_connected(): {voice_client.is_connected()}")
        print(f"✓ channel: {voice_client.channel}")

        if hasattr(voice_client, 'endpoint'):
            print(f"✓ endpoint: {voice_client.endpoint}")

        if voice_client.is_connected():
            await ctx.send("✅ SUCCESS: Bot connected to voice!")
            print("✓ Voice connection successful!")

            # Stay connected for 10 seconds
            import asyncio
            await asyncio.sleep(10)

            await voice_client.disconnect()
            await ctx.send("Disconnected after 10 seconds")
        else:
            await ctx.send("❌ FAILED: connect() succeeded but is_connected() = False")
            print("✗ Connection failed: is_connected() returned False")

    except Exception as e:
        print(f"✗ Exception: {e}")
        import traceback
        traceback.print_exc()
        await ctx.send(f"❌ Error: {e}")

print("Starting minimal voice connection test...")
print("Use !testjoin command in Discord")
bot.run(TOKEN, log_handler=None)
