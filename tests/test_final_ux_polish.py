"""Final UX polish: one-click cross-module pipeline (Single Conversion -> Hardware / Deploy), the Ctrl+K /
Cmd+K command palette, guided 3-step empty states, the window.showToast helper, and a sidebar that stays
free of count badges. Every DOM id / data-* attribute the page scripts used before stays in place.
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
            "cmdk_open", "cmdk_title", "cmdk_placeholder", "cmdk_empty", "cmdk_hint", "cmdk_group_modules",
            "cmdk_group_actions", "cmdk_theme", "cmdk_lang_en", "cmdk_lang_th", "toast_theme_dark",
            "toast_theme_light", "toast_copied", "toast_close", "guide_title", "guide_conv_1", "guide_conv_2",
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


def _palette(html: str) -> str:
    return html.split('<div id="cmdk"', 1)[1].split('id="nm-toasts"', 1)[0]


# ----------------------------------------------------------------------------- markup


class TestCommandPaletteMarkup:
    @pytest.mark.parametrize("path", PAGES)
    def test_every_page_has_palette_toasts_and_trigger(self, client, path):
        html = client.get(f"{path}?lang=en").text
        for id_ in ("cmdk", "cmdk-input", "cmdk-list", "cmdk-empty", "cmdk-open", "nm-toasts"):
            assert html.count(f'id="{id_}"') == 1, (path, id_)
        assert "data-cmdk " in html and "data-cmdk-backdrop" in html and "data-cmdk-open" in html
        # the palette script ships after the markup it drives
        assert html.index('id="cmdk"') < html.index("/static/js/app.js?v=")

    def test_dialog_and_combobox_semantics(self, client):
        html = client.get("/?lang=en").text
        tag = html.split('<div id="cmdk"', 1)[1].split(">", 1)[0]
        assert 'role="dialog"' in tag and 'aria-modal="true"' in tag and "hidden" in tag
        inp = html.split('<input id="cmdk-input"', 1)[1].split(">", 1)[0]
        assert 'role="combobox"' in inp and 'aria-controls="cmdk-list"' in inp
        assert 'id="cmdk-list" role="listbox"' in html

    def test_lists_eight_modules_theme_and_other_language(self, client):
        for lang, other in (("en", "th"), ("th", "en")):
            pal = _palette(client.get(f"/?lang={lang}").text)
            hrefs = re.findall(r'data-cmdk-href="([^"]+)"', pal)
            assert hrefs == [m["href"] for m in web.NAV_MODULES]
            assert pal.count('data-cmdk-action="theme"') == 1
            assert re.findall(r'data-cmdk-lang="([^"]+)"', pal) == [other]
            assert pal.count('role="option"') == 10
            for m in web.NAV_MODULES:
                assert html_escape(UI[m["key"]][lang], quote=False) in pal
            assert UI["cmdk_theme"][lang] in pal and UI[f"cmdk_lang_{other}"][lang] in pal

    def test_option_ids_unique(self, client):
        ids = re.findall(r'<li id="(cmdk-item-[^"]+)"', client.get("/?lang=en").text)
        assert len(ids) == 10 and len(set(ids)) == 10

    def test_dark_variants(self):
        pal = (TEMPLATES / "partials" / "command_palette.html").read_text(encoding="utf-8")
        assert "dark:bg-slate-900" in pal and "dark:aria-selected:bg-teal-500/15" in pal
        header = (TEMPLATES / "partials" / "header.html").read_text(encoding="utf-8")
        pill = header.split('id="cmdk-open"', 1)[1].split("</button>", 1)[0]
        assert "dark:hover:bg-slate-800" in pill and "Ctrl K" in pill

    def test_header_keeps_existing_controls(self, client):
        html = client.get("/?lang=en").text
        for id_ in ("nav-open", "health-badge", "health-dot", "health-text", "theme-toggle"):
            assert html.count(f'id="{id_}"') == 1, id_
        assert html.count("data-lang-link=") == 2
        assert html.index('id="cmdk-open"') < html.index('id="health-badge"')

    def test_palette_partial_included_at_column_zero(self):
        base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
        assert re.search(r'^\{% include "partials/command_palette\.html" %\}', base, re.M)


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
        assert web.ASSET_VERSION == "0.6.16"
        html = client.get("/?lang=en").text
        assert "/static/js/app.js?v=0.6.16" in html and "/static/js/convert.js?v=0.6.16" in html


# ----------------------------------------------------------------------------- real scripts (Node)


def _run(*args) -> dict:
    out = subprocess.run([NODE, *map(str, args)], capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.fixture(scope="module")
def shell():
    return _run(SHELL_HARNESS, APP_JS, HW_JS, "listed")


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestCommandPaletteBehaviour:
    def test_ctrl_k_opens_and_focuses(self, shell):
        p = shell["palette"]
        assert p["initially_hidden"] and p["plain_k_ignored"]
        assert p["ctrl_k_prevented"] and p["ctrl_k_opens"] and p["input_focused"]
        assert p["all_visible"] == 10 and p["first_selected"] == ["cmdk-item-1"]
        assert p["activedescendant"] == "cmdk-item-1"

    def test_cmd_k_and_toggle(self, shell):
        p = shell["palette"]
        assert p["cmd_k_opens"] and p["ctrl_k_toggles_closed"]

    def test_arrow_keys_wrap(self, shell):
        p = shell["palette"]
        assert p["after_down"] == ["cmdk-item-2"] and p["after_up_wrap"] == ["cmdk-item-lang-th"]

    def test_filter_and_enter_navigates(self, shell):
        p = shell["palette"]
        assert p["filter_hard"] == ["cmdk-item-8"] and p["filter_selected"] == ["cmdk-item-8"]
        assert p["enter_closes"] and p["assigned_after_enter"] == ["/hardware"]
        assert p["reopen_resets_query"] and p["deploy_href"] == "/deploy"
        assert p["number_filter"] == ["cmdk-item-4"]

    def test_no_match(self, shell):
        p = shell["palette"]
        assert p["no_match_empty_shown"] and p["no_match_selected"] == [] and p["no_match_enter_noop"]

    def test_escape_backdrop_and_pill(self, shell):
        p = shell["palette"]
        assert p["escape_closes"] and p["escape_restores_focus"]
        assert p["pill_opens"] and p["backdrop_closes"]

    def test_theme_action(self, shell):
        p = shell["palette"]
        assert p["theme_dark"] and p["theme_saved"] == "dark" and p["theme_closed"]
        assert "DARK_ON" in p["theme_toast"]

    def test_language_action_keeps_query(self, shell):
        p = shell["palette"]
        assert p["lang_visible"] == ["cmdk-item-lang-th"]
        assert p["lang_url"] == "/hardware?conversion=42&lang=th" and p["lang_event"]

    def test_mouse_and_click(self, shell):
        p = shell["palette"]
        assert p["mouse_selected"] == ["cmdk-item-3"]
        assert p["click_href"] == "/topology" and p["click_closes"]
        assert p["kbd_text"] == "Ctrl K"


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
