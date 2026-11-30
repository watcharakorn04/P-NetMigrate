// Runs the real frontend/static/js/app.js + hardware.js against a minimal stub DOM and in-memory APIs.
// usage: node hardware_harness.js <app.js> <hardware.js>
// Flow: initial load (mapped devices) -> catalogue filters -> Use model -> Load sample commands (both
// vendors) -> Check (fake /api/hardware/check result). Prints one JSON report.
// usage with a 4th argument: node hardware_harness.js <app.js> <hardware.js> preselect=<id>|query=<id>
// starts in "From catalogue" mode with ?device=<id> (data attribute or query string) and reports the preselection.
const fs = require("fs");
const appSrc = fs.readFileSync(process.argv[2], "utf8");
const hwSrc = fs.readFileSync(process.argv[3], "utf8");

function node(tag, id) {
  const classes = new Set();
  return {
    tagName: (tag || "div").toUpperCase(), id: id || "", value: "", checked: false, disabled: false,
    type: "", title: "", style: {}, attrs: {}, children: [], listeners: {}, _text: "", scrolled: null, focused: false,
    get className() { return [...classes].join(" "); },
    set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c)); },
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c),
      toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); } },
    get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); },
    set textContent(v) { this._text = String(v); this.children = []; },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    dispatchEvent(ev) { (this.listeners[ev.type] || []).forEach((f) => f(ev)); return true; },
    click() { this.dispatchEvent({ type: "click", preventDefault() {} }); },
    focus() { this.focused = true; }, scrollIntoView(o) { this.scrolled = o; },
    getAttribute(k) { return this.attrs[k]; }, setAttribute(k, v) { this.attrs[k] = String(v); },
    appendChild(c) { this.children.push(c); return c; }, replaceChildren() { this.children = []; }, remove() {},
  };
}

const nodes = {};
const byId = (id) => (nodes[id] = nodes[id] || node("div", id));
byId("hw-vendor").value = "huawei_vrp";
byId("hw-model").value = "isr4321";
["hw-text-wrap", "hw-model"].forEach((i) => byId(i).classList.add("hidden"));

function radio(name, value, checked) { const r = node("input"); r.attrs.name = name; r.value = value; r.checked = checked; return r; }
const srcRadios = [radio("hw-src", "history", true), radio("hw-src", "text", false)];
const PRE = (process.argv[4] || "").split("=");   // ["preselect"|"query", "<id>"]
const tgtRadios = PRE[0] ? [radio("hw-tgt", "device", false), radio("hw-tgt", "model", true)]
  : [radio("hw-tgt", "device", true), radio("hw-tgt", "model", false)];
if (PRE[0] === "preselect") byId("hw-form").setAttribute("data-preselect-device", PRE[1]);
if (PRE[0]) { byId("hw-device").classList.add("hidden"); byId("hw-model").classList.remove("hidden"); }

const CATALOG = [["isr4321", "cisco_ios_xe", "router"], ["c9200l-24t-4g", "cisco_ios_xe", "switch"],
  ["ar6120", "huawei_vrp", "router"], ["s5735-l24t4x", "huawei_vrp", "switch"], ["s5735-l48t4x", "huawei_vrp", "switch"]];
const rows = CATALOG.map(([k, v, kind]) => {
  const tr = node("tr"); tr.attrs["data-hw-row"] = ""; tr.attrs["data-vendor"] = v; tr.attrs["data-kind"] = kind; tr.key = k;
  // v0.6.16: search text, model key / display name and the hidden "Selected" badge, as hardware.html renders them
  tr.attrs["data-hw-key"] = k; tr.attrs["data-hw-display"] = "Model " + k.toUpperCase();
  tr.attrs["data-search"] = (k + " " + v + " " + kind).toLowerCase();
  tr.badge = node("span"); tr.badge.classList.add("hidden");
  tr.querySelector = (sel) => (sel === "[data-hw-selected-badge]" ? tr.badge : null);
  return tr;
});
const useBtns = CATALOG.map(([k]) => { const b = node("button"); b.attrs["data-hw-use-model"] = k; return b; });
const filterBtns = ["all", "cisco_ios_xe", "huawei_vrp", "router", "switch"].map((f) => {
  const b = node("button"); b.attrs["data-hw-filter"] = f; b.attrs["aria-pressed"] = f === "all" ? "true" : "false"; return b; });

function qsa(sel) {
  if (sel === 'input[name="hw-src"]') return srcRadios;
  if (sel === 'input[name="hw-tgt"]') return tgtRadios;
  if (sel === "[data-hw-filter]") return filterBtns;
  if (sel === "[data-hw-row]") return rows;
  if (sel === "[data-hw-use-model]") return useBtns;
  return [];
}
function qs(sel) {
  const m = sel.match(/^input\[name="(hw-src|hw-tgt)"\]:checked$/);
  if (m) return (m[1] === "hw-src" ? srcRadios : tgtRadios).find((r) => r.checked);
  return null;
}

global.window = { NM_LANG: "en", isSecureContext: true,
  NM_I18N: { hw_sample_loaded: "SAMPLE_LOADED", hw_util: "UTIL", hw_util_label: "{used} / {total} ports",
    hw_util_over: "{n} OVER", hw_status_pass: "PASS", hw_status_action: "ACTION", hw_status_fail: "FAIL",
    hw_virtual_none: "NONE", hw_state_active: "Active", hw_state_prepared: "Prepared", hw_state_unused: "Unused",
    hw_out_of_range: "OOR", hw_trim: "TRIM", hw_shortfall: "SHORT", hw_not_on_model: "not on model",
    hw_capacity: "CAP", hw_declared: "DECL", inv_model_none: "none", dep_pick_conversion: "PICK", empty_input: "EMPTY",
    hw_pick_device: "PICKDEV", hw_selected_toast: "{model} SELECTED" } };
global.CustomEvent = function (type) { this.type = type; };
global.setInterval = () => 0;
global.location = { search: PRE[0] === "query" ? "?device=" + PRE[1] : "" };
global.document = { getElementById: byId, querySelectorAll: qsa, querySelector: qs, createElement: (tag) => node(tag),
  addEventListener() {}, dispatchEvent() {}, body: node("body") };

const DEVICES = [
  { id: 1, name: "SW-ACCESS-01", model: "c9200l-24t-4g", model_name: "Cisco Catalyst 9200L-24T-4G" },
  { id: 2, name: "CORE-RTR-01", model: "isr4331", model_name: "Cisco ISR 4331" },
  { id: 3, name: "LAB-UNKNOWN", model: "", model_name: "" },
];
const CHECK = { model: { key: "isr4321", display: "Cisco ISR 4321", vendor: "cisco_ios_xe", kind: "router", capacity: 2, ranges: ["GigabitEthernet0/0/0-1"] },
  verdict: "incompatible", verdict_th: "x", verdict_en: "Not compatible", capacity: 2, declared: 4, active: 3, prepared: 1, unused: 0,
  out_of_range: ["GigabitEthernet1/0/1"], trim_candidates: [], shortfall: 1, matched: 0,
  ports: [{ name: "GigabitEthernet1/0/1", state: "active", exists: false }], virtual_skipped: ["Loopback0", "Vlan10"], device: null };
const posts = [];
const json = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
global.fetch = (url, opts) => {
  if (url.startsWith("/api/health")) return json({ ai_available: false, message: "ok" });
  if (url.startsWith("/api/history")) return json({ items: [] });
  if (url.startsWith("/api/devices")) return json({ items: DEVICES });
  if (url.startsWith("/api/hardware/check")) {
    const fd = {}; for (const [k, v] of opts.body.entries()) fd[k] = v; posts.push(fd); return json(CHECK);
  }
  return json({}, 404);
};
global.FormData = class { constructor() { this.m = []; } append(k, v) { this.m.push([k, String(v)]); } entries() { return this.m; } };

const tick = (ms = 20) => new Promise((res) => setTimeout(res, ms));
eval(appSrc);
eval(hwSrc);

(async () => {
  await tick();
  if (PRE[0]) {
    console.log(JSON.stringify({ device: byId("hw-device").value, target: tgtRadios.find((r) => r.checked).value,
      device_hidden: byId("hw-device").classList.contains("hidden"), model_hidden: byId("hw-model").classList.contains("hidden") }));
    return;
  }
  const r = {};
  r.mapped = byId("hw-sum-mapped").textContent;
  r.device_options = byId("hw-device").children.map((o) => ({ value: o.value, disabled: o.disabled }));

  const visible = () => rows.filter((x) => !x.classList.contains("hidden")).map((x) => x.key);
  const pressed = () => filterBtns.filter((b) => b.attrs["aria-pressed"] === "true").map((b) => b.attrs["data-hw-filter"]);
  r.filters = {};
  for (const f of ["cisco_ios_xe", "huawei_vrp", "router", "switch", "all"]) {
    filterBtns.find((b) => b.attrs["data-hw-filter"] === f).click();
    r.filters[f] = { visible: visible(), pressed: pressed() };
  }

  // live catalogue search, alone and combined with a pill; the empty-state line follows the visible count
  const search = byId("hw-catalog-search");
  const typeSearch = (v) => { search.value = v; search.dispatchEvent({ type: "input" }); };
  r.search = {};
  typeSearch("S5735");
  r.search.s5735 = { visible: visible(), empty_hidden: byId("hw-catalog-empty").classList.contains("hidden") };
  filterBtns.find((b) => b.attrs["data-hw-filter"] === "cisco_ios_xe").click();
  r.search.s5735_cisco = { visible: visible(), empty_hidden: byId("hw-catalog-empty").classList.contains("hidden") };
  filterBtns.find((b) => b.attrs["data-hw-filter"] === "all").click();
  typeSearch("huawei switch");
  r.search.multi_term = visible();
  typeSearch("");
  r.search.cleared = { visible: visible(), empty_hidden: byId("hw-catalog-empty").classList.contains("hidden") };

  const selected = () => rows.filter((x) => x.attrs["data-hw-selected"] === "true").map((x) => x.key);
  const toasts = () => byId("nm-toasts").children.map((c) => c.textContent);
  useBtns.find((b) => b.attrs["data-hw-use-model"] === "s5735-l24t4x").click();
  const sel = rows.find((x) => x.key === "s5735-l24t4x");
  r.selected = { keys: selected(), tinted: sel.classList.contains("bg-emerald-50/70") && sel.classList.contains("dark:bg-emerald-500/10"),
    badge_visible: !sel.badge.classList.contains("hidden"),
    others_plain: rows.filter((x) => x !== sel).every((x) => !x.classList.contains("bg-emerald-50/70") && x.badge.classList.contains("hidden")),
    toast: toasts() };
  useBtns.find((b) => b.attrs["data-hw-use-model"] === "ar6120").click();
  r.selected_moves = { keys: selected(), old_badge_hidden: sel.badge.classList.contains("hidden") };
  byId("hw-model").value = "c9200l-24t-4g";
  byId("hw-model").dispatchEvent({ type: "change" });
  r.selected_by_select = selected();
  useBtns.find((b) => b.attrs["data-hw-use-model"] === "s5735-l24t4x").click();
  r.use_model = { tgt: tgtRadios.find((x) => x.checked).value, model: byId("hw-model").value,
    model_hidden: byId("hw-model").classList.contains("hidden"), device_hidden: byId("hw-device").classList.contains("hidden"),
    scrolled: byId("hw-form").scrolled, focused: byId("hw-model").focused };

  byId("hw-sample").click();
  r.sample_huawei = byId("hw-text").value;
  r.sample_note = byId("hw-sample-note").textContent;
  byId("hw-vendor").value = "cisco_ios_xe";
  byId("hw-sample").click();
  r.sample_cisco = byId("hw-text").value;

  // check the pasted Cisco sample against a catalogue model
  srcRadios.forEach((x) => { x.checked = x.value === "text"; });
  byId("hw-model").value = "isr4321";
  byId("hw-check").click();
  await tick();
  r.post = posts[0];
  r.result_visible = !byId("hw-result").classList.contains("hidden");
  r.status = { text: byId("hw-status-badge").textContent, status: byId("hw-status-badge").attrs["data-status"],
    dark: byId("hw-status-badge").className.includes("dark:bg-rose-900/40") };
  r.util_label = byId("hw-util-label").textContent;
  r.util_aria = byId("hw-util").attrs["aria-label"];
  r.widths = ["active", "prepared", "unused"].map((k) => byId("hw-util-" + k).style.width);
  r.over = byId("hw-util-over").textContent;
  r.matched = byId("hw-matched").textContent;
  r.virtual_count = byId("hw-virtual-count").textContent;
  r.virtual_badges = byId("hw-virtual").children.map((c) => c.textContent);
  console.log(JSON.stringify(r));
})();
