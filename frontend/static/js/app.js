// Shared shell behaviour: theme toggle, language links, live API health badge, collapsible sidebar
// (mobile drawer / desktop mini rail, Ctrl+B / Cmd+B),
// toast notifications (window.showToast) and the Ctrl+K / Cmd+K command palette.
(function () {
  "use strict";
  var T = window.NM_I18N || {};

  // ---- Toast notifications (bottom-right, non-blocking). Text is always inserted with textContent.
  var TOAST_CLS = {
    success: "border-emerald-200 bg-white text-slate-800 dark:border-emerald-800 dark:bg-slate-900 dark:text-slate-100",
    info: "border-sky-200 bg-white text-slate-800 dark:border-sky-800 dark:bg-slate-900 dark:text-slate-100",
    error: "border-rose-200 bg-white text-slate-800 dark:border-rose-800 dark:bg-slate-900 dark:text-slate-100",
  };
  var TOAST_ICON = { success: "✓", info: "i", error: "!" };
  var TOAST_ICON_CLS = {
    success: "bg-emerald-100 text-emerald-700 dark:bg-emerald-500/20 dark:text-emerald-300",
    info: "bg-sky-100 text-sky-700 dark:bg-sky-500/20 dark:text-sky-300",
    error: "bg-rose-100 text-rose-700 dark:bg-rose-500/20 dark:text-rose-300",
  };
  var TOAST_MAX = 4;
  function showToast(message, kind, timeout) {
    var region = document.getElementById("nm-toasts");
    if (!region || message === undefined || message === null || message === "") return null;
    kind = TOAST_CLS[kind] ? kind : "info";
    var toast = document.createElement("div");
    toast.className = "nm-toast pointer-events-auto flex w-full items-start gap-2 rounded-lg border px-3 py-2 text-sm shadow-lg dark:shadow-black/40 " + TOAST_CLS[kind];
    toast.setAttribute("role", kind === "error" ? "alert" : "status");
    toast.setAttribute("data-toast", kind);
    var icon = document.createElement("span");
    icon.className = "mt-0.5 grid h-4 w-4 shrink-0 place-items-center rounded-full text-[10px] font-bold " + TOAST_ICON_CLS[kind];
    icon.setAttribute("aria-hidden", "true");
    icon.textContent = TOAST_ICON[kind];
    var text = document.createElement("span");
    text.className = "min-w-0 flex-1 break-words";
    text.textContent = String(message);
    var close = document.createElement("button");
    close.type = "button";
    close.className = "-mr-1 rounded px-1 text-slate-400 hover:text-slate-700 dark:hover:text-slate-200";
    close.setAttribute("aria-label", T.toast_close || "Dismiss");
    close.textContent = "×";
    toast.appendChild(icon); toast.appendChild(text); toast.appendChild(close);
    var gone = false;
    function dismiss() { if (gone) return; gone = true; toast.remove(); }
    close.addEventListener("click", dismiss);
    region.appendChild(toast);
    if (region.children.length > TOAST_MAX && region.children[0] !== toast) region.children[0].remove();
    setTimeout(dismiss, timeout || 3000);
    return toast;
  }
  window.showToast = showToast;

  // ---- Light / Dark theme (persisted in localStorage)
  function toggleTheme() {
    var dark = document.documentElement.classList.toggle("dark");
    try { localStorage.setItem("netmigrate-theme", dark ? "dark" : "light"); } catch (e) {}
    return dark;
  }
  var themeBtn = document.getElementById("theme-toggle");
  if (themeBtn) themeBtn.addEventListener("click", toggleTheme);

  // ---- Language links keep the current editor draft (page reloads with ?lang=)
  document.querySelectorAll("[data-lang-link]").forEach(function (a) {
    a.addEventListener("click", function () {
      document.dispatchEvent(new CustomEvent("nm:before-lang-switch"));
    });
  });

  // ---- Language switch from script (command palette): keeps the other query parameters
  function switchLang(code) {
    document.dispatchEvent(new CustomEvent("nm:before-lang-switch"));
    var params = new URLSearchParams(location.search);
    params.set("lang", code);
    location.assign(location.pathname + "?" + params.toString() + (location.hash || ""));
  }

  // ---- Command palette (Ctrl+K / Cmd+K): jump to a module, toggle theme, switch language
  var pal = document.getElementById("cmdk");
  if (pal && pal.getAttribute("data-cmdk") != null) initPalette(pal);
  function initPalette(pal) {
    var input = document.getElementById("cmdk-input");
    var empty = document.getElementById("cmdk-empty");
    var items = Array.prototype.slice.call(pal.querySelectorAll("[data-cmdk-item]"));
    var active = -1, lastFocus = null;
    var nav = window.navigator || {};
    if (/Mac|iPhone|iPad/.test(nav.platform || nav.userAgent || "")) {
      document.querySelectorAll("[data-cmdk-kbd]").forEach(function (k) { k.textContent = "⌘ K"; });
    }

    function shown() { return items.filter(function (i) { return !i.classList.contains("hidden"); }); }
    function isOpen() { return !pal.classList.contains("hidden"); }
    function setActive(idx) {
      var v = shown();
      active = v.length ? (idx + v.length) % v.length : -1;
      items.forEach(function (i) { i.setAttribute("aria-selected", v[active] === i ? "true" : "false"); });
      if (active < 0) { input.setAttribute("aria-activedescendant", ""); return; }
      input.setAttribute("aria-activedescendant", v[active].id);
      if (v[active].scrollIntoView) v[active].scrollIntoView({ block: "nearest" });
    }
    function filter() {
      var terms = input.value.trim().toLowerCase().split(/\s+/).filter(Boolean);
      items.forEach(function (i) {
        var hay = (i.getAttribute("data-cmdk-text") || "").toLowerCase();
        i.classList.toggle("hidden", !terms.every(function (t) { return hay.indexOf(t) !== -1; }));
      });
      empty.classList.toggle("hidden", shown().length > 0);
      setActive(0);
    }
    function open() {
      lastFocus = document.activeElement;
      setNav(false);
      pal.classList.remove("hidden");
      input.value = "";
      filter();
      input.focus();
    }
    function close(restore) {
      pal.classList.add("hidden");
      if (restore !== false && lastFocus && lastFocus.focus) lastFocus.focus();
    }
    function run(item) {
      if (!item) return;
      var href = item.getAttribute("data-cmdk-href"), action = item.getAttribute("data-cmdk-action");
      close(!href && action !== "lang");
      if (href) location.assign(href);
      else if (action === "theme") showToast(toggleTheme() ? T.toast_theme_dark : T.toast_theme_light, "success");
      else if (action === "lang") switchLang(item.getAttribute("data-cmdk-lang"));
    }

    input.addEventListener("input", filter);
    items.forEach(function (i) {
      i.addEventListener("click", function () { run(i); });
      i.addEventListener("mousemove", function () { var idx = shown().indexOf(i); if (idx !== active) setActive(idx); });
    });
    var backdropEl = pal.querySelector("[data-cmdk-backdrop]");
    if (backdropEl) backdropEl.addEventListener("click", function () { close(); });
    document.querySelectorAll("[data-cmdk-open]").forEach(function (b) { b.addEventListener("click", open); });
    document.addEventListener("keydown", function (e) {
      if ((e.ctrlKey || e.metaKey) && !e.altKey && (e.key === "k" || e.key === "K")) {
        e.preventDefault();
        if (isOpen()) close(); else open();
        return;
      }
      if (!isOpen()) return;
      if (e.key === "Escape") { e.preventDefault(); close(); }
      else if (e.key === "ArrowDown") { e.preventDefault(); setActive(active + 1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); setActive(active - 1); }
      else if (e.key === "Enter") { e.preventDefault(); run(shown()[active]); }
      else if (e.key === "Tab") { e.preventDefault(); input.focus(); }   // keep focus inside the dialog
    });
  }

  // ---- Sidebar: slide-over drawer below lg (1024px), collapsible icon-only mini rail at lg and up.
  // The header toggle (#nav-open) and Ctrl+B / Cmd+B pick the behaviour from the viewport width; the rail state
  // lives in <html class="nm-sidebar-collapsed"> (restored before first paint by partials/theme_init.html) and in
  // localStorage["nm_sidebar_collapsed"]. The sidebar's links are never modified (no count badges).
  var nav = document.getElementById("sidenav");
  var backdrop = document.getElementById("nav-backdrop");
  var openBtn = document.getElementById("nav-open");
  var root = document.documentElement;
  var RAIL_KEY = "nm_sidebar_collapsed", RAIL_CLS = "nm-sidebar-collapsed";
  var desktopMq = window.matchMedia ? window.matchMedia("(min-width: 1024px)") : null;
  var navOpen = false;
  function isDesktop() { return desktopMq ? desktopMq.matches : (window.innerWidth || 0) >= 1024; }
  function isCollapsed() { return root.classList.contains(RAIL_CLS); }
  function btnLabel(name, fallback) {
    return (openBtn && openBtn.getAttribute("data-label-" + name)) || T["sidebar_" + name] || fallback;
  }
  function syncToggle() {
    if (!openBtn) return;
    var label, expanded;
    if (isDesktop()) {
      expanded = !isCollapsed();
      label = expanded ? btnLabel("collapse", "Collapse sidebar") : btnLabel("expand", "Expand sidebar");
    } else {
      expanded = navOpen;
      label = navOpen ? btnLabel("close", "Close menu") : btnLabel("open", "Open menu");
    }
    openBtn.setAttribute("aria-expanded", expanded ? "true" : "false");
    openBtn.setAttribute("aria-label", label);
    openBtn.setAttribute("title", label + " (" + (isMac() ? "⌘B" : "Ctrl+B") + ")");
  }
  function isMac() {
    var n = window.navigator || {};
    return /Mac|iPhone|iPad/.test(n.platform || n.userAgent || "");
  }
  function setNav(open) {            // mobile slide-over drawer
    if (!nav) return;
    var wasOpen = navOpen;
    navOpen = !!open;
    nav.classList.toggle("-translate-x-full", !navOpen);
    if (backdrop) backdrop.classList.toggle("hidden", !navOpen);
    if (document.body) document.body.classList.toggle("overflow-hidden", navOpen);
    syncToggle();
    if (navOpen && !wasOpen) {
      var first = nav.querySelector ? nav.querySelector("a") : null;
      if (first && first.focus) first.focus();
    } else if (!navOpen && wasOpen && openBtn && openBtn.focus && nav.contains && nav.contains(document.activeElement)) {
      openBtn.focus();
    }
  }
  function setCollapsed(collapsed) { // desktop mini rail, persisted
    root.classList.toggle(RAIL_CLS, !!collapsed);
    try { localStorage.setItem(RAIL_KEY, collapsed ? "1" : "0"); } catch (e) {}
    syncToggle();
  }
  function toggleSidebar() {
    if (!nav) return;
    if (isDesktop()) setCollapsed(!isCollapsed());
    else setNav(!navOpen);
  }
  if (openBtn) openBtn.addEventListener("click", toggleSidebar);
  if (backdrop) backdrop.addEventListener("click", function () { setNav(false); });
  if (nav) nav.addEventListener("click", function (e) {   // following a link closes the drawer
    var t = e && e.target;
    if (navOpen && t && t.closest && t.closest("a")) setNav(false);
  });
  document.addEventListener("keydown", function (e) {
    if ((e.ctrlKey || e.metaKey) && !e.altKey && !e.shiftKey && (e.key === "b" || e.key === "B")) {
      if (pal && !pal.classList.contains("hidden")) return;   // the command palette owns the keyboard while open
      e.preventDefault();
      toggleSidebar();
    } else if (e.key === "Escape" && navOpen) {
      e.preventDefault();
      setNav(false);
    }
  });
  function onViewportChange() { if (isDesktop() && navOpen) setNav(false); else syncToggle(); }
  if (desktopMq) {
    if (desktopMq.addEventListener) desktopMq.addEventListener("change", onViewportChange);
    else if (desktopMq.addListener) desktopMq.addListener(onViewportChange);
  }
  syncToggle();
  if (isMac()) document.querySelectorAll("[data-sidebar-kbd]").forEach(function (k) { k.textContent = "⌘B"; });
  window.NMSidebar = { toggle: toggleSidebar, setOpen: setNav, setCollapsed: setCollapsed,
                       isOpen: function () { return navOpen; }, isCollapsed: isCollapsed };

  // ---- Live API health badge (polls /api/health)
  // The badge links to /settings; a soft ping ring around the dot signals "live" while the AI engine is ready.
  var dot = document.getElementById("health-dot");
  var pulse = document.getElementById("health-pulse");
  var text = document.getElementById("health-text");
  var badge = document.getElementById("health-badge");
  function paint(state, title) {
    var colors = { ok: "bg-emerald-500", rule: "bg-amber-500", off: "bg-rose-500" };
    dot.className = "relative inline-flex h-2 w-2 rounded-full " + colors[state];
    if (pulse) pulse.className = state === "ok"
      ? "absolute inline-flex h-full w-full rounded-full bg-emerald-400 opacity-60 motion-safe:animate-ping"
      : "absolute hidden h-full w-full rounded-full";
    text.textContent = state === "ok" ? T.health_ai_ready : state === "rule" ? T.health_rule_only : T.health_offline;
    badge.title = (title ? title + " · " : "") + (T.health_open_settings || "");
  }
  function poll() {
    if (!dot) return;
    fetch("/api/health?lang=" + encodeURIComponent(window.NM_LANG || "en"), { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (h) {
        paint(h.ai_available ? "ok" : "rule", h.message + (h.llm_model ? " (" + h.llm_model + ")" : ""));
        document.dispatchEvent(new CustomEvent("nm:health", { detail: h }));
      })
      .catch(function () { paint("off"); });
  }
  poll();
  setInterval(poll, 30000);
})();

// Shared helpers for the module pages. Server text is always inserted with textContent.
window.NM = (function () {
  "use strict";
  var T = window.NM_I18N || {};
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }
  function api(url, opts) {
    opts = opts || {};
    if (opts.json !== undefined) {
      opts.body = JSON.stringify(opts.json);
      opts.headers = Object.assign({ "Content-Type": "application/json" }, opts.headers || {});
      delete opts.json;
    }
    return fetch(url, opts).then(function (r) {
      return r.json().catch(function () { return {}; }).then(function (body) {
        if (!r.ok) {
          var d = body && body.detail;
          if (Array.isArray(d)) d = d.map(function (x) { return x.msg; }).join("; ");
          throw new Error(d || (T.request_failed + " (" + r.status + ")"));
        }
        return body;
      });
    });
  }
  function fmtDate(iso) {
    if (!iso) return "";
    try { return new Date(iso).toLocaleString(window.NM_LANG === "th" ? "th-TH" : "en-GB"); } catch (e) { return iso; }
  }
  function download(name, text, type) {
    var blob = text instanceof Blob ? text : new Blob([text], { type: type || "text/plain;charset=utf-8" });
    var a = el("a");
    a.href = URL.createObjectURL(blob);
    a.download = name;
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 0);
  }
  function copy(text, btn) {
    var done = function () { if (window.showToast) window.showToast(T.toast_copied, "success"); if (!btn) return; var old = btn.textContent; btn.textContent = T.copied; setTimeout(function () { btn.textContent = old; }, 1500); };
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).then(done);
    var ta = el("textarea", "fixed -left-[9999px]"); ta.value = text; document.body.appendChild(ta); ta.select();
    try { document.execCommand("copy"); done(); } finally { ta.remove(); }
  }
  var BADGE = {
    RULE: "bg-emerald-100 text-emerald-800 ring-emerald-600/20 dark:bg-emerald-500/15 dark:text-emerald-300",
    AI: "bg-amber-100 text-amber-900 ring-amber-600/30 dark:bg-amber-500/15 dark:text-amber-300",
    SYSTEM: "bg-sky-100 text-sky-800 ring-sky-600/20 dark:bg-sky-500/15 dark:text-sky-300",
    UNCONVERTED: "bg-rose-100 text-rose-800 ring-rose-600/20 dark:bg-rose-500/15 dark:text-rose-300",
    NOT_NEEDED: "bg-slate-200 text-slate-700 ring-slate-500/20 dark:bg-slate-700/60 dark:text-slate-300",
  };
  var STATUS = {
    done: "bg-emerald-100 text-emerald-800 ring-emerald-600/20 dark:bg-emerald-500/15 dark:text-emerald-300",
    success: "bg-emerald-100 text-emerald-800 ring-emerald-600/20 dark:bg-emerald-500/15 dark:text-emerald-300",
    review: "bg-amber-100 text-amber-900 ring-amber-600/30 dark:bg-amber-500/15 dark:text-amber-300",
    running: "bg-sky-100 text-sky-800 ring-sky-600/20 dark:bg-sky-500/15 dark:text-sky-300",
    queued: "bg-slate-200 text-slate-700 ring-slate-500/20 dark:bg-slate-700/60 dark:text-slate-300",
    skipped: "bg-slate-200 text-slate-700 ring-slate-500/20 dark:bg-slate-700/60 dark:text-slate-300",
    error: "bg-rose-100 text-rose-800 ring-rose-600/20 dark:bg-rose-500/15 dark:text-rose-300",
    failed: "bg-rose-100 text-rose-800 ring-rose-600/20 dark:bg-rose-500/15 dark:text-rose-300",
  };
  function chip(kind, text, map) {
    return el("span", "nm-chip " + ((map || STATUS)[kind] || STATUS.queued), text);
  }
  function dirName(d) { return T["dir_" + d] || d; }
  function modeName(m) { return T["mode_" + m] || m; }
  return { T: T, el: el, api: api, fmtDate: fmtDate, download: download, copy: copy, chip: chip,
           BADGE: BADGE, STATUS: STATUS, dirName: dirName, modeName: modeName };
})();
