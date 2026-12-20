// Swipe between the pages of https://home.local on a touch screen: left → next page of the bar, right → previous
// (order of the links /_shared/nav.js draws; Pi-hole is skipped: its UI has neither the bar nor this script, it
// would be a dead end). The page follows the finger and fades a little, uncovering a library behind it: every
// page of the bar, stacked top to bottom in the bar's order as horizontal rows (how many swipes away, icon, name),
// the swipe's target standing out most, then this page; then it slides off (and the next page loads) or springs
// back. The next page slides in from the side the gesture leads to.
// Served by the proxy at /_shared/swipe.js; apps load it in <head> WITHOUT defer, after home.css: the entrance
// must be set up before the first paint (contract: services/home/README.md). Nothing here may need <body> at load.
// A page opts an element out with data-no-swipe. Styles of the library and of the entrance: home.css.
(() => {
  if (!matchMedia("(pointer: coarse)").matches) return;

  const SKIP = new Set(["/pihole/"]);
  const EDGE = 24;        // px from the screen's sides left to the system (iOS edge swipe = back)
  const LOCK = 10;        // px of movement before deciding horizontal (ours) or vertical (a scroll)
  const DISTANCE = 80;    // px of horizontal travel that commits (the target's count and icon are in view by then)
  const DOCK = 16;        // px between the library's column and the screen's side once it's all out
  const FLICK = 40;       // px enough for a fast flick (< 250 ms)
  const SLIDER_X = 12, SLIDER_Y = 24;   // margin around a range slider where a touch is the slider's (it's thin)
  const OUT_MS = 330, BACK_MS = 300;    // slide-off and spring-back (the entrance: home.css, 340 ms)
  const EASE = "cubic-bezier(.22,.8,.3,1)";   // iOS-like ease-out
  const FADE = 0.4;       // the content's opacity loses this much at the threshold
  const KEY = "home-swipe", FRESH = 5000;     // sessionStorage: direction for the next page's entrance
  // Where a horizontal drag already means something else
  const IGNORE = "input, select, textarea, [contenteditable], .home-nav, .mapbox, [data-rc], dialog, [data-no-swipe]";
  const still = matchMedia("(prefers-reduced-motion: reduce)");
  const root = document.documentElement;

  // ---- Entrance: arrived here by a swipe? html[data-swipe-in] animates body's children in (home.css) ----
  let entering = null;
  try {
    const s = JSON.parse(sessionStorage.getItem(KEY) || "null");
    sessionStorage.removeItem(KEY);
    if (s && (s.dir === "next" || s.dir === "prev") && Math.abs(Date.now() - s.t) < FRESH) entering = s.dir;
  } catch { /* storage off (private mode…): no entrance */ }
  if (entering && !still.matches) root.dataset.swipeIn = entering;
  // Drop the attribute once the animation is over: a lingering animated transform would make the fixed
  // descendants of the content (toasts) relative to it
  const endIn = () => { delete root.dataset.swipeIn; };
  const ours = name => /^home-swipe-in/.test(name || "");
  const settle = e => {
    if (!root.dataset.swipeIn || !ours(e.animationName)) return;
    setTimeout(() => {
      const busy = document.getAnimations?.().some(a => ours(a.animationName) && a.playState === "running");
      if (!busy) endIn();
    }, 0);
  };
  document.addEventListener("animationend", settle);
  document.addEventListener("animationcancel", settle);
  if (root.dataset.swipeIn) addEventListener("load", () => setTimeout(endIn, 700));   // fallback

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

  // ---- Library: a map of all the pages, in the strip the page uncovers ----
  // A fixed layer clipped to exactly that strip (so it never covers the page, whatever stacks above what). In it a
  // column of horizontal rows, one per page of the bar in its order (first at the top), whichever way the swipe
  // goes: the same map each time. Three levels: the swipe's target (accent outline, filled past the threshold),
  // this page (raised, a dot instead of a count), the others dimmed. The count is how many swipes away a page is;
  // which way is read from the column (above this page = right swipes, below = left). The column rides with the
  // page's edge, rows flush against it (count first, then icon, then name), until it's all out: then it stays put,
  // DOCK px from the screen's side, so the rows stop moving and can be read while the page goes on.
  const lib = document.createElement("div"), col = document.createElement("div");
  lib.className = "home-library"; col.className = "home-library-col";
  lib.setAttribute("aria-hidden", "true");
  lib.append(col);
  let side = 0;           // swipe shown: 1 = to the next page (strip on the right), -1 = previous (left), 0 = hidden
  let rows = [], target = null, stop = Infinity;   // target: the row the swipe leads to (none at an end)
  const fill = dir => {
    if (side === dir) return;
    side = dir;
    const list = pages(), cur = list.findIndex(a => a.getAttribute("aria-current") === "page");
    target = null;
    rows = list.map((a, i) => {
      const r = document.createElement("span"), n = document.createElement("span"), label = document.createElement("span");
      r.className = "home-library-item"; n.className = "home-library-count"; label.className = "home-library-label";
      if (cur >= 0 && i === cur + dir) target = r;
      r.classList.add(i === cur ? "is-current" : r === target ? "is-target" : "is-other");
      if (cur >= 0 && i !== cur) n.textContent = String(Math.abs(i - cur));   // swipes to get there; here: a dot (home.css)
      label.textContent = a.textContent.trim();
      const svg = a.querySelector("svg")?.cloneNode(true);
      r.append(n, ...(svg ? [svg] : []), label);
      return r;
    });
    col.replaceChildren(...rows);
    col.dataset.side = dir > 0 ? "next" : "prev";
    if (!lib.isConnected) document.body.append(lib);
    // A top bar (wide screen) stays over the content: start the library under it
    const bar = document.querySelector(".home-nav")?.getBoundingClientRect?.();
    lib.style.top = bar && bar.bottom > 0 && bar.top < innerHeight / 2 ? `${bar.bottom}px` : "";
    stop = col.offsetWidth ? col.offsetWidth + DOCK : Infinity;   // laid out even while hidden
  };
  // Content shifted by `shift` px: reveal |shift| px on that side, the column riding along (target lit if asked)
  const libraryTo = (shift, ms, lit) => {
    if (!side) return;
    const w = innerWidth, open = Math.min(w, Math.max(0, -side * shift));
    const t = ms ? `${ms}ms ${EASE}` : "none";
    lib.style.transition = ms ? `clip-path ${t}, -webkit-clip-path ${t}` : "none";
    col.style.transition = ms ? `transform ${t}` : "none";
    lib.style.clipPath = lib.style.webkitClipPath = side > 0 ? `inset(0 0 0 ${w - open}px)` : `inset(0 ${w - open}px 0 0)`;
    col.style.transform = `translate3d(${-side * Math.min(open, stop)}px,0,0)`;
    lib.style.visibility = "visible";
    target?.classList.toggle("is-armed", !!lit);
  };
  const hideLibrary = () => { lib.style.visibility = "hidden"; lib.style.transition = "none"; side = 0; };

  // What moves: body's children, not body itself (a transform on it would make the fixed tab bar and toasts
  // relative to it), nor the bar, the library, or anything fixed
  const movable = () => [...document.body.children].filter(el => el !== lib
    && !el.matches(".home-nav, script, style, template, link") && getComputedStyle(el).position !== "fixed");
  let moved = [];
  const shiftTo = (x, opacity, ms) => {
    for (const el of moved) {
      el.style.transition = ms ? `transform ${ms}ms ${EASE}, opacity ${ms}ms ${EASE}` : "none";
      el.style.transform = x ? `translate3d(${x}px,0,0)` : "";
      el.style.opacity = opacity < 1 ? opacity : "";
    }
  };
  const reset = () => {
    for (const el of moved) {
      el.style.transition = ""; el.style.transform = ""; el.style.opacity = ""; el.style.willChange = "";
    }
    moved = [];
    root.style.overflowX = "";
    hideLibrary();
  };

  let g = null;           // gesture under way: {x, y, t, locked, shift}
  let committed = null;   // {from, to}: bar links whose aria-current was swapped on commit
  let giveBack = 0;

  document.addEventListener("touchstart", e => {
    g = null;
    if (e.touches.length !== 1 || committed) return;
    const t = e.touches[0];
    if (t.clientX < EDGE || t.clientX > innerWidth - EDGE) return;
    if (e.target.closest(IGNORE) || scrollsX(e.target) || nearSlider(t.clientX, t.clientY)) return;
    if (moved.length) reset();   // a spring-back still running
    g = { x: t.clientX, y: t.clientY, t: Date.now(), locked: false, shift: 0 };
  }, { passive: true });

  // Finger lifted short of the threshold, a second finger, a cancel: back to 0
  const abandon = () => {
    const wasLocked = g && g.locked;
    g = null;
    if (!wasLocked) return;
    if (still.matches) { reset(); return; }
    shiftTo(0, 1, BACK_MS);
    libraryTo(0, BACK_MS, false);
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
      endIn();   // an entrance still running would override the inline transform
      moved = movable();
      for (const el of moved) el.style.willChange = "transform, opacity";
      root.style.overflowX = "hidden";   // content pushed off-screen mustn't widen the page
    }
    e.preventDefault();   // ours now: no vertical scroll meanwhile
    const dir = dx < 0 ? 1 : -1, target = neighbour(dir);
    const shift = target ? dx : dx / 3;   // rubber band at the ends
    const progress = Math.min(1, Math.abs(shift) / DISTANCE);
    g.shift = shift;
    shiftTo(shift, 1 - FADE * progress, 0);
    fill(dir);   // at an end: no target, this page stands out
    libraryTo(shift, 0, target && progress >= 1);
  }, { passive: false });

  document.addEventListener("touchend", e => {
    if (!g || !g.locked) { g = null; return; }
    const dx = e.changedTouches[0].clientX - g.x, ms = Date.now() - g.t;
    const dir = dx < 0 ? 1 : -1, target = neighbour(dir);
    if (!target || !(Math.abs(dx) >= DISTANCE || (Math.abs(dx) >= FLICK && ms < 250))) { abandon(); return; }
    const last = g.shift;
    g = null;
    fill(dir);   // before the bar changes: the rows are counted from this page
    // Instant feedback in the bar and the library, then load the page while this one slides away
    const from = document.querySelector('.home-nav a[aria-current="page"]');
    from?.removeAttribute("aria-current");
    target.setAttribute("aria-current", "page");
    committed = { from, to: target };
    libraryTo(still.matches ? last : -dir * innerWidth, still.matches ? 0 : OUT_MS, true);   // all of it, target lit
    if (!still.matches) shiftTo(-dir * innerWidth, 0, OUT_MS);
    try { sessionStorage.setItem(KEY, JSON.stringify({ dir: dir > 0 ? "next" : "prev", t: Date.now() })); } catch {}
    location.href = target.href;
    giveBack = setTimeout(restore, 8000);   // the page never came (Pi down…): give this one back
  }, { passive: true });

  document.addEventListener("touchcancel", abandon, { passive: true });

  // Back to this page from the next one (bfcache), or the next one never came: put everything back
  const restore = () => {
    clearTimeout(giveBack);
    g = null;
    reset();
    endIn();
    try { sessionStorage.removeItem(KEY); } catch {}
    if (committed) {
      committed.to.removeAttribute("aria-current");
      committed.from?.setAttribute("aria-current", "page");
      committed = null;
    }
  };
  addEventListener("pageshow", e => { if (e.persisted) restore(); });

})();
