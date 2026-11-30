// Module 4 — deployment: build filtered plan, edit, confirm, run (simulation by default), SSE log.
(function () {
  "use strict";
  var NM = window.NM, T = NM.T, el = NM.el, $ = function (id) { return document.getElementById(id); };
  var plan = null, planSource = null, logEntries = [], es = null, histItems = [], histFilter = "all", termRun = "";
  var TERM_DOT = { ready: "bg-emerald-400", live: "bg-rose-400", running: "bg-sky-400 animate-pulse", done: "bg-emerald-400", failed: "bg-rose-500" };
  var TERM_TEXT = { ready: "dep_term_ready", live: "dep_term_live", running: "dep_term_running", done: "dep_term_done", failed: "dep_term_failed" };
  var LEVEL_CLS = { INFO: "text-sky-300", SUCCESS: "text-emerald-300", WARNING: "text-amber-300", ERROR: "text-rose-400", COMMAND: "text-slate-100" };
  var VENDOR = { cisco_ios_xe: "Cisco IOS-XE", huawei_vrp: "Huawei VRP" };
  var MODE_BADGE = {
    simulation: "bg-sky-100 text-sky-800 ring-sky-600/20 dark:bg-sky-500/15 dark:text-sky-300",
    live: "bg-rose-100 text-rose-800 ring-rose-600/20 dark:bg-rose-500/15 dark:text-rose-300",
  };
  // Safe lab commands for "Load sample commands": a VLAN and an access port, plus a comment and the
  // mode/save terminators so the filtered plan visibly removes them. No credentials, no live values.
  var SAMPLE_COMMANDS = {
    cisco_ios_xe: [
      "! NetMigrate sample commands (lab only)",
      "configure terminal",
      "vlan 10",
      " name USERS",
      "interface GigabitEthernet0/1",
      " description Uplink",
      " switchport mode access",
      " switchport access vlan 10",
      "end",
    ],
    huawei_vrp: [
      "# NetMigrate sample commands (lab only)",
      "system-view",
      "vlan 10",
      " description USERS",
      " quit",
      "interface GigabitEthernet0/0/1",
      " description Uplink",
      " port link-type access",
      " port default vlan 10",
      " quit",
      "return",
    ],
  };

  function srcMode() { return document.querySelector('input[name="dep-src"]:checked').value; }
  function depMode() { return document.querySelector('input[name="dep-mode"]:checked').value; }
  function commandsText() { return $("dep-commands").value; }
  function countCommands() { $("dep-cmd-count").textContent = commandsText().split(/\r?\n/).filter(function (l) { return l.trim(); }).length; }

  // ---- 3-step progress bar: 1 choose -> 2 review -> 3 target & execute; 4 = all three done
  function setStep(n) {
    var bar = $("dep-steps");
    bar.setAttribute("data-current", String(n));
    bar.querySelectorAll("[data-step]").forEach(function (li) {
      var s = parseInt(li.getAttribute("data-step"), 10);
      li.setAttribute("data-state", s < n ? "done" : s === n ? "current" : "upcoming");
      if (s === n) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
    });
  }
  function currentStep() { return parseInt($("dep-steps").getAttribute("data-current"), 10) || 1; }
  // the shown plan no longer matches the source
  function sourceChanged() { if (currentStep() > 1) setStep(1); renderSourceSummary(null); }

  // ---- Selected source summary card (counts only; command text never goes here)
  function renderSourceSummary(p) {
    var card = $("dep-src-card");
    if (!card) return;
    card.setAttribute("data-state", p ? "ready" : "empty");
    $("dep-srcsum-empty").classList.toggle("hidden", !!p);
    $("dep-srcsum").classList.toggle("hidden", !p);
    if (!p) return;
    var label = T.dep_src_text;
    if (planSource && planSource.conversion_id) {
      var opt = $("dep-conversion").selectedOptions[0];
      label = opt && opt.value ? opt.textContent : "#" + planSource.conversion_id;
    }
    $("dep-srcsum-source").textContent = label;
    $("dep-srcsum-source").title = label;
    $("dep-srcsum-vendor").textContent = VENDOR[p.vendor] || p.vendor || "—";
    $("dep-srcsum-commands").textContent = String(p.commands.length);
    $("dep-srcsum-removed").textContent = String(p.removed.length);
    $("dep-srcsum-ai").textContent = String(p.ai_review_count || 0);
  }

  // ---- Terminal status bar: ready / live (mode armed) / running / done / failed
  function renderTerm() {
    var state = termRun || (depMode() === "live" ? "live" : "ready");
    var bar = $("dep-term-bar");
    if (!bar) return;
    bar.setAttribute("data-state", state);
    $("dep-term-dot").className = "h-2 w-2 shrink-0 rounded-full " + TERM_DOT[state];
    $("dep-term-state").textContent = T[TERM_TEXT[state]] || state;
    $("dep-term-lines").textContent = String(logEntries.length);
    $("dep-log-save").disabled = !logEntries.length;
  }
  function targetTouched() { if (plan && currentStep() === 2) setStep(3); }

  document.querySelectorAll('input[name="dep-src"]').forEach(function (r) {
    r.addEventListener("change", function () {
      $("dep-src-history").classList.toggle("hidden", srcMode() !== "history");
      $("dep-src-text").classList.toggle("hidden", srcMode() !== "text");
      sourceChanged();
    });
  });
  document.querySelectorAll('input[name="dep-mode"]').forEach(function (r) {
    r.addEventListener("change", function () { $("dep-live").classList.toggle("hidden", depMode() !== "live"); targetTouched(); renderTerm(); });
  });
  $("dep-conversion").addEventListener("change", sourceChanged);
  $("dep-text").addEventListener("input", sourceChanged);
  $("dep-vendor").addEventListener("change", sourceChanged);
  $("dep-device").addEventListener("change", targetTouched);

  function loadConversions() {
    NM.api("/api/history?limit=50").then(function (res) {
      var sel = $("dep-conversion");
      res.items.forEach(function (r) {
        var o = el("option", null, "#" + r.id + " · " + (r.hostname || r.filename || "—") + " · " + NM.dirName(r.direction) + " · " + NM.fmtDate(r.created_at));
        o.value = r.id; sel.appendChild(o);
      });
      var pre = $("deploy-root").getAttribute("data-preselect");
      if (pre) { sel.value = pre; if (sel.value === pre) $("dep-plan").click(); }
    });
  }

  function loadDevices(vendor) {
    NM.api("/api/devices" + (vendor ? "?vendor=" + vendor : "")).then(function (res) {
      var sel = $("dep-device"); sel.replaceChildren();
      var none = el("option", null, T.dep_device_none); none.value = ""; sel.appendChild(none);
      res.items.forEach(function (d) {
        var o = el("option", null, d.name + " · " + d.ip + ":" + d.ssh_port + (d.location ? " · " + d.location : "")); o.value = d.id; sel.appendChild(o);
      });
      var preDev = $("deploy-root").getAttribute("data-preselect-device");
      if (preDev) sel.value = preDev;   // stays "" when the device's vendor does not match the plan
    });
  }

  function renderPlan(p) {
    plan = p;
    $("dep-review").classList.remove("hidden");
    $("dep-target").classList.remove("hidden");
    $("dep-commands").value = p.commands.join("\n");
    countCommands();
    var ul = $("dep-removed"); ul.replaceChildren();
    p.removed.forEach(function (r) {
      var li = el("li", "flex gap-2 rounded border border-slate-200 p-1.5 dark:border-slate-800");
      li.appendChild(NM.chip(r.reason === "credential" || r.reason === "unconverted" ? "error" : r.reason === "ai_review" ? "review" : "skipped", T["dep_reason_" + r.reason] || r.reason));
      li.appendChild(el("code", "min-w-0 break-all font-mono text-slate-600 dark:text-slate-300", r.reason === "credential" ? T.dep_secret_hidden : r.text));
      ul.appendChild(li);
    });
    $("dep-removed-count").textContent = p.removed.length;
    $("dep-ai-count").textContent = p.ai_review_count;
    $("dep-ack").checked = false;
    $("dep-ack-wrap").classList.toggle("hidden", !p.requires_review_ack);
    $("dep-ack-wrap").classList.toggle("flex", p.requires_review_ack);
    setStep(2);
    renderSourceSummary(p);
    loadDevices(p.vendor);
  }

  $("dep-plan").addEventListener("click", function () {
    $("dep-error").textContent = "";
    var body;
    if (srcMode() === "history") {
      if (!$("dep-conversion").value) { $("dep-error").textContent = T.dep_pick_conversion; $("dep-target").classList.remove("hidden"); return; }
      body = { conversion_id: parseInt($("dep-conversion").value, 10) };
    } else {
      if (!$("dep-text").value.trim()) { $("dep-error").textContent = T.empty_input; $("dep-target").classList.remove("hidden"); return; }
      body = { text: $("dep-text").value, vendor: $("dep-vendor").value };
    }
    planSource = body;
    NM.api("/api/deploy/plan", { method: "POST", json: body }).then(renderPlan).catch(function (e) { $("dep-error").textContent = e.message; });
  });
  $("dep-commands").addEventListener("input", countCommands);

  // ---- Load sample commands (Paste commands mode): fill the vendor's lab sample and build the plan
  $("dep-sample").addEventListener("click", function () {
    $("dep-text").value = (SAMPLE_COMMANDS[$("dep-vendor").value] || SAMPLE_COMMANDS.huawei_vrp).join("\n");
    sourceChanged();
    $("dep-plan").click();
  });

  $("dep-run").addEventListener("click", function () {
    $("dep-error").textContent = "";
    if (!plan) return;
    targetTouched();
    if (plan.requires_review_ack && !$("dep-ack").checked) { $("dep-error").textContent = T.dep_need_ack; return; }
    if (depMode() === "live") {
      if (!$("dep-device").value) { $("dep-error").textContent = T.dep_need_device; return; }
      if (!$("dep-lab").checked) { $("dep-error").textContent = T.dep_need_lab; return; }
    }
    var cmds = commandsText().split(/\r?\n/).filter(function (l) { return l.trim(); });
    if (!cmds.length) { $("dep-error").textContent = T.dep_no_commands; return; }
    $("dep-confirm-sub").textContent = (depMode() === "live" ? T.dep_mode_live : T.dep_mode_sim) + " · " + VENDOR[plan.vendor] +
      " · " + ($("dep-device").selectedOptions[0] ? $("dep-device").selectedOptions[0].textContent : "") + " · " + cmds.length + " " + T.dep_commands;
    $("dep-confirm-list").textContent = cmds.join("\n");
    $("dep-confirm").showModal();
  });
  $("dep-confirm-cancel").addEventListener("click", function () { $("dep-confirm").close(); });

  $("dep-confirm-ok").addEventListener("click", function () {
    $("dep-confirm").close();
    var body = {
      vendor: plan.vendor, commands: commandsText(), mode: depMode(), confirm: true,
      acknowledge_review: $("dep-ack").checked, lab_confirm: $("dep-lab").checked,
      conversion_id: planSource && planSource.conversion_id ? planSource.conversion_id : null,
      device_id: $("dep-device").value ? parseInt($("dep-device").value, 10) : null,
    };
    if (depMode() === "live") { body.username = $("dep-user").value; body.password = $("dep-pass").value; }
    NM.api("/api/deploy/run", { method: "POST", json: body })
      .then(function (res) { $("dep-pass").value = ""; stream(res); })
      .catch(function (e) { $("dep-error").textContent = e.message; });
  });

  // ---- Live log: level/search filters, Copy (visible lines), Clear (console only)
  function activeLevels() {
    var levels = {};
    document.querySelectorAll("[data-level]").forEach(function (c) { levels[c.getAttribute("data-level")] = c.checked; });
    return levels;
  }
  function visibleEntries() {
    var q = $("dep-log-q").value.toLowerCase(), levels = activeLevels();
    return logEntries.filter(function (e) { return levels[e.level] && (!q || e.message.toLowerCase().indexOf(q) >= 0); });
  }
  function renderLog() {
    var box = $("dep-log"), shown = visibleEntries();
    box.replaceChildren();
    renderTerm();
    if (!shown.length) {
      box.appendChild(el("div", "text-slate-500", logEntries.length ? T.dep_log_no_match : T.dep_log_empty));
      return;
    }
    shown.forEach(function (e) {
      var row = el("div", "flex gap-2");
      row.appendChild(el("span", "shrink-0 text-slate-500", e.ts.slice(11, 19)));
      row.appendChild(el("span", "w-16 shrink-0 font-semibold " + LEVEL_CLS[e.level], e.level));
      row.appendChild(el("span", "min-w-0 whitespace-pre-wrap break-all", e.message));
      box.appendChild(row);
    });
    box.scrollTop = box.scrollHeight;
  }
  $("dep-log-copy").addEventListener("click", function () {
    var shown = visibleEntries();
    if (!shown.length) return;
    NM.copy(shown.map(function (e) { return e.ts.slice(11, 19) + " " + e.level + " " + e.message; }).join("\n"), $("dep-log-copy"));
  });
  $("dep-log-clear").addEventListener("click", function () { logEntries = []; if (!es) termRun = ""; renderLog(); });
  // Download .log: every console line (the server already strips credentials from log messages)
  $("dep-log-save").addEventListener("click", function () {
    if (!logEntries.length) return;
    var text = logEntries.map(function (e) { return e.ts + " " + e.level + " " + e.message; }).join("\n") + "\n";
    var stamp = String(logEntries[0].ts || "").slice(0, 19).replace(/[^0-9]/g, "");
    NM.download("netmigrate-deploy-" + (stamp || "log") + ".log", text);
  });

  function setStatus(s) { var w = $("dep-status"); w.replaceChildren(NM.chip(s, T["status_" + s] || s)); }

  function stream(res) {
    if (es) es.close();
    logEntries = [];
    termRun = "running";
    renderLog();
    setStatus("running");
    $("dep-log-dl").classList.add("hidden");
    es = new EventSource("/api/deploy/jobs/" + res.job_id + "/events");
    es.addEventListener("log", function (ev) { logEntries.push(JSON.parse(ev.data)); renderLog(); });
    es.addEventListener("done", function (ev) {
      var d = JSON.parse(ev.data);
      setStatus(d.status);
      termRun = d.status === "success" ? "done" : "failed";
      renderTerm();
      es.close(); es = null;
      $("dep-log-dl").href = "/api/deployments/" + d.deployment_id + "/log.txt";
      $("dep-log-dl").classList.remove("hidden");
      setStep(4);
      refreshSummary();
    });
    es.onerror = function () { if (es) { es.close(); es = null; termRun = ""; renderTerm(); } };
  }

  // ---- Summary strip + deployment history
  function renderSummary(s) {
    $("dep-sum-total").textContent = String(s.total);
    $("dep-sum-sim").textContent = String(s.simulation);
    $("dep-sum-live").textContent = String(s.live);
  }

  function loadActiveDevices() {
    NM.api("/api/devices?status=active").then(function (res) { $("dep-sum-devices").textContent = String(res.items.length); }).catch(function () {});
  }

  function loadHistory() {
    NM.api("/api/deployments").then(function (res) {
      var items = res.items;
      renderSummary(res.summary || {
        total: items.length,
        simulation: items.filter(function (d) { return d.mode !== "live"; }).length,
        live: items.filter(function (d) { return d.mode === "live"; }).length,
      });
      histItems = items;
      renderHistory();
    });
  }

  // ---- History mode filter (All / Simulation / Live), applied client-side to the loaded rows
  function histMatches(d) { return histFilter === "all" || (histFilter === "live" ? d.mode === "live" : d.mode !== "live"); }
  function renderHistory() {
    var items = histItems.filter(histMatches);
    var body = $("dep-history"); body.replaceChildren();
    if (!items.length) {
      var tr = el("tr"), td = el("td", "p-6 text-center text-slate-400", histItems.length ? T.dep_hist_filter_empty : T.dep_history_empty);
      td.colSpan = 7; tr.appendChild(td); body.appendChild(tr);
    }
    items.forEach(function (d) {
      var tr = el("tr", "hover:bg-slate-50 dark:hover:bg-slate-800/40");
      tr.setAttribute("data-mode", d.mode); tr.setAttribute("data-status", d.status);
      tr.appendChild(el("td", "nm-td tabular-nums text-slate-400", String(d.id)));
      tr.appendChild(el("td", "nm-td whitespace-nowrap text-xs", NM.fmtDate(d.created_at)));
      var dev = el("td", "nm-td text-xs");
      dev.appendChild(el("div", "font-medium", (d.device_name || "—") + (d.host ? " · " + d.host : "")));
      var meta = el("div", "mt-0.5 flex flex-wrap gap-x-2 text-[11px] text-slate-500 dark:text-slate-400");
      if (VENDOR[d.vendor]) meta.appendChild(el("span", null, VENDOR[d.vendor]));
      if (d.conversion_id) {
        var link = el("a", "text-teal-700 hover:underline dark:text-teal-400", T.dep_hist_conversion + " #" + d.conversion_id);
        link.href = "/history/" + encodeURIComponent(d.conversion_id); meta.appendChild(link);
      }
      if (meta.children.length) dev.appendChild(meta);
      tr.appendChild(dev);
      var md = el("td", "nm-td whitespace-nowrap");
      md.appendChild(NM.chip(d.mode === "live" ? "live" : "simulation", d.mode === "live" ? T.dep_mode_live : T.dep_mode_sim, MODE_BADGE));
      tr.appendChild(md);
      var st = el("td", "nm-td whitespace-nowrap"); st.appendChild(NM.chip(d.status, T["status_" + d.status] || d.status)); tr.appendChild(st);
      tr.appendChild(el("td", "nm-td tabular-nums", String(d.command_count)));
      var act = el("td", "nm-td whitespace-nowrap text-right"); var a = el("a", "nm-btn px-2 py-1 text-xs", T.download_log); a.href = "/api/deployments/" + d.id + "/log.txt"; act.appendChild(a); tr.appendChild(act);
      body.appendChild(tr);
    });
  }
  document.querySelectorAll("[data-hist-filter]").forEach(function (b) {
    b.addEventListener("click", function () {
      histFilter = b.getAttribute("data-hist-filter");
      document.querySelectorAll("[data-hist-filter]").forEach(function (x) {
        x.setAttribute("aria-pressed", x === b ? "true" : "false");
      });
      renderHistory();
    });
  });

  function refreshSummary() { loadHistory(); loadActiveDevices(); }

  $("dep-log-q").addEventListener("input", renderLog);
  document.querySelectorAll("[data-level]").forEach(function (c) { c.addEventListener("change", renderLog); });
  // /deploy?device_id=N (inventory Deploy shortcut): match the pasted-text vendor to that device.
  var preDevice = $("deploy-root").getAttribute("data-preselect-device");
  if (preDevice) {
    NM.api("/api/devices/" + preDevice).then(function (d) { $("dep-vendor").value = d.vendor; }).catch(function () {});
  }
  renderTerm();
  renderSourceSummary(null);
  loadConversions();
  refreshSummary();
})();
