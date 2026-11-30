// Module 3 — device inventory CRUD with search/filter (register only, no credentials).
// Summary strip, vendor-aware hardware models, Load sample devices, Deploy shortcut.
// v0.6.13: Status filter, Reset, credential-free Export JSON, click-to-copy IP, Check HW link,
// toasts on save / edit / delete / sample load, guided empty state.
(function () {
  "use strict";
  var NM = window.NM, T = NM.T, el = NM.el, $ = function (id) { return document.getElementById(id); };
  var VENDOR = { cisco_ios_xe: "Cisco IOS-XE", huawei_vrp: "Huawei VRP" };
  var VENDOR_BADGE = {
    cisco_ios_xe: "bg-sky-100 text-sky-800 ring-sky-600/20 dark:bg-sky-500/15 dark:text-sky-300",
    huawei_vrp: "bg-rose-100 text-rose-800 ring-rose-600/20 dark:bg-rose-500/15 dark:text-rose-300",
  };
  var DEV_STATUS = { active: "success", inactive: "skipped", maintenance: "review", decommissioned: "error" };
  // Export JSON whitelist: the register has no credential columns, and the export never adds any.
  var EXPORT_FIELDS = ["id", "name", "ip", "ssh_port", "vendor", "model", "model_name", "os_version", "location", "status"];
  var FILTER_IDS = ["inv-q", "inv-f-vendor", "inv-f-location", "inv-f-status"];
  var shown = [];   // rows currently listed (what Export JSON downloads)
  var timer;
  function toast(msg, kind) { if (window.showToast) window.showToast(msg, kind || "success"); }
  // Fictional lab devices (RFC 5737 documentation range). Models are the closest catalogue entries,
  // so the hardware check (module 8) can use them; no credentials, by design.
  var SAMPLE_DEVICES = [
    { name: "SW-ACCESS-01", ip: "192.0.2.11", vendor: "cisco_ios_xe", model: "c9200l-24t-4g", os_version: "17.9.4", location: "Lab rack A", status: "active" },
    { name: "CORE-RTR-01", ip: "192.0.2.1", vendor: "cisco_ios_xe", model: "isr4331", os_version: "17.9.4", location: "Lab rack A", status: "active" },
    { name: "HUAWEI-DIST-01", ip: "192.0.2.21", vendor: "huawei_vrp", model: "s5735-l24t4x", os_version: "V200R021C00", location: "Lab rack B", status: "active" },
    { name: "HUAWEI-CORE-01", ip: "192.0.2.2", vendor: "huawei_vrp", model: "s5735-l48t4x", os_version: "V200R021C00", location: "Lab rack B", status: "maintenance" },
  ];

  // Only the selected vendor's models are offered; "No model set" stays for unlisted hardware.
  function filterModels() {
    var v = $("inv-vendor").value, sel = $("inv-model");
    Array.prototype.forEach.call(sel.querySelectorAll("optgroup[data-vendor-group]"), function (g) {
      g.hidden = g.getAttribute("data-vendor-group") !== v;
    });
    Array.prototype.forEach.call(sel.options, function (o) {
      if (!o.value) return;
      var off = o.getAttribute("data-vendor") !== v;
      o.hidden = off; o.disabled = off;   // disabled too: some browsers ignore hidden <option>
      if (off && o.selected) sel.value = "";
    });
  }

  function resetForm() {
    $("inv-form").reset();
    $("inv-id").value = "";
    $("inv-port").value = 22;
    $("inv-form-title").textContent = T.inv_add;
    $("inv-cancel").classList.add("hidden");
    $("inv-error").textContent = "";
    filterModels();
  }

  function edit(d) {
    $("inv-id").value = d.id;
    $("inv-name").value = d.name; $("inv-ip").value = d.ip; $("inv-vendor").value = d.vendor;
    filterModels();
    $("inv-model").value = d.model; $("inv-port").value = d.ssh_port; $("inv-os").value = d.os_version;
    $("inv-location").value = d.location; $("inv-status").value = d.status;
    $("inv-form-title").textContent = T.inv_edit + " — " + d.name;
    $("inv-cancel").classList.remove("hidden");
    $("inv-name").focus();
    toast(T.inv_editing + ": " + d.name, "info");
  }

  // Counts always describe the whole register, not the filtered table.
  function renderSummary(items) {
    var n = { total: items.length, cisco: 0, huawei: 0, active: 0 };
    items.forEach(function (d) {
      if (d.vendor === "cisco_ios_xe") n.cisco++;
      if (d.vendor === "huawei_vrp") n.huawei++;
      if (d.status === "active") n.active++;
    });
    $("inv-sum-total").textContent = n.total;
    $("inv-sum-cisco").textContent = n.cisco;
    $("inv-sum-huawei").textContent = n.huawei;
    $("inv-sum-active").textContent = n.active;
  }
  function loadSummary() { return NM.api("/api/devices").then(function (res) { renderSummary(res.items); return res.items; }); }

  function isFiltered() { return FILTER_IDS.some(function (i) { return !!$(i).value; }); }

  // Clipboard with a fallback for plain-http lab hosts; the toast names what was copied.
  function copyText(text) {
    var done = function () { toast(T.inv_copied_ip + ": " + text); };
    if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text).then(done, function () {});
    var ta = el("textarea", "fixed -left-[9999px]"); ta.value = text; document.body.appendChild(ta);
    if (ta.select) ta.select();
    try { document.execCommand("copy"); done(); } finally { ta.remove(); }
  }

  // Guided empty state: Load sample devices for an empty register, Reset filters when filters hide every row.
  function renderEmpty(body) {
    var filtered = isFiltered();
    var tr = el("tr"), td = el("td", "p-8 text-center"); td.colSpan = 7;
    td.setAttribute("data-inv-empty", filtered ? "filtered" : "register");
    td.appendChild(el("div", "text-sm font-medium text-slate-600 dark:text-slate-300", filtered ? T.inv_empty_filtered : T.inv_empty));
    td.appendChild(el("div", "mt-1 text-xs text-slate-400 dark:text-slate-500", filtered ? T.inv_empty_filtered_hint : T.inv_empty_hint));
    var b = el("button", "nm-btn mt-4 text-xs", filtered ? T.inv_reset : T.inv_sample); b.type = "button";
    b.setAttribute("data-inv-empty-action", filtered ? "reset" : "sample");
    b.addEventListener("click", filtered ? resetFilters : loadSamples);
    td.appendChild(b); tr.appendChild(td); body.appendChild(tr);
  }

  function renderRows(items) {
    var body = $("inv-rows"); body.replaceChildren();
    shown = items.slice();
    if (!items.length) renderEmpty(body);
    items.forEach(function (d) {
      var tr = el("tr", "hover:bg-slate-50 dark:hover:bg-slate-800/40");
      tr.setAttribute("data-device-id", d.id);
      tr.appendChild(el("td", "nm-td whitespace-nowrap px-2.5 font-medium", d.name));
      var ipTd = el("td", "nm-td whitespace-nowrap px-2.5 font-mono text-xs"), addr = d.ip + ":" + d.ssh_port;
      var ipBtn = el("button", "-mx-1 rounded px-1 font-mono text-xs text-slate-700 hover:bg-slate-100 hover:text-teal-700 focus:outline-none focus:ring-2 focus:ring-teal-500/40 dark:text-slate-300 dark:hover:bg-slate-800 dark:hover:text-teal-300", addr);
      ipBtn.type = "button"; ipBtn.title = T.inv_copy_ip_tip; ipBtn.setAttribute("data-copy-ip", addr);
      ipBtn.addEventListener("click", function () { copyText(addr); });
      ipTd.appendChild(ipBtn); tr.appendChild(ipTd);
      var v = el("td", "nm-td whitespace-nowrap px-2.5");
      var vb = el("span", "nm-chip " + (VENDOR_BADGE[d.vendor] || NM.STATUS.queued), VENDOR[d.vendor] || d.vendor);
      vb.setAttribute("data-vendor-badge", d.vendor); v.appendChild(vb); tr.appendChild(v);
      var m = el("td", "nm-td px-2.5 text-xs");
      m.appendChild(el("div", "", d.model_name || "—"));
      if (d.os_version) m.appendChild(el("div", "text-slate-400", d.os_version));
      tr.appendChild(m);
      tr.appendChild(el("td", "nm-td px-2.5 text-xs", d.location || "—"));
      var st = el("td", "nm-td whitespace-nowrap px-2.5"), sb = NM.chip(DEV_STATUS[d.status], T["dev_status_" + d.status]);
      sb.setAttribute("data-status-badge", d.status); st.appendChild(sb); tr.appendChild(st);
      var act = el("td", "nm-td whitespace-nowrap px-2.5 text-right");
      var dep = el("a", "inline-flex items-center whitespace-nowrap rounded-md bg-teal-600 px-2 py-1 text-xs font-semibold text-white shadow-sm hover:bg-teal-700", T.inv_deploy);
      dep.href = "/deploy?device_id=" + encodeURIComponent(d.id); dep.title = T.inv_deploy_tip;
      dep.setAttribute("data-deploy-device", d.id);
      act.appendChild(dep);
      if (d.model) {   // the hardware check needs a catalogue model
        var hw = el("a", "nm-btn ml-1 whitespace-nowrap px-2 py-1 text-xs", T.inv_check_hw);
        hw.href = "/hardware?device=" + encodeURIComponent(d.id); hw.title = T.inv_check_hw_tip;
        hw.setAttribute("data-check-hw", d.id); act.appendChild(hw);
      }
      var e = el("button", "nm-btn ml-1 whitespace-nowrap px-2 py-1 text-xs", T.edit); e.type = "button"; e.addEventListener("click", function () { edit(d); });
      var del = el("button", "nm-btn-danger ml-1 whitespace-nowrap px-2 py-1 text-xs", T.delete); del.type = "button";
      del.addEventListener("click", function () {
        if (!confirm(T.confirm_delete)) return;
        NM.api("/api/devices/" + d.id, { method: "DELETE" }).then(function () {
          if (String($("inv-id").value) === String(d.id)) resetForm();
          toast(T.inv_deleted + ": " + d.name);
          load();
        }).catch(function (err) { toast(err.message, "error"); });
      });
      act.appendChild(e); act.appendChild(del); tr.appendChild(act);
      body.appendChild(tr);
    });
  }

  function load() {
    var p = new URLSearchParams();
    if ($("inv-q").value) p.set("q", $("inv-q").value);
    if ($("inv-f-vendor").value) p.set("vendor", $("inv-f-vendor").value);
    if ($("inv-f-location").value) p.set("location", $("inv-f-location").value);
    if ($("inv-f-status").value) p.set("status", $("inv-f-status").value);
    var filtered = p.toString();
    if (!filtered) return loadSummary().then(renderRows);   // one request when nothing is filtered
    return Promise.all([NM.api("/api/devices?" + filtered).then(function (res) { renderRows(res.items); }), loadSummary()]);
  }

  // Adds the sample devices one by one through the normal API, skipping names already registered.
  function loadSamples() {
    var btn = $("inv-sample"); btn.disabled = true;
    $("inv-notice").textContent = ""; $("inv-error").textContent = "";
    NM.api("/api/devices").then(function (res) {
      var have = {};
      res.items.forEach(function (d) { have[d.name.toLowerCase()] = true; });
      var todo = SAMPLE_DEVICES.filter(function (s) { return !have[s.name.toLowerCase()]; });
      var skipped = SAMPLE_DEVICES.length - todo.length;
      return todo.reduce(function (chain, s) {
        return chain.then(function () { return NM.api("/api/devices", { method: "POST", json: Object.assign({ ssh_port: 22 }, s) }); });
      }, Promise.resolve()).then(function () {
        $("inv-notice").textContent = T.inv_sample_added + ": " + todo.length + (skipped ? " · " + skipped + " " + T.inv_sample_skipped : "");
        toast($("inv-notice").textContent);
      });
    }).catch(function (e) {
      $("inv-error").textContent = T.inv_sample_failed + (e && e.message ? ": " + e.message : "");
      toast($("inv-error").textContent, "error");
    }).then(function () { btn.disabled = false; return load(); });
  }

  $("inv-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var id = $("inv-id").value;
    var data = {
      name: $("inv-name").value, ip: $("inv-ip").value, vendor: $("inv-vendor").value,
      model: $("inv-model").value, ssh_port: parseInt($("inv-port").value || "22", 10),
      os_version: $("inv-os").value, location: $("inv-location").value, status: $("inv-status").value,
    };
    NM.api(id ? "/api/devices/" + id : "/api/devices", { method: id ? "PUT" : "POST", json: data })
      .then(function (saved) { resetForm(); toast((id ? T.inv_updated : T.inv_saved) + ": " + ((saved && saved.name) || data.name)); load(); })
      .catch(function (e) { $("inv-error").textContent = e.message; });
  });
  function resetFilters() {
    FILTER_IDS.forEach(function (i) { $(i).value = ""; });
    clearTimeout(timer);
    return load();
  }

  // Credential-free by construction: only the whitelisted register fields are written.
  function exportJson() {
    if (!shown.length) { toast(T.inv_export_empty, "info"); return; }
    var rows = shown.map(function (d) {
      var o = {}; EXPORT_FIELDS.forEach(function (k) { if (d[k] !== undefined) o[k] = d[k]; }); return o;
    });
    var payload = { exported_at: new Date().toISOString(), count: rows.length, devices: rows };
    NM.download("netmigrate-inventory.json", JSON.stringify(payload, null, 2), "application/json");
    toast(T.inv_exported + ": " + rows.length);
  }

  $("inv-cancel").addEventListener("click", resetForm);
  $("inv-reset").addEventListener("click", resetFilters);
  $("inv-export").addEventListener("click", exportJson);
  $("inv-clear").addEventListener("click", resetForm);
  $("inv-sample").addEventListener("click", loadSamples);
  $("inv-vendor").addEventListener("change", filterModels);
  ["inv-q", "inv-f-location"].forEach(function (i) { $(i).addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(load, 250); }); });
  $("inv-f-vendor").addEventListener("change", load);
  $("inv-f-status").addEventListener("change", load);
  filterModels();
  load();
})();
