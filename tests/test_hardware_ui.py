"""Hardware Compatibility Validation workspace: full width, summary strip, sample commands,
catalogue badges / filters / Use model, and the utilization + breakdown result panel.

Every DOM id hardware.js relied on before stays in place; the deterministic 8.2/8.3 rules are unchanged
(virtual interfaces are listed for transparency but never counted, ports are never renumbered).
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
from backend.core.hardware import CATALOG, check_compatibility
from backend.core.ir import Vendor
from backend.deps import get_translator
from backend.i18n import UI, ui_dict
from backend.main import app

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "frontend" / "static"
TEMPLATE = REPO / "frontend" / "templates" / "hardware.html"
HW_JS = STATIC / "js" / "hardware.js"
APP_JS = STATIC / "js" / "app.js"
HARNESS = REPO / "tests" / "js" / "hardware_harness.js"
OLD_IDS = ("hw-conversion", "hw-text-wrap", "hw-vendor", "hw-text", "hw-device", "hw-model", "hw-error", "hw-check",
           "hw-empty", "hw-result", "hw-verdict", "hw-stats", "hw-ranges", "hw-ports")
NEW_IDS = ("hw-summary", "hw-sum-models", "hw-sum-cisco", "hw-sum-huawei", "hw-sum-mapped", "hw-form", "hw-sample",
           "hw-sample-note", "hw-catalog", "hw-filters", "hw-catalog-rows", "hw-status-badge", "hw-util",
           "hw-util-label", "hw-util-active", "hw-util-prepared", "hw-util-unused", "hw-util-over", "hw-breakdown",
           "hw-matched", "hw-virtual-count", "hw-virtual")
NEW_KEYS = ("hw_sum_models", "hw_sum_models_tip", "hw_sum_cisco", "hw_sum_huawei", "hw_sum_mapped", "hw_sum_mapped_tip",
            "hw_sample", "hw_sample_tip", "hw_sample_loaded", "hw_filter_label", "hw_use_model",
            "hw_use_model_tip", "hw_util", "hw_util_label", "hw_util_over", "hw_status_pass", "hw_status_action",
            "hw_status_fail", "hw_matched", "hw_matched_tip", "hw_virtual", "hw_virtual_tip", "hw_virtual_none")
FILTERS = ("all", "cisco_ios_xe", "huawei_vrp", "router", "switch")


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _sample(vendor: str) -> str:
    js = HW_JS.read_text(encoding="utf-8")
    start = js.index(f"    {vendor}: [")
    block = js[start:js.index("].join", start)]
    return "\n".join(json.loads(s) for s in re.findall(r'"(?:[^"\\]|\\.)*"', block)) + "\n"


class TestHardwareMarkup:
    def test_full_width_container(self, client):
        html = client.get("/hardware?lang=en").text
        assert '<div class="mx-auto max-w-screen-2xl space-y-6">' in html
        assert "max-w-7xl" not in TEMPLATE.read_text(encoding="utf-8")

    def test_existing_ids_preserved(self, client):
        html = client.get("/hardware?lang=en").text
        for id_ in OLD_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        assert html.count('name="hw-src"') == 2 and html.count('name="hw-tgt"') == 2

    def test_new_ids_present(self, client):
        html = client.get("/hardware?lang=en").text
        for id_ in NEW_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        assert "data-hw-sample" in html

    def test_summary_strip_four_cards_with_catalogue_counts(self, client):
        html = client.get("/hardware?lang=en").text
        strip = html[html.index('id="hw-summary"'):html.index("</dl>", html.index('id="hw-summary"'))]
        assert strip.count("<dt") == 4 and strip.count("<dd") == 4
        assert strip.count("dark:bg-slate-900") == 4 and "dark:text-slate-400" in strip
        n_cisco = sum(1 for m in CATALOG.values() if m.vendor is Vendor.CISCO_IOS_XE)
        n_huawei = sum(1 for m in CATALOG.values() if m.vendor is Vendor.HUAWEI_VRP)
        assert re.search(rf'id="hw-sum-models"[^>]*>{len(CATALOG)}<', strip)
        assert re.search(rf'id="hw-sum-cisco"[^>]*>{n_cisco}<', strip)
        assert re.search(rf'id="hw-sum-huawei"[^>]*>{n_huawei}<', strip)
        assert html.index('id="hw-summary"') < html.index('id="hw-form"') < html.index('id="hw-catalog"')

    def test_sample_button_lives_in_paste_mode(self, client):
        html = client.get("/hardware?lang=en").text
        wrap = html[html.index('id="hw-text-wrap"'):html.index('id="hw-text"')]
        assert 'id="hw-sample"' in wrap
        btn = re.search(r'<button id="hw-sample".*?</button>', html, re.S).group(0)
        assert "dark:hover:bg-slate-800" in btn and UI["hw_sample"]["en"] in btn

    def test_catalogue_badges_and_rows(self, client):
        html = client.get("/hardware?lang=en").text
        body = html[html.index('id="hw-catalog-rows"'):html.index("</tbody>", html.index('id="hw-catalog-rows"'))]
        rows = re.findall(r'<tr data-hw-row data-vendor="([^"]+)" data-kind="([^"]+)"[^>]*>', body)
        assert rows == [(m.vendor.value, m.kind) for m in CATALOG.values()]
        for vendor, colour in (("cisco_ios_xe", "sky"), ("huawei_vrp", "rose")):
            badges = re.findall(rf'data-vendor-badge="{vendor}" class="([^"]+)"', body)
            assert badges and all(f"bg-{colour}-100" in c and f"dark:bg-{colour}-900/40" in c for c in badges)
        for kind, colour in (("router", "indigo"), ("switch", "emerald")):
            badges = re.findall(rf'data-kind-badge="{kind}" class="([^"]+)"', body)
            assert badges and all(f"bg-{colour}-100" in c and f"dark:bg-{colour}-900/40" in c for c in badges)

    def test_use_model_button_per_row(self, client):
        html = client.get("/hardware?lang=en").text
        keys = re.findall(r'data-hw-use-model="([^"]+)"', html)
        assert keys == list(CATALOG)
        select = html[html.index('<select id="hw-model"'):html.index("</select>", html.index('<select id="hw-model"'))]
        assert all(f'<option value="{k}"' in select for k in keys)

    def test_filter_pills(self, client):
        html = client.get("/hardware?lang=en").text
        head = html[html.index('id="hw-filters"'):html.index("</div>", html.index('id="hw-filters"'))]
        assert re.findall(r'data-hw-filter="([^"]+)"', head) == list(FILTERS)
        assert head.count('aria-pressed="true"') == 1 and 'data-hw-filter="all" aria-pressed="true"' in head
        assert head.count("dark:aria-pressed:bg-teal-500") == 5

    def test_result_panel_order(self, client):
        html = client.get("/hardware?lang=en").text
        order = ["hw-verdict", "hw-status-badge", "hw-util", "hw-breakdown", "hw-stats", "hw-ports"]
        pos = [html.index(f'id="{i}"') for i in order]
        assert pos == sorted(pos)
        assert html.index('id="hw-result"') < pos[0]

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_labels_rendered_in_each_language(self, client, lang):
        html = client.get(f"/hardware?lang={lang}").text
        for key in ("hw_sum_models", "hw_sum_cisco", "hw_sum_huawei", "hw_sum_mapped", "hw_sample", "hw_filter_all",
                    "hw_use_model", "hw_util", "hw_matched", "hw_virtual", "hw_kind_router", "hw_kind_switch"):
            assert UI[key][lang] in html, key

    def test_asset_version(self, client):
        assert web.ASSET_VERSION == "0.6.16"
        assert "/static/js/hardware.js?v=0.6.16" in client.get("/hardware?lang=en").text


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
        used = set(re.findall(r"\bT\.([a-z0-9_]+)", HW_JS.read_text(encoding="utf-8")))
        used |= {f"hw_status_{s}" for s in ("pass", "action", "fail")}  # built as T["hw_status_" + status]
        assert used <= set(ui_dict("en")), used - set(ui_dict("en"))


class TestSampleCommands:
    """The sample is checked by the real deterministic rules, not by the UI."""

    @pytest.mark.parametrize("vendor, virtual", [("cisco_ios_xe", ["Loopback0", "Vlan10"]),
                                                 ("huawei_vrp", ["LoopBack0", "Vlanif10"])])
    def test_four_physical_ports_and_two_virtual(self, vendor, virtual):
        model = next(k for k, m in CATALOG.items() if m.vendor.value == vendor and m.kind == "switch")
        r = check_compatibility(_sample(vendor), Vendor(vendor), model)
        assert r["declared"] == 4 and (r["active"], r["prepared"], r["unused"]) == (3, 1, 0)
        assert r["virtual_skipped"] == virtual           # listed, never counted
        assert all("Loop" not in p["name"] and "Vlan" not in p["name"] for p in r["ports"])

    def test_cisco_sample_shows_every_verdict(self):
        sample = _sample("cisco_ios_xe")
        verdicts = {k: check_compatibility(sample, Vendor.CISCO_IOS_XE, k)["verdict"]
                    for k, m in CATALOG.items() if m.vendor is Vendor.CISCO_IOS_XE}
        assert verdicts["isr4321"] == "incompatible"
        assert verdicts["isr4331"] == "trim_unused"
        assert verdicts["c8200-1n-4t"] == "renumber"
        assert verdicts["c9200l-24t-4g"] == "ok"

    def test_huawei_sample_verdicts(self):
        sample = _sample("huawei_vrp")
        assert check_compatibility(sample, Vendor.HUAWEI_VRP, "ar2220")["verdict"] == "trim_unused"
        assert check_compatibility(sample, Vendor.HUAWEI_VRP, "ar6120")["verdict"] == "ok"

    def test_ports_are_never_renumbered(self):
        r = check_compatibility(_sample("cisco_ios_xe"), Vendor.CISCO_IOS_XE, "c8200-1n-4t")
        assert [p["name"] for p in r["ports"]] == [f"GigabitEthernet1/0/{i}" for i in range(1, 5)]
        assert r["matched"] == 0 and r["out_of_range"] == [p["name"] for p in r["ports"]]

    def test_api_returns_breakdown_fields(self, client):
        res = client.post("/api/hardware/check", data={"config": _sample("huawei_vrp"), "vendor": "huawei_vrp",
                                                       "model": "s5735-l24t4x"})
        assert res.status_code == 200
        body = res.json()
        assert body["matched"] == 4 and body["virtual_skipped"] == ["LoopBack0", "Vlanif10"] and body["capacity"] == 28


@pytest.fixture(scope="module")
def report():
    out = subprocess.run([shutil.which("node"), str(HARNESS), str(APP_JS), str(HW_JS)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestHardwareScriptBehaviour:
    """Runs the real app.js + hardware.js in tests/js/hardware_harness.js."""

    def test_mapped_inventory_devices(self, report):
        assert report["mapped"] == "2"
        assert [o["disabled"] for o in report["device_options"]] == [False, False, True]

    def test_catalogue_filters(self, report):
        f = report["filters"]
        assert f["cisco_ios_xe"]["visible"] == ["isr4321", "c9200l-24t-4g"]
        assert f["huawei_vrp"]["visible"] == ["ar6120", "s5735-l24t4x", "s5735-l48t4x"]
        assert f["router"]["visible"] == ["isr4321", "ar6120"]
        assert f["switch"]["visible"] == ["c9200l-24t-4g", "s5735-l24t4x", "s5735-l48t4x"]
        assert len(f["all"]["visible"]) == 5
        assert all(v["pressed"] == [k] for k, v in f.items())

    def test_use_model(self, report):
        u = report["use_model"]
        assert u["tgt"] == "model" and u["model"] == "s5735-l24t4x"
        assert not u["model_hidden"] and u["device_hidden"]
        assert u["scrolled"] == {"behavior": "smooth", "block": "start"} and u["focused"]

    def test_sample_follows_vendor(self, report):
        assert report["sample_huawei"] == _sample("huawei_vrp")
        assert report["sample_cisco"] == _sample("cisco_ios_xe")
        assert report["sample_note"] == "SAMPLE_LOADED"

    def test_check_posts_the_sample(self, report):
        assert report["post"] == {"config": _sample("cisco_ios_xe"), "vendor": "cisco_ios_xe", "model": "isr4321"}

    def test_result_panel(self, report):
        assert report["result_visible"]
        assert report["status"] == {"text": "FAIL", "status": "fail", "dark": True}
        assert report["util_label"] == "4 / 2 ports" and report["util_aria"] == "UTIL: 4 / 2 ports"
        assert report["widths"] == ["75%", "25%", "0%"] and report["over"] == "2 OVER"
        assert report["matched"] == "0 / 4"
        assert report["virtual_count"] == "2" and report["virtual_badges"] == ["Loopback0", "Vlan10"]
