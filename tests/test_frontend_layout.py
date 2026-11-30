"""Backend / frontend split: the UI lives in <repo>/frontend, the Python package in <repo>/backend.

base.html is assembled from partials in frontend/templates/partials/ so the layout can be restyled
without touching backend code. The rendered pages must stay exactly as before.
"""

from __future__ import annotations

import re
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
