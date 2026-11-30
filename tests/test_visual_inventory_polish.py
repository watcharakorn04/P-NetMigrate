"""v0.6.13 Visual & Device Inventory Polish.

Global: Inter + JetBrains Mono (with offline fallbacks), softer canvas, elevated cards, emerald active-nav pill
(CSS ::before, so the sidebar still has no count badges). Inventory: Status filter, Reset, credential-free
Export JSON, click-to-copy IP, Check HW link (/hardware?device=<id> preselects the device), toasts, guided
empty state. Behaviour runs through the real scripts in tests/js/inventory_harness.js / hardware_harness.js.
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
from backend.services import inventory_service as inv

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "frontend" / "static"
TEMPLATES = REPO / "frontend" / "templates"
APP_JS = STATIC / "js" / "app.js"
INV_JS = STATIC / "js" / "inventory.js"
HW_JS = STATIC / "js" / "hardware.js"
INV_HARNESS = REPO / "tests" / "js" / "inventory_harness.js"
HW_HARNESS = REPO / "tests" / "js" / "hardware_harness.js"
PAGES = ("/", "/batch", "/inventory", "/deploy", "/history", "/settings", "/topology", "/hardware")
INV_IDS = ("inv-form-title", "inv-form", "inv-id", "inv-name", "inv-ip", "inv-vendor", "inv-port", "inv-model",
           "inv-os", "inv-location", "inv-status", "inv-error", "inv-save", "inv-cancel", "inv-q", "inv-f-vendor",
           "inv-f-location", "inv-rows", "inv-sample", "inv-notice", "inv-summary", "inv-sum-total", "inv-sum-cisco",
           "inv-sum-huawei", "inv-sum-active", "inv-clear", "inv-model-hint")
NEW_INV_IDS = ("inv-f-status", "inv-reset", "inv-export")
NEW_KEYS = ("inv_f_status_all", "inv_reset", "inv_reset_tip", "inv_export", "inv_export_tip", "inv_exported",
            "inv_export_empty", "inv_copy_ip_tip", "inv_copied_ip", "inv_check_hw", "inv_check_hw_tip", "inv_saved",
            "inv_updated", "inv_deleted", "inv_editing", "inv_empty_filtered", "inv_empty_hint",
            "inv_empty_filtered_hint", "dev_status_decommissioned")
node_missing = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _sidenav(html: str) -> str:
    return html[html.index('<nav id="sidenav"'):html.index("</nav>", html.index('<nav id="sidenav"'))]


class TestGlobalVisuals:
    def test_inter_and_jetbrains_mono_loaded(self, client):
        html = client.get("/?lang=en").text
        assert "family=Inter:wght@400;500;600;700" in html
        assert "family=JetBrains+Mono:wght@400;500" in html
        assert "IBM+Plex+Sans+Thai" in html   # Thai glyphs (Inter has none)

    def test_font_stacks_have_offline_fallbacks(self, client):
        html = client.get("/?lang=en").text
        sans = re.search(r"sans: \[(.*?)\]", html).group(1)
        mono = re.search(r"mono: \[(.*?)\]", html).group(1)
        assert sans.startswith('"Inter"') and "system-ui" in sans and "'Segoe UI'" in sans and sans.endswith('"sans-serif"')
        assert mono.startswith("\"'JetBrains Mono'\"") and "ui-monospace" in mono and "Consolas" in mono
        assert mono.endswith('"monospace"')

    def test_canvas_and_card_elevation(self, client):
        html = client.get("/?lang=en").text
        body = re.search(r"<body class=\"([^\"]*)\"", html).group(1).split()
        assert {"bg-slate-50/80", "dark:bg-slate-950", "font-sans"} <= set(body)
        card = re.search(r"\.nm-card \{[^}]*\}", html).group(0)
        assert "shadow-[0_1px_3px_rgba(15,23,42,0.05)]" in card and "dark:bg-slate-900" in card

    @pytest.mark.parametrize("path", PAGES)
    def test_active_nav_has_emerald_pill_and_no_badges(self, client, path):
        nav = _sidenav(client.get(f"{path}?lang=en").text)
        assert nav.count("data-nav-active") == 1
        active = re.search(r'<a [^>]*class="([^"]*)"[^>]*\s+aria-current="page" data-nav-active', nav).group(1)
        for cls in ("relative", "before:absolute", "before:left-0", "before:w-1", "before:rounded-r-full",
                    "before:bg-emerald-500", "dark:before:bg-emerald-400"):
            assert cls in active.split(), cls
        assert "rounded-full" not in nav.replace("before:rounded-r-full", "")   # no pill/count badges
        for link in re.findall(r"<a .*?</a>", nav, re.S):
            assert link.count("<span") == 2

    def test_asset_version(self, client):
        assert web.ASSET_VERSION == "0.6.19"
        html = client.get("/inventory?lang=en").text
        assert "/static/js/inventory.js?v=0.6.19" in html and "/static/js/app.js?v=0.6.19" in html


class TestInventoryMarkup:
    def test_existing_ids_and_data_attributes_preserved(self, client):
        html = client.get("/inventory?lang=en").text
        for id_ in INV_IDS + NEW_INV_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        for attr in ("data-inv-sample", "data-vendor-group", "data-inv-reset", "data-inv-export"):
            assert attr in html, attr

    def test_status_filter_lists_every_status(self, client):
        html = client.get("/inventory?lang=en").text
        sel = html[html.index('<select id="inv-f-status"'):html.index("</select>", html.index('<select id="inv-f-status"'))]
        assert re.findall(r'<option value="([^"]*)"', sel) == ["", *inv.STATUSES]
        assert "decommissioned" in inv.STATUSES
        for label in ("All statuses", "Active", "Maintenance", "Decommissioned"):
            assert f">{label}</option>" in sel

    def test_toolbar_order(self, client):
        html = client.get("/inventory?lang=en").text
        order = [html.index(f'id="{i}"') for i in ("inv-q", "inv-f-vendor", "inv-f-location", "inv-f-status",
                                                   "inv-reset", "inv-export", "inv-rows")]
        assert order == sorted(order)

    def test_toolbar_buttons_have_dark_variants(self, client):
        html = client.get("/inventory?lang=en").text
        for id_ in ("inv-reset", "inv-export"):
            btn = re.search(rf'<button[^>]*id="{id_}"[^>]*>', html).group(0)
            assert 'type="button"' in btn and 'class="nm-btn"' in btn, id_
        assert "dark:hover:bg-slate-800" in re.search(r"\.nm-btn \{[^}]*\}", html).group(0)

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_new_labels_rendered(self, client, lang):
        html = client.get(f"/inventory?lang={lang}").text
        for key in ("inv_f_status_all", "inv_reset", "inv_export", "dev_status_decommissioned"):
            assert UI[key][lang] in html, key

    def test_no_credential_fields(self, client):
        html = client.get("/inventory?lang=en").text.lower()
        assert 'type="password"' not in html
        ids = re.findall(r'<(?:input|select|textarea)[^>]*id="([^"]+)"', html)
        assert ids and not [i for i in ids if re.search(r"user|pass|secret|cred", i)]


class TestStatusApi:
    def test_decommissioned_status_saved_and_filtered(self, client):
        base = {"ip": "192.0.2.50", "vendor": "cisco_ios_xe", "ssh_port": 22}
        assert client.post("/api/devices", json=dict(base, name="OLD-SW", status="decommissioned")).status_code == 201
        assert client.post("/api/devices", json=dict(base, name="LIVE-SW", status="active")).status_code == 201
        names = [d["name"] for d in client.get("/api/devices?status=decommissioned").json()["items"]]
        assert names == ["OLD-SW"]
        assert client.post("/api/devices", json=dict(base, name="BAD", status="retired")).status_code == 422


class TestHardwarePreselect:
    def test_device_query_reaches_the_page(self, client):
        assert 'data-preselect-device="5"' in client.get("/hardware?device=5&lang=en").text
        assert 'data-preselect-device=""' in client.get("/hardware?device=abc&lang=en").text
        assert 'data-preselect-device=""' in client.get("/hardware?lang=en").text
        # the conversion preselect keeps working next to it
        html = client.get("/hardware?conversion=3&device=4&lang=en").text
        assert 'data-preselect="3"' in html and 'data-preselect-device="4"' in html

    def test_hardware_js_reads_it(self):
        js = HW_JS.read_text(encoding="utf-8")
        assert 'getAttribute("data-preselect-device")' in js and 'get("device")' in js


class TestI18nAndScripts:
    def test_new_keys_bilingual(self):
        for key in NEW_KEYS:
            assert UI[key]["en"].strip() and UI[key]["th"].strip() and UI[key]["en"] != UI[key]["th"], key

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_keys_reach_the_browser(self, lang):
        d = ui_dict(lang)
        for key in NEW_KEYS:
            assert d[key] == UI[key][lang]

    def test_every_js_key_is_defined(self):
        for path in (INV_JS, HW_JS):
            used = set(re.findall(r"\bT\.([a-z0-9_]+)", path.read_text(encoding="utf-8")))
            assert used <= set(ui_dict("en")), (path.name, used - set(ui_dict("en")))

    def test_export_is_a_field_whitelist(self):
        js = INV_JS.read_text(encoding="utf-8")
        fields = json.loads(re.search(r"var EXPORT_FIELDS = (\[[^\]]*\]);", js).group(1))
        assert fields == ["id", "name", "ip", "ssh_port", "vendor", "model", "model_name", "os_version", "location", "status"]
        assert not {"username", "password", "secret", "key"} & set(fields)
        assert "localStorage" not in js   # nothing about devices is persisted in the browser


@pytest.fixture(scope="module")
def inv_report():
    out = subprocess.run([shutil.which("node"), str(INV_HARNESS), str(APP_JS), str(INV_JS)],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@node_missing
class TestInventoryBehaviour:
    def test_status_filter(self, inv_report):
        assert inv_report["status_query"] and inv_report["status_rows"] == ["4"]   # HUAWEI-CORE-01, maintenance

    def test_filtered_empty_state_resets(self, inv_report):
        assert inv_report["filtered_empty"] == {"kind": "filtered", "text": "NOMATCHFHINTRESET", "action": "reset"}
        assert inv_report["after_empty_reset"] == {"rows": 4, "q": "", "status": ""}

    def test_reset_button_clears_every_filter(self, inv_report):
        assert inv_report["after_reset"] == {"rows": 4, "filters": ["", "", "", ""]}

    def test_click_to_copy_ip(self, inv_report):
        c = inv_report["copy"]
        assert c["tag"] == "BUTTON" and c["attr"] == "192.0.2.11:22" and c["title"] == "COPYTIP"
        assert c["clipboard"] == ["192.0.2.11:22"]
        assert c["toast"] == {"kind": "success", "text": "COPIED: 192.0.2.11:22"}

    def test_check_hw_links(self, inv_report):
        links = inv_report["check_hw"]
        assert len(links) == inv_report["rows_with_model"] == 4
        assert [l["href"] for l in links] == [f"/hardware?device={i}" for i in (2, 3, 4, 5)]
        assert all(l["text"] == "Check HW" and l["title"] == "HWTIP" for l in links)

    def test_no_check_hw_without_a_model(self):
        js = INV_JS.read_text(encoding="utf-8")
        assert "if (d.model) {" in js and js.index("if (d.model) {") < js.index('setAttribute("data-check-hw"')

    def test_export_json_is_credential_free(self, inv_report):
        e = inv_report["export"]
        assert e["type"] == "application/json" and e["count"] == 4 and len(e["devices"]) == 4
        allowed = {"id", "name", "ip", "ssh_port", "vendor", "model", "model_name", "os_version", "location", "status"}
        assert all(set(d) <= allowed for d in e["devices"])
        assert inv_report["export_toast"] == {"kind": "success", "text": "EXPORTED: 4"}
        assert inv_report["export_when_empty"] == {"downloaded": False, "toast": {"kind": "info", "text": "NOEXPORT"}}

    def test_toasts_on_sample_edit_save_delete(self, inv_report):
        assert inv_report["toasts_so_far"][0] == {"kind": "success", "text": "ADDED: 3 · 1 SKIPPED"}
        assert inv_report["edit_toast"] == {"kind": "info", "text": "EDITING: SW-ACCESS-01"}
        assert inv_report["update_toast"] == {"kind": "success", "text": "UPDATED: SW-ACCESS-01"}
        assert inv_report["save_toast"] == {"kind": "success", "text": "SAVED: NEW-SW"}
        assert inv_report["delete_toast"] == {"kind": "success", "text": "DELETED: SW-ACCESS-01"}

    def test_empty_register_offers_sample_devices(self, inv_report):
        assert inv_report["register_empty"] == {"kind": "register", "action": "sample", "text": "SAMPLE"}
        assert inv_report["after_empty_sample_rows"] == 4


def _hw(arg: str) -> dict:
    out = subprocess.run([shutil.which("node"), str(HW_HARNESS), str(APP_JS), str(HW_JS), arg],
                         capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@node_missing
class TestHardwarePreselectBehaviour:
    @pytest.mark.parametrize("arg,device", [("preselect=2", "2"), ("query=1", "1")])
    def test_device_preselected_in_inventory_mode(self, arg, device):
        assert _hw(arg) == {"device": device, "target": "device", "device_hidden": False, "model_hidden": True}

    @pytest.mark.parametrize("arg", ["preselect=3", "preselect=99"])   # no model / not registered
    def test_unusable_device_leaves_the_form_alone(self, arg):
        assert _hw(arg) == {"device": "", "target": "model", "device_hidden": True, "model_hidden": False}
