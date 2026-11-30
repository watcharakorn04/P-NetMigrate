"""Device Inventory workspace: summary strip, vendor-aware models, Load sample devices, Deploy shortcut.

Every DOM id inventory.js relied on before stays in place; the register still has no credentials.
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
from backend.core.hardware import CATALOG
from backend.deps import get_translator
from backend.i18n import UI, ui_dict
from backend.main import app

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "frontend" / "static"
INV_JS = STATIC / "js" / "inventory.js"
DEPLOY_JS = STATIC / "js" / "deploy.js"
APP_JS = STATIC / "js" / "app.js"
HARNESS = REPO / "tests" / "js" / "inventory_harness.js"
OLD_IDS = ("inv-form-title", "inv-form", "inv-id", "inv-name", "inv-ip", "inv-vendor", "inv-port", "inv-model",
           "inv-os", "inv-location", "inv-status", "inv-error", "inv-save", "inv-cancel", "inv-q", "inv-f-vendor",
           "inv-f-location", "inv-rows")
NEW_IDS = ("inv-sample", "inv-notice", "inv-summary", "inv-sum-total", "inv-sum-cisco", "inv-sum-huawei",
           "inv-sum-active", "inv-clear", "inv-model-hint")
NEW_KEYS = ("inv_sum_total", "inv_sum_total_tip", "inv_sum_cisco", "inv_sum_huawei", "inv_sum_active",
            "inv_sum_active_tip", "inv_sample", "inv_sample_tip", "inv_sample_added", "inv_sample_skipped",
            "inv_sample_failed", "inv_model_unlisted", "inv_deploy", "inv_deploy_tip")
SAMPLE_NAMES = ("SW-ACCESS-01", "CORE-RTR-01", "HUAWEI-DIST-01", "HUAWEI-CORE-01")


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _samples() -> list[dict]:
    js = INV_JS.read_text(encoding="utf-8")
    block = js[js.index("var SAMPLE_DEVICES = ["):js.index("];", js.index("var SAMPLE_DEVICES = ["))]
    return [json.loads(re.sub(r"(\w+):", r'"\1":', m)) for m in re.findall(r"\{[^{}]+\}", block)]


class TestInventoryMarkup:
    def test_existing_ids_preserved(self, client):
        html = client.get("/inventory?lang=en").text
        for id_ in OLD_IDS:
            assert html.count(f'id="{id_}"') == 1, id_

    def test_new_ids_present(self, client):
        html = client.get("/inventory?lang=en").text
        for id_ in NEW_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        assert "data-inv-sample" in html

    def test_summary_strip_has_four_cards_above_table(self, client):
        html = client.get("/inventory?lang=en").text
        strip = html[html.index('id="inv-summary"'):html.index("</dl>", html.index('id="inv-summary"'))]
        assert strip.count("<dt") == 4 and strip.count("<dd") == 4
        assert html.index('id="inv-summary"') < html.index('id="inv-form"') < html.index('id="inv-rows"')

    def test_models_grouped_by_vendor(self, client):
        html = client.get("/inventory?lang=en").text
        select = html[html.index('<select id="inv-model"'):html.index("</select>", html.index('<select id="inv-model"'))]
        assert select.count("<optgroup") == 2
        for vendor in ("cisco_ios_xe", "huawei_vrp"):
            group = re.search(rf'<optgroup[^>]*data-vendor-group="{vendor}">(.*?)</optgroup>', select, re.S).group(1)
            keys = re.findall(r'<option value="([^"]+)" data-vendor="([^"]+)"', group)
            assert keys and all(v == vendor for _, v in keys)
            assert {k for k, _ in keys} == {k for k, m in CATALOG.items() if m.vendor.value == vendor}
        assert '<option value="">' in select   # unlisted / no model stays available

    def test_clear_button_sits_next_to_save(self, client):
        html = client.get("/inventory?lang=en").text
        assert html.index('id="inv-save"') < html.index('id="inv-clear"') < html.index('id="inv-cancel"')

    def test_no_credential_fields(self, client):
        html = client.get("/inventory?lang=en").text.lower()
        assert 'type="password"' not in html and "inv-user" not in html and "inv-pass" not in html

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_labels_rendered_in_each_language(self, client, lang):
        html = client.get(f"/inventory?lang={lang}").text
        for key in ("inv_sample", "inv_sum_total", "inv_sum_cisco", "inv_sum_huawei", "inv_sum_active",
                    "inv_model_unlisted", "clear"):
            assert UI[key][lang] in html, key

    def test_dark_variants_on_new_elements(self, client):
        html = client.get("/inventory?lang=en").text
        strip = html[html.index('id="inv-summary"'):html.index("</dl>", html.index('id="inv-summary"'))]
        assert strip.count("dark:bg-slate-900") == 4 and "dark:text-slate-400" in strip
        for id_ in ("inv-sample", "inv-clear"):
            btn = re.search(rf'<button[^>]*id="{id_}".*?</button>', html, re.S).group(0)
            assert "dark:hover:bg-slate-800" in btn, id_

    def test_compact_device_table(self, client):
        html = client.get("/inventory?lang=en").text
        thead = html[html.index("<thead"):html.index("</thead>")]
        ths = re.findall(r'<th class="([^"]*)"', thead)
        assert len(ths) == 7 and all("px-2.5" in c for c in ths)
        for i in (0, 1, 2, 5, 6):  # name, IP, vendor, status, actions
            assert "whitespace-nowrap" in ths[i], i
        js = INV_JS.read_text(encoding="utf-8")
        for snippet in ('"nm-td whitespace-nowrap px-2.5 font-medium", d.name',
                        'el("td", "nm-td whitespace-nowrap px-2.5 font-mono text-xs"), addr = d.ip + ":" + d.ssh_port',
                        'st = el("td", "nm-td whitespace-nowrap px-2.5")',
                        '"nm-td whitespace-nowrap px-2.5 text-right"',
                        '"nm-btn ml-1 whitespace-nowrap px-2 py-1 text-xs", T.edit',
                        '"nm-btn-danger ml-1 whitespace-nowrap px-2 py-1 text-xs", T.delete'):
            assert snippet in js, snippet

    def test_asset_version(self, client):
        assert web.ASSET_VERSION == "0.6.19"
        assert "/static/js/inventory.js?v=0.6.19" in client.get("/inventory?lang=en").text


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
        used = set(re.findall(r"\bT\.([a-z0-9_]+)", INV_JS.read_text(encoding="utf-8")))
        assert used <= set(ui_dict("en")), used - set(ui_dict("en"))


class TestSampleDevices:
    def test_four_samples_are_valid_catalogue_devices(self):
        samples = _samples()
        assert [s["name"] for s in samples] == list(SAMPLE_NAMES)
        for s in samples:
            assert s["model"] in CATALOG and CATALOG[s["model"]].vendor.value == s["vendor"], s["name"]
            assert s["ip"].startswith("192.0.2.")   # RFC 5737 documentation range
            assert not {"username", "password", "secret"} & set(s)

    def test_samples_accepted_by_the_api(self, client):
        for s in _samples():
            res = client.post("/api/devices", json=dict(s, ssh_port=22))
            assert res.status_code == 201, (s["name"], res.text)
        items = client.get("/api/devices").json()["items"]
        assert sorted(d["name"] for d in items) == sorted(SAMPLE_NAMES)


class TestDeployShortcut:
    def test_device_id_is_passed_to_the_deploy_page(self, client):
        html = client.get("/deploy?device_id=7&lang=en").text
        assert 'data-preselect-device="7"' in html
        assert 'data-preselect-device=""' in client.get("/deploy?device_id=abc&lang=en").text
        assert 'data-preselect-device=""' in client.get("/deploy?lang=en").text

    def test_deploy_js_selects_the_device(self):
        js = DEPLOY_JS.read_text(encoding="utf-8")
        assert 'getAttribute("data-preselect-device")' in js and "sel.value = preDev" in js
        # simulation stays the default; the shortcut never switches to live mode
        assert 'value="simulation" checked' in (REPO / "frontend" / "templates" / "deploy.html").read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def report():
    out = subprocess.run([shutil.which("node"), str(HARNESS), str(APP_JS), str(INV_JS)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestInventoryScriptBehaviour:
    """Runs the real app.js + inventory.js in tests/js/inventory_harness.js."""

    def test_summary_on_initial_load(self, report):
        assert report["initial_summary"] == {"total": "1", "cisco": "1", "huawei": "0", "active": "0"}

    def test_models_follow_the_vendor(self, report):
        assert report["initial_models"] == ["isr4331", "c9200l-24t-4g"]
        assert report["initial_groups_hidden"] == [False, True]
        assert report["huawei_models"] == ["s5735-l24t4x", "s5735-l48t4x"]
        assert report["huawei_groups_hidden"] == [True, False]
        assert report["model_after_vendor_switch"] == ""

    def test_sample_loader_skips_existing_names(self, report):
        posted = [p["name"] for p in report["sample_posts"]]
        assert posted == ["SW-ACCESS-01", "HUAWEI-DIST-01", "HUAWEI-CORE-01"]   # core-rtr-01 already there
        assert all(p["ssh_port"] == 22 and "password" not in p for p in report["sample_posts"])
        assert report["notice"] == "ADDED: 3 · 1 SKIPPED"
        assert report["second_posts"] == ["CORE-RTR-01"] and report["second_notice"] == "ADDED: 1 · 3 SKIPPED"
        assert report["sample_button_enabled"]

    def test_summary_updates_after_add_and_delete(self, report):
        assert report["after_sample_summary"] == {"total": "4", "cisco": "2", "huawei": "2", "active": "2"}
        assert report["after_delete_summary"] == {"total": "3", "cisco": "1", "huawei": "2", "active": "2"}

    def test_filters_do_not_change_the_summary(self, report):
        assert report["filtered_rows"] == 2
        assert report["filtered_summary"] == report["after_sample_summary"]

    def test_badges_and_deploy_links(self, report):
        assert report["row_count"] == 4
        assert [b["vendor"] for b in report["vendor_badges"]] == ["cisco_ios_xe", "cisco_ios_xe", "huawei_vrp", "huawei_vrp"]
        assert all(b["dark"] for b in report["vendor_badges"])
        assert report["status_badges"] == ["inactive", "active", "active", "maintenance"]
        assert [d["href"] for d in report["deploy_links"]] == [f"/deploy?device_id={i}" for i in range(1, 5)]
        assert all(d["text"] == "Deploy" and d["title"] == "DEPLOY_TIP" for d in report["deploy_links"])

    def test_clear_resets_edit_mode(self, report):
        assert report["edit_title"].startswith("EDIT") and report["edit_id"] == 1 and report["cancel_visible"]
        assert report["after_clear"] == {"title": "ADD", "id": "", "name": "", "port": 22, "cancel_hidden": True}
