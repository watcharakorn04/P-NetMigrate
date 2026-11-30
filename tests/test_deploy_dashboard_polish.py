"""v0.6.14 Configuration Deployment & Dashboard polish.

Deployment: selected-source summary + pre-push safety card under the step panels, a terminal status bar
(state indicator + client-side Download .log) on the Live log, and an All / Simulation / Live filter on the
deployment history. Dashboard: thousand-separated KPIs, equal-height chart cards, dashed gridlines,
truncated single-line FILE / HOSTNAME cells and a Check HW pipeline link.

Every existing DOM id / data-* hook stays, the sidebar has no count badges, Simulation stays the default,
and the summary card only shows counts (never command text or credentials).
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
STATIC = REPO / "frontend" / "static" / "js"
APP_JS, DEPLOY_JS, HISTORY_JS = STATIC / "app.js", STATIC / "deploy.js", STATIC / "history.js"
DEPLOY_HARNESS = REPO / "tests" / "js" / "deploy_harness.js"
HISTORY_HARNESS = REPO / "tests" / "js" / "history_harness.js"

DEPLOY_OLD_IDS = (
    "deploy-root", "dep-summary", "dep-sum-total", "dep-sum-sim", "dep-sum-live", "dep-sum-devices", "dep-steps",
    "dep-src-history", "dep-conversion", "dep-src-text", "dep-vendor", "dep-sample", "dep-text", "dep-plan",
    "dep-review", "dep-commands", "dep-cmd-count", "dep-removed-count", "dep-removed", "dep-ack-wrap", "dep-ack",
    "dep-ai-count", "dep-target", "dep-device", "dep-live", "dep-user", "dep-pass", "dep-lab", "dep-error",
    "dep-run", "dep-log-card", "dep-status", "dep-log-copy", "dep-log-clear", "dep-log-dl", "dep-log-q",
    "dep-log-levels", "dep-log", "dep-history", "dep-confirm", "dep-confirm-sub", "dep-confirm-list",
    "dep-confirm-cancel", "dep-confirm-ok",
)
DEPLOY_NEW_IDS = (
    "dep-src-card", "dep-srcsum-empty", "dep-srcsum", "dep-srcsum-source", "dep-srcsum-vendor",
    "dep-srcsum-commands", "dep-srcsum-removed", "dep-srcsum-ai", "dep-guard-rules", "dep-term-bar",
    "dep-term-dot", "dep-term-state", "dep-term-lines", "dep-log-save", "dep-hist-filter",
)
HISTORY_OLD_IDS = (
    "history-root", "d-conversions", "d-review", "d-coverage", "d-secrets", "d-charts", "d-trend", "d-trend-total",
    "d-share", "d-lines-bar", "d-lines", "d-chart-error", "h-q", "h-direction", "h-mode", "h-kind", "h-export",
    "h-reset", "h-rows", "h-count", "h-prev", "h-next",
)
NEW_KEYS = (
    "dep_srcsum_title", "dep_srcsum_empty", "dep_srcsum_source", "dep_srcsum_vendor", "dep_srcsum_commands",
    "dep_srcsum_removed", "dep_srcsum_ai", "dep_guard_rules_title", "dep_guard_rule_1", "dep_guard_rule_2",
    "dep_guard_rule_3", "dep_guard_rule_4", "dep_term_ready", "dep_term_live", "dep_term_running",
    "dep_term_done", "dep_term_failed", "dep_term_lines", "dep_log_save", "dep_log_save_tip",
    "dep_hist_filter_label", "dep_hist_filter_all", "dep_hist_filter_sim", "dep_hist_filter_live",
    "dep_hist_filter_empty", "history_check_hw", "history_check_hw_tip",
)


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _classes(html: str, id_: str) -> list[str]:
    return re.search(rf'id="{id_}"[^>]*class="([^"]*)"', html).group(1).split()


# --------------------------------------------------------------------------- Deployment markup
class TestDeploySourceCard:
    def test_ids_preserved_and_unique(self, client):
        html = client.get("/deploy?lang=en").text
        for id_ in DEPLOY_OLD_IDS + DEPLOY_NEW_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        assert 'data-preselect=""' in html and 'data-preselect-device=""' in html and "data-dep-sample" in html

    def test_card_sits_in_left_column_after_the_step_panels(self, client):
        html = client.get("/deploy?lang=en").text
        left = html[html.index('<section class="min-w-0 space-y-4 xl:col-span-3"'):html.index('id="dep-log-card"')]
        assert left.index('id="dep-target"') < left.index('id="dep-src-card"')
        card = html[html.index('id="dep-src-card"'):html.index('id="dep-log-card"')]
        assert 'data-state="empty"' in card and "nm-card" in card
        assert "hidden" in _classes(html, "dep-srcsum") and "hidden" not in _classes(html, "dep-srcsum-empty")
        assert "dark:text-emerald-400" in card and "dark:text-amber-400" in card and "dark:border-slate-800" in card

    def test_four_safety_rules(self, client):
        html = client.get("/deploy?lang=en").text
        rules = html[html.index('id="dep-guard-rules"'):html.index("</ul>", html.index('id="dep-guard-rules"'))]
        assert re.findall(r'data-guard-rule="(\d)"', rules) == ["1", "2", "3", "4"]
        for n in range(1, 5):
            assert htmllib.escape(UI[f"dep_guard_rule_{n}"]["en"], quote=False) in rules

    def test_card_never_shows_command_text(self):
        js = DEPLOY_JS.read_text(encoding="utf-8")
        body = js[js.index("function renderSourceSummary"):js.index("function renderTerm")]
        assert "p.commands.join" not in body and "p.removed.forEach" not in body and "password" not in body
        assert "String(p.commands.length)" in body and "String(p.removed.length)" in body


class TestDeployTerminalBar:
    def test_bar_between_filters_and_console(self, client):
        html = client.get("/deploy?lang=en").text
        assert html.index('id="dep-log-q"') < html.index('id="dep-term-bar"') < html.index('id="dep-log"')
        bar = html[html.index('id="dep-term-bar"'):html.index('id="dep-log"')]
        assert 'data-state="ready"' in bar and UI["dep_term_ready"]["en"] in bar
        btn = re.search(r'<button id="dep-log-save".*?</button>', html, re.S).group(0)
        assert 'type="button"' in btn and " disabled " in btn and UI["dep_log_save"]["en"] in btn
        # the console keeps its fixed heights (no stretching)
        console = _classes(html, "dep-log")
        assert "h-[360px]" in console and "xl:h-[460px]" in console and "flex-1" not in console

    def test_server_log_link_kept(self, client):
        html = client.get("/deploy?lang=en").text
        assert 'id="dep-log-dl"' in html and html.index('id="dep-log-dl"') < html.index('id="dep-term-bar"')

    def test_simulation_default_unchanged(self, client):
        html = client.get("/deploy?lang=en").text
        assert 'value="simulation" checked' in html and re.search(r'value="live"[^>]*checked', html) is None
        assert html.count('type="password"') == 1


class TestDeployHistoryFilter:
    def test_three_filter_buttons_in_history_header(self, client):
        html = client.get("/deploy?lang=en").text
        head = html[html.index(UI["dep_history"]["en"]):html.index('id="dep-history"')]
        group = head[head.index('id="dep-hist-filter"'):]
        assert 'role="group"' in head
        assert re.findall(r'data-hist-filter="(\w+)" aria-pressed="(\w+)"', group) == [
            ("all", "true"), ("simulation", "false"), ("live", "false")]
        assert "aria-pressed:bg-white" in group and "dark:aria-pressed:bg-slate-900" in group
        for key in ("dep_hist_filter_all", "dep_hist_filter_sim", "dep_hist_filter_live"):
            assert UI[key]["en"] in group


# --------------------------------------------------------------------------- Dashboard markup
class TestDashboardMarkup:
    def test_ids_preserved(self, client):
        html = client.get("/history?lang=en").text
        for id_ in HISTORY_OLD_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        assert re.search(r'id="d-charts"[^>]*data-state="loading"', html)

    def test_equal_height_chart_cards(self, client):
        html = client.get("/history?lang=en").text
        assert "items-stretch" in _classes(html, "d-charts")
        trend_card = _classes(html, "d-trend-card")
        assert {"nm-card", "flex", "flex-col", "lg:col-span-2"} <= set(trend_card)
        assert {"nm-card", "flex", "flex-col"} <= set(_classes(html, "d-side-card"))
        trend = _classes(html, "d-trend")
        assert {"h-48", "min-h-[12rem]", "w-full", "flex-1"} <= set(trend)

    def test_check_hw_route_accepts_conversion(self, client):
        assert 'data-preselect="7"' in client.get("/hardware?conversion=7&lang=en").text

    def test_script_formats_and_links(self):
        js = HISTORY_JS.read_text(encoding="utf-8")
        assert 'toLocaleString("en-US")' in js
        assert '"/hardware?conversion=" + encodeURIComponent(r.id)' in js
        assert 'setAttribute("data-action", "check-hw")' in js
        assert '"stroke-dasharray"' in js


class TestSidebarHasNoBadges:
    @pytest.mark.parametrize("path", ["/deploy", "/history"])
    def test_no_count_badges(self, client, path):
        html = client.get(f"{path}?lang=en").text
        nav = re.search(r"<nav[^>]*>(.*?)</nav>", html, re.S).group(1)
        assert not re.search(r"rounded-full[^\"]*\"[^>]*>\s*\d+\s*<", nav)
        assert "data-count" not in nav and "badge" not in nav.lower()


# --------------------------------------------------------------------------- i18n + version
class TestI18n:
    def test_new_keys_bilingual(self):
        for key in NEW_KEYS:
            assert UI[key]["en"].strip() and UI[key]["th"].strip() and UI[key]["en"] != UI[key]["th"], key

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_keys_reach_the_browser(self, lang):
        d = ui_dict(lang)
        for key in NEW_KEYS:
            assert d[key] == UI[key][lang]

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_deploy_labels_rendered(self, client, lang):
        html = client.get(f"/deploy?lang={lang}").text
        for key in ("dep_srcsum_title", "dep_guard_rules_title", "dep_term_ready", "dep_log_save",
                    "dep_hist_filter_all", "dep_hist_filter_sim", "dep_hist_filter_live", "dep_srcsum_empty"):
            assert htmllib.escape(UI[key][lang], quote=False) in html, key

    def test_every_js_key_is_defined(self):
        keys = set(ui_dict("en"))
        for path in (DEPLOY_JS, HISTORY_JS):
            used = set(re.findall(r"\bT\.([a-z0-9_]+)", path.read_text(encoding="utf-8")))
            used |= set(re.findall(r'"(dep_term_[a-z]+)"', path.read_text(encoding="utf-8")))
            assert used <= keys, used - keys

    def test_asset_version(self, client):
        assert web.ASSET_VERSION == "0.6.15"
        assert "/static/js/deploy.js?v=0.6.15" in client.get("/deploy?lang=en").text
        assert "/static/js/history.js?v=0.6.15" in client.get("/history?lang=en").text


# --------------------------------------------------------------------------- behaviour (Node harnesses)
def _run(harness: Path, page_js: Path) -> dict:
    out = subprocess.run([shutil.which("node"), str(harness), str(APP_JS), str(page_js)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def dep():
    return _run(DEPLOY_HARNESS, DEPLOY_JS)


@pytest.fixture(scope="module")
def hist():
    return _run(HISTORY_HARNESS, HISTORY_JS)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestDeployBehaviour:
    def test_source_summary_follows_the_plan(self, dep):
        assert dep["initial_src_summary"]["state"] == "empty"
        assert dep["initial_src_summary"]["list_hidden"] and not dep["initial_src_summary"]["empty_hidden"]
        s = dep["after_plan_src_summary"]
        assert s["state"] == "ready" and s["empty_hidden"] and not s["list_hidden"]
        assert (s["source"], s["vendor"], s["commands"], s["removed"], s["ai"]) == (
            "Paste commands", "Cisco IOS-XE", "6", "3", "0")
        assert dep["after_vendor_change_src_state"] == "empty"     # a changed source invalidates the summary

    def test_terminal_states(self, dep):
        assert dep["initial_term"]["state"] == "ready" and dep["initial_term"]["text"] == "simulation-ready"
        assert dep["initial_term"]["save_disabled"] is True and dep["downloads_when_empty"] == 0
        assert dep["running_term"]["state"] == "running" and "animate-pulse" in dep["running_term"]["dot"]
        assert dep["done_term"] == {"state": "done", "text": "finished", "lines": "4",
                                    "dot": "h-2 w-2 shrink-0 rounded-full bg-emerald-400", "save_disabled": False}
        assert dep["cleared_term"]["state"] == "ready" and dep["cleared_term"]["save_disabled"] is True
        assert dep["failed_term"]["state"] == "failed" and "bg-rose-500" in dep["failed_term"]["dot"]

    def test_download_log(self, dep):
        d = dep["download"]
        assert d["name"] == "netmigrate-deploy-20261130090000.log"
        assert d["text"].splitlines() == [
            "2026-11-30T09:00:00+00:00 INFO Simulation started", "2026-11-30T09:00:01+00:00 COMMAND vlan 10",
            "2026-11-30T09:00:02+00:00 WARNING Lab only", "2026-11-30T09:00:03+00:00 SUCCESS Done"]
        assert "should-not-be-sent" not in d["text"]

    def test_history_filter(self, dep):
        assert dep["filter_live"]["modes"] == ["live"] and dep["filter_live"]["pressed"] == ["false", "false", "true"]
        assert dep["filter_sim"]["modes"] == ["simulation", "simulation"]
        assert dep["filter_sim"]["pressed"] == ["false", "true", "false"]
        assert dep["filter_all"]["modes"] == ["simulation", "live", "simulation"]
        assert dep["filter_all"]["pressed"] == ["true", "false", "false"]
        assert dep["filter_live_none"] == ["NO_MODE_MATCH"]


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestDashboardBehaviour:
    def test_kpis_thousand_separated(self, hist):
        assert hist["tiles"] == ["5,052", "12", "87.4%", "1,234,567"]

    def test_dashed_gridlines_and_rounded_bars(self, hist):
        assert hist["grid"] == [{"f": "0", "dash": None}, {"f": "0.5", "dash": "3 4"}, {"f": "1", "dash": "3 4"}]
        assert hist["bar_path"].count("Q") == 2 and hist["bar_path"].endswith("Z")

    def test_uniform_truncated_name_cells(self, hist):
        long_name = "core-distribution-switch-building-a-floor-3-rack-12-backup-2026.cfg"
        for row in hist["rows"]:
            assert "max-w-[16rem]" in row["name"]["cls"]
            assert all("truncate" in line["cls"] and line["title"] == line["text"] for line in row["name"]["lines"])
            assert "flex-nowrap" in row["prov_cls"]
        row1 = next(r for r in hist["rows"] if r["id"] == "1")
        assert row1["name"]["lines"][0]["title"] == long_name

    def test_check_hw_link(self, hist):
        for row in hist["rows"]:
            hw = next(l for l in row["links"] if l["action"] == "check-hw")
            assert hw["text"] == "Check HW" and hw["href"] == f"/hardware?conversion={row['id']}"
            assert hw["title"] == "HW tip"
            assert [l["text"] for l in row["links"]] == ["View", "Deploy", "Check HW", "Download .txt"]
