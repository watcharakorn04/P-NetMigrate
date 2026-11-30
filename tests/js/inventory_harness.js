// Runs the real frontend/static/js/app.js + inventory.js against a minimal stub DOM and an
// in-memory /api/devices. usage: node inventory_harness.js <app.js> <inventory.js>
// Flow: initial load -> switch vendor (model filter) -> Load sample devices (one name already
// registered) -> filter table -> edit + Clear -> delete -> Load sample devices again. Prints one JSON report.
const fs = require("fs");
const appSrc = fs.readFileSync(process.argv[2], "utf8");
const invSrc = fs.readFileSync(process.argv[3], "utf8");

function node(tag, id) {
  const classes = new Set();
  return {
    tagName: (tag || "div").toUpperCase(), id: id || "", value: "", checked: false, disabled: false, hidden: false,
    selected: false, type: "", title: "", href: "", colSpan: 1, style: {}, attrs: {}, children: [], listeners: {}, _text: "",
    get className() { return [...classes].join(" "); },
    set className(v) { classes.clear(); String(v).split(/\s+/).filter(Boolean).forEach((c) => classes.add(c)); },
    classList: { add: (c) => classes.add(c), remove: (c) => classes.delete(c), contains: (c) => classes.has(c),
      toggle: (c, on) => { if (on === undefined ? !classes.has(c) : on) classes.add(c); else classes.delete(c); } },
    get textContent() { return this._text + this.children.map((c) => c.textContent).join(""); },
    set textContent(v) { this._text = String(v); this.children = []; },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    dispatchEvent(ev) { (this.listeners[ev.type] || []).forEach((f) => f(ev)); return true; },
    click() { this.dispatchEvent({ type: "click", preventDefault() {} }); },
    focus() {}, getAttribute(k) { return this.attrs[k]; }, setAttribute(k, v) { this.attrs[k] = String(v); },
    appendChild(c) { this.children.push(c); return c; }, replaceChildren() { this.children = []; }, remove() {},
  };
}
function walk(n, out = []) { out.push(n); n.children.forEach((c) => walk(c, out)); return out; }

const nodes = {};
const byId = (id) => (nodes[id] = nodes[id] || node("div", id));
byId("inv-vendor").value = "cisco_ios_xe";
byId("inv-status").value = "active";

// #inv-model: "No model set" + one optgroup per vendor, as the template renders it
const modelSel = byId("inv-model");
const groups = [];
const options = [node("option")];
[["cisco_ios_xe", ["isr4331", "c9200l-24t-4g"]], ["huawei_vrp", ["s5735-l24t4x", "s5735-l48t4x"]]].forEach(([v, keys]) => {
  const g = node("optgroup"); g.setAttribute("data-vendor-group", v); groups.push(g);
  keys.forEach((k) => { const o = node("option"); o.value = k; o.setAttribute("data-vendor", v); options.push(o); });
});
let modelValue = "";
Object.defineProperty(modelSel, "value", {
  get: () => modelValue,
  set: (v) => { const o = options.find((x) => x.value === v && !x.disabled); modelValue = o ? v : ""; options.forEach((x) => { x.selected = x.value === modelValue; }); },
});
modelSel.options = options;
modelSel.querySelectorAll = (sel) => (sel === "optgroup[data-vendor-group]" ? groups : []);
byId("inv-form").reset = () => {
  ["inv-name", "inv-ip", "inv-os", "inv-location"].forEach((i) => { byId(i).value = ""; });
  byId("inv-vendor").value = "cisco_ios_xe"; byId("inv-status").value = "active"; modelSel.value = "";
};

global.window = { NM_LANG: "en", isSecureContext: true,
  NM_I18N: { inv_add: "ADD", inv_edit: "EDIT", inv_empty: "EMPTY", edit: "Edit", delete: "Delete", inv_deploy: "Deploy",
    inv_deploy_tip: "DEPLOY_TIP", inv_sample_added: "ADDED", inv_sample_skipped: "SKIPPED", inv_sample_failed: "FAILED",
    confirm_delete: "sure?", dev_status_active: "Active", dev_status_maintenance: "Maintenance", dev_status_inactive: "Inactive" } };
global.CustomEvent = function (type) { this.type = type; };
global.setInterval = () => 0;
global.confirm = () => true;
global.document = { getElementById: byId, querySelectorAll: () => [], createElement: (tag) => node(tag),
  addEventListener() {}, dispatchEvent() {}, body: node("body") };

// in-memory register behind /api/devices
let devices = [{ id: 1, name: "core-rtr-01", ip: "198.51.100.1", vendor: "cisco_ios_xe", model: "", model_name: "",
  os_version: "", ssh_port: 22, location: "HQ", status: "inactive" }];
let nextId = 2;
const calls = [];
const json = (body, status = 200) => Promise.resolve({ ok: status < 400, status, json: () => Promise.resolve(body) });
global.fetch = (url, opts) => {
  const method = (opts && opts.method) || "GET";
  calls.push({ method, url, body: opts && opts.body ? JSON.parse(opts.body) : null });
  if (url.startsWith("/api/health")) return json({ ai_available: false, message: "ok" });
  if (url.startsWith("/api/devices")) {
    const m = url.match(/^\/api\/devices\/(\d+)/);
    if (method === "POST") { const d = Object.assign({ id: nextId++, model_name: "M:" + JSON.parse(opts.body).model }, JSON.parse(opts.body)); devices.push(d); return json(d, 201); }
    if (method === "PUT") { const d = devices.find((x) => x.id === +m[1]); Object.assign(d, JSON.parse(opts.body)); return json(d); }
    if (method === "DELETE") { devices = devices.filter((x) => x.id !== +m[1]); return json({ deleted: +m[1] }); }
    const q = new URLSearchParams(url.split("?")[1] || "");
    let items = devices.slice();
    if (q.get("vendor")) items = items.filter((d) => d.vendor === q.get("vendor"));
    if (q.get("q")) items = items.filter((d) => d.name.toLowerCase().includes(q.get("q").toLowerCase()));
    return json({ items });
  }
  return json({}, 404);
};
const tick = (ms = 30) => new Promise((r) => setTimeout(r, ms));
const summary = () => ({ total: byId("inv-sum-total").textContent, cisco: byId("inv-sum-cisco").textContent,
  huawei: byId("inv-sum-huawei").textContent, active: byId("inv-sum-active").textContent });
const rows = () => byId("inv-rows").children;
const offered = () => options.filter((o) => o.value && !o.disabled && !o.hidden).map((o) => o.value);

eval(appSrc);
eval(invSrc);

(async () => {
  const r = {};
  await tick();
  r.initial_summary = summary();
  r.initial_models = offered();
  r.initial_groups_hidden = groups.map((g) => g.hidden);

  modelSel.value = "isr4331";
  byId("inv-vendor").value = "huawei_vrp"; byId("inv-vendor").dispatchEvent({ type: "change" });
  r.huawei_models = offered();
  r.huawei_groups_hidden = groups.map((g) => g.hidden);
  r.model_after_vendor_switch = modelSel.value;   // the Cisco model must not survive the switch
  byId("inv-vendor").value = "cisco_ios_xe"; byId("inv-vendor").dispatchEvent({ type: "change" });

  byId("inv-sample").click();
  await tick(80);
  r.sample_posts = calls.filter((c) => c.method === "POST").map((c) => c.body);
  r.notice = byId("inv-notice").textContent;
  r.after_sample_summary = summary();
  r.row_count = rows().length;
  const all = walk(byId("inv-rows"));
  r.deploy_links = all.filter((n) => n.attrs["data-deploy-device"]).map((n) => ({ href: n.href, text: n.textContent, title: n.title }));
  r.vendor_badges = all.filter((n) => n.attrs["data-vendor-badge"]).map((n) => ({ vendor: n.attrs["data-vendor-badge"], text: n.textContent, dark: n.className.includes("dark:bg-") }));
  r.status_badges = all.filter((n) => n.attrs["data-status-badge"]).map((n) => n.attrs["data-status-badge"]);

  // a filtered table must not change the whole-register counts
  byId("inv-f-vendor").value = "huawei_vrp"; byId("inv-f-vendor").dispatchEvent({ type: "change" });
  await tick();
  r.filtered_rows = rows().length;
  r.filtered_summary = summary();
  byId("inv-f-vendor").value = ""; byId("inv-f-vendor").dispatchEvent({ type: "change" });
  await tick();

  // edit, then Clear goes back to add mode
  const editBtn = walk(rows()[0]).find((n) => n.textContent === "Edit" && n.tagName === "BUTTON");
  editBtn.click();
  r.edit_title = byId("inv-form-title").textContent;
  r.edit_id = byId("inv-id").value;
  r.cancel_visible = !byId("inv-cancel").classList.contains("hidden");
  byId("inv-clear").click();
  r.after_clear = { title: byId("inv-form-title").textContent, id: byId("inv-id").value, name: byId("inv-name").value,
    port: byId("inv-port").value, cancel_hidden: byId("inv-cancel").classList.contains("hidden") };

  // delete refreshes the strip
  walk(rows()[0]).find((n) => n.textContent === "Delete").click();
  await tick(60);
  r.after_delete_summary = summary();

  // second sample load: the four samples are all present (or re-added after the delete)
  calls.length = 0;
  byId("inv-sample").click();
  await tick(80);
  r.second_posts = calls.filter((c) => c.method === "POST").map((c) => c.body.name);
  r.second_notice = byId("inv-notice").textContent;
  r.sample_button_enabled = !byId("inv-sample").disabled;
  console.log(JSON.stringify(r));
})();
