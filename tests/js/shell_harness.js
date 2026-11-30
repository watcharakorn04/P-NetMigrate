// Runs the real frontend/static/js/app.js (+ hardware.js) against a stub DOM and prints one JSON report:
// no global keyboard shortcuts (v0.6.18: Ctrl/Cmd+K and Ctrl/Cmd+B are left to the browser), the
// window.showToast helper, NM.copy toasts, /hardware?conversion=<id> pre-selection, the collapsible sidebar
// (mobile slide-over drawer, desktop mini rail + localStorage, header toggle only, viewport switch), and that the
// shell never touches the sidebar's links (no count badges).
// usage: node shell_harness.js <app.js> <hardware.js> [listed|missing]
//   listed:  the pre-selected conversion is in /api/history (default)
//   missing: it is older than the 50 listed records, so hardware.js adds its own option
const fs = require("fs");
const appSrc = fs.readFileSync(process.argv[2], "utf8");
const hwSrc = fs.readFileSync(process.argv[3], "utf8");
const scenario = process.argv[4] || "listed";

let focused = null;
function node(tag, id) {
  const classes = new Set();
  const n = {
    tagName: (tag || "div").toUpperCase(), id: id || "", type: "", checked: false, disabled: false, style: {},
    attrs: {}, children: [], listeners: {}, _text: "", _value: "", removed: false, scrolled: null,
    get className() { return [...classes].join(" "); },
    set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c)); },
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c),
      toggle: (c, on) => { const want = on === undefined ? !classes.has(c) : !!on; if (want) classes.add(c); else classes.delete(c); return want; } },
    get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); },
    set textContent(v) { this._text = String(v); this.children = []; },
    // <select> semantics: a value without a matching <option> becomes ""
    get value() { return this._value; },
    set value(v) {
      v = String(v);
      if (this.tagName === "SELECT") this._value = this.children.some((o) => String(o.value) === v) ? v : "";
      else this._value = v;
    },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    dispatchEvent(ev) { (this.listeners[ev.type] || []).forEach((f) => f(ev)); return true; },
    click() { this.dispatchEvent({ type: "click", preventDefault() {} }); },
    focus() { focused = this; }, scrollIntoView(o) { this.scrolled = o; },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); }, hasAttribute(k) { return k in this.attrs; },
    appendChild(c) { this.children.push(c); c.parent = this; return c; },
    replaceChildren() { this.children = []; },
    remove() { this.removed = true; if (this.parent) this.parent.children = this.parent.children.filter((c) => c !== this); },
    querySelectorAll() { return []; },
    querySelector() { return null; },
  };
  return n;
}

const nodes = {};
const byId = (id) => (nodes[id] = nodes[id] || node(id === "hw-conversion" ? "select" : "div", id));

const NAV = [["Single CLI / File Conversion", "/"], ["Batch File Conversion", "/batch"], ["Device Inventory", "/inventory"],
  ["Configuration Deployment", "/deploy"], ["Dashboard & Audit History", "/history"], ["System Settings", "/settings"],
  ["Topology Analysis", "/topology"], ["Hardware Compatibility", "/hardware"]];
const sidenav = byId("sidenav");
sidenav.classList.add("-translate-x-full");
const navBackdrop = byId("nav-backdrop"); navBackdrop.classList.add("hidden");
const navBtn = byId("nav-open");
Object.assign(navBtn.attrs, { "aria-expanded": "false", "aria-label": "Toggle sidebar", "data-label-open": "Open menu",
  "data-label-close": "Close menu", "data-label-collapse": "Collapse sidebar", "data-label-expand": "Expand sidebar" });
const firstNavLink = node("a"); firstNavLink.attrs.href = "/";
sidenav.querySelector = (sel) => (sel === "a" ? firstNavLink : null);
sidenav.contains = (n) => n === firstNavLink;
// matchMedia("(min-width: 1024px)") stub: flip `mq.matches` + fire "change" to emulate resizing the window
const mq = { media: "", matches: false, listeners: [], addEventListener(ev, fn) { if (ev === "change") this.listeners.push(fn); } };
// prefers-reduced-motion stub, kept apart so the desktop query above stays the last one recorded in mq.media
const rm = { media: "(prefers-reduced-motion: reduce)", matches: false, addEventListener() {} };
function setViewport(desktop) { mq.matches = desktop; mq.listeners.forEach((f) => f({ matches: desktop })); }
const navLinks = NAV.map(([, href]) => { const a = node("a"); a.attrs["data-nav"] = href; a.attrs.href = href; return a; });

// ---- hardware markup
const srcRadios = ["history", "text"].map((v, i) => { const r = node("input"); r.value = v; r.checked = i === 0; return r; });
const tgtRadios = ["device", "model"].map((v, i) => { const r = node("input"); r.value = v; r.checked = i === 0; return r; });
const PRESELECT = scenario === "missing" ? "77" : "42";
byId("hw-form").attrs["data-preselect"] = PRESELECT;
srcRadios[0].checked = false; srcRadios[1].checked = true;            // user had "Paste commands" selected
byId("hw-conversion").classList.add("hidden");
const placeholder = node("option"); placeholder.value = ""; byId("hw-conversion").appendChild(placeholder);

const selectors = [];
function qsa(sel) {
  selectors.push(sel);
  if (sel === 'input[name="hw-src"]') return srcRadios;
  if (sel === 'input[name="hw-tgt"]') return tgtRadios;
  return [];
}
function qs(sel) {
  selectors.push(sel);
  if (sel === 'input[name="hw-src"]:checked') return srcRadios.find((r) => r.checked);
  if (sel === 'input[name="hw-tgt"]:checked') return tgtRadios.find((r) => r.checked);
  return null;
}

const docListeners = {};
const rootClasses = node("html");
const store = {};
const assigned = [];
const copied = [];
global.window = { NM_LANG: "en", isSecureContext: true, navigator: { platform: "Win32" },
  matchMedia: (q) => { if (/prefers-reduced-motion/.test(q)) return rm; mq.media = q; return mq; },
  NM_I18N: { toast_copied: "COPIED_TOAST", toast_theme_dark: "DARK_ON", toast_theme_light: "LIGHT_ON",
    toast_close: "DISMISS", copied: "Copied", request_failed: "FAIL", inv_model_none: "none" } };
Object.defineProperty(global, "navigator", { configurable: true, writable: true,
  value: { clipboard: { writeText: (t) => { copied.push(t); return Promise.resolve(); } } } });
global.localStorage = { setItem: (k, v) => { store[k] = v; }, getItem: (k) => store[k] || null };
global.CustomEvent = function (type) { this.type = type; };
global.setInterval = () => 0;
global.location = { search: "?conversion=" + PRESELECT, pathname: "/hardware", hash: "", assign: (u) => assigned.push(u) };
global.document = {
  getElementById: byId, querySelectorAll: qsa, querySelector: qs, createElement: (tag) => node(tag),
  documentElement: rootClasses, body: node("body"),
  get activeElement() { return focused; },
  addEventListener(ev, fn) { (docListeners[ev] = docListeners[ev] || []).push(fn); },
  dispatchEvent(ev) { (docListeners[ev.type] || []).forEach((f) => f(ev)); return true; },
};
const json = (body) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
global.fetch = (url) => {
  if (url.startsWith("/api/health")) return json({ ai_available: false, message: "ok" });
  if (url.startsWith("/api/history")) return json({ items: [{ id: 43, hostname: "SW2", direction: "c2h" }, { id: 42, hostname: "SW1", direction: "h2c" }] });
  if (url.startsWith("/api/devices")) return json({ items: [] });
  return json({});
};
global.FormData = class { append() {} };

function key(k, mods = {}) {
  let prevented = false;
  const ev = { type: "keydown", key: k, ctrlKey: !!mods.ctrl, metaKey: !!mods.meta, altKey: !!mods.alt, shiftKey: !!mods.shift,
    preventDefault() { prevented = true; } };
  (docListeners.keydown || []).forEach((f) => f(ev));
  return prevented;
}
const tick = (ms = 20) => new Promise((res) => setTimeout(res, ms));

const sidenavBefore = JSON.stringify(sidenav.children.length);
const mainContent = byId("main-content"); mainContent.classList.add("nm-stagger");   // v0.6.19 first-load cascade
eval(appSrc);
const r = { scenario };
const staggerAtLoad = mainContent.classList.contains("nm-stagger");

(async () => {
  // ---------------------------------------------------------------- no global shortcuts
  const k = {};
  const assignedBefore = assigned.length;
  k.ctrl_k_ignored = !key("k", { ctrl: true });
  k.cmd_k_ignored = !key("K", { meta: true });
  k.ctrl_b_ignored = !key("b", { ctrl: true });
  k.cmd_b_ignored = !key("B", { meta: true });
  k.plain_keys_ignored = !key("k") && !key("b") && !key("/");
  k.drawer_untouched = sidenav.classList.contains("-translate-x-full") && navBackdrop.classList.contains("hidden");
  k.no_navigation = assigned.length === assignedBefore;
  k.no_palette_lookup = !selectors.some((sel) => /cmdk|kbd/.test(sel));
  r.shortcuts = k;

  // ---------------------------------------------------------------- toasts
  const region = byId("nm-toasts");
  region.children = [];
  const t = {};
  const ok = window.showToast("<img src=x onerror=alert(1)>", "success");
  t.success = { role: ok.attrs.role, kind: ok.attrs["data-toast"], text: ok.children[1].textContent,
    no_html: ok.children.every((c) => !("innerHTML" in c)), dark: ok.className.includes("dark:bg-slate-900"),
    close_label: ok.children[2].attrs["aria-label"] };
  const err = window.showToast("boom", "error");
  t.error_role = err.attrs.role;
  t.unknown_kind = window.showToast("hi", "weird").attrs["data-toast"];
  t.empty_returns_null = window.showToast("") === null && window.showToast(null) === null;
  window.showToast("4th"); window.showToast("5th");
  t.max_kept = region.children.length;
  t.oldest_dropped = ok.removed;
  const quick = window.showToast("bye", "info", 10);
  await tick(40);
  t.auto_leaving = quick.classList.contains("nm-toast-leaving");
  await tick(260);
  t.auto_dismissed = quick.removed;
  const manual = window.showToast("close me", "info");
  t.enter_class = manual.classList.contains("nm-toast") && !manual.classList.contains("nm-toast-leaving");
  manual.children[2].click();
  // v0.6.17: slide/fade out first, then leave the DOM
  t.close_animates_out = manual.classList.contains("nm-toast-leaving") && !manual.removed
    && manual.attrs["aria-hidden"] === "true";
  manual.children[2].click();                                   // a second click is a no-op
  await tick(260);
  t.close_button = manual.removed;
  // prefers-reduced-motion: removed at once, no exit animation
  rm.matches = true;
  const still = window.showToast("no motion", "info");
  still.children[2].click();
  t.reduced_motion_instant = still.removed && !still.classList.contains("nm-toast-leaving");
  rm.matches = false;
  region.children = [];
  await window.NM.copy("show run", null);
  t.copy_toast = region.children.map((c) => c.attrs["data-toast"] + ":" + c.children[1].textContent);
  t.copy_clipboard = copied;
  r.toast = t;

  // ---------------------------------------------------------------- v0.6.19 first-load cascade ends
  await tick(700);   // > 900ms since load (the toast checks above already waited ~560ms)
  r.stagger = { at_load: staggerAtLoad, removed_after: !mainContent.classList.contains("nm-stagger") };

  // ---------------------------------------------------------------- hardware ?conversion=<id>
  eval(hwSrc);
  await tick();
  const sel = byId("hw-conversion");
  r.hardware = { value: sel.value, options: sel.children.map((o) => o.value),
    extra_option: sel.children.filter((o) => o.value === PRESELECT).map((o) => o.textContent),
    src: srcRadios.find((x) => x.checked).value, picker_hidden: sel.classList.contains("hidden"),
    text_hidden: byId("hw-text-wrap").classList.contains("hidden") };

  // ---------------------------------------------------------------- collapsible sidebar
  const sb = {};
  const drawerOpen = () => !sidenav.classList.contains("-translate-x-full");
  const backdropShown = () => !navBackdrop.classList.contains("hidden");
  const rail = () => rootClasses.classList.contains("nm-sidebar-collapsed");
  const btn = () => ({ expanded: navBtn.attrs["aria-expanded"], label: navBtn.attrs["aria-label"], title: navBtn.attrs.title });
  sb.media_query = mq.media;
  sb.api = typeof window.NMSidebar === "object" && typeof window.NMSidebar.toggle === "function";
  // mobile (< lg): slide-over drawer with backdrop
  sb.mobile_initial = { open: drawerOpen(), backdrop: backdropShown(), btn: btn() };
  navBtn.click();
  sb.mobile_after_click = { open: drawerOpen(), backdrop: backdropShown(), body_locked: document.body.classList.contains("overflow-hidden"),
    rail: rail(), btn: btn(), focus_first_link: focused === firstNavLink };
  navBackdrop.click();
  sb.backdrop_closes = { open: drawerOpen(), backdrop: backdropShown(), body_locked: document.body.classList.contains("overflow-hidden"),
    btn: btn(), focus_back_to_toggle: focused === navBtn };
  navBtn.click(); const escPrevented = key("Escape");
  sb.escape_closes = { open: drawerOpen(), backdrop: backdropShown(), prevented: escPrevented };
  sb.escape_when_closed_ignored = !key("Escape");
  navBtn.click();
  sidenav.dispatchEvent({ type: "click", target: { closest: (sel) => (sel === "a" ? firstNavLink : null) } });
  sb.link_click_closes = !drawerOpen() && !backdropShown();
  navBtn.click();
  sidenav.dispatchEvent({ type: "click", target: { closest: () => null } });
  sb.non_link_click_keeps_open = drawerOpen();
  sb.ctrl_b_never_toggles = { open_kept: !key("b", { ctrl: true }) && drawerOpen(),
    closed_kept: (navBackdrop.click(), !key("B", { meta: true }) && !drawerOpen()) };
  sb.mobile_never_sets_rail = !rail() && !("nm_sidebar_collapsed" in store);
  // switching to desktop while the drawer is open closes it
  navBtn.click(); setViewport(true);
  sb.resize_closes_drawer = !drawerOpen() && !backdropShown() && !document.body.classList.contains("overflow-hidden");
  // desktop (>= lg): mini rail, persisted
  sb.desktop_initial = { rail: rail(), btn: btn() };
  navBtn.click();
  sb.desktop_after_click = { rail: rail(), saved: store.nm_sidebar_collapsed, drawer_untouched: !drawerOpen() && !backdropShown(), btn: btn() };
  navBtn.click();
  sb.desktop_expand = { rail: rail(), saved: store.nm_sidebar_collapsed, btn: btn() };
  sb.desktop_ctrl_b_ignored = !key("b", { ctrl: true }) && !key("B", { meta: true }) && !rail() && store.nm_sidebar_collapsed === "0";
  navBtn.click();
  sb.desktop_escape_keeps_rail = !key("Escape") && rail();
  // back on mobile the drawer still opens at full width; the saved rail preference is kept for desktop
  setViewport(false);
  sb.mobile_btn_after_resize = btn();
  navBtn.click(); sb.mobile_drawer_with_rail_saved = drawerOpen() && rail() && store.nm_sidebar_collapsed === "1";
  navBackdrop.click();
  r.sidebar_toggle = sb;

  // ---------------------------------------------------------------- sidebar stays clean
  r.sidebar = { children_added: JSON.stringify(sidenav.children.length) !== sidenavBefore,
    nav_selectors: selectors.filter((s) => /nav|sidenav/.test(s)),
    nav_links_untouched: navLinks.every((a) => a.children.length === 0 && a.textContent === "") };
  console.log(JSON.stringify(r));
  process.exit(0);
})();
