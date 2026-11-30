// Module 3 — device inventory CRUD with search/filter (register only, no credentials).
// Summary strip, vendor-aware hardware models, Load sample devices, Deploy shortcut.
(function () {
  "use strict";
  var NM = window.NM, T = NM.T, el = NM.el, $ = function (id) { return document.getElementById(id); };
  var VENDOR = { cisco_ios_xe: "Cisco IOS-XE", huawei_vrp: "Huawei VRP" };
  var VENDOR_BADGE = {
    cisco_ios_xe: "bg-sky-100 text-sky-800 ring-sky-600/20 dark:bg-sky-500/15 dark:text-sky-300",
    huawei_vrp: "bg-rose-100 text-rose-800 ring-rose-600/20 dark:bg-rose-500/15 dark:text-rose-300",
  };
  var DEV_STATUS = { active: "success", inactive: "skipped", maintenance: "review" };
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

  function renderRows(items) {
    var body = $("inv-rows"); body.replaceChildren();
    if (!items.length) {
      var tr = el("tr"), td = el("td", "p-8 text-center text-slate-400", T.inv_empty); td.colSpan = 7; tr.appendChild(td); body.appendChild(tr);
    }
    items.forEach(function (d) {
      var tr = el("tr", "hover:bg-slate-50 dark:hover:bg-slate-800/40");
      tr.setAttribute("data-device-id", d.id);
      tr.appendChild(el("td", "nm-td whitespace-nowrap px-2.5 font-medium", d.name));
      tr.appendChild(el("td", "nm-td whitespace-nowrap px-2.5 font-mono text-xs", d.ip + ":" + d.ssh_port));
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
      var e = el("button", "nm-btn ml-1 whitespace-nowrap px-2 py-1 text-xs", T.edit); e.type = "button"; e.addEventListener("click", function () { edit(d); });
      var del = el("button", "nm-btn-danger ml-1 whitespace-nowrap px-2 py-1 text-xs", T.delete); del.type = "button";
      del.addEventListener("click", function () {
        if (!confirm(T.confirm_delete)) return;
        NM.api("/api/devices/" + d.id, { method: "DELETE" }).then(function () {
          if (String($("inv-id").value) === String(d.id)) resetForm();
          load();
        });
      });
      act.appendChild(dep); act.appendChild(e); act.appendChild(del); tr.appendChild(act);
      body.appendChild(tr);
    });
  }

  function load() {
    var p = new URLSearchParams();
    if ($("inv-q").value) p.set("q", $("inv-q").value);
    if ($("inv-f-vendor").value) p.set("vendor", $("inv-f-vendor").value);
    if ($("inv-f-location").value) p.set("location", $("inv-f-location").value);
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
      });
    }).catch(function (e) {
      $("inv-error").textContent = T.inv_sample_failed + (e && e.message ? ": " + e.message : "");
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
      .then(function () { resetForm(); load(); })
      .catch(function (e) { $("inv-error").textContent = e.message; });
  });
  $("inv-cancel").addEventListener("click", resetForm);
  $("inv-clear").addEventListener("click", resetForm);
  $("inv-sample").addEventListener("click", loadSamples);
  $("inv-vendor").addEventListener("change", filterModels);
  var timer;
  ["inv-q", "inv-f-location"].forEach(function (i) { $(i).addEventListener("input", function () { clearTimeout(timer); timer = setTimeout(load, 250); }); });
  $("inv-f-vendor").addEventListener("change", load);
  filterModels();
  load();
})();
