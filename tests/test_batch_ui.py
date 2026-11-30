"""Batch File Conversion workspace: mode cards, Load sample batch, summary strip, per-file preview.

The page shares the Single Conversion design language (mode cards, control header) while every
DOM id batch.js already relied on stays in place.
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

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "frontend" / "static"
BATCH_JS = STATIC / "js" / "batch.js"
APP_JS = STATIC / "js" / "app.js"
HARNESS = REPO / "tests" / "js" / "batch_harness.js"
SAMPLES = ("sw-access-01.cfg", "core-rtr-01.txt", "huawei-dist-01.cfg")
NEW_KEYS = (
    "batch_sample", "batch_sample_tip", "batch_sample_failed",
    "batch_sum_files", "batch_sum_files_tip", "batch_sum_coverage", "batch_sum_coverage_tip",
    "batch_sum_ai", "batch_sum_ai_tip", "batch_sum_secrets", "batch_sum_secrets_tip",
    "batch_sum_attention", "batch_sum_attention_tip",
    "batch_preview", "batch_preview_hide", "batch_preview_tip", "batch_preview_loading",
)


def _client(api_key: str = "") -> TestClient:
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key=api_key, _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    return TestClient(app)


@pytest.fixture
def client():
    yield _client()
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


@pytest.fixture
def client_with_key():
    yield _client("test-key")
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


class TestBatchPageMarkup:
    def test_existing_ids_preserved(self, client):
        html = client.get("/batch?lang=en").text
        for id_ in ("dropzone", "batch-files", "batch-direction", "batch-mode", "batch-start", "batch-clear",
                    "batch-error", "batch-progress-text", "batch-download", "batch-bar", "batch-rows", "batch-empty"):
            assert html.count(f'id="{id_}"') == 1, id_

    def test_new_ids_present(self, client):
        html = client.get("/batch?lang=en").text
        for id_ in ("batch-sample", "batch-summary", "batch-sum-files", "batch-sum-bar", "batch-sum-coverage",
                    "batch-sum-ai", "batch-sum-secrets", "batch-sum-attention"):
            assert html.count(f'id="{id_}"') == 1, id_
        assert "data-batch-sample" in html

    def test_three_mode_cards_with_hidden_select(self, client):
        html = client.get("/batch?lang=en").text
        assert html.count("data-mode-card=") == 3
        for m in ("hybrid", "rule_only", "ai_only"):
            assert f'data-mode-card="{m}"' in html
        assert html.count('name="batch-mode-card"') == 3
        select = re.search(r'<select id="batch-mode"[^>]*>', html).group(0)
        assert 'class="hidden"' in select and 'aria-hidden="true"' in select
        assert "has-[:checked]:border-teal-500" in html and "dark:has-[:checked]:bg-teal-500/10" in html

    def test_no_key_preselects_rule_only_and_disables_ai_cards(self, client):
        html = client.get("/batch?lang=en").text
        assert re.search(r'name="batch-mode-card" value="rule_only" class="sr-only"\s+checked', html)
        for m in ("hybrid", "ai_only"):
            assert re.search(rf'name="batch-mode-card" value="{m}" class="sr-only" disabled', html), m
        assert re.search(r'<option value="rule_only"\s+selected', html)

    def test_with_key_hybrid_is_default(self, client_with_key):
        html = client_with_key.get("/batch?lang=en").text
        assert re.search(r'name="batch-mode-card" value="hybrid" class="sr-only"\s+checked', html)
        assert re.search(r'<option value="hybrid"\s+selected', html)
        assert 'value="ai_only" class="sr-only" disabled' not in html

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_labels_rendered_in_each_language(self, client, lang):
        html = client.get(f"/batch?lang={lang}").text
        for key in ("batch_sample", "batch_sum_files", "batch_sum_coverage", "batch_sum_ai",
                    "batch_sum_secrets", "batch_sum_attention", "mode_hybrid", "mode_rule_only", "mode_ai_only"):
            assert UI[key][lang] in html, key

    def test_dark_variants_on_new_elements(self, client):
        html = client.get("/batch?lang=en").text
        summary = html[html.index('id="batch-summary"'):html.index("</dl>", html.index('id="batch-summary"'))]
        assert "dark:bg-slate-800/60" in summary and "dark:text-slate-400" in summary
        sample = re.search(r'<button id="batch-sample".*?</button>', html, re.S).group(0)
        assert "dark:hover:bg-slate-800" in sample

    def test_summary_strip_sits_above_queue_table(self, client):
        html = client.get("/batch?lang=en").text
        assert html.index('id="batch-bar"') < html.index('id="batch-summary"') < html.index('id="batch-rows"')

    def test_asset_version_bumped(self, client):
        assert web.ASSET_VERSION == "0.6.19"
        assert "/static/js/batch.js?v=0.6.19" in client.get("/batch?lang=en").text


class TestI18n:
    def test_new_keys_bilingual(self):
        for key in NEW_KEYS:
            assert UI[key]["en"].strip() and UI[key]["th"].strip(), key
            assert UI[key]["en"] != UI[key]["th"] or key == "batch_sum_secrets", key

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_keys_reach_the_browser(self, lang):
        d = ui_dict(lang)
        for key in NEW_KEYS:
            assert d[key] == UI[key][lang]

    def test_every_js_key_is_defined(self):
        js = BATCH_JS.read_text(encoding="utf-8")
        used = set(re.findall(r"\bT\.([a-z0-9_]+)", js))
        known = set(ui_dict("en"))
        assert used <= known, used - known


class TestSampleBatch:
    def test_js_queues_the_three_samples(self):
        js = BATCH_JS.read_text(encoding="utf-8")
        for name in SAMPLES:
            assert f'"{name}"' in js
        assert "/static/samples/batch/" in js and "new File(" in js

    def test_samples_are_served_and_fictional(self, client):
        for name in SAMPLES:
            res = client.get(f"/static/samples/batch/{name}")
            assert res.status_code == 200 and len(res.text.splitlines()) > 20, name
            assert "fictional lab values" in res.text.splitlines()[0]

    def test_samples_convert_with_auto_detection(self, client):
        expected = {"sw-access-01.cfg": "c2h", "core-rtr-01.txt": "c2h", "huawei-dist-01.cfg": "h2c"}
        batch_id = None
        for name in SAMPLES:
            data = {"direction": "auto", "mode": "rule_only", "lang": "en"}
            if batch_id:
                data["batch_id"] = batch_id
            body = client.post("/api/batch/convert", data=data,
                               files={"files": (name, client.get(f"/static/samples/batch/{name}").content)}).json()
            batch_id = body["batch_id"]
            row = body["rows"][0]
            assert row["status"] in ("done", "review"), name
            assert row["direction"] == expected[name]
            assert row["secret_stripped_count"] >= 1  # demo-only credential line is stripped
            rec = client.get(f"/api/history/{row['history_id']}?lang=en").json()
            assert rec["lines"] and "DEMO-ONLY" not in rec["output_text"]
        assert client.get(f"/api/batch/{batch_id}/download").status_code == 200


@pytest.fixture(scope="module")
def report():
    out = subprocess.run([shutil.which("node"), str(HARNESS), str(APP_JS), str(BATCH_JS)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestBatchScriptBehaviour:
    """Runs the real app.js + batch.js in tests/js/batch_harness.js."""

    def test_mode_cards_drive_hidden_select(self, report):
        assert report["initial_mode"] == "hybrid"
        assert report["mode_after_rule_card"] == "rule_only"
        assert report["mode_after_disabled_card"] == "rule_only"

    def test_load_sample_batch_queues_three_files(self, report):
        assert report["sample_fetches"] == [f"/static/samples/batch/{n}" for n in SAMPLES]
        for name in SAMPLES:
            assert name in report["queued_text"]
        assert report["start_enabled"] and report["error"] == ""

    def test_queue_posts_each_sample_with_selected_mode(self, report):
        assert [p["file"] for p in report["posted"]] == list(SAMPLES)
        assert {p["mode"] for p in report["posted"]} == {"rule_only"}
        assert {p["direction"] for p in report["posted"]} == {"auto"}

    def test_summary_strip_totals(self, report):
        assert report["summary"] == {"files": "3 / 3", "coverage": "90%", "ai": "5", "secrets": "4",
                                     "attention": "1", "bar": "100%"}

    def test_preview_shows_badges_and_copies_output(self, report):
        assert report["preview_buttons"] == 3
        assert report["preview_open"] and report["preview_expanded"] == "true"
        text = report["preview_text"]
        assert "2 lines" in text and "hostname SW-ACCESS-01" in text
        assert "Rule-based" in text and "AI-generated (Review Required)" in text and "Copy" in text
        assert report["clipboard"] == ["hostname SW-ACCESS-01\nvlan 10\n"]

    def test_preview_is_fetched_once_and_toggles_closed(self, report):
        assert report["history_fetches"] == 1
        assert report["preview_closed"] and report["history_fetches_after_close"] == 1

    def test_view_opens_history_in_new_tab(self, report):
        assert [v["href"] for v in report["view_links"]] == ["/history/1", "/history/2", "/history/3"]
        assert all(v["target"] == "_blank" and v["rel"] == "noopener" for v in report["view_links"])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestBatchQueuePersistence:
    """Back from another page: batch.js re-runs on a fresh DOM and restores from sessionStorage."""

    def test_saved_state_has_metadata_and_results_only(self, report):
        saved = report["saved"]
        assert saved["batchId"] == "a" * 32
        assert saved["names"] == list(SAMPLES) * 2
        assert saved["statuses"] == ["done"] * 3 + ["queued"] * 3
        assert saved["modes"] == ["rule_only"] * 3 + [""] * 3
        assert saved["history_ids"] == [1, 2, 3, None, None, None]
        # never the raw config text (may hold credentials) and never the loaded preview record
        assert not saved["has_file_text"] and not saved["has_preview_state"]

    def test_queue_table_and_summary_restored(self, report):
        r = report["restored"]
        for name in SAMPLES:
            assert name in r["text"]
        assert "Rule Only" in r["text"]
        assert r["summary"] == {"files": "3 / 6", "coverage": "90%", "ai": "5", "secrets": "4", "attention": "1"}
        assert r["download_ready"] and r["download_href"] == f"/api/batch/{'a' * 32}/download"
        assert r["fetches_on_restore"] == 0

    def test_restored_preview_and_view_buttons_work(self, report):
        r = report["restored"]
        assert r["preview_buttons"] == 3
        assert "hostname SW-ACCESS-01" in r["preview_text"] and "AI-generated (Review Required)" in r["preview_text"]
        assert all(v["target"] == "_blank" and v["rel"] == "noopener" for v in r["view_links"])

    def test_unsent_items_ask_to_readd_their_file(self, report):
        r = report["restored"]
        assert r["readd_notes"] == 3 and r["text"].count("READD") == 3
        assert not r["start_enabled"]   # no File behind them, so nothing can be sent

    def test_clear_empties_session_storage(self, report):
        assert report["after_clear"] == {"stored": None, "text": "EMPTY", "files": "0 / 0"}


class TestBatchPersistenceSource:
    def test_view_link_markup_and_storage_key(self):
        js = BATCH_JS.read_text(encoding="utf-8")
        assert 'view.target = "_blank"' in js and 'view.rel = "noopener"' in js
        assert "sessionStorage" in js and '"netmigrate-batch-queue"' in js
        clear = js[js.index('$("batch-clear").addEventListener'):]
        assert "clearSaved()" in clear.splitlines()[0]

    def test_new_keys_bilingual(self):
        for key in ("batch_readd", "batch_view_tip"):
            assert UI[key]["en"].strip() and UI[key]["th"].strip() and UI[key]["en"] != UI[key]["th"], key
