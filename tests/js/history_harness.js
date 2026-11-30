// Runs the real frontend/static/js/app.js + history.js against a minimal stub DOM (incl. SVG nodes) and an
// in-memory /api/dashboard + /api/history. usage: node history_harness.js <app.js> <history.js>
// Flow: initial load (tiles + 3 charts + history rows with mode/coverage badges and Deploy links)
// -> set search + filters -> Reset (all cleared, list reloaded unfiltered). Prints one JSON report.
const fs = require("fs");
const appSrc = fs.readFileSync(process.argv[2], "utf8");
const histSrc = fs.readFileSync(process.argv[3], "utf8");

function node(tag, id, ns) {
  const classes = new Set();
  return {
    tagName: tag || "div", ns: ns || "html", id: id || "", value: "", disabled: false, type: "", title: "", href: "",
    colSpan: 1, style: {}, attrs: {}, children: [], listeners: {}, _text: "",
    get className() { return [...classes].join(" "); },
    set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c)); },
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c),
      toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); } },
    get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); },
    set textContent(v) { this._text = String(v); this.children = []; },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    dispatchEvent(ev) { (this.listeners[ev.type] || []).forEach((f) => f(ev)); return true; },
    click() { this.dispatchEvent({ type: "click", preventDefault() {} }); },
    getAttribute(k) { return k === "class" ? this.className : this.attrs[k]; },
    setAttribute(k, v) { if (k === "class") this.className = v; else this.attrs[k] = String(v); },
    removeAttribute(k) { delete this.attrs[k]; }, querySelectorAll: () => [],
    appendChild(c) { this.children.push(c); return c; }, replaceChildren(...c) { this.children = c; }, remove() {},
  };
}
function walk(n, out = []) { out.push(n); n.children.forEach((c) => walk(c, out)); return out; }

const nodes = {};
const byId = (id) => (nodes[id] = nodes[id] || node("div", id));
byId("d-chart-error").classList.add("hidden");
byId("d-charts").setAttribute("data-state", "loading");

global.window = { NM_LANG: "en", isSecureContext: true,
  NM_I18N: { dash_conversions_unit: "conversions", dash_trend_total: "Total in period", dir_c2h: "Cisco → Huawei",
    dir_h2c: "Huawei → Cisco", mode_hybrid: "Hybrid", mode_rule_only: "Rule Only", mode_ai_only: "AI Only",
    prov_RULE: "R", prov_AI: "A", prov_SYSTEM: "S", prov_UNCONVERTED: "U", prov_NOT_NEEDED: "N",
    history_deploy: "Deploy", history_deploy_tip: "Deploy tip", history_check_hw: "Check HW", history_check_hw_tip: "HW tip", view: "View", download_txt: "Download .txt",
    delete: "Delete", history_empty: "EMPTY", kind_single: "Single", kind_batch: "Batch" } };
global.CustomEvent = function (type) { this.type = type; };
global.setInterval = () => 0;
global.confirm = () => false;
global.document = {
  getElementById: byId, createElement: (tag) => node(tag), createElementNS: (ns, tag) => node(tag, "", "svg"),
  addEventListener() {}, dispatchEvent() {}, body: node("body"), querySelector: () => null, querySelectorAll: () => [],
};

// 14-day trend with non-zero days at both even and odd positions (the old shadowed-variable bug threw here)
const trend = Array.from({ length: 14 }, (_, i) => ({ day: "2026-11-" + String(17 + i).padStart(2, "0"), count: [0, 3, 5, 0, 2, 9, 1, 0, 0, 4, 7, 0, 6, 8][i] }));
const dashboard = { conversions: 5052, review_count: 12, avg_coverage: 87.4, secret_stripped: 1234567,
  lines: { RULE: 900, AI: 40, SYSTEM: 20, UNCONVERTED: 30, NOT_NEEDED: 10 },
  by_direction: { c2h: 100, h2c: 31 }, trend };
const items = [
  { id: 3, created_at: "2026-11-30T08:00:00+00:00", hostname: "sw1", filename: "sw1.cfg", kind: "single", direction: "c2h", effective_mode: "hybrid", coverage_percent: 95.0, count_rule: 10 },
  { id: 2, created_at: "2026-11-29T08:00:00+00:00", hostname: "r1", filename: null, kind: "batch", direction: "h2c", effective_mode: "rule_only", coverage_percent: 75.5, count_rule: 5, count_unconverted: 2 },
  { id: 1, created_at: "2026-11-28T08:00:00+00:00", hostname: null, filename: "core-distribution-switch-building-a-floor-3-rack-12-backup-2026.cfg", kind: "single", direction: "c2h", effective_mode: "ai_only", coverage_percent: 40, count_ai: 8 },
];
const calls = [];
const json = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
global.fetch = (url, opts) => {
  calls.push({ method: (opts && opts.method) || "GET", url });
  if (url.startsWith("/api/health")) return json({ ai_available: false, message: "ok" });
  if (url === "/api/dashboard") return json(dashboard);
  if (url.startsWith("/api/history?")) return json({ total: items.length, items });
  return json({}, 404);
};
const tick = (ms = 30) => new Promise((r) => setTimeout(r, ms));

eval(appSrc);
eval(histSrc);

(async () => {
  const r = {};
  await tick();
  r.tiles = ["d-conversions", "d-review", "d-coverage", "d-secrets"].map((id) => byId(id).textContent);
  r.charts_state = byId("d-charts").getAttribute("data-state");
  r.error_hidden = byId("d-chart-error").classList.contains("hidden");
  const svgEl = byId("d-trend").children[0];
  r.trend_svg = !!svgEl && svgEl.tagName === "svg" && svgEl.ns === "svg";
  const bars = svgEl ? svgEl.children.filter((c) => c.attrs["data-bar"]) : [];
  r.trend_bars = bars.length;
  r.trend_paths = bars.filter((g) => g.children.some((c) => c.tagName === "path")).length;
  r.trend_tooltips = bars.map((g) => g.children.find((c) => c.tagName === "title").textContent);
  r.trend_max_label = bars.flatMap((g) => g.children.filter((c) => c.tagName === "text" && c.className.includes("font-medium"))).map((t) => t.textContent);
  r.trend_total = byId("d-trend-total").textContent;
  r.grid = svgEl ? svgEl.children.filter((c) => c.tagName === "line").map((l) => ({ f: l.attrs["data-grid"], dash: l.attrs["stroke-dasharray"] || null })) : [];
  r.bar_path = (bars.find((g) => g.children.some((c) => c.tagName === "path")) || { children: [] }).children.find((c) => c.tagName === "path").attrs.d;
  r.count_text = byId("h-count").textContent;
  const shareBar = byId("d-share").children[0];
  r.share_segments = shareBar.children.map((s) => ({ key: s.getAttribute("data-segment"), width: s.style.width, title: s.title }));
  r.share_legend = byId("d-share").children[1].children.map((li) => li.textContent);
  r.lines_segments = byId("d-lines-bar").children.map((s) => ({ key: s.getAttribute("data-segment"), cls: s.className, title: s.title }));
  r.lines_legend = byId("d-lines").children.map((li) => ({ key: li.getAttribute("data-provenance"), text: li.textContent }));

  r.rows = byId("h-rows").children.map((tr) => {
    const all = walk(tr);
    const mode = all.find((n) => n.attrs["data-mode"]);
    const cov = all.find((n) => n.attrs["data-coverage"]);
    return { id: tr.getAttribute("data-id"), mode: mode && { key: mode.attrs["data-mode"], text: mode.textContent, cls: mode.className },
      coverage: cov && { level: cov.attrs["data-coverage"], cls: cov.className, text: cov.textContent },
      links: all.filter((n) => n.tagName === "a").map((a) => ({ text: a.textContent, href: a.href, title: a.title, action: a.attrs["data-action"] || null })),
      name: (() => { const td = all.find((n) => n.attrs["data-col"] === "name"); return td && { cls: td.className,
        lines: td.children.map((c) => ({ text: c.textContent, title: c.title, cls: c.className })) }; })(),
      prov_cls: (all.find((n) => n.className.includes("gap-1") && n.className.includes("flex-")) || {}).className || "" };
  });

  byId("h-q").value = "sw1"; byId("h-direction").value = "c2h"; byId("h-mode").value = "hybrid"; byId("h-kind").value = "batch";
  byId("h-kind").dispatchEvent({ type: "change" });
  await tick();
  r.filtered_url = calls.filter((c) => c.url.startsWith("/api/history?")).pop().url;
  r.filtered_export = byId("h-export").href;
  byId("h-reset").click();
  await tick();
  r.after_reset_values = ["h-q", "h-direction", "h-mode", "h-kind"].map((id) => byId(id).value);
  r.after_reset_url = calls.filter((c) => c.url.startsWith("/api/history?")).pop().url;
  r.after_reset_export = byId("h-export").href;
  console.log(JSON.stringify(r));
})().catch((e) => { console.error(e && e.stack || e); process.exit(1); });
