"""Dashboard & Audit History page: analytics charts render, full-width layout, mode/coverage badges,
quick Deploy action, filter Reset, TH/EN keys.

Regression: in history.js the trend loop's ``d`` datum was shadowed by ``var d = "M…"`` (the SVG path),
so the first non-zero bar made ``d.day.slice`` throw. The empty ``.catch`` swallowed it, leaving the
trend, vendor-share and provenance panels blank. Every DOM id / data-* hook from before stays in place,
and records stay secret-free (history_service is untouched).
"""

from __future__ import annotations

import html as htmllib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import web
from backend.config import Settings, get_settings
from backend.deps import get_translator
from backend.i18n import UI, ui_dict
from backend.main import app

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "frontend" / "static"
HISTORY_JS = STATIC / "js" / "history.js"
APP_JS = STATIC / "js" / "app.js"
HARNESS = REPO / "tests" / "js" / "history_harness.js"
OLD_IDS = ("d-conversions", "d-review", "d-coverage", "d-secrets", "d-trend", "d-share", "d-lines", "h-q",
           "h-direction", "h-mode", "h-kind", "h-export", "h-rows", "h-count", "h-prev", "h-next")
NEW_IDS = ("history-root", "d-charts", "d-trend-total", "d-lines-bar", "d-chart-error", "h-reset")
NEW_KEYS = ("history_reset", "history_reset_tip", "history_deploy", "history_deploy_tip", "dash_trend_total",
            "dash_chart_error")


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


class TestHistoryMarkup:
    def test_existing_ids_preserved(self, client):
        html = client.get("/history?lang=en").text
        for id_ in OLD_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        assert 'role="img"' in html and 'aria-label="Usage trend (14 days)"' in html

    def test_new_ids_present(self, client):
        html = client.get("/history?lang=en").text
        for id_ in NEW_IDS:
            assert html.count(f'id="{id_}"') == 1, id_

    def test_full_width_container(self, client):
        html = client.get("/history?lang=en").text
        root = re.search(r'<div class="([^"]*)" id="history-root"', html).group(1)
        assert "max-w-screen-2xl" in root and "max-w-7xl" not in html

    def test_chart_containers_have_height_and_dark_styles(self, client):
        html = client.get("/history?lang=en").text
        trend = re.search(r'<div id="d-trend" class="([^"]*)"', html).group(1).split()
        assert "h-48" in trend and "min-h-[12rem]" in trend and "w-full" in trend
        bar = re.search(r'<div id="d-lines-bar" class="([^"]*)"', html).group(1).split()
        assert {"flex", "h-3", "dark:bg-slate-800"} <= set(bar)
        assert re.search(r'id="d-charts"[^>]*data-state="loading"', html)
        err = re.search(r'<p id="d-chart-error" class="([^"]*)"', html).group(1).split()
        assert "hidden" in err and "dark:text-rose-300" in err

    def test_no_external_chart_library(self, client):
        html = client.get("/history?lang=en").text
        assert not re.search(r"chart\.js|chartjs|apexcharts|d3(\.min)?\.js|echarts", html, re.I)
        assert "<canvas" not in html

    def test_reset_next_to_export(self, client):
        html = client.get("/history?lang=en").text
        toolbar = html[html.index('id="h-export"') - 200:html.index('id="h-reset"') + 300]
        assert toolbar.index('id="h-export"') < toolbar.index('id="h-reset"')
        btn = re.search(r'<button id="h-reset"[^>]*>(.*?)</button>', html, re.S)
        assert 'type="button"' in btn.group(0) and btn.group(1) == "Reset"

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_labels_rendered_in_each_language(self, client, lang):
        html = client.get(f"/history?lang={lang}").text
        for key in ("history_reset", "history_reset_tip", "dash_chart_error"):
            assert htmllib.escape(UI[key][lang], quote=True) in html or htmllib.escape(UI[key][lang], quote=False) in html, key

    def test_asset_version(self, client):
        assert web.ASSET_VERSION == "0.6.15"
        assert "/static/js/history.js?v=0.6.15" in client.get("/history?lang=en").text


class TestHistoryScriptSource:
    def test_trend_datum_not_shadowed(self):
        js = HISTORY_JS.read_text(encoding="utf-8")
        body = js[js.index("function trendChart"):js.index("function segmentBar")]
        assert not re.search(r"\bvar d\b", body)

    def test_each_chart_isolated(self):
        js = HISTORY_JS.read_text(encoding="utf-8")
        assert js.count("guard(function ()") == 3

    def test_deploy_link_targets_preselect_route(self, client):
        js = HISTORY_JS.read_text(encoding="utf-8")
        assert '"/deploy?conversion=" + encodeURIComponent(r.id)' in js
        assert 'data-preselect="7"' in client.get("/deploy?conversion=7&lang=en").text


class TestI18n:
    def test_new_keys_bilingual(self):
        for key in NEW_KEYS:
            assert UI[key]["en"].strip() and UI[key]["th"].strip() and UI[key]["en"] != UI[key]["th"], key

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_keys_reach_the_browser(self, lang):
        d = ui_dict(lang)
        for key in NEW_KEYS:
            assert d[key] == UI[key][lang]

    def test_every_js_key_is_defined(self):
        used = set(re.findall(r"\bT\.([a-z0-9_]+)", HISTORY_JS.read_text(encoding="utf-8")))
        assert used <= set(ui_dict("en")), used - set(ui_dict("en"))


class TestDashboardApi:
    def test_payload_feeds_every_chart(self, client):
        for host in ("R1", "R2"):
            r = client.post("/api/convert", data={"direction": "c2h", "mode": "rule_only", "config": f"hostname {host}\n"})
            assert r.status_code == 200, r.text
        d = client.get("/api/dashboard").json()
        assert d["conversions"] == 2
        assert len(d["trend"]) == 14 and d["trend"][-1]["count"] == 2      # today, last bar
        assert all(set(p) == {"day", "count"} for p in d["trend"])
        assert d["by_direction"] == {"c2h": 2, "h2c": 0}
        assert set(d["lines"]) == {"RULE", "AI", "SYSTEM", "UNCONVERTED", "NOT_NEEDED"} and d["lines"]["RULE"] >= 2
        items = client.get("/api/history").json()["items"]
        assert {i["effective_mode"] for i in items} == {"rule_only"}
        assert all("coverage_percent" in i for i in items)


@pytest.fixture(scope="module")
def report():
    out = subprocess.run([shutil.which("node"), str(HARNESS), str(APP_JS), str(HISTORY_JS)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestHistoryScriptBehaviour:
    """Runs the real app.js + history.js in tests/js/history_harness.js."""

    def test_tiles_and_chart_state(self, report):
        assert report["tiles"] == ["5,052", "12", "87.4%", "1,234,567"]
        assert report["charts_state"] == "ready" and report["error_hidden"] is True

    def test_trend_chart_renders_every_day(self, report):
        assert report["trend_svg"] is True
        assert report["trend_bars"] == 14 and report["trend_paths"] == 9      # 9 non-zero days
        assert report["trend_tooltips"][5] == "2026-11-22: 9 conversions"
        assert report["trend_max_label"] == ["9"]
        assert report["trend_total"] == "Total in period: 45 conversions"

    def test_vendor_share_bar(self, report):
        segs = report["share_segments"]
        assert [s["key"] for s in segs] == ["c2h", "h2c"]
        assert segs[0]["title"].endswith("100 (76%)") and segs[1]["title"].endswith("31 (24%)")
        assert abs(sum(float(s["width"].rstrip("%")) for s in segs) - 100) < 1e-6
        assert report["share_legend"][0].endswith("100 (76%)")

    def test_provenance_distribution(self, report):
        assert [s["key"] for s in report["lines_segments"]] == ["RULE", "AI", "SYSTEM", "UNCONVERTED", "NOT_NEEDED"]
        assert report["lines_segments"][0]["title"] == "R: 900 (90%)"
        assert "bg-emerald-500" in report["lines_segments"][0]["cls"]
        assert [li["key"] for li in report["lines_legend"]] == ["RULE", "AI", "SYSTEM", "UNCONVERTED", "NOT_NEEDED"]
        assert report["lines_legend"][0]["text"] == "R900 (90%)"

    def test_mode_badges_distinct(self, report):
        modes = {r["mode"]["key"]: r["mode"] for r in report["rows"]}
        assert set(modes) == {"hybrid", "rule_only", "ai_only"}
        assert [modes[m]["text"] for m in ("hybrid", "rule_only", "ai_only")] == ["Hybrid", "Rule Only", "AI Only"]
        assert all("nm-chip" in m["cls"] and "dark:" in m["cls"] for m in modes.values())
        assert len({m["cls"] for m in modes.values()}) == 3
        assert "violet" in modes["hybrid"]["cls"] and "sky" in modes["rule_only"]["cls"] and "amber" in modes["ai_only"]["cls"]

    def test_coverage_colours(self, report):
        cov = {r["id"]: r["coverage"] for r in report["rows"]}
        assert cov["3"]["level"] == "high" and "text-emerald-700" in cov["3"]["cls"] and "dark:text-emerald-400" in cov["3"]["cls"]
        assert cov["2"]["level"] == "medium" and "text-amber-700" in cov["2"]["cls"]
        assert cov["1"]["level"] == "low" and "text-rose-700" in cov["1"]["cls"]

    def test_quick_deploy_action(self, report):
        for row in report["rows"]:
            links = row["links"]
            assert [l["text"] for l in links] == ["View", "Deploy", "Check HW", "Download .txt"]
            dep = links[1]
            assert dep["action"] == "deploy" and dep["href"] == f"/deploy?conversion={row['id']}"

    def test_reset_clears_search_and_filters(self, report):
        assert report["filtered_url"].startswith("/api/history?q=sw1&direction=c2h&mode=hybrid&kind=batch")
        assert report["filtered_export"] == "/api/history/export?q=sw1&direction=c2h&mode=hybrid&kind=batch"
        assert report["after_reset_values"] == ["", "", "", ""]
        assert report["after_reset_url"] == "/api/history?limit=20&offset=0"
        assert report["after_reset_export"] == "/api/history/export"
