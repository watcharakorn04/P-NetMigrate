// Runs the real frontend/static/js/app.js + settings.js against a minimal stub DOM and a fake /api/health.
// usage: node settings_harness.js <app.js> <settings.js>
// Flow: initial health check (AI ready) -> Copy JSON -> Copy diagnostics -> Tier filters -> Refresh while
// the server is down (AI card goes Offline). Prints one JSON report.
const fs = require("fs");
const appSrc = fs.readFileSync(process.argv[2], "utf8");
const setSrc = fs.readFileSync(process.argv[3], "utf8");

function node(tag, id) {
  const classes = new Set();
  return {
    tagName: (tag || "div").toUpperCase(), id: id || "", value: "", hidden: false, disabled: false, style: {},
    attrs: {}, children: [], listeners: {}, _text: "",
    get className() { return [...classes].join(" "); },
    set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c)); },
    classList: { add: (...c) => c.forEach((x) => classes.add(x)), remove: (...c) => c.forEach((x) => classes.delete(x)),
      contains: (c) => classes.has(c), toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); } },
    get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); },
    set textContent(v) { this._text = String(v); this.children = []; },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    dispatchEvent(ev) { (this.listeners[ev.type] || []).forEach((f) => f.call(this, ev)); return true; },
    click() { this.dispatchEvent({ type: "click", preventDefault() {} }); },
    getAttribute(k) { return this.attrs[k]; }, setAttribute(k, v) { this.attrs[k] = String(v); },
    appendChild(c) { this.children.push(c); return c; }, replaceChildren(...c) { this.children = c; }, remove() {}, select() {},
  };
}

const nodes = {};
const byId = (id) => (nodes[id] = nodes[id] || node("div", id));
// the safe diagnostics blob exactly as settings.html renders it
byId("set-diag-data").textContent = JSON.stringify({ version: "0.6.19", llm_api_key_configured: true, llm_model: "gpt-4o-mini",
  rule_coverage_percent: 100, storage_rows: { conversions: 2, devices: 1, deployments: 0 } });
["set-health-refresh", "set-health-copy", "set-diag-copy"].forEach((id) => { byId(id).textContent = id; });

const pills = ["all", "1", "2", "3"].map((t) => { const b = node("button"); b.setAttribute("data-tier-filter", t); b.setAttribute("aria-pressed", t === "all" ? "true" : "false"); return b; });
const SEARCH = { cov_system: "system hostname", cov_ospf: "ospfv2 multi-process nssa", cov_rip: "rip v2 authentication",
  cov_bgp: "bgp peer group", cov_acl: "acl l2 acl time range" };
const rows = [[1, "cov_system"], [1, "cov_ospf"], [2, "cov_rip"], [3, "cov_bgp"], [3, "cov_acl"]].map(([tier, key]) => {
  const tr = node("tr"); tr.setAttribute("data-tier", String(tier)); tr.setAttribute("data-coverage-row", key);
  tr.setAttribute("data-search", SEARCH[key] + " " + key + " tier " + tier); return tr;   // as settings.html renders it
});
// v0.6.16: the coverage export blob and the labelled Light / Dark buttons
byId("set-coverage-data").textContent = JSON.stringify({ version: "0.6.19", lang: "en", overall_percent: 100,
  rows: [{ tier: 1, key: "cov_system", group: "System", c2h_percent: 100, h2c_percent: 100, not_supported: "" }] });
byId("set-coverage-empty").classList.add("hidden");
const themeBtns = ["light", "dark"].map((m) => { const b = node("button"); b.setAttribute("data-theme-set", m); b.setAttribute("aria-pressed", "false"); return b; });
const root = node("html");

global.window = { NM_LANG: "en", isSecureContext: true,
  NM_I18N: { set_cov_exported: "EXPORTED", set_sum_ai_ready: "AI Ready", set_sum_ai_offline: "Offline", none: "None", copied: "Copied",
    health_ai_ready: "AI ready", health_rule_only: "No API key", health_offline: "Server unreachable" } };
global.CustomEvent = function (type) { this.type = type; };
global.setInterval = () => 0;
global.performance = { now: (() => { let t = 0; return () => (t += 12); })() };
const clipboard = [];
Object.defineProperty(global, "navigator", { value: { userAgent: "harness", clipboard: { writeText: (s) => { clipboard.push(s); return Promise.resolve(); } } }, configurable: true });
global.document = { getElementById: byId, createElement: (tag) => node(tag), addEventListener() {}, dispatchEvent() {}, body: node("body"),
  documentElement: root,
  querySelectorAll: (sel) => (sel === "[data-tier-filter]" ? pills : sel === "#set-coverage-rows tr[data-coverage-row]" ? rows
    : sel === "[data-theme-set]" ? themeBtns : []) };

let serverUp = true;
global.fetch = (url) => {
  if (!serverUp) return Promise.reject(new Error("down"));
  return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(
    { status: "ok", llm_api_key_configured: true, ai_available: true, llm_model: "gpt-4o-mini", message: "AI is available" }) });
};
const tick = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const ai = () => ({ text: byId("set-sum-ai").textContent, ready: byId("set-sum-ai").getAttribute("data-ai-ready"),
  model: byId("set-sum-model").textContent, emerald: byId("set-sum-ai").classList.contains("text-emerald-600") });
const visible = () => rows.filter((r) => !r.hidden).map((r) => r.getAttribute("data-coverage-row"));
const pressed = () => pills.filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.getAttribute("data-tier-filter"));

eval(appSrc);
const downloads = [];
window.NM.download = (name, text, type) => downloads.push({ name, text, type });
eval(setSrc);
const toasts = () => byId("nm-toasts").children.map((c) => c.textContent);
const themePressed = () => themeBtns.filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.getAttribute("data-theme-set"));

(async () => {
  const r = {};
  await tick();
  r.latency = byId("set-sum-latency").textContent;
  r.health_ms = byId("set-health-ms").textContent;
  r.ai = ai();
  r.health_json = byId("set-health-json").textContent;

  byId("set-health-copy").click();
  await tick();
  r.copied_json = clipboard[0];
  r.copy_button_text = byId("set-health-copy").textContent;

  byId("set-diag-copy").click();
  await tick();
  r.copied_diag = clipboard[1];

  r.filters = {};
  for (const t of ["1", "2", "3", "all"]) {
    pills.find((b) => b.getAttribute("data-tier-filter") === t).click();
    r.filters[t] = { visible: visible(), pressed: pressed() };
  }

  // v0.6.16 live search, alone and combined with a tier pill
  const search = byId("set-coverage-search");
  const typeSearch = (v) => { search.value = v; search.dispatchEvent({ type: "input" }); };
  const emptyHidden = () => byId("set-coverage-empty").classList.contains("hidden");
  r.search = {};
  typeSearch("ACL");
  r.search.acl = { visible: visible(), empty_hidden: emptyHidden() };
  pills.find((b) => b.getAttribute("data-tier-filter") === "1").click();
  r.search.acl_tier1 = { visible: visible(), empty_hidden: emptyHidden() };
  typeSearch("ospfv2 nssa");
  r.search.multi_term_tier1 = visible();
  pills.find((b) => b.getAttribute("data-tier-filter") === "all").click();
  typeSearch("");
  r.search.cleared = { visible: visible(), empty_hidden: emptyHidden() };

  // Export JSON + toast
  byId("set-coverage-export").click();
  r.export = { name: downloads[0] && downloads[0].name, type: downloads[0] && downloads[0].type,
    data: downloads[0] && JSON.parse(downloads[0].text), toasts: toasts() };

  // labelled Light / Dark control drives the header toggle
  r.theme = { initial: themePressed() };
  themeBtns[1].click();
  await tick();
  r.theme.after_dark = { pressed: themePressed(), dark: root.classList.contains("dark") };
  themeBtns[1].click();
  await tick();
  r.theme.dark_again_noop = { pressed: themePressed(), dark: root.classList.contains("dark") };
  byId("theme-toggle").click();          // header toggle
  await tick();
  r.theme.after_header = { pressed: themePressed(), dark: root.classList.contains("dark") };

  serverUp = false;
  byId("set-health-refresh").click();
  await tick();
  r.offline_ai = ai();
  r.offline_latency = byId("set-sum-latency").textContent;
  r.offline_state = byId("set-health-state").textContent;
  console.log(JSON.stringify(r));
})();
