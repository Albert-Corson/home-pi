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
| `/reminders/` | Notebook: lists, recipes, Web Push notifications (`services/reminders`) | `127.0.0.1:8087` |
| `/pihole/` | Pi-hole admin | `127.0.0.1:8084` (loopback only) |
| `/spotify/` | Spotify page (Soloist's controls, `services/soloist/www`) | `/opt/soloist/www/` |
| `/_soloist/ws` | Spotify Soloist's WebSocket API (now playing, play/pause/skip) | `127.0.0.1:8086` |
| `/_shared/` | Shared look (`home.css`, `nav.js`, `swipe.js`), the shell (`shell.html`, `shell.js`), web-app manifest and icon (also on http) | `/opt/home/shared/` |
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
  its links would lead to https. Linked from the System page and the Notebook page (⚙).
- http and https are two **origins** for the browser: a web app added from http stays on http (no
  notifications), and storage/permissions don't carry over. To get notifications, re-add it from https.
- Pages build the WebSocket URL from `location.protocol` (`wss:` on https); never hard-code `http://`/`ws://`.

- **https://192.168.1.200** is the same web app with the same certificate, and the address the iPhones use, at home and
  away (`services/remote`): pages must never hard-code `home.local` in a URL.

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

- **`nav.js`** draws the bar, `<header class="home-nav">`: Home `/`, Light `/light/`, Spotify `/spotify/`,
  Bluetooth `/bluetooth/`, Vacuum `/vacuum/`, Notebook `/reminders/`, Pi-hole `/pihole/`, System `/system/`, the
  current one marked `aria-current="page"`. It's drawn in the **shell** (below), not in the pages: in a frame of
  the shell this script draws nothing. Top bar of text pills on a wide screen; **under 700 px wide a tab bar fixed
  at the bottom** (thumb reach), icon over a short label, 7 equal items that fit a 375 px phone (~53 px each; 8
  would cut "Bluetooth" and "Notebook" at 10 px): Pi-hole (`deskOnly` in `LINKS`) is left out there, and the
  System page links to it. Pi-hole is also `TOP`: never in a frame (its own UI has neither bar nor scripts), it
  takes the whole window. Apps don't draw a competing bar, and don't style bare `header`/`nav` elements.
- **`swipe.js`** is the page's side of the shell, which is why it's in `<head>` **without `defer`, after
  `home.css`**: it must run before the page's own scripts. Loaded at the top of the window (a page on its own) it
  sends the browser to the shell; in a frame of the shell it sets `html.in-shell`, makes `document.hidden` say
  hidden while the frame is off-screen, routes links and hands swipes to the shell (see Shell).
- A page opts an element out of swipes with `data-no-swipe`.
- **`home.css`**: light and dark (`prefers-color-scheme`), system font. Variables: `--bg`, `--surface`,
  `--surface-2`, `--border`, `--text`, `--text-muted`, `--accent`, `--ok`, `--warn`, `--err`, `--radius`, `--gap`,
  `--font`, `--nav-bottom` (see Safe areas). Base styles for `body`, `h1`–`h3`, `a`, `button`, `input`/`select`/`textarea`, `table`. Classes:
  `.card` (panel), `.grid` (responsive grid of cards), `button.primary`, `button.danger`, `.badge` with
  `.ok`/`.warn`/`.err` (status pills), `.muted`, `.row` (flex row with gap), `.switch`
  (`<label class="switch"><input type="checkbox"><span></span></label>`).
- Apps keep only their layout and app-specific CSS, with colours from the variables. Adding a page to the
  bar means editing `LINKS` in `nav.js`, a `location` in `home-apps.conf` and the path list of the `$home_shell`
  map in `nginx-home.conf`; its page follows the shell's rules below.
- Served with `Cache-Control: no-cache` (revalidated each load), so a change shows up at once.

## Shell: every page loaded, no reload between them

Since 2026-12-20, so swipes and tab taps never reload a page (the user's request: one continuous animation).
The apps stay separate documents (different backends, each with its own scripts and polling): the **shell**
(`shared/shell.html` + `shell.js`) is one document holding the bar and **one same-origin `<iframe>` per page of
the bar** (Pi-hole excluded). Switching pages = showing another frame; nothing is ever reloaded.

- **Entry, any URL**: a visit of a page of the bar at the top of the window gets the shell, at the page's own URL.
  Over **https** nginx serves `shell.html` directly (`$home_shell` map: `GET` + `Sec-Fetch-Dest: document` + a
  bar path; the frame's own request says `iframe` and gets the page). Browsers only send `Sec-Fetch-*` over https,
  so over **http** (guests) the page loads first and its `swipe.js` swallows the rest of the document
  (`<plaintext hidden>`: none of its scripts run) and replaces it with `/_shared/shell.html#<its URL>`; the shell
  puts that URL back with `history.replaceState`. One more load, http only. The same fallback covers a cached page
  served at the top. `shell.html` is `no-store` (a frame must never get it from the cache). `?noshell` (any
  scheme): the page on its own, with the bar as plain links and no swipe (debugging).
- **History**: each switch is a `pushState` of the page's URL, so reload, bookmarks and Home Screen shortcuts
  (made from the shell) open that page; back/forward (`popstate`) switch frames. A frame that navigates away on
  its own (a redirect out of its page) is reset and its URL opened in the whole window.
- **Links in a page** (`swipe.js`, one click handler, nothing per page): to a page of the bar → the shell
  switches (a sub-URL such as `/vacuum/?x` reloads that frame with it); `/setup/`, `/pihole/`, other sites and
  `spotify:` links → the whole window; `target=_blank`, `download`, in-page anchors and modified clicks untouched.
  Page scripts must not set `location` to another page (none does).
- **Loading**: the current page first, its two neighbours once it has loaded, then the others one by one
  (1.5 s, then every 400 ms). A frame's page is told it's hidden from the start (below), so it renders once
  and doesn't poll until shown. `document.title` follows the current frame.
- **Visibility** (the Pi is a Zero: hidden pages must not poll): in a frame, `swipe.js` redefines
  `document.hidden`/`visibilityState` as "the shell shows this frame AND the app is in the foreground", fires
  `visibilitychange` when that changes, and swallows the browser's own events that change nothing for the page.
  So **a page pauses on `document.hidden` and resumes on `visibilitychange`**, like for a background tab: no shell
  API to call. Shown at once when a swipe commits (it refreshes while sliding in), hidden when the slide ends.
- **Swipes** (touch screens): recognised in the current frame (a touch belongs to the document it started in),
  then driven by the shell (`homeShell.begin/move/end/cancel`). The current page's **content** moves inside its
  frame (body's children, like before; the frame stays put, so the touch's coordinates do too) and the
  neighbour's **frame** slides in beside it, 80 px of gutter between them holding the **library**: every page of
  the bar as a row (swipe count, icon) in the bar's order whichever way the swipe goes, the target outlined in
  accent (filled past the threshold), the current page raised with a dot, the others dimmed; above the current
  row = right swipes, below = left. Past 80 px (the library is all out, the next page starts to show) or a
  quick flick, it commits: bar, URL and visibility at once, then a 330 ms slide; else a 300 ms spring back, both
  `cubic-bezier(.22,.8,.3,1)`. No neighbour at an end: rubber band (a third of the travel), the library shows.
  Reduced motion: commits and spring-backs are instant. Left alone: the 24 px screen edges (iOS back gesture),
  fields, a margin around range sliders (24 px above/below, 12 px beside), anything that scrolls sideways itself,
  robovac's map and remote control, dialogs, `data-no-swipe`, vertical drags. A gesture is refused during a slide.
- **Desktop**: same shell, top bar, no swipes; clicks switch frames. A tap on the current tab scrolls its page
  to the top (the status bar tap doesn't reach a frame).
- **Notifications**: the shell takes `{type: "home-go", url}` from the service worker (`/sw.js`) and shows
  that page; a notification tap should post that to the open window instead of navigating it.

## Phone, desktop and web app

Every page must work from a 375 px phone to a desktop, and as a **web app**: the user opens home.local from a
home-screen shortcut on the iPhone and from a Safari "Add to Dock" app on the Mac, both without Safari's bars.
`home.css` and the head above handle what's common; each page's own layout must stay fluid (no fixed widths,
check at 375 px for horizontal overflow).

- **Manifest** (`manifest.webmanifest`, `display: standalone`, `scope: /`): no `start_url` on purpose, so a
  shortcut made from any page opens that page (the shell's URL is always the current page's). `name`/`short_name` "Home Pi": iOS takes the app's name from the
  manifest (not from `<title>` or `apple-mobile-web-app-title`), and "Home" is Apple's Home app's name: confusing in
  Settings → Notifications. The scope keeps every app of
  home.local inside the same web-app window. nginx serves it as `application/manifest+json` (Debian's
  `mime.types` lacks the type). Pi-hole's UI has none of this: opened from the web app it replaces the shell in
  the window, without the bar (back: edge swipe on iOS).
- **Icon**: `icon.svg` is the source; the PNGs are rendered from it (command in the file). A shortcut keeps the
  icon it was made with: re-add it to see a new one.
- **Safe areas** (`viewport-fit=cover`): handled by the shell. Its top bar pads for the status bar/notch, its
  `body` for the side notch and the home indicator; on a phone (bottom tab bar) its `body` pads for the status bar
  and the tab bar pads for the home indicator. The frames sit inside all that, so a page (`html.in-shell`) has no
  inset padding and `--nav-bottom` is `0px` there: the frame ends above the tab bar. Pages don't add the insets
  themselves; anything `position: fixed` at the bottom (toasts) uses
  `bottom: calc(20px + var(--nav-bottom, env(safe-area-inset-bottom)))`, which also works for a page on its own
  (`?noshell`: home indicator inset, plus the tab bar's height on a phone).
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
