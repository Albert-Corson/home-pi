// Bar shared by every page of home.local: top bar on a desktop, bottom tab bar on a phone (home.css).
// Served by the proxy at /_shared/nav.js; apps load it with <script src="/_shared/nav.js" defer></script>
// (contract: services/home/README.md). The bar lives in the shell (/_shared/shell.html, shell.js), which keeps
// every page loaded in a frame: inside a frame this script draws nothing. A page loaded on its own (?noshell)
// still gets the bar, as plain links.
(() => {
  // [href, label, icon, deskOnly]: icon = inner SVG of a 24×24 stroke icon, shown only in the phone's tab bar.
  // deskOnly: left out of the phone's tab bar (8 items don't fit 375 px legibly; on a phone, Pi-hole is linked
  // from the System page)
  const LINKS = [
    ["/", "Home", '<path d="M3 10.5 12 3l9 7.5"/><path d="M5.5 9v11.5h13V9"/><path d="M10 20.5V15h4v5.5"/>'],
    ["/light/", "Light", '<path d="M9 18h6"/><path d="M10 21.5h4"/><path d="M12 2.5a6.5 6.5 0 0 0-3.8 11.8c.5.4.8 1 .8 1.6v.1h6v-.1c0-.6.3-1.2.8-1.6A6.5 6.5 0 0 0 12 2.5z"/>'],
    ["/spotify/", "Spotify", '<path d="M9 18V5l11-2v13"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>'],
    ["/bluetooth/", "Bluetooth", '<path d="m7 7 10 10-5 5V2l5 5L7 17"/>'],
    ["/vacuum/", "Vacuum", '<circle cx="12" cy="12" r="9"/><path d="M4.5 9h15"/><circle cx="12" cy="14.5" r="2"/>'],
    ["/reminders/", "Notebook", '<path d="M6 3h11a1 1 0 0 1 1 1v16a1 1 0 0 1-1 1H6z"/><path d="M9 3v18"/><path d="M12 8h3"/><path d="M12 12h3"/>'],
    ["/pihole/", "Pi-hole", '<path d="M12 21.5s7.5-3.5 7.5-9.5V5.5L12 2.5l-7.5 3V12c0 6 7.5 9.5 7.5 9.5z"/><path d="m9 12 2 2 4-4"/>', true],   // Pi-hole's own UI: it can't load this bar
    ["/system/", "System", '<path d="M21.5 12h-4l-3 8.5-5-17-3 8.5h-4"/>'],
  ];
  // Opened in the whole window, never in a frame of the shell (and skipped by swipes): Pi-hole's own UI has
  // neither the bar nor swipe.js, it would be a dead end
  const TOP = new Set(["/pihole/"]);
  // Page of the bar a path belongs to: longest matching prefix, so "/" is only the hub itself
  const match = path => {
    let best = null;
    for (const [href] of LINKS) {
      const hit = href === "/" ? path === "/" : path === href.slice(0, -1) || path.startsWith(href);
      if (hit && (!best || href.length > best.length)) best = href;
    }
    return best;
  };
  window.homeNav = { match, top: href => TOP.has(href) };

  let framed = false;
  try { framed = window.top !== window && !!parent.homeShell; } catch { /* another origin's frame */ }
  // In a frame of the shell (its bar is the shell's), or on the way to the shell (swipe.js): no bar here
  if (framed || "toShell" in document.documentElement.dataset) return;

  const current = match(location.pathname);
  const nav = document.createElement("header");
  nav.className = "home-nav";
  for (const [href, label, icon, deskOnly] of LINKS) {
    const a = document.createElement("a");
    a.href = href;
    if (deskOnly) a.className = "desk-only";
    if (TOP.has(href)) a.dataset.top = "";
    a.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${icon}</svg><span>${label}</span>`;
    if (href === current) a.setAttribute("aria-current", "page");
    nav.append(a);
  }
  const insert = () => {
    document.body.prepend(nav);
    // Narrow window where the top bar scrolls sideways: show the current page's link
    const cur = nav.querySelector('[aria-current="page"]');
    if (cur && cur.offsetLeft + cur.offsetWidth > nav.clientWidth) nav.scrollLeft = cur.offsetLeft - 12;
  };
  if (document.body) insert(); else document.addEventListener("DOMContentLoaded", insert);
})();
