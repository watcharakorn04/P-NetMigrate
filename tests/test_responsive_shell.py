"""v0.6.15 responsive, collapsible shell: a header sidebar toggle (+ Ctrl+B / Cmd+B) that opens a slide-over drawer
with a dimmed backdrop below lg (1024px) and collapses the sidebar to an icon-only mini rail at lg and up (persisted in
localStorage["nm_sidebar_collapsed"], restored before first paint), a compact mobile top bar, and responsive content
containers on all 8 modules. Every existing id / data-* attribute stays, and the sidebar links stay free of count badges.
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
TEMPLATES = REPO / "frontend" / "templates"
PARTIALS = TEMPLATES / "partials"
JS = REPO / "frontend" / "static" / "js"
APP_JS, HW_JS = JS / "app.js", JS / "hardware.js"
SHELL_HARNESS = REPO / "tests" / "js" / "shell_harness.js"
NODE = shutil.which("node")

PAGES = ["/", "/batch", "/inventory", "/deploy", "/history", "/settings", "/topology", "/hardware"]
SIDEBAR_KEYS = ("sidebar_toggle", "sidebar_open", "sidebar_close", "sidebar_collapse", "sidebar_expand")
SHELL_IDS = ("nav-open", "nav-backdrop", "sidenav", "cmdk-open", "health-badge", "health-dot", "health-text",
             "theme-toggle", "cmdk", "cmdk-input", "nm-toasts")


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _tag(html: str, marker: str) -> str:
    """The opening tag that contains `marker`."""
    i = html.index(marker)
    start = i if marker.startswith("<") else html.rindex("<", 0, i)
    return html[start:html.index(">", i) + 1]


def _classes(tag: str) -> set[str]:
    return set(re.search(r'class="([^"]*)"', tag).group(1).split())


def _sidenav(html: str) -> str:
    return html.split('id="sidenav"', 1)[1].split("</nav>", 1)[0]


# ----------------------------------------------------------------------------- markup


class TestSidebarToggleMarkup:
    @pytest.mark.parametrize("path", PAGES)
    def test_shell_ids_preserved_once_per_page(self, client, path):
        html = client.get(f"{path}?lang=en").text
        for id_ in SHELL_IDS:
            assert html.count(f'id="{id_}"') == 1, (path, id_)
        header = html.split('<header class="sticky', 1)[1].split("</header>", 1)[0]
        assert header.count("data-lang-link=") == 2 and "data-cmdk-open" in header and 'id="main-content"' in html

    def test_toggle_visible_at_every_width(self, client):
        btn = _tag(client.get("/?lang=en").text, 'id="nav-open"')
        cls = _classes(btn)
        assert "lg:hidden" not in cls and "hidden" not in cls
        assert 'type="button"' in btn and "data-sidebar-toggle" in btn
        assert 'aria-controls="sidenav"' in btn and 'aria-expanded="false"' in btn
        assert "(Ctrl+B)" in btn

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_toggle_labels_translated(self, client, lang):
        btn = _tag(client.get(f"/?lang={lang}").text, 'id="nav-open"')
        assert f'aria-label="{UI["sidebar_toggle"][lang]}"' in btn
        assert f'title="{UI["sidebar_toggle"][lang]} (Ctrl+B)"' in btn
        for name in ("open", "close", "collapse", "expand"):
            assert f'data-label-{name}="{UI["sidebar_" + name][lang]}"' in btn, name

    def test_toggle_icons_switch_at_lg(self, client):
        html = client.get("/?lang=en").text
        btn = html.split('id="nav-open"', 1)[1].split("</button>", 1)[0]
        svgs = re.findall(r'<svg class="([^"]*)"', btn)
        assert len(svgs) == 2
        assert "lg:hidden" in svgs[0].split()                       # hamburger: drawer below lg
        assert {"hidden", "lg:block"} <= set(svgs[1].split())        # panel icon: mini rail at lg+
        assert btn.count('aria-hidden="true"') == 2

    def test_toggle_has_dark_variants(self):
        header = (PARTIALS / "header.html").read_text(encoding="utf-8")
        btn = header.split('id="nav-open"', 1)[1].split("</button>", 1)[0]
        assert "dark:hover:bg-slate-800" in btn and "dark:text-slate-400" in btn

    def test_toggle_comes_first_in_top_bar(self, client):
        html = client.get("/?lang=en").text
        assert html.index('<header class="sticky') < html.index('id="nav-open"') < html.index('href="/" class="flex')


class TestDrawerAndRailMarkup:
    def test_drawer_off_canvas_below_lg(self, client):
        nav = _classes(_tag(client.get("/?lang=en").text, 'id="sidenav"'))
        assert {"fixed", "inset-y-0", "left-0", "-translate-x-full", "lg:translate-x-0", "lg:sticky", "lg:top-14"} <= nav
        assert {"w-72", "max-w-[85vw]", "lg:w-64", "xl:w-72", "lg:shrink-0"} <= nav
        assert {"transition-[transform,width]", "duration-200", "overflow-x-hidden"} <= nav
        assert {"dark:bg-slate-900", "dark:border-slate-800"} <= nav

    def test_drawer_sits_above_backdrop_above_header(self, client):
        html = client.get("/?lang=en").text
        nav, backdrop = _classes(_tag(html, 'id="sidenav"')), _classes(_tag(html, 'id="nav-backdrop"'))
        header = _classes(_tag(html, '<header class="sticky'))
        assert "z-30" in header and "z-40" in backdrop and "z-50" in nav and "lg:z-0" in nav

    def test_backdrop_dims_and_blurs(self, client):
        tag = _tag(client.get("/?lang=en").text, 'id="nav-backdrop"')
        assert {"fixed", "inset-0", "hidden", "bg-slate-950/50", "backdrop-blur-sm", "lg:hidden"} <= _classes(tag)
        assert 'aria-hidden="true"' in tag

    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_nav_landmark_labelled(self, client, lang):
        assert f'aria-label="{UI["menu"][lang]}"' in _tag(client.get(f"/?lang={lang}").text, 'id="sidenav"')

    def test_rail_css_shrinks_to_w16_and_hides_labels_on_desktop_only(self, client):
        html = client.get("/?lang=en").text
        css = html.split("@media (min-width: 1024px) {", 1)[1].split("\n    }", 1)[0]
        assert "html.nm-sidebar-collapsed #sidenav { width: 4rem; }" in css           # Tailwind w-16
        assert re.search(r"html\.nm-sidebar-collapsed #sidenav \.nm-nav-num,\s*html\.nm-sidebar-collapsed #sidenav "
                         r"\.nm-nav-label \{ display: none; \}", css)
        assert "justify-content: center" in css
        assert "prefers-reduced-motion" in html

    def test_rail_restored_before_first_paint(self, client):
        html = client.get("/?lang=en").text
        restore = 'localStorage.getItem("nm_sidebar_collapsed") === "1"'
        assert html.count(restore) == 1
        assert html.index(restore) < html.index("cdn.tailwindcss.com") < html.index("<body")
        assert 'classList.add("nm-sidebar-collapsed")' in html

    @pytest.mark.parametrize("path", PAGES)
    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_links_have_native_tooltips_and_rail_hooks(self, client, path, lang):
        nav = _sidenav(client.get(f"{path}?lang={lang}").text)
        links = re.findall(r"<a [^>]*data-nav=.*?</a>", nav, re.S)
        assert len(links) == 8
        for link, mod in zip(links, web.NAV_MODULES):
            label = UI[mod["key"]][lang].replace("&", "&amp;")
            assert f'title="{label}"' in link, link
            assert "nm-nav-link" in link and "nm-nav-num" in link and "nm-nav-label" in link

    @pytest.mark.parametrize("path", PAGES)
    def test_sidebar_links_still_badge_free(self, client, path):
        nav = _sidenav(client.get(f"{path}?lang=en").text)
        links = re.findall(r"<a [^>]*data-nav=.*?</a>", nav, re.S)
        for link in links:
            assert link.count("<span") == 2, link                 # number + label, nothing added
            assert not re.search(r"badge|count|nm-chip|rounded-full", link.replace("before:rounded-r-full", ""), re.I)
        assert nav.count("aria-current=\"page\"") == 1 and "data-nav-count" not in nav


class TestResponsiveHeader:
    def test_subtitle_hidden_below_sm(self, client):
        html = client.get("/?lang=en").text
        i = html.index(UI["app_tagline"]["en"], html.index('<header class="sticky'))
        tag = html[html.rindex("<span", 0, i):i]
        assert {"hidden", "sm:block"} <= _classes(tag)

    def test_search_compacts_to_icon_button(self, client):
        html = client.get("/?lang=en").text
        pill = html.split('id="cmdk-open"', 1)[1].split("</button>", 1)[0]
        cls = _classes(_tag(html, 'id="cmdk-open"'))
        assert {"p-1.5", "rounded-md", "sm:rounded-full", "sm:px-2.5", "sm:py-1"} <= cls
        label = re.search(r'<span class="([^"]*)">' + re.escape(UI["cmdk_open"]["en"]), pill).group(1).split()
        assert "hidden" in label and "md:inline" in label
        kbd = re.search(r'<kbd data-cmdk-kbd class="([^"]*)"', pill).group(1).split()
        assert "hidden" in kbd and "sm:inline" in kbd
        assert 'aria-label="' + UI["cmdk_open"]["en"] + '"' in _tag(html, 'id="cmdk-open"')

    def test_top_bar_never_wraps(self, client):
        html = client.get("/?lang=en").text
        bar = _classes(_tag(html, '<div class="flex h-14'))
        assert {"min-w-0", "gap-2", "sm:gap-3", "px-3", "sm:px-4"} <= bar
        controls = _classes(_tag(html, '<div class="ml-auto flex shrink-0'))
        assert {"shrink-0", "gap-1.5", "sm:gap-2"} <= controls
        assert "truncate" in html.split('href="/" class="flex min-w-0', 1)[1].split("</a>", 1)[0]
        health = _classes(_tag(html, 'id="health-badge"'))
        assert "hidden" in health and "sm:inline-flex" in health


class TestResponsiveContainers:
    @pytest.mark.parametrize("path", PAGES)
    def test_main_never_overflows_horizontally(self, client, path):
        html = client.get(f"{path}?lang=en").text
        main = _classes(_tag(html, "<main"))
        # overflow-x-clip (not -hidden): same no-horizontal-overflow result, but keeps position: sticky working
        # for descendants such as the Deployment live log (xl:sticky)
        assert {"min-w-0", "flex-1", "overflow-x-clip"} <= main
        assert "flex min-w-0" in html.split("</header>", 1)[1].split("<nav", 1)[0]

    @pytest.mark.parametrize("path", PAGES)
    def test_every_table_scrolls_inside_its_card(self, client, path):
        html = client.get(f"{path}?lang=en").text.split("<main", 1)[1]
        for m in re.finditer(r"<table", html):
            before = html[max(0, m.start() - 400):m.start()]
            assert "overflow-x-auto" in before, (path, html[m.start():m.start() + 80])

    @pytest.mark.parametrize("path,marker", [
        ("/history", 'id="h-export"'), ("/history", 'id="h-count"'), ("/inventory", 'id="inv-save"'),
        ("/inventory", 'id="inv-reset"'), ("/", 'id="select-all"'), ("/hardware", 'name="hw-src"'),
        ("/hardware", 'name="hw-tgt"'), ("/deploy", 'name="dep-src"'), ("/deploy", "{{ t('dep_log') }}"),
    ])
    def test_toolbars_wrap(self, client, path, marker):
        if marker.startswith("{{"):
            html = (TEMPLATES / "deploy.html").read_text(encoding="utf-8")
        else:
            html = client.get(f"{path}?lang=en").text
        i = html.index(marker)
        row = html[html.rindex('<div class="', 0, i):i]
        assert "flex-wrap" in _classes(row + '">'), (path, marker)

    def test_settings_labels_narrower_on_phones(self, client):
        html = client.get("/settings?lang=en").text
        assert html.count('<dt class="w-28 shrink-0 sm:w-40') == 6 and '<dt class="w-40 shrink-0' not in html


class TestI18nAndVersion:
    def test_sidebar_keys_in_both_languages(self):
        for key in SIDEBAR_KEYS:
            assert set(UI[key]) == {"th", "en"}, key
            assert UI[key]["th"] and UI[key]["en"] and UI[key]["th"] != UI[key]["en"], key
            assert re.search(r"[฀-๿]", UI[key]["th"]), key        # real Thai text
        for lang in ("th", "en"):
            d = ui_dict(lang)
            assert all(d[k] == UI[k][lang] for k in SIDEBAR_KEYS)

    def test_asset_version(self, client):
        assert web.ASSET_VERSION == "0.6.15"
        html = client.get("/?lang=en").text
        assert "/static/js/app.js?v=0.6.15" in html

    def test_app_js_never_writes_to_sidebar_links(self):
        js = APP_JS.read_text(encoding="utf-8")
        assert "data-nav" not in js and "nav-count" not in js and "innerHTML" not in js
        assert '"nm_sidebar_collapsed"' in js and '"nm-sidebar-collapsed"' in js
        assert 'matchMedia("(min-width: 1024px)")' in js


# ----------------------------------------------------------------------------- behaviour (Node harness)


@pytest.fixture(scope="module")
def sidebar():
    proc = subprocess.run([NODE, str(SHELL_HARNESS), str(APP_JS), str(HW_JS), "listed"],
                          capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert proc.returncode == 0, proc.stderr
    report = json.loads(proc.stdout)
    report["sidebar_toggle"]["_clean"] = report["sidebar"]
    return report["sidebar_toggle"]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestMobileDrawerBehaviour:
    def test_uses_lg_breakpoint_and_exposes_api(self, sidebar):
        assert sidebar["media_query"] == "(min-width: 1024px)" and sidebar["api"]

    def test_closed_initially(self, sidebar):
        m = sidebar["mobile_initial"]
        assert not m["open"] and not m["backdrop"]
        assert m["btn"] == {"expanded": "false", "label": "Open menu", "title": "Open menu (Ctrl+B)"}

    def test_toggle_opens_drawer_with_backdrop(self, sidebar):
        m = sidebar["mobile_after_click"]
        assert m["open"] and m["backdrop"] and m["body_locked"] and not m["rail"] and m["focus_first_link"]
        assert m["btn"]["expanded"] == "true" and m["btn"]["label"] == "Close menu"

    def test_backdrop_click_closes_and_restores_focus(self, sidebar):
        b = sidebar["backdrop_closes"]
        assert not b["open"] and not b["backdrop"] and not b["body_locked"] and b["focus_back_to_toggle"]
        assert b["btn"]["expanded"] == "false"

    def test_escape_closes(self, sidebar):
        e = sidebar["escape_closes"]
        assert not e["open"] and not e["backdrop"] and e["prevented"]
        assert sidebar["escape_when_closed_ignored"]

    def test_link_click_closes(self, sidebar):
        assert sidebar["link_click_closes"] and sidebar["non_link_click_keeps_open"]

    def test_palette_and_drawer_cooperate(self, sidebar):
        assert sidebar["ctrl_b_ignored_while_palette_open"] and sidebar["palette_closes_drawer"]

    def test_mobile_never_touches_rail_preference(self, sidebar):
        assert sidebar["mobile_never_sets_rail"]

    def test_growing_to_desktop_closes_drawer(self, sidebar):
        assert sidebar["resize_closes_drawer"]

    def test_saved_rail_does_not_shrink_mobile_drawer(self, sidebar):
        assert sidebar["mobile_btn_after_resize"]["label"] == "Open menu"
        assert sidebar["mobile_drawer_with_rail_saved"]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestShortcutBehaviour:
    def test_ctrl_b_and_cmd_b(self, sidebar):
        assert sidebar["ctrl_b_prevented"] and sidebar["ctrl_b_opens"] and sidebar["cmd_b_closes"]

    def test_other_combinations_ignored(self, sidebar):
        assert sidebar["plain_b_ignored"] and sidebar["ctrl_shift_b_ignored"] and sidebar["ctrl_alt_b_ignored"]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestDesktopRailBehaviour:
    def test_expanded_initially(self, sidebar):
        d = sidebar["desktop_initial"]
        assert not d["rail"]
        assert d["btn"] == {"expanded": "true", "label": "Collapse sidebar", "title": "Collapse sidebar (Ctrl+B)"}

    def test_toggle_collapses_and_persists(self, sidebar):
        d = sidebar["desktop_after_click"]
        assert d["rail"] and d["saved"] == "1" and d["drawer_untouched"]
        assert d["btn"]["expanded"] == "false" and d["btn"]["label"] == "Expand sidebar"

    def test_toggle_again_expands_and_persists(self, sidebar):
        d = sidebar["desktop_expand"]
        assert not d["rail"] and d["saved"] == "0" and d["btn"]["label"] == "Collapse sidebar"

    def test_shortcut_toggles_rail(self, sidebar):
        assert sidebar["desktop_ctrl_b_prevented"]
        assert sidebar["desktop_ctrl_b"] == {"rail": True, "saved": "1"}
        assert sidebar["desktop_cmd_b"] == {"rail": False, "saved": "0"}

    def test_escape_does_not_expand_rail(self, sidebar):
        assert sidebar["desktop_escape_keeps_rail"]

    def test_sidebar_links_untouched(self, sidebar):
        c = sidebar["_clean"]
        assert not c["children_added"] and c["nav_selectors"] == [] and c["nav_links_untouched"]
