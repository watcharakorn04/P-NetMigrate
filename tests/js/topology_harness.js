// Runs the real frontend/static/js/app.js + topology.js against a minimal stub DOM and in-memory APIs.
// usage: node topology_harness.js <app.js> <topology.js> <samples dir> <analyze result .json>
// Flow: initial state -> Use samples (real sample files) -> drag & drop (dedupe, .zip, ignored type) ->
// remove pill -> Analyze (answer = a real /api/topology/analyze response written by the pytest fixture) ->
// Export JSON / Download SVG -> Clear. Prints one JSON report.
const fs = require("fs");
const path = require("path");
const appSrc = fs.readFileSync(process.argv[2], "utf8");
const topoSrc = fs.readFileSync(process.argv[3], "utf8");
const samplesDir = process.argv[4];
const ANALYZE = JSON.parse(fs.readFileSync(process.argv[5], "utf8"));

function node(tag, id) {
  const classes = new Set();
  return {
    tagName: tag || "div", id: id || "", value: "", checked: false, disabled: false, colSpan: 1,
    type: "", title: "", style: {}, attrs: {}, children: [], listeners: {}, _text: "",
    get className() { return [...classes].join(" "); },
    set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c)); },
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c),
      toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); } },
    get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); },
    set textContent(v) { this._text = String(v); this.children = []; },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    dispatchEvent(ev) { (this.listeners[ev.type] || []).forEach((f) => f(ev)); return true; },
    click() { this.dispatchEvent({ type: "click", preventDefault() {} }); },
    getAttribute(k) { return this.attrs[k]; }, setAttribute(k, v) { this.attrs[k] = String(v); },
    appendChild(c) { this.children.push(c); return c; }, replaceChildren() { this.children = []; }, remove() {},
  };
}
const find = (n, pred, out = []) => { if (pred(n)) out.push(n); n.children.forEach((c) => find(c, pred, out)); return out; };
const withAttr = (n, k) => find(n, (x) => x.attrs[k] !== undefined);

const nodes = {};
const byId = (id) => (nodes[id] = nodes[id] || node("div", id));
byId("adv-level").value = "1";
["topo-queue-wrap", "topo-result"].forEach((i) => byId(i).classList.add("hidden"));

class FakeFile {
  constructor(parts, name) { this.name = name; this._t = parts.map((p) => (typeof p === "string" ? p : p._t)).join(""); }
  text() { return Promise.resolve(this._t); }
}
const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/"/g, "&quot;");
class FakeSerializer {
  serializeToString(n) {
    const attrs = Object.entries(n.attrs).map(([k, v]) => ` ${k}="${esc(v)}"`).join("");
    const xmlns = n.tagName === "svg" ? ` xmlns="${n.ns}"` : "";
    return `<${n.tagName}${xmlns}${attrs}>${esc(n._text)}${n.children.map((c) => this.serializeToString(c)).join("")}</${n.tagName}>`;
  }
}

global.window = { NM_LANG: "en", isSecureContext: true,
  NM_I18N: { topo_queue_count: "{n} QUEUED", topo_ignored: "{n} IGNORED", topo_remove: "REMOVE", topo_vendor_zip: "ZIP",
    topo_vendor_pending: "PENDING", topo_vendor_unknown_short: "UNKNOWN", topo_vendor_unknown: "vendor?", topo_map: "MAP",
    topo_link_l3: "L3", topo_link_bgp: "BGP", topo_link_desc: "DESC", topo_vlan_multi: "MULTI", topo_vlan_single: "SINGLE",
    topo_shared: "SHARED", topo_role_rule: "ROLE_RULE", none: "NONE",
    topo_ai_copy_empty: "AI_COPY_EMPTY", toast_copied: "COPIED", adv_filter_none: "NO_MATCH", adv_filter_count: "{shown}/{total}" } };
const clipboard = [];
Object.defineProperty(global, "navigator", { value: { userAgent: "harness", clipboard: { writeText: (s) => { clipboard.push(s); return Promise.resolve(); } } }, configurable: true });
global.CustomEvent = function (type) { this.type = type; };
global.setInterval = () => 0;
global.location = { search: "" };
global.File = FakeFile;
global.XMLSerializer = FakeSerializer;
global.document = { getElementById: byId, querySelectorAll: () => [], querySelector: () => null,
  createElement: (tag) => node(tag), createElementNS: (ns, tag) => Object.assign(node(tag), { ns }),
  addEventListener() {}, dispatchEvent() {}, body: node("body") };

const posts = [];
const json = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
global.fetch = (url, opts) => {
  if (url.startsWith("/api/health")) return json({ ai_available: false, message: "ok" });
  const m = url.match(/^\/static\/samples\/(\w+_sample\.txt)$/);
  if (m) { const t = fs.readFileSync(path.join(samplesDir, m[1]), "utf8"); return Promise.resolve({ ok: true, blob: () => Promise.resolve({ _t: t }) }); }
  if (url.startsWith("/api/topology/describe")) return json({ available: true, text: "AI EXPLANATION TEXT" });
  if (url.startsWith("/api/topology/analyze")) { posts.push(opts.body.m.map(([k, v, n]) => [k, n])); return json(ANALYZE); }
  return json({}, 404);
};
global.FormData = class { constructor() { this.m = []; } append(k, v, n) { this.m.push([k, v, n]); } };

const tick = (ms = 20) => new Promise((res) => setTimeout(res, ms));
eval(appSrc);
const downloads = [];
window.NM.download = (name, text, type) => downloads.push({ name, text, type });
eval(topoSrc);

const pills = () => byId("topo-queue").children.map((li) => ({ name: li.attrs["data-topo-file"],
  vendor: li.children[0].attrs["data-vendor-badge"], label: li.children[0].textContent,
  dark: li.children[0].className.includes("dark:bg-"), remove: li.children[2].attrs["data-topo-remove"],
  aria: li.children[2].attrs["aria-label"] }));
const state = () => ({ wrap_hidden: byId("topo-queue-wrap").classList.contains("hidden"), count: byId("topo-file-list").textContent,
  analyze_disabled: byId("topo-analyze").disabled, clear_disabled: byId("topo-clear").disabled });

(async () => {
  const r = {};
  r.initial = state();

  byId("topo-samples").click();
  await tick(60);
  r.samples = { pills: pills(), ...state() };

  const dz = byId("topo-dropzone");
  dz.dispatchEvent({ type: "dragover", preventDefault() {} });
  r.drag_highlight = dz.classList.contains("border-teal-500");
  dz.dispatchEvent({ type: "dragleave", preventDefault() {} });
  r.drag_cleared = !dz.classList.contains("border-teal-500");
  const huawei = fs.readFileSync(path.join(samplesDir, "huawei_sample.txt"), "utf8");
  const dropped = [new FakeFile([huawei], "core.cfg"), new FakeFile(["%PDF"], "notes.pdf"), new FakeFile(["PK"], "bundle.zip"),
    new FakeFile(["hostname X\n!\n"], "cisco_sample.txt"), new FakeFile(["just text"], "mystery.txt")];
  dz.dispatchEvent({ type: "drop", preventDefault() {}, dataTransfer: { files: dropped } });
  r.drop_pending = pills().filter((p) => p.vendor === "pending").length;
  await tick(60);
  r.drop = { pills: pills(), error: byId("topo-error").textContent, ...state() };

  const zip = byId("topo-queue").children.find((li) => li.attrs["data-topo-file"] === "bundle.zip");
  zip.children[2].click();
  const odd = byId("topo-queue").children.find((li) => li.attrs["data-topo-file"] === "mystery.txt");
  odd.children[2].click();
  r.after_remove = pills().map((p) => p.name);

  byId("topo-analyze").click();
  await tick(60);
  r.posted = posts[0];
  r.result_visible = !byId("topo-result").classList.contains("hidden");
  r.empty_hidden = byId("topo-empty").classList.contains("hidden");
  r.summary = ["devices", "links", "vlans", "findings"].map((k) => byId("topo-sum-" + k).textContent);
  const devs = byId("topo-devices");
  r.device_vendor_badges = withAttr(devs, "data-vendor-badge").map((b) => [b.attrs["data-vendor-badge"], b.textContent, b.className.includes("dark:bg-")]);
  r.device_role_badges = withAttr(devs, "data-role-badge").map((b) => [b.attrs["data-role-badge"], b.className.includes("dark:bg-")]);
  r.link_rows = byId("topo-links").children.map((tr) => tr.attrs["data-link-row"]);
  r.link_badges = withAttr(byId("topo-links"), "data-link-kind").map((b) => [b.attrs["data-link-kind"], b.textContent]);
  r.links_count = byId("topo-links-count").textContent;
  r.vlan_reach = withAttr(byId("topo-vlans"), "data-vlan-reach").map((b) => b.attrs["data-vlan-reach"]);
  r.advisory_cisco = byId("adv-cisco_ios_xe").textContent;
  r.adv_options = byId("adv-device").children.length;

  // v0.6.16: Copy AI explanation (disabled until there is text) and the advisory quick filter
  const toasts = () => byId("nm-toasts").children.map((c) => c.textContent);
  r.ai_copy = { disabled_after_analyze: byId("topo-ai-copy").disabled };
  byId("topo-ai-copy").click();
  r.ai_copy.empty_toast = toasts().slice(-1)[0];
  r.ai_copy.clipboard_before = clipboard.length;
  byId("topo-ai").click();
  await tick(40);
  r.ai_copy.enabled_after_ai = !byId("topo-ai-copy").disabled;
  byId("topo-ai-copy").click();
  await tick(20);
  r.ai_copy.clipboard = clipboard.slice();
  r.ai_copy.copied_toast = toasts().slice(-1)[0];

  const advFilter = byId("adv-filter");
  const filterAdv = (v) => { advFilter.value = v; advFilter.dispatchEvent({ type: "input" }); };
  const full = { cisco: byId("adv-cisco_ios_xe").textContent, huawei: byId("adv-huawei_vrp").textContent };
  const term = (full.cisco.split("\n").find((l) => l.trim() && !/^[!#]/.test(l.trim())) || "").trim().split(/\s+/)[0];
  filterAdv(term.toUpperCase());
  r.adv_filter = { term, full, cisco: byId("adv-cisco_ios_xe").textContent, huawei: byId("adv-huawei_vrp").textContent,
    count_cisco: byId("adv-count-cisco_ios_xe").textContent, count_huawei: byId("adv-count-huawei_vrp").textContent };
  filterAdv("zzz-no-such-command");
  r.adv_filter.none = { cisco: byId("adv-cisco_ios_xe").textContent, count: byId("adv-count-cisco_ios_xe").textContent };
  filterAdv(term);
  byId("adv-level").value = "2";
  byId("adv-level").dispatchEvent({ type: "change" });
  r.adv_filter.kept_after_level = { value: advFilter.value, cisco: byId("adv-cisco_ios_xe").textContent };
  byId("adv-level").value = "1";
  byId("adv-level").dispatchEvent({ type: "change" });
  filterAdv("");
  r.adv_filter.cleared = { cisco: byId("adv-cisco_ios_xe").textContent === full.cisco,
    huawei: byId("adv-huawei_vrp").textContent === full.huawei, count: byId("adv-count-cisco_ios_xe").textContent };

  byId("topo-export-json").click();
  byId("topo-export-svg").click();
  r.downloads = downloads.map((d) => ({ name: d.name, type: d.type }));
  r.export_json = JSON.parse(downloads[0].text);
  r.export_svg = downloads[1].text;

  byId("topo-clear").click();
  r.cleared = { pills: pills().length, ...state() };
  console.log(JSON.stringify(r));
})();
