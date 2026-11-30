// Module 6 — System Settings & API Health.
// /api/health check (state chip, JSON, latency + summary strip), Copy JSON / Copy diagnostics,
// and client-side Tier filter for the rule-coverage matrix. The API key is never read or copied:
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

  function applyTierFilter(tier) {
    document.querySelectorAll("[data-tier-filter]").forEach(function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-tier-filter") === tier ? "true" : "false");
    });
    document.querySelectorAll("#set-coverage-rows tr[data-coverage-row]").forEach(function (tr) {
      tr.hidden = tier !== "all" && tr.getAttribute("data-tier") !== tier;
    });
  }

  $("set-health-refresh").addEventListener("click", check);
  $("set-health-copy").addEventListener("click", function () { NM.copy(healthJson(), this); });
  $("set-diag-copy").addEventListener("click", function () { NM.copy(diagnostics(), this); });
  document.querySelectorAll("[data-tier-filter]").forEach(function (b) {
    b.addEventListener("click", function () { applyTierFilter(b.getAttribute("data-tier-filter")); });
  });
  check();
})();
