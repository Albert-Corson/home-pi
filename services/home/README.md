# home.local — the Pi's web entry point

Every web app on the Pi is reached through one name, **http://home.local**, from any device on the LAN:

| Path | App | Behind it |
|---|---|---|
| `/` | Home page: the main controls of each app (`www/index.html`, static) | `/opt/home/www/` |
| `/system/` | Technical dashboard (Pi health, services, logs, restarts) | `127.0.0.1:8083` |
| `/light/` | WiZ light | `:8080` |
| `/bluetooth/` | Bluetooth receiver | `:8081` |
| `/vacuum/` | Roborock vacuum | `:8082` |
| `/pihole/` | Pi-hole admin | `127.0.0.1:8084` (loopback only) |
| `/spotify/` | Spotify page (Soloist's controls, `services/soloist/www`) | `/opt/soloist/www/` |
| `/_soloist/ws` | Spotify Soloist's WebSocket API (now playing, play/pause/skip) | `127.0.0.1:8086` |
| `/_shared/` | Shared look (`home.css`, `nav.js`) | `/opt/home/shared/` |

- **nginx** (Debian package) on port 80, config `nginx-home.conf` → `/etc/nginx/sites-available/home` (Debian's
  default site is disabled), `MemoryMax` drop-in `nginx-limits.conf`. Install/update: `./install.sh` (see
  Deploying in the root `CLAUDE.md`); run the dashboard's installer first, it frees port 80.
- **Home page** (`www/index.html`): one card per app with its core actions (light on/off and brightness,
  Spotify now playing and play/pause/skip through Soloist's WebSocket `/_soloist/ws`,
  Bluetooth status and pairing, vacuum clean/pause/dock and Roborock routines), calling each app's own API through
  its prefix (`/light/api/…`). No backend of its own: when an app's API changes, check this page too.
- **Name**: `home-mdns` publishes `home.local` over mDNS (Apple devices only resolve `.local` that way), and the
  installer puts `home.local` in Pi-hole's `dns.hosts` for the others. `pihole.local` stays the Pi's hostname (SSH).
- The installer also removes what came before (2026-12-19): the `*-mdns` units and Pi-hole records of
  `light.local`, `bluetooth.local`, `vacuum.local`, `pidash.local`.

## Rules for an app behind the proxy

nginx strips the prefix: the app at `/light/` receives `/` and `/api/x`. So in its pages:

- **Relative URLs only**: `fetch("api/x")`, `src="img/a.png"`, never `/api/x`. Server-side redirects must be
  relative too. The page itself is served at `/<prefix>/` (nginx redirects `/<prefix>` to it).
- Nothing else is needed server-side (no prefix setting). No websockets today; add the `Upgrade` headers to
  the app's `location` if one ever needs them.

## Shared look (contract)

Each app's `<head>` includes:

```html
<link rel="stylesheet" href="/_shared/home.css">
<script src="/_shared/nav.js" defer></script>
```

(absolute paths on purpose: served at the root by the proxy, whatever the app's prefix).

- **`nav.js`** inserts a `<header class="home-nav">` at the top of `<body>`: Home `/`, Light `/light/`,
  Spotify `/spotify/`, Bluetooth `/bluetooth/`, Vacuum `/vacuum/`, Pi-hole `/pihole/`, System `/system/`, the current one marked
  `aria-current="page"`. Apps don't draw a competing top bar, and don't style bare `header`/`nav` elements.
  Pi-hole's own UI can't load it: it only gets the link.
- **`home.css`**: light and dark (`prefers-color-scheme`), system font. Variables: `--bg`, `--surface`,
  `--surface-2`, `--border`, `--text`, `--text-muted`, `--accent`, `--ok`, `--warn`, `--err`, `--radius`, `--gap`,
  `--font`. Base styles for `body`, `h1`–`h3`, `a`, `button`, `input`/`select`/`textarea`, `table`. Classes:
  `.card` (panel), `.grid` (responsive grid of cards), `button.primary`, `button.danger`, `.badge` with
  `.ok`/`.warn`/`.err` (status pills), `.muted`, `.row` (flex row with gap), `.switch`
  (`<label class="switch"><input type="checkbox"><span></span></label>`).
- Apps keep only their layout and app-specific CSS, with colours from the variables. Adding a page to the
  bar means editing `LINKS` in `nav.js` and a `location` in `nginx-home.conf`.
- Served with `Cache-Control: no-cache` (revalidated each load), so a change shows up at once.

## Pi-hole behind `/pihole/`

`webserver.paths.prefix = "/pihole"` makes Pi-hole's pages link to `/pihole/…`; FTL still serves them without
the prefix, and nginx strips it (`proxy_redirect` adds it back to FTL's own redirects, which lack it). Its web
server listens on loopback only (`127.0.0.1:8084`, `[::1]:8084`; no more HTTPS on 443): without the prefix its
pages would be broken anyway.

Gotcha: FTL advertises its API to the `pihole` CLI with the prefix (`http://127.0.0.1:8084/pihole/api/`),
which FTL itself doesn't serve. So **CLI commands that go through the API fail** (confirmed on the 2026-12-19 deploy) ("API not available";
read from FTL 6.4.1's source, not tried):
`pihole enable|disable`, `pihole allow|deny|…` (list edits), `pihole -q`, `pihole arpflush`. Use the web UI,
or `sudo pihole-FTL --config …` for settings. `pihole -g`, `pihole setpassword`, `pihole-FTL --teleporter`
are not affected.
