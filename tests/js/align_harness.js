// Runs the real frontend/static/js/convert.js against a small tree-building stub DOM, converts
// a reordered result and prints the Line-by-Line rows as JSON:
//   {view, finalHidden, alignHidden, sourceHidden, resultSpan, editVisible, prescanOpen, head,
//    rows: [{src, left, right: [text...], chip}]}
// usage: node align_harness.js <convert.js> [final|edit|clear|realign|bulk|bulk-sys|pipeline|pipeline-unsaved]
//   final: click Final Output · edit: click Edit Source · clear: click Clear
//   realign: Final Output, then Line-by-Line again
//   bulk: AI Only result whose whole AI block is tagged with one source line (src 4)
//   bulk-sys: the same, with System-generated credential advisories tagged mid-file (src 6, 11)
//   pipeline: saved result (history_id 42): Check Hardware / Deploy links, Copy + quick-action toasts
//   pipeline-unsaved: the same with history_id 0 (nothing saved, so no pipeline links)
const fs = require("fs");
const src = fs.readFileSync(process.argv[2], "utf8");
const action = process.argv[3] || "";

function makeNode(tag) {
  const n = {
    tagName: (tag || "div").toUpperCase(), id: "", value: "", textContent: "", checked: false, disabled: false,
    files: null, style: {}, className: "", title: "", listeners: {}, attrs: {}, children: [], open: false,
    get childNodes() { return this.children; },
    classList: {
      _n: null,
      add(c) { const s = new Set(n.className.split(/\s+/).filter(Boolean)); s.add(c); n.className = [...s].join(" "); },
      remove(c) { n.className = n.className.split(/\s+/).filter((x) => x && x !== c).join(" "); },
      toggle(c, force) { const has = this.contains(c); const on = force === undefined ? !has : !!force; on ? this.add(c) : this.remove(c); return on; },
      contains(c) { return n.className.split(/\s+/).includes(c); },
    },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    dispatchEvent(ev) { (this.listeners[ev.type] || []).forEach((f) => f(ev)); return true; },
    click() { this.dispatchEvent({ type: "click", target: this }); },
    getAttribute(k) { return k in this.attrs ? this.attrs[k] : null; },
    setAttribute(k, v) { this.attrs[k] = String(v); },
    hasAttribute(k) { return k in this.attrs; },
    replaceChildren() { this.children = []; },
    appendChild(c) { this.children.push(c); return c; },
    remove() {},
  };
  return n;
}
const nodes = {};
const byId = (id) => { if (!nodes[id]) { nodes[id] = makeNode("div"); nodes[id].id = id; } return nodes[id]; };
byId("show-labels").checked = true;
byId("result-lines").className = "hidden";
byId("result-align").className = "hidden";
const viewBtns = ["align", "final"].map((v) => { const b = makeNode("button"); b.attrs["data-view"] = v; return b; });

global.window = {
  NM_I18N: { empty_input: "EMPTY", request_failed: "FAIL", align_source: "Source", align_target: "Converted",
             align_merged: "Mapped", align_merged_tip: "tip", align_generated: "GEN" },
  NM_LANG: "en", NM_AI_AVAILABLE: false, isSecureContext: false,
};
global.Event = function (type) { this.type = type; };
global.document = {
  getElementById: byId,
  querySelectorAll: (sel) => (sel === "[data-view]" ? viewBtns : []),
  querySelector: () => ({ value: "rule_only" }),
  addEventListener() {}, createElement: (t) => makeNode(t), body: { appendChild() {} },
};
global.sessionStorage = { getItem: () => null, setItem() {} };
global.FormData = function () { this.d = {}; this.append = (k, v) => { this.d[k] = v; }; };

// Source: 5 lines. The target reorders them (line 4 before line 1), line 3 has no output of its
// own, line 2 is a "!" separator; a generated header leads and a generated trailer follows.
const SOURCE = "hostname R1\n!\ninterface Gi1\n no shutdown\nend";
const L = (text, provenance, source_line) => ({ text, provenance, label: provenance, is_comment: false, source_line, warning: null });
const RESULT = {
  source_vendor: "cisco_ios_xe", target_vendor: "huawei_vrp", requested_mode: "rule_only", effective_mode: "rule_only",
  lines: [L("system-view", "SYSTEM", null), L("undo shutdown", "RULE", 4), L("quit", "SYSTEM", null),
          L("sysname R1", "RULE", 1), L("return", "RULE", 5), L("save force", "SYSTEM", null)],
  text: "system-view\nundo shutdown\nquit\nsysname R1\nreturn\nsave force", warnings: [], notices: [],
  unconverted_items: [], ai_sent_line_numbers: [], provenance_counts: {}, history_id: 0,
};

// AI Only: the backend tags every AI line with the block's first source line (4 = "enable").
const BULK_SOURCE = [
  "! lab switch", "", "configure terminal", "enable", "hostname SW1", "!", "vlan 10", " name USERS", "!",
  "interface Vlan1", " ip address 10.0.0.1 255.255.255.0", " no shutdown", "!",
  "interface GigabitEthernet0/1", " switchport mode access", " switchport access vlan 10", " shutdown", " exit",
  "ip route 0.0.0.0 0.0.0.0 10.0.0.254", "end",
].join("\n");
const A = (text) => L(text, "AI", 4);
const BULK_RESULT = {
  source_vendor: "cisco_ios_xe", target_vendor: "huawei_vrp", requested_mode: "ai_only", effective_mode: "ai_only",
  lines: [A("system-view"), A("sysname SW1"), A("vlan 10"), A(" description USERS"), A("quit"),
          A("interface Vlanif1"), A(" ip address 10.0.0.1 255.255.255.0"), A(" undo shutdown"), A("quit"),
          A("interface GigabitEthernet0/1"), A(" port link-type access"), A(" port default vlan 10"), A(" shutdown"),
          A("quit"), A("ip route-static 0.0.0.0 0.0.0.0 10.0.0.254"), A("return")],
  warnings: [], notices: [], unconverted_items: [], ai_sent_line_numbers: [], provenance_counts: {}, history_id: 0,
};
BULK_RESULT.text = BULK_RESULT.lines.map((l) => l.text).join("\n");

// AI Only with stripped credential lines: their System-generated advisories carry their own
// source line (6, 11) in the middle of the bulk AI block tagged with line 4.
const SYS_SOURCE = [
  "! lab switch", "", "configure terminal", "enable", "hostname SW1", "enable secret 5 XXXX", "!",
  "vlan 10", " name USERS", "!", "username admin privilege 15 secret 5 XXXX",
  "interface GigabitEthernet0/1", " switchport mode access", " switchport access vlan 10", " exit",
  "ip route 0.0.0.0 0.0.0.0 10.0.0.254", "end",
].join("\n");
const S = (text, n) => ({ ...L(text, "SYSTEM", n), is_comment: true });
const SYS_RESULT = {
  source_vendor: "cisco_ios_xe", target_vendor: "huawei_vrp", requested_mode: "ai_only", effective_mode: "ai_only",
  lines: [S("# ADVISORY enable", 6), A("system-view"), A("sysname SW1"), A("vlan 10"), A(" description USERS"), A("quit"),
          S("# ADVISORY user", 11), A("interface GigabitEthernet0/1"), A(" port link-type access"),
          A(" port default vlan 10"), A("quit"), A("ip route-static 0.0.0.0 0.0.0.0 10.0.0.254"), A("return")],
  warnings: [], notices: [], unconverted_items: [], ai_sent_line_numbers: [], provenance_counts: {}, history_id: 0,
};
SYS_RESULT.text = SYS_RESULT.lines.map((l) => l.text).join("\n");
const RES = action === "bulk" ? BULK_RESULT : action === "bulk-sys" ? SYS_RESULT
  : action === "pipeline" ? { ...RESULT, history_id: 42 } : RESULT;
const toasts = [];
if (action.startsWith("pipeline")) {
  window.showToast = (msg, kind) => { toasts.push([kind, msg]); };
  window.NM_I18N.toast_copied = "COPIED_TOAST"; window.NM_I18N.pipeline_opening = "OPENING"; window.NM_I18N.copied = "Copied";
  global.document.execCommand = () => true;
  ["pipeline-hardware", "pipeline-deploy"].forEach((id) => { byId(id).className = "hidden items-center"; byId(id).href = "/x"; });
}
global.fetch = () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(RES) });

eval(src);
byId("editor").value = action === "bulk" ? BULK_SOURCE : action === "bulk-sys" ? SYS_SOURCE : SOURCE;
const textOf = (n) => (n.tagName === "PRE" ? n.textContent : n.children.map(textOf).filter(Boolean).join(""));
(async () => {
  byId("convert-btn").click();
  await new Promise((r) => setTimeout(r, 20));
  if (action === "final" || action === "realign") viewBtns[1].click();
  if (action === "realign") viewBtns[0].click();
  if (action === "edit") byId("edit-source-btn").click();
  if (action === "clear") byId("clear-btn").click();
  let pipeline = null;
  if (action.startsWith("pipeline")) {
    const link = (id) => ({ href: byId(id).href, hidden: byId(id).classList.contains("hidden"), flex: byId(id).classList.contains("inline-flex") });
    pipeline = { hardware: link("pipeline-hardware"), deploy: link("pipeline-deploy"), history: byId("history-link").href };
    const ta = makeNode("textarea"); ta.select = () => {};
    const mk = global.document.createElement; global.document.createElement = (t) => (t === "textarea" ? ta : mk(t));
    byId("copy-btn").click();
    byId("pipeline-deploy").click();
    pipeline.toasts = toasts.slice();
  }
  const box = byId("result-align");
  const [head, ...rows] = box.children;
  const out = {
    view: viewBtns.find((b) => b.attrs["aria-pressed"] === "true").attrs["data-view"],
    finalHidden: byId("result-lines").classList.contains("hidden"),
    alignHidden: box.classList.contains("hidden"),
    sourceHidden: byId("source-card").classList.contains("hidden"),
    resultSpan: byId("result-card").classList.contains("lg:col-span-2"),
    editVisible: !byId("edit-source-btn").classList.contains("hidden"),
    prescanOpen: byId("prescan-panel").open,
    head: head.children.map((c) => c.textContent),
    rows: rows.map((r) => {
      const [left, right] = r.children;
      const pres = right.children.map((item) => (item.children || []).filter((c) => c.tagName === "PRE").map((c) => c.textContent)[0]).filter((x) => x !== undefined);
      return { src: r.getAttribute("data-src-line"), left: left.children[1].textContent, right: pres,
               chip: right.children.length === 1 && right.children[0].tagName === "SPAN" ? right.children[0].textContent : null };
    }),
    pipeline,
    copyText: RES.text,
    finalTexts: byId("result-lines").children.length,
    // Final Output rows in backend order: data-src-line, gutter number, command text
    finalRows: byId("result-lines").children.map((r) => ({
      src: r.getAttribute("data-src-line"), num: String(r.children[0].textContent),
      text: r.children.filter((c) => c.tagName === "PRE").map((c) => c.textContent)[0] })),
  };
  console.log(JSON.stringify(out));
})();
