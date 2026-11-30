"""Backend / frontend split: the UI lives in <repo>/frontend, the Python package in <repo>/backend.

base.html is assembled from partials in frontend/templates/partials/ so the layout can be restyled
without touching backend code. The rendered pages must stay exactly as before.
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
FRONTEND = REPO / "frontend"
TEMPLATES = FRONTEND / "templates"
PARTIALS = TEMPLATES / "partials"
PARTIAL_NAMES = ("theme_init.html", "styles.html", "header.html", "sidenav.html", "footer.html")
PAGES = ["/", "/batch", "/inventory", "/deploy", "/history", "/settings", "/topology", "/hardware"]


@pytest.fixture
def client():
    app.dependency_overrides[get_settings] = lambda: Settings(llm_api_key="", _env_file=None)
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_settings, None)
    app.dependency_overrides.pop(get_translator, None)


class TestDirectories:
    def test_web_points_at_frontend(self):
        assert web.FRONTEND_DIR.resolve() == FRONTEND.resolve()
        assert web.TEMPLATES_DIR.resolve() == TEMPLATES.resolve()
        assert web.STATIC_DIR.resolve() == (FRONTEND / "static").resolve()

    def test_backend_package_holds_no_ui_files(self):
        backend = REPO / "backend"
        assert not (backend / "templates").exists() and not (backend / "static").exists()
        assert not list(backend.rglob("*.html")) and not list(backend.rglob("*.js"))

    def test_no_legacy_app_package(self):
        assert not (REPO / "app").exists()

    def test_every_page_template_and_script_is_in_frontend(self):
        for name in ("base.html", "convert_single.html", "batch.html", "inventory.html", "deploy.html",
                     "history.html", "history_detail.html", "settings.html", "topology.html", "hardware.html"):
            assert (TEMPLATES / name).is_file(), name
        for name in ("app.js", "convert.js", "batch.js", "inventory.js", "deploy.js", "history.js",
                     "history_detail.js", "topology.js", "hardware.js"):
            assert (FRONTEND / "static" / "js" / name).is_file(), name


class TestPartials:
    def test_partials_exist(self):
        for name in PARTIAL_NAMES:
            assert (PARTIALS / name).is_file(), name

    def test_base_includes_every_partial_once(self):
        base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
        for name in PARTIAL_NAMES:
            assert base.count(f'{{% include "partials/{name}" %}}') == 1, name

    def test_base_keeps_page_blocks(self):
        base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
        for block in ("title", "content", "scripts"):
            assert re.search(rf"{{% block {block} %}}", base), block

    def test_partials_are_fragments_not_pages(self):
        for name in PARTIAL_NAMES:
            text = (PARTIALS / name).read_text(encoding="utf-8")
            assert "{% extends" not in text and "<html" not in text and "<body" not in text, name

    def test_theme_init_runs_before_tailwind(self):
        base = (TEMPLATES / "base.html").read_text(encoding="utf-8")
        assert base.index('partials/theme_init.html') < base.index('partials/styles.html') < base.index("</head>")

    @pytest.mark.parametrize("path", PAGES)
    def test_rendered_page_has_every_section_once(self, client, path):
        html = client.get(path + "?lang=en").text
        assert "{%" not in html and "{{" not in html  # every include resolved
        assert html.count('localStorage.getItem("netmigrate-theme")') == 1
        assert html.count('<script src="https://cdn.tailwindcss.com/3.4.16"></script>') == 1
        assert html.count(".nm-card {") == 1
        assert html.count('<header class="sticky') == 1 and html.count('id="theme-toggle"') == 1
        assert html.count('<nav id="sidenav"') == 1 and html.count('data-nav="nav_m') == 8
        assert html.count("<footer") == 1
        # order: theme script → styles → body → header → nav → main content → footer → app.js
        order = [html.index(s) for s in ('netmigrate-theme', 'cdn.tailwindcss.com', "<body", '<header class="sticky',
                                         '<nav id="sidenav"', "<main", "<footer", "/static/js/app.js")]
        assert order == sorted(order)

    def test_partials_see_page_context(self, client):
        th, en = client.get("/?lang=th").text, client.get("/batch?lang=en").text
        assert '<html lang="th">' in th and 'aria-current="true">TH</a>' in th
        assert 'aria-current="true">EN</a>' in en
        nav = en.split('id="sidenav"')[1].split("</nav>")[0]
        assert 'href="/batch" data-nav="nav_m2"' in nav and nav.count('aria-current="page"') == 1


class TestConversionWorkspace:
    """Single / Batch switcher tabs and the side-by-side Single Conversion workspace."""

    @pytest.mark.parametrize("path,active,other", [("/", "nav_m1", "nav_m2"), ("/batch", "nav_m2", "nav_m1")])
    @pytest.mark.parametrize("lang", ["en", "th"])
    def test_tabs_on_both_pages(self, client, path, active, other, lang):
        html = client.get(f"{path}?lang={lang}").text
        main = html.split("<main", 1)[1]
        assert main.count("data-conv-tab=") == 2
        assert f'href="/?lang={lang}" data-conv-tab="nav_m1"' in main
        assert f'href="/batch?lang={lang}" data-conv-tab="nav_m2"' in main
        assert re.search(rf'data-conv-tab="{active}"[^>]*\s+aria-current="page"', main)
        assert not re.search(rf'data-conv-tab="{other}"[^>]*\s+aria-current="page"', main)
        # the 8-module side navigation is untouched
        nav = html.split('id="sidenav"')[1].split("</nav>")[0]
        assert nav.count("data-nav=") == 8 and nav.count('aria-current="page"') == 1

    def test_tabs_have_dark_variants(self):
        tabs = (PARTIALS / "convert_tabs.html").read_text(encoding="utf-8")
        assert "dark:border-slate-800" in tabs and "dark:text-teal-300" in tabs

    def test_single_page_keeps_every_script_id(self, client):
        html = client.get("/?lang=en").text
        for id_ in ("direction", "file-input", "clear-btn", "file-name", "line-count", "editor", "prescan-btn",
                    "convert-btn", "busy", "error", "prescan-empty", "prescan-body", "ps-coverage", "ps-bar",
                    "ps-total", "ps-supported", "ps-unsupported", "ps-secrets", "ps-list", "mode-info",
                    "show-labels", "copy-btn", "download-btn", "history-link", "notices", "warnings", "warn-count",
                    "warn-list", "legend", "result-empty", "result-lines", "selective", "select-all", "send-wrap",
                    "send-selected", "selective-list"):
            assert html.count(f'id="{id_}"') == 1, id_
        assert 'data-sample="cisco"' in html and 'data-sample="huawei"' in html
        assert html.count("data-mode-card=") == 3

    def test_side_by_side_workspace(self, client):
        html = client.get("/?lang=en").text
        grid = html.index("grid grid-cols-1 gap-4 lg:grid-cols-2")
        # source pane (gutter + editor) comes first, result pane right beside it, in the same grid
        assert grid < html.index('id="editor-gutter"') < html.index('id="editor"') < html.index('id="result-lines"')
        assert grid < html.index('id="prescan-panel"') < html.index('id="result-lines"')
        assert 'wrap="off"' in html and 'id="sync-scroll"' in html
        assert html.index('id="result-lines"') < html.index('id="selective"')

    def test_new_ui_keys_bilingual(self):
        from backend.i18n import UI
        for key in ("conv_tabs_label", "sync_scroll", "sync_scroll_tip", "jump_to_source"):
            assert UI[key]["en"] and UI[key]["th"], key


CONVERT_JS = FRONTEND / "static" / "js" / "convert.js"
ALIGN_HARNESS = REPO / "tests" / "js" / "align_harness.js"


class TestAlignedComparisonView:
    """Line-by-Line (source order 1..N, one shared scrollbar) ⇄ Final Output (reordered target config)."""

    def test_asset_version_bumped(self, client):
        assert web.ASSET_VERSION == "0.6.10"
        assert "/static/js/convert.js?v=0.6.10" in client.get("/?lang=en").text

    @pytest.mark.parametrize("lang,align,final", [("en", "Line-by-Line", "Final Output"),
                                                  ("th", "เทียบทีละบรรทัด", "ผลลัพธ์สุดท้าย")])
    def test_toggle_in_result_header(self, client, lang, align, final):
        html = client.get(f"/?lang={lang}").text
        toggle = html.split('id="view-toggle"', 1)[1].split("</div>", 1)[0]
        assert toggle.count("data-view=") == 2
        assert re.search(r'data-view="align" aria-pressed="true"', toggle)  # default after conversion
        assert re.search(r'data-view="final" aria-pressed="false"', toggle)
        assert f">{align}</button>" in toggle and f">{final}</button>" in toggle
        # sits with Show labels / Copy / Download in the result header
        assert html.index('id="view-toggle"') < html.index('id="show-labels"') < html.index('id="copy-btn"')

    def test_toggle_has_dark_variants(self):
        tpl = (TEMPLATES / "convert_single.html").read_text(encoding="utf-8")
        toggle = tpl.split('id="view-toggle"', 1)[1].split("</div>", 1)[0]
        assert "dark:bg-slate-800" in toggle and "dark:aria-pressed:text-teal-300" in toggle

    def test_both_view_panes_exist(self, client):
        html = client.get("/?lang=en").text
        assert html.count('id="result-align"') == 1 and html.count('id="result-lines"') == 1
        assert 'data-view-pane="align"' in html and 'data-view-pane="final"' in html
        assert html.index('id="result-empty"') < html.index('id="result-align"') < html.index('id="result-lines"')

    def test_prescan_and_warnings_are_compact_overlay_drawers(self, client):
        html = client.get("/?lang=en").text
        drawers = html.split('id="result-drawers"', 1)[1].split('id="notices"', 1)[0]
        assert 'id="prescan-panel" data-drawer' in drawers and 'id="warnings" data-drawer' in drawers
        # an open drawer overlays the result instead of pushing the comparison view down
        assert drawers.count("absolute inset-x-0 top-full z-20") == 2
        assert drawers.count("dark:bg-slate-900") >= 2

    def test_new_view_keys_bilingual(self):
        from backend.i18n import UI
        for key in ("view_toggle_label", "view_line_by_line", "view_line_by_line_tip", "view_final_output",
                    "view_final_output_tip", "align_source", "align_target", "align_merged", "align_merged_tip",
                    "align_generated"):
            assert UI[key]["en"] and UI[key]["th"], key

    def test_source_and_result_cards_and_edit_source_button(self, client):
        for lang, label in (("en", "Edit Source"), ("th", "แก้ไขต้นฉบับ")):
            html = client.get(f"/?lang={lang}").text
            assert html.count('id="source-card"') == 1 and html.count('id="result-card"') == 1
            assert html.index('id="source-card"') < html.index('id="editor"') < html.index('id="result-card"')
            header = html.split('id="result-card"', 1)[1].split('id="result-drawers"', 1)[0]
            btn = header.split('id="edit-source-btn"', 1)[1].split("</button>", 1)[0]
            assert label in btn and "hidden" in btn and "dark:text-teal-300" in btn
            assert header.index('id="edit-source-btn"') < header.index('id="copy-btn"')

    def test_prescan_panel_closed_on_load(self, client):
        html = client.get("/?lang=en").text
        tag = html.split('<details id="prescan-panel"', 1)[1].split(">", 1)[0]
        assert "open" not in tag

    def test_edit_source_keys_bilingual(self):
        from backend.i18n import UI
        for key in ("edit_source", "edit_source_tip"):
            assert UI[key]["en"] and UI[key]["th"], key

    def test_copy_and_download_export_final_text_in_both_modes(self):
        js = CONVERT_JS.read_text(encoding="utf-8")
        copy = js[js.index('$("copy-btn").addEventListener'):js.index('$("download-btn").addEventListener')]
        download = js[js.index('$("download-btn").addEventListener'):js.index("function renderHistoryLink")]
        assert "lastResult.text" in copy and "lastResult.text" in download
        assert "view" not in copy.replace("preview", "") and "view" not in download

    def test_aligned_cells_stay_one_line(self):
        js = CONVERT_JS.read_text(encoding="utf-8")
        body = js[js.index("function compactCode"):js.index("function outputCell")]
        assert "CODE_COMPACT" in body and 'data-compact' in body and "code.title = text" in body


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestAlignedViewBehaviour:
    """Runs the real convert.js (stub DOM) on a reordered result."""

    def _run(self, *args):
        out = subprocess.run([shutil.which("node"), str(ALIGN_HARNESS), str(CONVERT_JS), *args],
                             capture_output=True, text=True, timeout=30)
        assert out.returncode == 0, out.stderr
        return json.loads(out.stdout)

    def test_rows_follow_source_order(self):
        r = self._run()
        assert r["view"] == "align" and not r["alignHidden"] and r["finalHidden"]
        assert r["head"] == ["Source · Cisco IOS-XE", "Converted · Huawei VRP"]
        rows = r["rows"]
        assert [x["src"] for x in rows] == [None, "1", "2", "3", "4", "5", None]
        assert rows[0] == {"src": None, "left": "GEN", "right": ["system-view"], "chip": None}  # generated header
        assert rows[1]["left"] == "hostname R1" and rows[1]["right"] == ["sysname R1"]
        assert rows[2]["left"] == "!" and rows[2]["right"] == [] and rows[2]["chip"] is None
        assert rows[3]["left"] == "interface Gi1" and rows[3]["chip"] == "Mapped"
        # generated "quit" stays with the source row whose output it follows
        assert rows[4]["right"] == ["undo shutdown", "quit"]
        assert rows[6]["right"] == ["save force"]  # trailing generated line gets its own row

    def test_final_output_view(self):
        r = self._run("final")
        assert r["view"] == "final" and r["alignHidden"] and not r["finalHidden"]
        # Final Output restores the two-column split
        assert not r["sourceHidden"] and not r["resultSpan"] and not r["editVisible"]

    def test_line_by_line_collapses_source_full_width(self):
        r = self._run()
        assert r["sourceHidden"] and r["resultSpan"] and r["editVisible"]
        assert r["prescanOpen"] is False  # Convert keeps the pre-scan drawer closed

    @pytest.mark.parametrize("action", ["edit", "clear"])
    def test_edit_source_and_clear_restore_split(self, action):
        r = self._run(action)
        assert r["view"] == "align" and not r["alignHidden"]
        assert not r["sourceHidden"] and not r["resultSpan"] and not r["editVisible"]

    def test_switching_back_to_line_by_line_collapses_again(self):
        r = self._run("realign")
        assert r["view"] == "align" and r["sourceHidden"] and r["resultSpan"]

    def test_ai_only_bulk_block_redistributed_to_source_lines(self):
        """AI Only tags every AI line with src_line 4; Line-by-Line spreads them back by matching."""
        r = self._run("bulk")
        right = {x["left"]: x["right"] for x in r["rows"]}
        chips = {x["left"]: x["chip"] for x in r["rows"]}
        assert right["enable"] == ["system-view"]  # unmatched leading line stays on the tagged row
        assert right["hostname SW1"] == ["sysname SW1"]
        assert right["vlan 10"] == ["vlan 10"]
        assert right[" name USERS"] == [" description USERS", "quit"]
        assert right["interface Vlan1"] == ["interface Vlanif1"]
        assert right[" ip address 10.0.0.1 255.255.255.0"] == [" ip address 10.0.0.1 255.255.255.0"]
        assert right[" no shutdown"] == [" undo shutdown", "quit"]
        assert right["interface GigabitEthernet0/1"] == ["interface GigabitEthernet0/1"]
        assert right[" switchport mode access"] == [" port link-type access"]
        assert right[" switchport access vlan 10"] == [" port default vlan 10"]
        assert right[" shutdown"] == [" shutdown"]
        assert right[" exit"] == ["quit"]
        assert right["ip route 0.0.0.0 0.0.0.0 10.0.0.254"] == ["ip route-static 0.0.0.0 0.0.0.0 10.0.0.254"]
        assert right["end"] == ["return"]
        # no command row is left as an empty "Mapped" chip after the tagged line
        assert [k for k, c in chips.items() if c == "Mapped"] == ["configure terminal"]
        # every AI line shown exactly once; Final Output keeps all 16 lines in backend order
        assert sum(len(x["right"]) for x in r["rows"]) == 16 and r["finalTexts"] == 16

    def test_aligned_badge_never_truncated(self):
        js = CONVERT_JS.read_text(encoding="utf-8")
        body = js[js.index("function outputCell"):js.index("function placeholderCell")]
        badge = body[body.index('el("span"'):body.index("BADGE[line.provenance]")]
        assert "truncate" not in badge and "whitespace-nowrap" in badge and "min-w-[12.5rem]" in badge

    def test_ai_only_bulk_block_continues_past_system_rows(self):
        """System-generated advisories tagged mid-file (6, 11) no longer end the bulk AI window."""
        r = self._run("bulk-sys")
        right = {x["left"]: x["right"] for x in r["rows"]}
        assert right["enable secret 5 XXXX"] == ["# ADVISORY enable"]
        assert right["username admin privilege 15 secret 5 XXXX"] == ["# ADVISORY user"]
        assert right["hostname SW1"] == ["sysname SW1"]
        assert right[" name USERS"] == [" description USERS", "quit"]
        assert right["interface GigabitEthernet0/1"] == ["interface GigabitEthernet0/1"]
        assert right[" switchport mode access"] == [" port link-type access"]
        assert right[" switchport access vlan 10"] == [" port default vlan 10"]
        assert right[" exit"] == ["quit"]
        assert right["ip route 0.0.0.0 0.0.0.0 10.0.0.254"] == ["ip route-static 0.0.0.0 0.0.0.0 10.0.0.254"]
        assert right["end"] == ["return"]
        assert sum(len(x["right"]) for x in r["rows"]) == 13

    def test_final_output_gutter_uses_matched_source_line(self):
        """Final Output keeps backend order and text, but data-src-line / gutter show the true line."""
        r = self._run("bulk-sys")
        rows = r["finalRows"]
        assert [x["text"] for x in rows] == r["copyText"].split("\n")
        got = {x["text"]: (x["src"], x["num"]) for x in rows}
        assert got["# ADVISORY enable"] == ("6", "6")
        assert got["system-view"] == ("4", "4")
        assert got["sysname SW1"] == ("5", "5")
        assert got["# ADVISORY user"] == ("11", "11")
        assert got["interface GigabitEthernet0/1"] == ("12", "12")
        assert got[" port default vlan 10"] == ("14", "14")
        assert got["ip route-static 0.0.0.0 0.0.0.0 10.0.0.254"] == ("16", "16")
        assert got["return"] == ("17", "17")

    def test_final_output_lines_stay_single_line(self):
        js = CONVERT_JS.read_text(encoding="utf-8")
        body = js[js.index("function renderLines"):js.index("function renderLegend")]
        assert "CODE_LINE" in body and "CODE_WRAP" not in body
        assert 'var CODE_LINE = "whitespace-pre"' in js
        html = (CONVERT_JS.parents[2] / "templates" / "convert_single.html").read_text(encoding="utf-8")
        tag = html[html.index('id="result-lines"'):]
        tag = tag[:tag.index(">")]
        assert "overflow-x-auto" in tag and 'data-view-pane="final"' in tag


HISTORY_DETAIL_JS = FRONTEND / "static" / "js" / "history_detail.js"


class TestHistoryDetailLineByLine:
    """History Detail before/after view matches the Single Conversion Line-by-Line styling."""

    def _aligned(self):
        js = HISTORY_DETAIL_JS.read_text(encoding="utf-8")
        return js, js[js.index("function renderAligned"):js.index("function renderCompare")]

    def test_ai_badge_never_clipped(self):
        _, body = self._aligned()
        badge = body[body.index("var badge = el("):]
        badge = badge[:badge.index("NM.BADGE[line.provenance]")]
        assert "min-w-[12.5rem]" in badge and "whitespace-nowrap" in badge
        assert "truncate" not in badge and "nm-chip" not in badge

    def test_rows_stay_single_line(self):
        js, body = self._aligned()
        assert "whitespace-pre-wrap" not in body and "break-all" not in body
        assert 'var CODE_LINE = "whitespace-pre"' in js
        assert 'var CODE_COMPACT = "truncate whitespace-pre"' in js
        cell = js[js.index("function codeCell"):js.index("function toggleCompact")]
        assert "CODE_LINE" in cell and "CODE_COMPACT" in cell and "data-compact" in cell and "pre.title = text" in cell
        assert body.count("codeCell(") == 2   # source and converted cells
        # equal 50% / 50% split like Single Conversion: full-width rows, both columns min-w-0,
        # each cell scrolls sideways itself, so short commands on the right are never clipped
        assert "w-max" not in body
        assert '"grid w-full grid-cols-2 ' in body
        assert body.count("min-w-0") >= 2 and body.count("+ CELL_SCROLL)") == 2
        assert 'var CELL_SCROLL = "overflow-x-auto' in js
        assert '"min-w-fit " + CODE_LINE' in cell     # commands keep their full width
        assert "min-w-[12.5rem] shrink-0" in body     # provenance badge never clipped

    def test_long_comments_expand_on_click(self):
        js, _ = self._aligned()
        handler = js[js.index('$("dt-aligned").addEventListener("click"'):]
        assert 'closest("pre[data-compact]")' in handler and "toggleCompact(pre)" in handler

    def test_scroll_container_and_ids_kept(self, client):
        html = (TEMPLATES / "history_detail.html").read_text(encoding="utf-8")
        tag = html[html.index('id="dt-aligned"'):]
        tag = tag[:tag.index(">")]
        assert "overflow-x-auto" in tag and "max-h-[40rem]" in tag
        for id_ in ("detail-root", "dt-name", "dt-meta", "dt-copy", "dt-delete", "dt-stats", "dt-notices", "dt-warnings",
                    "dt-warn-count", "dt-warn-list", "dt-only-changed", "dt-left-head", "dt-right-head", "dt-aligned",
                    "dt-other", "dt-compare", "dt-compare-summary", "dt-compare-rows"):
            assert html.count(f'id="{id_}"') == 1, id_
        assert 'data-conversion-id="{{ conversion_id }}"' in html
        assert "/static/js/history_detail.js?v={{ asset_v }}" in html
