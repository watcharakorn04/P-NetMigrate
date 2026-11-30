// Module 5 — dashboard tiles/charts + audit history list.
// Charts are plain inline SVG / HTML (no chart library, no CDN). Each chart renders inside its own
// try/catch, so one bad value can never blank the other panels again.
(function () {
  "use strict";
  var NM = window.NM, T = NM.T, el = NM.el, $ = function (id) { return document.getElementById(id); };
  var SVG = "http://www.w3.org/2000/svg";
  var PAGE = 20, offset = 0, total = 0;
  var ORDER = ["RULE", "AI", "SYSTEM", "UNCONVERTED", "NOT_NEEDED"];
  var DOT = { RULE: "bg-emerald-500", AI: "bg-amber-500", SYSTEM: "bg-sky-500", UNCONVERTED: "bg-rose-500", NOT_NEEDED: "bg-slate-400" };
  var MODE_BADGE = {
    hybrid: "bg-violet-100 text-violet-800 ring-violet-600/20 dark:bg-violet-500/15 dark:text-violet-300",
    rule_only: "bg-sky-100 text-sky-800 ring-sky-600/20 dark:bg-sky-500/15 dark:text-sky-300",
    ai_only: "bg-amber-100 text-amber-900 ring-amber-600/30 dark:bg-amber-500/15 dark:text-amber-300",
  };
  var MODE_FALLBACK = "bg-slate-200 text-slate-700 ring-slate-500/20 dark:bg-slate-700/60 dark:text-slate-300";

  function num(v) { var n = Number(v); return isFinite(n) && n > 0 ? n : 0; }
  // thousand separators (5052 -> "5,052"); en-US grouping is used for both TH and EN so digits stay Arabic
  function fmtNum(v) { var n = Number(v); return v === null || v === undefined || v === "" || !isFinite(n) ? "—" : n.toLocaleString("en-US"); }

  // >= 90 emerald, 70–89 amber, < 70 rose
  function coverageClass(p) {
    var v = Number(p) || 0;
    if (v >= 90) return "text-emerald-700 dark:text-emerald-400";
    if (v >= 70) return "text-amber-700 dark:text-amber-400";
    return "text-rose-700 dark:text-rose-400";
  }
  function coverageLevel(p) { var v = Number(p) || 0; return v >= 90 ? "high" : v >= 70 ? "medium" : "low"; }

  function svg(tag, attrs) {
    var n = document.createElementNS(SVG, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }

  // Single-series bar chart: one hue, thin bars, rounded tops anchored to the baseline,
  // recessive axis, per-bar hover tooltip (title) and a direct label on the max bar only.
  function trendChart(box, data) {
    box.replaceChildren();
    data = (data || []).map(function (p) { return { day: String(p.day || ""), count: num(p.count) }; });
    if (!data.length) return;
    var W = 640, H = 180, pad = { l: 28, r: 8, t: 14, b: 22 };
    var max = Math.max(1, Math.max.apply(null, data.map(function (p) { return p.count; })));
    var s = svg("svg", { viewBox: "0 0 " + W + " " + H, class: "h-full w-full" });
    var innerW = W - pad.l - pad.r, innerH = H - pad.t - pad.b, step = innerW / data.length, bw = Math.max(4, step - 6);
    [0, 0.5, 1].forEach(function (f) {
      var y = pad.t + innerH * (1 - f);
      var gl = { x1: pad.l, x2: W - pad.r, y1: y, y2: y, class: "stroke-slate-200 dark:stroke-slate-800", "stroke-width": 1, "data-grid": f };
      if (f > 0) gl["stroke-dasharray"] = "3 4";      // subtle dashed gridlines; the baseline stays solid
      s.appendChild(svg("line", gl));
      var lab = svg("text", { x: pad.l - 6, y: y + 3, "text-anchor": "end", class: "fill-slate-400 text-[10px]" });
      lab.textContent = fmtNum(Math.round(max * f)); s.appendChild(lab);
    });
    var maxIdx = data.reduce(function (bi, p, i) { return p.count > data[bi].count ? i : bi; }, 0);
    data.forEach(function (p, i) {
      var h = innerH * p.count / max, x = pad.l + i * step + (step - bw) / 2, y = pad.t + innerH - h;
      var g = svg("g", { "data-bar": p.day, "data-count": p.count });
      var hit = svg("rect", { x: pad.l + i * step, y: pad.t, width: step, height: innerH, fill: "transparent" });
      var r = Math.min(5, bw / 2, h), base = pad.t + innerH;
      if (h > 0) {
        // rounded data-end at the top, square at the baseline
        var path = "M" + x + "," + base + "V" + (y + r) + "Q" + x + "," + y + " " + (x + r) + "," + y +
                   "H" + (x + bw - r) + "Q" + (x + bw) + "," + y + " " + (x + bw) + "," + (y + r) + "V" + base + "Z";
        g.appendChild(svg("path", { d: path, class: "fill-teal-600 dark:fill-teal-400" }));
      }
      var tip = svg("title", {}); tip.textContent = p.day + ": " + fmtNum(p.count) + " " + T.dash_conversions_unit; g.appendChild(tip);
      g.appendChild(hit);
      if (i === maxIdx && p.count > 0) {
        var lab = svg("text", { x: x + bw / 2, y: y - 3, "text-anchor": "middle", class: "fill-slate-600 text-[10px] font-medium dark:fill-slate-300" });
        lab.textContent = fmtNum(p.count); g.appendChild(lab);
      }
      if (i % 2 === (data.length - 1) % 2) {
        var dl = svg("text", { x: pad.l + i * step + step / 2, y: H - 6, "text-anchor": "middle", class: "fill-slate-400 text-[10px]" });
        dl.textContent = p.day.slice(5); g.appendChild(dl);
      }
      s.appendChild(g);
    });
    box.appendChild(s);
    var sum = data.reduce(function (a, p) { return a + p.count; }, 0);
    if ($("d-trend-total")) $("d-trend-total").textContent = T.dash_trend_total + ": " + fmtNum(sum) + " " + T.dash_conversions_unit;
  }

  // Segmented distribution bar (2px gaps) + legend with counts and percentages.
  function segmentBar(bar, parts) {
    var sum = parts.reduce(function (a, p) { return a + p.value; }, 0);
    bar.replaceChildren();
    parts.forEach(function (p) {
      if (sum && !p.value) return;
      var seg = el("div", "h-full " + p.cls);
      seg.style.width = sum ? (100 * p.value / sum) + "%" : (100 / parts.length) + "%";
      if (!sum) seg.classList.add("opacity-20");
      seg.title = p.label + ": " + fmtNum(p.value) + (sum ? " (" + Math.round(100 * p.value / sum) + "%)" : "");
      seg.setAttribute("data-segment", p.key);
      bar.appendChild(seg);
    });
    return sum;
  }
  function legendItem(tag, dotCls, label, value, sum) {
    var li = el(tag, "flex items-center gap-2");
    li.appendChild(el("span", "h-2.5 w-2.5 shrink-0 rounded-sm " + dotCls));
    li.appendChild(el("span", "", label));
    li.appendChild(el("span", "ml-auto tabular-nums text-slate-500 dark:text-slate-400",
      fmtNum(value) + (sum ? " (" + Math.round(100 * value / sum) + "%)" : "")));
    return li;
  }

  function shareChart(box, byDir) {
    box.replaceChildren();
    byDir = byDir || {};
    var parts = [["c2h", "bg-teal-600 dark:bg-teal-400"], ["h2c", "bg-indigo-500 dark:bg-indigo-400"]].map(function (p) {
      return { key: p[0], cls: p[1], label: NM.dirName(p[0]), value: num(byDir[p[0]]) };
    });
    var bar = el("div", "flex h-3 gap-0.5 overflow-hidden rounded bg-slate-100 dark:bg-slate-800");
    var sum = segmentBar(bar, parts);
    box.appendChild(bar);
    var legend = el("ul", "mt-3 space-y-1 text-sm");
    parts.forEach(function (p) { legend.appendChild(legendItem("li", p.cls, p.label, p.value, sum)); });
    box.appendChild(legend);
  }

  function linesChart(bar, ul, lines) {
    lines = lines || {};
    var parts = ORDER.map(function (k) { return { key: k, cls: DOT[k], label: T["prov_" + k] || k, value: num(lines[k]) }; });
    var sum = segmentBar(bar, parts);
    ul.replaceChildren();
    parts.forEach(function (p) {
      var li = legendItem("li", p.cls, p.label, p.value, sum);
      li.setAttribute("data-provenance", p.key);
      ul.appendChild(li);
    });
  }

  function guard(fn) { try { fn(); return true; } catch (e) { if (window.console) console.error(e); return false; } }

  function loadDashboard() {
    var charts = $("d-charts");
    return NM.api("/api/dashboard").then(function (d) {
      $("d-conversions").textContent = fmtNum(d.conversions);
      $("d-review").textContent = fmtNum(d.review_count);
      $("d-coverage").textContent = d.conversions ? d.avg_coverage + "%" : "—";
      $("d-secrets").textContent = fmtNum(d.secret_stripped);
      var ok = [
        guard(function () { trendChart($("d-trend"), d.trend); }),
        guard(function () { shareChart($("d-share"), d.by_direction); }),
        guard(function () { linesChart($("d-lines-bar"), $("d-lines"), d.lines); }),
      ].every(Boolean);
      if (charts) charts.setAttribute("data-state", ok ? "ready" : "error");
      $("d-chart-error").classList.toggle("hidden", ok);
    }).catch(function () {
      if (charts) charts.setAttribute("data-state", "error");
      $("d-chart-error").classList.remove("hidden");
    });
  }

  function params() {
    var p = new URLSearchParams();
    ["q", "direction", "mode", "kind"].forEach(function (k) { var v = $("h-" + k).value; if (v) p.set(k, v); });
    return p;
  }

  function loadList() {
    var p = params();
    $("h-export").href = "/api/history/export" + (p.toString() ? "?" + p.toString() : "");
    p.set("limit", PAGE); p.set("offset", offset);
    return NM.api("/api/history?" + p.toString()).then(function (res) {
      total = res.total;
      var body = $("h-rows"); body.replaceChildren();
      if (!res.items.length) {
        var tr = el("tr"), td = el("td", "p-8 text-center text-slate-400", T.history_empty); td.colSpan = 8; tr.appendChild(td); body.appendChild(tr);
      }
      res.items.forEach(function (r) {
        var tr = el("tr", "hover:bg-slate-50 dark:hover:bg-slate-800/40");
        tr.setAttribute("data-id", r.id);
        tr.appendChild(el("td", "nm-td tabular-nums text-slate-400", String(r.id)));
        tr.appendChild(el("td", "nm-td whitespace-nowrap text-xs", NM.fmtDate(r.created_at)));
        // fixed-width, single-line cells (truncate + full text in title) keep every row the same height
        var nm = el("td", "nm-td max-w-[16rem]");
        nm.setAttribute("data-col", "name");
        var mainText = r.hostname || r.filename || "—";
        var main = el("div", "truncate font-medium", mainText); main.title = mainText;
        nm.appendChild(main);
        var subText = (r.filename && r.hostname ? r.filename + " · " : "") + (r.kind === "batch" ? T.kind_batch : T.kind_single);
        var sub = el("div", "truncate text-xs text-slate-400", subText); sub.title = subText;
        nm.appendChild(sub);
        tr.appendChild(nm);
        tr.appendChild(el("td", "nm-td whitespace-nowrap text-xs", NM.dirName(r.direction)));
        var modeTd = el("td", "nm-td whitespace-nowrap");
        var modeChip = el("span", "nm-chip " + (MODE_BADGE[r.effective_mode] || MODE_FALLBACK), NM.modeName(r.effective_mode));
        modeChip.setAttribute("data-mode", r.effective_mode);
        modeTd.appendChild(modeChip); tr.appendChild(modeTd);
        var cov = el("td", "nm-td tabular-nums font-medium " + coverageClass(r.coverage_percent), r.coverage_percent + "%");
        cov.setAttribute("data-coverage", coverageLevel(r.coverage_percent));
        tr.appendChild(cov);
        var prov = el("td", "nm-td"), wrap = el("div", "flex flex-nowrap gap-1 whitespace-nowrap");
        [["RULE", r.count_rule], ["AI", r.count_ai], ["SYSTEM", r.count_system], ["UNCONVERTED", r.count_unconverted], ["NOT_NEEDED", r.count_not_needed]]
          .forEach(function (p) { if (p[1]) wrap.appendChild(el("span", "nm-chip " + NM.BADGE[p[0]], T["prov_" + p[0]] + " " + p[1])); });
        prov.appendChild(wrap); tr.appendChild(prov);
        var act = el("td", "nm-td whitespace-nowrap text-right");
        var view = el("a", "nm-btn px-2 py-1 text-xs", T.view); view.href = "/history/" + r.id;
        var dep = el("a", "nm-btn ml-1 px-2 py-1 text-xs text-teal-700 dark:text-teal-400", T.history_deploy);
        dep.href = "/deploy?conversion=" + encodeURIComponent(r.id); dep.title = T.history_deploy_tip;
        dep.setAttribute("data-action", "deploy");
        var hw = el("a", "nm-btn ml-1 px-2 py-1 text-xs text-indigo-700 dark:text-indigo-400", T.history_check_hw);
        hw.href = "/hardware?conversion=" + encodeURIComponent(r.id); hw.title = T.history_check_hw_tip;
        hw.setAttribute("data-action", "check-hw");
        var dl = el("a", "nm-btn ml-1 px-2 py-1 text-xs", T.download_txt); dl.href = "/api/history/" + r.id + "/download";
        var del = el("button", "nm-btn-danger ml-1 px-2 py-1 text-xs", T.delete); del.type = "button";
        del.addEventListener("click", function () {
          if (!confirm(T.confirm_delete)) return;
          NM.api("/api/history/" + r.id, { method: "DELETE" }).then(function () { loadList(); loadDashboard(); });
        });
        act.appendChild(view); act.appendChild(dep); act.appendChild(hw); act.appendChild(dl); act.appendChild(del);
        tr.appendChild(act);
        body.appendChild(tr);
      });
      $("h-count").textContent = total ? fmtNum(offset + 1) + "–" + fmtNum(Math.min(offset + PAGE, total)) + " / " + fmtNum(total) : "";
      $("h-prev").disabled = offset === 0;
      $("h-next").disabled = offset + PAGE >= total;
    }).catch(function () {});
  }

  var timer;
  $("h-q").addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(function () { offset = 0; loadList(); }, 250); });
  ["direction", "mode", "kind"].forEach(function (k) { $("h-" + k).addEventListener("change", function () { offset = 0; loadList(); }); });
  $("h-reset").addEventListener("click", function () {
    clearTimeout(timer);
    ["q", "direction", "mode", "kind"].forEach(function (k) { $("h-" + k).value = ""; });
    offset = 0; loadList();
  });
  $("h-prev").addEventListener("click", function () { offset = Math.max(0, offset - PAGE); loadList(); });
  $("h-next").addEventListener("click", function () { offset += PAGE; loadList(); });
  loadDashboard();
  loadList();
})();
