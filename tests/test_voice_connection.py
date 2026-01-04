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
import logging
from dotenv import load_dotenv

# Enable discord.py debug logging
logging.basicConfig(level=logging.DEBUG)
discord_logger = logging.getLogger('discord')
discord_logger.setLevel(logging.DEBUG)
voice_logger = logging.getLogger('discord.voice_client')
voice_logger.setLevel(logging.DEBUG)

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

    # Load opus
    if not discord.opus.is_loaded():
        print("Loading opus library...")
        opus_paths = [
            '/usr/lib/aarch64-linux-gnu/libopus.so.0',
            '/usr/lib/arm-linux-gnueabihf/libopus.so.0',
            'libopus.so.0',
        ]
        for path in opus_paths:
            try:
                discord.opus.load_opus(path)
                if discord.opus.is_loaded():
                    print(f"✓ Opus loaded from: {path}")
                    break
            except:
                continue

    if discord.opus.is_loaded():
        print("✓ Opus is loaded")
    else:
        print("✗ Opus NOT loaded - voice may not work")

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
        print("Calling channel.connect()...")
        voice_client = await channel.connect(timeout=30.0, reconnect=False)
        print(f"✓ connect() returned: {voice_client}")
        print(f"✓ is_connected(): {voice_client.is_connected()}")
        print(f"✓ channel: {voice_client.channel}")

        if hasattr(voice_client, 'endpoint'):
            print(f"✓ endpoint: {voice_client.endpoint}")

        # Debug UDP connection
        if hasattr(voice_client, 'ws'):
            print(f"✓ ws exists: {voice_client.ws is not None}")
            if voice_client.ws:
                print(f"  ws.open: {voice_client.ws.open if hasattr(voice_client.ws, 'open') else 'N/A'}")

        if hasattr(voice_client, 'socket'):
            print(f"✓ socket exists: {voice_client.socket is not None}")
            if voice_client.socket:
                try:
                    print(f"  socket type: {type(voice_client.socket)}")
                    print(f"  socket address: {voice_client.socket.getsockname() if hasattr(voice_client.socket, 'getsockname') else 'N/A'}")
                except Exception as e:
                    print(f"  socket error: {e}")

        # Check if we can get the local endpoint
        import socket as sock
        hostname = sock.gethostname()
        local_ip = sock.gethostbyname(hostname)
        print(f"✓ Pi hostname: {hostname}")
        print(f"✓ Pi local IP (via gethostbyname): {local_ip}")

        # Get all IPs
        import subprocess
        try:
            result = subprocess.run(['hostname', '-I'], capture_output=True, text=True)
            all_ips = result.stdout.strip()
            print(f"✓ Pi all IPs (hostname -I): {all_ips}")
        except:
            pass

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
