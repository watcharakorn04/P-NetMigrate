// Module 7 — topology map (rules) + optional AI explanation + 3-level advisory side by side.
// Upload UX: drag & drop / file picker / samples all stage files in a queue (pills with a vendor preview
// badge and a remove button); nothing is sent until Analyze. The vendor badge is a local preview only:
// the server detects the vendor again and strips credentials before any analysis.
// Stubs (peers the configs reference but that were not uploaded) are drawn dashed on an outer ring and are
// never part of devices / links; service stubs (NTP / syslog / DHCP) are off the map until toggled on.
// The layer filter (All / L3 / L2) reads the `layers` the server put on devices and links; it narrows the map, the link
// table and the peer table, never the analysis result, the JSON data or the AI summary.
// On the canvas: an icon + name per device, and port, address and direction arrow at each end of a link. Everything else (subnet,
// protocols, evidence, cross-layer) is in the #topo-detail card on hover / focus / click, and in the tables. A click on a node also
// highlights it with its links and neighbours and dims the rest (`focused`), on the map and in the .svg file. The tailored advisory is a preview: nothing here talks to /api/deploy.
(function () {
  "use strict";
  var NM = window.NM, T = NM.T, el = NM.el, $ = function (id) { return document.getElementById(id); };
  var SVG = "http://www.w3.org/2000/svg";
  var queue = [], result = null, mapView = null;   // mapView: what the map shows now (null: nothing to draw)
  var analyzed = [];    // the files behind `result` (the queue may change afterwards)
  var tailored = {};    // device id -> /api/topology/tailor answer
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
  var DIR_BADGE = {
    uplink: "bg-sky-100 text-sky-800 ring-sky-200 dark:bg-sky-900/40 dark:text-sky-200 dark:ring-sky-800",
    downlink: "bg-emerald-100 text-emerald-800 ring-emerald-200 dark:bg-emerald-900/40 dark:text-emerald-200 dark:ring-emerald-800",
    peer: "bg-violet-100 text-violet-800 ring-violet-200 dark:bg-violet-900/40 dark:text-violet-200 dark:ring-violet-800",
    unknown: "bg-slate-100 text-slate-600 ring-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:ring-slate-700",
  };
  var DIR_GLYPH = { uplink: "▲", downlink: "▼", peer: "◆", unknown: "?" };
  var STUB_BADGE = {
    unuploaded: "bg-amber-100 text-amber-800 ring-amber-200 dark:bg-amber-900/40 dark:text-amber-200 dark:ring-amber-800",
    external: "bg-fuchsia-100 text-fuchsia-800 ring-fuchsia-200 dark:bg-fuchsia-900/40 dark:text-fuchsia-200 dark:ring-fuchsia-800",
  };
  var SEV_BADGE = {
    high: "bg-rose-100 text-rose-800 ring-rose-200 dark:bg-rose-900/40 dark:text-rose-200 dark:ring-rose-800",
    medium: "bg-amber-100 text-amber-800 ring-amber-200 dark:bg-amber-900/40 dark:text-amber-200 dark:ring-amber-800",
    low: "bg-slate-100 text-slate-600 ring-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:ring-slate-700",
  };
  var VENDORS = ["cisco_ios_xe", "huawei_vrp"];
  var VLAN_BADGE = {
    multi: "bg-teal-100 text-teal-800 ring-teal-200 dark:bg-teal-900/40 dark:text-teal-200 dark:ring-teal-800",
    single: "bg-slate-100 text-slate-600 ring-slate-200 dark:bg-slate-800 dark:text-slate-300 dark:ring-slate-700",
  };
  // Light colours as SVG presentation attributes: the page's Tailwind classes override them (dark mode),
  // and a downloaded .svg (no Tailwind) still renders with them.
  var INK = { l3: "#0d9488", bgp: "#6366f1", description: "#64748b", cisco: "#0284c7", huawei: "#f43f5e",
              label: "#475569", name: "#1e293b", role: "#64748b", node: "#ffffff", bg: "#ffffff",
              stub: "#f59e0b", service: "#94a3b8", uplink: "#0284c7", downlink: "#059669", peer: "#7c3aed", unknown: "#64748b" };
  var DIR_FILL = { uplink: "fill-sky-600 dark:fill-sky-400", downlink: "fill-emerald-600 dark:fill-emerald-400",
                   peer: "fill-violet-600 dark:fill-violet-400", unknown: "fill-slate-500" };

  function fmt(s, vars) { return String(s).replace(/\{(\w+)\}/g, function (m, k) { return vars[k] !== undefined ? vars[k] : m; }); }
  function badge(cls, text, attr, value) { var b = el("span", BADGE + cls, text); if (attr) b.setAttribute(attr, value); return b; }
  function pick(o, key) { return o[key + "_" + (window.NM_LANG === "th" ? "th" : "en")]; }
  function dirName(d) { return T["dir_" + d] || d; }
  function dirShort(d) { return dirName(d).replace(/\s*\(.*\)$/, ""); }
  function dirBadge(d, tip, attr) {
    var b = badge(DIR_BADGE[d] || DIR_BADGE.unknown, DIR_GLYPH[d] + " " + dirShort(d), attr || "data-direction", d);
    b.title = tip;
    return b;
  }
  // Unbreakable pieces with a break opportunity only between them: a tight cell wraps "node | port", never inside a
  // host name, an interface number or an address.
  function pieces(cls, parts) {
    var s = el("span", cls);
    parts.forEach(function (p, i) {
      if (i) s.appendChild(el("span", null, " "));   // outside the nowrap pieces, otherwise browsers do not break here
      s.appendChild(el("span", "whitespace-nowrap", p));
    });
    return s;
  }
  // "HQ-EDGE-R1 Gi0/0/3 [outbound]": the badge never stands without the interface it describes.
  // rows = [{ node, port, direction, tip, attr }]; the grid keeps the badges of both ends in one column.
  function dirLines(rows) {
    var grid = el("div", "grid grid-cols-[auto_max-content] items-center justify-start justify-items-start gap-x-3 gap-y-2");
    rows.forEach(function (r) {
      grid.appendChild(pieces("whitespace-nowrap font-mono text-[11px] text-slate-500 dark:text-slate-400", [r.node].concat(r.port ? shortPort(r.port) : [])));
      grid.appendChild(dirBadge(r.direction, r.tip, r.attr));
    });
    return grid;
  }
  function shortPort(p) { return /^Eth-Trunk/i.test(p || "") ? p : String(p || "").replace(/^(XGig|TenGig|Gig|Fast|Eth|Ser|Vlanif|Vlan|Port-channel)[A-Za-z\-]*/, function (m) {
    return { G: "G", X: "XG", T: "Te", F: "Fa", E: "Eth", S: "S", V: "Vlan", P: "Po" }[m[0]]; }); }
  function stubById(res, id) { return res.stubs.filter(function (x) { return x.id === id; })[0]; }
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

  // ---- direction of one interface ----------------------------------------------------------------
  // Always the point of view of the device that owns the port: uplink = outbound, downlink = inbound.
  function dirTip(direction, node, port, peer, reason) {
    var own = node + (port ? " " + port : "");
    var tip = own + ": " + DIR_GLYPH[direction] + " " + dirName(direction);
    if (T["dirtip_" + direction]) tip += " — " + fmt(T["dirtip_" + direction], { node: own, peer: peer || T["dirside_" + direction] || "" });
    return tip + (reason ? " — " + T.topo_evidence + ": " + (T["dirwhy_" + reason] || reason) : "");
  }
  // What the analysis found at the other end of a port ("" when only the side is known, e.g. an access port).
  function portPeers(res, d, port) {
    var names = [];
    var add = function (n) { if (names.indexOf(n) < 0) names.push(n); };
    res.links.forEach(function (l) {
      if (l.a === d.id && l.a_port === port) add(res.devices[l.b].name);
      if (l.b === d.id && l.b_port === port) add(res.devices[l.a].name);
    });
    res.stub_links.forEach(function (l) { if (l.device === d.id && l.port === port && l.kind !== "service") add(stubById(res, l.stub).label); });
    return names.join(", ");
  }
  function linkEnds(res, l) {
    var a = res.devices[l.a].name, b = res.devices[l.b].name;
    return [{ node: a, port: l.a_port, direction: l.direction, tip: dirTip(l.direction, a, l.a_port, b, l.direction_reason) },
            { node: b, port: l.b_port, direction: l.b_direction, tip: dirTip(l.b_direction, b, l.b_port, a, l.direction_reason) }];
  }

  // ---- map ---------------------------------------------------------------------------------------
  var showServices = false;   // NTP / syslog / DHCP servers stay off the map until the user asks for them
  var layer = "all", show = { cross: true, stubs: true, unlinked: false };
  var LAYERS = ["all", "l3", "l2"], TOGGLES = ["cross", "stubs", "unlinked"];
  var DIM = 0.35, DIM_TEXT = 0.65;   // cross-layer links and the devices they reach outside the layer

  function inLayer(x) { return layer === "all" || x.layers.indexOf(layer) >= 0; }
  // A link belongs to the layer when its evidence does and at least one end is a device of that layer.
  function layerLinks(res) { return res.links.filter(function (l) { return inLayer(l) && (inLayer(res.devices[l.a]) || inLayer(res.devices[l.b])); }); }
  function isCross(res, l) { return inLayer(res.devices[l.a]) !== inLayer(res.devices[l.b]); }
  function layerStubLinks(res) { return res.stub_links.filter(function (l) { return inLayer(l) && inLayer(res.devices[l.device]); }); }

  // Clockwise order of the devices on the map. The upload order stays when no links cross in it; otherwise devices move, one at a
  // time, to where the fewest links cross (then: where linked devices are closest). Made once per result from all of its links,
  // so a filter never shuffles the devices that stay on the map.
  var ring = { of: null, order: [] };
  function crossings(pairs, pos) {
    var count = 0;
    pairs.forEach(function (p, i) {
      var lo = Math.min(pos[p[0]], pos[p[1]]), hi = Math.max(pos[p[0]], pos[p[1]]);
      var inside = function (d) { return pos[d] > lo && pos[d] < hi; };
      for (var k = i + 1; k < pairs.length; k++) {
        var q = pairs[k];
        if (p.indexOf(q[0]) < 0 && p.indexOf(q[1]) < 0 && inside(q[0]) !== inside(q[1])) count++;
      }
    });
    return count;
  }
  function ringOrder(res) {
    var n = res.devices.length, seen = {}, pairs = [], order = res.devices.map(function (d, i) { return i; });
    var pair = function (a, b) { var key = Math.min(a, b) + "-" + Math.max(a, b); if (a !== b && !seen[key]) { seen[key] = true; pairs.push([a, b]); } };
    res.links.forEach(function (l) { pair(l.a, l.b); });
    res.stubs.forEach(function (st) {   // a peer that two devices share holds them together too
      var users = st.service ? [] : res.stub_links.filter(function (l) { return l.stub === st.id; });
      users.slice(1).forEach(function (l) { pair(users[0].device, l.device); });
    });
    var rate = function (o) {
      var pos = [];
      o.forEach(function (d, i) { pos[d] = i; });
      return [crossings(pairs, pos), pairs.reduce(function (sum, p) { var gap = Math.abs(pos[p[0]] - pos[p[1]]); return sum + Math.min(gap, n - gap); }, 0)];
    };
    var best = rate(order), budget = 1e7 / (pairs.length * pairs.length + n);   // a very large network keeps the best order found so far
    if (!best[0]) return order;
    for (var better = true; better && budget > 0;) {
      better = false;
      // The first device keeps its place (the top of the map).
      for (var from = 1; from < n && budget > 0; from++) {
        for (var to = 1; to < n; to++) {
          if (to === from) continue;
          var next = order.slice(), now;
          next.splice(to, 0, next.splice(from, 1)[0]);
          now = rate(next); budget--;
          if (now[0] < best[0] || (now[0] === best[0] && now[1] < best[1])) { order = next; best = now; better = true; }
        }
      }
    }
    return order;
  }

  // The part of the result that is on the map: same shape as the result, device numbers are positions in `devices`.
  function mapOf(res) {
    var links = layerLinks(res), cross = links.filter(function (l) { return isCross(res, l); });
    var stubLinks = layerStubLinks(res), reached = {};
    stubLinks.forEach(function (l) { reached[l.stub] = true; });
    var stubs = res.stubs.filter(function (st) { return reached[st.id]; });
    var peers = stubs.filter(function (st) { return !st.service; }).length;
    var shownStubs = stubs.filter(function (st) { return st.service ? showServices : show.stubs; });
    if (!show.cross) links = links.filter(function (l) { return cross.indexOf(l) < 0; });
    stubLinks = stubLinks.filter(function (l) { return shownStubs.some(function (st) { return st.id === l.stub; }); });
    var used = {};
    links.forEach(function (l) { used[l.a] = used[l.b] = true; });
    stubLinks.forEach(function (l) { used[l.device] = true; });
    var unlinked = layer === "all" ? [] : res.devices.filter(function (d) { return inLayer(d) && !used[d.id]; });
    var devices = res.devices.filter(function (d) { return used[d.id] || layer === "all" || (show.unlinked && unlinked.indexOf(d) >= 0); });
    var at = {};
    devices.forEach(function (d, i) { at[d.id] = i; });
    if (ring.of !== res) ring = { of: res, order: ringOrder(res) };
    return {
      devices: devices, stubs: shownStubs, unlinked: unlinked, peers: peers, cross: cross.length,
      services: stubs.length - peers,
      order: ring.order.map(function (d) { return at[res.devices[d].id]; }).filter(function (i) { return i !== undefined; }),
      // The card keeps its width while filters change: stubs need an outer ring and the full row (16:9).
      wide: res.stubs.some(function (st) { return showServices || !st.service; }),
      outside: devices.map(function (d) { return !inLayer(d); }),
      links: links.map(function (l) { return Object.assign({}, l, { a: at[l.a], b: at[l.b], cross: cross.indexOf(l) >= 0 }); }),
      stub_links: stubLinks.map(function (l) { return Object.assign({}, l, { device: at[l.device] }); }),
    };
  }
  // One line that says what the map leaves out ("" when it shows everything). Also the caption of the SVG file.
  function viewStatus(res, view) {
    return [filterStatus(res, view), focusStatus()].filter(Boolean).join(" · ");
  }
  function focusStatus() {
    if (!focused) return "";
    var near = connected(drawn, focused);
    return fmt(T.topo_view_focus, { name: near.name, l: near.links, n: near.nodes });
  }
  function filterStatus(res, view) {
    if (layer === "all" && (show.stubs || !view.peers)) return "";
    var parts = [fmt(T.topo_view_counts, { d: view.devices.length, dt: res.devices.length, l: view.links.length, lt: res.links.length })];
    if (view.cross) parts.push(fmt(show.cross ? T.topo_view_cross : T.topo_view_cross_hidden, { n: view.cross }));
    if (!show.stubs && view.peers) parts.push(fmt(T.topo_view_stubs_hidden, { n: view.peers }));
    if (!show.unlinked && view.unlinked.length) parts.push(fmt(T.topo_view_unlinked, { names: view.unlinked.map(function (d) { return d.name; }).join(", ") }));
    return T["topo_layer_" + layer] + " — " + parts.join(" · ");
  }

  function textWidth(s, size) { return String(s).replace(/[\u0E31\u0E34-\u0E3A\u0E47-\u0E4E]/g, "").length * size * 0.6; }

  // Names are never cut: they wrap after - _ . or a space, and only a longer single word is split.
  function wrapName(name, max) {
    var lines = [""];
    (String(name).match(/[^\-_.\s]*[\-_.\s]|[^\-_.\s]+$/g) || [String(name)]).forEach(function (part) {
      for (; part.length > max; part = part.slice(max)) lines.push(part.slice(0, max));
      var last = lines[lines.length - 1];
      if ((last + part).trim().length > max) lines.push(part); else lines[lines.length - 1] = last + part;
    });
    return lines.map(function (x) { return x.trim(); }).filter(Boolean);
  }

  // ---- node icons: drawn around (0,0) on a filled body; the body colour is the vendor ----
  var ICON_H = 46, ICON_GAP = 5;
  function arrow(x1, y1, x2, y2) {   // line with an open head at (x2, y2)
    var a = Math.atan2(y2 - y1, x2 - x1), tip = function (t) { return (x2 - 5 * Math.cos(a + t)).toFixed(1) + "," + (y2 - 5 * Math.sin(a + t)).toFixed(1); };
    return "M" + x1 + "," + y1 + " L" + x2 + "," + y2 + " M" + tip(0.7) + " L" + x2 + "," + y2 + " L" + tip(-0.7);
  }
  var ROUTE = [arrow(-17, 0, -5, 0), arrow(17, 0, 5, 0), arrow(0, -5, 0, -17), arrow(0, 5, 0, 17)].join(" ");
  var QUESTION = "M-5,-5 a5,5 0 1 1 7.5,4.3 q-2.5,1.5 -2.5,4.2 M0,9 v0.1";
  var ICONS = {
    router: { w: 46, h: 46, rx: 23, glyph: ROUTE },
    l3_switch: { w: 60, h: 46, rx: 7, glyph: ROUTE },   // the box of a switch with the arrows of a router
    switch: { w: 60, h: 34, rx: 6, glyph: arrow(-19, -6, 19, -6) + " " + arrow(19, 6, -19, 6) },
    unknown: { w: 50, h: 40, rx: 6, glyph: QUESTION },
    peer: { w: 46, h: 36, rx: 8, glyph: QUESTION, open: true },
    cloud: { w: 62, h: 42, rx: 20, open: true, body: "M-17,16 a11,11 0 0 1 -2,-21.5 a16,16 0 0 1 30,-5 a13.5,13.5 0 0 1 6,26.5 Z", glyph: "" },
    server: { w: 38, h: 38, rx: 5, open: true, glyph: "M-19,0 H19 M-12,-9.5 h0.1 M-12,9.5 h0.1" },
  };
  var ROLE_ICON = { edge_router: "router", router: "router", l3_switch: "l3_switch", access_switch: "switch" };
  function stubIcon(st) { return st.service ? "server" : st.status === "external" ? "cloud" : "peer"; }

  // A node is an icon with its text (rows: [text, font size, ink, class]) below it. Lines aim at the icon.
  function nodeBox(icon, rows) {
    var th = rows.reduce(function (sum, r) { return sum + r[1] + 4; }, 0), tw = rows.reduce(function (m, r) { return Math.max(m, textWidth(r[0], r[1]) + 8); }, 0);
    return { icon: icon, rows: rows, tw: tw, th: th, hw: Math.max(tw, ICONS[icon].w) / 2, hh: (ICON_H + ICON_GAP + th) / 2 };
  }
  function putNode(b, x, y) {
    var shape = ICONS[b.icon];
    b.x = x; b.y = y;
    b.parts = [{ x: x, y: y - b.hh + ICON_H / 2, hw: shape.w / 2, hh: shape.h / 2 }, { x: x, y: y + b.hh - b.th / 2, hw: b.tw / 2, hh: b.th / 2 }];
  }
  var NAME_CLS = "fill-slate-800 font-semibold dark:fill-slate-100", SUB_CLS = "fill-slate-500 dark:fill-slate-400";
  // Second line: the platform. A configuration does not say which hardware model it runs on, so none is shown.
  function deviceBox(d) {
    return nodeBox(ROLE_ICON[d.role] || "unknown", wrapName(d.name, 20).map(function (t) { return [t, 14, INK.name, NAME_CLS]; })
      .concat([[VENDOR[d.vendor], 11, INK.role, SUB_CLS]]));
  }
  function stubBox(st) {
    var rows = wrapName(st.label, 22).map(function (t) { return [t, st.service ? 12 : 13, INK.name, NAME_CLS]; });
    if (st.ips[0] && st.ips[0] !== st.label) rows.push([st.ips[0], 11, INK.label, SUB_CLS]);
    if (st.service) rows.push([stubCats(st), 10, INK.role, SUB_CLS]);
    return nodeBox(stubIcon(st), rows);
  }

  // Every device gets a sector as wide as its own stubs need, so they fan out behind it, away from the links in
  // the middle. A stub used by several devices sits between two of them.
  function sectors(res, stubs) {
    var n = res.devices.length, order = res.order, after = function (u) { return order[(order.indexOf(u) + 1) % n]; }, own = res.devices.map(function () { return []; }), gap = res.devices.map(function () { return []; });
    stubs.forEach(function (st) {
      var users = [];
      res.stub_links.forEach(function (l) { if (l.stub === st.id && users.indexOf(l.device) < 0) users.push(l.device); });
      if (users.length < 2) { own[users[0] || 0].push(st); return; }
      var between = users.filter(function (u) { return users.indexOf(after(u)) >= 0; });
      (between.length ? between : users).map(function (u) { return gap[u]; })
        .sort(function (a, b) { return a.length - b.length; })[0].push(st);
    });
    var total = own.reduce(function (sum, o, i) { return sum + Math.max(1.5, o.length) + gap[i].length; }, 0), step = 2 * Math.PI / total;
    var at = 0, device = [], stub = {};
    order.forEach(function (i) {
      var o = own[i], width = Math.max(1.5, o.length);
      o.forEach(function (st, k) { stub[st.id] = (at + width * (k + 0.5) / o.length) * step; });
      device[i] = (at + width / 2) * step;
      at += width;
      gap[i].forEach(function (st) { stub[st.id] = (at + 0.5) * step; at += 1; });
    });
    // Two devices read best side by side; otherwise the first one is at the top.
    var turn = (n === 2 ? Math.PI : -Math.PI / 2) - device[0];
    Object.keys(stub).forEach(function (k) { stub[k] += turn; });
    return { device: device.map(function (a) { return a + turn; }), stub: stub };
  }

  function touching(a, b, pad) { return Math.abs(a.x - b.x) < a.hw + b.hw + pad && Math.abs(a.y - b.y) < a.hh + b.hh + pad; }

  // The canvas grows until no two boxes touch.
  function layout(res, stubs, scale) {
    var wide = res.wide, ring = stubs.length > 0, n = res.devices.length, ang = sectors(res, stubs);
    var dev = res.devices.map(deviceBox), st = stubs.map(stubBox), all = dev.concat(st);
    var maxW = Math.max.apply(null, all.map(function (b) { return b.hw; })), maxH = Math.max.apply(null, all.map(function (b) { return b.hh; }));
    for (var W = (ring ? 1200 : wide ? 960 : 640) * scale, round = 0; ; W *= 1.1, round++) {
      var H = wide ? W * 9 / 16 : W * 3 / 4, cx = W / 2, cy = H / 2, rx = W / 2 - maxW - 12, ry = H / 2 - maxH - 12;
      // The inner ring widens with the number of devices, so the links between neighbours keep room for their labels.
      var more = Math.min(3, Math.max(0, n - 3)), ix = ring ? W * (0.23 + 0.028 * more) : rx, iy = ring ? H * (0.22 + 0.027 * more) : ry;
      var put = function (b, a, x, y) { putNode(b, cx + x * Math.cos(a), cy + y * Math.sin(a)); };
      dev.forEach(function (b, i) { put(b, ang.device[i], n === 1 ? 0 : ix, n === 1 ? 0 : iy); });
      st.forEach(function (b, i) { put(b, ang.stub[stubs[i].id], rx, ry); });
      var clash = all.some(function (a, i) { return all.slice(i + 1).some(function (b) { return touching(a, b, 12); }); });
      if (!clash || round > 24) break;
    }
    var byStub = {};
    stubs.forEach(function (s, i) { byStub[s.id] = st[i]; });
    return { W: Math.round(W), H: Math.round(H), dev: dev, stub: byStub, nodes: all };
  }

  // Point on an edge (quadratic curve with control point `c`), t = 0..1.
  function along(e, t) {
    var k = 1 - t;
    return { x: k * k * e.p1.x + 2 * k * t * e.c.x + t * t * e.p2.x, y: k * k * e.p1.y + 2 * k * t * e.c.y + t * t * e.p2.y };
  }
  function edge(n1, n2, bend) {   // between the icons of two nodes
    var p1 = n1.parts[0], p2 = n2.parts[0], dx = p2.x - p1.x, dy = p2.y - p1.y, len = Math.sqrt(dx * dx + dy * dy) || 1;
    var e = { n1: n1, n2: n2, p1: p1, p2: p2, c: { x: (p1.x + p2.x) / 2 - dy / len * bend, y: (p1.y + p2.y) / 2 + dx / len * bend }, points: [] };
    // Sampled once: every label is checked against every line many times.
    for (var i = 0; i <= 60; i++) e.points.push(along(e, i / 60));
    ["min", "max"].forEach(function (k) {
      e[k] = { x: Math[k].apply(null, e.points.map(function (p) { return p.x; })), y: Math[k].apply(null, e.points.map(function (p) { return p.y; })) };
    });
    return e;
  }
  // First t (from that end) where a box of this size is clear of the node the edge starts at.
  function leave(e, fromEnd, hw, hh) {
    var parts = (fromEnd ? e.n2 : e.n1).parts;
    for (var t = 0; t < 0.5; t += 0.01) {
      var p = along(e, fromEnd ? 1 - t : t), box = { x: p.x, y: p.y, hw: hw, hh: hh };
      if (!parts.some(function (o) { return touching(o, box, 3); })) return t;
    }
    return 0.5;
  }

  // Arrow on the edge next to the port it belongs to: it leaves that device for outbound, enters it for inbound.
  function dirMarker(e, fromEnd, direction, taken) {
    if (direction === "unknown") return svg("g", {});
    var t = leave(e, fromEnd, 9, 9), p = along(e, fromEnd ? 1 - t : t), q = along(e, fromEnd ? 1 - t - 0.02 : t + 0.02);
    var deg = Math.atan2(q.y - p.y, q.x - p.x) * 180 / Math.PI + (direction === "downlink" ? 180 : 0);
    taken.push({ x: p.x, y: p.y, hw: 8, hh: 8 });
    return svg("path", { d: direction === "peer" ? "M-8,0 L0,-6 L8,0 L0,6 Z" : "M-7,-6 L8,0 L-7,6 Z", "data-dir-marker": direction,
      transform: "translate(" + p.x + "," + p.y + ") rotate(" + deg + ")", fill: INK[direction], class: DIR_FILL[direction] });
  }

  // Best spot for the label of one port: beside its line, next to its own device. It covers no node, no arrow, no other
  // label and as few lines as possible, keeps ROOM to other labels and stays nearer to its own line than to any other line
  // (where links cross it would read as the other link's). `side`: 1 / -1 of the line, or 0 for any.
  var GAP = 6, ROOM = 14, PORT_SIZE = 12, ADDR_SIZE = 11, STEP = 5;
  function findSpot(lab, side, edges, taken) {
    var hw = Math.max.apply(null, lab.rows.map(function (r) { return textWidth(r[0], r[1]); })) / 2 + 3, best = null;
    var hh = lab.rows.reduce(function (sum, r) { return sum + r[1] + 3; }, 0) / 2 + 1, total = Math.hypot(lab.edge.p2.x - lab.edge.p1.x, lab.edge.p2.y - lab.edge.p1.y) || 1;
    for (var i = 0; i < 60; i++) {
      var t = i * STEP / total;
      if (t > lab.max) break;   // never past the middle of a link: there it would read as the other device's
      var u = lab.at === "b" ? 1 - t : t, p = along(lab.edge, u), q = along(lab.edge, u + 0.01), o = along(lab.edge, u - 0.01);
      var len = Math.hypot(q.x - o.x, q.y - o.y) || 1, nx = -(q.y - o.y) / len, ny = (q.x - o.x) / len, reach = hw * Math.abs(nx) + hh * Math.abs(ny);
      (side ? [side] : [1, -1]).forEach(function (s) {
        [3, 11, 24, 44].forEach(function (off, k) {
          var box = { x: p.x + s * nx * (reach + off), y: p.y + s * ny * (reach + off), hw: hw, hh: hh, label: true }, hits = 0, cost = i * STEP * 0.06 + k * k * 0.8;   // closeness to the port outweighs a crossed line
          taken.forEach(function (x) {
            if (touching(box, x, 2)) hits++;
            else if (x.label && touching(box, x, GAP)) cost += 4;
            else if (x.label && touching(box, x, ROOM)) cost += 1.5;
          });
          cost += 20 * hits;
          if (best && cost >= best.cost) return;
          edges.forEach(function (e) {
            var near = e === lab.edge ? 0 : off + 2;   // how close another line may come
            if (box.x + hw + near < e.min.x || box.x - hw - near > e.max.x || box.y + hh + near < e.min.y || box.y - hh - near > e.max.y) return;
            var d = e.points.reduce(function (m, r) { return Math.min(m, Math.max(Math.abs(r.x - box.x) - hw, Math.abs(r.y - box.y) - hh)); }, Infinity);
            if (d < 0) cost += 6; else if (d < near) cost += 2.5;
          });
          if (!best || cost < best.cost) best = { cost: cost, box: box, hits: hits };
        });
      });
    }
    return best;
  }
  // The two port labels of one link are placed together, on the same side of the line when there is room.
  function placeLabels(group, edges, taken) {
    var best = null;
    (group.length > 1 ? [1, -1, 0] : [0]).forEach(function (side) {
      var busy = taken.slice(), cost = side || group.length < 2 ? 0 : 4;
      var spots = group.map(function (lab) {
        var spot = findSpot(lab, side, edges, busy);
        busy.push(spot.box); cost += spot.cost;
        return spot;
      });
      if (!best || cost < best.cost) best = { cost: cost, spots: spots };
    });
    return { hits: best.spots.reduce(function (sum, spot) { return sum + spot.hits; }, 0), boxes: best.spots.map(function (spot) { return spot.box; }) };
  }
  // All labels, one link at a time: the shortest link has the fewest free spots and goes first. The first links are placed
  // without knowing the later ones, so every link then chooses again with all the others in place.
  function placeAll(groups, edges, taken) {
    var length = function (g) { return Math.hypot(g[0].edge.p2.x - g[0].edge.p1.x, g[0].edge.p2.y - g[0].edge.p1.y); };
    groups.sort(function (a, b) { return length(a) - length(b); });
    var put = [];
    for (var round = 0; round < 3; round++) {
      var moved = false;
      groups.forEach(function (group, i) {
        var busy = put.reduce(function (all, p, k) { return k === i ? all : all.concat(p.boxes); }, taken), next = placeLabels(group, edges, busy);
        moved = moved || !put[i] || next.boxes.some(function (b, k) { return b.x !== put[i].boxes[k].x || b.y !== put[i].boxes[k].y; });
        put[i] = next;
      });
      if (!moved) break;
    }
    return put;
  }
  // Rows of text centred in a box on a plain background: lines of other links never run through the text.
  function drawRows(g, box, rows, dim, part) {
    g.appendChild(svg("rect", { x: box.x - box.hw, y: box.y - box.hh, width: 2 * box.hw, height: 2 * box.hh, rx: 3, fill: INK.bg,
      class: "fill-white dark:fill-slate-900", "data-part": part }));
    var y = box.y - rows.reduce(function (sum, r) { return sum + r[1] + 3; }, 0) / 2;
    rows.forEach(function (r) {
      y += r[1] + 3;
      g.appendChild(svg("text", { x: box.x, y: y - 3, "text-anchor": "middle", fill: r[2], "fill-opacity": dim ? DIM_TEXT : 1, "font-size": r[1],
        "font-weight": /font-semibold/.test(r[3]) ? 600 : 400, class: r[3] }, r[0]));
    });
  }
  function drawLabel(lab, box) {
    var g = svg("g", { "data-edge-label": lab.at });
    drawRows(g, box, lab.rows, lab.dim, "label");
    return lab.link(g, box);
  }
  // "G0/0/1" with the address of that port under it; the direction is the arrow on the line beside it.
  function portRows(port, ip) {
    return [port ? [shortPort(port), PORT_SIZE, INK.name, "fill-slate-700 font-semibold dark:fill-slate-200"] : null,
            ip ? [ip, ADDR_SIZE, INK.label, SUB_CLS] : null].filter(Boolean);
  }
  function portIp(d, port) {
    var p = d.ports.concat(d.virtual || []).filter(function (x) { return port && x.name === port; })[0];
    return p ? p.ip : null;
  }

  // ---- highlight of one node: its links, their labels and the nodes at the other end stay, the rest is dimmed ------------
  // Every drawn thing is an item { g, keys, node, boxes, edge }: a node has its own key, a link and its labels have the keys of
  // both ends. `drawn` is the map on the page, `focused` the key of the highlighted node (only a click / Enter sets it).
  var DIM_FOCUS = 0.16, drawn = null, focused = null;
  function connected(map, key) {
    var near = { on: {}, links: 0, nodes: -1, name: "" };   // `on` holds the node itself too: it is no neighbour
    near.on[key] = true;
    map.items.forEach(function (it) {
      if (it.node && it.keys[0] === key) near.name = it.name;
      if (!it.edge || it.keys.indexOf(key) < 0) return;
      near.links++;
      it.keys.forEach(function (k) { near.on[k] = true; });
    });
    near.nodes += Object.keys(near.on).length;
    return near;
  }
  function isLit(it, key, near) { return it.node ? !!near.on[it.keys[0]] : it.keys.indexOf(key) >= 0; }
  // Attributes, not classes: the .svg file is painted by the same code.
  function paintFocus(map, key) {
    var near = key && connected(map, key);
    if (map.ring) { map.ring.g.removeChild(map.ring.rect); map.ring = null; }
    map.items.forEach(function (it) {
      var dim = !!key && !isLit(it, key, near);
      // The backing of an icon stays opaque, so lines still end behind a dimmed node.
      (it.node ? Array.prototype.slice.call(it.g.children) : [it.g]).forEach(function (n) {
        if (n.tagName === "title" || (it.node && n.getAttribute("data-part") === "icon")) return;
        if (dim) n.setAttribute("opacity", DIM_FOCUS); else n.removeAttribute("opacity");
      });
      if (dim) it.g.setAttribute("data-dimmed", "true"); else it.g.removeAttribute("data-dimmed");
      if (!it.node || it.keys[0] !== key) { it.g.removeAttribute("data-focused"); return; }
      var at = it.boxes[0];
      it.g.setAttribute("data-focused", "true");
      map.ring = { g: it.g, rect: svg("rect", { x: at.x - at.hw - 4, y: at.y - at.hh - 4, width: 2 * at.hw + 8, height: 2 * at.hh + 8, rx: ICONS[it.icon].rx + 4,
        fill: "none", stroke: INK.l3, "stroke-width": 2, class: "stroke-teal-600 dark:stroke-teal-400", "data-focus-ring": "" }) };
      it.g.appendChild(map.ring.rect);
    });
  }
  function setFocus(key) {
    if (focused === key) return;
    focused = key;
    paintFocus(drawn, key);
    $("topo-view-status").textContent = viewStatus(result, mapView);
    syncPressed();
  }
  function syncPressed() {
    drawn.items.forEach(function (it) {
      if (!it.label) it.g.setAttribute("aria-pressed", String(it.node ? focused === it.keys[0] : pinned === it.g));
    });
  }
  function clearMap() { hideDetail(); if (drawn) setFocus(null); }   // Escape, a click on the background, a redraw

  // ---- details card: everything that is not written on the canvas ---------------------------------
  // A detail is { title, sub, rows: [[name, text]] }. Hover / focus shows it, a click keeps it open.
  var pinned = null, active = null, quiet = false;
  function detailText(d) {
    return [d.title + (d.sub ? " — " + d.sub : "")].concat(d.rows.map(function (r) { return r[0] + ": " + r[1]; })).join("\n");
  }
  function hideDetail() {
    if (active) active.removeAttribute("data-active");
    pinned = active = null;
    $("topo-detail").classList.add("hidden");
    if (drawn) syncPressed();
  }
  // The × only closes the card: a highlighted node stays highlighted, with nothing in front of it. The keyboard focus goes back
  // to the item, where Escape clears the highlight.
  function closeCard() {
    var g = pinned;
    hideDetail();
    quiet = true; if (g) g.focus(); quiet = false;
  }
  // Where the card goes: the spot near the item that covers the least and keeps CLEAR px to nodes and labels. Never the item itself or the pointer, rather not what is
  // connected to it, and other nodes and labels only when there is no free space close by.
  var CLEAR = 20;
  function placeCard(card, it, ev) {
    var area = $("topo-map-wrap").getBoundingClientRect(), at = drawn.svg.getBoundingClientRect(), W = card.offsetWidth, H = card.offsetHeight;
    var k = Math.min(at.width / drawn.W, at.height / drawn.H), ox = at.left - area.left + (at.width - drawn.W * k) / 2, oy = at.top - area.top + (at.height - drawn.H * k) / 2;
    var toPage = function (b) { return { x: ox + b.x * k, y: oy + b.y * k, hw: (b.hw || 0) * k, hh: (b.hh || 0) * k }; };
    var mouse = ev && ev.clientX !== undefined && (ev.clientX || ev.clientY) ? { x: ev.clientX - area.left, y: ev.clientY - area.top, hw: 10, hh: 10 } : null;
    var key = focused || (it.node ? it.keys[0] : null), near = key && connected(drawn, key), blocks = [], lines = [];
    drawn.items.forEach(function (o) {
      var own = o === it || (!it.node && o.link === it.g), lit = own || (key ? isLit(o, key, near) : o.node && it.keys.indexOf(o.keys[0]) >= 0);
      o.boxes.forEach(function (b) { var p = toPage(b); p.weight = own ? 25 : lit ? 4 : 1; blocks.push(p); });
      if (lit && o.edge) o.edge.points.forEach(function (p, i) { if (i % 4 === 0) lines.push(toPage(p)); });
    });
    if (mouse) { mouse.weight = 25; blocks.push(mouse); }
    var anchor = it.node ? toPage(it.boxes[0]) : mouse || toPage(it.edge.points[30]);
    var bottom = (window.innerHeight || Infinity) - area.top, top = 64 - area.top;   // the visible part of the page, below the top bar
    // A map smaller than the card (phones): the card may hang out below it.
    var maxX = Math.max(0, area.width - W), maxY = area.height < 2 * H ? area.height : area.height - H, best = null;
    for (var x = 0; ; x = Math.min(maxX, x + 8)) {
      for (var y = 0; ; y = Math.min(maxY, y + 8)) {
        var c = { x: x + W / 2, y: y + H / 2, hw: W / 2, hh: H / 2 };
        var cost = 0.12 * Math.hypot(Math.max(0, Math.abs(c.x - anchor.x) - c.hw - anchor.hw), Math.max(0, Math.abs(c.y - anchor.y) - c.hh - anchor.hh));
        cost += 0.5 * (Math.max(0, y + H - bottom) + Math.max(0, top - y));
        blocks.forEach(function (b) {
          if (!touching(c, b, CLEAR)) return;
          var room = Math.max(Math.abs(c.x - b.x) - c.hw - b.hw, Math.abs(c.y - b.y) - c.hh - b.hh);
          if (room > 0) { cost += b.weight * 10 * (1 - room / CLEAR); return; }   // beside it, but too close
          var w = Math.min(c.x + c.hw, b.x + b.hw) - Math.max(c.x - c.hw, b.x - b.hw), h = Math.min(c.y + c.hh, b.y + b.hh) - Math.max(c.y - c.hh, b.y - b.hh);
          cost += b.weight * (10 + 30 * Math.max(0, w) * Math.max(0, h) / (4 * b.hw * b.hh));
        });
        lines.forEach(function (p) { if (touching(c, p, 0)) cost += 1.5; });
        if (!best || cost < best.cost) best = { x: x, y: y, cost: cost };
        if (y >= maxY) break;
      }
      if (x >= maxX) break;
    }
    card.style.left = Math.round(best.x) + "px"; card.style.top = Math.round(best.y) + "px";
  }
  function showDetail(it, detail, ev, pin) {
    var card = $("topo-detail"), g = it.g;
    if (active) active.removeAttribute("data-active");
    active = g; pinned = pin ? g : null;
    g.setAttribute("data-active", "true");
    card.replaceChildren();
    var head = el("div", "flex items-start gap-2"), name = el("div", "min-w-0 flex-1");
    name.appendChild(el("div", "break-words font-semibold text-slate-800 dark:text-slate-100", detail.title));
    if (detail.sub) name.appendChild(el("div", "text-slate-500 dark:text-slate-400", detail.sub));
    head.appendChild(name);
    if (pin) {
      var close = el("button", "grid h-5 w-5 shrink-0 place-items-center rounded-full text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800 dark:hover:text-slate-200", "×");
      close.type = "button"; close.setAttribute("aria-label", T.topo_detail_close);
      close.addEventListener("click", closeCard);
      head.appendChild(close);
    }
    card.appendChild(head);
    var dl = el("dl", "mt-2 space-y-1.5");
    detail.rows.forEach(function (r) {
      var row = el("div");
      row.appendChild(el("dt", "text-[10px] font-medium uppercase tracking-wide text-slate-400 dark:text-slate-500", r[0]));
      row.appendChild(el("dd", "break-words text-slate-700 dark:text-slate-200", r[1]));
      dl.appendChild(row);
    });
    card.appendChild(dl);
    card.classList.toggle("pointer-events-none", !pin);   // a hover card never gets in the way of the map
    card.classList.remove("hidden");
    placeCard(card, it, ev);
    syncPressed();
  }
  // A click or Enter. Node: highlight it and keep its card open; the same node again clears both. Link: keep its card open; the
  // highlight stays as long as the link is part of it.
  function select(it, detail, ev) {
    if (it.node ? focused === it.keys[0] : pinned === it.g) { if (it.node) clearMap(); else hideDetail(); return; }
    if (it.node) setFocus(it.keys[0]); else if (focused && it.keys.indexOf(focused) < 0) setFocus(null);
    showDetail(it, detail, ev, true);
  }
  // The item `it` shows `detail`; `of` is the item it belongs to (a label acts for its link). In the .svg file it is a plain <title>.
  function describe(it, detail, file, of) {
    var g = it.g;
    if (file) { g.appendChild(svg("title", {}, detailText(detail))); return g; }
    of = of || it;
    if (of === it) {
      g.setAttribute("tabindex", "0"); g.setAttribute("role", "button"); g.setAttribute("aria-pressed", "false"); g.setAttribute("aria-label", detailText(detail));
      g.addEventListener("focus", function () { if (!pinned && !quiet && active !== g) showDetail(it, detail); });
      g.addEventListener("blur", function () { if (!pinned) hideDetail(); });
      g.addEventListener("keydown", function (ev) {   // only while an item of the map has the focus
        if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); select(it, detail); }
        else if (ev.key === "Escape") clearMap();
      });
    }
    g.setAttribute("data-map-item", "");
    g.addEventListener("mouseenter", function (ev) { if (!pinned) showDetail(of, detail, ev); });
    g.addEventListener("mouseleave", function () { if (!pinned) hideDetail(); });
    g.addEventListener("click", function (ev) { ev.stopPropagation(); select(of, detail, ev); });
    return g;
  }
  $("topo-detail").addEventListener("keydown", function (ev) { if (ev.key === "Escape") { closeCard(); clearMap(); } });   // the × has the focus
  function layerText(x) { return x.layers.map(function (k) { return T["topo_layer_" + k] || k; }).join(" · "); }
  function portText(node, port, ip) { return [node, port ? shortPort(port) : "", ip || ""].filter(Boolean).join(" "); }
  function deviceDetail(d, outside) {
    return { title: d.name, sub: VENDOR[d.vendor] + " · " + roleName(d.role), rows: [
      d.protocols.length ? [T.topo_link_protocols, d.protocols.join(", ")] : null,
      d.vlans.length ? ["VLAN", d.vlans.join(", ")] : null,
      [T.topo_layer_short, layerText(d) + (outside ? " — " + T.topo_cross : "")],
    ].filter(Boolean) };
  }
  function linkDetail(res, l) {
    var a = res.devices[l.a], b = res.devices[l.b], ends = linkEnds(res, l);
    return { title: portText(a.name, l.a_port, portIp(a, l.a_port)) + " ⇄ " + portText(b.name, l.b_port, portIp(b, l.b_port)), sub: T[LINK_LABEL[l.kind]] || l.kind, rows: [
      l.subnet ? [T.topo_subnet, l.subnet] : null,
      l.protocols.length ? [T.topo_link_protocols, l.protocols.join(", ")] : null,
      [T.topo_direction, ends[0].tip], [T.topo_direction, ends[1].tip],
      [T.topo_layer_short, layerText(l) + (l.cross ? " — " + T.topo_cross : "")],
    ].filter(Boolean) };
  }
  function stubDetail(st) {
    return { title: st.label, sub: T["stub_" + st.status] || st.status, rows: [
      [T.topo_stub_peer, stubCats(st)], st.ips.length ? ["IP", st.ips.join(", ")] : null, st.asn ? ["AS", String(st.asn)] : null,
      st.networks.length ? [T.topo_subnet, st.networks.join(", ")] : null,
    ].filter(Boolean) };
  }
  function stubLinkDetail(res, l, st) {
    var d = res.devices[l.device];
    return { title: d.name + " " + (l.port ? shortPort(l.port) : "(" + T.topo_stub_no_port + ")") + " " + (l.local_ip ? l.local_ip + " " : "") + "→ " + stubRemote(l),
      sub: st.label + " · " + (T["stub_" + st.status] || st.status), rows: [
        [T.topo_stub_peer, stubCats(st)], l.subnet ? [T.topo_subnet, l.subnet] : null,
        [T.topo_direction, dirTip(l.direction, d.name, l.port, st.label, l.direction_reason)], [T.topo_layer_short, layerText(l)],
      ].filter(Boolean) };
  }

  function edgePath(e, attrs) {
    attrs.d = "M" + e.p1.x + "," + e.p1.y + " Q" + e.c.x + "," + e.c.y + " " + e.p2.x + "," + e.p2.y;
    attrs.fill = "none";
    return svg("path", attrs);
  }
  // Invisible wide stroke: the tooltip does not need a pixel-exact hover.
  function hoverPath(e) { return edgePath(e, { stroke: INK.bg, "stroke-opacity": 0, "stroke-width": 14, "pointer-events": "stroke" }); }

  function stubRemote(l) { return l.remote_ip || l.subnet || "—"; }
  function stubCats(st) { return st.categories.map(function (c) { return T["stubcat_" + c] || c; }).join(" · "); }

  // look: { color, body (classes), glyph (classes), dash }
  function drawNode(b, attrs, look, dim) {
    var g = svg("g", attrs), at = b.parts[0], shape = ICONS[b.icon], move = { transform: "translate(" + at.x + "," + at.y + ")" };
    // Opaque backing in the shape of the icon: lines end behind it, also when the icon itself is dimmed.
    g.appendChild(svg("rect", { x: at.x - at.hw, y: at.y - at.hh, width: 2 * at.hw, height: 2 * at.hh, rx: shape.rx, fill: INK.bg,
      class: "fill-white dark:fill-slate-900", "data-part": "icon" }));
    var body = { stroke: look.color, "stroke-width": 1.75, fill: shape.open ? INK.node : look.color, class: "nm-map-body " + look.body + (shape.open ? " fill-white dark:fill-slate-900" : "") };
    if (look.dash) body["stroke-dasharray"] = look.dash;
    if (dim) { body["fill-opacity"] = DIM; body["stroke-opacity"] = DIM; }
    if (shape.body) { body.d = shape.body; body.transform = move.transform; g.appendChild(svg("path", body)); }
    else { body.x = at.x - at.hw; body.y = at.y - at.hh; body.width = 2 * at.hw; body.height = 2 * at.hh; body.rx = shape.rx; g.appendChild(svg("rect", body)); }
    if (shape.glyph) g.appendChild(svg("path", { d: shape.glyph, transform: move.transform, fill: "none", stroke: shape.open ? look.color : INK.node, "stroke-width": 2.25,
      "stroke-linecap": "round", "stroke-linejoin": "round", class: shape.open ? look.body : "" }));
    drawRows(g, b.parts[1], b.rows, dim, "text");
    return g;
  }

  // `res` is a view made by mapOf(); `file`: for the .svg file; `caption` goes in a band above the map.
  function buildMap(res, scale, file, caption) {
    var stubs = res.stubs, lay = layout(res, stubs, scale), band = caption ? 26 : 0;
    var s = svg("svg", { viewBox: "0 " + -band + " " + lay.W + " " + (lay.H + band), width: lay.W, height: lay.H + band, class: "h-full w-full",
                         "font-family": "ui-sans-serif, system-ui, sans-serif", role: file ? "img" : "group", "aria-label": T.topo_map });
    s.appendChild(svg("rect", { x: 0, y: -band, width: lay.W, height: lay.H + band, fill: INK.bg, class: "fill-transparent" }));
    if (caption) s.appendChild(svg("text", { x: 12, y: -8, fill: INK.label, "font-size": 12, "data-map-caption": layer }, caption));
    var edges = [], labels = [], taken = [], items = [];
    var add = function (it, detail, of) { it.boxes = it.boxes || []; items.push(it); s.appendChild(describe(it, detail, file, of)); };
    lay.nodes.forEach(function (b) { taken = taken.concat(b.parts); });
    // A label acts for its link.
    var linkLabel = function (detail, link) { return function (g, box) { add({ g: g, keys: link.keys, label: true, link: link.g, boxes: [box] }, detail, link); }; };

    res.stub_links.forEach(function (l) {
      var st = stubById(res, l.stub), service = l.kind === "service", d = res.devices[l.device], detail = stubLinkDetail(res, l, st);
      var e = edge(lay.dev[l.device], lay.stub[l.stub], 0), g = svg("g", { "data-stub-link": l.stub, "data-link-direction": l.direction });
      var item = { g: g, keys: ["d" + l.device, "s" + l.stub], edge: e };
      g.appendChild(edgePath(e, { stroke: st.service ? INK.service : INK.stub, "stroke-width": service ? 1 : 1.25, "stroke-opacity": service ? 0.6 : 0.75,
        "stroke-dasharray": service ? "1 5" : "5 5", class: "nm-map-line " + (st.service ? "stroke-slate-400" : "stroke-amber-500") }));
      edges.push(e);
      if (!service) {
        g.appendChild(dirMarker(e, false, l.direction, taken));
        var rows = portRows(l.port, l.local_ip);
        if (rows.length) labels.push([{ edge: e, at: "a", rows: rows, max: 0.75, link: linkLabel(detail, item) }]);
      }
      g.appendChild(hoverPath(e));
      add(item, detail);
    });

    var pairCount = {};
    res.links.forEach(function (l) {
      var key = Math.min(l.a, l.b) + "-" + Math.max(l.a, l.b), k = pairCount[key] = (pairCount[key] || 0) + 1;
      // Parallel links bow out to alternating sides of the first one.
      var bend = Math.floor(k / 2) * 80 * (k % 2 ? -1 : 1) * (l.a < l.b ? 1 : -1), detail = linkDetail(res, l);
      var e = edge(lay.dev[l.a], lay.dev[l.b], bend), group = [];
      var cls = l.kind === "l3" ? "stroke-teal-600 dark:stroke-teal-400" : l.kind === "bgp" ? "stroke-indigo-500" : "stroke-slate-500";
      var dash = l.kind === "bgp" ? "6 4" : l.kind === "description" ? "2 4" : "";
      var g = svg("g", { "data-link-kind": l.kind, "data-link-direction": l.direction });
      var item = { g: g, keys: ["d" + l.a, "d" + l.b], edge: e };
      if (l.cross) g.setAttribute("data-cross-layer", "true");
      g.appendChild(edgePath(e, { stroke: INK[l.kind] || INK.description, "stroke-width": 2, "stroke-opacity": l.cross ? DIM : 1, "stroke-dasharray": dash, class: "nm-map-line " + cls }));
      edges.push(e);
      linkEnds(res, l).forEach(function (end, i) {
        var marker = dirMarker(e, i === 1, end.direction, taken), rows = portRows(end.port, portIp(res.devices[i ? l.b : l.a], end.port));
        if (l.cross) marker.setAttribute("fill-opacity", DIM_TEXT);
        g.appendChild(marker);
        if (rows.length) group.push({ edge: e, at: i ? "b" : "a", rows: rows, max: 0.42, dim: l.cross, link: linkLabel(detail, item) });
      });
      if (group.length) labels.push(group);
      g.appendChild(hoverPath(e));
      add(item, detail);
    });

    var node = function (key, name, b, g, detail) { add({ g: g, keys: [key], node: true, name: name, icon: b.icon, boxes: b.parts }, detail); };
    stubs.forEach(function (st) {
      node("s" + st.id, st.label, lay.stub[st.id], drawNode(lay.stub[st.id], { "data-stub": st.id, "data-stub-status": st.status, "data-icon": stubIcon(st) },
        { color: st.service ? INK.service : INK.stub, body: st.service ? "stroke-slate-400" : "stroke-amber-500", dash: st.service ? "" : "5 4" }), stubDetail(st));
    });
    res.devices.forEach(function (d, i) {
      var cisco = d.vendor === "cisco_ios_xe", attrs = { "data-device": d.name, "data-icon": lay.dev[i].icon };
      if (res.outside[i]) attrs["data-cross-layer"] = "true";
      node("d" + i, d.name, lay.dev[i], drawNode(lay.dev[i], attrs, { color: cisco ? INK.cisco : INK.huawei, body: cisco ? "fill-sky-600 stroke-sky-600" : "fill-rose-500 stroke-rose-500" },
        res.outside[i]), deviceDetail(d, res.outside[i]));
    });
    // Labels last: above every line.
    var hits = 0;
    placeAll(labels, edges, taken).forEach(function (put, i) {
      hits += put.hits;
      labels[i].forEach(function (lab, k) { drawLabel(lab, put.boxes[k]); });
    });
    if (!file) s.addEventListener("click", clearMap);   // a click beside every item closes the pinned card and ends the highlight
    return { svg: s, hits: hits, items: items, W: lay.W, H: lay.H };
  }

  function drawControls(view) {
    LAYERS.forEach(function (x) { $("topo-layer-" + x).setAttribute("aria-pressed", String(x === layer)); });
    var count = { cross: view.cross, stubs: view.peers, unlinked: view.unlinked.length };
    TOGGLES.forEach(function (k) {
      var b = $("topo-toggle-" + k);
      b.classList.toggle("hidden", !count[k]);
      b.setAttribute("aria-pressed", String(show[k]));
      b.textContent = fmt(T["topo_tg_" + k], { n: count[k] });
    });
    $("topo-toggles").classList.toggle("hidden", !(count.cross || count.stubs || count.unlinked || view.services));
    var toggle = $("topo-services");
    toggle.classList.toggle("hidden", !view.services);
    toggle.setAttribute("aria-pressed", String(showServices));
    $("topo-services-label").textContent = fmt(showServices ? T.topo_services_hide : T.topo_services_show, { n: view.services });
  }
  function drawMap(res) {
    var box = $("topo-map"), view = mapOf(res), wide = view.wide; box.replaceChildren();
    hideDetail(); drawn = focused = null;   // node numbers belong to one drawn map
    drawControls(view);
    $("topo-view-status").textContent = viewStatus(res, view);
    $("topo-map-card").classList.toggle("xl:col-span-5", wide); $("topo-map-card").classList.toggle("xl:col-span-3", !wide);
    $("topo-ai-card").classList.toggle("xl:col-span-5", wide); $("topo-ai-card").classList.toggle("xl:col-span-2", !wide);
    var empty = !view.devices.length && layer !== "all";
    box.classList.toggle("aspect-[16/9]", wide && !empty); box.classList.toggle("aspect-[4/3]", !wide && !empty);
    $("topo-export-svg").disabled = empty;
    mapView = empty ? null : view;
    if (empty) {
      box.appendChild(el("p", "rounded-lg border border-dashed border-slate-300 p-10 text-center text-sm text-slate-500 dark:border-slate-700 dark:text-slate-400", T.topo_view_empty));
      return;
    }
    // Labels that find no free spot get a larger canvas (bounded: the text must stay readable).
    for (var scale = 1, map = null; scale < 1.6 && (!map || map.hits); scale += 0.1) {
      var next = buildMap(view, scale);
      if (!map || next.hits < map.hits) { map = next; view.scale = scale; }
    }
    drawn = map;
    box.appendChild(map.svg);
  }
  $("topo-services").addEventListener("click", function () {
    showServices = !showServices;
    if (result) drawMap(result);
  });
  function setLayer(x) {
    layer = x;
    if (result) { drawMap(result); renderLinks(result); renderStubs(result); }
  }
  LAYERS.forEach(function (x) { $("topo-layer-" + x).addEventListener("click", function () { setLayer(x); }); });
  TOGGLES.forEach(function (k) {
    $("topo-toggle-" + k).addEventListener("click", function () { show[k] = !show[k]; if (result) drawMap(result); });
  });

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
    // .nm-port (partials/styles.html): one row per port; an address that does not fit goes under the port name.
    var ul = el("ul", "mt-3 space-y-2 text-xs");
    d.ports.forEach(function (p) {
      var li = el("li", "nm-port");
      li.appendChild(el("span", "whitespace-nowrap font-mono", p.name));
      li.appendChild(NM.chip(ROLE_CHIP[p.role], T["port_" + p.role] || p.role));
      var extra = p.ip || (p.access_vlan ? "VLAN " + p.access_vlan : "") || (p.trunk_vlans ? "VLAN " + p.trunk_vlans.join(", ") : "");
      if (p.direction && p.direction !== "unknown") li.appendChild(dirBadge(p.direction, dirTip(p.direction, d.name, p.name, portPeers(result, d, p.name), p.direction_reason)));
      if (extra) li.appendChild(el("span", "nm-port-addr font-mono text-slate-500 dark:text-slate-400" + (p.ip ? " whitespace-nowrap" : ""), extra));
      ul.appendChild(li);
    });
    c.appendChild(ul);
    return c;
  }

  function emptyRow(body, cols) {
    var tr = el("tr"), td = el("td", "nm-td text-xs text-slate-400 dark:text-slate-500", T.none);
    td.colSpan = cols; tr.appendChild(td); body.appendChild(tr);
  }

  function shownOf(n, total) { return layer === "all" ? String(total) : n + " / " + total; }

  function renderLinks(res) {
    var body = $("topo-links"); body.replaceChildren();
    var rows = layerLinks(res);
    $("topo-links-count").textContent = shownOf(rows.length, res.links.length);
    if (!rows.length) emptyRow(body, 5);
    rows.forEach(function (l) {
      var tr = el("tr");
      tr.setAttribute("data-link-row", l.kind);
      var ends = el("td", "nm-td font-mono text-xs"), pair = el("div", "space-y-2 leading-5");
      [[l.a, l.a_port, " ⇄"], [l.b, l.b_port, ""]].forEach(function (x) {
        var parts = [res.devices[x[0]].name].concat(x[1] || []);
        parts[parts.length - 1] += x[2];
        pair.appendChild(pieces("block", parts));
      });
      ends.appendChild(pair); tr.appendChild(ends);
      var k = el("td", "nm-td"); k.appendChild(badge(LINK_BADGE[l.kind] || LINK_BADGE.description, T[LINK_LABEL[l.kind]] || l.kind, "data-link-kind", l.kind));
      if (isCross(res, l)) { tr.setAttribute("data-cross-layer", "true"); k.appendChild(el("span", "nm-chip ml-1.5 mt-1 bg-slate-100 text-slate-600 ring-slate-500/20 dark:bg-slate-800 dark:text-slate-300", T.topo_cross)); }
      tr.appendChild(k);
      tr.appendChild(el("td", "nm-td whitespace-nowrap font-mono text-xs", l.subnet || "—"));
      var pr = el("td", "nm-td"), wrap = el("div", "flex flex-wrap gap-1.5");
      if (!l.protocols.length) wrap.appendChild(el("span", "text-xs text-slate-400 dark:text-slate-500", "—"));
      l.protocols.forEach(function (p) { wrap.appendChild(el("span", "nm-chip bg-indigo-50 text-indigo-700 ring-indigo-600/20 dark:bg-indigo-500/15 dark:text-indigo-300", p)); });
      pr.appendChild(wrap); tr.appendChild(pr);
      var di = el("td", "nm-td");
      di.appendChild(dirLines(linkEnds(res, l).map(function (x, i) { x.attr = i ? "data-peer-direction" : "data-direction"; return x; })));
      tr.appendChild(di);
      body.appendChild(tr);
    });
  }

  function renderStubs(res) {
    var body = $("topo-stubs"); body.replaceChildren();
    var rows = layerStubLinks(res), seen = {};
    rows.forEach(function (l) { seen[l.stub] = true; });
    $("topo-stubs-count").textContent = shownOf(Object.keys(seen).length, res.stubs.length);
    if (!rows.length) emptyRow(body, 5);
    rows.forEach(function (l) {
      var st = stubById(res, l.stub), tr = el("tr");
      tr.setAttribute("data-stub-row", st.id);
      // name + status badge on the first line, what the peer is (ISP, NTP server, ...) under it
      var peer = el("td", "nm-td min-w-[11rem]"), wrap = el("div", "flex flex-wrap items-center gap-x-3 gap-y-1.5");
      wrap.appendChild(el("span", "font-mono text-xs", st.label + (st.asn ? " (AS " + st.asn + ")" : "")));
      wrap.appendChild(badge(STUB_BADGE[st.status], T["stub_" + st.status] || st.status, "data-stub-status", st.status));
      peer.appendChild(wrap);
      peer.appendChild(el("div", "mt-1 text-xs text-slate-500 dark:text-slate-400", stubCats(st)));
      tr.appendChild(peer);
      var local = el("td", "nm-td text-xs");
      local.appendChild(l.port ? pieces("font-mono", [res.devices[l.device].name, l.port])
        : el("span", "font-mono", res.devices[l.device].name + " (" + T.topo_stub_no_port + ")"));
      tr.appendChild(local);
      tr.appendChild(el("td", "nm-td whitespace-nowrap font-mono text-xs", l.local_ip || "—"));
      var remote = el("td", "nm-td text-xs"), addr = [l.remote_ip, l.subnet].filter(Boolean);
      remote.appendChild(pieces("font-mono", addr.length > 1 ? [addr[0] + " ·", addr[1]] : [addr[0] || "—"]));
      tr.appendChild(remote);
      var di = el("td", "nm-td"), own = res.devices[l.device].name;
      di.appendChild(dirLines([{ node: own, port: l.port, direction: l.direction, tip: dirTip(l.direction, own, l.port, st.label, l.direction_reason) }]));
      tr.appendChild(di);
      body.appendChild(tr);
    });
  }

  // ---- configuration audit -------------------------------------------------------------------------
  function selectedDevice() { return result && result.devices[parseInt($("adv-device").value || "0", 10)]; }

  function renderAudit() {
    var d = selectedDevice(), list = $("audit-list"), counts = $("audit-counts");
    list.replaceChildren(); counts.replaceChildren();
    if (!d) return;
    ["high", "medium", "low"].forEach(function (sev) {
      counts.appendChild(badge(SEV_BADGE[sev], T["sev_" + sev] + " " + d.audit.counts[sev], "data-audit-count", sev));
    });
    if (!d.audit.findings.length) list.appendChild(el("li", "text-sm text-slate-400 dark:text-slate-500", T.aud_none));
    d.audit.findings.forEach(function (f) {
      var li = el("li", "rounded-lg border border-slate-200 p-3 dark:border-slate-800");
      li.setAttribute("data-finding", f.id);
      var head = el("div", "flex flex-wrap items-center gap-2");
      head.appendChild(badge(SEV_BADGE[f.severity], T["sev_" + f.severity], "data-severity", f.severity));
      head.appendChild(el("span", "text-sm font-semibold", pick(f, "title")));
      head.appendChild(el("span", "text-xs text-slate-500 dark:text-slate-400", T["audcat_" + f.category] + " · " + T["audkind_" + f.kind]));
      li.appendChild(head);
      li.appendChild(el("p", "mt-1 text-xs text-slate-600 dark:text-slate-300", pick(f, "detail")));
      var where = f.ports.join(", ") + (f.port_count > f.ports.length ? " " + fmt(T.aud_more, { n: f.port_count - f.ports.length }) : "");
      if (f.lines.length) where += (where ? " · " : "") + T.aud_lines + " " + f.lines.join(", ");
      if (where) li.appendChild(el("p", "mt-1 break-words font-mono text-[11px] text-slate-500 dark:text-slate-400", where));
      if (VENDORS.some(function (v) { return f.suggestion[v].length; })) {
        var det = el("details", "mt-2"), grid = el("div", "mt-2 grid gap-2 lg:grid-cols-2");
        det.appendChild(el("summary", "cursor-pointer text-xs font-medium text-teal-700 dark:text-teal-400", T.aud_suggestion));
        VENDORS.forEach(function (v) {
          var box = el("div", "min-w-0");
          box.appendChild(el("div", "text-[11px] font-medium text-slate-500 dark:text-slate-400", VENDOR[v]));
          box.appendChild(el("pre", "nm-scroll max-h-60 overflow-auto rounded bg-slate-50 p-2 font-mono text-xs dark:bg-slate-950", f.suggestion[v].join("\n")));
          grid.appendChild(box);
        });
        det.appendChild(grid); li.appendChild(det);
      }
      list.appendChild(li);
    });
  }

  function findings(res) { return res.unresolved.length + res.errors.length + (res.skipped || []).length; }

  function renderSummary(res) {
    $("topo-sum-devices").textContent = String(res.devices.length);
    $("topo-sum-links").textContent = String(res.links.length);
    $("topo-sum-vlans").textContent = String(res.vlans.length);
    $("topo-sum-findings").textContent = String(findings(res));
  }

  // What the rules did with every sentence the user typed: nothing is ignored silently.
  function renderRequirement(custom) {
    $("req-result").classList.toggle("hidden", !custom);
    $("req-reset").classList.toggle("hidden", !custom);
    var ul = $("req-clauses"); ul.replaceChildren();
    $("req-notes").textContent = "";
    if (!custom) return;
    var th = window.NM_LANG === "th" ? "th" : "en", st = custom.ai.status, notes = [];
    if (custom.secrets_removed) notes.push(fmt(T.req_secrets, { n: custom.secrets_removed }));
    if (T["req_ai_" + st]) notes.push(T["req_ai_" + st]);
    $("req-notes").textContent = notes.join(" · ");
    custom.clauses.forEach(function (c) {
      var li = el("li", "flex flex-wrap items-center gap-1.5");
      li.setAttribute("data-req-clause", c.applied.length ? "applied" : c.problems.length ? "problem" : "unmatched");
      li.appendChild(el("span", "font-medium", "“" + c.text + "”"));
      c.applied.forEach(function (a) { li.appendChild(badge(DIR_BADGE.downlink, "✓ " + a[th])); });
      c.problems.forEach(function (p) { li.appendChild(badge(SEV_BADGE.high, "✕ " + p[th])); });
      if (!c.applied.length && !c.problems.length) li.appendChild(badge(SEV_BADGE.medium, st === "ok" ? T.req_sent_ai : T.req_unmatched));
      ul.appendChild(li);
    });
  }

  // Full advisory text per vendor (Copy / Download always use it); the quick filter only narrows what is shown.
  var advFull = { cisco_ios_xe: "", huawei_vrp: "" };
  function renderAdvisory() {
    if (!result) return;
    var d = result.devices[parseInt($("adv-device").value || "0", 10)], level = parseInt($("adv-level").value, 10);
    if (!d) return;
    var custom = tailored[d.id], source = custom ? custom.advisory : d.advisory;
    renderRequirement(custom);
    VENDORS.forEach(function (v) {
      var lines = custom ? source.notice[v].slice() : [];
      for (var lv = 1; lv <= level; lv++) lines = lines.concat(source[String(lv)][v]);
      if (custom) lines = lines.concat(source.ai[v]);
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
    layer = "all";   // a new analysis always starts with the whole network
    tailored = {};
    $("topo-empty").classList.add("hidden");
    $("topo-result").classList.remove("hidden");
    renderSummary(res);
    drawMap(res);
    var devs = $("topo-devices"); devs.replaceChildren();
    res.devices.forEach(function (d) { devs.appendChild(deviceCard(d)); });
    renderLinks(res);
    renderStubs(res);
    var sn = $("topo-subnets"); sn.replaceChildren();
    if (!res.subnets.length) emptyRow(sn, 2);
    res.subnets.forEach(function (s) {
      var tr = el("tr");
      var a = el("td", "nm-td whitespace-nowrap font-mono text-xs"); a.textContent = s.network;
      if (s.shared) a.appendChild(el("span", "nm-chip ml-2 bg-teal-50 text-teal-700 ring-teal-600/20 dark:bg-teal-500/15 dark:text-teal-300", T.topo_shared));
      tr.appendChild(a);
      var mem = el("td", "nm-td text-xs leading-5");
      s.members.forEach(function (m) { mem.appendChild(pieces("block", [res.devices[m.device].name, m.port, "(" + m.ip + ")"])); });
      tr.appendChild(mem);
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
    ["adv-device", "audit-device"].forEach(function (id) {
      var sel = $(id); sel.replaceChildren();
      res.devices.forEach(function (d, i) { var o = el("option", null, d.name); o.value = i; sel.appendChild(o); });
    });
    $("topo-ai-out").classList.add("hidden");
    $("topo-ai-copy").disabled = true;
    $("req-error").textContent = "";
    renderAudit();
    renderAdvisory();
    syncRequirement();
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
      // The data is always the whole network; `map_view` only records what the page showed when it was exported.
      map_view: { layer: layer, cross_layer_links: show.cross, not_uploaded_peers: show.stubs, service_nodes: showServices, unlinked_devices: show.unlinked,
                  highlighted_node: focused ? connected(drawn, focused).name : null,
                  devices: mapView ? mapView.devices.map(function (d) { return d.name; }) : [] },
      devices: res.devices, links: res.links, stubs: res.stubs, stub_links: res.stub_links, subnets: res.subnets, vlans: res.vlans,
      unresolved: res.unresolved, errors: res.errors, skipped: res.skipped || [],
    };
  }

  $("topo-export-json").addEventListener("click", function () {
    if (!result) return;
    NM.download("netmigrate-topology-" + stamp() + ".json", JSON.stringify(exportPayload(result), null, 2), "application/json");
  });
  $("topo-export-svg").addEventListener("click", function () {
    if (!mapView) return;
    // The file is the map as shown, with the filter and the highlight; its caption says what is left out or highlighted.
    var map = buildMap(mapView, mapView.scale, true, viewStatus(result, mapView));
    if (focused) paintFocus(map, focused);
    var text = '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(map.svg);
    NM.download("netmigrate-topology-" + (layer === "all" ? "" : layer + "-") + stamp() + ".svg", text, "image/svg+xml");
  });

  // ---- analyze / AI / advisory -------------------------------------------------------------------
  $("topo-analyze").addEventListener("click", function () {
    if (!queue.length) return;
    $("topo-error").textContent = "";
    var fd = new FormData();
    var sent = queue.slice();
    sent.forEach(function (q) { fd.append("files", q.file, q.file.name); });
    $("topo-analyze").disabled = true;
    NM.api("/api/topology/analyze", { method: "POST", body: fd }).then(function (res) { analyzed = sent; render(res); })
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
  // The audit and the advisory always show the same device.
  function selectDevice(value) {
    $("adv-device").value = value; $("audit-device").value = value; $("req-error").textContent = "";
    renderAudit(); renderAdvisory();
  }
  $("adv-device").addEventListener("change", function () { selectDevice($("adv-device").value); });
  $("audit-device").addEventListener("change", function () { selectDevice($("audit-device").value); });

  function syncRequirement() { $("req-apply").disabled = !result || !result.devices.length || !$("req-text").value.trim(); }
  $("req-text").addEventListener("input", syncRequirement);
  $("req-apply").addEventListener("click", function () {
    var d = selectedDevice(), forResult = result;
    if (!d || !$("req-text").value.trim()) return;
    $("req-error").textContent = "";
    var fd = new FormData();
    analyzed.forEach(function (q) { fd.append("files", q.file, q.file.name); });
    fd.append("requirement", $("req-text").value);
    fd.append("device", String(d.id));
    fd.append("use_ai", $("req-ai").checked && !$("req-ai").disabled ? "true" : "false");
    $("req-apply").disabled = true;
    NM.api("/api/topology/tailor", { method: "POST", body: fd })
      .then(function (r) { if (result === forResult) { tailored[d.id] = r; renderAdvisory(); } })
      .catch(function (e) { $("req-error").textContent = e.message; })
      .finally(syncRequirement);
  });
  $("req-reset").addEventListener("click", function () {
    var d = selectedDevice();
    if (d) { delete tailored[d.id]; renderAdvisory(); }
  });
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
      NM.download("advisory-" + d.name + "-L" + $("adv-level").value + (tailored[d.id] ? "-custom" : "") + "-" + (v === "cisco_ios_xe" ? "cisco" : "huawei") + ".txt", advFull[v] || $("adv-" + v).textContent);
    });
  });
  renderQueue();
})();
