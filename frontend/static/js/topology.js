// Module 7 — topology map (rules) + optional AI explanation + 3-level advisory side by side.
// Upload UX: drag & drop / file picker / samples all stage files in a queue (pills with a vendor preview
// badge and a remove button); nothing is sent until Analyze. The vendor badge is a local preview only:
// the server detects the vendor again and strips credentials before any analysis.
(function () {
  "use strict";
  var NM = window.NM, T = NM.T, el = NM.el, $ = function (id) { return document.getElementById(id); };
  var SVG = "http://www.w3.org/2000/svg";
  var queue = [], result = null, mapSvg = null;
  var ACCEPT = /\.(txt|cfg|zip)$/i;
  var VENDOR = { cisco_ios_xe: "Cisco IOS-XE", huawei_vrp: "Huawei VRP" };
  var ROLE_CHIP = { uplink: "running", access: "success", routed: "review", trunk: "review", unused: "skipped" };
  var BADGE = "inline-flex items-center whitespace-nowrap rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ";
  var VENDOR_BADGE = {
    cisco_ios_xe: "bg-sky-100 text-sky-800 ring-sky-200 dark:bg-sky-900/40 dark:text-sky-200 dark:ring-sky-800",
    huawei_vrp: "bg-rose-100 text-rose-800 ring-rose-200 dark:bg-rose-900/40 dark:text-rose-200 dark:ring-rose-800",
    zip: "bg-amber-100 text-amber-800 ring-amber-200 dark:bg-amber-900/40 dark:text-amber-200 dark:ring-amber-800",
    unknown: "bg-slate-100 text-slate-600 ring-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:ring-slate-700",
    pending: "bg-slate-100 text-slate-500 ring-slate-200 dark:bg-slate-800 dark:text-slate-400 dark:ring-slate-700",
  };
  var ROLE_BADGE = {
    edge_router: "bg-indigo-100 text-indigo-800 ring-indigo-200 dark:bg-indigo-900/40 dark:text-indigo-200 dark:ring-indigo-800",
    router: "bg-violet-100 text-violet-800 ring-violet-200 dark:bg-violet-900/40 dark:text-violet-200 dark:ring-violet-800",
    l3_switch: "bg-teal-100 text-teal-800 ring-teal-200 dark:bg-teal-900/40 dark:text-teal-200 dark:ring-teal-800",
    access_switch: "bg-emerald-100 text-emerald-800 ring-emerald-200 dark:bg-emerald-900/40 dark:text-emerald-200 dark:ring-emerald-800",
    unknown: "bg-slate-100 text-slate-600 ring-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:ring-slate-700",
  };
  var LINK_BADGE = {
    l3: "bg-teal-100 text-teal-800 ring-teal-200 dark:bg-teal-900/40 dark:text-teal-200 dark:ring-teal-800",
    bgp: "bg-indigo-100 text-indigo-800 ring-indigo-200 dark:bg-indigo-900/40 dark:text-indigo-200 dark:ring-indigo-800",
    description: "bg-slate-100 text-slate-700 ring-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:ring-slate-700",
  };
  var LINK_LABEL = { l3: "topo_link_l3", bgp: "topo_link_bgp", description: "topo_link_desc" };
  var VLAN_BADGE = {
    multi: "bg-teal-100 text-teal-800 ring-teal-200 dark:bg-teal-900/40 dark:text-teal-200 dark:ring-teal-800",
    single: "bg-slate-100 text-slate-600 ring-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:ring-slate-700",
  };
  // Light colours as SVG presentation attributes: the page's Tailwind classes override them (dark mode),
  // and a downloaded .svg (no Tailwind) still renders with them.
  var INK = { l3: "#0d9488", bgp: "#6366f1", description: "#64748b", cisco: "#0284c7", huawei: "#f43f5e",
              label: "#475569", name: "#1e293b", role: "#64748b", node: "#ffffff", bg: "#ffffff" };

  function fmt(s, vars) { return String(s).replace(/\{(\w+)\}/g, function (m, k) { return vars[k] !== undefined ? vars[k] : m; }); }
  function badge(cls, text, attr, value) { var b = el("span", BADGE + cls, text); if (attr) b.setAttribute(attr, value); return b; }
  function roleName(r) { return T["role_" + r] || r; }

  function svg(tag, attrs, text) {
    var n = document.createElementNS(SVG, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    if (text !== undefined) n.textContent = text;
    return n;
  }

  // ---- queue -------------------------------------------------------------------------------------
  // Local preview only (never sent anywhere): which vendor does this file look like?
  function guessVendor(text) {
    var h = (text.match(/^\s*(sysname |undo |vlan batch |port link-type |user-interface |info-center |interface Vlanif|interface Eth-Trunk|return\s*$)/gim) || []).length;
    var c = (text.match(/^\s*(hostname |switchport |line (vty|con) |ip routing|interface Vlan\d|interface Port-channel|end\s*$|!)/gim) || []).length;
    if (!h && !c) return "unknown";
    return h > c ? "huawei_vrp" : "cisco_ios_xe";
  }

  function detect(item) {
    if (/\.zip$/i.test(item.file.name)) { item.vendor = "zip"; return Promise.resolve(); }
    var read = item.file.text ? item.file.text() : Promise.resolve("");
    return read.then(function (t) { item.vendor = guessVendor(String(t).slice(0, 65536)); })
      .catch(function () { item.vendor = "unknown"; });
  }

  function vendorLabel(v) {
    if (VENDOR[v]) return VENDOR[v];
    return v === "zip" ? T.topo_vendor_zip : v === "pending" ? T.topo_vendor_pending : T.topo_vendor_unknown_short;
  }

  function addFiles(list) {
    var ignored = 0, added = [];
    Array.prototype.slice.call(list || []).forEach(function (f) {
      if (!ACCEPT.test(f.name)) { ignored++; return; }
      var item = { file: f, vendor: "pending" };
      var at = queue.findIndex(function (q) { return q.file.name === f.name; });
      if (at >= 0) queue[at] = item; else queue.push(item);   // same name -> replaced, never duplicated
      added.push(item);
    });
    $("topo-error").textContent = ignored ? fmt(T.topo_ignored, { n: ignored }) : "";
    renderQueue();
    return Promise.all(added.map(detect)).then(renderQueue);
  }

  function removeFile(name) {
    queue = queue.filter(function (q) { return q.file.name !== name; });
    renderQueue();
  }

  function renderQueue() {
    var ul = $("topo-queue"); ul.replaceChildren();
    queue.forEach(function (q) {
      var li = el("li", "inline-flex max-w-full items-center gap-2 rounded-full border border-slate-200 bg-slate-50 py-1 pl-1.5 pr-1 text-xs dark:border-slate-700 dark:bg-slate-800/60");
      li.setAttribute("data-topo-file", q.file.name);
      li.appendChild(badge(VENDOR_BADGE[q.vendor] || VENDOR_BADGE.unknown, vendorLabel(q.vendor), "data-vendor-badge", q.vendor));
      li.appendChild(el("span", "truncate font-mono text-slate-700 dark:text-slate-200", q.file.name));
      var rm = el("button", "grid h-5 w-5 place-items-center rounded-full text-slate-400 hover:bg-slate-200 hover:text-rose-600 dark:hover:bg-slate-700 dark:hover:text-rose-400", "×");
      rm.type = "button";
      rm.setAttribute("data-topo-remove", q.file.name);
      rm.setAttribute("aria-label", T.topo_remove + " " + q.file.name);
      rm.title = T.topo_remove;
      rm.addEventListener("click", function () { removeFile(q.file.name); });
      li.appendChild(rm);
      ul.appendChild(li);
    });
    $("topo-queue-wrap").classList.toggle("hidden", !queue.length);
    $("topo-file-list").textContent = queue.length ? fmt(T.topo_queue_count, { n: queue.length }) : "";
    $("topo-analyze").disabled = !queue.length;
    $("topo-clear").disabled = !queue.length;
  }

  $("topo-files").addEventListener("change", function (e) { addFiles(e.target.files); e.target.value = ""; });
  var dz = $("topo-dropzone");
  ["dragenter", "dragover"].forEach(function (ev) { dz.addEventListener(ev, function (e) { e.preventDefault(); dz.classList.add("border-teal-500"); }); });
  ["dragleave", "drop"].forEach(function (ev) { dz.addEventListener(ev, function (e) { e.preventDefault(); dz.classList.remove("border-teal-500"); }); });
  dz.addEventListener("drop", function (e) { if (e.dataTransfer) addFiles(e.dataTransfer.files); });
  $("topo-clear").addEventListener("click", function () { queue = []; $("topo-error").textContent = ""; renderQueue(); });
  $("topo-samples").addEventListener("click", function () {
    Promise.all(["cisco", "huawei"].map(function (v) {
      return fetch("/static/samples/" + v + "_sample.txt", { cache: "no-store" }).then(function (r) { return r.blob(); })
        .then(function (b) { return new File([b], v + "_sample.txt", { type: "text/plain" }); });
    })).then(addFiles).catch(function (e) { $("topo-error").textContent = e.message; });
  });

  // ---- map ---------------------------------------------------------------------------------------
  function drawMap(res) {
    var box = $("topo-map"); box.replaceChildren();
    var W = 640, H = 480, cx = W / 2, cy = H / 2, R = Math.min(W, H) / 2 - 80, n = res.devices.length;
    var s = svg("svg", { viewBox: "0 0 " + W + " " + H, width: W, height: H, class: "h-full w-full",
                         "font-family": "ui-sans-serif, system-ui, sans-serif", role: "img", "aria-label": T.topo_map });
    s.appendChild(svg("rect", { x: 0, y: 0, width: W, height: H, fill: INK.bg, class: "fill-transparent" }));
    var pos = res.devices.map(function (d, i) {
      var a = n === 1 ? 0 : (2 * Math.PI * i) / n - Math.PI / 2;
      return n === 1 ? { x: cx, y: cy } : { x: cx + R * Math.cos(a), y: cy + R * Math.sin(a) };
    });
    var pairCount = {};
    res.links.forEach(function (l) {
      var key = Math.min(l.a, l.b) + "-" + Math.max(l.a, l.b);
      var k = pairCount[key] = (pairCount[key] || 0) + 1;
      var p1 = pos[l.a], p2 = pos[l.b], off = (k - 1) * 14;
      var mx = (p1.x + p2.x) / 2 + off, my = (p1.y + p2.y) / 2 + off;
      var cls = l.kind === "l3" ? "stroke-teal-600 dark:stroke-teal-400" : l.kind === "bgp" ? "stroke-indigo-500" : "stroke-slate-500";
      var dash = l.kind === "bgp" ? "6 4" : l.kind === "description" ? "2 4" : "";
      var g = svg("g", { "data-link-kind": l.kind });
      g.appendChild(svg("path", { d: "M" + p1.x + "," + p1.y + " Q" + mx + "," + my + " " + p2.x + "," + p2.y, fill: "none",
        stroke: INK[l.kind] || INK.description, "stroke-width": 2, "stroke-dasharray": dash, class: cls }));
      var label = (l.subnet || "") + (l.protocols.length ? " · " + l.protocols.join("/") : "");
      if (label) {
        g.appendChild(svg("text", { x: mx, y: my - 6, "text-anchor": "middle", fill: INK.label, "font-size": 11,
          class: "fill-slate-600 text-[11px] dark:fill-slate-300" }, label));
      }
      g.appendChild(svg("title", {}, res.devices[l.a].name + " " + (l.a_port || "") + " ⇄ " + res.devices[l.b].name + " " + (l.b_port || "") + (label ? " — " + label : "")));
      s.appendChild(g);
    });
    res.devices.forEach(function (d, i) {
      var p = pos[i], g = svg("g", { "data-device": d.name }), cisco = d.vendor === "cisco_ios_xe";
      g.appendChild(svg("rect", { x: p.x - 62, y: p.y - 24, width: 124, height: 48, rx: 10, "stroke-width": 2,
        fill: INK.node, stroke: cisco ? INK.cisco : INK.huawei,
        class: (cisco ? "stroke-sky-600" : "stroke-rose-500") + " fill-white dark:fill-slate-900" }));
      g.appendChild(svg("text", { x: p.x, y: p.y - 4, "text-anchor": "middle", fill: INK.name, "font-size": 13, "font-weight": 600,
        class: "fill-slate-800 text-[13px] font-semibold dark:fill-slate-100" }, d.name));
      g.appendChild(svg("text", { x: p.x, y: p.y + 13, "text-anchor": "middle", fill: INK.role, "font-size": 10,
        class: "fill-slate-500 text-[10px] dark:fill-slate-400" }, roleName(d.role)));
      g.appendChild(svg("title", {}, d.name + " — " + VENDOR[d.vendor] + " — " + roleName(d.role)));
      s.appendChild(g);
    });
    box.appendChild(s);
    mapSvg = s;
  }

  // ---- cards & tables ----------------------------------------------------------------------------
  function deviceCard(d) {
    var c = el("div", "nm-card min-w-0");
    c.setAttribute("data-topo-device", d.name);
    var top = el("div", "flex items-start gap-2");
    var title = el("div", "min-w-0");
    title.appendChild(el("div", "truncate font-semibold", d.name));
    title.appendChild(el("div", "truncate text-xs text-slate-500 dark:text-slate-400", d.file));
    top.appendChild(title);
    top.appendChild(badge((ROLE_BADGE[d.role] || ROLE_BADGE.unknown) + " ml-auto", roleName(d.role), "data-role-badge", d.role));
    c.appendChild(top);
    var tags = el("div", "mt-2 flex flex-wrap items-center gap-1");
    tags.appendChild(badge(VENDOR_BADGE[d.vendor] || VENDOR_BADGE.unknown, VENDOR[d.vendor] || d.vendor, "data-vendor-badge", d.vendor));
    d.protocols.forEach(function (p) { tags.appendChild(el("span", "nm-chip bg-indigo-50 text-indigo-700 ring-indigo-600/20 dark:bg-indigo-500/15 dark:text-indigo-300", p)); });
    if (d.vlans.length) tags.appendChild(el("span", "nm-chip bg-slate-100 text-slate-600 ring-slate-500/20 dark:bg-slate-800 dark:text-slate-300", "VLAN " + d.vlans.join(", ")));
    c.appendChild(tags);
    c.appendChild(el("p", "mt-1 text-[11px] text-slate-400 dark:text-slate-500", T.topo_role_rule));
    var ul = el("ul", "mt-3 space-y-1 text-xs");
    d.ports.forEach(function (p) {
      var li = el("li", "flex items-center gap-2");
      li.appendChild(el("span", "font-mono", p.name));
      li.appendChild(NM.chip(ROLE_CHIP[p.role], T["port_" + p.role] || p.role));
      var extra = p.ip || (p.access_vlan ? "VLAN " + p.access_vlan : "") || (p.trunk_vlans ? "VLAN " + p.trunk_vlans.join(",") : "");
      if (extra) li.appendChild(el("span", "ml-auto truncate font-mono text-slate-400 dark:text-slate-500", extra));
      ul.appendChild(li);
    });
    c.appendChild(ul);
    return c;
  }

  function emptyRow(body, cols) {
    var tr = el("tr"), td = el("td", "nm-td text-xs text-slate-400 dark:text-slate-500", T.none);
    td.colSpan = cols; tr.appendChild(td); body.appendChild(tr);
  }

  function renderLinks(res) {
    var body = $("topo-links"); body.replaceChildren();
    $("topo-links-count").textContent = String(res.links.length);
    if (!res.links.length) emptyRow(body, 4);
    res.links.forEach(function (l) {
      var tr = el("tr");
      tr.setAttribute("data-link-row", l.kind);
      var end = function (i, port) { return res.devices[i].name + (port ? " " + port : ""); };
      tr.appendChild(el("td", "nm-td font-mono text-xs", end(l.a, l.a_port) + " ⇄ " + end(l.b, l.b_port)));
      var k = el("td", "nm-td"); k.appendChild(badge(LINK_BADGE[l.kind] || LINK_BADGE.description, T[LINK_LABEL[l.kind]] || l.kind, "data-link-kind", l.kind)); tr.appendChild(k);
      tr.appendChild(el("td", "nm-td font-mono text-xs", l.subnet || "—"));
      var pr = el("td", "nm-td"), wrap = el("div", "flex flex-wrap gap-1");
      if (!l.protocols.length) wrap.appendChild(el("span", "text-xs text-slate-400 dark:text-slate-500", "—"));
      l.protocols.forEach(function (p) { wrap.appendChild(el("span", "nm-chip bg-indigo-50 text-indigo-700 ring-indigo-600/20 dark:bg-indigo-500/15 dark:text-indigo-300", p)); });
      pr.appendChild(wrap); tr.appendChild(pr);
      body.appendChild(tr);
    });
  }

  function findings(res) { return res.unresolved.length + res.errors.length + (res.skipped || []).length; }

  function renderSummary(res) {
    $("topo-sum-devices").textContent = String(res.devices.length);
    $("topo-sum-links").textContent = String(res.links.length);
    $("topo-sum-vlans").textContent = String(res.vlans.length);
    $("topo-sum-findings").textContent = String(findings(res));
  }

  // Full advisory text per vendor (Copy / Download always use it); the quick filter only narrows what is shown.
  var advFull = { cisco_ios_xe: "", huawei_vrp: "" };
  function renderAdvisory() {
    if (!result) return;
    var d = result.devices[parseInt($("adv-device").value || "0", 10)], level = parseInt($("adv-level").value, 10);
    if (!d) return;
    ["cisco_ios_xe", "huawei_vrp"].forEach(function (v) {
      var lines = [];
      for (var lv = 1; lv <= level; lv++) lines = lines.concat(d.advisory[String(lv)][v]);
      advFull[v] = lines.join("\n");
    });
    applyAdvFilter();
  }
  // Quick filter across both vendor configs: every term must appear in the line (case-insensitive).
  function applyAdvFilter() {
    var box = $("adv-filter");
    var terms = String((box && box.value) || "").trim().toLowerCase().split(/\s+/).filter(Boolean);
    ["cisco_ios_xe", "huawei_vrp"].forEach(function (v) {
      var lines = advFull[v] ? advFull[v].split("\n") : [];
      var count = $("adv-count-" + v);
      if (!terms.length) {
        $("adv-" + v).textContent = advFull[v];
        if (count) count.textContent = "";
        return;
      }
      var hits = lines.filter(function (line) {
        var low = line.toLowerCase();
        return terms.every(function (t) { return low.indexOf(t) !== -1; });
      });
      $("adv-" + v).textContent = hits.length ? hits.join("\n") : (T.adv_filter_none || "");
      if (count) count.textContent = fmt(T.adv_filter_count || "{shown} / {total}", { shown: hits.length, total: lines.length });
    });
  }

  function render(res) {
    result = res;
    $("topo-empty").classList.add("hidden");
    $("topo-result").classList.remove("hidden");
    renderSummary(res);
    drawMap(res);
    var devs = $("topo-devices"); devs.replaceChildren();
    res.devices.forEach(function (d) { devs.appendChild(deviceCard(d)); });
    renderLinks(res);
    var sn = $("topo-subnets"); sn.replaceChildren();
    if (!res.subnets.length) emptyRow(sn, 2);
    res.subnets.forEach(function (s) {
      var tr = el("tr");
      var a = el("td", "nm-td font-mono text-xs"); a.textContent = s.network;
      if (s.shared) a.appendChild(el("span", "nm-chip ml-2 bg-teal-50 text-teal-700 ring-teal-600/20 dark:bg-teal-500/15 dark:text-teal-300", T.topo_shared));
      tr.appendChild(a);
      tr.appendChild(el("td", "nm-td text-xs", s.members.map(function (m) { return res.devices[m.device].name + " " + m.port + " (" + m.ip + ")"; }).join(" · ")));
      sn.appendChild(tr);
    });
    var vl = $("topo-vlans"); vl.replaceChildren();
    if (!res.vlans.length) emptyRow(vl, 2);
    res.vlans.forEach(function (v) {
      var tr = el("tr"), reach = v.devices.length > 1 ? "multi" : "single";
      var id = el("td", "nm-td font-mono text-xs", v.id + (v.name ? " (" + v.name + ")" : ""));
      tr.appendChild(id);
      var dv = el("td", "nm-td text-xs"), wrap = el("div", "flex flex-wrap items-center gap-2");
      wrap.appendChild(el("span", null, v.devices.map(function (i) { return res.devices[i].name; }).join(", ")));
      wrap.appendChild(badge(VLAN_BADGE[reach], reach === "multi" ? T.topo_vlan_multi : T.topo_vlan_single, "data-vlan-reach", reach));
      dv.appendChild(wrap); tr.appendChild(dv);
      vl.appendChild(tr);
    });
    var un = $("topo-unresolved"); un.replaceChildren();
    if (!res.unresolved.length) un.appendChild(el("li", "text-slate-400 dark:text-slate-500", T.none));
    res.unresolved.forEach(function (u) { un.appendChild(el("li", "font-mono", u.device + " " + u.port + (u.vlans.length ? " — VLAN " + u.vlans.join(",") : ""))); });
    var sel = $("adv-device"); sel.replaceChildren();
    res.devices.forEach(function (d, i) { var o = el("option", null, d.name); o.value = i; sel.appendChild(o); });
    $("topo-ai-out").classList.add("hidden");
    $("topo-ai-copy").disabled = true;
    renderAdvisory();
    var errs = res.errors.map(function (e) { return e.name + ": " + T.topo_vendor_unknown; })
      .concat((res.skipped || []).map(function (s) { return s.filename + ": " + s.reason; }));
    $("topo-error").textContent = errs.join(" · ");
  }

  // ---- export (the analyze result is IR-derived and credential-free: secrets are stripped server-side) --
  function stamp() { return new Date().toISOString().replace(/[:T]/g, "-").slice(0, 19); }

  function exportPayload(res) {
    return {
      tool: "NetMigrate", module: "topology", generated_at: new Date().toISOString(),
      counts: { devices: res.devices.length, links: res.links.length, vlans: res.vlans.length, findings: findings(res) },
      devices: res.devices, links: res.links, subnets: res.subnets, vlans: res.vlans,
      unresolved: res.unresolved, errors: res.errors, skipped: res.skipped || [],
    };
  }

  $("topo-export-json").addEventListener("click", function () {
    if (!result) return;
    NM.download("netmigrate-topology-" + stamp() + ".json", JSON.stringify(exportPayload(result), null, 2), "application/json");
  });
  $("topo-export-svg").addEventListener("click", function () {
    if (!mapSvg) return;
    var text = '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(mapSvg);
    NM.download("netmigrate-topology-" + stamp() + ".svg", text, "image/svg+xml");
  });

  // ---- analyze / AI / advisory -------------------------------------------------------------------
  $("topo-analyze").addEventListener("click", function () {
    if (!queue.length) return;
    $("topo-error").textContent = "";
    var fd = new FormData();
    queue.forEach(function (q) { fd.append("files", q.file, q.file.name); });
    $("topo-analyze").disabled = true;
    NM.api("/api/topology/analyze", { method: "POST", body: fd }).then(render)
      .catch(function (e) { $("topo-error").textContent = e.message; })
      .finally(function () { $("topo-analyze").disabled = !queue.length; });
  });

  $("topo-ai").addEventListener("click", function () {
    if (!result) return;
    $("topo-ai").disabled = true;
    NM.api("/api/topology/describe", { method: "POST", json: { summary: result.summary, lang: window.NM_LANG || "en" } })
      .then(function (r) {
        $("topo-ai-out").classList.remove("hidden");
        $("topo-ai-text").textContent = r.text || (r.available ? T.topo_ai_failed : T.topo_ai_off);
        $("topo-ai-copy").disabled = !r.text;
      })
      .catch(function (e) { $("topo-error").textContent = e.message; })
      .finally(function () { $("topo-ai").disabled = false; });
  });

  // Copy the AI explanation (labelled "AI, review before use" on the page; the text was sanitized server-side).
  $("topo-ai-copy").addEventListener("click", function () {
    var text = $("topo-ai-out").classList.contains("hidden") ? "" : $("topo-ai-text").textContent;
    if (!text) { if (window.showToast) window.showToast(T.topo_ai_copy_empty, "info"); return; }
    NM.copy(text);
  });

  var advFilter = $("adv-filter");
  if (advFilter) advFilter.addEventListener("input", applyAdvFilter);
  $("adv-device").addEventListener("change", renderAdvisory);
  $("adv-level").addEventListener("change", renderAdvisory);
  document.querySelectorAll("[data-adv-copy]").forEach(function (b) {
    b.addEventListener("click", function () {
      var v = b.getAttribute("data-adv-copy");
      NM.copy(advFull[v] || $("adv-" + v).textContent, b);
    });
  });
  document.querySelectorAll("[data-adv-download]").forEach(function (b) {
    b.addEventListener("click", function () {
      var v = b.getAttribute("data-adv-download"), d = result && result.devices[parseInt($("adv-device").value || "0", 10)];
      if (!d) return;
      NM.download("advisory-" + d.name + "-L" + $("adv-level").value + "-" + (v === "cisco_ios_xe" ? "cisco" : "huawei") + ".txt", advFull[v] || $("adv-" + v).textContent);
    });
  });
  renderQueue();
})();
