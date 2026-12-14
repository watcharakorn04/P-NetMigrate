// Runs the real frontend/static/js/app.js + topology.js against a minimal stub DOM and in-memory APIs.
// usage: node topology_harness.js <app.js> <topology.js> <samples dir> <analyze result .json> [<tailor result .json>]
// Flow: initial state -> Use samples (real sample files) -> drag & drop (dedupe, .zip, ignored type) ->
// remove pill -> Analyze (answer = a real /api/topology/analyze response written by the pytest fixture) ->
// Export JSON / Download SVG -> Clear. Prints one JSON report.
const fs = require("fs");
const path = require("path");
const appSrc = fs.readFileSync(process.argv[2], "utf8");
const topoSrc = fs.readFileSync(process.argv[3], "utf8");
const samplesDir = process.argv[4];
const ANALYZE = JSON.parse(fs.readFileSync(process.argv[5], "utf8"));
const TAILOR = process.argv[6] ? JSON.parse(fs.readFileSync(process.argv[6], "utf8")) : null;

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
    click() { this.dispatchEvent({ type: "click", preventDefault() {}, stopPropagation() {} }); },
    getAttribute(k) { return this.attrs[k]; }, setAttribute(k, v) { this.attrs[k] = String(v); }, removeAttribute(k) { delete this.attrs[k]; },
    offsetWidth: 288, offsetHeight: 160, focus() { global.document.activeElement = this; this.dispatchEvent({ type: "focus" }); }, getBoundingClientRect() { return { left: 0, top: 0, width: 1000, height: 600 }; },
    appendChild(c) { this.children.push(c); return c; }, removeChild(c) { this.children = this.children.filter((x) => x !== c); return c; }, replaceChildren() { this.children = []; }, remove() {},
  };
}
const find = (n, pred, out = []) => { if (pred(n)) out.push(n); n.children.forEach((c) => find(c, pred, out)); return out; };
const withAttr = (n, k) => find(n, (x) => x.attrs[k] !== undefined);

const nodes = {};
const byId = (id) => (nodes[id] = nodes[id] || node("div", id));
byId("adv-level").value = "1";
["topo-queue-wrap", "topo-result", "topo-detail"].forEach((i) => byId(i).classList.add("hidden"));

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
    topo_shared: "SHARED", topo_stub_no_port: "NO_PORT", stub_unuploaded: "NOT UPLOADED", stub_external: "EXTERNAL",
    dir_uplink: "UP (out)", dir_downlink: "DOWN (in)", dir_peer: "PEER", dir_unknown: "DIR?", dirwhy_nat: "WHY_NAT",
    req_secrets: "{n} DROPPED", req_unmatched: "UNMATCHED", req_ai_blocked_secret: "AI BLOCKED", topo_role_rule: "ROLE_RULE", none: "NONE",
    topo_services_show: "SHOW {n}", topo_services_hide: "HIDE {n}", topo_evidence: "EVIDENCE", dirtip_uplink: "{node} LEAVES TO {peer}",
    dirtip_downlink: "{peer} ENTERS {node}", dirside_uplink: "WAN SIDE", dirside_downlink: "LAN SIDE",
    topo_ai_copy_empty: "AI_COPY_EMPTY", toast_copied: "COPIED", adv_filter_none: "NO_MATCH", adv_filter_count: "{shown}/{total}" } };
// HARNESS_I18N: a .json with the real UI strings, so label widths are the ones users see.
if (process.env.HARNESS_I18N) Object.assign(global.window.NM_I18N, JSON.parse(fs.readFileSync(process.env.HARNESS_I18N, "utf8")));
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

const posts = [], tailorPosts = [];
const json = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
const fetched = [];
global.fetch = (url, opts) => {
  fetched.push(url);
  if (url.startsWith("/api/health")) return json({ ai_available: false, message: "ok" });
  const m = url.match(/^\/static\/samples\/(\w+_sample\.txt)$/);
  if (m) { const t = fs.readFileSync(path.join(samplesDir, m[1]), "utf8"); return Promise.resolve({ ok: true, blob: () => Promise.resolve({ _t: t }) }); }
  if (url.startsWith("/api/topology/describe")) return json({ available: true, text: "AI EXPLANATION TEXT" });
  if (url.startsWith("/api/topology/tailor")) { tailorPosts.push(opts.body.m.map(([k, v, n]) => [k, n || v])); return json(TAILOR); }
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

  // v0.6.20: directions, stubs, audit and the tailored advisory
  const map = byId("topo-map"), services = byId("topo-services");
  const rect = (n) => ["x", "y", "width", "height"].map((k) => Number(n.attrs[k]));
  // a node is two boxes: the icon and the text under it
  const boxes = () => [...withAttr(map, "data-stub"), ...withAttr(map, "data-device")].flatMap((g) => g.children.filter((c) => c.attrs["data-part"]).map(rect));
  const details = (g) => g.attrs["aria-label"];   // what the details card says (a <title> in the .svg file)
  const view = () => ({ hidden: services.classList.contains("hidden"), label: byId("topo-services-label").textContent, pressed: services.attrs["aria-pressed"],
    stubs: withAttr(map, "data-stub").map((g) => g.attrs["data-stub"]), stub_links: withAttr(map, "data-stub-link").map((g) => g.attrs["data-stub-link"]),
    label_boxes: withAttr(map, "data-edge-label").map((g) => { const a = g.children[0].attrs; return [a.x, a.y, a.width, a.height].map(Number); }),
    names: [...withAttr(map, "data-stub"), ...withAttr(map, "data-device")].map((g) => g.children.filter((c) => c.tagName === "text").map((c) => c.textContent)),
    boxes: boxes(), canvas: map.children[0].attrs.viewBox.split(" ").slice(2).map(Number),
    labels: withAttr(map, "data-edge-label").map((g) => [g.attrs["data-edge-label"], g.children.filter((c) => c.tagName === "text").map((c) => c.textContent).join("|")]) });
  r.map_default = view();
  services.click();   // the service nodes join the map
  r.map_services = view();
  r.map = { stubs: withAttr(map, "data-stub").map((g) => [g.attrs["data-stub"], g.attrs["data-stub-status"], details(g)]),
    stub_links: withAttr(map, "data-stub-link").map((g) => [g.attrs["data-stub-link"], g.attrs["data-link-direction"], details(g)]),
    link_directions: withAttr(map, "data-link-kind").map((g) => g.attrs["data-link-direction"]) };
  // icons, and the details card: hover shows it, a click keeps it, × / Escape / a click beside the items closes it
  const card = byId("topo-detail"), open = () => !card.classList.contains("hidden"), fire = (n, type, extra) => n.dispatchEvent({ type, clientX: 900, clientY: 500, preventDefault() {}, stopPropagation() {}, ...extra });
  r.icons = [...withAttr(map, "data-stub"), ...withAttr(map, "data-device")].map((g) => [g.attrs["data-device"] || g.attrs["data-stub"], g.attrs["data-icon"], g.children.some((c) => c.tagName === "path")]);
  r.titles_on_page = find(map, (n) => n.tagName === "title").length;
  const item = withAttr(map, "data-link-kind")[0], label = withAttr(map, "data-edge-label")[0];
  if (item) {
    const d = r.detail = { before: open() };
    fire(item, "mouseenter");
    Object.assign(d, { hover: open(), text: card.textContent, aria: details(item), active: item.attrs["data-active"], passive: card.classList.contains("pointer-events-none"),
      at: { left: card.style.left, top: card.style.top, bottom: card.style.bottom } });
    fire(item, "mouseleave");
    d.after_leave = [open(), item.attrs["data-active"] === undefined];
    item.click(); fire(item, "mouseleave"); fire(label, "mouseenter");
    d.pinned = [open(), card.classList.contains("pointer-events-none"), card.textContent.includes(details(item).split(" — ")[0])];
    find(card, (n) => n.tagName === "button")[0].click();
    d.closed_by_button = !open();
    item.click(); fire(item, "keydown", { key: "Escape" });
    d.closed_by_escape = !open();
    fire(item, "keydown", { key: "Enter" });
    d.opened_by_enter = open();
    map.children[0].click();
    d.closed_by_background = !open();
    label.click();
    d.label_highlights = withAttr(map, "data-active").map((g) => Object.keys(g.attrs)[0]);
    services.click();   // the map is drawn again: no card may point at an item that is gone
    d.closed_by_redraw = !open();
    services.click();
  }
  // v0.6.24: a click / Enter on a node highlights it with its links and neighbours; the card keeps clear of them
  const nodesOnMap = () => [...withAttr(map, "data-stub"), ...withAttr(map, "data-device")], nameOf = (g) => g.attrs["data-device"] || g.attrs["data-stub"];
  const texts = (g) => g.children.filter((c) => c.tagName === "text").map((c) => c.textContent).join("|");
  const links = () => [...withAttr(map, "data-link-kind"), ...withAttr(map, "data-stub-link")], lit = (g) => g.attrs["data-dimmed"] === undefined;
  const focusState = () => ({ card: open(), title: card.textContent, focused: withAttr(map, "data-focused").map(nameOf), rings: withAttr(map, "data-focus-ring").length,
    lit_nodes: nodesOnMap().filter(lit).map(nameOf), lit_links: links().filter(lit).map((g) => details(g).split("\n")[0]),
    lit_labels: withAttr(map, "data-edge-label").filter(lit).map(texts), dimmed: withAttr(map, "data-dimmed").length, faded: withAttr(map, "opacity").length,
    pressed: withAttr(map, "aria-pressed").filter((g) => g.attrs["aria-pressed"] === "true").map((g) => nameOf(g) || details(g).split("\n")[0]), status: byId("topo-view-status").textContent });
  r.focus = { lines: links().map((g) => [details(g).split("\n")[0], g.children[0].attrs.d]), nodes: {}, none: focusState() };
  nodesOnMap().forEach((g) => {
    g.click();
    r.focus.nodes[nameOf(g)] = { ...focusState(), at: [card.style.left, card.style.top].map(parseFloat), own: g.children.filter((c) => c.attrs["data-part"]).map(rect),
      label_boxes: withAttr(map, "data-edge-label").map((l) => ({ text: texts(l), lit: lit(l), box: rect(l.children[0]) })),
      lit_boxes: nodesOnMap().filter(lit).flatMap((n) => n.children.filter((c) => c.attrs["data-part"]).map(rect)) };
    g.click();
  });
  r.focus.same_node_again = focusState();
  const first = withAttr(map, "data-device")[0], f = r.focus, press = (key, n = first) => fire(n, "keydown", { key });
  press("Enter"); f.enter = focusState(); press("Enter"); f.enter_again = focusState();
  press(" "); press("Escape"); f.escape = focusState();
  first.click(); map.children[0].click(); f.background = focusState();
  first.click(); find(card, (n) => n.tagName === "button")[0].click();
  f.card_closed = { ...focusState(), focus_back: global.document.activeElement === first };
  press("Escape"); f.card_closed_escape = focusState();
  first.click(); card.dispatchEvent({ type: "keydown", key: "Escape" }); f.escape_in_card = focusState();
  if (item) {
    first.click();
    const mine = links().find(lit), other = links().find((g) => !lit(g));
    mine.click(); f.own_link = { ...focusState(), clicked: details(mine).split("\n")[0] };
    if (other) { other.click(); f.other_link = { ...focusState(), clicked: details(other).split("\n")[0] }; }
    map.children[0].click();
  }
  first.click();
  const had = downloads.length;
  byId("topo-export-svg").click(); byId("topo-export-json").click();
  f.svg = downloads[had].text; f.json = JSON.parse(downloads[had + 1].text).map_view; f.shown = focusState();
  services.click(); f.redraw = focusState(); services.click();
  r.stub_rows = byId("topo-stubs").children.map((tr) => [tr.attrs["data-stub-row"], tr.textContent]);
  r.stubs_count = byId("topo-stubs-count").textContent;
  r.link_table_directions = withAttr(byId("topo-links"), "data-direction").map((b) => b.attrs["data-direction"]);
  r.link_table_peer_directions = withAttr(byId("topo-links"), "data-peer-direction").map((b) => b.attrs["data-peer-direction"]);
  r.link_tips = byId("topo-links").children.map((tr) => find(tr, (x) => x.attrs["data-direction"] || x.attrs["data-peer-direction"]).map((b) => b.title));
  r.stub_tips = withAttr(byId("topo-stubs"), "data-direction").map((b) => b.title);
  r.card_tips = withAttr(devs, "data-direction").map((b) => b.title);
  r.card_directions = withAttr(devs, "data-direction").map((b) => b.attrs["data-direction"]);
  const linkRows = byId("topo-links").children.filter((tr) => tr.attrs["data-link-row"]);   // not the empty-state row
  r.layout = { ports: find(devs, (x) => x.classList.contains("nm-port")).map((li) => li.children.map((c) => c.className)),
    link_ends: linkRows.map((tr) => tr.children[0].children[0].children.map((c) => c.textContent)),
    link_directions: linkRows.map((tr) => tr.children[4].children[0].children.map((c) => Object.keys(c.attrs)[0] || c.tagName.toUpperCase())),
    peer_lines: byId("topo-stubs").children.filter((tr) => tr.attrs["data-stub-row"]).map((tr) => tr.children[0].children.length) };
  const auditState = () => ({ ids: withAttr(byId("audit-list"), "data-finding").map((li) => li.attrs["data-finding"]),
    counts: withAttr(byId("audit-counts"), "data-audit-count").map((b) => b.textContent.trim().split(" ").pop()), text: byId("audit-list").textContent });
  r.audit = auditState();
  // v0.6.22: layer filter
  if (services.attrs["aria-pressed"] === "true") services.click();
  const toggles = () => Object.fromEntries(["cross", "stubs", "unlinked"].map((k) => { const b = byId("topo-toggle-" + k);
    return [k, b.classList.contains("hidden") ? null : [b.textContent, b.attrs["aria-pressed"]]]; }));
  const snap = () => {
    const empty = !map.children[0].attrs.viewBox;
    const tables = { links: byId("topo-links").children.filter((tr) => tr.attrs["data-link-row"]).map((tr) => [tr.children[0].textContent, !!tr.attrs["data-cross-layer"]]),
      links_count: byId("topo-links-count").textContent, stub_rows: byId("topo-stubs").children.map((tr) => tr.attrs["data-stub-row"]).filter(Boolean),
      stubs_count: byId("topo-stubs-count").textContent };
    const before = downloads.length;
    byId("topo-export-svg").click(); byId("topo-export-json").click();
    const files = downloads.slice(before), svgFile = files.find((d) => d.name.endsWith(".svg"));
    return { status: byId("topo-view-status").textContent, toggles: toggles(), toggles_hidden: byId("topo-toggles").classList.contains("hidden"),
      lines: withAttr(map, "data-link-kind").map((g) => [details(g).split("\n")[0], g.children[0].attrs.d]), tables, svg_disabled: !!byId("topo-export-svg").disabled,
      pressed: ["all", "l3", "l2"].filter((x) => byId("topo-layer-" + x).attrs["aria-pressed"] === "true"),
      devices: withAttr(map, "data-device").map((g) => [g.attrs["data-device"], g.attrs["data-cross-layer"] === "true"]),
      links: withAttr(map, "data-link-kind").map((g) => [g.attrs["data-link-kind"], g.attrs["data-cross-layer"] === "true"]),
      view: empty ? null : view(), text: map.textContent,
      svg: svgFile ? { name: svgFile.name, text: svgFile.text } : null, json: JSON.parse(files.find((d) => d.name.endsWith(".json")).text) };
  };
  r.layers = { all: snap() };
  for (const x of ["l3", "l2"]) {
    byId("topo-layer-" + x).click();
    r.layers[x] = snap();
    byId("topo-toggle-cross").click();
    r.layers[x + "_no_cross"] = snap();
    byId("topo-toggle-unlinked").click();
    r.layers[x + "_unlinked"] = snap();
    byId("topo-toggle-cross").click(); byId("topo-toggle-unlinked").click();
  }
  byId("topo-layer-all").click();
  byId("topo-toggle-stubs").click();
  r.layers.no_stubs = snap();
  byId("topo-toggle-stubs").click();
  byId("topo-layer-l3").click();
  byId("topo-analyze").click();
  await tick(40);
  r.layers.after_new_analysis = byId("topo-layer-all").attrs["aria-pressed"];
  if (TAILOR) {
    const req = byId("req-text");
    r.req = { disabled_empty: byId("req-apply").disabled, standard: byId("adv-cisco_ios_xe").textContent };
    req.value = "no QoS"; req.dispatchEvent({ type: "input" });
    r.req.enabled = !byId("req-apply").disabled;
    byId("req-apply").click();
    await tick(40);
    r.req.posted = tailorPosts[0];
    r.req.result_hidden = byId("req-result").classList.contains("hidden");
    r.req.clauses = byId("req-clauses").children.map((li) => li.attrs["data-req-clause"]);
    r.req.notes = byId("req-notes").textContent;
    r.req.cisco = byId("adv-cisco_ios_xe").textContent;
    r.req.huawei = byId("adv-huawei_vrp").textContent;
    byId("req-reset").click();
    r.req.reset = { same: byId("adv-cisco_ios_xe").textContent === r.req.standard, hidden: byId("req-result").classList.contains("hidden") };
    const last = String(ANALYZE.devices.length - 1);
    byId("audit-device").value = last; byId("audit-device").dispatchEvent({ type: "change" });
    r.req.synced_device = byId("adv-device").value === last;
    r.audit_last = auditState().ids;
  }
  r.urls = fetched;

  byId("topo-clear").click();
  r.cleared = { pills: pills().length, ...state() };
  console.log(JSON.stringify(r));
})();
