// Service worker of the home.local web app, served by nginx at https://home.local/sw.js (scope "/": every page)
// and registered by the Reminders page. It only handles Web Push: no caching, no fetch handler.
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

self.addEventListener("notificationclick", e => {
  e.notification.close();
  const url = new URL(e.notification.data?.url || "/reminders/", self.location.origin).href;
  e.waitUntil((async () => {
    // Top-level windows only (not pages in iframes); the URL may carry the list to show (#list=<id>)
    const wins = (await self.clients.matchAll({ type: "window", includeUncontrolled: true }))
      .filter(w => w.frameType !== "nested");
    const same = wins.find(w => w.url === url) || wins[0];
    if (same) {
      await same.focus();
      if (same.url !== url && "navigate" in same) await same.navigate(url).catch(() => {});
      return;
    }
    await self.clients.openWindow(url);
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
