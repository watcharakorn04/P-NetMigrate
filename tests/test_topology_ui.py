"""Topology Analysis & Configuration Advisory workspace: full width, summary strip, drag & drop dropzone with
queued file pills, Use samples staging, Export JSON / Download SVG, and light/dark vendor, role, link and VLAN badges.

Every DOM id / data-* attribute topology.js relied on before stays in place; the deterministic link / VLAN
extraction rules are unchanged and the analyze result (also what Export JSON downloads) never carries credentials.
"""

from __future__ import annotations

import html as html_lib
import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend import web
from backend.config import Settings, get_settings
from backend.core.config_audit import CATEGORIES, KINDS, SEVERITIES
from backend.core.topology_peers import DIRECTION_REASONS, DIRECTIONS, STUB_CATEGORIES
from backend.deps import get_translator
from backend.i18n import UI, ui_dict
from backend.main import app

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "frontend" / "static"
SAMPLES = STATIC / "samples"
TEMPLATE = REPO / "frontend" / "templates" / "topology.html"
TOPO_JS = STATIC / "js" / "topology.js"
APP_JS = STATIC / "js" / "app.js"
HARNESS = REPO / "tests" / "js" / "topology_harness.js"
SAMPLE_SECRET = "DEMO-ONLY-NOT-A-REAL-SECRET"
OLD_IDS = ("topo-files", "topo-samples", "topo-file-list", "topo-analyze", "topo-error", "topo-result", "topo-map",
           "topo-ai", "topo-ai-out", "topo-ai-text", "topo-unresolved", "topo-devices", "topo-subnets", "topo-vlans",
           "adv-device", "adv-level", "adv-cisco_ios_xe", "adv-huawei_vrp")
NEW_IDS = ("topo-summary", "topo-sum-devices", "topo-sum-links", "topo-sum-vlans", "topo-sum-findings", "topo-upload",
           "topo-dropzone", "topo-clear", "topo-queue-wrap", "topo-queue", "topo-empty", "topo-export",
           "topo-export-json", "topo-export-svg", "topo-links", "topo-links-count")
NEW_KEYS = ("topo_sum_devices", "topo_sum_links", "topo_sum_vlans", "topo_sum_findings", "topo_sum_findings_tip",
            "topo_drop", "topo_drop_hint", "topo_samples_tip", "topo_queue_title", "topo_queue_note", "topo_queue_count",
            "topo_remove", "topo_vendor_zip", "topo_vendor_pending", "topo_vendor_unknown_short", "topo_ignored",
            "topo_empty", "topo_export_json", "topo_export_json_tip", "topo_export_svg", "topo_export_svg_tip",
            "topo_links", "topo_link_ends", "topo_link_kind", "topo_link_protocols", "topo_vlan_multi", "topo_vlan_single")
ANALYZE_FILES = [SAMPLES / "cisco_sample.txt", SAMPLES / "huawei_sample.txt", *sorted((SAMPLES / "batch").iterdir())]


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _analyze() -> dict:
    files = [("files", (p.name, p.read_bytes(), "text/plain")) for p in ANALYZE_FILES]
    res = TestClient(app).post("/api/topology/analyze", files=files)
    assert res.status_code == 200
    return res.json()


class TestTopologyMarkup:
    def test_full_width_container(self, client):
        html = client.get("/topology?lang=en").text
        assert '<div class="mx-auto max-w-screen-2xl space-y-6">' in html
        assert "max-w-7xl" not in TEMPLATE.read_text(encoding="utf-8")

    def test_existing_ids_and_data_attributes_preserved(self, client):
        html = client.get("/topology?lang=en").text
        for id_ in OLD_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        assert re.findall(r'data-adv-copy="([^"]+)"', html) == ["cisco_ios_xe", "huawei_vrp"]
        assert re.findall(r'data-adv-download="([^"]+)"', html) == ["cisco_ios_xe", "huawei_vrp"]
        assert 'accept=".txt,.cfg,.zip"' in html and "multiple" in html

    def test_new_ids_present(self, client):
        html = client.get("/topology?lang=en").text
        for id_ in NEW_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        assert "data-topo-samples" in html

    def test_summary_strip_four_cards_start_at_zero(self, client):
        html = client.get("/topology?lang=en").text
        start = html.index('id="topo-summary"')
        strip = html[start:html.index("</dl>", start)]
        assert strip.count("<dt") == 4 and strip.count("<dd") == 4
        assert strip.count("dark:bg-slate-900") == 4 and "dark:text-slate-400" in strip
        for key in ("devices", "links", "vlans", "findings"):
            assert re.search(rf'id="topo-sum-{key}"[^>]*>0<', strip), key
        assert start < html.index('id="topo-upload"') < html.index('id="topo-result"')

    def test_dropzone_wraps_file_input_and_actions(self, client):
        html = client.get("/topology?lang=en").text
        dz = re.search(r'<label id="topo-dropzone" for="topo-files".*?</label>', html, re.S).group(0)
        assert 'id="topo-files"' in dz and "border-dashed" in dz and "dark:border-slate-700" in dz
        assert html_lib.escape(UI["topo_drop"]["en"], quote=False) in dz
        upload = html[html.index('id="topo-upload"'):html.index('id="topo-empty"')]
        order = ["topo-dropzone", "topo-samples", "topo-clear", "topo-analyze", "topo-queue-wrap"]
        pos = [upload.index(f'id="{i}"') for i in order]
        assert pos == sorted(pos)
        assert UI["topo_upload"]["en"] in upload and UI["topo_use_samples"]["en"] in upload
        assert re.search(r'id="topo-analyze"[^>]*disabled', upload) and re.search(r'id="topo-clear"[^>]*disabled', upload)
        assert re.search(r'id="topo-queue-wrap" class="[^"]*\bhidden\b', upload)

    def test_export_buttons_in_map_header(self, client):
        html = client.get("/topology?lang=en").text
        result = html[html.index('id="topo-result"'):]
        head = result[:result.index('id="topo-map"')]
        assert 'data-topo-export="json"' in head and 'data-topo-export="svg"' in head
        assert UI["topo_export_json"]["en"] in head and UI["topo_export_svg"]["en"] in head
        assert head.count("dark:hover:bg-slate-800") >= 2

    def test_result_section_order(self, client):
        html = client.get("/topology?lang=en").text
        order = ["topo-map", "topo-unresolved", "topo-devices", "topo-links", "topo-subnets", "topo-vlans", "adv-device"]
        pos = [html.index(f'id="{i}"') for i in order]
        assert pos == sorted(pos)
        assert html.index('id="topo-empty"') < html.index('id="topo-result"') < pos[0]

    def test_map_legend_vendor_colours(self, client):
        html = client.get("/topology?lang=en").text
        legend = html[html.index('id="topo-map"'):html.index('id="topo-ai"')]
        assert "border-sky-600" in legend and "border-rose-500" in legend
        assert "Cisco IOS-XE" in legend and "Huawei VRP" in legend

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_labels_rendered_in_each_language(self, client, lang):
        html = client.get(f"/topology?lang={lang}").text
        for key in ("topo_sum_devices", "topo_sum_links", "topo_sum_vlans", "topo_sum_findings", "topo_drop",
                    "topo_drop_hint", "topo_upload", "topo_use_samples", "clear", "topo_analyze", "topo_queue_title",
                    "topo_export_json", "topo_export_svg", "topo_links", "topo_link_kind", "topo_empty"):
            assert html_lib.escape(UI[key][lang], quote=False) in html, key

    def test_asset_version(self, client):
        assert web.ASSET_VERSION == "0.6.25"
        assert "/static/js/topology.js?v=0.6.25" in client.get("/topology?lang=en").text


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
        js = TOPO_JS.read_text(encoding="utf-8")
        used = set(re.findall(r"\bT\.([a-z0-9_]+)", js)) | set(re.findall(r'"(topo_link_[a-z0-9]+)"', js))
        used |= {f"role_{r}" for r in ("edge_router", "router", "l3_switch", "access_switch", "unknown")}
        used |= {f"port_{p}" for p in ("uplink", "access", "routed", "trunk", "unused")}
        used |= {f"dir_{d}" for d in DIRECTIONS} | {f"dirwhy_{d}" for d in DIRECTION_REASONS}
        used |= {f"stub_{x}" for x in ("unuploaded", "external")} | {f"stubcat_{c}" for c in STUB_CATEGORIES}
        used |= {f"sev_{x}" for x in SEVERITIES} | {f"audcat_{x}" for x in CATEGORIES} | {f"audkind_{x}" for x in KINDS}
        used |= {f"req_ai_{x}" for x in ("blocked_secret", "unavailable", "failed")}
        assert used <= set(ui_dict("en")), used - set(ui_dict("en"))

    def test_placeholders_kept_in_both_languages(self):
        for key in ("topo_queue_count", "topo_ignored"):
            assert "{n}" in UI[key]["en"] and "{n}" in UI[key]["th"]


class TestAnalyzeGuardrails:
    """The upload/export UI changes nothing server-side: rules decide links/VLANs, credentials never leave."""

    def test_samples_analyze_without_credentials(self):
        body = _analyze()
        text = json.dumps(body)
        assert SAMPLE_SECRET not in text and "_irs" not in body
        assert len(body["devices"]) == len(ANALYZE_FILES)
        assert all(link["source"] == "rule" for link in body["links"])


@pytest.fixture(scope="module")
def expected():
    return _analyze()


@pytest.fixture(scope="module")
def report(expected, tmp_path_factory):
    answer = tmp_path_factory.mktemp("topo") / "analyze.json"
    answer.write_text(json.dumps(expected), encoding="utf-8")
    out = subprocess.run([shutil.which("node"), str(HARNESS), str(APP_JS), str(TOPO_JS), str(SAMPLES), str(answer)],
                         capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestTopologyScriptBehaviour:
    """Runs the real app.js + topology.js in tests/js/topology_harness.js."""

    def test_initial_state(self, report):
        assert report["initial"] == {"wrap_hidden": True, "count": "", "analyze_disabled": True, "clear_disabled": True}

    def test_use_samples_stages_both_vendors(self, report):
        s = report["samples"]
        assert [(p["name"], p["vendor"], p["label"]) for p in s["pills"]] == [
            ("cisco_sample.txt", "cisco_ios_xe", "Cisco IOS-XE"), ("huawei_sample.txt", "huawei_vrp", "Huawei VRP")]
        assert all(p["dark"] and p["remove"] == p["name"] and p["aria"] == "REMOVE " + p["name"] for p in s["pills"])
        assert not s["wrap_hidden"] and s["count"] == "2 QUEUED" and not s["analyze_disabled"] and not s["clear_disabled"]

    def test_drag_and_drop(self, report):
        assert report["drag_highlight"] and report["drag_cleared"]
        assert report["drop_pending"] == 4                      # badges show "detecting" until read
        d = report["drop"]
        assert [(p["name"], p["vendor"]) for p in d["pills"]] == [
            ("cisco_sample.txt", "cisco_ios_xe"), ("huawei_sample.txt", "huawei_vrp"), ("core.cfg", "huawei_vrp"),
            ("bundle.zip", "zip"), ("mystery.txt", "unknown")]   # same name replaced, .pdf ignored
        assert d["error"] == "1 IGNORED" and d["count"] == "5 QUEUED"

    def test_remove_pill(self, report):
        assert report["after_remove"] == ["cisco_sample.txt", "huawei_sample.txt", "core.cfg"]

    def test_analyze_posts_only_the_queue(self, report):
        assert report["posted"] == [["files", "cisco_sample.txt"], ["files", "huawei_sample.txt"], ["files", "core.cfg"]]
        assert report["result_visible"] and report["empty_hidden"]

    def test_summary_strip_counts(self, report, expected):
        findings = len(expected["unresolved"]) + len(expected["errors"]) + len(expected["skipped"])
        assert report["summary"] == [str(len(expected["devices"])), str(len(expected["links"])),
                                     str(len(expected["vlans"])), str(findings)]

    def test_device_badges(self, report, expected):
        names = {"cisco_ios_xe": "Cisco IOS-XE", "huawei_vrp": "Huawei VRP"}
        assert report["device_vendor_badges"] == [[d["vendor"], names[d["vendor"]], True] for d in expected["devices"]]
        assert report["device_role_badges"] == [[d["role"], True] for d in expected["devices"]]
        assert report["adv_options"] == len(expected["devices"])
        assert report["advisory_cisco"] == "\n".join(expected["devices"][0]["advisory"]["1"]["cisco_ios_xe"])

    def test_link_and_vlan_tables(self, report, expected):
        kinds = [link["kind"] for link in expected["links"]]
        assert kinds and report["link_rows"] == kinds
        label = {"l3": "L3", "bgp": "BGP", "description": "DESC"}
        assert report["link_badges"] == [[k, label[k]] for k in kinds]
        assert report["links_count"] == str(len(kinds))
        assert report["vlan_reach"] == ["multi" if len(v["devices"]) > 1 else "single" for v in expected["vlans"]]

    def test_export_json(self, report, expected):
        assert report["downloads"][0]["type"] == "application/json"
        assert re.fullmatch(r"netmigrate-topology-[\d-]+\.json", report["downloads"][0]["name"])
        data = report["export_json"]
        assert data["devices"] == expected["devices"] and data["links"] == expected["links"]
        assert data["vlans"] == expected["vlans"] and data["subnets"] == expected["subnets"]
        assert data["counts"]["devices"] == len(expected["devices"])
        assert all(set(d["advisory"]) == {"1", "2", "3"} for d in data["devices"])
        assert SAMPLE_SECRET not in json.dumps(data)

    def test_download_svg(self, report, expected):
        assert report["downloads"][1]["type"] == "image/svg+xml"
        assert re.fullmatch(r"netmigrate-topology-[\d-]+\.svg", report["downloads"][1]["name"])
        svg = report["export_svg"]
        assert svg.startswith('<?xml version="1.0" encoding="UTF-8"?>\n<svg xmlns="http://www.w3.org/2000/svg"')
        # presentation colours keep the standalone file readable without Tailwind
        assert 'stroke="#0284c7"' in svg and 'stroke="#f43f5e"' in svg and 'fill="#ffffff"' in svg
        for d in expected["devices"]:
            assert f'data-device="{d["name"]}"' in svg
        assert svg.count("data-link-kind=") == len(expected["links"])

    def test_clear(self, report):
        assert report["cleared"] == {"pills": 0, "wrap_hidden": True, "count": "", "analyze_disabled": True,
                                     "clear_disabled": True}
