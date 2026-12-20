# home.local — the Pi's web entry point

Every web app on the Pi is reached through one name, **home.local**, from any device on the LAN: over plain
**http://** for anyone (guests included, nothing to install), or **https://** on devices that trust our certificate
authority (set up once per device at **http://home.local/setup/**, see HTTPS below), which notifications need:

| Path | App | Behind it |
|---|---|---|
| `/` | Home page: the main controls of each app (`www/index.html`, static) | `/opt/home/www/` |
| `/system/` | Technical dashboard (Pi health, services, logs, restarts) | `127.0.0.1:8083` |
| `/light/` | WiZ light | `:8080` |
| `/bluetooth/` | Bluetooth receiver | `:8081` |
| `/vacuum/` | Roborock vacuum | `:8082` |
| `/reminders/` | Reminders, Web Push notifications (`services/reminders`) | `127.0.0.1:8087` |
| `/pihole/` | Pi-hole admin | `127.0.0.1:8084` (loopback only) |
| `/spotify/` | Spotify page (Soloist's controls, `services/soloist/www`) | `/opt/soloist/www/` |
| `/_soloist/ws` | Spotify Soloist's WebSocket API (now playing, play/pause/skip) | `127.0.0.1:8086` |
| `/_shared/` | Shared look (`home.css`, `nav.js`, `swipe.js`), web-app manifest and icon (also on http) | `/opt/home/shared/` |
| `/setup/` | Setup page: trust the CA (iOS profile, `.crt`), trust check `/setup/ok` (also on http) | `/opt/home/setup/` |
| `/sw.js` | The web app's service worker (Web Push), at the root to cover every page | `/opt/reminders/static/sw.js` |

- **nginx** (Debian package) on port 443 (HTTP/2) and 80, config `nginx-home.conf` → `/etc/nginx/sites-available/home`
  and `home-setup.conf` → `/etc/nginx/snippets/` (what both ports serve; Debian's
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

## HTTPS (own certificate authority)

Since 2026-12-20, for Web Push (iOS only delivers it to a web app from a secure origin). Free and local: no
public domain, no Let's Encrypt; each device trusts our CA once.

- `tls.sh` (→ `/usr/local/sbin/home-tls`, run by `install.sh` and monthly by `home-tls-renew.timer`): the CA
  **"Home Pi CA"** (EC P-256, 10 years, `/etc/home-ca/`, key root-only) and home.local's certificate (EC P-256,
  SAN `home.local` + `192.168.1.200`, **800 days**: iOS refuses more than 825 for a user-trusted CA;
  `/etc/nginx/home-tls/`), re-issued and nginx reloaded when under 60 days remain. It also writes the CA as
  `home-pi-ca.crt` and the iOS profile `home-pi.mobileconfig` (`com.apple.security.root`, unsigned, so iOS shows
  it "Not Verified": expected) into `/opt/home/setup/`.
- **The CA is state**: in `secrets.tar.age`, restored before `install.sh` on a rebuild. A new CA = every
  device must go through the setup page again (and re-add its web app).
- **Both ports serve the whole web app** (`home-apps.conf`, included by both servers): the user's choice, so a
  guest can use the light & co. over http without installing anything. Only notifications need https (Web Push
  needs a secure context). Port 443 adds `/setup/ok` (the trust check). No redirect to https: a device that trusts
  the CA uses its https web app, others stay on http. (A first version, 2026-12-20, redirected http to https.)
- **Setup page** (`setup/index.html`): profile and `.crt` buttons, the exact iOS/macOS menu steps, and a live check
  (a `no-cors` fetch of `https://<host>/setup/ok` only succeeds once the device trusts the CA). No nav bar on it:
  its links would lead to https. Linked from the System page and the Reminders page.
- http and https are two **origins** for the browser: a web app added from http stays on http (no
  notifications), and storage/permissions don't carry over. To get notifications, re-add it from https.
- Pages build the WebSocket URL from `location.protocol` (`wss:` on https); never hard-code `http://`/`ws://`.

## Rules for an app behind the proxy

nginx strips the prefix: the app at `/light/` receives `/` and `/api/x`. So in its pages:

- **Relative URLs only**: `fetch("api/x")`, `src="img/a.png"`, never `/api/x`. Server-side redirects must be
  relative too. The page itself is served at `/<prefix>/` (nginx redirects `/<prefix>` to it).
- Nothing else is needed server-side (no prefix setting). nginx terminates HTTPS and talks plain HTTP to the
  app (`X-Forwarded-Proto: https`). WebSockets need the `Upgrade` headers in the app's `location` (see
  `/_soloist/ws`) and a URL built from `location.protocol`.

## Shared look (contract)

Each app's `<head>` includes:

```html
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="theme-color" content="#f4f5f7" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#121418" media="(prefers-color-scheme: dark)">
<link rel="manifest" href="/_shared/manifest.webmanifest">
<link rel="apple-touch-icon" href="/_shared/icon-180.png">
<link rel="icon" href="/_shared/icon.svg">
<link rel="stylesheet" href="/_shared/home.css">
<script src="/_shared/nav.js" defer></script>
<script src="/_shared/swipe.js"></script>
```

(absolute paths on purpose: served at the root by the proxy, whatever the app's prefix).

- **`nav.js`** inserts a `<header class="home-nav">` at the top of `<body>`: Home `/`, Light `/light/`,
  Spotify `/spotify/`, Bluetooth `/bluetooth/`, Vacuum `/vacuum/`, Reminders `/reminders/`, Pi-hole `/pihole/`,
  System `/system/`, the current one marked
  `aria-current="page"`. Sticky bar of text pills at the top; **under 700 px wide it's a tab bar fixed at the
  bottom** (thumb reach), icon over a short label, 7 equal items that fit a 375 px phone (~53 px each; 8 would
  cut "Reminders" and "Bluetooth" at 10 px): Pi-hole (`deskOnly` in `LINKS`) is left out there, and the System
  page links to it. Apps don't draw a
  competing bar, and don't style bare `header`/`nav` elements.
  Pi-hole's own UI can't load it: it only gets the link.
- **`swipe.js`** (touch screens only): a horizontal swipe goes to the next (left) or previous (right) page of
  the bar, without wrapping; Pi-hole is skipped (dead end: no bar, no swipe there). The page follows the finger
  and fades a little (rubber band at the ends), uncovering a **library**: in the strip the page leaves, never over it,
  every page of the bar stacked top to bottom in the bar's order as horizontal rows (swipe count, icon, name),
  whichever way the swipe goes, so it's the same map each time. The target stands out most (accent outline, filled
  past the threshold), then the current page (raised, a dot instead of a count), the others dimmed; the count is
  how many swipes away a page is, its direction given by the column (above the current page = swipe right, below =
  swipe left). At an end there's no target: the rubber band shows a bit of the column, current page lit. The column
  rides with the page's edge, rows flush against it with the count nearest, so the target's count and icon are out
  by the 80 px threshold (its name is cut until then); once the column is all out it docks 16 px from the screen's side and stops moving, so the
  rows are still while the page slides off. It's a fixed layer under the bars, clipped with `clip-path: inset()`
  to exactly the uncovered strip on every frame (whatever is stacked above what, it can't cover the page), animated with the same curve as the
  page. Past 80 px or a quick flick the page slides off (330 ms, the whole library showing) while the next page
  loads, else it springs back (300 ms, the library covered again); the new page's content slides in from that
  side and fades in (340 ms). The direction is handed
  over in `sessionStorage` (ignored after 5 s), and the entrance must be in place before the first paint: that's
  why **this script is in `<head>` without `defer`, after `home.css`** (its CSS is in `home.css`, under
  `html[data-swipe-in]`, removed once done) and must not need `<body>` at load. Reduced motion: no slides (the library still follows the finger).
  It moves `body`'s children, never `body` itself (a transform there would make the fixed tab bar and toasts
  relative to it); the entrance skips the bar, `#toast` and dialogs. Left alone: the 24 px screen edges
  (iOS back gesture), fields, a margin around range sliders (24 px above/below, 12 px beside: they're thin),
  anything that scrolls sideways itself, robovac's map and remote control, vertical drags. A page opts an element
  out with `data-no-swipe`.
- **`home.css`**: light and dark (`prefers-color-scheme`), system font. Variables: `--bg`, `--surface`,
  `--surface-2`, `--border`, `--text`, `--text-muted`, `--accent`, `--ok`, `--warn`, `--err`, `--radius`, `--gap`,
  `--font`, `--nav-bottom` (see Safe areas). Base styles for `body`, `h1`–`h3`, `a`, `button`, `input`/`select`/`textarea`, `table`. Classes:
  `.card` (panel), `.grid` (responsive grid of cards), `button.primary`, `button.danger`, `.badge` with
  `.ok`/`.warn`/`.err` (status pills), `.muted`, `.row` (flex row with gap), `.switch`
  (`<label class="switch"><input type="checkbox"><span></span></label>`).
- Apps keep only their layout and app-specific CSS, with colours from the variables. Adding a page to the
  bar means editing `LINKS` in `nav.js` and a `location` in `nginx-home.conf`.
- Served with `Cache-Control: no-cache` (revalidated each load), so a change shows up at once.

## Phone, desktop and web app

Every page must work from a 375 px phone to a desktop, and as a **web app**: the user opens home.local from a
home-screen shortcut on the iPhone and from a Safari "Add to Dock" app on the Mac, both without Safari's bars.
`home.css` and the head above handle what's common; each page's own layout must stay fluid (no fixed widths,
check at 375 px for horizontal overflow).

- **Manifest** (`manifest.webmanifest`, `display: standalone`, `scope: /`): no `start_url` on purpose, so a
  shortcut made from any page opens that page. `name`/`short_name` "Home Pi": iOS takes the app's name from the
  manifest (not from `<title>` or `apple-mobile-web-app-title`), and "Home" is Apple's Home app's name, which made
  ours impossible to find in Settings → Notifications. The scope keeps every app of
  home.local inside the same web-app window. nginx serves it as `application/manifest+json` (Debian's
  `mime.types` lacks the type). Pi-hole's UI has none of this: opened from the web app it stays in the window,
  without the top bar (back: edge swipe on iOS).
- **Icon**: `icon.svg` is the source; the PNGs are rendered from it (command in the file). A shortcut keeps the
  icon it was made with: re-add it to see a new one.
- **Safe areas** (`viewport-fit=cover`): the top bar pads for the status bar/notch, `body` for the side notch
  and the home indicator; on a phone (bottom tab bar) `body` pads for the status bar and the tab bar pads for
  the home indicator, and `body` keeps room for the tab bar. Pages don't add the insets again; anything
  `position: fixed` at the bottom (toasts) uses `bottom: calc(20px + var(--nav-bottom, env(safe-area-inset-bottom)))`:
  `--nav-bottom` is the home indicator inset, plus the tab bar's height on a phone.
- **Touch**: fields are 16 px on touch screens (iOS zooms into smaller ones on focus), hover effects only apply
  where there's a mouse (`@media (hover: hover)`, else they stick after a tap), `:active` gives tap feedback.
  Apps follow the same rule for their own `:hover` styles.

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
