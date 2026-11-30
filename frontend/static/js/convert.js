// Single conversion workspace (module 1). All server text is inserted with textContent.
(function () {
  "use strict";
  var T = window.NM_I18N || {};
  var LANG = window.NM_LANG || "en";
  var $ = function (id) { return document.getElementById(id); };

  var editor = $("editor"), direction = $("direction"), fileInput = $("file-input");
  var currentFile = null;      // File chosen via upload (sent as multipart) until the editor is edited
  var lastRequest = null;      // {direction, text} of the last conversion — reused by "Send Selected"
  var lastResult = null;

  var BADGE = {
    RULE: "bg-emerald-100 text-emerald-800 ring-emerald-600/20 dark:bg-emerald-500/15 dark:text-emerald-300",
    AI: "bg-amber-100 text-amber-900 ring-amber-600/30 dark:bg-amber-500/15 dark:text-amber-300",
    SYSTEM: "bg-sky-100 text-sky-800 ring-sky-600/20 dark:bg-sky-500/15 dark:text-sky-300",
    UNCONVERTED: "bg-rose-100 text-rose-800 ring-rose-600/20 dark:bg-rose-500/15 dark:text-rose-300",
    NOT_NEEDED: "bg-slate-200 text-slate-700 ring-slate-500/20 dark:bg-slate-700/60 dark:text-slate-300",
  };
  var STRIPE = { RULE: "border-emerald-500", AI: "border-amber-500", SYSTEM: "border-sky-500", UNCONVERTED: "border-rose-500", NOT_NEEDED: "border-slate-400" };
  var ROW_TINT = { AI: "bg-amber-50/70 dark:bg-amber-500/5", UNCONVERTED: "bg-rose-50/70 dark:bg-rose-500/5" };
  var ORDER = ["RULE", "AI", "SYSTEM", "UNCONVERTED", "NOT_NEEDED"];

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  // ---------------------------------------------------------------- draft persistence
  var DRAFT_KEY = "netmigrate-draft";
  function saveDraft() {
    try { sessionStorage.setItem(DRAFT_KEY, JSON.stringify({ text: editor.value, direction: direction.value })); } catch (e) {}
  }
  function restoreDraft() {
    try {
      var d = JSON.parse(sessionStorage.getItem(DRAFT_KEY) || "null");
      if (d) { editor.value = d.text || ""; if (d.direction) direction.value = d.direction; }
    } catch (e) {}
  }
  document.addEventListener("nm:before-lang-switch", saveDraft);

  function updateCount() {
    var text = editor.value;
    $("line-count").textContent = text ? text.split(/\r?\n/).length : 0;
    renderGutter();
  }

  // ---------------------------------------------------------------- source line numbers
  // The textarea does not wrap (wrap="off"), so source line N always sits at
  // padTop + (N - 1) * lineHeight inside it; the gutter and the highlight bar rely on that.
  var gutter = $("editor-gutter"), srcHighlight = $("src-highlight");
  var gutterCount = 0, highlightedLine = 0;

  function cssPx(prop, fallback) {
    if (typeof window.getComputedStyle !== "function") return fallback;
    var v = parseFloat(window.getComputedStyle(editor)[prop]);
    return isFinite(v) && v > 0 ? v : fallback;
  }
  function lineHeight() { return cssPx("lineHeight", 20); }
  function padTop() { return cssPx("paddingTop", 12); }

  function renderGutter() {
    if (!gutter) return;
    var text = editor.value;
    var n = text ? text.split(/\r?\n/).length : 1;
    if (n !== gutterCount) {
      gutterCount = n;
      var parts = new Array(n);
      for (var i = 0; i < n; i++) parts[i] = i + 1;
      gutter.textContent = parts.join("\n");
    }
    syncGutter();
  }

  function positionHighlight() {
    if (!srcHighlight || !srcHighlight.style) return;
    if (!highlightedLine || highlightedLine > gutterCount) { srcHighlight.classList.add("hidden"); return; }
    var lh = lineHeight();
    var top = padTop() + (highlightedLine - 1) * lh - (editor.scrollTop || 0);
    srcHighlight.style.top = top + "px";
    srcHighlight.classList.toggle("hidden", top < -lh || top > (editor.clientHeight || 0));
  }

  function syncGutter() {
    if (gutter) gutter.scrollTop = editor.scrollTop || 0;
    positionHighlight();
  }
  editor.addEventListener("scroll", syncGutter);

  function highlightSource(line) { highlightedLine = line || 0; positionHighlight(); }

  // Scroll the editor so source `line` is level with `row` (a result line) on screen.
  // Without a row (or when the panes are stacked) the line is centred instead.
  function alignSource(line, row) {
    var lh = lineHeight(), lineTop = padTop() + (line - 1) * lh, target;
    if (row && sideBySide()) {
      target = lineTop - (row.getBoundingClientRect().top - editor.getBoundingClientRect().top);
    } else {
      target = lineTop - (editor.clientHeight - lh) / 2;
    }
    editor.scrollTop = Math.max(0, target);
    highlightSource(line);
  }

  // Sync-scroll: bring source `line` near the top of the editor viewport (one line of
  // context above it), smoothly, and flash the highlight bar so the eye finds it.
  function anchorSourceTop(line) {
    var lh = lineHeight();
    var target = Math.max(0, (line - 2) * lh);  // line lands one row below the top padding
    if (typeof editor.scrollTo === "function") {
      try { editor.scrollTo({ top: target, behavior: "smooth" }); } catch (e) { editor.scrollTop = target; }
    } else {
      editor.scrollTop = target;
    }
    highlightSource(line);
    flashHighlight();
  }

  var flashTimer = 0;
  var FLASH = ["ring-2", "ring-inset", "ring-teal-500/70", "dark:ring-teal-400/70"];
  function flashHighlight() {
    if (!srcHighlight || !srcHighlight.classList) return;
    FLASH.forEach(function (c) { srcHighlight.classList.add(c); });
    clearTimeout(flashTimer);
    flashTimer = setTimeout(function () {
      FLASH.forEach(function (c) { srcHighlight.classList.remove(c); });
    }, 700);
  }

  function sideBySide() {
    return typeof window.matchMedia === "function" && window.matchMedia("(min-width: 1024px)").matches;
  }

  // ---------------------------------------------------------------- input helpers
  editor.addEventListener("input", function () {
    currentFile = null;
    $("file-name").textContent = "";
    highlightedLine = 0;
    updateCount();
    saveDraft();
  });
  direction.addEventListener("change", saveDraft);

  // Single entry point for loading text into the editor (file upload, samples, clear).
  // It updates the JS state AND dispatches a real "input" event, so every listener
  // (line count, draft, and the Pre-scan / Convert source check) sees the new text.
  function setSource(text, name, file) {
    editor.value = text || "";
    editor.dispatchEvent(new Event("input", { bubbles: true }));  // resets currentFile
    currentFile = file || null;
    $("file-name").textContent = name || "";
    $("error").textContent = "";    showSource(false);  // new source text (upload, sample, clear): back to the editable split view
  }

  fileInput.addEventListener("change", function () {
    var f = fileInput.files && fileInput.files[0];
    if (!f) return;
    var reader = new FileReader();
    reader.onload = function () { setSource(String(reader.result || ""), f.name, f); };
    reader.readAsText(f);
    fileInput.value = "";
  });

  // A sample loads asynchronously. Pre-scan / Convert clicked while it is still in flight
  // must wait for it — otherwise they see an empty editor ("please paste commands first")
  // and the text appears right after, which looked like the buttons ignored the sample.
  var pendingSource = null;
  function whenSourceReady(fn) {
    if (pendingSource) pendingSource.then(fn, fn);
    else fn();
  }

  document.querySelectorAll("[data-sample]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var vendor = btn.getAttribute("data-sample");
      var load = pendingSource = fetch("/static/samples/" + vendor + "_sample.txt", { cache: "no-store" })
        .then(function (r) { if (!r.ok) throw new Error(T.request_failed + " (" + r.status + ")"); return r.text(); })
        .then(function (text) {
          direction.value = vendor === "cisco" ? "c2h" : "h2c";
          setSource(text, vendor + "_sample.txt", null);
        })
        .catch(function (err) { $("error").textContent = err.message || T.request_failed; })
        .finally(function () { if (pendingSource === load) pendingSource = null; });
    });
  });

  $("clear-btn").addEventListener("click", function () { setSource("", "", null); });

  function sourceText() { return editor.value; }  // always read the live editor value

  function selectedMode() {
    var r = document.querySelector('input[name="mode"]:checked');
    return r ? r.value : "rule_only";
  }

  function setBusy(busy) {
    ["prescan-btn", "convert-btn", "send-selected"].forEach(function (id) {
      var b = $(id);
      if (!b) return;
      if (busy) b.disabled = true;
      else if (id !== "send-selected") b.disabled = false;  // send-selected depends on ticks
    });
    if (!busy) refreshSendButton();
    $("busy").classList.toggle("hidden", !busy);
  }

  function formData() {
    var text = sourceText();
    if (!text.trim() && !currentFile) { $("error").textContent = T.empty_input; return null; }
    var fd = new FormData();
    fd.append("direction", direction.value);
    fd.append("lang", LANG);
    if (currentFile) fd.append("file", currentFile, currentFile.name);
    else fd.append("config", text);
    return fd;
  }

  function post(url, fd) {
    $("error").textContent = "";
    setBusy(true);
    return fetch(url, { method: "POST", body: fd })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (body) {
          if (!r.ok) throw new Error((body && body.detail) || (T.request_failed + " (" + r.status + ")"));
          return body;
        });
      })
      .catch(function (err) { $("error").textContent = err.message || T.request_failed; throw err; })
      .finally(function () { setBusy(false); });
  }

  // ---------------------------------------------------------------- pre-scan
  function renderPrescan(p) {
    $("prescan-empty").classList.add("hidden");
    $("prescan-body").classList.remove("hidden");
    $("ps-coverage").textContent = p.coverage_percent.toFixed(p.coverage_percent % 1 ? 1 : 0) + "%";
    $("ps-bar").style.width = p.coverage_percent + "%";
    $("ps-bar").className = "h-full rounded-full transition-all " +
      (p.coverage_percent >= 90 ? "bg-emerald-500" : p.coverage_percent >= 60 ? "bg-amber-500" : "bg-rose-500");
    $("ps-total").textContent = p.total_lines;
    $("ps-supported").textContent = p.supported_lines;
    $("ps-unsupported").textContent = p.unsupported_lines;
    $("ps-secrets").textContent = p.secret_stripped_count;
    var summary = $("ps-summary");
    if (summary) {
      summary.textContent = "· " + T.coverage + " " + $("ps-coverage").textContent +
        " · " + T.unsupported_lines + " " + p.unsupported_lines;
    }
    var panel = $("prescan-panel");
    if (panel) panel.open = true;
    var list = $("ps-list");
    list.replaceChildren();
    if (!p.unsupported_items.length) { list.appendChild(el("li", "text-slate-400", T.none)); return; }
    p.unsupported_items.forEach(function (item) {
      var li = el("li", "rounded-md border border-slate-200 p-2 dark:border-slate-800");
      var top = el("div", "flex gap-2");
      top.appendChild(el("span", "shrink-0 font-mono text-xs tabular-nums text-slate-400", T.line_no + " " + item.line_no));
      top.appendChild(el("code", "break-all font-mono text-xs", item.command));
      li.appendChild(top);
      li.appendChild(el("div", "mt-1 text-xs text-slate-500 dark:text-slate-400", item.reason));
      list.appendChild(li);
    });
  }

  $("prescan-btn").addEventListener("click", function () {
    whenSourceReady(function () {
      var fd = formData();
      if (fd) post("/api/prescan", fd).then(renderPrescan).catch(function () {});
    });
  });

  // ---------------------------------------------------------------- result
  function modeName(m) { return T["mode_" + m] || m; }

  var CODE_COMPACT = "truncate whitespace-pre";
  var CODE_WRAP = "whitespace-pre-wrap break-all";
  var CODE_LINE = "whitespace-pre";   // Final Output commands: one line, indentation kept; #result-lines scrolls sideways

  // Toggle a compact (truncated) explanation line between one line and its full text.
  function toggleCompact(pre) {
    var expanded = pre.getAttribute("data-expanded") === "1";
    if (!expanded && pre.scrollWidth <= pre.clientWidth) return false;  // nothing hidden
    CODE_COMPACT.split(" ").forEach(function (c) { pre.classList.toggle(c, expanded); });
    CODE_WRAP.split(" ").forEach(function (c) { pre.classList.toggle(c, !expanded); });
    pre.setAttribute("data-expanded", expanded ? "0" : "1");
    return true;
  }

  function renderLines() {
    var r = lastResult, box = $("result-lines"), showLabels = $("show-labels").checked;
    box.replaceChildren();
    syncLine = 0;
    var display = alignment().display;
    r.lines.forEach(function (line) {
      // bulk-tagged AI lines show the source line they were matched to (display only)
      var srcNo = display.get(line) || line.source_line;
      var row = el("div", "group flex min-h-5 items-start gap-3 border-l-4 pl-2 pr-4 " + STRIPE[line.provenance] + " " + (ROW_TINT[line.provenance] || "") +
        " hover:bg-slate-100/70 dark:hover:bg-slate-800/50" + (srcNo ? " cursor-pointer" : ""));
      var num = el("span", "w-9 shrink-0 select-none text-right text-xs leading-5 tabular-nums " +
        (srcNo ? "text-teal-600 group-hover:font-semibold dark:text-teal-400" : "text-slate-300 dark:text-slate-600"),
        srcNo || "·");
      if (srcNo) {
        row.setAttribute("data-src-line", String(srcNo));
        num.title = T.jump_to_source ? T.jump_to_source + " " + srcNo : String(srcNo);
      }
      row.appendChild(num);
      if (showLabels) {
        var badge = el("span", "my-px inline-flex w-32 shrink-0 justify-center truncate rounded px-1.5 font-sans text-[11px] font-medium leading-[18px] ring-1 ring-inset xl:w-44 " + BADGE[line.provenance], line.label);
        badge.title = line.label;
        row.appendChild(badge);
      }
      // Every result row stays one source-line tall so the panes don't drift apart.
      // Comments / explanations (and unconverted / not-needed lines) are cut to one line
      // with an ellipsis; the full text is on hover and a click on the text expands it.
      var compact = line.is_comment || line.provenance === "UNCONVERTED" || line.provenance === "NOT_NEEDED";
      var code = el("pre", "min-w-0 flex-1 " + (compact ? CODE_COMPACT : CODE_LINE) +
        (line.is_comment ? " text-slate-500 dark:text-slate-400" : ""), line.text || " ");
      if (compact && line.text) {
        code.title = line.text;
        code.setAttribute("data-compact", "1");
      }
      row.appendChild(code);
      if (line.warning) {
        var warn = el("span", "shrink-0 cursor-help leading-5 text-amber-500", "⚠");
        warn.title = line.warning;
        row.appendChild(warn);
      }
      box.appendChild(row);
    });
  }

  function renderLegend(r) {
    var legend = $("legend");
    legend.replaceChildren();
    ORDER.forEach(function (key) {
      var n = r.provenance_counts[key] || 0;
      var chip = el("span", "inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 ring-1 ring-inset " + BADGE[key]);
      chip.appendChild(el("span", "font-medium", T["prov_" + key]));
      chip.appendChild(el("span", "tabular-nums opacity-75", String(n)));
      legend.appendChild(chip);
    });
    legend.classList.remove("hidden");
    legend.classList.add("flex");
  }

  function renderMessages(r) {
    var notices = $("notices");
    notices.replaceChildren();
    r.notices.forEach(function (n) { notices.appendChild(el("p", "", "ℹ " + n)); });
    if (r.ai_sent_line_numbers.length) {
      notices.appendChild(el("p", "text-xs opacity-80", T.ai_sent + ": " + r.ai_sent_line_numbers.join(", ")));
    }
    notices.classList.toggle("hidden", !notices.childNodes.length);

    var list = $("warn-list");
    list.replaceChildren();
    r.warnings.forEach(function (w) { list.appendChild(el("li", "", w)); });
    $("warn-count").textContent = r.warnings.length;
    $("warnings").classList.toggle("hidden", !r.warnings.length);
  }

  function renderSelective(r) {
    var wrap = $("selective"), list = $("selective-list");
    list.replaceChildren();
    $("select-all").checked = false;
    var show = r.effective_mode === "rule_only" && r.unconverted_items.length > 0;
    wrap.classList.toggle("hidden", !show);
    if (!show) return;
    r.unconverted_items.forEach(function (item) {
      var li = el("li", "rounded-md border border-slate-200 dark:border-slate-800");
      var label = el("label", "flex cursor-pointer items-start gap-2 p-2 hover:bg-slate-50 dark:hover:bg-slate-800/50");
      var cb = el("input", "mt-0.5 rounded border-slate-300 text-amber-500 focus:ring-amber-500 dark:border-slate-600 dark:bg-slate-800");
      cb.type = "checkbox";
      cb.value = item.line_no;
      cb.disabled = !window.NM_AI_AVAILABLE;
      cb.addEventListener("change", refreshSendButton);
      label.appendChild(cb);
      var body = el("span", "min-w-0");
      var top = el("span", "flex gap-2");
      top.appendChild(el("span", "shrink-0 font-mono text-xs tabular-nums text-slate-400", T.line_no + " " + item.line_no));
      top.appendChild(el("code", "break-all font-mono text-xs", item.command));
      body.appendChild(top);
      body.appendChild(el("span", "mt-0.5 block text-xs text-slate-500 dark:text-slate-400", item.reason));
      label.appendChild(body);
      li.appendChild(label);
      list.appendChild(li);
    });
    $("select-all").disabled = !window.NM_AI_AVAILABLE;
    refreshSendButton();
  }

  function checkedLines() {
    return Array.prototype.map.call(document.querySelectorAll("#selective-list input:checked"), function (c) { return c.value; });
  }
  function refreshSendButton() {
    var btn = $("send-selected");
    if (btn) btn.disabled = !window.NM_AI_AVAILABLE || checkedLines().length === 0;
  }

  function renderResult(r) {
    lastResult = r;
    lastAlign = null;
    $("result-empty").classList.add("hidden");
    var panel = $("prescan-panel");
    if (panel) panel.open = false;  // the drawer overlays the result; get it out of the way
    $("copy-btn").disabled = false;
    $("download-btn").disabled = false;
    $("mode-info").textContent = T.requested_mode + ": " + modeName(r.requested_mode) + " · " + T.effective_mode + ": " + modeName(r.effective_mode);
    renderMessages(r);
    renderLegend(r);
    renderLines();
    renderAligned();
    sourceCollapsed = view === "align";
    applyView();
    renderSelective(r);
  }

  $("convert-btn").addEventListener("click", function () {
    whenSourceReady(function () {
      var fd = formData();
      if (!fd) return;
      fd.append("mode", selectedMode());
      var snapshot = { direction: direction.value, text: sourceText() };
      post("/api/convert", fd).then(function (r) { lastRequest = snapshot; renderResult(r); renderHistoryLink(r); renderPipeline(r); }).catch(function () {});
    });
  });

  $("select-all").addEventListener("change", function (e) {
    document.querySelectorAll("#selective-list input[type=checkbox]").forEach(function (c) { if (!c.disabled) c.checked = e.target.checked; });
    refreshSendButton();
  });

  $("send-selected").addEventListener("click", function () {
    if (!lastRequest) return;
    var fd = new FormData();
    fd.append("direction", lastRequest.direction);
    fd.append("config", lastRequest.text);
    fd.append("line_numbers", checkedLines().join(","));
    fd.append("lang", LANG);
    post("/api/convert/selected", fd).then(renderResult).catch(function () {});
  });

  $("show-labels").addEventListener("change", function () { if (lastResult) { renderLines(); renderAligned(); } });

  // ---------------------------------------------------------------- Line-by-Line aligned view
  // One row per source line (1..N): the source text on the left and every output line that
  // came from it on the right, so both sides share one row and one scrollbar however the
  // target vendor reorders its config. Output lines without a source line (system-generated
  // view exits, BGP ipv4-family, …) stay with the source row whose output they follow;
  // those before the first / after the last mapped line get a row of their own.
  var VENDOR_NAME = { cisco_ios_xe: "Cisco IOS-XE", huawei_vrp: "Huawei VRP" };
  var SEPARATOR = /^\s*(!.*|#.*)?$/;  // blank, "!" and "#" lines carry no command
  var view = "align";

  function srcRow(target) {
    return target && typeof target.closest === "function" ? target.closest("[data-src-line]") : null;
  }
  // Alignment of lastResult against the source it was converted from, computed once per result
  // and shared by Line-by-Line (rows) and Final Output (gutter numbers / data-src-line).
  var lastAlign = null;
  function alignment() {
    if (!lastAlign) {
      var text = lastRequest ? lastRequest.text : "";
      lastAlign = alignRows(lastResult, text ? text.split(/\r?\n/) : []);
    }
    return lastAlign;
  }
  function alignRows(r, sourceLines) {
    var buckets = {}, pre = [], pending = [], lastSrc = 0, max = sourceLines.length, order = new Map(), display = new Map();
    r.lines.forEach(function (line, i) {
      order.set(line, i);
      var src = line.source_line;
      if (!src) { pending.push(line); return; }
      if (pending.length) {
        if (lastSrc) Array.prototype.push.apply(buckets[lastSrc], pending);
        else Array.prototype.push.apply(pre, pending);
        pending = [];
      }
      (buckets[src] = buckets[src] || []).push(line);
      lastSrc = src;
      if (src > max) max = src;
    });
    if (!lastSrc) { pre = pending; pending = []; }
    redistributeBulkAi(buckets, sourceLines, order, display);
    return { buckets: buckets, pre: pre, post: pending, count: max, display: display };
  }

  // ---- AI bulk blocks: AI Only (and large hybrid AI blocks) tag a whole translated block with
  // the block's first source line. Spread those AI lines back over the source lines that have
  // no output of their own, by matching headers, interface names, VLAN IDs, hostnames, IPs and
  // keywords in sequential order. Display only: Final Output / Copy / Download are untouched.
  var BULK_AI_LINES = 4;      // more AI lines than this on one source line = a bulk-tagged block
  var MATCH_MIN = 3;          // a line needs at least this score to move to another source row
  var MATCH_WINDOW = 80;      // how far ahead (in candidate rows) a line may look for its source
  var EXIT_LINE = /^\s*(exit|quit)\s*$/i;
  var CANON_WORD = {
    sysname: "hostname", undo: "no", quit: "exit", "return": "end", "route-static": "route", "user-interface": "line",
    "snmp-agent": "snmp-server", "info-center": "logging", "link-type": "mode", header: "banner",
    "port-group": "range", "ip-address": "address"
  };
  function canonIfType(t) {
    t = t.toLowerCase();
    if (/^vlan/.test(t)) return "vlan";
    if (/^(port-channel|po|eth-trunk)$/.test(t)) return "agg";
    if (/^(lo|loopback)$/.test(t)) return "lo";
    if (/^(te|tengigabitethernet|xge|xgigabitethernet)$/.test(t)) return "x";
    if (/^g/.test(t)) return "g";
    if (/^(fa|fastethernet|eth|ethernet)$/.test(t)) return "fe";
    return t;
  }
  // token -> weight. Tokens with a digit (IDs, IPs, interface numbers) are distinctive.
  function matchTokens(text) {
    var toks = {}, words = String(text || "").trim().toLowerCase().split(/\s+/).filter(Boolean);
    function add(t, w) { if (t && (!toks[t] || toks[t] < w)) toks[t] = w; }
    words.forEach(function (w, i) {
      w = w.replace(/^["'(]+|["'),;]+$/g, "");
      if (!w) return;
      var iface = /^([a-z][a-z-]*?)(\d+(?:[\/.:]\d+)*)$/.exec(w);
      if (iface) {
        add("if:" + canonIfType(iface[1]) + iface[2], 4);
        add("#" + iface[2], 3);
      } else if (/\d/.test(w)) {
        add("#" + w, /^(255\.|0\.0\.0\.0$)/.test(w) ? 1 : 3);   // masks / 0.0.0.0 are not distinctive
      } else if (w.length > 1) {
        add(CANON_WORD[w] || w, 1);
      }
      if (i === 0) add("^" + (CANON_WORD[w] || w), 2);           // same leading keyword
    });
    return toks;
  }
  function matchScore(a, b) {
    var s = 0;
    for (var t in a) if (Object.prototype.hasOwnProperty.call(b, t)) s += a[t];
    return s;
  }

  // A source row whose output is only "System-generated" lines (e.g. the credential advisory of a
  // stripped `enable secret` / `username` line) does not end a bulk AI block: AI lines may still
  // belong to source lines after it. Untagged lines that merely follow it don't count.
  function systemOnly(lines) {
    return lines.every(function (l) { return l.provenance === "SYSTEM" || !l.source_line; });
  }

  // display (Map line -> source line) receives the matched source line of every moved line, so
  // Final Output can show it in its gutter without changing the output order or exported text.
  function redistributeBulkAi(buckets, sourceLines, order, display) {
    var owned = Object.keys(buckets).map(Number).sort(function (x, y) { return x - y; });
    var absorbed = {};
    owned.forEach(function (s, k) {
      if (absorbed[s]) return;
      var lines = buckets[s];
      var aiCount = lines.filter(function (l) { return l.provenance === "AI" && l.source_line === s; }).length;
      if (aiCount <= BULK_AI_LINES) return;
      var j = k + 1;
      while (j < owned.length && systemOnly(buckets[owned[j]])) j++;
      var end = j < owned.length ? owned[j] : Math.max(sourceLines.length, owned[j - 1]) + 1;
      var cands = [];
      for (var n = s; n < end; n++) {
        if (n === s || buckets[n] || !SEPARATOR.test(sourceLines[n - 1] || "")) cands.push(n);
      }
      if (cands.length < 2) return;
      var info = cands.map(function (n) {
        var t = sourceLines[n - 1] || "";
        if (n !== s && buckets[n]) absorbed[n] = true;
        return { n: n, tok: matchTokens(t), top: !/^\s/.test(t), exit: EXIT_LINE.test(t), out: [],
                 sys: n !== s && buckets[n] ? buckets[n] : [] };
      });
      var cur = 0;
      lines.forEach(function (line) {
        // the rule output of the tagged line itself stays where it is
        if (line.source_line === s && line.provenance !== "AI") { info[0].out.push(line); return; }
        var target = cur;
        if (line.provenance === "AI" && !line.is_comment && !SEPARATOR.test(line.text || "")) {
          if (EXIT_LINE.test(line.text)) {
            if (cur + 1 < info.length && info[cur + 1].exit) target = cur + 1;
          } else {
            var lt = matchTokens(line.text), top = !/^\s/.test(line.text), best = -1, bestScore = MATCH_MIN - 0.001, crossed = 0;
            for (var j = cur; j < info.length && j <= cur + MATCH_WINDOW; j++) {
              if (j > cur && info[j].top) crossed++;
              var sc = matchScore(lt, info[j].tok);
              if (!sc) continue;
              if (info[j].top === top) sc += 1;
              sc -= (j - cur) * 0.05 + (top ? 0 : crossed * 2);   // prefer near rows inside the same block
              if (sc > bestScore) { bestScore = sc; best = j; }
            }
            if (best >= 0) target = best;
            else if (!top && info[cur].out.length && cur + 1 < info.length && !info[cur + 1].top &&
                     !info[cur + 1].exit && !matchScore(lt, info[cur].tok)) target = cur + 1;   // sequential order
          }
        }
        cur = target;
        info[cur].out.push(line);
      });
      info.forEach(function (c) {
        c.out.forEach(function (l) { if (l.source_line && l.source_line !== c.n) display.set(l, c.n); });
        var all = c.out.concat(c.sys).sort(function (a, b) { return order.get(a) - order.get(b); });
        if (all.length || c.n === s) buckets[c.n] = all;
      });
    });
  }

  // One-line cell text: cut with an ellipsis, full text on hover, click expands it.
  function compactCode(text, extra) {
    var code = el("pre", "min-w-0 flex-1 " + CODE_COMPACT + (extra ? " " + extra : ""), text || " ");
    if (text) { code.title = text; code.setAttribute("data-compact", "1"); }
    return code;
  }

  function outputCell(lines, showLabels) {
    var cell = el("div", "min-w-0");
    lines.forEach(function (line) {
      var item = el("div", "flex min-h-5 items-start gap-2 border-l-4 pl-2 pr-3 " + STRIPE[line.provenance] + " " + (ROW_TINT[line.provenance] || ""));
      if (showLabels) {
        // fixed minimum width keeps the code column aligned; never truncated, so the longest
        // label ("AI-generated (Review Required)") is always shown in full
        var badge = el("span", "my-px inline-flex min-w-[12.5rem] shrink-0 justify-center whitespace-nowrap rounded px-1.5 font-sans text-[11px] font-medium leading-[18px] ring-1 ring-inset " + BADGE[line.provenance], line.label);
        badge.title = line.label;
        item.appendChild(badge);
      }
      item.appendChild(compactCode(line.text, line.is_comment ? "text-slate-500 dark:text-slate-400" : ""));
      if (line.warning) {
        var warn = el("span", "shrink-0 cursor-help leading-5 text-amber-500", "⚠");
        warn.title = line.warning;
        item.appendChild(warn);
      }
      cell.appendChild(item);
    });
    return cell;
  }

  function placeholderCell(text, tip) {
    var cell = el("div", "flex min-h-5 min-w-0 items-center border-l-4 border-transparent pl-2 pr-3");
    var chip = el("span", "inline-flex rounded px-1.5 font-sans text-[11px] font-medium leading-[18px] text-slate-500 ring-1 ring-inset ring-slate-300 dark:text-slate-400 dark:ring-slate-600", text);
    if (tip) chip.title = tip;
    cell.appendChild(chip);
    return cell;
  }

  var ALIGN_ROW = "grid grid-cols-2 border-b border-slate-100 hover:bg-slate-100/70 dark:border-slate-800/70 dark:hover:bg-slate-800/50";
  var ALIGN_LEFT = "flex min-h-5 min-w-0 items-start gap-3 border-r border-slate-200 pr-3 dark:border-slate-800";
  var ALIGN_NUM = "w-9 shrink-0 select-none text-right text-xs leading-5 tabular-nums ";

  function alignRow(lineNo, srcText, out, showLabels) {
    var row = el("div", ALIGN_ROW + (lineNo ? " cursor-pointer" : ""));
    var left = el("div", ALIGN_LEFT);
    left.appendChild(el("span", ALIGN_NUM + (lineNo ? "text-slate-400 dark:text-slate-500" : "text-slate-300 dark:text-slate-600"), lineNo || "·"));
    left.appendChild(compactCode(srcText, lineNo ? "" : "font-sans text-xs italic text-slate-400 dark:text-slate-500"));
    row.appendChild(left);
    if (lineNo) row.setAttribute("data-src-line", String(lineNo));
    if (out.length) row.appendChild(outputCell(out, showLabels));
    else if (lineNo && !SEPARATOR.test(srcText)) row.appendChild(placeholderCell(T.align_merged, T.align_merged_tip));
    else row.appendChild(el("div", "min-h-5"));
    return row;
  }

  function renderAligned() {
    var box = $("result-align"), r = lastResult;
    if (!box || !r) return;
    box.replaceChildren();
    var showLabels = $("show-labels").checked;
    var text = lastRequest ? lastRequest.text : "";
    var source = text ? text.split(/\r?\n/) : [];
    var a = alignment();

    var head = el("div", "sticky top-0 z-10 grid grid-cols-2 border-b border-slate-200 bg-white/95 font-sans text-[11px] font-semibold uppercase tracking-wide text-slate-500 backdrop-blur dark:border-slate-800 dark:bg-slate-900/95 dark:text-slate-400");
    head.appendChild(el("div", "truncate border-r border-slate-200 py-1.5 pl-12 pr-3 dark:border-slate-800",
      T.align_source + " · " + (VENDOR_NAME[r.source_vendor] || r.source_vendor)));
    head.appendChild(el("div", "truncate py-1.5 pl-3 pr-3",
      T.align_target + " · " + (VENDOR_NAME[r.target_vendor] || r.target_vendor)));
    box.appendChild(head);

    if (a.pre.length) box.appendChild(alignRow(0, T.align_generated, a.pre, showLabels));
    for (var n = 1; n <= a.count; n++) {
      box.appendChild(alignRow(n, source[n - 1] || "", a.buckets[n] || [], showLabels));
    }
    if (a.post.length) box.appendChild(alignRow(0, T.align_generated, a.post, showLabels));
  }

  // Line-by-Line <-> Final Output. Copy / Download always export the reordered target config.
  function applyView() {
    var isFinal = view === "final";
    document.querySelectorAll("[data-view]").forEach(function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-view") === view ? "true" : "false");
    });
    if (isFinal) sourceCollapsed = false;
    var sync = $("sync-scroll-wrap");
    if (sync) sync.classList.toggle("lg:inline-flex", isFinal);  // sync-scroll only drives Final Output
    if (!lastResult) return;
    $("result-lines").classList.toggle("hidden", !isFinal);
    $("result-align").classList.toggle("hidden", isFinal);    applyLayout();
  }
  document.querySelectorAll("[data-view]").forEach(function (b) {
    b.addEventListener("click", function () {
      view = b.getAttribute("data-view");
      sourceCollapsed = view === "align";  // Final Output restores the split, Line-by-Line goes full width
      applyView();
    });
  });

  // Line-by-Line already shows every source line in its left column, so the source editor is
  // collapsed and the result card spans the full width. Final Output, Edit Source, Clear,
  // a sample or an upload restore the two-column split.
  var sourceCollapsed = false;
  function applyLayout() {
    var collapse = sourceCollapsed && !!lastResult && view === "align";
    $("source-card").classList.toggle("hidden", collapse);
    $("result-card").classList.toggle("lg:col-span-2", collapse);
    var edit = $("edit-source-btn");
    edit.classList.toggle("hidden", !collapse);
    edit.classList.toggle("inline-flex", collapse);
    if (!collapse) { renderGutter(); positionHighlight(); }  // the editor was measured while hidden
  }
  function showSource(focus) {
    sourceCollapsed = false;
    applyLayout();
    if (focus && typeof editor.focus === "function") editor.focus();
  }
  $("edit-source-btn").addEventListener("click", function () { showSource(true); });
  applyView();

  // Drawers (pre-scan, warnings) overlay the result: only one is open at a time, Esc closes it.
  var drawers = document.querySelectorAll("[data-drawer]");
  drawers.forEach(function (d) {
    d.addEventListener("toggle", function () {
      if (d.open) drawers.forEach(function (o) { if (o !== d) o.open = false; });
    });
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") drawers.forEach(function (d) { d.open = false; });
  });

  // Hover an aligned row -> highlight its source line in the editor; click -> bring it level.
  var alignBox = $("result-align");
  alignBox.addEventListener("mouseover", function (e) {
    var row = srcRow(e.target);
    if (row) highlightSource(Number(row.getAttribute("data-src-line")));
  });
  alignBox.addEventListener("click", function (e) {
    if (typeof window.getSelection === "function" && String(window.getSelection())) return;  // copying text
    var pre = e.target && typeof e.target.closest === "function" ? e.target.closest("pre[data-compact]") : null;
    if (pre) toggleCompact(pre);
    var row = srcRow(e.target);
    if (row) alignSource(Number(row.getAttribute("data-src-line")), row);
  });

  // ---------------------------------------------------------------- result ⇄ source comparison
  var resultBox = $("result-lines");
  function syncOn() { var s = $("sync-scroll"); return !!(s && s.checked) && sideBySide(); }

  // Hover a result line → highlight its source line; click → bring the source line level with it.
  resultBox.addEventListener("mouseover", function (e) {
    var row = srcRow(e.target);
    if (row) highlightSource(Number(row.getAttribute("data-src-line")));
  });
  resultBox.addEventListener("click", function (e) {
    var sel0 = typeof window.getSelection === "function" ? String(window.getSelection()) : "";
    var pre = !sel0 && e.target && typeof e.target.closest === "function" ? e.target.closest("pre[data-compact]") : null;
    if (pre) toggleCompact(pre);
    var row = srcRow(e.target);
    if (!row) return;
    var sel = typeof window.getSelection === "function" ? String(window.getSelection()) : "";
    if (sel) return;  // the user is selecting text to copy, not jumping
    alignSource(Number(row.getAttribute("data-src-line")), row);
  });

  // Scrolling the result anchors the source pane to the top-most visible result row that
  // carries a data-src-line: that source line is scrolled near the top of the editor.
  // Only re-anchors when the anchor line changes, so a smooth scroll is never restarted
  // on every scroll frame.
  var syncQueued = false, syncLine = 0;
  function topSourceRow() {
    var boxTop = resultBox.getBoundingClientRect().top;
    var rows = resultBox.children;
    for (var i = 0; i < rows.length; i++) {
      var r = rows[i];
      if (r.getBoundingClientRect().bottom <= boxTop + 1) continue;  // scrolled past
      if (r.hasAttribute("data-src-line")) return r;
    }
    return null;
  }
  resultBox.addEventListener("scroll", function () {
    if (!syncOn() || syncQueued) return;
    syncQueued = true;
    window.requestAnimationFrame(function () {
      syncQueued = false;
      var row = topSourceRow();
      if (!row) return;
      var line = Number(row.getAttribute("data-src-line"));
      if (!line || line === syncLine) return;
      syncLine = line;
      anchorSourceTop(line);
    });
  });

  // ---------------------------------------------------------------- copy / download (clean CLI text)
  $("copy-btn").addEventListener("click", function () {
    if (!lastResult) return;
    var btn = $("copy-btn");
    var done = function () {
      btn.textContent = T.copied; setTimeout(function () { btn.textContent = T.copy; }, 1500);
      if (window.showToast) window.showToast(T.toast_copied, "success");
    };
    if (navigator.clipboard && window.isSecureContext) {
      navigator.clipboard.writeText(lastResult.text).then(done);
    } else {
      var ta = el("textarea", "fixed -left-[9999px]");
      ta.value = lastResult.text;
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand("copy"); done(); } finally { ta.remove(); }
    }
  });

  $("download-btn").addEventListener("click", function () {
    if (!lastResult) return;
    var stamp = new Date().toISOString().replace(/[-:]/g, "").slice(0, 13).replace("T", "-");
    var dir = lastResult.source_vendor === "cisco_ios_xe" ? "cisco-to-huawei" : "huawei-to-cisco";
    var blob = new Blob([lastResult.text], { type: "text/plain;charset=utf-8" });
    var a = el("a");
    a.href = URL.createObjectURL(blob);
    a.download = "netmigrate-" + dir + "-" + stamp + ".txt";
    document.body.appendChild(a);
    a.click();
    setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 0);
  });

  // Each conversion is saved to the audit history (module 5) — link to its record.
  function renderHistoryLink(r) {
    var a = $("history-link");
    if (!a) return;
    if (r.history_id) { a.href = "/history/" + r.history_id; a.classList.remove("hidden"); }
    else a.classList.add("hidden");
  }

  // One-click pipeline: Check Hardware / Deploy open the next module with this saved conversion pre-selected.
  var PIPELINE = { "pipeline-hardware": "/hardware?conversion=", "pipeline-deploy": "/deploy?conversion=" };
  function renderPipeline(r) {
    var id = r && r.history_id ? String(r.history_id) : "";
    Object.keys(PIPELINE).forEach(function (key) {
      var a = $(key);
      if (!a) return;
      if (id) a.href = PIPELINE[key] + encodeURIComponent(id);
      a.classList.toggle("hidden", !id);
      a.classList.toggle("inline-flex", !!id);
    });
  }
  Object.keys(PIPELINE).forEach(function (key) {
    var a = $(key);
    if (a) a.addEventListener("click", function () { if (window.showToast) window.showToast(T.pipeline_opening, "info"); });
  });

  restoreDraft();
  updateCount();
})();
