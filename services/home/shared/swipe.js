// A page of home.local, as a frame of the shell. The shell (/_shared/shell.html, shell.js) keeps every page of the
// bar loaded in its own frame and switches between them without ever reloading one; this script is the page's
// side of it. Served by the proxy at /_shared/swipe.js; apps load it in <head> WITHOUT defer, after home.css
// (contract: services/home/README.md), because it must run before the page's own scripts:
//   - Loaded on its own (top of the window): the page goes to the shell, which loads it again in a frame. Over
//     https nginx serves the shell straight away (Sec-Fetch-Dest: document), so this only happens over http.
//     ?noshell keeps the page on its own (with nav.js's bar, no swipe).
//   - In the shell: html.in-shell (home.css: no bar here, the shell has it), document.hidden / visibilityState
//     also say "hidden" while this frame is off-screen (the pages already pause their polling on that), links to
//     another page switch frames, and a horizontal swipe is handed to the shell, which moves the pages.
(() => {
  const root = document.documentElement;
  let shell = null;
  try { if (window.top !== window) shell = parent.homeShell || null; } catch { /* another origin's frame */ }

  if (!shell) {
    if (window.top !== window || /[?&]noshell(=|&|$)/.test(location.search)) return;   // a plain page
    // To the shell, which loads this page again in a frame. Nothing more of this document runs or shows:
    // the rest of it is swallowed as hidden text
    root.dataset.toShell = "";
    document.write("<plaintext hidden>");
    location.replace("/_shared/shell.html#" + encodeURIComponent(location.pathname + location.search + location.hash));
    return;
  }

  root.classList.add("in-shell");

  // ---- Visibility: hidden while the shell shows another page (or the whole app is in the background) ----
  // The pages pause on document.hidden / visibilityState and resume on "visibilitychange": these say "hidden"
  // too while this frame is off-screen, and the event fires when the shell shows or hides it. A real event that
  // changes nothing for the page (the app comes back while this frame is off-screen) is swallowed.
  const proto = Document.prototype;
  const realHidden = Object.getOwnPropertyDescriptor(proto, "hidden").get;
  let shown = window.frameElement?.dataset.shown === "1";
  const hidden = () => !shown || realHidden.call(document);
  Object.defineProperty(document, "hidden", { configurable: true, get: hidden });
  Object.defineProperty(document, "visibilityState", { configurable: true, get: () => hidden() ? "hidden" : "visible" });
  let last = hidden();
  addEventListener("visibilitychange", e => {
    if (!e.isTrusted) return;
    if (hidden() === last) e.stopImmediatePropagation(); else last = hidden();
  }, true);
  const setShown = v => {
    shown = !!v;
    if (hidden() === last) return;
    last = hidden();
    document.dispatchEvent(new Event("visibilitychange", { bubbles: true }));
  };

  // ---- Links: another page of the bar switches frames; the rest of home.local takes the whole window ----
  document.addEventListener("click", e => {
    if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
    const a = e.target.closest?.("a[href]");
    if (!a || a.hasAttribute("download")) return;
    const target = (a.getAttribute("target") || "_self").toLowerCase();
    if (!["_self", "_top", "_parent"].includes(target)) return;   // _blank & co.: as they are
    const url = new URL(a.href, location.href);
    if (url.origin === location.origin && url.pathname === location.pathname && url.search === location.search
        && url.hash) return;   // an anchor in this page
    e.preventDefault();
    if (url.origin === location.origin && shell.go(url.href)) return;
    top.location.href = url.href;   // /setup/, /pihole/, another site, spotify:… (as from a page on its own)
  });

  // ---- Swipe: recognised here (the touch belongs to this frame), the pages moved by the shell ----
  // Left alone: the screen's edges (iOS back gesture), fields, sliders and a margin around them, anything that
  // scrolls sideways itself, robovac's map and remote control, dialogs, [data-no-swipe], vertical drags.
  // The shell moves this page's content (shiftTo, below: body's children, so the frame itself stays put and the
  // touch's coordinates with it) and slides the next page's frame in beside it.
  const EDGE = 24;        // px from the screen's sides left to the system (iOS edge swipe = back)
  const LOCK = 10;        // px of movement before deciding horizontal (ours) or vertical (a scroll)
  const SLIDER_X = 12, SLIDER_Y = 24;   // margin around a range slider where a touch is the slider's (it's thin)
  const IGNORE = "input, select, textarea, [contenteditable], .mapbox, [data-rc], dialog, [data-no-swipe]";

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

  // What moves: body's children, not body itself (a transform on it would make the fixed toasts relative to it),
  // nor anything fixed (toasts, bars of the page): they stay with the frame
  let moved = [];
  const shiftTo = (x, ms, ease) => {
    if (x && !moved.length) {
      moved = [...document.body.children].filter(el => !el.matches("script, style, template, link")
        && getComputedStyle(el).position !== "fixed");
      for (const el of moved) el.style.willChange = "transform";
      root.style.overflowX = "hidden";   // content pushed off-screen mustn't widen the page
    }
    for (const el of moved) {
      el.style.transition = ms ? `transform ${ms}ms ${ease}` : "none";
      el.style.transform = x ? `translate3d(${x}px,0,0)` : "";
    }
    if (!x && !ms) {   // back at rest: clean up
      for (const el of moved) { el.style.transition = el.style.transform = el.style.willChange = ""; }
      moved = [];
      root.style.overflowX = "";
    }
  };

  window.homeFrame = { setShown, shiftTo };

  if (!matchMedia("(pointer: coarse)").matches) return;

  let g = null;   // gesture under way: {x, y, t, locked}
  document.addEventListener("touchstart", e => {
    g = null;
    if (e.touches.length !== 1) return;
    const t = e.touches[0];
    if (t.clientX < EDGE || t.clientX > innerWidth - EDGE) return;
    if (e.target.closest?.(IGNORE) || scrollsX(e.target) || nearSlider(t.clientX, t.clientY)) return;
    g = { x: t.clientX, y: t.clientY, t: Date.now(), locked: false };
  }, { passive: true });

  const abandon = () => { if (g?.locked) shell.cancel(); g = null; };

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
      if (!shell.begin(window)) { g = null; return; }           // the shell is busy (a slide still running)
      g.locked = true;
    }
    if (e.cancelable) e.preventDefault();   // ours now: no vertical scroll meanwhile
    shell.move(dx);
  }, { passive: false });

  document.addEventListener("touchend", e => {
    if (!g?.locked) { g = null; return; }
    const dx = e.changedTouches[0].clientX - g.x, ms = Date.now() - g.t;
    g = null;
    shell.end(dx, ms);
  }, { passive: true });

  document.addEventListener("touchcancel", abandon, { passive: true });
})();
