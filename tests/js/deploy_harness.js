// Runs the real frontend/static/js/app.js + deploy.js against a minimal stub DOM, an in-memory
// deployments/devices API and a fake EventSource. usage: node deploy_harness.js <app.js> <deploy.js>
// Flow: initial load (summary + history badges) -> Paste commands -> Load sample commands (plan built)
// -> pick a device (step 3) -> Review & send -> confirm -> SSE log + done (summary refresh)
// -> filter / Copy / Clear the log. Prints one JSON report.
const fs = require("fs");
const appSrc = fs.readFileSync(process.argv[2], "utf8");
const depSrc = fs.readFileSync(process.argv[3], "utf8");

function node(tag, id) {
  const classes = new Set();
  return {
    tagName: (tag || "div").toUpperCase(), id: id || "", value: "", checked: false, disabled: false, hidden: false,
    type: "", title: "", href: "", colSpan: 1, scrollTop: 0, scrollHeight: 0, style: {}, attrs: {}, children: [], listeners: {}, _text: "",
    get className() { return [...classes].join(" "); },
    set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c)); },
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c),
      toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); } },
    get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); },
    set textContent(v) { this._text = String(v); this.children = []; },
    get selectedOptions() { const o = this.children.find((c) => String(c.value) === String(this.value)); return o ? [o] : []; },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    dispatchEvent(ev) { (this.listeners[ev.type] || []).forEach((f) => f(ev)); return true; },
    click() { this.dispatchEvent({ type: "click", preventDefault() {} }); },
    focus() {}, select() {}, getAttribute(k) { return this.attrs[k]; }, setAttribute(k, v) { this.attrs[k] = String(v); },
    removeAttribute(k) { delete this.attrs[k]; }, querySelectorAll: () => [],
    appendChild(c) { this.children.push(c); return c; }, replaceChildren(...c) { this.children = c; }, remove() {},
    showModal() { this.open = true; }, close() { this.open = false; },
  };
}
function walk(n, out = []) { out.push(n); n.children.forEach((c) => walk(c, out)); return out; }

const nodes = {};
const byId = (id) => (nodes[id] = nodes[id] || node("div", id));
byId("deploy-root").setAttribute("data-preselect", "");
byId("deploy-root").setAttribute("data-preselect-device", "");
byId("dep-vendor").value = "cisco_ios_xe";
byId("dep-src-text").classList.add("hidden");
byId("dep-review").classList.add("hidden");
byId("dep-target").classList.add("hidden");

// 3-step bar as the template renders it
const steps = [1, 2, 3].map((n) => { const li = node("li"); li.setAttribute("data-step", n); li.setAttribute("data-state", n === 1 ? "current" : "upcoming"); return li; });
byId("dep-steps").setAttribute("data-current", "1");
byId("dep-steps").querySelectorAll = (sel) => (sel === "[data-step]" ? steps : []);
const stepState = () => ({ current: byId("dep-steps").getAttribute("data-current"), states: steps.map((s) => s.getAttribute("data-state")),
  aria: steps.map((s) => s.getAttribute("aria-current") || "") });

function radios(name, values) {
  return values.map((v, i) => { const r = node("input"); r.type = "radio"; r.name = name; r.value = v; r.checked = i === 0; return r; });
}
const srcRadios = radios("dep-src", ["history", "text"]);
const modeRadios = radios("dep-mode", ["simulation", "live"]);
const histFilters = ["all", "simulation", "live"].map((k) => { const b = node("button"); b.setAttribute("data-hist-filter", k); b.setAttribute("aria-pressed", k === "all" ? "true" : "false"); return b; });
const levelBoxes = ["INFO", "SUCCESS", "WARNING", "ERROR", "COMMAND"].map((lv) => { const c = node("input"); c.setAttribute("data-level", lv); c.checked = true; return c; });
function choose(list, value) { list.forEach((r) => { r.checked = r.value === value; }); list.find((r) => r.checked).dispatchEvent({ type: "change" }); }

let clipboard = null;
Object.defineProperty(globalThis, "navigator", { value: { clipboard: { writeText: (t) => { clipboard = t; return Promise.resolve(); } } }, configurable: true });
global.window = { NM_LANG: "en", isSecureContext: true,
  NM_I18N: { dep_device_none: "NONE", dep_mode_sim: "Simulation", dep_mode_live: "Live push", dep_commands: "commands",
    dep_log_empty: "EMPTY", dep_log_no_match: "NO_MATCH", dep_history_empty: "NO_HISTORY", download_log: "Log",
    dep_hist_conversion: "Conversion", status_success: "Success", status_failed: "Failed", status_running: "Running",
    dep_reason_comment: "Comment", dep_reason_terminator: "Mode/save", copied: "Copied", dep_src_text: "Paste commands",
    dep_term_ready: "simulation-ready", dep_term_live: "live-armed", dep_term_running: "running", dep_term_done: "finished",
    dep_term_failed: "failed", dep_hist_filter_empty: "NO_MODE_MATCH" } };
global.CustomEvent = function (type) { this.type = type; };
global.setInterval = () => 0;
global.document = {
  getElementById: byId, createElement: (tag) => node(tag), addEventListener() {}, dispatchEvent() {}, body: node("body"),
  querySelector: (sel) => {
    const m = sel.match(/^input\[name="([\w-]+)"\]:checked$/);
    return m ? (m[1] === "dep-src" ? srcRadios : modeRadios).find((r) => r.checked) : null;
  },
  querySelectorAll: (sel) => {
    if (sel === 'input[name="dep-src"]') return srcRadios;
    if (sel === 'input[name="dep-mode"]') return modeRadios;
    if (sel === "[data-level]") return levelBoxes;
    if (sel === "[data-hist-filter]") return histFilters;
    return [];
  },
};

const sources = [];
global.EventSource = function (url) { this.url = url; this.listeners = {}; this.closed = false; sources.push(this); };
global.EventSource.prototype.addEventListener = function (ev, fn) { this.listeners[ev] = fn; };
global.EventSource.prototype.close = function () { this.closed = true; };
global.EventSource.prototype.emit = function (ev, data) { this.listeners[ev]({ data: JSON.stringify(data) }); };

// in-memory backend
const deployments = [
  { id: 2, created_at: "2026-11-30T08:00:00+00:00", device_name: "lab-r1", host: "192.0.2.1", vendor: "cisco_ios_xe", mode: "live", status: "failed", conversion_id: 5, command_count: 3 },
  { id: 1, created_at: "2026-11-29T08:00:00+00:00", device_name: null, host: null, vendor: "huawei_vrp", mode: "simulation", status: "success", conversion_id: null, command_count: 4 },
];
const devices = [
  { id: 1, name: "lab-r1", ip: "192.0.2.1", ssh_port: 22, vendor: "cisco_ios_xe", status: "active", location: "" },
  { id: 2, name: "lab-sw1", ip: "192.0.2.2", ssh_port: 22, vendor: "cisco_ios_xe", status: "maintenance", location: "" },
  { id: 3, name: "lab-hw1", ip: "192.0.2.3", ssh_port: 22, vendor: "huawei_vrp", status: "active", location: "" },
];
const calls = [];
const json = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
const stats = () => ({ total: deployments.length, simulation: deployments.filter((d) => d.mode === "simulation").length,
  live: deployments.filter((d) => d.mode === "live").length, success: 0, failed: 0 });
global.fetch = (url, opts) => {
  const method = (opts && opts.method) || "GET";
  const body = opts && opts.body ? JSON.parse(opts.body) : null;
  calls.push({ method, url, body });
  if (url.startsWith("/api/health")) return json({ ai_available: false, message: "ok" });
  if (url.startsWith("/api/history")) return json({ items: [] });
  if (url === "/api/deployments") return json({ items: deployments.slice(), summary: stats() });
  if (url.startsWith("/api/devices")) {
    const q = new URLSearchParams(url.split("?")[1] || "");
    let items = devices.slice();
    if (q.get("vendor")) items = items.filter((d) => d.vendor === q.get("vendor"));
    if (q.get("status")) items = items.filter((d) => d.status === q.get("status"));
    return json({ items });
  }
  if (url === "/api/deploy/plan") {
    const lines = body.text.split("\n");
    const removed = lines.filter((l) => /^[!#]|^(configure terminal|end|system-view|return)$/.test(l))
      .map((l) => ({ text: l, reason: /^[!#]/.test(l) ? "comment" : "terminator" }));
    return json({ vendor: body.vendor, commands: lines.filter((l) => !removed.find((r) => r.text === l)), removed,
      ai_review_count: 0, requires_review_ack: false });
  }
  if (url === "/api/deploy/run") {
    deployments.unshift({ id: 3, created_at: "2026-11-30T09:00:00+00:00", device_name: "lab-r1", host: "192.0.2.1",
      vendor: body.vendor, mode: body.mode, status: "success", conversion_id: null, command_count: 6 });
    return json({ job_id: "job-1", deployment_id: 3, mode: body.mode });
  }
  return json({}, 404);
};
const tick = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const summary = () => ({ total: byId("dep-sum-total").textContent, sim: byId("dep-sum-sim").textContent,
  live: byId("dep-sum-live").textContent, devices: byId("dep-sum-devices").textContent });
const historyRows = () => byId("dep-history").children.map((tr) => {
  const chips = walk(tr).filter((n) => n.className.includes("nm-chip"));
  return { mode: tr.getAttribute("data-mode"), status: tr.getAttribute("data-status"),
    chips: chips.map((c) => ({ text: c.textContent, cls: c.className })),
    links: walk(tr).filter((n) => n.tagName === "A").map((a) => a.href) };
});
const logText = () => byId("dep-log").children.map((c) => c.textContent);

eval(appSrc);
const downloads = [];
window.NM.download = (name, text) => downloads.push({ name, text });
eval(depSrc);
const srcSummary = () => ({ state: byId("dep-src-card").getAttribute("data-state"),
  empty_hidden: byId("dep-srcsum-empty").classList.contains("hidden"), list_hidden: byId("dep-srcsum").classList.contains("hidden"),
  source: byId("dep-srcsum-source").textContent, vendor: byId("dep-srcsum-vendor").textContent,
  commands: byId("dep-srcsum-commands").textContent, removed: byId("dep-srcsum-removed").textContent, ai: byId("dep-srcsum-ai").textContent });
const term = () => ({ state: byId("dep-term-bar").getAttribute("data-state"), text: byId("dep-term-state").textContent,
  lines: byId("dep-term-lines").textContent, dot: byId("dep-term-dot").className, save_disabled: byId("dep-log-save").disabled });

(async () => {
  const r = {};
  await tick();
  r.initial_summary = summary();
  r.initial_step = stepState();
  r.initial_history = historyRows();
  r.initial_log = logText();
  r.initial_src_summary = srcSummary();
  r.initial_term = term();
  byId("dep-log-save").click();
  r.downloads_when_empty = downloads.length;

  choose(srcRadios, "text");
  r.text_panel_visible = !byId("dep-src-text").classList.contains("hidden");
  byId("dep-sample").click();
  r.sample_text = byId("dep-text").value;
  await tick();
  const plan = calls.find((c) => c.url === "/api/deploy/plan");
  r.plan_body = plan && plan.body;
  r.after_plan_step = stepState();
  r.review_visible = !byId("dep-review").classList.contains("hidden");
  r.commands = byId("dep-commands").value.split("\n");
  r.removed_count = byId("dep-removed-count").textContent;
  r.after_plan_src_summary = srcSummary();

  // huawei sample follows the vendor select
  byId("dep-vendor").value = "huawei_vrp";
  byId("dep-vendor").dispatchEvent({ type: "change" });
  r.after_vendor_change_step = stepState().current;
  r.after_vendor_change_src_state = srcSummary().state;
  byId("dep-sample").click();
  r.huawei_sample_first = byId("dep-text").value.split("\n").slice(0, 3);
  await tick();
  byId("dep-vendor").value = "cisco_ios_xe";
  byId("dep-sample").click();
  await tick();

  byId("dep-device").value = "1";
  byId("dep-device").dispatchEvent({ type: "change" });
  r.after_device_step = stepState();
  r.simulation_default = modeRadios.find((x) => x.checked).value;

  byId("dep-run").click();
  r.dialog_open = !!byId("dep-confirm").open;
  r.confirm_list = byId("dep-confirm-list").textContent.split("\n");
  byId("dep-pass").value = "should-not-be-sent";
  byId("dep-confirm-ok").click();
  await tick();
  const run = calls.find((c) => c.url === "/api/deploy/run");
  r.run_body = run && run.body;
  r.sse_url = sources[0] && sources[0].url;
  r.running_term = term();
  const es = sources[0];
  [["INFO", "Simulation started"], ["COMMAND", "vlan 10"], ["WARNING", "Lab only"], ["SUCCESS", "Done"]].forEach(([level, message], i) =>
    es.emit("log", { seq: i, ts: "2026-11-30T09:00:0" + i + "+00:00", level, message }));
  r.log_rows = byId("dep-log").children.length;
  es.emit("done", { status: "success", deployment_id: 3 });
  await tick();
  r.done_step = stepState();
  r.after_run_summary = summary();
  r.after_run_history_len = byId("dep-history").children.length;
  r.log_download = byId("dep-log-dl").href;
  r.status_chip = byId("dep-status").textContent;
  r.done_term = term();
  byId("dep-log-save").click();
  r.download = downloads[0] || null;

  // history mode filter
  const pick = (k) => { histFilters.find((b) => b.getAttribute("data-hist-filter") === k).click(); return {
    modes: byId("dep-history").children.map((tr) => tr.getAttribute("data-mode") || null),
    text: byId("dep-history").children.map((tr) => tr.textContent),
    pressed: histFilters.map((b) => b.getAttribute("aria-pressed")) }; };
  r.filter_live = pick("live");
  r.filter_sim = pick("simulation");
  r.filter_all = pick("all");

  // filters + copy only the shown lines
  levelBoxes.find((c) => c.getAttribute("data-level") === "COMMAND").checked = false;
  levelBoxes[0].dispatchEvent({ type: "change" });
  r.filtered_rows = byId("dep-log").children.length;
  byId("dep-log-copy").click();
  await tick();
  r.clipboard = clipboard;
  r.copy_button_text = byId("dep-log-copy").textContent;
  byId("dep-log-q").value = "zzz";
  byId("dep-log-q").dispatchEvent({ type: "input" });
  r.no_match_log = logText();
  clipboard = null;
  byId("dep-log-copy").click();
  r.clipboard_when_nothing_shown = clipboard;
  byId("dep-log-q").value = "";
  byId("dep-log-clear").click();
  r.cleared_log = logText();
  r.cleared_term = term();

  // a reload while "Live" is selected and no live deployment remains -> filter-empty message
  histFilters[2].click();
  deployments.splice(0, deployments.length, ...deployments.filter((d) => d.mode !== "live"));
  byId("dep-confirm-ok").click();
  await tick();
  sources[1].emit("done", { status: "failed", deployment_id: 4 });
  await tick();
  r.filter_live_none = byId("dep-history").children.map((tr) => tr.textContent);
  r.failed_term = term();
  console.log(JSON.stringify(r));
})();
