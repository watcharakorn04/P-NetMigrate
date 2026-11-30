// Module 6 — System Settings & API Health.
// /api/health check (state chip, JSON, latency + summary strip), Copy JSON / Copy diagnostics,
// client-side Tier filter + live search + Export JSON for the rule-coverage matrix, and the labelled
// Light / Dark control. The API key is never read or copied:
// /api/health does not echo it and the diagnostics blob only says whether it is configured.
(function () {
  var NM = window.NM, T = NM.T;
  var $ = function (id) { return document.getElementById(id); };
  var lastHealth = null;

  var AI_CLS = {
    ready: ["text-emerald-600", "dark:text-emerald-400"],
    offline: ["text-slate-500", "dark:text-slate-400"],
  };
  function setAi(ready, model) {
    var dd = $("set-sum-ai");
    dd.textContent = ready ? T.set_sum_ai_ready : T.set_sum_ai_offline;
    dd.setAttribute("data-ai-ready", ready ? "true" : "false");
    dd.classList.remove.apply(dd.classList, AI_CLS.ready.concat(AI_CLS.offline));
    dd.classList.add.apply(dd.classList, ready ? AI_CLS.ready : AI_CLS.offline);
    $("set-sum-model").textContent = ready && model ? model : T.none;
  }

  function check() {
    var t0 = performance.now();
    $("set-sum-latency").textContent = "…";
    fetch("/api/health?lang=" + (window.NM_LANG || "th"), { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (h) {
        var ms = Math.round(performance.now() - t0) + " ms";
        lastHealth = h;
        $("set-health-ms").textContent = ms;
        $("set-sum-latency").textContent = ms;
        $("set-health-json").textContent = JSON.stringify(h, null, 2);
        $("set-health-state").replaceChildren(NM.chip(h.ai_available ? "success" : "review", h.ai_available ? T.health_ai_ready : T.health_rule_only));
        setAi(!!h.ai_available, h.llm_model);
      })
      .catch(function () {
        $("set-sum-latency").textContent = "—";
        $("set-health-state").replaceChildren(NM.chip("error", T.health_offline));
        setAi(false, null);
      });
  }

  function healthJson() {
    return lastHealth ? JSON.stringify(lastHealth, null, 2) : $("set-health-json").textContent;
  }

  function diagnostics() {
    var data = {};
    try { data = JSON.parse($("set-diag-data").textContent || "{}"); } catch (e) { data = {}; }
    data.health_latency = $("set-health-ms").textContent;
    data.health = lastHealth;
    data.page_lang = window.NM_LANG || "th";
    data.user_agent = navigator.userAgent;
    data.generated_at = new Date().toISOString();
    return "NetMigrate diagnostics\n" + JSON.stringify(data, null, 2);
  }

  // Tier pills and the live search box combine: a row is shown when it matches both.
  var currentTier = "all";
  function searchTerms() {
    var box = $("set-coverage-search");
    return String((box && box.value) || "").trim().toLowerCase().split(/\s+/).filter(Boolean);
  }
  function applyCoverageFilter() {
    var terms = searchTerms(), shown = 0;
    document.querySelectorAll("#set-coverage-rows tr[data-coverage-row]").forEach(function (tr) {
      var hay = (tr.getAttribute("data-search") || tr.getAttribute("data-coverage-row") || "").toLowerCase();
      var ok = (currentTier === "all" || tr.getAttribute("data-tier") === currentTier) &&
        terms.every(function (t) { return hay.indexOf(t) !== -1; });
      tr.hidden = !ok;
      if (ok) shown++;
    });
    var empty = $("set-coverage-empty");
    if (empty) empty.classList.toggle("hidden", shown > 0);
    return shown;
  }
  function applyTierFilter(tier) {
    currentTier = tier;
    document.querySelectorAll("[data-tier-filter]").forEach(function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-tier-filter") === tier ? "true" : "false");
    });
    applyCoverageFilter();
  }

  // Export JSON: the whole matrix (rule metadata only; never the API key or any credential).
  function coverageExport() {
    var data = {};
    try { data = JSON.parse(($("set-coverage-data") || {}).textContent || "{}"); } catch (e) { data = {}; }
    return {
      tool: "NetMigrate", module: "settings", report: "rule_coverage_matrix", generated_at: new Date().toISOString(),
      version: data.version, lang: data.lang, overall_percent: data.overall_percent, rows: data.rows || [],
    };
  }
  function exportCoverage() {
    var stamp = new Date().toISOString().replace(/[:T]/g, "-").slice(0, 19);
    NM.download("netmigrate-rule-coverage-" + stamp + ".json", JSON.stringify(coverageExport(), null, 2), "application/json");
    if (window.showToast) window.showToast(T.set_cov_exported, "success");
  }

  // Labelled Light / Dark control: drives the header #theme-toggle (app.js persists the choice) and stays in sync
  // when the theme is changed from the header or the command palette.
  function isDark() {
    var root = document.documentElement;
    return !!(root && root.classList && root.classList.contains("dark"));
  }
  function syncThemeButtons() {
    var dark = isDark();
    document.querySelectorAll("[data-theme-set]").forEach(function (b) {
      b.setAttribute("aria-pressed", (b.getAttribute("data-theme-set") === "dark") === dark ? "true" : "false");
    });
  }
  function setTheme(want) {
    if ((want === "dark") !== isDark()) {
      var toggle = $("theme-toggle");
      if (toggle) toggle.click();
    }
    syncThemeButtons();
  }

  $("set-health-refresh").addEventListener("click", check);
  $("set-health-copy").addEventListener("click", function () { NM.copy(healthJson(), this); });
  $("set-diag-copy").addEventListener("click", function () { NM.copy(diagnostics(), this); });
  document.querySelectorAll("[data-tier-filter]").forEach(function (b) {
    b.addEventListener("click", function () { applyTierFilter(b.getAttribute("data-tier-filter")); });
  });
  var search = $("set-coverage-search");
  if (search) search.addEventListener("input", applyCoverageFilter);
  var exportBtn = $("set-coverage-export");
  if (exportBtn) exportBtn.addEventListener("click", exportCoverage);
  document.querySelectorAll("[data-theme-set]").forEach(function (b) {
    b.addEventListener("click", function () { setTheme(b.getAttribute("data-theme-set")); });
  });
  var headerToggle = $("theme-toggle");
  if (headerToggle) headerToggle.addEventListener("click", function () { setTimeout(syncThemeButtons, 0); });
  if (window.MutationObserver && document.documentElement) {
    new MutationObserver(syncThemeButtons).observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
  }
  syncThemeButtons();
  window.NMSettings = { filter: applyCoverageFilter, exportData: coverageExport, setTheme: setTheme };
  check();
})();
