// Top bar shared by every page on http://home.local. Served by the proxy at /_shared/nav.js;
// apps load it with <script src="/_shared/nav.js" defer></script> (contract: services/home/README.md).
(() => {
  const LINKS = [
    ["/", "Home"],
    ["/light/", "Light"],
    ["/spotify/", "Spotify"],
    ["/bluetooth/", "Bluetooth"],
    ["/vacuum/", "Vacuum"],
    ["/pihole/", "Pi-hole"],   // Pi-hole's own UI: it can't load this bar
    ["/system/", "System"],
  ];
  const path = location.pathname;
  // Longest matching prefix wins, so "/" is current only on the hub itself
  let current = null;
  for (const [href] of LINKS) {
    const hit = href === "/" ? path === "/" : path === href.slice(0, -1) || path.startsWith(href);
    if (hit && (!current || href.length > current.length)) current = href;
  }
  const nav = document.createElement("header");
  nav.className = "home-nav";
  for (const [href, label] of LINKS) {
    const a = document.createElement("a");
    a.href = href;
    a.textContent = label;
    if (href === current) a.setAttribute("aria-current", "page");
    nav.append(a);
  }
  const insert = () => {
    document.body.prepend(nav);
    // On a phone the bar scrolls sideways: show the current page's link
    const cur = nav.querySelector('[aria-current="page"]');
    if (cur && cur.offsetLeft + cur.offsetWidth > nav.clientWidth) nav.scrollLeft = cur.offsetLeft - 12;
  };
  if (document.body) insert(); else document.addEventListener("DOMContentLoaded", insert);
})();
