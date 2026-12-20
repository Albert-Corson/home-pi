// The shell of home.local: one document that keeps every page of the bar loaded, each in its own frame, and
// switches between them without ever reloading one (tab bar, links between pages, swipes, back/forward).
// Served by the proxy at /_shared/shell.js, loaded by /_shared/shell.html in <head> WITHOUT defer: the URL must be
// the page's own before nav.js (defer) draws the bar from it. The shell is what a top-level visit of any page of
// the bar gets: over https nginx serves shell.html at the page's own URL (Sec-Fetch-Dest: document); over http the
// page itself comes first and its swipe.js sends it to /_shared/shell.html#<the page's URL>, which puts the URL
// back. The pages' side (visibility, links, swipe recognition): swipe.js. Contract: services/home/README.md.
//
// Frames: the current page's on top of the stage; its neighbours (previous/next page of the bar) preloaded and
// waiting just off-screen, the others hidden (loaded on idle). A swipe moves the current page's content inside
// its frame (swipe.js: the frame stays put, so the touch's coordinates do too) and slides the neighbour's frame
// in beside it, with the library in the gutter between the two: every page of the bar as a row (swipe count,
// icon), the target standing out most, then the current page.
(() => {
  const SHELL = "/_shared/shell.html";
  const GUTTER = 80;          // px between two pages while they slide: the library's column
  const DISTANCE = 80;        // px of horizontal travel that commits (the library is all out by then)
  const FLICK = 40;           // px enough for a fast flick (< 250 ms)
  const OUT_MS = 330, BACK_MS = 300;      // slide to the next page, spring back
  const EASE = "cubic-bezier(.22,.8,.3,1)";   // iOS-like ease-out
  const NEAR_DELAY = 0, REST_DELAY = 1500, REST_STEP = 400;   // preloading: neighbours, then the others one by one
  const still = matchMedia("(prefers-reduced-motion: reduce)");

  document.documentElement.classList.add("home-shell");

  // ---- Entry: the page asked for (its own URL, or the hash of /_shared/shell.html) ----
  let entry = location.pathname + location.search + location.hash;
  if (location.pathname === SHELL) {
    let asked = "";
    try { asked = decodeURIComponent(location.hash.slice(1)); } catch { /* malformed: home */ }
    entry = /^\/(?!\/)/.test(asked) ? asked : "/";
  }
  history.replaceState(null, "", entry);

  let stage = null, lib = null;
  let slots = [];      // {href, a (bar link), label, frame, loaded}
  let cur = -1;
  let drag = null;     // swipe under way: {side (1 = to the next page, -1 = previous, 0 = not yet), target, shift}
  let busy = null;     // "out" (sliding to another page) | "back" (springing back) | null
  let timer = 0;

  const slotOf = url => {
    const u = new URL(url, location.href);
    if (u.origin !== location.origin) return -1;
    const href = window.homeNav?.match(u.pathname);
    return slots.findIndex(s => s.href === href);   // Pi-hole (data-top) is no slot: -1
  };
  const here = () => location.pathname + location.search + location.hash;
  const win = s => { try { return s.frame.contentWindow; } catch { return null; } };
  const frameApi = s => { try { return s.frame.contentWindow?.homeFrame || null; } catch { return null; } };

  const load = (i, url) => {
    const s = slots[i];
    if (!s || (s.loaded && !url)) return;
    s.loaded = true;
    s.frame.src = url || s.href;
  };
  const setShown = (s, v) => {
    s.frame.dataset.shown = v ? "1" : "0";   // read by swipe.js when the page starts
    frameApi(s)?.setShown(v);
  };
  const title = () => {
    const s = slots[cur];
    let t = "";
    try { t = s.frame.contentDocument?.title || ""; } catch { /* not ours */ }
    document.title = t || s.label;
  };

  // Frames at rest: current on top at 0; neighbours ready just off-screen (a gutter away); the others hidden
  const place = (el, x, ms) => {
    el.style.transition = ms ? `transform ${ms}ms ${EASE}` : "none";
    el.style.transform = x ? `translate3d(${x},0,0)` : "";
  };
  const restX = d => d ? `calc(${d * 100}% + ${d * GUTTER}px)` : "";
  const arrange = () => {
    slots.forEach((s, i) => {
      const d = i - cur, f = s.frame;
      f.classList.toggle("is-current", d === 0);
      f.style.visibility = Math.abs(d) <= 1 ? "" : "hidden";
      f.style.zIndex = d === 0 ? "1" : "";
      f.style.willChange = "";
      f.inert = d !== 0;
      f.setAttribute("aria-hidden", d === 0 ? "false" : "true");
      place(f, restX(d), 0);
    });
    slots.forEach((s, i) => {
      if (i === cur) s.a.setAttribute("aria-current", "page"); else s.a.removeAttribute("aria-current");
    });
    const a = slots[cur].a, bar = a.parentElement;
    // Narrow window where the top bar scrolls sideways: keep the current page's link in view
    if (bar && (a.offsetLeft < bar.scrollLeft || a.offsetLeft + a.offsetWidth > bar.scrollLeft + bar.clientWidth))
      bar.scrollLeft = a.offsetLeft - 12;
  };
  const preloadAround = () => {
    setTimeout(() => { load(cur - 1); load(cur + 1); }, NEAR_DELAY);
  };
  let restQueued = false;
  const preloadRest = () => {
    if (restQueued) return;
    restQueued = true;
    let k = 0;
    slots.forEach((s, i) => { if (!s.loaded) setTimeout(() => load(i), REST_DELAY + REST_STEP * k++); });
  };

  // ---- Switching without a swipe (bar, links, back/forward): at once ----
  const settleNow = () => {
    clearTimeout(timer);
    if (busy === "out") finishOut(); else if (busy === "back" || drag) finishBack();
  };
  const switchTo = (i, { url = null, push = true } = {}) => {
    settleNow();
    const s = slots[i];
    const path = url || s.href;
    if (i === cur) {
      if (url && url !== s.href) load(i, url);
      else { try { win(s)?.scrollTo({ top: 0, behavior: still.matches ? "auto" : "smooth" }); } catch { /* not ours */ } }
    } else {
      const old = slots[cur];
      if (url) load(i, url); else load(i);
      cur = i;
      arrange();
      setShown(s, true);
      setShown(old, false);
      title();
      preloadAround();
    }
    if (push && here() !== path) history.pushState(null, "", path);
  };

  // ---- Swipes: driven from the current frame (swipe.js) ----
  // The library: a column in the gutter beside the current page, on the side of the swipe, a row per page of
  // the bar in its order whichever way the swipe goes (the same map each time): the target (accent outline,
  // filled past the threshold), this page (raised, a dot instead of a count), the others dimmed. The count is
  // how many swipes away a page is; which way is read from the column (above this page = right swipes).
  const fillLibrary = side => {
    lib.dataset.side = side > 0 ? "next" : "prev";
    lib.replaceChildren(...slots.map((s, i) => {
      const r = document.createElement("span"), n = document.createElement("span");
      r.className = "home-library-item " + (i === cur ? "is-current" : i === cur + side ? "is-target" : "is-other");
      n.className = "home-library-count";
      if (i !== cur) n.textContent = String(Math.abs(i - cur));
      const svg = s.a.querySelector("svg")?.cloneNode(true);
      r.append(n, ...(svg ? [svg] : []));
      r.title = s.label;
      return r;
    }));
  };
  const setSide = side => {
    if (drag.target) {   // changed direction: the other way's neighbour back at rest
      Object.assign(drag.target.frame.style, { zIndex: "", willChange: "" });
      place(drag.target.frame, restX(drag.side), 0);
    }
    drag.side = side;
    drag.target = slots[cur + side] || null;   // none at an end: rubber band
    if (drag.target) Object.assign(drag.target.frame.style, { zIndex: "2", visibility: "", willChange: "transform" });
    fillLibrary(side);
  };
  const render = (shift, ms, armed) => {
    const { side, target } = drag;
    frameApi(slots[cur])?.shiftTo(shift, ms, EASE);
    if (target) place(target.frame, `calc(${side * 100}% + ${side * GUTTER + shift}px)`, ms);
    place(lib, `${shift}px`, ms);
    lib.style.visibility = "visible";
    lib.querySelector(".is-target")?.classList.toggle("is-armed", !!armed);
  };

  const finishBack = () => {
    clearTimeout(timer);
    busy = null;
    if (drag) {
      frameApi(slots[cur])?.shiftTo(0, 0);
      if (drag.target) {
        Object.assign(drag.target.frame.style, { zIndex: "", willChange: "" });
        place(drag.target.frame, restX(drag.side), 0);
      }
    }
    drag = null;
    lib.style.visibility = "hidden";
  };
  let out = null;   // {from, to} slot indices of the slide under way
  const finishOut = () => {
    clearTimeout(timer);
    const { from } = out;
    out = null; busy = null; drag = null;
    arrange();
    frameApi(slots[from])?.shiftTo(0, 0);
    setShown(slots[from], false);
    lib.style.visibility = "hidden";
    preloadAround();
  };

  window.homeShell = {
    // A page's link (swipe.js) or the bar: true when it's a page of the bar (now shown), false otherwise
    go(url) {
      const i = slotOf(url);
      if (i < 0) return false;
      const u = new URL(url, location.href);
      const path = u.pathname + u.search + u.hash;
      switchTo(i, { url: path === slots[i].href ? null : path });
      return true;
    },
    begin(w) {
      if (busy === "out" || cur < 0 || win(slots[cur]) !== w) return false;
      if (busy === "back" || drag) finishBack();
      drag = { side: 0, target: null, shift: 0 };
      load(cur - 1); load(cur + 1);
      return true;
    },
    move(dx) {
      if (!drag || busy) return;
      const side = dx < 0 ? 1 : -1;
      if (side !== drag.side) setSide(side);
      const max = stage.clientWidth + GUTTER;
      const shift = drag.target ? Math.max(-max, Math.min(max, dx)) : dx / 3;   // rubber band at the ends
      drag.shift = shift;
      render(shift, 0, drag.target && Math.abs(shift) >= DISTANCE);
    },
    end(dx, ms) {
      if (!drag || busy) return;
      this.move(dx);
      const { side, target } = drag;
      if (!target || !(Math.abs(dx) >= DISTANCE || (Math.abs(dx) >= FLICK && ms < 250))) { this.cancel(); return; }
      const from = cur, to = cur + side;
      out = { from, to };
      // At once: the bar, the URL, the new page told it's shown (it refreshes while it slides in)
      cur = to;
      slots.forEach((s, i) => { if (i === to) s.a.setAttribute("aria-current", "page"); else s.a.removeAttribute("aria-current"); });
      setShown(target, true);
      history.pushState(null, "", target.href);
      title();
      if (still.matches) { finishOut(); return; }
      busy = "out";
      // render() works from the page the swipe started on
      cur = from;
      render(-side * (stage.clientWidth + GUTTER), OUT_MS, true);
      cur = to;
      timer = setTimeout(finishOut, OUT_MS + 40);
    },
    cancel() {
      if (!drag || busy) return;
      if (still.matches || !drag.side) { finishBack(); return; }
      busy = "back";
      render(0, BACK_MS, false);
      timer = setTimeout(finishBack, BACK_MS + 40);
    },
  };

  const init = () => {
    stage = document.querySelector(".home-stage");
    lib = document.createElement("div");
    lib.className = "home-library";
    lib.setAttribute("aria-hidden", "true");
    lib.style.width = `${GUTTER}px`;
    slots = [...document.querySelectorAll(".home-nav a")].filter(a => !("top" in a.dataset)).map(a => {
      const frame = document.createElement("iframe");
      const label = a.textContent.trim();
      frame.className = "home-frame";
      frame.title = label;
      frame.dataset.shown = "0";
      return { href: a.getAttribute("href"), a, label, frame, loaded: false };
    });
    const i = slotOf(entry);
    if (i < 0) {   // not a page of the bar (shouldn't happen): the page on its own
      const u = new URL(entry, location.href);
      u.searchParams.set("noshell", "");
      location.replace(u.href);
      return;
    }
    slots.forEach((s, k) => {
      stage.append(s.frame);
      s.frame.addEventListener("load", () => {
        if (!s.loaded) return;
        let href = "";
        try { href = s.frame.contentWindow.location.href; } catch { return; }   // gone to another site: leave it
        if (href === "about:blank") return;
        if (slotOf(href) !== k) {   // the frame went elsewhere on its own (a redirect…): that's the whole window's
          s.frame.src = s.href;
          location.href = href;
          return;
        }
        if (k === cur) title();
        if (k === cur && !restQueued) { preloadAround(); preloadRest(); }
      });
    });
    stage.append(lib);
    cur = i;
    setShown(slots[i], true);
    load(i, entry === slots[i].href ? null : entry);
    arrange();
    title();

    // The bar: pages of the bar switch frames; Pi-hole takes the whole window
    document.addEventListener("click", e => {
      const a = e.target.closest?.(".home-nav a");
      if (!a || e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      const k = slots.findIndex(s => s.a === a);
      if (k < 0) return;
      e.preventDefault();
      switchTo(k);
    });
  };
  addEventListener("popstate", () => {
    const i = slotOf(location.href);
    if (i >= 0 && slots.length && i !== cur) switchTo(i, { push: false });
  });
  // A notification tapped while the app is open: the service worker (/sw.js) asks for a page
  navigator.serviceWorker?.addEventListener("message", e => {
    if (e.data?.type !== "home-go" || typeof e.data.url !== "string") return;
    if (!window.homeShell.go(e.data.url)) location.href = e.data.url;
  });
  navigator.serviceWorker?.startMessages?.();

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
