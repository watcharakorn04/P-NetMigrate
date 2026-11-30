// Module 8 — hardware compatibility check (deterministic rules).
(function () {
  "use strict";
  var NM = window.NM, T = NM.T, el = NM.el, $ = function (id) { return document.getElementById(id); };
  var VERDICT_CLS = {
    ok: "border-emerald-300 bg-emerald-50 text-emerald-900 dark:border-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200",
    renumber: "border-amber-300 bg-amber-50 text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200",
    trim_unused: "border-sky-300 bg-sky-50 text-sky-900 dark:border-sky-800 dark:bg-sky-950/40 dark:text-sky-200",
    incompatible: "border-rose-300 bg-rose-50 text-rose-900 dark:border-rose-800 dark:bg-rose-950/40 dark:text-rose-200",
  };
  var ICON = { ok: "✓", renumber: "↹", trim_unused: "✂", incompatible: "✕" };
  var STATE_CHIP = { active: "success", prepared: "review", unused: "skipped" };
  // verdict -> pass / needs action / fail badge
  var STATUS_OF = { ok: "pass", renumber: "action", trim_unused: "action", incompatible: "fail" };
  var STATUS_CLS = {
    pass: "bg-emerald-100 text-emerald-800 ring-emerald-300 dark:bg-emerald-900/40 dark:text-emerald-200 dark:ring-emerald-800",
    action: "bg-amber-100 text-amber-800 ring-amber-300 dark:bg-amber-900/40 dark:text-amber-200 dark:ring-amber-800",
    fail: "bg-rose-100 text-rose-800 ring-rose-300 dark:bg-rose-900/40 dark:text-rose-200 dark:ring-rose-800",
  };
  // Load sample commands: 4 physical ports (3 active, 1 prepared) + Loopback + VLAN interface.
  // Varied verdicts: Cisco ISR 4321 incompatible, ISR 4331 trim, C8200 renumber, C9200L ok.
  var SAMPLE_COMMANDS = {
    cisco_ios_xe: [
      "interface GigabitEthernet1/0/1", " description UPLINK-CORE", " switchport mode trunk", " switchport trunk allowed vlan 10,20",
      "interface GigabitEthernet1/0/2", " description USER-PC", " switchport mode access", " switchport access vlan 10",
      "interface GigabitEthernet1/0/3", " description AP-FLOOR1", " switchport mode access", " switchport access vlan 20", " no shutdown",
      "interface GigabitEthernet1/0/4", " description SPARE-PRINTER", " shutdown",
      "interface Loopback0", " ip address 10.255.0.1 255.255.255.255",
      "interface Vlan10", " ip address 10.10.10.1 255.255.255.0",
    ].join("\n") + "\n",
    huawei_vrp: [
      "interface GigabitEthernet0/0/1", " description UPLINK-CORE", " port link-type trunk", " port trunk allow-pass vlan 10 20",
      "interface GigabitEthernet0/0/2", " description USER-PC", " port link-type access", " port default vlan 10",
      "interface GigabitEthernet0/0/3", " description AP-FLOOR1", " port link-type access", " port default vlan 20", " undo shutdown",
      "interface GigabitEthernet0/0/4", " description SPARE-PRINTER", " shutdown",
      "interface LoopBack0", " ip address 10.255.0.1 255.255.255.255",
      "interface Vlanif10", " ip address 10.10.10.1 255.255.255.0",
    ].join("\n") + "\n",
  };
  function fmt(s, vars) { return String(s).replace(/\{(\w+)\}/g, function (m, k) { return vars[k] !== undefined ? vars[k] : m; }); }

  function src() { return document.querySelector('input[name="hw-src"]:checked').value; }
  function tgt() { return document.querySelector('input[name="hw-tgt"]:checked').value; }
  document.querySelectorAll('input[name="hw-src"]').forEach(function (r) { r.addEventListener("change", function () {
    $("hw-conversion").classList.toggle("hidden", src() !== "history"); $("hw-text-wrap").classList.toggle("hidden", src() !== "text"); }); });
  function syncTarget() {
    $("hw-device").classList.toggle("hidden", tgt() !== "device"); $("hw-model").classList.toggle("hidden", tgt() !== "model");
  }
  document.querySelectorAll('input[name="hw-tgt"]').forEach(function (r) { r.addEventListener("change", syncTarget); });

  // Load sample commands (Paste commands mode) for the vendor currently selected.
  $("hw-sample").addEventListener("click", function () {
    $("hw-text").value = SAMPLE_COMMANDS[$("hw-vendor").value] || SAMPLE_COMMANDS.huawei_vrp;
    $("hw-sample-note").textContent = T.hw_sample_loaded;
    $("hw-error").textContent = "";
  });

  // Catalogue filter pills (client-side) - vendor or type - combined with the live search box.
  var filterBtns = document.querySelectorAll("[data-hw-filter]");
  var currentFilter = "all";
  function searchTerms() {
    var box = $("hw-catalog-search");
    return String((box && box.value) || "").trim().toLowerCase().split(/\s+/).filter(Boolean);
  }
  function applyCatalog() {
    var f = currentFilter, terms = searchTerms(), shown = 0;
    document.querySelectorAll("[data-hw-row]").forEach(function (row) {
      var hay = (row.getAttribute("data-search") || row.getAttribute("data-hw-key") || "").toLowerCase();
      var show = (f === "all" || row.getAttribute("data-vendor") === f || row.getAttribute("data-kind") === f) &&
        terms.every(function (t) { return hay.indexOf(t) !== -1; });
      row.classList.toggle("hidden", !show);
      if (show) shown++;
    });
    var empty = $("hw-catalog-empty");
    if (empty) empty.classList.toggle("hidden", shown > 0);
    return shown;
  }
  function applyFilter(f) {
    currentFilter = f;
    filterBtns.forEach(function (b) { b.setAttribute("aria-pressed", b.getAttribute("data-hw-filter") === f ? "true" : "false"); });
    applyCatalog();
  }
  filterBtns.forEach(function (b) { b.addEventListener("click", function () { applyFilter(b.getAttribute("data-hw-filter")); }); });
  var searchBox = $("hw-catalog-search");
  if (searchBox) searchBox.addEventListener("input", applyCatalog);

  // Selected catalogue row: subtle emerald tint + "Selected" badge on the row whose model is the current target.
  var SELECTED_CLS = ["bg-emerald-50/70", "dark:bg-emerald-500/10"];
  function markSelected(key) {
    var hit = null;
    document.querySelectorAll("[data-hw-row]").forEach(function (row) {
      var on = !!key && row.getAttribute("data-hw-key") === key;
      SELECTED_CLS.forEach(function (c) { row.classList.toggle(c, on); });
      row.setAttribute("data-hw-selected", on ? "true" : "false");
      if (on) hit = row;
      var badge = row.querySelector ? row.querySelector("[data-hw-selected-badge]") : null;
      if (badge) badge.classList.toggle("hidden", !on);
    });
    return hit;
  }

  // Use model: TARGET MODEL -> From catalogue, select it, highlight the row, scroll up to the form.
  document.querySelectorAll("[data-hw-use-model]").forEach(function (b) {
    b.addEventListener("click", function () {
      var key = b.getAttribute("data-hw-use-model");
      document.querySelectorAll('input[name="hw-tgt"]').forEach(function (r) { r.checked = r.value === "model"; });
      syncTarget();
      $("hw-model").value = key;
      $("hw-error").textContent = "";
      var row = markSelected(key);
      var name = (row && row.getAttribute("data-hw-display")) || key;
      if (window.showToast) window.showToast(fmt(T.hw_selected_toast || "{model}", { model: name }), "success");
      var form = $("hw-form");
      if (form && form.scrollIntoView) form.scrollIntoView({ behavior: "smooth", block: "start" });
      if ($("hw-model").focus) $("hw-model").focus({ preventScroll: true });
    });
  });
  // Picking a model straight from the TARGET MODEL list moves the highlight too.
  $("hw-model").addEventListener("change", function () { markSelected($("hw-model").value); });
  window.NMHardware = { filter: applyCatalog, markSelected: markSelected };

  NM.api("/api/history?limit=50").then(function (res) {
    res.items.forEach(function (r) {
      var o = el("option", null, "#" + r.id + " · " + (r.hostname || r.filename || "—") + " · " + NM.dirName(r.direction));
      o.value = r.id; $("hw-conversion").appendChild(o);
    });
    preselectConversion();
  });

  // ?conversion=N (Single Conversion "Check Hardware" / Deploy pipeline): the server validates the id into
  // data-preselect, like /deploy; the query string is the fallback. A record older than the 50 listed
  // still gets its own option so the pipeline never lands on an empty picker.
  function preselectConversion() {
    var form = $("hw-form");
    var pre = (form && form.getAttribute("data-preselect")) || new URLSearchParams(location.search).get("conversion") || "";
    if (!/^\d+$/.test(pre)) return;
    var sel = $("hw-conversion");
    sel.value = pre;
    if (sel.value !== pre) {
      var o = el("option", null, "#" + pre);
      o.value = pre; sel.appendChild(o); sel.value = pre;
    }
    document.querySelectorAll('input[name="hw-src"]').forEach(function (r) { r.checked = r.value === "history"; });
    sel.classList.remove("hidden"); $("hw-text-wrap").classList.add("hidden");
  }
  NM.api("/api/devices").then(function (res) {
    $("hw-sum-mapped").textContent = String(res.items.filter(function (d) { return !!d.model; }).length);
    res.items.forEach(function (d) {
      var o = el("option", null, d.name + " · " + (d.model_name || T.inv_model_none));
      o.value = d.id; o.disabled = !d.model; $("hw-device").appendChild(o);
    });
    preselectDevice(res.items);
  });

  // ?device=N (Device Inventory "Check HW"): TARGET MODEL -> From inventory with that device selected.
  // Only a registered device with a hardware model can be picked; anything else leaves the form alone.
  function preselectDevice(items) {
    var form = $("hw-form");
    var pre = (form && form.getAttribute("data-preselect-device")) || new URLSearchParams(location.search).get("device") || "";
    if (!/^\d+$/.test(pre)) return;
    var dev = items.filter(function (d) { return String(d.id) === pre; })[0];
    if (!dev || !dev.model) return;
    document.querySelectorAll('input[name="hw-tgt"]').forEach(function (r) { r.checked = r.value === "device"; });
    syncTarget();
    $("hw-device").value = pre;
  }

  function stat(label, value) {
    var d = el("div", "nm-card p-3");
    d.appendChild(el("div", "text-xs text-slate-500 dark:text-slate-400", label));
    d.appendChild(el("div", "mt-0.5 text-xl font-semibold tabular-nums", String(value)));
    return d;
  }

  function render(r) {
    $("hw-empty").classList.add("hidden");
    $("hw-result").classList.remove("hidden");
    var v = $("hw-verdict");
    v.className = "rounded-xl border p-4 " + VERDICT_CLS[r.verdict];
    v.replaceChildren();
    var head = el("div", "flex items-center gap-3");
    head.appendChild(el("span", "grid h-9 w-9 place-items-center rounded-full bg-white/70 text-lg font-bold dark:bg-black/20", ICON[r.verdict]));
    var t = el("div");
    t.appendChild(el("div", "font-semibold", window.NM_LANG === "en" ? r.verdict_en : r.verdict_th));
    t.appendChild(el("div", "text-xs opacity-80", r.model.display + (r.device ? " · " + r.device.name : "")));
    head.appendChild(t);
    v.appendChild(head);
    var detail = [];
    if (r.out_of_range.length) detail.push(T.hw_out_of_range + ": " + r.out_of_range.join(", "));
    if (r.trim_candidates.length) detail.push(T.hw_trim + ": " + r.trim_candidates.join(", "));
    if (r.shortfall) detail.push(T.hw_shortfall + ": " + r.shortfall);
    detail.forEach(function (d) { v.appendChild(el("p", "mt-2 text-sm", d)); });
    var s = $("hw-stats"); s.replaceChildren();
    s.appendChild(stat(T.hw_capacity, r.capacity));
    s.appendChild(stat(T.hw_declared, r.declared));
    s.appendChild(stat(T.hw_state_active, r.active));
    s.appendChild(stat(T.hw_state_prepared, r.prepared));
    s.appendChild(stat(T.hw_state_unused, r.unused));
    renderUtil(r);
    $("hw-ranges").textContent = r.model.ranges.join(", ");
    var body = $("hw-ports"); body.replaceChildren();
    r.ports.forEach(function (p) {
      var tr = el("tr");
      tr.appendChild(el("td", "nm-td font-mono text-xs", p.name));
      var st = el("td", "nm-td"); st.appendChild(NM.chip(STATE_CHIP[p.state], T["hw_state_" + p.state])); tr.appendChild(st);
      tr.appendChild(el("td", "nm-td text-sm " + (p.exists ? "text-emerald-600 dark:text-emerald-400" : "text-rose-600 dark:text-rose-400"), p.exists ? "✓" : "✕ " + T.hw_not_on_model));
      body.appendChild(tr);
    });
  }

  function renderUtil(r) {
    var status = STATUS_OF[r.verdict] || "fail";
    var badge = $("hw-status-badge");
    badge.className = "rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ring-inset " + STATUS_CLS[status];
    badge.setAttribute("data-status", status);
    badge.textContent = T["hw_status_" + status];
    var label = fmt(T.hw_util_label, { used: r.declared, total: r.capacity });
    $("hw-util-label").textContent = label;
    $("hw-util").setAttribute("aria-label", T.hw_util + ": " + label);
    // Segments are scaled to whichever is larger, so an over-capacity file still fits the bar.
    var scale = Math.max(r.capacity, r.declared, 1);
    var pct = function (n) { return (Math.round((n / scale) * 1000) / 10) + "%"; };
    $("hw-util-active").style.width = pct(r.active);
    $("hw-util-prepared").style.width = pct(r.prepared);
    $("hw-util-unused").style.width = pct(r.unused);
    $("hw-util-over").textContent = r.declared > r.capacity ? fmt(T.hw_util_over, { n: r.declared - r.capacity }) : "";
    var matched = r.matched !== undefined ? r.matched : r.ports.filter(function (p) { return p.exists; }).length;
    $("hw-matched").textContent = matched + " / " + r.declared;
    var virt = r.virtual_skipped || [];
    $("hw-virtual-count").textContent = String(virt.length);
    var box = $("hw-virtual"); box.replaceChildren();
    if (!virt.length) box.appendChild(el("span", "text-xs text-slate-400 dark:text-slate-500", T.hw_virtual_none));
    virt.forEach(function (n) {
      box.appendChild(el("span", "rounded-full bg-slate-100 px-2 py-0.5 font-mono text-[11px] text-slate-600 ring-1 ring-inset ring-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:ring-slate-700", n));
    });
  }

  $("hw-check").addEventListener("click", function () {
    $("hw-error").textContent = "";
    var fd = new FormData();
    if (src() === "history") {
      if (!$("hw-conversion").value) { $("hw-error").textContent = T.dep_pick_conversion; return; }
      fd.append("conversion_id", $("hw-conversion").value);
    } else {
      if (!$("hw-text").value.trim()) { $("hw-error").textContent = T.empty_input; return; }
      fd.append("config", $("hw-text").value); fd.append("vendor", $("hw-vendor").value);
    }
    if (tgt() === "device") {
      if (!$("hw-device").value) { $("hw-error").textContent = T.hw_pick_device; return; }
      fd.append("device_id", $("hw-device").value);
    } else fd.append("model", $("hw-model").value);
    NM.api("/api/hardware/check", { method: "POST", body: fd }).then(render).catch(function (e) { $("hw-error").textContent = e.message; });
  });
})();
