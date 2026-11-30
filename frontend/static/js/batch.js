// Module 2 — batch conversion queue. Each queued file is sent on its own (progress, 2.3)
// under one batch id; the server builds the combined .zip from the audit history.
(function () {
  "use strict";
  var NM = window.NM, T = NM.T, el = NM.el, $ = function (id) { return document.getElementById(id); };
  var queue = [];       // {file, name, size, direction, mode, status, error, rows: []}
  var batchId = null;
  var running = false;
  var PROV = ["RULE", "AI", "SYSTEM", "UNCONVERTED", "NOT_NEEDED"];
  // Demo batch (fictional lab values) served from /static/samples/batch/.
  var SAMPLE_BATCH = ["sw-access-01.cfg", "core-rtr-01.txt", "huawei-dist-01.cfg"];

  function isZip(f) { return /\.zip$/i.test(f.name); }
  function accepted(f) { return /\.(txt|cfg|zip)$/i.test(f.name); }

  // ---- Queue persistence (sessionStorage): Back from History restores the queue, summary strip and
  // Preview buttons. Only metadata and the sanitized per-file result rows are kept, never file
  // contents (raw configs may hold credentials), so an item that was not sent yet comes back
  // without its File and asks to be added again.
  var STORE_KEY = "netmigrate-batch-queue";
  function store() { try { return window.sessionStorage || null; } catch (e) { return null; } }
  function cleanRow(r) {
    var o = {};
    Object.keys(r).forEach(function (k) { if (k !== "preview") o[k] = r[k]; });
    return o;
  }
  function saveQueue() {
    var s = store();
    if (!s) return;
    try {
      if (!queue.length) { s.removeItem(STORE_KEY); return; }
      s.setItem(STORE_KEY, JSON.stringify({
        batchId: batchId,
        items: queue.map(function (q) {
          return { name: q.name, size: q.size, direction: q.direction, mode: q.mode || "",
            status: q.status, error: q.error || "", rows: q.rows.map(cleanRow) };
        }),
      }));
    } catch (e) { /* quota or privacy mode: the queue simply is not restored */ }
  }
  function clearSaved() { var s = store(); try { if (s) s.removeItem(STORE_KEY); } catch (e) {} }
  function restoreQueue() {
    var s = store(), data = null;
    try { data = s && JSON.parse(s.getItem(STORE_KEY) || "null"); } catch (e) { data = null; }
    if (!data || !Array.isArray(data.items)) return;
    batchId = data.batchId || null;
    queue = data.items.map(function (it) {
      var unsent = it.status === "queued" || it.status === "running";   // its File did not survive navigation
      return { file: null, name: String(it.name || ""), size: Number(it.size) || 0, direction: it.direction || "default",
        mode: it.mode || "", status: unsent ? "queued" : it.status, error: it.error || "",
        rows: Array.isArray(it.rows) ? it.rows : [] };
    });
  }

  function addFiles(list) {
    $("batch-error").textContent = "";
    Array.prototype.forEach.call(list, function (f) {
      if (!accepted(f)) { $("batch-error").textContent = T.batch_bad_type + ": " + f.name; return; }
      queue.push({ file: f, name: f.name, size: f.size, direction: "default", mode: "", status: "queued", rows: [] });
    });
    render();
  }

  // ---- Mode cards: the radio cards drive the hidden #batch-mode select that next() reads.
  var modeRadios = document.querySelectorAll('input[name="batch-mode-card"]');
  function syncCardsFromSelect() {
    var v = $("batch-mode").value;
    Array.prototype.forEach.call(modeRadios, function (r) { r.checked = r.value === v; });
  }
  Array.prototype.forEach.call(modeRadios, function (r) {
    r.addEventListener("change", function () {
      if (r.checked && !r.disabled) $("batch-mode").value = r.value;
    });
  });
  $("batch-mode").addEventListener("change", syncCardsFromSelect);
  syncCardsFromSelect();

  // ---- Load sample batch: 3 demo configs (2 Cisco IOS-XE, 1 Huawei VRP) queued as real File objects.
  function loadSampleBatch() {
    if (running) return Promise.resolve();
    var btn = $("batch-sample");
    btn.disabled = true;
    $("batch-error").textContent = "";
    return Promise.all(SAMPLE_BATCH.map(function (name) {
      return fetch("/static/samples/batch/" + name, { cache: "no-store" }).then(function (r) {
        if (!r.ok) throw new Error(r.status);
        return r.text().then(function (text) { return new File([text], name, { type: "text/plain" }); });
      });
    }))
      .then(addFiles)
      .catch(function () { $("batch-error").textContent = T.batch_sample_failed; })
      .finally(function () { btn.disabled = running; });
  }

  function dirSelect(item) {
    var s = el("select", "nm-input py-1 text-xs");
    [["default", T.batch_use_default], ["auto", T.dir_auto], ["c2h", T.dir_c2h], ["h2c", T.dir_h2c]].forEach(function (o) {
      var opt = el("option", null, o[1]); opt.value = o[0]; s.appendChild(opt);
    });
    s.value = item.direction;
    s.disabled = item.status !== "queued" || !item.file;
    s.addEventListener("change", function () { item.direction = s.value; });
    return s;
  }

  function provCell(counts) {
    var wrap = el("div", "flex flex-wrap gap-1");
    PROV.forEach(function (k) {
      if (!counts[k]) return;
      var c = el("span", "nm-chip " + NM.BADGE[k], T["prov_" + k] + " " + counts[k]);
      wrap.appendChild(c);
    });
    return wrap;
  }

  // ---- Per-file preview (inline expandable row, loaded once from the audit record)
  function togglePreview(r) {
    var p = r.preview = r.preview || {};
    p.open = !p.open;
    if (p.open && !p.rec && !p.loading) {
      p.loading = true; p.error = "";
      NM.api("/api/history/" + r.history_id + "?lang=" + encodeURIComponent(window.NM_LANG || "en"))
        .then(function (rec) { p.rec = rec; })
        .catch(function (err) { p.error = err.message; })
        .finally(function () { p.loading = false; render(); });
    }
    render();
  }

  function previewRow(r) {
    var p = r.preview, tr = el("tr", "bg-slate-50 dark:bg-slate-950/40");
    tr.setAttribute("data-preview-row", String(r.history_id));
    var td = el("td", "px-4 py-3"); td.colSpan = 7; tr.appendChild(td);
    var box = el("div", "overflow-hidden rounded-lg border border-slate-200 bg-white dark:border-slate-700 dark:bg-slate-900");
    td.appendChild(box);
    var head = el("div", "flex flex-wrap items-center gap-2 border-b border-slate-200 px-3 py-2 dark:border-slate-700");
    head.appendChild(el("span", "font-mono text-xs font-semibold", r.output_name || r.filename));
    box.appendChild(head);
    if (p.loading) { box.appendChild(el("div", "p-4 text-sm text-slate-500 dark:text-slate-400", T.batch_preview_loading)); return tr; }
    if (p.error) { box.appendChild(el("div", "p-4 text-sm text-rose-600 dark:text-rose-400", p.error)); return tr; }
    if (!p.rec) return tr;
    var lines = p.rec.lines || [];
    head.appendChild(el("span", "text-xs text-slate-500 dark:text-slate-400", lines.length + " " + T.lines));
    if (r.provenance_counts) head.appendChild(provCell(r.provenance_counts));
    var actions = el("div", "ml-auto flex items-center gap-2");
    var copy = el("button", "rounded-md border border-slate-300 px-3 py-1 text-xs font-medium hover:bg-slate-50 dark:border-slate-700 dark:hover:bg-slate-800", T.copy);
    copy.type = "button"; copy.setAttribute("data-preview-copy", String(r.history_id));
    copy.addEventListener("click", function () { NM.copy(p.rec.output_text || "", copy); });
    var close = el("button", "rounded-md px-3 py-1 text-xs text-slate-500 hover:bg-slate-100 dark:text-slate-400 dark:hover:bg-slate-800", T.batch_preview_hide);
    close.type = "button";
    close.addEventListener("click", function () { togglePreview(r); });
    actions.appendChild(copy); actions.appendChild(close); head.appendChild(actions);
    var body = el("div", "nm-scroll max-h-96 overflow-auto py-1 font-mono text-[13px] leading-5");
    body.setAttribute("data-preview-body", String(r.history_id));
    lines.forEach(function (line, i) {
      var row = el("div", "flex items-start gap-2 px-3 hover:bg-slate-50 dark:hover:bg-slate-800/40");
      row.appendChild(el("span", "w-8 shrink-0 select-none text-right tabular-nums text-slate-400 dark:text-slate-500", String(i + 1)));
      row.appendChild(el("span", "nm-chip mt-0.5 shrink-0 " + (NM.BADGE[line.provenance] || ""), line.label || T["prov_" + line.provenance] || line.provenance));
      row.appendChild(el("pre", "min-w-0 flex-1 whitespace-pre-wrap break-all " + (line.is_comment ? "text-slate-500 dark:text-slate-400" : ""), line.text || " "));
      if (line.warning) { var w = el("span", "mt-0.5 cursor-help text-amber-500", "⚠"); w.title = line.warning; row.appendChild(w); }
      body.appendChild(row);
    });
    box.appendChild(body);
    return tr;
  }

  function resultRow(r) {
    var tr = el("tr", "bg-slate-50/50 dark:bg-slate-800/20");
    var name = el("td", "nm-td pl-8 font-mono text-xs");
    name.textContent = "↳ " + r.filename;
    tr.appendChild(name);
    tr.appendChild(el("td", "nm-td text-xs", r.direction ? NM.dirName(r.direction) : "—"));
    var st = el("td", "nm-td");
    st.appendChild(NM.chip(r.status, T["status_" + r.status] || r.status));
    if (r.reason) st.appendChild(el("div", "mt-1 max-w-xs text-xs text-slate-500 dark:text-slate-400", r.reason));
    tr.appendChild(st);
    var cov = el("td", "nm-td tabular-nums");
    if (r.coverage_percent !== undefined) {
      cov.appendChild(el("div", "text-sm font-semibold", r.coverage_percent + "%"));
      var bar = el("div", "mt-1 h-1.5 w-24 overflow-hidden rounded-full bg-slate-200 dark:bg-slate-700");
      var fill = el("div", "h-full " + (r.coverage_percent >= 90 ? "bg-emerald-500" : r.coverage_percent >= 60 ? "bg-amber-500" : "bg-rose-500"));
      fill.style.width = r.coverage_percent + "%";
      bar.appendChild(fill); cov.appendChild(bar);
    }
    tr.appendChild(cov);
    var prov = el("td", "nm-td");
    if (r.provenance_counts) prov.appendChild(provCell(r.provenance_counts));
    tr.appendChild(prov);
    tr.appendChild(el("td", "nm-td tabular-nums", r.secret_stripped_count !== undefined ? String(r.secret_stripped_count) : ""));
    var act = el("td", "nm-td whitespace-nowrap text-right");
    if (r.history_id) {
      var open = !!(r.preview && r.preview.open);
      var pv = el("button", "nm-btn px-2 py-1 text-xs " + (open ? "border-teal-500 text-teal-700 dark:text-teal-300" : ""), open ? T.batch_preview_hide : T.batch_preview);
      pv.type = "button"; pv.title = T.batch_preview_tip;
      pv.setAttribute("data-preview", String(r.history_id));
      pv.setAttribute("aria-expanded", open ? "true" : "false");
      pv.addEventListener("click", function () { togglePreview(r); });
      var dl = el("a", "nm-btn ml-1 px-2 py-1 text-xs", T.download_txt);
      dl.href = "/api/history/" + r.history_id + "/download";
      // new tab, so inspecting a record never leaves (or resets) the batch workspace
      var view = el("a", "nm-btn ml-1 px-2 py-1 text-xs", T.view);
      view.href = "/history/" + r.history_id;
      view.target = "_blank"; view.rel = "noopener";
      view.setAttribute("target", "_blank"); view.setAttribute("rel", "noopener");
      view.title = T.batch_view_tip;
      act.appendChild(pv); act.appendChild(dl); act.appendChild(view);
    }
    tr.appendChild(act);
    return tr;
  }

  // ---- Summary strip (computed from the per-file result rows)
  function summary(done) {
    var rows = [];
    queue.forEach(function (q) { rows = rows.concat(q.rows); });
    var conv = rows.filter(function (r) { return r.coverage_percent !== undefined; });
    var sum = function (f) { return rows.reduce(function (a, r) { return a + (f(r) || 0); }, 0); };
    var avg = conv.length ? Math.round(10 * conv.reduce(function (a, r) { return a + r.coverage_percent; }, 0) / conv.length) / 10 : null;
    return {
      done: done, total: queue.length,
      coverage: avg,
      ai: sum(function (r) { return r.provenance_counts && r.provenance_counts.AI; }),
      secrets: sum(function (r) { return r.secret_stripped_count; }),
      attention: rows.filter(function (r) {
        return r.warnings_count > 0 || (r.provenance_counts && r.provenance_counts.UNCONVERTED > 0);
      }).length,
    };
  }

  function paintSummary(s) {
    $("batch-sum-files").textContent = s.done + " / " + s.total;
    var bar = $("batch-sum-bar");
    bar.style.width = s.total ? (100 * s.done / s.total) + "%" : "0%";
    bar.classList.toggle("animate-pulse", running);
    $("batch-sum-coverage").textContent = s.coverage === null ? "—" : s.coverage + "%";
    $("batch-sum-ai").textContent = String(s.ai);
    $("batch-sum-secrets").textContent = String(s.secrets);
    $("batch-sum-attention").textContent = String(s.attention);
  }

  function render() {
    var body = $("batch-rows");
    body.replaceChildren();
    if (!queue.length) {
      var tr = el("tr"); var td = el("td", "p-8 text-center text-slate-400", T.batch_empty); td.colSpan = 7; tr.appendChild(td); body.appendChild(tr);
    }
    queue.forEach(function (item, idx) {
      var tr = el("tr");
      var name = el("td", "nm-td");
      name.appendChild(el("div", "font-mono text-xs font-medium", item.name));
      name.appendChild(el("div", "text-[11px] text-slate-400", (isZip(item) ? "ZIP · " : "") + Math.max(1, Math.round(item.size / 1024)) + " KB" +
        (item.mode ? " · " + NM.modeName(item.mode) : "")));
      tr.appendChild(name);
      var d = el("td", "nm-td"); d.appendChild(dirSelect(item)); tr.appendChild(d);
      var st = el("td", "nm-td"); st.appendChild(NM.chip(item.status, T["status_" + item.status] || item.status));
      if (item.error) st.appendChild(el("div", "mt-1 text-xs text-rose-600 dark:text-rose-400", item.error));
      if (item.status === "queued" && !item.file) {
        var readd = el("div", "mt-1 max-w-xs text-xs text-amber-700 dark:text-amber-300", T.batch_readd);
        readd.setAttribute("data-batch-readd", "1");
        st.appendChild(readd);
      }
      tr.appendChild(st);
      var filler = el("td", "nm-td"); filler.colSpan = 3; tr.appendChild(filler);
      var act = el("td", "nm-td text-right");
      if (item.status === "queued" && !running) {
        var rm = el("button", "nm-btn px-2 py-1 text-xs", T.remove); rm.type = "button";
        rm.addEventListener("click", function () { queue.splice(idx, 1); render(); });
        act.appendChild(rm);
      }
      tr.appendChild(act);
      body.appendChild(tr);
      item.rows.forEach(function (r) {
        body.appendChild(resultRow(r));
        if (r.preview && r.preview.open) body.appendChild(previewRow(r));
      });
    });
    var done = queue.filter(function (q) { return q.status !== "queued" && q.status !== "running"; }).length;
    $("batch-progress-text").textContent = queue.length ? (T.batch_progress + " " + done + " / " + queue.length) : "";
    $("batch-bar").style.width = queue.length ? (100 * done / queue.length) + "%" : "0%";
    $("batch-start").disabled = running || !queue.some(sendable);
    $("batch-sample").disabled = running;
    paintSummary(summary(done));
    var dl = $("batch-download");
    var ready = batchId && !running && done > 0;
    dl.classList.toggle("pointer-events-none", !ready);
    dl.classList.toggle("opacity-40", !ready);
    dl.setAttribute("aria-disabled", ready ? "false" : "true");
    if (ready) dl.href = "/api/batch/" + batchId + "/download";
    saveQueue();
  }

  function sendable(q) { return q.status === "queued" && !!q.file; }

  function next() {
    var item = queue.find(sendable);
    if (!item) { running = false; render(); return; }
    item.status = "running";
    item.mode = $("batch-mode").value;
    render();
    var fd = new FormData();
    fd.append("files", item.file, item.file.name);
    fd.append("direction", item.direction === "default" ? $("batch-direction").value : item.direction);
    fd.append("mode", item.mode);
    fd.append("lang", window.NM_LANG || "en");
    if (batchId) fd.append("batch_id", batchId);
    NM.api("/api/batch/convert", { method: "POST", body: fd })
      .then(function (res) {
        batchId = res.batch_id;
        item.rows = res.rows;
        var bad = res.rows.length && res.rows.every(function (r) { return r.status === "skipped" || r.status === "error"; });
        item.status = bad ? "skipped" : res.rows.some(function (r) { return r.status === "review"; }) ? "review" : "done";
      })
      .catch(function (err) { item.status = "error"; item.error = err.message; })
      .finally(next);
  }

  $("batch-files").addEventListener("change", function (e) { addFiles(e.target.files); e.target.value = ""; });
  var dz = $("dropzone");
  ["dragenter", "dragover"].forEach(function (ev) { dz.addEventListener(ev, function (e) { e.preventDefault(); dz.classList.add("border-teal-500"); }); });
  ["dragleave", "drop"].forEach(function (ev) { dz.addEventListener(ev, function (e) { e.preventDefault(); dz.classList.remove("border-teal-500"); }); });
  dz.addEventListener("drop", function (e) { if (e.dataTransfer) addFiles(e.dataTransfer.files); });
  $("batch-sample").addEventListener("click", loadSampleBatch);
  $("batch-start").addEventListener("click", function () { if (running) return; running = true; next(); });
  $("batch-clear").addEventListener("click", function () { if (running) return; queue = []; batchId = null; clearSaved(); render(); });
  restoreQueue();
  render();
})();
