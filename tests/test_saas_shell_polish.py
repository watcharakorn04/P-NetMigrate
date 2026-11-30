"""v0.6.16 final UI/UX polish.

Shell: a desktop version pill beside the brand, a Command Bar pill with a keycap-style `Ctrl K`, a clickable AI status
pill (links to /settings) with a live-pulse dot, a segmented EN | TH switcher, sidebar groups (Migration 1–2,
Operations 3–5, Analysis & System 6–8) drawn by separate divider <li> items, and a `Ctrl+B` footer hint that hides in
the w-16 mini rail. Pages: Settings coverage search + Export JSON + labelled Light / Dark control, Hardware catalogue
search + selected-row highlight, Topology Copy for the AI explanation + a quick filter across both advisory configs.
Every existing id / data-* attribute stays and the sidebar links keep exactly number + icon + label.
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
TEMPLATES = REPO / "frontend" / "templates"
PARTIALS = TEMPLATES / "partials"
STATIC = REPO / "frontend" / "static"
JS = STATIC / "js"
APP_JS, SET_JS, HW_JS, TOPO_JS = JS / "app.js", JS / "settings.js", JS / "hardware.js", JS / "topology.js"
HARNESS = REPO / "tests" / "js"
NODE = shutil.which("node")
API_KEY = "sk-test-NeverLeakThisKey-0616"

PAGES = ["/", "/batch", "/inventory", "/deploy", "/history", "/settings", "/topology", "/hardware"]
NEW_KEYS = (
    "app_version_tip", "health_open_settings", "nav_group_migration", "nav_group_operations", "nav_group_analysis",
    "sidebar_hint", "set_cov_search", "set_cov_search_label", "set_cov_export", "set_cov_export_tip",
    "set_cov_exported", "set_cov_none", "set_theme_light", "set_theme_dark", "hw_cat_search", "hw_cat_search_label",
    "hw_cat_none", "hw_selected", "hw_selected_toast", "topo_ai_copy", "topo_ai_copy_tip", "topo_ai_copy_empty",
    "adv_filter", "adv_filter_label", "adv_filter_count", "adv_filter_none",
)
# ids / data-* hooks that existed before v0.6.16 and must survive it
PRESERVED = {
    "/settings": ("masked-key", "set-health-state", "set-health-refresh", "set-health-json", "set-health-ms",
                  "set-summary", "set-sum-ai", "set-sum-model", "set-sum-latency", "set-sum-coverage",
                  "set-sum-storage", "set-health-copy", "set-diag-copy", "set-diag-data", "set-tier-filter",
                  "set-coverage-rows"),
    "/hardware": ("hw-summary", "hw-sum-models", "hw-sum-cisco", "hw-sum-huawei", "hw-sum-mapped", "hw-form",
                  "hw-conversion", "hw-text-wrap", "hw-vendor", "hw-sample", "hw-sample-note", "hw-text", "hw-device",
                  "hw-model", "hw-error", "hw-check", "hw-empty", "hw-result", "hw-verdict", "hw-status-badge",
                  "hw-util", "hw-ports", "hw-catalog", "hw-filters", "hw-catalog-rows"),
    "/topology": ("topo-files", "topo-samples", "topo-file-list", "topo-analyze", "topo-error", "topo-result",
                  "topo-map", "topo-ai", "topo-ai-out", "topo-ai-text", "topo-unresolved", "topo-devices",
                  "topo-subnets", "topo-vlans", "adv-device", "adv-level", "adv-cisco_ios_xe", "adv-huawei_vrp",
                  "topo-export-json", "topo-export-svg", "topo-links", "topo-links-count"),
}
PRESERVED_DATA = {
    "/settings": ('data-tier-filter="all"', "data-coverage-row=", "data-tier-badge=", "data-copy-json",
                  "data-copy-diag", 'data-lang-link="th"', 'data-lang-link="en"'),
    "/hardware": ("data-hw-sample", 'data-hw-filter="all"', "data-hw-row", "data-vendor-badge=", "data-kind-badge=",
                  "data-hw-use-model=", "data-preselect="),
    "/topology": ("data-topo-samples", 'data-topo-export="json"', 'data-topo-export="svg"',
                  'data-adv-copy="cisco_ios_xe"', 'data-adv-download="huawei_vrp"'),
}
SHELL_IDS = ("nav-open", "nav-backdrop", "sidenav", "cmdk-open", "health-badge", "health-dot", "health-text",
             "theme-toggle", "cmdk", "cmdk-input", "nm-toasts", "main-content")


def _client(key: str = "") -> TestClient:
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key=key, _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    return TestClient(app)


@pytest.fixture
def client():
    yield _client()
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


@pytest.fixture
def keyed_client():
    yield _client(API_KEY)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _tag(html: str, marker: str) -> str:
    i = html.index(marker)
    start = i if marker.startswith("<") else html.rindex("<", 0, i)
    return html[start:html.index(">", i) + 1]


def _classes(tag: str) -> set[str]:
    return set(re.search(r'class="([^"]*)"', tag).group(1).split())


def _header(html: str) -> str:
    return html.split('<header class="sticky', 1)[1].split("</header>", 1)[0]


def _sidenav(html: str) -> str:
    return html[html.index('<nav id="sidenav"'):html.index("</nav>", html.index('<nav id="sidenav"'))]


def _run(*args: str) -> dict:
    out = subprocess.run([NODE, *args], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def set_report():
    return _run(str(HARNESS / "settings_harness.js"), str(APP_JS), str(SET_JS))


@pytest.fixture(scope="module")
def hw_report():
    return _run(str(HARNESS / "hardware_harness.js"), str(APP_JS), str(HW_JS))


@pytest.fixture(scope="module")
def topo_report(tmp_path_factory):
    from tests.test_topology_ui import _analyze
    answer = tmp_path_factory.mktemp("topo16") / "analyze.json"
    answer.write_text(json.dumps(_analyze()), encoding="utf-8")
    return _run(str(HARNESS / "topology_harness.js"), str(APP_JS), str(TOPO_JS), str(STATIC / "samples"), str(answer))


# ----------------------------------------------------------------------------- top bar


class TestTopbar:
    @pytest.mark.parametrize("path", PAGES)
    def test_shell_ids_once_per_page(self, client, path):
        html = client.get(f"{path}?lang=en").text
        for id_ in SHELL_IDS + ("app-version", "health-pulse", "sidenav-footer"):
            assert html.count(f'id="{id_}"') == 1, (path, id_)

    def test_version_pill_desktop_only_next_to_brand(self, client):
        html = client.get("/?lang=en").text
        pill = _tag(html, 'id="app-version"')
        assert {"hidden", "md:inline-flex", "font-mono", "dark:bg-slate-800"} <= _classes(pill)
        assert f">v{web.ASSET_VERSION}</span>" in html and web.ASSET_VERSION == "0.6.16"
        assert f'title="{UI["app_version_tip"]["en"]}"' in pill and "data-app-version" in pill
        # right after the brand link, before the controls on the right
        assert html.index('href="/" class="flex min-w-0') < html.index('id="app-version"') < html.index('id="cmdk-open"')
        brand = html.split('href="/" class="flex min-w-0', 1)[1].split("</a>", 1)[0]
        assert "app-version" not in brand

    def test_command_bar_pill_and_keycap(self, client):
        html = client.get("/?lang=en").text
        cls = _classes(_tag(html, 'id="cmdk-open"'))
        assert {"bg-slate-100/80", "dark:bg-slate-800/80", "sm:rounded-full", "md:min-w-[13rem]"} <= cls
        assert {"p-1.5", "rounded-md", "sm:px-2.5", "sm:py-1"} <= cls                 # compact icon below sm (v0.6.15)
        pill = html.split('id="cmdk-open"', 1)[1].split("</button>", 1)[0]
        kbd = re.search(r'<kbd data-cmdk-kbd class="([^"]*)">Ctrl K</kbd>', pill).group(1).split()
        assert {"hidden", "sm:inline", "border-b-2", "font-mono", "bg-white", "dark:bg-slate-900"} <= set(kbd)

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_ai_status_pill_links_to_settings_with_pulse(self, client, lang):
        html = client.get(f"/?lang={lang}").text
        badge = _tag(html, 'id="health-badge"')
        assert 'href="/settings"' in badge and "data-health-link" in badge
        assert 'title="{}"'.format(UI["health_open_settings"][lang].replace("&", "&amp;")) in badge
        assert {"hidden", "sm:inline-flex", "hover:bg-teal-50/60", "dark:hover:bg-teal-500/10"} <= _classes(badge)
        inner = html.split('id="health-badge"', 1)[1].split("</a>", 1)[0]
        assert inner.index('id="health-pulse"') < inner.index('id="health-dot"') < inner.index('id="health-text"')
        assert 'aria-hidden="true"' in _tag(html, 'id="health-pulse"')

    def test_pulse_painted_only_while_ai_ready(self):
        js = APP_JS.read_text(encoding="utf-8")
        assert 'getElementById("health-pulse")' in js
        paint = js.split("function paint(", 1)[1].split("\n  }", 1)[0]
        assert "motion-safe:animate-ping" in paint and 'state === "ok"' in paint
        assert "T.health_open_settings" in paint

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_segmented_language_switcher(self, client, lang):
        header = _header(client.get(f"/?lang={lang}").text)
        group = _tag(header, 'role="group"')
        assert {"inline-flex", "rounded-lg", "bg-slate-100", "p-0.5", "dark:bg-slate-800"} <= _classes(group)
        links = re.findall(r'<a href="\?lang=(\w+)" data-lang-link="\w+"\s+class="([^"]*)"\s*(aria-current="true")?', header)
        assert [code for code, _, _ in links] == ["en", "th"]
        for code, cls, current in links:
            assert bool(current) == (code == lang)
            assert ("bg-white" in cls.split()) == (code == lang) and "rounded-md" in cls.split()
        assert f'aria-current="true">{lang.upper()}</a>' in header


# ----------------------------------------------------------------------------- sidebar


class TestSidebarGroups:
    @pytest.mark.parametrize("path", PAGES)
    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_three_groups_in_order(self, client, path, lang):
        nav = _sidenav(client.get(f"{path}?lang={lang}").text)
        groups = re.findall(r'<li data-nav-group="([^"]+)"', nav)
        assert groups == ["nav_group_migration", "nav_group_operations", "nav_group_analysis"]
        order = [nav.index(m) for m in ('data-nav-group="nav_group_migration"', 'data-nav="nav_m1"',
                                        'data-nav="nav_m2"', 'data-nav-group="nav_group_operations"',
                                        'data-nav="nav_m3"', 'data-nav="nav_m5"', 'data-nav-group="nav_group_analysis"',
                                        'data-nav="nav_m6"', 'data-nav="nav_m8"')]
        assert order == sorted(order)
        for key in groups:
            assert f">{UI[key][lang]}</div>".replace("&", "&amp;") in nav, key

    def test_dividers_are_separate_list_items(self, client):
        nav = _sidenav(client.get("/?lang=en").text)
        assert nav.count("nm-nav-divider") == 2                          # between the 3 groups, none at the top
        for li in re.findall(r"<li data-nav-group=.*?</li>", nav, re.S):
            assert "<a " not in li and "<span" not in li and 'aria-hidden="true"' in li
        divider = _classes(_tag(nav, "nm-nav-divider"))
        assert {"h-px", "bg-slate-200", "dark:bg-slate-800"} <= divider

    @pytest.mark.parametrize("path", PAGES)
    def test_links_unchanged_and_badge_free(self, client, path):
        nav = _sidenav(client.get(f"{path}?lang=en").text)
        links = re.findall(r"<a [^>]*data-nav=.*?</a>", nav, re.S)
        assert len(links) == 8
        for link in links:
            assert link.count("<span") == 2 and "nm-nav-num" in link and "nm-nav-label" in link
            assert link.count("<svg") == 1
            assert not re.search(r"badge|count|nm-chip|<hr|<div", link.replace("before:rounded-r-full", ""), re.I)
        assert "rounded-full" not in nav.replace("before:rounded-r-full", "") and "cmdk" not in nav
        assert nav.count('aria-current="page"') == 1

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_footer_shortcut_hint(self, client, lang):
        html = client.get(f"/?lang={lang}").text
        nav = _sidenav(html)
        assert {"flex", "flex-col"} <= _classes(_tag(html, 'id="sidenav"'))
        footer = nav.split('id="sidenav-footer"', 1)[1]
        assert {"nm-sidebar-footer", "mt-auto", "border-t", "dark:border-slate-800"} <= _classes(_tag(nav, 'id="sidenav-footer"'))
        assert re.search(r"<kbd data-sidebar-kbd[^>]*>Ctrl\+B</kbd>", footer)
        assert UI["sidebar_hint"][lang] in footer
        assert nav.index("</ul>") < nav.index('id="sidenav-footer"')

    def test_rail_hides_group_labels_and_footer_keeps_dividers(self, client):
        html = client.get("/?lang=en").text
        css = html.split("@media (min-width: 1024px) {", 1)[1].split("\n    }", 1)[0]
        assert re.search(r"html\.nm-sidebar-collapsed #sidenav \.nm-nav-group-label,\s*"
                         r"html\.nm-sidebar-collapsed #sidenav \.nm-sidebar-footer \{ display: none; \}", css)
        assert ".nm-nav-divider" in css and "nm-nav-divider { display: none" not in css

    def test_groups_come_from_nav_modules(self):
        starts = [(i + 1, m["group"]) for i, m in enumerate(web.NAV_MODULES) if m.get("group")]
        assert starts == [(1, "nav_group_migration"), (3, "nav_group_operations"), (6, "nav_group_analysis")]

    def test_app_js_mac_hint_never_touches_links(self):
        js = APP_JS.read_text(encoding="utf-8")
        assert '"[data-sidebar-kbd]"' in js and "⌘B" in js
        assert "data-nav" not in js and "innerHTML" not in js


# ----------------------------------------------------------------------------- settings


class TestSettingsMarkup:
    def test_search_and_export_in_coverage_header(self, client):
        html = client.get("/settings?lang=en").text
        head = html.split(UI["set_coverage"]["en"], 1)[1].split("<table", 1)[0]
        search = _tag(head, 'id="set-coverage-search"')
        assert 'type="search"' in search and "data-coverage-search" in search
        assert f'placeholder="{UI["set_cov_search"]["en"]}"' in search
        assert UI["set_cov_search_label"]["en"] in head
        export = head.split('id="set-coverage-export"', 1)[1].split("</button>", 1)[0]
        assert "data-coverage-export" in _tag(head, 'id="set-coverage-export"') and UI["set_cov_export"]["en"] in export
        assert head.index('id="set-tier-filter"') < head.index('id="set-coverage-search"')
        assert 'id="set-coverage-empty"' in html and UI["set_cov_none"]["en"] in html

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_rows_carry_lowercase_search_text(self, client, lang):
        html = client.get(f"/settings?lang={lang}").text
        rows = re.findall(r'<tr data-coverage-row="([^"]+)" data-tier="(\d)" data-search="([^"]*)">', html)
        assert len(rows) == 10
        for key, tier, text in rows:
            assert text == text.lower() and key in text and f"tier {tier}" in text
            assert UI[key][lang].lower().replace("&", "&amp;") in text

    def test_coverage_export_blob_is_safe_json(self, keyed_client):
        html = keyed_client.get("/settings?lang=en").text
        blob = html.split('<script type="application/json" id="set-coverage-data">', 1)[1].split("</script>", 1)[0]
        data = json.loads(blob)
        assert data["version"] == "0.6.16" and data["lang"] == "en" and len(data["rows"]) == 10
        assert set(data["rows"][0]) == {"tier", "key", "group", "c2h_percent", "h2c_percent", "not_supported"}
        assert API_KEY not in html and API_KEY[-4:] not in blob

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_labelled_light_dark_control(self, client, lang):
        html = client.get(f"/settings?lang={lang}").text
        assert "☀ / ☾" not in html and "onclick=" not in html
        group = html.split('id="set-theme"', 1)[1].split("</span></div>", 1)[0]
        for mode in ("light", "dark"):
            btn = group.split(f'id="set-theme-{mode}"', 1)[1].split("</button>", 1)[0]
            assert UI[f"set_theme_{mode}"][lang] in btn
            tag = _tag(group, f'id="set-theme-{mode}"')
            assert f'data-theme-set="{mode}"' in tag and 'aria-pressed="false"' in tag and "nm-btn" in tag
            assert "aria-pressed:bg-teal-50" in tag and "dark:aria-pressed:bg-teal-500/10" in tag
        assert 'data-lang-link="th"' in html.split('id="set-theme"', 1)[1]   # language buttons stay beside it


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestSettingsBehaviour:
    @pytest.fixture
    def report(self, set_report):
        return set_report

    def test_live_search(self, report):
        s = report["search"]
        assert s["acl"] == {"visible": ["cov_acl"], "empty_hidden": True}
        assert s["multi_term_tier1"] == ["cov_ospf"]
        assert s["cleared"]["visible"] == ["cov_system", "cov_ospf", "cov_rip", "cov_bgp", "cov_acl"]
        assert s["cleared"]["empty_hidden"]

    def test_search_combines_with_tier_pills(self, report):
        assert report["search"]["acl_tier1"] == {"visible": [], "empty_hidden": False}
        assert report["filters"]["1"]["visible"] == ["cov_system", "cov_ospf"]          # pills alone unchanged

    def test_export_json_with_toast(self, report):
        e = report["export"]
        assert re.fullmatch(r"netmigrate-rule-coverage-[\d-]+\.json", e["name"]) and e["type"] == "application/json"
        assert e["data"]["tool"] == "NetMigrate" and e["data"]["report"] == "rule_coverage_matrix"
        assert e["data"]["rows"][0]["key"] == "cov_system" and e["data"]["overall_percent"] == 100
        assert "api_key" not in json.dumps(e["data"]).lower()
        assert any("EXPORTED" in t for t in e["toasts"])

    def test_theme_control_drives_header_toggle(self, report):
        t = report["theme"]
        assert t["initial"] == ["light"]
        assert t["after_dark"] == {"pressed": ["dark"], "dark": True}
        assert t["dark_again_noop"] == {"pressed": ["dark"], "dark": True}
        assert t["after_header"] == {"pressed": ["light"], "dark": False}

    def test_settings_js_never_reads_the_key(self):
        js = SET_JS.read_text(encoding="utf-8")
        assert "masked-key" not in js and "llm_api_key\"" not in js and "innerHTML" not in js


# ----------------------------------------------------------------------------- hardware


class TestHardwareMarkup:
    def test_search_in_catalogue_header(self, client):
        html = client.get("/hardware?lang=en").text
        head = html.split('id="hw-catalog"', 1)[1].split("<table", 1)[0]
        search = _tag(head, 'id="hw-catalog-search"')
        assert 'type="search"' in search and "data-hw-search" in search
        assert f'placeholder="{UI["hw_cat_search"]["en"]}"' in search and UI["hw_cat_search_label"]["en"] in head
        assert head.index(UI["hw_catalog"]["en"]) < head.index('id="hw-catalog-search"') < head.index('id="hw-filters"')
        assert 'id="hw-catalog-empty"' in html and UI["hw_cat_none"]["en"] in html

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_rows_have_key_search_text_and_hidden_badge(self, client, lang):
        html = client.get(f"/hardware?lang={lang}").text
        body = html[html.index('id="hw-catalog-rows"'):html.index("</tbody>", html.index('id="hw-catalog-rows"'))]
        rows = re.findall(r'<tr data-hw-row data-vendor="[^"]+" data-kind="[^"]+" data-hw-key="([^"]+)" '
                          r'data-hw-display="([^"]+)"\s+data-search="([^"]+)"', body)
        assert [k for k, _, _ in rows] == list(CATALOG)
        for key, display, text in rows:
            m = CATALOG[key]
            assert display == m.display and text == text.lower() and key in text and m.display.lower() in text
        badges = re.findall(r'<span data-hw-selected-badge class="([^"]+)">✓ ([^<]+)</span>', body)
        assert len(badges) == len(CATALOG)
        assert all("hidden" in c.split() and "dark:bg-emerald-500/15" in c and t == UI["hw_selected"][lang] for c, t in badges)


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestHardwareBehaviour:
    @pytest.fixture
    def report(self, hw_report):
        return hw_report

    def test_live_search(self, report):
        s = report["search"]
        assert s["s5735"] == {"visible": ["s5735-l24t4x", "s5735-l48t4x"], "empty_hidden": True}
        assert s["multi_term"] == ["s5735-l24t4x", "s5735-l48t4x"]
        assert s["cleared"]["empty_hidden"] and len(s["cleared"]["visible"]) == 5

    def test_search_combines_with_pills(self, report):
        assert report["search"]["s5735_cisco"] == {"visible": [], "empty_hidden": False}

    def test_use_model_highlights_row_and_toasts(self, report):
        sel = report["selected"]
        assert sel["keys"] == ["s5735-l24t4x"] and sel["tinted"] and sel["badge_visible"] and sel["others_plain"]
        assert any("Model S5735-L24T4X SELECTED" in t for t in sel["toast"])
        assert report["use_model"]["tgt"] == "model" and report["use_model"]["model"] == "s5735-l24t4x"

    def test_highlight_follows_selection(self, report):
        assert report["selected_moves"] == {"keys": ["ar6120"], "old_badge_hidden": True}
        assert report["selected_by_select"] == ["c9200l-24t-4g"]


# ----------------------------------------------------------------------------- topology


class TestTopologyMarkup:
    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_copy_button_beside_ask_ai(self, client, lang):
        html = client.get(f"/topology?lang={lang}").text
        card = html.split(f'<h2 class="text-sm font-semibold">{UI["topo_ai_title"][lang]}</h2>', 1)[1].split("</div>", 1)[0]
        assert card.index('id="topo-ai-copy"') < card.index('id="topo-ai"')
        tag = _tag(card, 'id="topo-ai-copy"')
        assert "data-topo-ai-copy" in tag and "disabled" in tag and f'title="{UI["topo_ai_copy_tip"][lang]}"' in tag
        assert UI["topo_ai_copy"][lang] in card.split('id="topo-ai-copy"', 1)[1].split("</button>", 1)[0]

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_advisory_filter_in_header(self, client, lang):
        html = client.get(f"/topology?lang={lang}").text
        head = html.split(UI["adv_title"][lang], 1)[1].split('class="mt-4 grid', 1)[0]
        tag = _tag(head, 'id="adv-filter"')
        assert 'type="search"' in tag and "data-adv-filter" in tag and f'placeholder="{UI["adv_filter"][lang]}"' in tag
        assert UI["adv_filter_label"][lang] in head
        assert head.index('id="adv-filter"') < head.index('id="adv-device"') < head.index('id="adv-level"')
        for v in ("cisco_ios_xe", "huawei_vrp"):
            assert f'id="adv-count-{v}" data-adv-count="{v}"' in html

    def test_copy_and_download_use_the_full_advisory(self):
        js = TOPO_JS.read_text(encoding="utf-8")
        assert "NM.copy(advFull[v]" in js and 'advFull[v] || $("adv-" + v).textContent);' in js
        assert "innerHTML" not in js


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestTopologyBehaviour:
    @pytest.fixture
    def report(self, topo_report):
        return topo_report

    def test_ai_copy(self, report):
        c = report["ai_copy"]
        assert c["disabled_after_analyze"] and "AI_COPY_EMPTY" in c["empty_toast"] and c["clipboard_before"] == 0
        assert c["enabled_after_ai"] and c["clipboard"] == ["AI EXPLANATION TEXT"] and "COPIED" in c["copied_toast"]

    def test_filter_across_both_configs(self, report):
        a = report["adv_filter"]
        term = a["term"].lower()
        assert term and not term.startswith(("!", "#"))
        for vendor in ("cisco", "huawei"):
            full = a["full"][vendor].split("\n")
            hits = [line for line in full if term in line.lower()]
            shown = a[vendor]
            assert shown == ("\n".join(hits) if hits else "NO_MATCH"), vendor
            assert a["count_" + vendor] == f"{len(hits)}/{len(full)}"
        assert a["none"] == {"cisco": "NO_MATCH", "count": f"0/{len(a['full']['cisco'].split(chr(10)))}"}

    def test_filter_survives_level_change_and_clears(self, report):
        a = report["adv_filter"]
        kept = a["kept_after_level"]
        assert kept["value"] == a["term"] and all(a["term"].lower() in line.lower() for line in kept["cisco"].split("\n"))
        assert a["cleared"] == {"cisco": True, "huawei": True, "count": ""}


# ----------------------------------------------------------------------------- i18n, preserved hooks, version


class TestI18nAndPreserved:
    def test_new_keys_in_both_languages(self):
        for key in NEW_KEYS:
            assert set(UI[key]) == {"th", "en"}, key
            assert UI[key]["th"] and UI[key]["en"] and UI[key]["th"] != UI[key]["en"], key
            assert re.search(r"[฀-๿]", UI[key]["th"]), key
        for lang in ("th", "en"):
            d = ui_dict(lang)
            assert all(d[k] == UI[k][lang] for k in NEW_KEYS)

    def test_placeholders_match(self):
        for key in ("hw_selected_toast", "adv_filter_count"):
            th, en = (sorted(re.findall(r"\{\w+\}", UI[key][lang])) for lang in ("th", "en"))
            assert th == en and th, key

    @pytest.mark.parametrize("path", sorted(PRESERVED))
    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_existing_ids_and_data_attributes_kept(self, keyed_client, path, lang):
        html = keyed_client.get(f"{path}?lang={lang}").text
        for id_ in PRESERVED[path]:
            assert html.count(f'id="{id_}"') == 1, (path, id_)
        for attr in PRESERVED_DATA[path]:
            assert attr in html, (path, attr)

    @pytest.mark.parametrize("path,ids", [
        ("/settings", ("set-coverage-search", "set-coverage-export", "set-coverage-empty", "set-coverage-data",
                       "set-theme", "set-theme-light", "set-theme-dark")),
        ("/hardware", ("hw-catalog-search", "hw-catalog-empty")),
        ("/topology", ("topo-ai-copy", "adv-filter", "adv-count-cisco_ios_xe", "adv-count-huawei_vrp")),
    ])
    def test_new_ids_once(self, client, path, ids):
        html = client.get(f"{path}?lang=en").text
        for id_ in ids:
            assert html.count(f'id="{id_}"') == 1, (path, id_)

    @pytest.mark.parametrize("name", ["settings.html", "hardware.html", "topology.html"])
    def test_new_controls_have_dark_variants(self, name):
        src = (TEMPLATES / name).read_text(encoding="utf-8")
        for marker in {"settings.html": ('id="set-coverage-search"',), "hardware.html": ('id="hw-catalog-search"',),
                       "topology.html": ()}[name]:
            assert "dark:bg-slate-950" in _tag(src, marker) and "dark:border-slate-700" in _tag(src, marker)

    def test_asset_version(self, client):
        assert web.ASSET_VERSION == "0.6.16"
        for path, script in (("/settings", "settings"), ("/hardware", "hardware"), ("/topology", "topology")):
            html = client.get(f"{path}?lang=en").text
            assert f"/static/js/{script}.js?v=0.6.16" in html and "/static/js/app.js?v=0.6.16" in html
