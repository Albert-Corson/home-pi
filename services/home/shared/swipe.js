// Swipe between the pages of http://home.local on a touch screen: left → next page of the bar, right → previous
// (order of the links /_shared/nav.js draws; Pi-hole is skipped: its UI has neither the bar nor this script, it
// would be a dead end). The page follows the finger and fades a little, while a shelf of every page slides
// along (how many swipes to each); then it slides off (and the next page loads) or springs back. The next page
// slides in from the side the gesture leads to.
// Served by the proxy at /_shared/swipe.js; apps load it in <head> WITHOUT defer, after home.css: the entrance
// must be set up before the first paint (contract: services/home/README.md). Nothing here may need <body> at load.
// A page opts an element out with data-no-swipe. Styles of the shelf and of the entrance: home.css.
(() => {
  if (!matchMedia("(pointer: coarse)").matches) return;

  const SKIP = new Set(["/pihole/"]);
  const EDGE = 24;        // px from the screen's sides left to the system (iOS edge swipe = back)
  const LOCK = 10;        // px of movement before deciding horizontal (ours) or vertical (a scroll)
  const DISTANCE = 80;    // px of horizontal travel that commits (and moves the shelf by one page)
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

  // ---- Shelf: every page in the bar's order, a carousel that a full threshold moves by one page ----
  const box = document.createElement("div"), view = document.createElement("div"), track = document.createElement("div");
  box.className = "home-shelf"; view.className = "home-shelf-view"; track.className = "home-shelf-track";
  box.setAttribute("aria-hidden", "true");
  view.append(track); box.append(view);
  let shelf = null;       // {items, centres, cur}
  const buildShelf = () => {
    const list = pages();
    const cur = list.findIndex(a => a.getAttribute("aria-current") === "page");
    if (cur < 0) return null;
    const items = list.map((a, i) => {
      const it = document.createElement("span");
      it.className = "home-shelf-item" + (i === cur ? " is-current" : "");
      const svg = a.querySelector("svg")?.cloneNode(true);
      it.append(...(svg ? [svg] : []), a.textContent);
      return it;
    });
    track.replaceChildren(...items);
    if (!box.isConnected) document.body.append(box);
    box.style.transition = "none";
    track.style.transition = "none";
    return shelf = { items, cur, centres: items.map(it => it.offsetLeft + it.offsetWidth / 2) };
  };
  // Centre of the shelf at fractional page f (extrapolated past the ends, for the rubber band)
  const centreAt = f => {
    const c = shelf.centres;
    if (c.length < 2) return c[0];
    const i = Math.min(Math.max(Math.floor(f), 0), c.length - 2);
    return c[i] + (f - i) * (c[i + 1] - c[i]);
  };
  const shelfTo = (f, opacity, ms, target = -1) => {
    if (!shelf) return;
    const t = ms ? `${ms}ms ${EASE}` : "none";
    track.style.transition = ms ? `transform ${t}` : "none";
    track.style.transform = `translate3d(${view.clientWidth / 2 - centreAt(f)}px,0,0)`;
    box.style.transition = ms ? `opacity ${t}` : "none";
    box.style.opacity = opacity;
    shelf.items.forEach((it, i) => it.classList.toggle("is-target", i === target));
  };
  const hideShelf = () => { box.style.transition = "none"; box.style.opacity = 0; shelf = null; };

  // What moves: body's children, not body itself (a transform on it would make the fixed tab bar and toasts
  // relative to it), nor the bar, the shelf, or anything fixed
  const movable = () => [...document.body.children].filter(el => el !== box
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
    hideShelf();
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
    if (still.matches) { reset(); return; }
    shiftTo(0, 1, BACK_MS);
    if (shelf) shelfTo(shelf.cur, 0, BACK_MS);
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
      buildShelf();
    }
    e.preventDefault();   // ours now: no vertical scroll meanwhile
    const dir = dx < 0 ? 1 : -1, target = neighbour(dir);
    const shift = target ? dx : dx / 3;   // rubber band at the ends
    const progress = Math.min(1, Math.abs(shift) / DISTANCE);
    shiftTo(shift, 1 - FADE * progress, 0);
    if (shelf) {
      const f = shelf.cur + dir * (target ? progress : Math.min(0.3, Math.abs(dx) / DISTANCE / 3));
      shelfTo(f, Math.min(1, Math.abs(dx) / (DISTANCE / 2)), 0, target && progress >= 1 ? shelf.cur + dir : -1);
    }
  }, { passive: false });

  document.addEventListener("touchend", e => {
    if (!g || !g.locked) { g = null; return; }
    const dx = e.changedTouches[0].clientX - g.x, ms = Date.now() - g.t;
    const dir = dx < 0 ? 1 : -1, target = neighbour(dir);
    if (!target || !(Math.abs(dx) >= DISTANCE || (Math.abs(dx) >= FLICK && ms < 250))) { abandon(); return; }
    g = null;
    // Instant feedback in the bar and the shelf, then load the page while this one slides away
    const from = document.querySelector('.home-nav a[aria-current="page"]');
    from?.removeAttribute("aria-current");
    target.setAttribute("aria-current", "page");
    committed = { from, to: target };
    if (shelf) shelfTo(shelf.cur + dir, 1, still.matches ? 0 : OUT_MS, shelf.cur + dir);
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

  // Continuity with the shelf the previous page left on screen: this page centred, fading out
  if (root.dataset.swipeIn) {
    const greet = () => {
      if (g || !buildShelf()) return;
      shelfTo(shelf.cur, 1, 0, shelf.cur);
      const s = shelf;
      requestAnimationFrame(() => requestAnimationFrame(() => {
        if (shelf !== s || g) return;
        box.style.transition = `opacity 450ms ${EASE} 150ms`;
        box.style.opacity = 0;
        setTimeout(() => { if (shelf === s && !g) hideShelf(); }, 650);
      }));
    };
    // nav.js (deferred) has drawn the bar by DOMContentLoaded
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", greet); else greet();
  }
})();
