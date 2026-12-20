// Service worker of the home.local web app, served by nginx at https://home.local/sw.js (scope "/": every page)
// and registered by the Notebook page (/reminders/). It only handles Web Push: no caching, no fetch handler.
// iOS requires every push to show a notification (no silent push), so "push" always shows one.

self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", e => e.waitUntil(self.clients.claim()));

self.addEventListener("push", e => {
  let m = {};
  try { m = e.data ? e.data.json() : {}; } catch { m = { body: e.data && e.data.text() }; }
  e.waitUntil(self.registration.showNotification(m.title || "Home", {
    body: m.body || "",
    tag: m.tag || undefined,
    icon: "/_shared/icon-180.png",
    badge: "/_shared/icon-180.png",
    data: { url: m.url || "/reminders/" },
  }));
});

// A tap opens the notification's URL: a list (/reminders/#list=<id>), a recipe (/reminders/#recipe=<id>) or any
// page (/api/notify). Pages live in same-origin frames of the home.local shell, and frames are clients too: only
// top-level windows are used. The shell switches page on a {type: "home-go", url} message, without a reload;
// a window not running the shell (/pihole/, /setup/) is navigated instead.
self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || "/reminders/", self.location.origin).href;
  e.waitUntil((async () => {
    const wins = (await self.clients.matchAll({ type: "window", includeUncontrolled: true }))
      .filter(w => w.frameType !== "nested");
    const win = wins.find(w => w.focused) || wins[0];
    if (!win) { await self.clients.openWindow(url); return; }
    await win.focus().catch(() => {});
    const path = new URL(win.url).pathname;
    if (/^\/(pihole|setup)\//.test(path)) {
      if ("navigate" in win) await win.navigate(url).catch(() => self.clients.openWindow(url));
      else await self.clients.openWindow(url);
      return;
    }
    win.postMessage({ type: "home-go", url });
  })());
});

// The push service renewed the subscription: tell the Pi, keeping this device's name
self.addEventListener("pushsubscriptionchange", e => {
  e.waitUntil((async () => {
    const key = e.oldSubscription?.options?.applicationServerKey;
    const sub = e.newSubscription || (key && await self.registration.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: key }));
    if (!sub) return;
    await fetch("/reminders/api/subscribe", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ subscription: sub.toJSON(), old_endpoint: e.oldSubscription?.endpoint }),
    });
  })());
});
