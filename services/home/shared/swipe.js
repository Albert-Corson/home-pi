// Swipe between the pages of http://home.local on a touch screen: left → next page of the bar, right → previous
// (order of the links /_shared/nav.js draws; Pi-hole is skipped: its UI has neither the bar nor this script, it
// would be a dead end). The page follows the finger, then slides off (and the next page loads) or springs back.
// Served by the proxy at /_shared/swipe.js; apps load it after nav.js (contract: services/home/README.md).
// A page opts an element out with data-no-swipe.
(() => {
  if (!matchMedia("(pointer: coarse)").matches) return;

  const SKIP = new Set(["/pihole/"]);
  const EDGE = 24;        // px from the screen's sides left to the system (iOS edge swipe = back)
  const LOCK = 10;        // px of movement before deciding horizontal (ours) or vertical (a scroll)
  const DISTANCE = 80;    // px of horizontal travel that commits
  const FLICK = 40;       // px enough for a fast flick (< 250 ms)
  const SLIDER_X = 12, SLIDER_Y = 24;   // margin around a range slider where a touch is the slider's (it's thin)
  const OUT_MS = 220, BACK_MS = 200;    // slide-off and spring-back durations
  // Where a horizontal drag already means something else
  const IGNORE = "input, select, textarea, [contenteditable], .home-nav, .mapbox, [data-rc], dialog, [data-no-swipe]";
  const still = matchMedia("(prefers-reduced-motion: reduce)");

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
  const nearSlider = (x, y) => [...document.querySelectorAll('input[type="range"]')].some(r => {
    const b = r.getBoundingClientRect();
    return b.width > 0 && x >= b.left - SLIDER_X && x <= b.right + SLIDER_X && y >= b.top - SLIDER_Y && y <= b.bottom + SLIDER_Y;
  });

  // Hint in the area the content uncovers: the page the swipe leads to
  const hint = document.createElement("div");
  hint.setAttribute("aria-hidden", "true");
  hint.style.cssText = "position:fixed;top:50%;left:0;z-index:200;display:flex;align-items:center;gap:6px;"
    + "padding:8px 14px;border-radius:999px;pointer-events:none;white-space:nowrap;"
    + "font:500 14px var(--font);color:var(--text);background:var(--surface);border:1px solid var(--border);"
    + "box-shadow:0 4px 16px rgba(0,0,0,.18);opacity:0;";
  const showHint = (target, dir, shift, progress) => {
    if (!hint.isConnected) document.body.append(hint);
    if (hint.dataset.href !== target.getAttribute("href")) {
      hint.dataset.href = target.getAttribute("href");
      const svg = target.querySelector("svg")?.cloneNode(true);
      if (svg) svg.style.cssText = "display:block;flex:none;width:20px;height:20px;fill:none;stroke:currentColor;"
        + "stroke-width:1.8;stroke-linecap:round;stroke-linejoin:round;";
      hint.replaceChildren(...(svg ? [svg] : []), target.textContent);
    }
    // Centred in the uncovered strip, kept on screen
    const w = hint.offsetWidth, gap = Math.abs(shift);
    const centre = dir > 0 ? innerWidth - gap / 2 : gap / 2;
    const x = Math.min(Math.max(centre - w / 2, 12), innerWidth - w - 12);
    hint.style.transform = `translate3d(${x}px,-50%,0)`;
    hint.style.opacity = Math.min(1, progress);
    hint.style.borderColor = progress >= 1 ? "var(--accent)" : "var(--border)";
    hint.style.color = progress >= 1 ? "var(--accent)" : "var(--text)";
  };
  const hideHint = () => { hint.style.opacity = 0; delete hint.dataset.href; };

  // What moves: body's children, not body itself (a transform on it would make the fixed tab bar and toasts
  // relative to it), nor the bar, the hint, or anything fixed
  const movable = () => [...document.body.children].filter(el => el !== hint
    && !el.matches(".home-nav, script, style, template, link") && getComputedStyle(el).position !== "fixed");
  let moved = [];
  const shiftTo = (x, ms) => {
    for (const el of moved) {
      el.style.transition = ms ? `transform ${ms}ms cubic-bezier(.2,.7,.3,1)` : "none";
      el.style.transform = x ? `translate3d(${x}px,0,0)` : "";
    }
  };
  const reset = () => {
    for (const el of moved) { el.style.transition = ""; el.style.transform = ""; el.style.willChange = ""; }
    moved = [];
    document.documentElement.style.overflowX = "";
    hideHint();
  };

  let g = null;           // gesture under way: {x, y, t, locked}
  let committed = null;   // {from, to}: bar links whose aria-current was swapped on commit
  let giveBack = 0;

  document.addEventListener("touchstart", e => {
    g = null;
    if (e.touches.length !== 1 || committed) return;
    const t = e.touches[0];
    if (t.clientX < EDGE || t.clientX > innerWidth - EDGE) return;
    if (e.target.closest(IGNORE) || scrollsX(e.target) || nearSlider(t.clientX, t.clientY)) return;
    if (moved.length) reset();   // a spring-back still running
    g = { x: t.clientX, y: t.clientY, t: Date.now(), locked: false };
  }, { passive: true });

  // Finger lifted short of the threshold, a second finger, a cancel: back to 0
  const abandon = () => {
    const wasLocked = g && g.locked;
    g = null;
    if (!wasLocked) return;
    hideHint();
    if (still.matches) { reset(); return; }
    shiftTo(0, BACK_MS);
    const els = moved;
    setTimeout(() => { if (moved === els && !g) reset(); }, BACK_MS + 50);
  };

  document.addEventListener("touchmove", e => {
    if (!g) return;
    if (e.touches.length !== 1) { abandon(); return; }
    const dx = e.touches[0].clientX - g.x, dy = e.touches[0].clientY - g.y;
    if (!g.locked) {
      if (Math.max(Math.abs(dx), Math.abs(dy)) < LOCK) {
        // iOS picks scroll-or-not on the first moves: a later preventDefault may come too late
        if (Math.abs(dx) > Math.abs(dy) && e.cancelable) e.preventDefault();
        return;
      }
      if (Math.abs(dy) >= Math.abs(dx)) { g = null; return; }   // a scroll: leave it alone
      if (String(getSelection()).length) { g = null; return; }   // the finger is selecting text
      g.locked = true;
      moved = movable();
      for (const el of moved) el.style.willChange = "transform";
      document.documentElement.style.overflowX = "hidden";   // content pushed off-screen mustn't widen the page
    }
    e.preventDefault();   // ours now: no vertical scroll meanwhile
    const dir = dx < 0 ? 1 : -1, target = neighbour(dir);
    const shift = target ? dx : dx / 3;   // rubber band at the ends
    shiftTo(shift, 0);
    if (target) showHint(target, dir, shift, Math.abs(dx) / DISTANCE); else hideHint();
  }, { passive: false });

  document.addEventListener("touchend", e => {
    if (!g || !g.locked) { g = null; return; }
    const dx = e.changedTouches[0].clientX - g.x, ms = Date.now() - g.t;
    const dir = dx < 0 ? 1 : -1, target = neighbour(dir);
    if (!target || !(Math.abs(dx) >= DISTANCE || (Math.abs(dx) >= FLICK && ms < 250))) { abandon(); return; }
    g = null;
    // Instant feedback in the bar, then load the page while this one slides away
    const from = document.querySelector('.home-nav a[aria-current="page"]');
    from?.removeAttribute("aria-current");
    target.setAttribute("aria-current", "page");
    committed = { from, to: target };
    showHint(target, dir, innerWidth, 1);
    if (!still.matches) shiftTo(-dir * innerWidth, OUT_MS);
    location.href = target.href;
    giveBack = setTimeout(restore, 8000);   // the page never came (Pi down…): give this one back
  }, { passive: true });

  document.addEventListener("touchcancel", abandon, { passive: true });
  // Back to this page from the next one (bfcache): put everything back
  const restore = () => {
    clearTimeout(giveBack);
    g = null;
    reset();
    if (committed) {
      committed.to.removeAttribute("aria-current");
      committed.from?.setAttribute("aria-current", "page");
      committed = null;
    }
  };
  addEventListener("pageshow", restore);
})();
