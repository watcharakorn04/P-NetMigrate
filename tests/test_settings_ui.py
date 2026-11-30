"""System Settings & API Health workspace: full width, summary strip, Copy JSON / diagnostics, tier filter.

Every DOM id / data-* attribute the page had before stays in place and the API key is never exposed.
"""

from __future__ import annotations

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
from backend.routes.settings_page import COVERAGE_GROUPS, coverage_matrix, coverage_summary

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "frontend" / "static"
TEMPLATE = REPO / "frontend" / "templates" / "settings.html"
SET_JS = STATIC / "js" / "settings.js"
APP_JS = STATIC / "js" / "app.js"
HARNESS = REPO / "tests" / "js" / "settings_harness.js"
API_KEY = "sk-test-NeverLeakThisKey"

OLD_IDS = ("masked-key", "set-health-state", "set-health-refresh", "set-health-json", "set-health-ms")
OLD_DATA = ('data-lang-link="th"', 'data-lang-link="en"')
NEW_IDS = ("set-summary", "set-sum-ai", "set-sum-model", "set-sum-latency", "set-sum-coverage", "set-sum-storage",
           "set-health-copy", "set-diag-copy", "set-diag-data", "set-tier-filter", "set-coverage-rows")
NEW_KEYS = ("set_sum_ai", "set_sum_ai_tip", "set_sum_ai_ready", "set_sum_ai_offline", "set_sum_latency",
            "set_sum_latency_tip", "set_sum_coverage", "set_sum_coverage_tip", "set_sum_coverage_groups",
            "set_sum_storage", "set_sum_storage_tip", "set_sum_rows", "set_copy_json", "set_copy_json_tip",
            "set_copy_diag", "set_copy_diag_tip", "set_filter_label", "set_filter_all")


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key=API_KEY, _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _page(client, lang="en") -> str:
    resp = client.get(f"/settings?lang={lang}")
    assert resp.status_code == 200
    return resp.text


def _content(html: str) -> str:
    return html[html.index("<main"):] if "<main" in html else html


class TestSettingsMarkup:
    def test_full_width_container(self, client):
        html = _page(client)
        assert '<div class="mx-auto max-w-screen-2xl space-y-6">' in html
        assert "max-w-7xl" not in TEMPLATE.read_text(encoding="utf-8")

    def test_existing_ids_and_data_attributes_preserved(self, client):
        html = _page(client)
        for id_ in OLD_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        for attr in OLD_DATA:
            assert attr in html
        for _, key, *_ in COVERAGE_GROUPS:
            assert html.count(f'data-coverage-row="{key}"') == 1, key

    def test_new_ids_unique(self, client):
        html = _page(client)
        for id_ in NEW_IDS:
            assert html.count(f'id="{id_}"') == 1, id_

    def test_summary_strip_has_four_cards(self, client):
        html = _page(client)
        strip = html[html.index('id="set-summary"'):html.index("</dl>", html.index('id="set-summary"'))]
        assert strip.count("<dt") == 4
        assert "lg:grid-cols-4" in html[html.index('id="set-summary"') - 200:html.index('id="set-summary"') + 200]
        for label in ("AI Engine", "Health Latency", "Rule Coverage", "Database Storage"):
            assert label in strip, label
        assert "dark:bg-slate-900" in strip and "dark:text-" in strip

    def test_ai_card_ready_with_model(self, client):
        html = _page(client)
        m = re.search(r'id="set-sum-ai" data-ai-ready="(\w+)"[^>]*>([^<]+)<', html)
        assert m and m.group(1) == "true" and m.group(2) == "AI Ready"
        assert re.search(r'id="set-sum-model"[^>]*>gpt-4o-mini<', html)

    def test_ai_card_offline_without_key(self, client):
        app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
        html = _page(client, "th")
        m = re.search(r'id="set-sum-ai" data-ai-ready="(\w+)"[^>]*>([^<]+)<', html)
        assert m and m.group(1) == "false" and m.group(2) == "ออฟไลน์"

    def test_coverage_and_storage_values(self, client):
        rows = coverage_matrix()
        summary = coverage_summary(rows)
        assert summary["overall"] == 100.0 and summary["groups"] == len(COVERAGE_GROUPS)
        assert summary["per_tier"] == {t: sum(1 for r in rows if r["tier"] == t) for t in (1, 2, 3)}
        assert sum(summary["per_tier"].values()) == len(rows)
        html = _page(client)
        assert re.search(r'id="set-sum-coverage"[^>]*>100%<', html)
        assert re.search(r'id="set-sum-storage"[^>]*>0<', html)   # fresh per-test database

    def test_storage_total_counts_all_three_tables(self, client):
        client.post("/api/devices", json={"name": "SW1", "ip": "192.0.2.10", "vendor": "cisco_ios_xe"})
        html = _page(client)
        assert re.search(r'id="set-sum-storage"[^>]*>1<', html)

    def test_latency_card_starts_empty(self, client):
        assert re.search(r'id="set-sum-latency"[^>]*>—<', _page(client))

    def test_copy_json_button_next_to_refresh(self, client):
        html = _page(client)
        refresh = html.index('id="set-health-refresh"')
        copy = html.index('id="set-health-copy"')
        assert refresh < copy < html.index('href="/api/health"')
        assert re.search(r'id="set-health-copy"[^>]*>Copy JSON<', html)
        assert re.search(r'id="set-diag-copy"[^>]*>Copy diagnostics<', html)

    def test_tier_badges_colour_coded(self, client):
        html = _page(client)
        badges = dict(re.findall(r'data-tier-badge="(\d)" class="nm-chip ([^"]+)"', html))
        assert set(badges) == {"1", "2", "3"}
        assert "emerald" in badges["1"] and "sky" in badges["2"] and "amber" in badges["3"]
        assert all("dark:" in c for c in badges.values())
        for tier, key in ((r["tier"], r["key"]) for r in coverage_matrix()):
            assert f'data-coverage-row="{key}" data-tier="{tier}"' in html

    def test_tier_filter_pills(self, client):
        html = _page(client)
        pills = re.findall(r'data-tier-filter="(\w+)" aria-pressed="(\w+)"', html)
        assert pills == [("all", "true"), ("1", "false"), ("2", "false"), ("3", "false")]
        assert "aria-pressed:bg-teal-600" in html and "dark:aria-pressed:bg-teal-500" in html

    def test_script_moved_to_static_file(self, client):
        html = _page(client)
        assert f"/static/js/settings.js?v={web.ASSET_VERSION}" in html
        assert "set-health-refresh\").addEventListener" not in html


class TestSecurity:
    def test_api_key_never_on_page(self, client):
        for lang in ("en", "th"):
            html = _page(client, lang)
            assert API_KEY not in html and "NeverLeak" not in html
            assert "••••••••sKey" in html   # masked form still shown in the LLM card

    def test_diagnostics_blob_has_no_key(self, client):
        html = _page(client)
        raw = re.search(r'<script type="application/json" id="set-diag-data">(.*?)</script>', html, re.S).group(1)
        data = json.loads(raw)
        assert data["llm_api_key_configured"] is True
        assert "sKey" not in raw and "llm_api_key" not in data and "masked_key" not in data
        assert data["storage_rows"] == {"conversions": 0, "devices": 0, "deployments": 0}

    def test_script_never_touches_the_key(self):
        js = SET_JS.read_text(encoding="utf-8")
        assert "masked-key" not in js and "llm_api_key\"" not in js and "LLM_API_KEY" not in js


class TestI18n:
    def test_new_keys_both_languages(self):
        for key in NEW_KEYS:
            assert key in UI, key
            assert UI[key]["th"].strip() and UI[key]["en"].strip(), key
            assert UI[key]["th"] != key and UI[key]["en"] != key

    def test_js_strings_reach_the_browser(self):
        js = SET_JS.read_text(encoding="utf-8")
        for lang in ("en", "th"):
            d = ui_dict(lang)
            for key in set(re.findall(r"\bT\.(\w+)", js)):
                assert key in d, key

    def test_thai_page_translated(self, client):
        html = _page(client, "th")
        for th in ("เอนจิน AI", "เวลาตอบสนอง Health", "ความครอบคลุมของกฎ", "ข้อมูลในฐานข้อมูล", "คัดลอก JSON", "ทั้งหมด"):
            assert th in html, th


class TestAssetVersion:
    def test_bumped(self, client):
        assert web.ASSET_VERSION == "0.6.11"
        assert "/static/js/settings.js?v=0.6.11" in client.get("/settings?lang=en").text


@pytest.fixture(scope="module")
def report():
    out = subprocess.run([shutil.which("node"), str(HARNESS), str(APP_JS), str(SET_JS)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestSettingsScriptBehaviour:
    """Runs the real app.js + settings.js in tests/js/settings_harness.js."""

    def test_latency_and_ai_card_from_health(self, report):
        assert report["latency"].endswith(" ms") and report["latency"] == report["health_ms"]
        assert report["ai"] == {"text": "AI Ready", "ready": "true", "model": "gpt-4o-mini", "emerald": True}

    def test_copy_json_is_formatted_health_payload(self, report):
        assert report["copied_json"] == report["health_json"]
        assert json.loads(report["copied_json"])["status"] == "ok"
        assert "\n  " in report["copied_json"]
        assert report["copy_button_text"] == "Copied"

    def test_copy_diagnostics(self, report):
        diag = report["copied_diag"]
        assert diag.startswith("NetMigrate diagnostics\n")
        data = json.loads(diag.split("\n", 1)[1])
        assert data["version"] == "0.6.11" and data["health"]["status"] == "ok"
        assert data["storage_rows"]["conversions"] == 2 and data["health_latency"].endswith(" ms")

    def test_tier_filter(self, report):
        f = report["filters"]
        assert f["1"] == {"visible": ["cov_system", "cov_ospf"], "pressed": ["1"]}
        assert f["2"] == {"visible": ["cov_rip"], "pressed": ["2"]}
        assert f["3"] == {"visible": ["cov_bgp", "cov_acl"], "pressed": ["3"]}
        assert f["all"]["visible"] == ["cov_system", "cov_ospf", "cov_rip", "cov_bgp", "cov_acl"]
        assert f["all"]["pressed"] == ["all"]

    def test_offline_refresh(self, report):
        assert report["offline_ai"] == {"text": "Offline", "ready": "false", "model": "None", "emerald": False}
        assert report["offline_latency"] == "—"
        assert report["offline_state"] == "Server unreachable"
