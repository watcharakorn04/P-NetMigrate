"""Final UX polish: one-click cross-module pipeline (Single Conversion -> Hardware / Deploy), guided
3-step empty states, the window.showToast helper, and a sidebar that stays
free of count badges. v0.6.18 removed the Ctrl+K command palette, its header pill and every global keyboard
shortcut, so the browser's own shortcuts are never intercepted. Every DOM id / data-* attribute the page scripts used before stays in place.
"""

from __future__ import annotations

import json
from html import escape as html_escape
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
FRONTEND = REPO / "frontend"
TEMPLATES = FRONTEND / "templates"
JS = FRONTEND / "static" / "js"
APP_JS, CONVERT_JS, HW_JS = JS / "app.js", JS / "convert.js", JS / "hardware.js"
SHELL_HARNESS = REPO / "tests" / "js" / "shell_harness.js"
ALIGN_HARNESS = REPO / "tests" / "js" / "align_harness.js"
NODE = shutil.which("node")

PAGES = ["/", "/batch", "/inventory", "/deploy", "/history", "/settings", "/topology", "/hardware"]
NEW_KEYS = ("pipeline_hardware", "pipeline_hardware_tip", "pipeline_deploy", "pipeline_deploy_tip", "pipeline_opening",
            "toast_copied", "toast_close", "guide_title", "guide_conv_1", "guide_conv_2",
            "guide_conv_3", "guide_hw_1", "guide_hw_2", "guide_hw_3")


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _sidenav(html: str) -> str:
    return html.split('id="sidenav"', 1)[1].split("</nav>", 1)[0]


REMOVED_KEYS = ("cmdk_open", "cmdk_title", "cmdk_placeholder", "cmdk_empty", "cmdk_hint", "cmdk_group_modules",
                "cmdk_group_actions", "cmdk_theme", "cmdk_lang_en", "cmdk_lang_th", "toast_theme_dark",
                "toast_theme_light", "sidebar_hint")


# ----------------------------------------------------------------------------- markup


class TestShortcutFreeShell:
    @pytest.mark.parametrize("path", PAGES)
    def test_every_page_has_toasts_but_no_palette(self, client, path):
        html = client.get(f"{path}?lang=en").text
        assert html.count('id="nm-toasts"') == 1, path
        assert "cmdk" not in html and "Ctrl K" not in html and "Ctrl+K" not in html, path
        assert "Ctrl+B" not in html and "data-sidebar-kbd" not in html and "<kbd" not in html, path
        # the toast region ships before the script that fills it
        assert html.index('id="nm-toasts"') < html.index("/static/js/app.js?v=")

    def test_palette_partial_removed(self):
        assert not (TEMPLATES / "partials" / "command_palette.html").exists()
        toasts = (TEMPLATES / "partials" / "toasts.html").read_text(encoding="utf-8")
        assert 'id="nm-toasts"' in toasts and "cmdk" not in toasts

    def test_header_keeps_existing_controls(self, client):
        html = client.get("/?lang=en").text
        for id_ in ("nav-open", "health-badge", "health-dot", "health-text", "theme-toggle"):
            assert html.count(f'id="{id_}"') == 1, id_
        assert html.count("data-lang-link=") == 2
        assert html.index('id="health-badge"') < html.index("data-lang-link=") < html.index('id="theme-toggle"')

    def test_toasts_partial_included_at_column_zero(self):
        base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
        assert re.search(r'^\{% include "partials/toasts\.html" %\}', base, re.M)
        assert "command_palette" not in base

    def test_removed_keys_are_gone(self):
        for key in REMOVED_KEYS:
            assert key not in UI, key

    def test_app_js_has_no_global_shortcuts(self):
        js = APP_JS.read_text(encoding="utf-8")
        assert "ctrlKey" not in js and "metaKey" not in js and "cmdk" not in js and "Ctrl+B" not in js


class TestSidebarStaysClean:
    @pytest.mark.parametrize("path", PAGES)
    def test_no_count_badges_in_sidebar(self, client, path):
        nav = _sidenav(client.get(f"{path}?lang=en").text)
        assert nav.count("data-nav=") == 8
        # each link: the module number, the icon and the label — nothing else
        links = re.findall(r"<a [^>]*data-nav=.*?</a>", nav, re.S)
        assert len(links) == 8
        for link in links:
            assert link.count("<span") == 2, link
            assert not re.search(r"badge|count|nm-chip|rounded-full", link, re.I), link
        assert "data-nav-count" not in nav and "cmdk" not in nav

    def test_scripts_never_write_to_the_sidebar(self):
        for path in (APP_JS, CONVERT_JS, HW_JS):
            js = path.read_text(encoding="utf-8")
            assert "data-nav" not in js and "nav-count" not in js, path.name
        assert 'getElementById("sidenav")' in APP_JS.read_text(encoding="utf-8")  # only the mobile drawer toggle


class TestPipelineMarkup:
    def test_buttons_beside_copy_and_download(self, client):
        for lang in ("en", "th"):
            html = client.get(f"/?lang={lang}").text
            header = html.split('id="result-card"', 1)[1].split('id="result-drawers"', 1)[0]
            order = ["copy-btn", "download-btn", "pipeline-hardware", "pipeline-deploy", "history-link"]
            pos = [header.index(f'id="{i}"') for i in order]
            assert pos == sorted(pos)
            for key, id_ in (("pipeline_hardware", "pipeline-hardware"), ("pipeline_deploy", "pipeline-deploy")):
                a = header.split(f'id="{id_}"', 1)[1].split("</a>", 1)[0]
                assert UI[key][lang] in a and "hidden" in a.split(">", 1)[0] and "dark:" in a

    def test_data_attributes(self, client):
        html = client.get("/?lang=en").text
        assert 'data-pipeline="hardware"' in html and 'data-pipeline="deploy"' in html

    def test_js_builds_query_string_links(self):
        js = CONVERT_JS.read_text(encoding="utf-8")
        assert '"/hardware?conversion="' in js and '"/deploy?conversion="' in js
        assert "encodeURIComponent(id)" in js and "renderPipeline(r)" in js


class TestHardwarePreselect:
    @pytest.mark.parametrize("query", ["conversion=42", "history_id=42"])
    def test_server_validates_into_data_attribute(self, client, query):
        html = client.get(f"/hardware?lang=en&{query}").text
        assert 'id="hw-form" data-preselect="42"' in html

    @pytest.mark.parametrize("query", ["", "conversion=abc", "conversion=1%3Cscript%3E", "conversion=-3"])
    def test_invalid_ids_are_dropped(self, client, query):
        html = client.get(f"/hardware?lang=en&{query}").text
        assert 'id="hw-form" data-preselect=""' in html
        assert "<script>" not in html.split('id="hw-form"', 1)[1].split(">", 1)[0]

    def test_deploy_preselect_unchanged(self, client):
        assert 'data-preselect="42"' in client.get("/deploy?lang=en&conversion=42").text


class TestGuidedEmptyStates:
    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_single_conversion(self, client, lang):
        html = client.get(f"/?lang={lang}").text
        empty = html.split('id="result-empty"', 1)[1].split('id="result-align"', 1)[0]
        assert "data-guided-empty" in empty and empty.count("data-guide-step=") == 3
        for key in ("guide_title", "guide_conv_1", "guide_conv_2", "guide_conv_3", "result_empty"):
            assert html_escape(UI[key][lang]).replace("&quot;", "&#34;") in empty, key
        assert empty.count("<svg") == 3 and "dark:bg-slate-800/40" in empty

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_hardware(self, client, lang):
        html = client.get(f"/hardware?lang={lang}").text
        empty = html.split('id="hw-empty"', 1)[1].split('id="hw-result"', 1)[0]
        assert "data-guided-empty" in empty and empty.count("data-guide-step=") == 3
        for key in ("guide_title", "guide_hw_1", "guide_hw_2", "guide_hw_3", "hw_empty"):
            assert html_escape(UI[key][lang]).replace("&quot;", "&#34;") in empty, key

    def test_ids_kept_once(self, client):
        assert client.get("/?lang=en").text.count('id="result-empty"') == 1
        assert client.get("/hardware?lang=en").text.count('id="hw-empty"') == 1


class TestI18nAndVersion:
    def test_new_keys_bilingual(self):
        for key in NEW_KEYS:
            assert UI[key]["en"].strip() and UI[key]["th"].strip() and UI[key]["en"] != UI[key]["th"], key

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_keys_reach_the_browser(self, lang):
        d = ui_dict(lang)
        for key in NEW_KEYS:
            assert d[key] == UI[key][lang]

    def test_every_js_key_is_defined(self):
        keys = set(ui_dict("en"))
        for path in (APP_JS, CONVERT_JS, HW_JS):
            used = set(re.findall(r"\bT\.([a-z0-9_]+)", path.read_text(encoding="utf-8")))
            assert used <= keys, (path.name, used - keys)

    def test_asset_version(self, client):
        assert web.ASSET_VERSION == "0.6.19"
        html = client.get("/?lang=en").text
        assert "/static/js/app.js?v=0.6.19" in html and "/static/js/convert.js?v=0.6.19" in html


# ----------------------------------------------------------------------------- real scripts (Node)


def _run(*args) -> dict:
    out = subprocess.run([NODE, *map(str, args)], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def shell():
    return _run(SHELL_HARNESS, APP_JS, HW_JS, "listed")


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestNoGlobalShortcuts:
    def test_ctrl_and_cmd_k_reach_the_browser(self, shell):
        k = shell["shortcuts"]
        assert k["ctrl_k_ignored"] and k["cmd_k_ignored"] and k["no_navigation"]

    def test_ctrl_and_cmd_b_reach_the_browser(self, shell):
        k = shell["shortcuts"]
        assert k["ctrl_b_ignored"] and k["cmd_b_ignored"] and k["drawer_untouched"]

    def test_plain_keys_and_no_palette_lookup(self, shell):
        k = shell["shortcuts"]
        assert k["plain_keys_ignored"] and k["no_palette_lookup"]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestToastBehaviour:
    def test_success_toast_is_text_only(self, shell):
        s = shell["toast"]["success"]
        assert s["role"] == "status" and s["kind"] == "success" and s["dark"]
        assert s["text"] == "<img src=x onerror=alert(1)>" and s["no_html"]
        assert s["close_label"] == "DISMISS"

    def test_kinds_and_guards(self, shell):
        t = shell["toast"]
        assert t["error_role"] == "alert" and t["unknown_kind"] == "info" and t["empty_returns_null"]

    def test_stack_limit_and_dismissal(self, shell):
        t = shell["toast"]
        assert t["max_kept"] == 4 and t["oldest_dropped"]
        assert t["auto_dismissed"] and t["close_button"]

    def test_shared_copy_helper_toasts(self, shell):
        t = shell["toast"]
        assert t["copy_toast"] == ["success:COPIED_TOAST"] and t["copy_clipboard"] == ["show run"]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestHardwarePreselectBehaviour:
    def test_listed_conversion_selected(self, shell):
        h = shell["hardware"]
        assert h["value"] == "42" and h["options"] == ["", "43", "42"]
        assert h["src"] == "history" and not h["picker_hidden"] and h["text_hidden"]

    def test_older_conversion_gets_its_own_option(self):
        h = _run(SHELL_HARNESS, APP_JS, HW_JS, "missing")["hardware"]
        assert h["value"] == "77" and h["options"] == ["", "43", "42", "77"] and h["extra_option"] == ["#77"]
        assert h["src"] == "history"


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestSidebarBehaviour:
    def test_shell_never_touches_sidebar(self, shell):
        s = shell["sidebar"]
        assert not s["children_added"] and s["nav_selectors"] == [] and s["nav_links_untouched"]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestPipelineBehaviour:
    def test_saved_conversion_shows_pipeline(self):
        p = _run(ALIGN_HARNESS, CONVERT_JS, "pipeline")["pipeline"]
        assert p["hardware"] == {"href": "/hardware?conversion=42", "hidden": False, "flex": True}
        assert p["deploy"] == {"href": "/deploy?conversion=42", "hidden": False, "flex": True}
        assert p["history"] == "/history/42"
        assert p["toasts"] == [["success", "COPIED_TOAST"], ["info", "OPENING"]]

    def test_unsaved_conversion_hides_pipeline(self):
        p = _run(ALIGN_HARNESS, CONVERT_JS, "pipeline-unsaved")["pipeline"]
        assert p["hardware"]["hidden"] and p["deploy"]["hidden"]
        assert not p["hardware"]["flex"] and not p["deploy"]["flex"]
