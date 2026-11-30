"""v0.6.17 UI motion, made clearly visible in v0.6.19: spring-like easing, entrance keyframes and micro-interactions.

One deceleration curve (`--nm-ease: cubic-bezier(0.22, 1, 0.36, 1)`) drives the sidebar (340ms width) and its labels
(250ms fade/slide instead of display:none), a 380ms `translateY(14px) scale(0.992)` page entrance on #main-content,
a 420ms first-load cascade of its top-level panels (`.nm-stagger`, removed by app.js afterwards), a 250ms backdrop
opacity + blur fade, 280ms in / 240ms out toasts, hover nudges on sidebar links and hover lifts on KPI tiles.
`prefers-reduced-motion: reduce` turns the keyframes off, makes transitions near-instant and removes toasts at once.
Open/closed state is still driven by the `hidden` class, so every existing id / data-* hook and behaviour test keeps
working, and sidebar links still carry no count badges.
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
from backend.main import app

REPO = Path(__file__).resolve().parent.parent
PARTIALS = REPO / "frontend" / "templates" / "partials"
JS = REPO / "frontend" / "static" / "js"
APP_JS, HW_JS = JS / "app.js", JS / "hardware.js"
SHELL_HARNESS = REPO / "tests" / "js" / "shell_harness.js"
NODE = shutil.which("node")

PAGES = ["/", "/batch", "/inventory", "/deploy", "/history", "/settings", "/topology", "/hardware"]
EASE = "ease-[cubic-bezier(0.22,1,0.36,1)]"
SHELL_IDS = ("nav-open", "nav-backdrop", "sidenav", "health-badge", "health-dot",
             "health-pulse", "health-text", "theme-toggle", "app-version", "nm-toasts", "main-content")
SHELL_DATA = ("data-nav=", "data-nav-group=", 'data-lang-link="th"', 'data-lang-link="en"', "data-label-open=", "data-label-collapse=")


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


def _tag(html: str, marker: str) -> str:
    i = html.index(marker)
    start = i if marker.startswith("<") else html.rindex("<", 0, i)
    return html[start:html.index(">", i) + 1]


def _classes(tag: str) -> set[str]:
    return set(re.search(r'class="([^"]*)"', tag).group(1).split())


def _css() -> str:
    return (PARTIALS / "styles.html").read_text(encoding="utf-8")


def _reduced_block(css: str) -> str:
    start = css.index("@media (prefers-reduced-motion: reduce) {")
    return css[start:css.index("\n    }", start)]


class TestMotionTokensAndKeyframes:
    def test_spring_curve_variable(self):
        css = _css()
        assert "--nm-ease: cubic-bezier(0.22, 1, 0.36, 1);" in css
        assert "0.16,1,0.3,1" not in css and "0.16, 1, 0.3, 1" not in css

    def test_page_enter_keyframe(self):
        css = _css()
        assert re.search(r"@keyframes nmPageEnter \{ from \{ opacity: 0; transform: translateY\(14px\) scale\(0\.992\); \} "
                         r"to \{ opacity: 1; transform: translateY\(0\) scale\(1\); \} \}", css)
        assert "--nm-dur-page: 380ms" in css
        assert ".nm-page-enter { animation: nmPageEnter var(--nm-dur-page) var(--nm-ease) backwards; }" in css

    def test_stagger_cascade(self):
        css = _css()
        assert "--nm-dur-stagger: 420ms" in css and "@keyframes nmStaggerIn" in css
        sel = "#main-content.nm-stagger > div, #main-content.nm-stagger > section, #main-content.nm-stagger > form {"
        rule = css.split(sel, 1)[1].split("}", 1)[0]
        assert "animation: nmStaggerIn var(--nm-dur-stagger) var(--nm-ease) backwards;" in rule
        assert "var(--nm-stagger-i" in rule
        delays = re.findall(r"#main-content\.nm-stagger > :nth-child\((\d)\) \{ --nm-stagger-i: (\d); \}", css)
        assert [(int(a), int(b)) for a, b in delays] == [(1, 0), (2, 1), (3, 2), (4, 3), (5, 4)]

    def test_no_palette_keyframes(self):
        css = _css()
        assert "--nm-dur-fast: 200ms" in css
        assert "nmPopIn" not in css and "data-cmdk" not in css

    def test_toast_in_and_out(self):
        css = _css()
        assert "--nm-dur-toast-in: 280ms" in css and "--nm-dur-toast-out: 240ms" in css
        assert "@keyframes nmToastIn { from { opacity: 0; transform: translateY(16px) scale(0.95); }" in css
        assert "@keyframes nmToastOut" in css
        assert "animation: nmToastIn var(--nm-dur-toast-in) var(--nm-ease) both;" in css
        assert re.search(r"\.nm-toast\.nm-toast-leaving \{[^}]*animation: nmToastOut var\(--nm-dur-toast-out\) var\(--nm-ease\) forwards;", css)

    def test_backdrop_fades_opacity_and_blur(self):
        css = _css()
        assert "--nm-dur-backdrop: 250ms" in css
        kf = css.split("@keyframes nmBackdropIn", 1)[1].split("\n", 1)[0]
        assert "opacity: 0" in kf and "backdrop-filter: blur(0)" in kf and "backdrop-filter: blur(4px)" in kf
        assert "#nav-backdrop { animation: nmBackdropIn var(--nm-dur-backdrop) var(--nm-ease) backwards; }" in css

    def test_toast_exit_duration_matches_js(self):
        assert "var TOAST_EXIT_MS = 240;" in APP_JS.read_text(encoding="utf-8")

    def test_sidebar_labels_transition(self):
        css = _css()
        assert "--nm-dur-shell: 340ms" in css and "--nm-dur-label: 250ms" in css
        sel = "#sidenav .nm-nav-num, #sidenav .nm-nav-label, #sidenav .nm-nav-group-label {"
        rule = css.split(sel, 1)[1].split("}", 1)[0]
        assert "opacity var(--nm-dur-label) var(--nm-ease)" in rule and "transform var(--nm-dur-label) var(--nm-ease)" in rule
        rail = css.split("@media (min-width: 1024px) {", 1)[1].split("\n    }", 1)[0]
        assert "display: none" not in rail                    # labels fade/slide, never snap

    def test_kpi_tiles_lift(self):
        css = _css()
        line = css.split('.nm-kpi, #main-content dl[id$="-summary"] > div {', 1)[1].split("}", 1)[0]
        for util in ("transition-all", "duration-200", EASE, "hover:-translate-y-0.5", "hover:shadow-md"):
            assert util in line, util


class TestReducedMotion:
    def test_keyframes_disabled(self):
        block = _reduced_block(_css())
        for sel in (".nm-page-enter", "#main-content.nm-stagger > *", "#nav-backdrop", ".nm-toast"):
            assert sel in block.split("animation: none !important")[0]
        assert "animation: none !important;" in block

    def test_transitions_near_instant(self):
        block = _reduced_block(_css())
        assert "transition-duration: 0.01ms !important;" in block
        assert "#sidenav { transition: none !important; }" in block

    def test_spinners_not_frozen_globally(self):
        # loading spinners (animate-spin) must keep signalling progress: no global `* { animation: none }`
        block = _reduced_block(_css())
        star = block[block.index("*, *::before"):]
        assert "animation" not in star.split("}")[0]

    def test_js_removes_toast_at_once(self):
        js = APP_JS.read_text(encoding="utf-8")
        assert 'window.matchMedia("(prefers-reduced-motion: reduce)")' in js
        assert "if (reducedMotion()) { toast.remove(); return; }" in js


class TestShellClasses:
    def test_sidenav_spring_transition(self, client):
        nav = _classes(_tag(client.get("/?lang=en").text, 'id="sidenav"'))
        assert {"transition-all", "duration-[340ms]", EASE} <= nav
        assert "transition-[transform,width]" not in nav and "ease-out" not in nav

    def test_backdrop_opacity_transition_keeps_hidden_state(self, client):
        tag = _classes(_tag(client.get("/?lang=en").text, 'id="nav-backdrop"'))
        assert {"transition-[opacity,backdrop-filter]", "duration-[250ms]", EASE, "backdrop-blur-sm", "hidden", "lg:hidden"} <= tag

    @pytest.mark.parametrize("path", PAGES)
    def test_page_entrance_on_main(self, client, path):
        html = client.get(f"{path}?lang=en").text
        assert {"nm-page-enter", "nm-stagger"} <= _classes(_tag(html, 'id="main-content"'))

    def test_no_palette_panel(self, client):
        html = client.get("/?lang=en").text
        assert "data-cmdk" not in html and 'id="cmdk"' not in html

    def test_sidebar_links_press_feedback_without_badges(self, client):
        html = client.get("/?lang=en").text
        nav = html.split('id="sidenav"', 1)[1].split("</nav>", 1)[0]
        links = re.findall(r"<a [^>]*data-nav=[^>]*>.*?</a>", nav, re.S)
        assert len(links) == 8
        for link in links:
            cls = _classes(link)
            assert {"transition-all", "duration-200", EASE, "hover:translate-x-0.5", "active:scale-[0.98]"} <= cls
            inner = link.split(">", 1)[1]
            assert inner.count("<span") == 2 and inner.count("<svg") == 1   # number + icon + label only

    def test_buttons_transition_and_press(self):
        css = _css()
        for cls in (".nm-btn {", ".nm-btn-primary {", ".nm-btn-danger {"):
            line = css.split(cls, 1)[1].split("}", 1)[0]
            for util in ("transition-all", "duration-200", EASE, "active:scale-[0.98]", "disabled:active:scale-100"):
                assert util in line, (cls, util)
        assert "hover:shadow-md" in css.split(".nm-btn-primary {", 1)[1].split("}", 1)[0]


class TestPreservedHooks:
    @pytest.mark.parametrize("path", PAGES)
    def test_shell_ids_and_data_attributes(self, client, path):
        html = client.get(f"{path}?lang=en").text
        for id_ in SHELL_IDS:
            assert html.count(f'id="{id_}"') == 1, id_
        for hook in SHELL_DATA:
            assert hook in html, hook

    def test_history_kpi_tiles(self, client):
        html = client.get("/history?lang=en").text
        tiles = html.split("<!-- 5.1 summary tiles -->", 1)[1].split("</section>", 1)[0]
        assert tiles.count('class="nm-card nm-kpi"') == 4
        for id_ in ("d-conversions", "d-review", "d-coverage", "d-secrets"):
            assert f'id="{id_}"' in tiles

    def test_version_bumped(self, client):
        assert web.ASSET_VERSION == "0.6.19"
        html = client.get("/?lang=en").text
        assert "/static/js/app.js?v=0.6.19" in html and ">v0.6.19</span>" in html


@pytest.fixture(scope="module")
def toast():
    out = subprocess.run([NODE, str(SHELL_HARNESS), str(APP_JS), str(HW_JS), "listed"],
                         capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])["toast"]


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestToastMotionBehaviour:
    def test_enters_with_motion_class(self, toast):
        assert toast["enter_class"]

    def test_close_animates_out_before_removal(self, toast):
        assert toast["close_animates_out"] and toast["close_button"]

    def test_auto_dismiss_animates_out(self, toast):
        assert toast["auto_leaving"] and toast["auto_dismissed"]

    def test_reduced_motion_removes_immediately(self, toast):
        assert toast["reduced_motion_instant"]

    def test_stack_limit_unchanged(self, toast):
        assert toast["max_kept"] == 4 and toast["oldest_dropped"]


@pytest.fixture(scope="module")
def harness():
    out = subprocess.run([NODE, str(SHELL_HARNESS), str(APP_JS), str(HW_JS), "listed"],
                         capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout.strip().splitlines()[-1])


@pytest.mark.skipif(NODE is None, reason="Node.js not installed")
class TestStaggerBehaviour:
    def test_cascade_class_removed_after_first_load(self, harness):
        assert harness["stagger"] == {"at_load": True, "removed_after": True}
