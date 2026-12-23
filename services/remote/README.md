# remote — home.local away from home

The household's iPhones open the web app from anywhere, through a **WireGuard** tunnel straight to the Pi
(`wg-quick@wg0`, UDP 51820). Same address everywhere: **https://192.168.1.200** (already in home.local's certificate).
At home the phone goes there directly, away from home the WireGuard app brings the tunnel up by itself.

- **Why not https://home.local**: iOS only resolves `.local` on the local network, never through a VPN.
- **What is exposed**: one UDP port on the B-box. WireGuard doesn't answer anyone without a known key, so a scan sees
  nothing. nginx and the apps, which have no password, are never reachable from the internet.
- **What a phone can reach** (`wg0.nft`): ports 80 and 443 of the Pi, and ping. No SSH, no app's own port, nothing else in
  the house. Only traffic to 192.168.1.200 enters the tunnel; the rest of the phone's internet is untouched.
- **Phones**: `sudo home-remote add|remove|list` on the Pi. A phone's private key exists only in its QR code. A lost phone:
  `remove`, it is cut off at once.
- **State**: `/etc/wireguard/wg0.key`, `/etc/wireguard/peers.conf`, `/etc/home-remote.conf` (in `secrets.tar.age`).

## Choice (2026-12-23)

Need: the iPhones only. The user's Mac is managed by their employer, whose DNS filter blocks tailscale.com: remote
access from it is out of scope, and not to be worked around.

| Option | Verdict |
|---|---|
| **WireGuard on the Pi** | Chosen: in the kernel (almost no RAM, the Pi's scarcest resource), free, no account or third party, rebuilt from this repo, same address at home and away. Cost: one port on the B-box, and the house's IP has to be known |
| Tailscale | **Plan B** if the B-box can't forward a port: opens none. But a daemon in RAM all the time, an account per person, and a third party that decides who gets in |
| Cloudflare Tunnel + Access | No VPN app, but a domain to pay for, a public login page in front of the light and the vacuum, and Cloudflare sees the traffic in clear |
| Forwarding 443 to nginx | Never: the apps have no password |

**The house's address**: the user wants a fixed public IPv4 (2026-12-23), so the phones hold the address itself, no dynamic
DNS. As nothing proves the box's address never changes (step 2 below), `pi-check` compares it every 5 minutes with the
current one (asked to Cloudflare's DNS); on a change, the household gets the new address as a notification, to type into the
WireGuard app. If that happens more than once or twice a year, add a dynamic DNS name instead.

## First deployment (at home)

Prepared away from home on 2026-12-23. Only `home-remote` was tested, with a fake `wg`: the tunnel, its firewall and
the installer have never run. Replace this section with what was found once it's done.

1. **Notifications on the address, before anything else.** On one iPhone, open https://192.168.1.200 in Safari (no warning:
   the CA is already trusted, else http://192.168.1.200/setup/), Share → Add to Home Screen, open it, Notebook → ⚙ →
   Enable notifications → Send a test. Web Push from an IP address is **not confirmed on iOS**. If it fails: keep the
   https://home.local app for notifications (they arrive everywhere, only the tap needs home) and use this one away.
2. **Fixed public IPv4**, before the port and the phones, since it can change the address and restart the box:
   - The user, in the Bouygues account: Mon offre → Ajouter des options → Pratique → **"Adresse IP Dédiée"**. Path and name
     come from customers' forum posts of 2022, and the June 2026 price guide doesn't mention any IP option: it may be gone,
     or only shown to customers whose IPv4 is shared. Not there: ask support (1064) for a "dedicated, fixed IPv4, all ports",
     and whether it is guaranteed not to change ("dédiée" = not shared, which isn't the same as fixed).
   - Then compare the public IPv4 shown by the box (mabbox.bytel.fr) with the one the internet sees:
     `ssh pihole.local dig -4 +short ch txt whoami.cloudflare @1.1.1.1` (must print an IP: `pi-check` uses the same query
     and skips its check when it gets no answer; not yet tried from the Pi, it failed on the Mac's filtered DNS).
   - Own IPv4: public port 51820. Still shared (MAP-T: the customer only gets a range of ports, 57345–65535 for one):
     a public port inside the range. Neither works: plan B.
   - Write here what Bouygues answered (fixed or not, price).
3. **Deploy**: put today's date in `docs/pi-changes.md` (DATE-OF-DEPLOY), merge the branch `remote-access` into `master` and
   delete it, then `/deploy` in this order: `services/home` (its mDNS fix must precede wg0; nginx restarts), `services/remote`,
   `services/dashboard`, `services/healthcheck`.
4. **B-box**: port forwarding (NAT/PAT), protocol **UDP**, public port from step 2 → 192.168.1.200, port **51820**.
5. `ssh pihole.local sudo home-remote endpoint <public IP>:<public port>`
6. **Each iPhone**: install the "WireGuard" app (App Store). The user runs this in their own terminal, since the code is a
   secret (never through Claude): `ssh -t pihole.local sudo home-remote add albert-iphone`. In the app: + → Create from QR code.
   Then edit the tunnel, **On-Demand Activation**: Cellular on, Wi-Fi on, SSIDs → *Except these SSIDs* → the home
   Wi-Fi, exact name (`Lakaz mama feat. WiFi`, plus the 5 GHz one if its name differs).
7. **Check**, Wi-Fi off on the iPhone: the app loads, the light switches, Spotify's card is live (WebSocket);
   `home-remote list` shows the connection. http://192.168.1.200:8080 must **not** open. Back on the home Wi-Fi: the
   VPN goes off by itself, the app still loads.
8. `pi-check` OK, then `./system/backup.sh`, commit, and check Spotify Connect still shows "Raspotify".
9. Replace each phone's old home.local app with the new one; remove the old entry in Notebook → ⚙ → devices.

## Gotchas

- **Tunnel on while at home**: the phone calls the house's public address from inside, which the B-box may not
  loop back; the page then doesn't load. Hence the SSID exception.
- iOS runs one VPN at a time: another VPN on the phone replaces this one.
- No connection: `sudo wg show wg0` on the Pi. No handshake = nothing valid arrives: B-box rule, wrong
  public IP/port, or a Wi-Fi that blocks UDP (try cellular). Handshake but no page: `sudo nft list table inet home_remote`, nginx.
- Many homes also use 192.168.1.x: on such a Wi-Fi the tunnel's route to 192.168.1.200 is the more specific one and should win.
  Not tested.
