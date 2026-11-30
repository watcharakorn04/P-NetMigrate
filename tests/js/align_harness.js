// Runs the real frontend/static/js/convert.js against a small tree-building stub DOM, converts
// a reordered result and prints the Line-by-Line rows as JSON:
//   {view, finalHidden, alignHidden, sourceHidden, resultSpan, editVisible, prescanOpen, head,
//    rows: [{src, left, right: [text...], chip}]}
// usage: node align_harness.js <convert.js> [final|edit|clear|realign]
//   final: click Final Output · edit: click Edit Source · clear: click Clear
//   realign: Final Output, then Line-by-Line again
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
global.fetch = () => Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(RESULT) });

eval(src);
byId("editor").value = SOURCE;
const textOf = (n) => (n.tagName === "PRE" ? n.textContent : n.children.map(textOf).filter(Boolean).join(""));
(async () => {
  byId("convert-btn").click();
  await new Promise((r) => setTimeout(r, 20));
  if (action === "final" || action === "realign") viewBtns[1].click();
  if (action === "realign") viewBtns[0].click();
  if (action === "edit") byId("edit-source-btn").click();
  if (action === "clear") byId("clear-btn").click();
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
    copyText: RESULT.text,
  };
  console.log(JSON.stringify(out));
})();
