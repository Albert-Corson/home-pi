// Swipe between the pages of http://home.local on a touch screen: left → next page of the bar, right → previous
// (order of the links /_shared/nav.js draws; Pi-hole is skipped: its UI has neither the bar nor this script, it
// would be a dead end). Served by the proxy at /_shared/swipe.js; apps load it after nav.js (contract:
// services/home/README.md). A page opts an element out with data-no-swipe.
(() => {
  if (!matchMedia("(pointer: coarse)").matches) return;

  const SKIP = new Set(["/pihole/"]);
  const EDGE = 24;        // px from the screen's sides left to the system (iOS edge swipe = back)
  const DISTANCE = 80;    // px of horizontal travel that commits
  const FLICK = 40;       // px enough for a fast flick (< 250 ms)
  // Where a horizontal drag already means something else
  const IGNORE = "input, select, textarea, [contenteditable], .home-nav, .mapbox, [data-rc], dialog, [data-no-swipe]";

  const pages = () => [...document.querySelectorAll(".home-nav a")].filter(a => !SKIP.has(a.getAttribute("href")));
  const neighbour = dir => {
    const list = pages();
    const i = list.findIndex(a => a.getAttribute("aria-current") === "page");
    return i < 0 ? null : list[i + dir] || null;   // no wrap-around: the ends stop
  };
  // An ancestor that scrolls sideways itself (tables, logs, sub-tabs…) keeps the gesture
  const scrollsX = el => {
    for (; el && el !== document.body; el = el.parentElement) {
      if (el.scrollWidth > el.clientWidth + 1 && /auto|scroll/.test(getComputedStyle(el).overflowX)) return true;
    }
    return false;
  };

  // Hint shown while dragging: the name of the page the swipe leads to
  const hint = document.createElement("div");
  hint.setAttribute("aria-hidden", "true");
  hint.style.cssText = "position:fixed;top:50%;z-index:200;padding:8px 14px;border-radius:999px;pointer-events:none;"
    + "font:500 14px var(--font);color:var(--text);background:var(--surface);border:1px solid var(--border);"
    + "box-shadow:0 4px 16px rgba(0,0,0,.18);opacity:0;transform:translateY(-50%);transition:opacity .1s;";
  const showHint = (target, dir, progress) => {
    if (!hint.isConnected) document.body.append(hint);
    hint.textContent = dir > 0 ? `${target.textContent} ›` : `‹ ${target.textContent}`;
    hint.style.left = dir > 0 ? "" : "12px";
    hint.style.right = dir > 0 ? "12px" : "";
    hint.style.opacity = Math.min(1, progress);
    hint.style.borderColor = progress >= 1 ? "var(--accent)" : "var(--border)";
  };
  const hideHint = () => { hint.style.opacity = 0; };

  let start = null;   // {x, y, t} while a candidate gesture is under way
  document.addEventListener("touchstart", e => {
    start = null;
    if (e.touches.length !== 1) return;
    const t = e.touches[0];
    if (t.clientX < EDGE || t.clientX > innerWidth - EDGE) return;
    if (e.target.closest(IGNORE) || scrollsX(e.target)) return;
    start = { x: t.clientX, y: t.clientY, t: Date.now() };
  }, { passive: true });

  document.addEventListener("touchmove", e => {
    if (!start) return;
    if (e.touches.length !== 1) { start = null; hideHint(); return; }
    const dx = e.touches[0].clientX - start.x, dy = e.touches[0].clientY - start.y;
    if (Math.abs(dy) > 30 && Math.abs(dy) > Math.abs(dx)) { start = null; hideHint(); return; }   // a scroll
    const target = Math.abs(dx) > 12 && neighbour(dx < 0 ? 1 : -1);
    if (target) showHint(target, dx < 0 ? 1 : -1, Math.abs(dx) / DISTANCE); else hideHint();
  }, { passive: true });

  document.addEventListener("touchend", e => {
    if (!start) return;
    const t = e.changedTouches[0];
    const dx = t.clientX - start.x, dy = t.clientY - start.y, ms = Date.now() - start.t;
    start = null;
    hideHint();
    const horizontal = Math.abs(dx) > 1.5 * Math.abs(dy);
    if (!horizontal || !(Math.abs(dx) >= DISTANCE || (Math.abs(dx) >= FLICK && ms < 250))) return;
    if (getSelection && String(getSelection()).length) return;   // the finger was selecting text
    const target = neighbour(dx < 0 ? 1 : -1);
    if (!target) return;
    document.body.style.transition = "opacity .12s";
    document.body.style.opacity = ".5";
    location.href = target.href;
  }, { passive: true });

  document.addEventListener("touchcancel", () => { start = null; hideHint(); }, { passive: true });
  // Back from the next page (bfcache): undo the fade
  addEventListener("pageshow", () => { document.body.style.opacity = ""; hideHint(); });
})();
