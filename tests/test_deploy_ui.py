"""Configuration Deployment workspace: summary strip, 3-step bar, sample commands, log toolbar, history badges.

Every DOM id / data-* hook deploy.js relied on before stays in place; Simulation stays the default and
the deployment guardrails (filtered plan, confirmation, no stored credentials) are unchanged.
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
DEPLOY_JS = STATIC / "js" / "deploy.js"
APP_JS = STATIC / "js" / "app.js"
TEMPLATE = REPO / "frontend" / "templates" / "deploy.html"
HARNESS = REPO / "tests" / "js" / "deploy_harness.js"
OLD_IDS = ("deploy-root", "dep-src-history", "dep-conversion", "dep-src-text", "dep-vendor", "dep-text", "dep-plan",
           "dep-review", "dep-commands", "dep-cmd-count", "dep-removed-count", "dep-removed", "dep-ack-wrap", "dep-ack",
           "dep-ai-count", "dep-target", "dep-device", "dep-live", "dep-user", "dep-pass", "dep-lab", "dep-error",
           "dep-run", "dep-status", "dep-log-dl", "dep-log-q", "dep-log", "dep-history", "dep-confirm",
           "dep-confirm-sub", "dep-confirm-list", "dep-confirm-cancel", "dep-confirm-ok")
NEW_IDS = ("dep-summary", "dep-sum-total", "dep-sum-sim", "dep-sum-live", "dep-sum-devices", "dep-steps",
           "dep-sample", "dep-log-copy", "dep-log-clear", "dep-log-levels")
NEW_KEYS = ("dep_sum_total", "dep_sum_total_tip", "dep_sum_sim", "dep_sum_live", "dep_sum_devices",
            "dep_sum_devices_tip", "dep_steps_label", "dep_stepper_1", "dep_stepper_2", "dep_stepper_3",
            "dep_sample", "dep_sample_tip", "dep_log_copy", "dep_log_copy_tip", "dep_log_clear",
            "dep_log_clear_tip", "dep_log_no_match", "dep_log_levels", "dep_hist_conversion")
LEVELS = ("INFO", "SUCCESS", "WARNING", "ERROR", "COMMAND")


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _samples() -> dict[str, str]:
    js = DEPLOY_JS.read_text(encoding="utf-8")
    block = js[js.index("var SAMPLE_COMMANDS = {"):js.index("};", js.index("var SAMPLE_COMMANDS = {"))]
    out = {}
    for vendor, body in re.findall(r"(\w+): \[(.*?)\]", block, re.S):
        out[vendor] = "\n".join(json.loads("[" + body.strip().rstrip(",") + "]"))
    return out


class TestDeployMarkup:
    def test_existing_ids_preserved(self, client):
        html = client.get("/deploy?lang=en").text
        for id_ in OLD_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        assert 'data-preselect=""' in html and 'data-preselect-device=""' in html
        for lv in LEVELS:
            assert html.count(f'data-level="{lv}"') == 1, lv

    def test_new_ids_present(self, client):
        html = client.get("/deploy?lang=en").text
        for id_ in NEW_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        assert "data-dep-sample" in html

    def test_full_width_container(self, client):
        html = client.get("/deploy?lang=en").text
        root = re.search(r'<div class="([^"]*)" id="deploy-root"', html).group(1)
        assert "max-w-screen-2xl" in root and "max-w-7xl" not in root

    def test_summary_strip_has_four_cards_above_workspace(self, client):
        html = client.get("/deploy?lang=en").text
        strip = html[html.index('id="dep-summary"'):html.index("</dl>", html.index('id="dep-summary"'))]
        assert strip.count("<dt") == 4 and strip.count("<dd") == 4
        assert strip.count("dark:bg-slate-900") == 4 and "dark:text-slate-400" in strip
        assert html.index('id="dep-summary"') < html.index('id="dep-steps"') < html.index('id="dep-plan"')

    def test_three_step_indicator(self, client):
        html = client.get("/deploy?lang=en").text
        bar = html[html.index('id="dep-steps"'):html.index("</ol>", html.index('id="dep-steps"'))]
        states = re.findall(r'data-step="(\d)" data-state="(\w+)"', bar)
        assert states == [("1", "current"), ("2", "upcoming"), ("3", "upcoming")]
        assert bar.count('aria-current="step"') == 1
        assert "data-[state=current]:" in bar and "dark:data-[state=current]:" in bar and "data-[state=done]:" in bar
        for n in (1, 2, 3):
            assert htmllib.escape(UI[f"dep_stepper_{n}"]["en"], quote=False) in bar
        # the bar sits on top of the left (configuration) column, before step 1's card
        assert html.index('id="dep-steps"') < html.index('name="dep-src"')

    def test_sample_button_in_paste_mode(self, client):
        html = client.get("/deploy?lang=en").text
        text_panel = html[html.index('id="dep-src-text"'):html.index('id="dep-text"')]
        assert 'id="dep-sample"' in text_panel and 'id="dep-vendor"' in text_panel
        btn = re.search(r'<button id="dep-sample".*?</button>', html, re.S).group(0)
        assert 'type="button"' in btn and "dark:hover:bg-slate-800" in btn

    def test_log_toolbar(self, client):
        html = client.get("/deploy?lang=en").text
        head = html[html.index(UI["dep_log"]["en"]):html.index('id="dep-log-q"')]
        assert head.index('id="dep-log-copy"') < head.index('id="dep-log-clear"') < head.index('id="dep-log-dl"')
        levels = html[html.index('id="dep-log-levels"'):html.index("</div>", html.index('id="dep-log-levels"'))]
        assert "flex-nowrap" in levels and levels.count("whitespace-nowrap") == 5
        assert all(f'data-level="{lv}" checked' in levels for lv in LEVELS)
        assert "dark:has-[:checked]:" in levels

    def test_live_log_card_is_sticky_with_fixed_console(self, client):
        html = client.get("/deploy?lang=en").text
        grid = re.search(r'<div class="([^"]*)">\s*<section class="min-w-0 space-y-4 xl:col-span-3"', html).group(1)
        assert "items-start" in grid.split() and "xl:grid-cols-5" in grid.split()
        card = re.search(r'<section id="dep-log-card" class="([^"]*)"', html).group(1).split()
        # sticks with the 2-column (xl) layout, below the sticky 3.5rem header
        assert {"xl:sticky", "xl:top-20", "xl:col-span-2"} <= set(card)
        console = re.search(r'<div id="dep-log" class="([^"]*)"', html).group(1).split()
        assert "h-[360px]" in console and "xl:h-[460px]" in console and "overflow-y-auto" in console
        # no stretching: the console must not grow to fill a tall grid row
        assert "flex-1" not in console and not any(c.startswith(("min-h-", "xl:max-h-")) for c in console)

    def test_simulation_stays_default(self, client):
        html = client.get("/deploy?lang=en").text
        assert 'value="simulation" checked' in html
        assert 'value="live" checked' not in html and re.search(r'value="live"[^>]*checked', html) is None

    def test_credential_inputs_unchanged(self, client):
        html = client.get("/deploy?lang=en").text
        assert '<input id="dep-pass" type="password" autocomplete="new-password"' in html
        assert html.count('type="password"') == 1

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_labels_rendered_in_each_language(self, client, lang):
        html = client.get(f"/deploy?lang={lang}").text
        for key in ("dep_sum_total", "dep_sum_sim", "dep_sum_live", "dep_sum_devices", "dep_stepper_1",
                    "dep_stepper_2", "dep_stepper_3", "dep_sample", "dep_log_copy", "dep_log_clear"):
            assert htmllib.escape(UI[key][lang], quote=False) in html, key

    def test_asset_version(self, client):
        assert web.ASSET_VERSION == "0.6.11"
        assert "/static/js/deploy.js?v=0.6.11" in client.get("/deploy?lang=en").text


class TestPreselectHooks:
    def test_conversion_and_history_id(self, client):
        assert 'data-preselect="12"' in client.get("/deploy?conversion=12&lang=en").text
        assert 'data-preselect="9"' in client.get("/deploy?history_id=9&lang=en").text
        assert 'data-preselect=""' in client.get("/deploy?history_id=x&lang=en").text

    def test_device_id(self, client):
        assert 'data-preselect-device="4"' in client.get("/deploy?device_id=4&lang=en").text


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
        used = set(re.findall(r"\bT\.([a-z0-9_]+)", DEPLOY_JS.read_text(encoding="utf-8")))
        assert used <= set(ui_dict("en")), used - set(ui_dict("en"))


class TestSummaryApi:
    def test_summary_counts_whole_history(self, client):
        empty = client.get("/api/deployments").json()
        assert empty["items"] == [] and empty["summary"] == {"total": 0, "simulation": 0, "live": 0,
                                                              "success": 0, "failed": 0}
        for _ in range(2):
            res = client.post("/api/deploy/run", json={"vendor": "cisco_ios_xe", "commands": "vlan 10",
                                                       "mode": "simulation", "confirm": True})
            assert res.status_code == 200, res.text
        body = client.get("/api/deployments").json()
        assert len(body["items"]) == 2
        assert body["summary"]["total"] == 2 and body["summary"]["simulation"] == 2 and body["summary"]["live"] == 0


class TestSampleCommands:
    def test_samples_for_both_vendors(self):
        s = _samples()
        assert set(s) == {"cisco_ios_xe", "huawei_vrp"}
        assert "vlan 10" in s["cisco_ios_xe"] and " name USERS" in s["cisco_ios_xe"]
        assert "interface GigabitEthernet0/1" in s["cisco_ios_xe"] and " description Uplink" in s["cisco_ios_xe"]
        assert "interface GigabitEthernet0/0/1" in s["huawei_vrp"]

    @pytest.mark.parametrize("vendor", ["cisco_ios_xe", "huawei_vrp"])
    def test_sample_builds_a_clean_plan(self, client, vendor):
        res = client.post("/api/deploy/plan", json={"text": _samples()[vendor], "vendor": vendor})
        assert res.status_code == 200, res.text
        plan = res.json()
        assert plan["commands"] and plan["commands"][0] == "vlan 10"
        assert {r["reason"] for r in plan["removed"]} == {"comment", "terminator"}
        assert not plan["requires_review_ack"]
        assert not any(r["reason"] == "credential" for r in plan["removed"])

    def test_samples_contain_no_secrets(self):
        from backend.core.secret_stripper import contains_secret
        for text in _samples().values():
            assert not any(contains_secret(line) for line in text.splitlines())


@pytest.fixture(scope="module")
def report():
    out = subprocess.run([shutil.which("node"), str(HARNESS), str(APP_JS), str(DEPLOY_JS)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestDeployScriptBehaviour:
    """Runs the real app.js + deploy.js in tests/js/deploy_harness.js."""

    def test_summary_on_load_and_after_run(self, report):
        assert report["initial_summary"] == {"total": "2", "sim": "1", "live": "1", "devices": "2"}
        assert report["after_run_summary"] == {"total": "3", "sim": "2", "live": "1", "devices": "2"}
        assert report["after_run_history_len"] == 3

    def test_step_progression(self, report):
        assert report["initial_step"]["states"] == ["current", "upcoming", "upcoming"]
        assert report["after_plan_step"]["states"] == ["done", "current", "upcoming"]
        assert report["after_plan_step"]["aria"] == ["", "step", ""]
        assert report["after_vendor_change_step"] == "1"      # a changed source invalidates the shown plan
        assert report["after_device_step"]["states"] == ["done", "done", "current"]
        assert report["done_step"]["states"] == ["done", "done", "done"]

    def test_sample_loads_and_builds_plan(self, report):
        assert report["text_panel_visible"]
        assert report["sample_text"].splitlines()[2:6] == ["vlan 10", " name USERS", "interface GigabitEthernet0/1",
                                                           " description Uplink"]
        assert report["plan_body"]["vendor"] == "cisco_ios_xe" and report["plan_body"]["text"] == report["sample_text"]
        assert report["review_visible"] and report["commands"][0] == "vlan 10" and report["removed_count"] == "3"
        assert report["huawei_sample_first"][0].startswith("#") and report["huawei_sample_first"][2] == "vlan 10"

    def test_simulation_run_needs_confirmation_and_sends_no_credentials(self, report):
        assert report["simulation_default"] == "simulation"
        assert report["dialog_open"] and report["confirm_list"] == report["commands"]
        body = report["run_body"]
        assert body["mode"] == "simulation" and body["confirm"] is True and body["device_id"] == 1
        assert "password" not in body and "username" not in body
        assert report["sse_url"] == "/api/deploy/jobs/job-1/events"
        assert report["log_download"] == "/api/deployments/3/log.txt" and report["status_chip"] == "Success"

    def test_history_badges(self, report):
        live, sim = report["initial_history"]
        assert (live["mode"], live["status"]) == ("live", "failed")
        assert [c["text"] for c in live["chips"]] == ["Live push", "Failed"]
        assert "bg-rose-100" in live["chips"][0]["cls"] and "dark:bg-rose-500/15" in live["chips"][0]["cls"]
        assert [c["text"] for c in sim["chips"]] == ["Simulation", "Success"]
        assert "bg-sky-100" in sim["chips"][0]["cls"] and "bg-emerald-100" in sim["chips"][1]["cls"]
        assert all(c["cls"].startswith("nm-chip ") for row in (live, sim) for c in row["chips"])
        assert live["links"] == ["/history/5", "/api/deployments/2/log.txt"]
        assert sim["links"] == ["/api/deployments/1/log.txt"]

    def test_log_filters_copy_and_clear(self, report):
        assert report["log_rows"] == 4 and report["filtered_rows"] == 3
        assert report["clipboard"] == "09:00:00 INFO Simulation started\n09:00:02 WARNING Lab only\n09:00:03 SUCCESS Done"
        assert report["copy_button_text"] == "Copied"
        assert report["no_match_log"] == ["NO_MATCH"] and report["clipboard_when_nothing_shown"] is None
        assert report["cleared_log"] == ["EMPTY"]
