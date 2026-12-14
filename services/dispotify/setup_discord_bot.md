# Discord Bot Setup Guide

Complete guide for creating a Discord bot application and getting your bot token for Dispotify.

## Prerequisites

- Discord account
- Server (guild) where you have admin permissions to add bots

## Step 1: Create Discord Application

1. Go to the [Discord Developer Portal](https://discord.com/developers/applications)
2. Click **"New Application"** button (top right)
3. Enter application name: **"Dispotify"** (or your preferred name)
4. Read and accept the Developer Terms of Service
5. Click **"Create"**

You now have a Discord application! Next, we'll turn it into a bot.

## Step 2: Create Bot User

1. In your application page, navigate to **"Bot"** tab in left sidebar
2. Click **"Add Bot"** button
3. Confirm by clicking **"Yes, do it!"**

Your bot is now created!

## Step 3: Get Bot Token

**⚠️ CRITICAL: Never share your bot token with anyone! Treat it like a password.**

1. In the **"Bot"** tab, find the **"TOKEN"** section
2. Click **"Reset Token"** (or "Copy" if this is a fresh bot)
3. Click **"Yes, do it!"** to confirm
4. The token will be displayed **once** - copy it immediately!
5. Save the token to your `.env` file:

```bash
cd ~/home-pi/services/dispotify
nano .env
# Add this line (replace with your actual token):
DISCORD_TOKEN=your_actual_bot_token_here
```

6. Save and close (Ctrl+O, Enter, Ctrl+X)

**Security reminder:** The `.env` file is in `.gitignore` and will never be committed to git.

## Step 4: Configure Bot Settings

Still in the **"Bot"** tab:

### Privileged Gateway Intents

Dispotify uses minimal intents to reduce resource usage. Ensure these settings:

- ✅ **Presence Intent**: OFF (we don't need this)
- ✅ **Server Members Intent**: OFF (we don't need this)
- ✅ **Message Content Intent**: OFF (we don't need this)

Leave all intents disabled - the bot only needs default intents plus voice states (which is enabled by default).

### Bot Permissions

Scroll down to check the default permissions. We don't need to change anything here (we'll set permissions in the invite URL).

## Step 5: Generate Bot Invite URL

1. Navigate to **"OAuth2"** → **"URL Generator"** in left sidebar

2. **Select Scopes:**
   - ✅ `bot`
   - ✅ `applications.commands` (for slash commands, future enhancement)

3. **Select Bot Permissions:**
   - Under "Voice Permissions":
     - ✅ Connect
     - ✅ Speak
     - ✅ Use Voice Activity
   - Under "Text Permissions":
     - ✅ Send Messages
     - ✅ Embed Links

4. **Copy Generated URL** at the bottom of the page

The URL will look like:
```
https://discord.com/api/oauth2/authorize?client_id=YOUR_CLIENT_ID&permissions=3146752&scope=bot%20applications.commands
```

## Step 6: Invite Bot to Your Server

1. Open the copied URL in your browser
2. Select the server you want to add the bot to
   - You must have "Manage Server" permission
   - For Dispotify, use your **private server** only (see legal note below)
3. Review the permissions
4. Click **"Authorize"**
5. Complete the CAPTCHA if prompted

The bot will now appear in your server's member list (offline until you start it).

## Step 7: Verify Bot in Server

1. Open Discord and go to your server
2. Check the member list - you should see your bot (offline/gray)
3. The bot will show online (green) when you start the Dispotify service

## Step 8: Test Bot Connection

After the installation steps of docs/pi-rebuild.md:

```bash
# On your Raspberry Pi
cd ~/home-pi/services/dispotify
source venv/bin/activate
python bot.py
```

You should see:
```
Bot connected: Dispotify (ID: 123456789...)
```

The bot will appear online in Discord!

## Common Issues

### "Invalid Token" Error

- Token was copied incorrectly (missing characters, extra spaces)
- Token was regenerated (old token is now invalid)
- Solution: Reset token in Developer Portal and update `.env` file

### Bot Appears Offline

- Bot process isn't running
- Check with: `sudo systemctl status dispotify`
- Check logs: `journalctl -u dispotify -f`

### Bot Can't Join Voice Channel

- Missing "Connect" permission
- Regenerate invite URL with correct permissions
- Kick and re-invite bot

### "Missing Access" Error

- Bot doesn't have permission to see/join the voice channel
- Right-click voice channel → Edit Channel → Permissions
- Add bot role with "Connect" permission

## Security Best Practices

1. **Never commit `.env` to git** - it's in `.gitignore`, keep it that way
2. **Never share token in screenshots** - blur it out
3. **Never paste token in Discord** - it will auto-detect and invalidate it
4. **Regenerate if compromised** - in Bot tab → Reset Token
5. **Use private server only** - see legal note below

## Legal & Terms of Service

**⚠️ Important:** Streaming music to Discord may violate Discord's Terms of Service and/or Spotify's Terms of Service if used on public servers or for commercial purposes.

**Safe usage:**
- ✅ Private Discord server with friends
- ✅ Personal use only
- ✅ Not for commercial purposes
- ✅ Comply with Spotify and Discord ToS

**Unsafe usage:**
- ❌ Public Discord servers
- ❌ Commercial/business use
- ❌ Large-scale distribution
- ❌ Circumventing service restrictions

**Recommendation:** Use Dispotify only on private servers for personal enjoyment with friends.

## Additional Resources

- [Discord Developer Documentation](https://discord.com/developers/docs)
- [Discord.py Documentation](https://discordpy.readthedocs.io/)
- [Discord API Server](https://discord.gg/discord-api) - Get help from community

## Troubleshooting

If you encounter issues:

1. Check bot token is correct in `.env`
2. Verify bot has correct permissions in your server
3. Check logs: `journalctl -u dispotify -f`
4. Ensure bot is running: `sudo systemctl status dispotify`
5. Test ALSA loopback: `python tests/test_loopback.py`

For more help, see CLAUDE.md in this folder.
