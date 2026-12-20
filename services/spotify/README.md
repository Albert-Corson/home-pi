# Spotify playback controls

Play, pause, next and previous on the "Raspotify" Spotify Connect device from the home page's Spotify card.
Setup page: **http://home.local/spotify/**.

librespot (Raspotify) can't be controlled locally, so the commands go through the Spotify Web API with the
user's account. What is playing is not read from the API: it comes from Raspotify's own event hook
(`system/raspotify-event.py`, served at `/_spotify/now.json`), which needs no account.

## Setup (once, by the user)

1. On https://developer.spotify.com/dashboard, create an app with the Redirect URI
   `http://127.0.0.1:8085/callback` and the **Web API**.
2. Paste its Client ID on the setup page, then **Connect to Spotify**.
3. Spotify sends the browser to `127.0.0.1`, which doesn't load (it's not the Pi): copy that page's address and
   paste it back into the setup page.

Why the copy/paste: Spotify only accepts `http` redirect URIs on a loopback address (no `http://home.local`),
and home.local has no HTTPS. PKCE means no client secret is stored: only the Client ID and the refresh token, in
`/var/lib/spotify/state.json` (mode 600, in the encrypted backup).

Needs Spotify Premium (the Web API refuses playback commands otherwise). A development-mode Spotify app only works
for accounts added to it in its dashboard (the owner's is). "Raspotify isn't in your Spotify devices": the account
has to have picked Raspotify once in a Spotify app so the API lists it; play then moves playback to it.

## Install / update

`./install.sh` on the Pi (see Deploying in the root `CLAUDE.md`). Standard library only, listens on
127.0.0.1:8085 (reached through nginx only). Logs: `journalctl -u spotify -f`.
