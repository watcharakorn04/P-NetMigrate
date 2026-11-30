// Module 5.3 — one history record: metadata, before/after aligned view, difflib compare.
(function () {
  "use strict";
  var NM = window.NM, T = NM.T, el = NM.el, $ = function (id) { return document.getElementById(id); };
  var id = $("detail-root").getAttribute("data-conversion-id");
  var record = null, aligned = [];
  var VENDOR = { cisco_ios_xe: "Cisco IOS-XE", huawei_vrp: "Huawei VRP" };
  var TINT = { AI: "bg-amber-50/80 dark:bg-amber-500/5", UNCONVERTED: "bg-rose-50/80 dark:bg-rose-500/5" };
  var STRIPE = { RULE: "border-emerald-500", AI: "border-amber-500", SYSTEM: "border-sky-500", UNCONVERTED: "border-rose-500", NOT_NEEDED: "border-slate-400" };
  var DIFF = { equal: "", replace: "bg-amber-50 dark:bg-amber-500/10", delete: "bg-rose-50 dark:bg-rose-500/10", insert: "bg-emerald-50 dark:bg-emerald-500/10" };

  function stat(label, value) {
    var d = el("div", "nm-card p-3");
    d.appendChild(el("div", "text-xs text-slate-500 dark:text-slate-400", label));
    d.appendChild(el("div", "mt-0.5 text-lg font-semibold tabular-nums", String(value)));
    return d;
  }

  function renderMeta(r) {
    $("dt-name").textContent = r.hostname || r.filename || "";
    $("dt-meta").textContent = NM.fmtDate(r.created_at) + " · " + NM.dirName(r.direction) + " · " + T.requested_mode + ": " +
      NM.modeName(r.requested_mode) + " · " + T.effective_mode + ": " + NM.modeName(r.effective_mode) +
      " · " + (r.kind === "batch" ? T.kind_batch : T.kind_single) + (r.filename ? " · " + r.filename : "");
    var s = $("dt-stats"); s.replaceChildren();
    s.appendChild(stat(T.coverage, r.coverage_percent + "%"));
    s.appendChild(stat(T.prov_RULE, r.count_rule));
    s.appendChild(stat(T.prov_AI, r.count_ai));
    s.appendChild(stat(T.prov_SYSTEM, r.count_system));
    s.appendChild(stat(T.prov_UNCONVERTED, r.count_unconverted));
    s.appendChild(stat(T.secret_stripped, r.secret_stripped_count));
    var n = $("dt-notices"); n.replaceChildren();
    r.notices.forEach(function (x) { n.appendChild(el("p", "", "ℹ " + x)); });
    n.classList.toggle("hidden", !r.notices.length);
    var wl = $("dt-warn-list"); wl.replaceChildren();
    r.warnings.forEach(function (w) { wl.appendChild(el("li", "", w)); });
    $("dt-warn-count").textContent = r.warnings.length;
    $("dt-warnings").classList.toggle("hidden", !r.warnings.length);
    $("dt-left-head").textContent = T.diff_before + " — " + VENDOR[r.source_vendor];
    $("dt-right-head").textContent = T.diff_after + " — " + VENDOR[r.target_vendor];
  }

  // Line-by-line rows match the Single Conversion view: one line per row. Commands keep their
  // indentation on one line (whitespace-pre; a long one scrolls inside its cell), comments/advisories
  // are cut with an ellipsis (full text on hover) and a click on them expands the text.
  var CODE_LINE = "whitespace-pre";
  var CODE_COMPACT = "truncate whitespace-pre";
  var CODE_WRAP = "whitespace-pre-wrap break-all";
  var COMMENT_RE = /^\s*[!#]/;
  var CELL_SCROLL = "overflow-x-auto [scrollbar-width:none] [&::-webkit-scrollbar]:hidden";

  function codeCell(text, comment, extra) {
    // commands keep their full width (min-w-fit) so the cell scrolls instead of clipping them
    var cls = "flex-1 " + (comment ? "min-w-0 " + CODE_COMPACT + " max-w-[44rem]" : "min-w-fit " + CODE_LINE) + (extra ? " " + extra : "");
    var pre = el("pre", cls, text || " ");
    if (comment && text) { pre.title = text; pre.setAttribute("data-compact", "1"); }
    return pre;
  }

  function toggleCompact(pre) {
    var expanded = pre.getAttribute("data-expanded") === "1";
    if (!expanded && pre.scrollWidth <= pre.clientWidth) return;   // nothing hidden
    CODE_COMPACT.split(" ").forEach(function (c) { pre.classList.toggle(c, expanded); });
    CODE_WRAP.split(" ").forEach(function (c) { pre.classList.toggle(c, !expanded); });
    pre.setAttribute("data-expanded", expanded ? "0" : "1");
  }

  function renderAligned() {
    var box = $("dt-aligned"), hide = $("dt-only-changed").checked;
    box.replaceChildren();
    // Same split as the Single Conversion Line-by-Line view: full-width rows, two equal
    // 50% / 50% columns (grid-cols-2 = minmax(0, 1fr) each, both min-w-0). A command longer
    // than its half scrolls sideways inside its own cell (CELL_SCROLL, scrollbar hidden so the
    // row stays one line high) instead of widening the other column or being clipped.
    var inner = el("div", "w-full min-w-0");
    aligned.forEach(function (row) {
      if (hide && !row.source.trim() && !row.outputs.length) return;
      var wrap = el("div", "grid w-full grid-cols-2 border-b border-slate-100 hover:bg-slate-100/70 dark:border-slate-800/60 dark:hover:bg-slate-800/50");
      var left = el("div", "flex min-h-6 min-w-0 items-start gap-2 px-2 " + CELL_SCROLL);
      left.appendChild(el("span", "w-8 shrink-0 select-none text-right tabular-nums text-slate-400", row.no || ""));
      left.appendChild(codeCell(row.source, COMMENT_RE.test(row.source || "")));
      wrap.appendChild(left);
      var right = el("div", "min-w-0 border-l border-slate-200 dark:border-slate-800 " + CELL_SCROLL);
      if (!row.outputs.length) right.appendChild(el("div", "min-h-6 px-2 text-slate-300 dark:text-slate-600", " "));
      row.outputs.forEach(function (line) {
        var r = el("div", "flex min-h-6 items-start gap-2 border-l-4 pl-2 pr-2 " + STRIPE[line.provenance] + " " + (TINT[line.provenance] || ""));
        // fixed minimum width keeps the code column aligned; never truncated, so the longest
        // label ("AI-generated (Review Required)") is always shown in full
        var badge = el("span", "my-0.5 inline-flex min-w-[12.5rem] shrink-0 justify-center whitespace-nowrap rounded px-1.5 font-sans text-[11px] font-medium leading-5 ring-1 ring-inset " + NM.BADGE[line.provenance], line.label);
        badge.title = line.label;
        r.appendChild(badge);
        r.appendChild(codeCell(line.text, line.is_comment, line.is_comment ? "text-slate-500 dark:text-slate-400" : ""));
        if (line.warning) { var w = el("span", "shrink-0 cursor-help text-amber-500", "⚠"); w.title = line.warning; r.appendChild(w); }
        right.appendChild(r);
      });
      wrap.appendChild(right);
      inner.appendChild(wrap);
    });
    box.appendChild(inner);
  }

  function renderCompare(res, otherId) {
    var c = res.counts;
    $("dt-compare-summary").textContent = "#" + id + " ⇄ #" + otherId + " — " + T.diff_similarity + " " + Math.round(res.ratio * 100) + "% · " +
      T.diff_changed + " " + c.replace + " · " + T.diff_removed + " " + c.delete + " · " + T.diff_added + " " + c.insert +
      (res.same_target ? "" : " · ⚠ " + T.diff_vendor_mismatch);
    var box = $("dt-compare-rows"); box.replaceChildren();
    res.rows.forEach(function (row) {
      var g = el("div", "grid grid-cols-2 " + DIFF[row.tag]);
      [["left_no", "left"], ["right_no", "right"]].forEach(function (k, i) {
        var cell = el("div", "flex gap-2 px-2 " + (i ? "border-l border-slate-200 dark:border-slate-800" : ""));
        cell.appendChild(el("span", "w-8 shrink-0 select-none text-right text-slate-400", row[k[0]] || ""));
        cell.appendChild(el("pre", "min-w-0 flex-1 whitespace-pre-wrap break-all", row[k[1]] === null ? " " : row[k[1]] || " "));
        g.appendChild(cell);
      });
      box.appendChild(g);
    });
  }

  NM.api("/api/history/" + id + "?lang=" + (window.NM_LANG || "en")).then(function (r) { record = r; renderMeta(r); });
  NM.api("/api/history/" + id + "/diff?lang=" + (window.NM_LANG || "en")).then(function (d) { aligned = d.rows; renderAligned(); });
  $("dt-only-changed").addEventListener("change", renderAligned);
  $("dt-aligned").addEventListener("click", function (e) {
    var sel = window.getSelection && String(window.getSelection());
    var pre = !sel && e.target && typeof e.target.closest === "function" ? e.target.closest("pre[data-compact]") : null;
    if (pre) toggleCompact(pre);
  });
  $("dt-copy").addEventListener("click", function () { if (record) NM.copy(record.output_text, $("dt-copy")); });
  $("dt-delete").addEventListener("click", function () {
    if (!confirm(T.confirm_delete)) return;
    NM.api("/api/history/" + id, { method: "DELETE" }).then(function () { location.href = "/history"; });
  });
  $("dt-compare").addEventListener("click", function () {
    var other = $("dt-other").value;
    if (!other) return;
    NM.api("/api/history/compare?a=" + id + "&b=" + encodeURIComponent(other))
      .then(function (res) { renderCompare(res, other); })
      .catch(function (e) { $("dt-compare-summary").textContent = e.message; $("dt-compare-rows").replaceChildren(); });
  });
})();
