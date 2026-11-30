// Runs the real frontend/static/js/app.js + batch.js against a minimal stub DOM.
// usage: node batch_harness.js <app.js> <batch.js>
// Flow: pick the Rule Only mode card -> try the disabled AI Only card -> Load sample batch ->
// Start queue -> open Preview on the first converted file -> Copy -> queue 3 more (not sent) ->
// "navigate away and back" (fresh DOM, batch.js re-run, same sessionStorage) -> Clear.
// Prints one JSON report.
const fs = require("fs");
const appSrc = fs.readFileSync(process.argv[2], "utf8");
const batchSrc = fs.readFileSync(process.argv[3], "utf8");

function node(tag, id) {
  const classes = new Set();
  return {
    tagName: (tag || "div").toUpperCase(), id: id || "", value: "", checked: false, disabled: false, type: "",
    title: "", href: "", colSpan: 1, style: {}, attrs: {}, children: [], listeners: {}, _text: "",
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
function walk(n, out = []) { out.push(n); n.children.forEach((c) => walk(c, out)); return out; }

const nodes = {};
const byId = (id) => (nodes[id] = nodes[id] || node("div", id));
byId("batch-mode").value = "hybrid";      // what the template pre-selects
byId("batch-direction").value = "auto";
const radios = ["hybrid", "rule_only", "ai_only"].map((m) => {
  const r = node("input"); r.value = m; r.checked = m === "hybrid"; r.disabled = m === "ai_only"; return r;
});

const session = {};   // sessionStorage survives the simulated navigation, the DOM does not
const sessionStorage = {
  getItem: (k) => (k in session ? session[k] : null),
  setItem: (k, v) => { session[k] = String(v); },
  removeItem: (k) => { delete session[k]; },
};
global.window = {
  NM_LANG: "en", isSecureContext: true, sessionStorage,
  NM_I18N: { batch_empty: "EMPTY", batch_progress: "Progress", batch_preview: "Preview", batch_preview_hide: "Hide",
    batch_preview_loading: "Loading", batch_sample_failed: "SAMPLE_FAIL", copy: "Copy", copied: "Copied", lines: "lines",
    prov_RULE: "Rule-based", prov_AI: "AI-generated (Review Required)", prov_SYSTEM: "System-generated",
    prov_UNCONVERTED: "Unconverted", prov_NOT_NEEDED: "Not Needed", status_done: "Done", status_review: "Review",
    status_queued: "Queued", batch_readd: "READD", view: "View", mode_rule_only: "Rule Only" },
};
global.CustomEvent = function (type, o) { this.type = type; this.detail = o && o.detail; };
global.setInterval = () => 0;
const clipboard = [];
Object.defineProperty(globalThis, "navigator", { configurable: true, value: { clipboard: { writeText: (t) => { clipboard.push(t); return Promise.resolve(); } } } });
global.document = {
  getElementById: byId,
  querySelectorAll: (sel) => (sel === 'input[name="batch-mode-card"]' ? radios : []),
  createElement: (tag) => node(tag),
  addEventListener() {}, dispatchEvent() {}, body: node("body"),
};
global.File = function (parts, name) { this.name = name; this.text = parts.join(""); this.size = this.text.length; };
global.FormData = function () { this.d = {}; this.append = (k, v, fname) => { this.d[k] = fname ? { name: fname, text: v.text } : v; }; };

const calls = [];
const json = (body) => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
const RESULT = {   // per sample file: what /api/batch/convert answers
  "sw-access-01.cfg": { coverage_percent: 100, provenance_counts: { RULE: 60, AI: 2, SYSTEM: 3, UNCONVERTED: 0, NOT_NEEDED: 1 }, secret_stripped_count: 1, warnings_count: 0 },
  "core-rtr-01.txt": { coverage_percent: 80, provenance_counts: { RULE: 50, AI: 0, SYSTEM: 4, UNCONVERTED: 6, NOT_NEEDED: 0 }, secret_stripped_count: 1, warnings_count: 3 },
  "huawei-dist-01.cfg": { coverage_percent: 90, provenance_counts: { RULE: 40, AI: 3, SYSTEM: 1, UNCONVERTED: 0, NOT_NEEDED: 0 }, secret_stripped_count: 2, warnings_count: 0 },
};
let nextId = 1;
global.fetch = (url, opts) => {
  calls.push({ url, body: opts && opts.body });
  if (url.startsWith("/api/health")) return json({ ai_available: false, message: "ok" });
  if (url.startsWith("/static/samples/batch/")) {
    const name = url.split("/").pop();
    return Promise.resolve({ ok: true, text: () => Promise.resolve("! demo " + name + "\nhostname X\n") });
  }
  if (url === "/api/batch/convert") {
    const f = opts.body.d.files;
    return json({ batch_id: "a".repeat(32), rows: [Object.assign({ filename: f.name, status: "done", history_id: nextId++,
      direction: f.name.startsWith("huawei") ? "h2c" : "c2h", output_name: f.name + "_out.txt" }, RESULT[f.name])] });
  }
  if (url.startsWith("/api/history/1")) {
    return json({ output_text: "hostname SW-ACCESS-01\nvlan 10\n", lines: [
      { text: "hostname SW-ACCESS-01", provenance: "RULE", label: "Rule-based", is_comment: false },
      { text: "vlan 10", provenance: "AI", label: "AI-generated (Review Required)", is_comment: false, warning: "check" },
    ] });
  }
  return Promise.resolve({ ok: false, status: 404, json: () => Promise.resolve({}) });
};
const tick = (ms = 20) => new Promise((r) => setTimeout(r, ms));

eval(appSrc);
eval(batchSrc);

(async () => {
  const report = {};
  report.initial_mode = byId("batch-mode").value;
  radios[1].checked = true; radios[1].dispatchEvent({ type: "change" });
  report.mode_after_rule_card = byId("batch-mode").value;
  radios[2].checked = true; radios[2].dispatchEvent({ type: "change" });   // disabled card: must not win
  report.mode_after_disabled_card = byId("batch-mode").value;
  radios[2].checked = false; radios[1].checked = true;

  byId("batch-sample").click();
  await tick();
  report.sample_fetches = calls.filter((c) => c.url.startsWith("/static/samples/batch/")).map((c) => c.url);
  report.queued_text = byId("batch-rows").textContent;
  report.start_enabled = !byId("batch-start").disabled;

  byId("batch-start").click();
  await tick(60);
  const posts = calls.filter((c) => c.url === "/api/batch/convert");
  report.posted = posts.map((c) => ({ file: c.body.d.files.name, mode: c.body.d.mode, direction: c.body.d.direction }));
  report.summary = {
    files: byId("batch-sum-files").textContent, coverage: byId("batch-sum-coverage").textContent,
    ai: byId("batch-sum-ai").textContent, secrets: byId("batch-sum-secrets").textContent,
    attention: byId("batch-sum-attention").textContent, bar: byId("batch-sum-bar").style.width,
  };

  const find = (attr, v) => walk(byId("batch-rows")).find((n) => n.attrs[attr] === v);
  const pv = find("data-preview", "1");
  report.preview_buttons = walk(byId("batch-rows")).filter((n) => n.attrs["data-preview"]).length;
  pv.click();
  await tick();
  const row = find("data-preview-row", "1");
  report.preview_open = !!row;
  report.preview_text = row ? row.textContent : "";
  report.preview_expanded = find("data-preview", "1").attrs["aria-expanded"];
  const copy = find("data-preview-copy", "1");
  if (copy) { copy.click(); await tick(); }
  report.clipboard = clipboard;
  report.history_fetches = calls.filter((c) => c.url.startsWith("/api/history/")).length;
  find("data-preview", "1").click();   // toggle closed: no second fetch, row gone
  await tick();
  report.preview_closed = !find("data-preview-row", "1");
  report.history_fetches_after_close = calls.filter((c) => c.url.startsWith("/api/history/")).length;
  report.error = byId("batch-error").textContent;
  const views = () => walk(byId("batch-rows")).filter((n) => n.tagName === "A" && (n.href || "").startsWith("/history/"));
  report.view_links = views().map((n) => ({ href: n.href, target: n.attrs.target, rel: n.attrs.rel }));

  // ---- queue 3 more files without starting, then navigate away and press Back
  byId("batch-sample").click();
  await tick();
  const saved = JSON.parse(session["netmigrate-batch-queue"] || "null");
  report.saved = saved && {
    batchId: saved.batchId, statuses: saved.items.map((i) => i.status), modes: saved.items.map((i) => i.mode),
    names: saved.items.map((i) => i.name), history_ids: saved.items.map((i) => (i.rows[0] || {}).history_id || null),
    has_preview_state: JSON.stringify(saved).includes('"preview"'), has_file_text: JSON.stringify(saved).includes("hostname X"),
  };
  Object.keys(nodes).forEach((k) => delete nodes[k]);
  byId("batch-mode").value = "rule_only";
  byId("batch-direction").value = "auto";
  const fetchesBefore = calls.length;
  eval(batchSrc);
  await tick();
  const rows = walk(byId("batch-rows"));
  report.restored = {
    text: byId("batch-rows").textContent,
    preview_buttons: rows.filter((n) => n.attrs["data-preview"]).length,
    readd_notes: rows.filter((n) => n.attrs["data-batch-readd"]).length,
    start_enabled: !byId("batch-start").disabled,
    download_ready: byId("batch-download").attrs["aria-disabled"] === "false",
    download_href: byId("batch-download").href,
    summary: { files: byId("batch-sum-files").textContent, coverage: byId("batch-sum-coverage").textContent,
      ai: byId("batch-sum-ai").textContent, secrets: byId("batch-sum-secrets").textContent,
      attention: byId("batch-sum-attention").textContent },
    view_links: views().map((n) => ({ href: n.href, target: n.attrs.target, rel: n.attrs.rel })),
    fetches_on_restore: calls.length - fetchesBefore,
  };
  find("data-preview", "1").click();
  await tick();
  report.restored.preview_text = (find("data-preview-row", "1") || { textContent: "" }).textContent;

  byId("batch-clear").click();
  report.after_clear = { stored: session["netmigrate-batch-queue"] || null, text: byId("batch-rows").textContent,
    files: byId("batch-sum-files").textContent };
  console.log(JSON.stringify(report));
})().catch((e) => { console.error(e); process.exit(1); });
