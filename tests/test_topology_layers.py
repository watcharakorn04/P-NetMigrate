"""Module 7 layer filter (All / L3 & Routing / L2 & VLAN): the rules that give devices and links their layers, what
the map, tables and exports show per layer, and link labels that keep clear of each other.
Also the diagram look of the map: icons, short port labels, everything else in the details card, and the highlight of one node.
"""

from __future__ import annotations

import html as html_lib
import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.core.topology import TopologyInput, analyze
from backend.deps import get_translator
from backend.i18n import UI, ui_dict
from backend.main import app

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "frontend" / "static"
G = "GigabitEthernet0/0/"


def router(name: str, *ports: tuple[str, str], extra: str = "") -> str:
    body = "".join(f"interface {G}{n}\n ip address {ip}\n" for n, ip in ports)
    return f"hostname {name}\n{body}{extra}router ospf 1\n network 10.0.0.0 0.255.255.255 area 0\n"


def switch(name: str, net: str, extra: str = "") -> str:
    return (f"hostname {name}\nvlan 10\ninterface GigabitEthernet1/0/1\n switchport mode access\n switchport access vlan 10\n"
            f"interface GigabitEthernet1/0/24\n switchport mode trunk\n{extra}interface Vlan10\n ip address {net}.2 255.255.255.0\n"
            f"ip default-gateway {net}.1\n")


P30 = "255.255.255.252"
HQ = router("HQ-RTR-01", ("0", f"10.0.12.1 {P30}"), ("1", f"10.0.13.1 {P30}"), ("2", "10.1.10.1 255.255.255.0"),
            extra=f"interface {G}3\n description ISP uplink\n ip address 203.0.113.2 {P30}\nip route 0.0.0.0 0.0.0.0 203.0.113.1\nntp server 10.1.10.50\n")
BR1 = router("BR1-RTR-02", ("0", f"10.0.12.2 {P30}"), ("1", f"10.0.23.1 {P30}"), ("2", "10.2.10.1 255.255.255.0"))
BR2 = router("BR2-RTR-03", ("0", f"10.0.13.2 {P30}"), ("1", f"10.0.23.2 {P30}"), ("2", "10.3.10.1 255.255.255.0"))
SW1 = switch("HQ-SW-01", "10.1.10")
SW2 = switch("HQ-SW-02", "10.1.10")
SW3 = switch("BR1-SW-01", "10.2.10")
LONE = "hostname LAB-SW-09\nvlan 77\ninterface GigabitEthernet1/0/1\n switchport mode access\n switchport access vlan 77\n"
TRIANGLE = (HQ, BR1, BR2)
NETWORK = (HQ, BR1, BR2, SW1, SW2, SW3, LONE)
ROUTERS = {"HQ-RTR-01", "BR1-RTR-02", "BR2-RTR-03"}
SWITCHES = {"HQ-SW-01", "HQ-SW-02", "BR1-SW-01"}


def topo(*texts: str) -> dict:
    return analyze([TopologyInput(f"f{i}.txt", t) for i, t in enumerate(texts)])


def device_layers(text: str) -> list[str]:
    return topo(text)["devices"][0]["layers"]


@pytest.fixture
def client():
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_translator, None)


class TestRules:
    def test_devices(self):
        assert device_layers(HQ) == ["l3"]
        assert device_layers(LONE) == ["l2"]
        assert device_layers(SW1) == ["l2"]  # one addressed VLAN interface only manages the switch
        assert device_layers(SW1 + "interface Vlan20\n ip address 10.9.0.1 255.255.255.0\n") == ["l2", "l3"]
        assert device_layers(SW1 + "router ospf 1\n network 10.0.0.0 0.255.255.255 area 0\n") == ["l2", "l3"]
        assert device_layers("hostname EMPTY\ninterface GigabitEthernet0/1\n no shutdown\n") == ["l2", "l3"]

    def test_huawei(self):
        text = "sysname SW-A\n#\nvlan batch 10 20\n#\ninterface GigabitEthernet0/0/1\n port link-type access\n port default vlan 10\n#\nreturn\n"
        assert device_layers(text) == ["l2"]

    def test_links(self):
        res = topo(*NETWORK)
        name = {d["id"]: d["name"] for d in res["devices"]}
        layers = {frozenset((name[l["a"]], name[l["b"]])): l["layers"] for l in res["links"]}
        assert layers[frozenset(("BR1-RTR-02", "BR2-RTR-03"))] == ["l3"]
        assert layers[frozenset(("HQ-RTR-01", "HQ-SW-01"))] == ["l2", "l3"]  # the subnet is carried by VLAN 10

    def test_description_link_follows_its_port(self):
        trunk = "hostname SW-A\nvlan 10\ninterface GigabitEthernet1/0/24\n description to SW-B\n switchport mode trunk\n"
        link = topo(trunk, "hostname SW-B\nvlan 10\n")["links"][0]
        assert link["kind"] == "description" and link["layers"] == ["l2"]

    def test_bgp_session_is_l3(self):
        def r(name, net, peer, lo):
            return (f"hostname {name}\ninterface {G}0\n ip address {net}.1 255.255.255.0\ninterface Vlan{lo}\n ip address {lo}.0.0.1 255.255.255.0\n"
                    f"router bgp 65000\n neighbor {peer} remote-as 65000\n")
        link = next(l for l in topo(r("A-R1", "10.50.0", "12.0.0.1", 11), r("B-R1", "10.60.0", "11.0.0.1", 12))["links"] if l["kind"] == "bgp")
        assert link["layers"] == ["l3"]

    def test_stub_links(self):
        res = topo(HQ, LONE + "interface GigabitEthernet1/0/24\n description to SW-CORE-01\n switchport mode trunk\n")
        kinds = {(l["device"], l["kind"]): l["layers"] for l in res["stub_links"]}
        assert kinds[0, "next_hop"] == ["l3"] and kinds[0, "service"] == ["l3"] and kinds[1, "description"] == ["l2"]


class TestMarkup:
    def test_controls_sit_above_the_map(self, client):
        for lang in ("th", "en"):
            html = client.get(f"/topology?lang={lang}").text
            pos = [html.index(f'id="{i}"') for i in ("topo-export-svg", "topo-filters", "topo-layer-all", "topo-layer-l3", "topo-layer-l2",
                                                    "topo-toggle-cross", "topo-view-status", "topo-map")]
            assert pos == sorted(pos)
            for key in ("topo_layer_all", "topo_layer_l3", "topo_layer_l2", "topo_layer_tip"):
                assert html_lib.escape(UI[key][lang], quote=False) in html, key
        assert re.findall(r'data-topo-layer="(\w+)" aria-pressed="(\w+)"', html) == [("all", "true"), ("l3", "false"), ("l2", "false")]
        for k in ("cross", "stubs", "unlinked"):  # shown only when there is something to toggle
            assert re.search(rf'id="topo-toggle-{k}"[^>]*class="hidden ', html), k

    def test_layers_and_map_toggles_are_two_groups(self, client):
        """The layer buttons (which network) and the on/off pills (what else is drawn) are separate labelled groups."""
        for lang in ("th", "en"):
            html = client.get(f"/topology?lang={lang}").text
            bar = html[html.index('id="topo-filters"'):html.index('id="topo-view-status"')]
            layers, toggles = bar.split('id="topo-toggles"')
            assert 'id="topo-layers" role="group"' in layers and re.findall(r'<button id="([\w-]+)"', layers) == ["topo-layer-all", "topo-layer-l3", "topo-layer-l2"]
            assert re.findall(r'<button id="([\w-]+)"', toggles) == ["topo-toggle-cross", "topo-toggle-stubs", "topo-toggle-unlinked", "topo-services"]
            assert f'>{UI["topo_layer_short"][lang]}</span>' in layers
            assert re.search(rf'<span id="topo-toggles-label"[^>]*>{re.escape(UI["topo_toggles"][lang])}</span>', toggles)
            tag = re.match(r'[^>]*', toggles).group(0)
            assert 'role="group" aria-labelledby="topo-toggles-label"' in tag and "sm:border-l" in tag and " hidden " in tag
            assert "topo-services" not in html[html.index('id="topo-export"'):html.index('id="topo-filters"')]  # exports only

    def test_strings_in_both_languages(self):
        for key in (k for k in UI if k.startswith(("topo_tg_", "topo_toggles", "topo_view_", "topo_cross", "topo_layer"))):
            th, en = UI[key]["th"], UI[key]["en"]
            assert th and en and sorted(re.findall(r"\{\w+\}", th)) == sorted(re.findall(r"\{\w+\}", en)), key


def run_script(client, tmp_path, configs, lang: str = "en") -> tuple[dict, dict]:
    files = [("files", (f"f{i}.txt", t.encode(), "text/plain")) for i, t in enumerate(configs)]
    res = client.post("/api/topology/analyze", files=files).json()
    (tmp_path / "a.json").write_text(json.dumps(res), encoding="utf-8")
    (tmp_path / "ui.json").write_text(json.dumps(ui_dict(lang)), encoding="utf-8")
    run = subprocess.run([shutil.which("node"), str(REPO / "tests/js/topology_harness.js"), str(STATIC / "js/app.js"),
                          str(STATIC / "js/topology.js"), str(STATIC / "samples"), str(tmp_path / "a.json")],
                         capture_output=True, text=True, timeout=60, encoding="utf-8", env={**os.environ, "HARNESS_I18N": str(tmp_path / "ui.json")})
    assert run.returncode == 0, run.stderr
    return res, json.loads(run.stdout.strip().splitlines()[-1])


def names(snap: dict, cross: bool) -> set[str]:
    return {n for n, c in snap["devices"] if c is cross}


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestFilter:
    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory):
        app.dependency_overrides[get_translator] = lambda: None
        yield run_script(TestClient(app), tmp_path_factory.mktemp("layers"), NETWORK)
        app.dependency_overrides.pop(get_translator, None)

    def test_all_is_the_whole_network(self, run):
        res, r = run
        s = r["layers"]["all"]
        assert s["pressed"] == ["all"] and s["status"] == "" and s["toggles"]["cross"] is s["toggles"]["unlinked"] is None
        assert names(s, False) == {d["name"] for d in res["devices"]} and len(s["links"]) == len(res["links"])
        assert s["tables"]["links_count"] == str(len(res["links"])) and s["tables"]["stubs_count"] == str(len(res["stubs"]))
        assert "data-map-caption" not in s["svg"]["text"]

    def test_l3_dims_what_crosses_layers(self, run):
        res, r = run
        s = r["layers"]["l3"]
        assert s["pressed"] == ["l3"] and names(s, False) == ROUTERS and names(s, True) == SWITCHES
        assert sorted(c for _, c in s["links"]) == [False] * 3 + [True] * 3
        assert s["toggles"]["cross"] == ["Cross-layer links (3)", "true"]
        assert s["status"] == f"L3 & Routing — Showing 6 of 7 devices · 6 of {len(res['links'])} links · dimmed = cross-layer (3)"

    def test_l3_without_cross_links_leaves_no_floating_node(self, run):
        _, r = run
        s = r["layers"]["l3_no_cross"]
        assert names(s, False) == ROUTERS and not names(s, True) and s["links"] == [["l3", False]] * 3
        assert "3 cross-layer links hidden" in s["status"]

    def test_l2_hides_unlinked_devices_until_asked(self, run):
        _, r = run
        s = r["layers"]["l2"]
        assert names(s, False) == SWITCHES and names(s, True) == {"HQ-RTR-01", "BR1-RTR-02"}
        assert s["toggles"]["unlinked"] == ["Unlinked devices (1)", "false"] and "hidden, no link: LAB-SW-09" in s["status"]
        alone = r["layers"]["l2_no_cross"]
        assert names(alone, False) == {"HQ-SW-01", "HQ-SW-02"} and "BR1-SW-01, LAB-SW-09" in alone["status"]
        assert names(r["layers"]["l2_unlinked"], False) == SWITCHES | {"LAB-SW-09"}

    def test_tables_follow_the_layer_not_the_map_toggles(self, run):
        res, r = run
        total = len(res["links"])
        for layer in ("l3", "l2"):
            s, no_cross = r["layers"][layer], r["layers"][f"{layer}_no_cross"]
            assert len(s["tables"]["links"]) == len(s["links"]) and s["tables"]["links_count"] == f"{len(s['links'])} / {total}"
            assert sorted(c for _, c in s["tables"]["links"]) == sorted(c for _, c in s["links"])
            assert no_cross["tables"] == s["tables"]
        assert r["layers"]["l2"]["tables"]["stubs_count"] == f"0 / {len(res['stubs'])}"

    def test_svg_is_the_map_on_screen_and_json_is_complete(self, run):
        res, r = run
        for key, s in r["layers"].items():
            if key == "after_new_analysis":
                continue
            assert s["json"]["links"] == res["links"] and s["json"]["devices"] == res["devices"] and s["json"]["stubs"] == res["stubs"]
            assert s["json"]["map_view"]["devices"] == [n for n, _ in s["devices"]]
            svg = s["svg"]["text"]
            assert re.findall(r'data-device="([^"]+)"', svg) == [n for n, _ in s["devices"]]
            assert svg.count("data-link-kind=") == len(s["links"])
            if s["status"]:
                assert html_lib.escape(s["status"], quote=False) in svg  # the file says what was filtered
        assert re.fullmatch(r"netmigrate-topology-l3-[\d-]+\.svg", r["layers"]["l3"]["svg"]["name"])

    def test_stub_toggle(self, run):
        res, r = run
        s = r["layers"]["no_stubs"]
        peers = sum(not x["service"] for x in res["stubs"])
        assert s["view"]["stubs"] == [] and f"{peers} not-uploaded peers hidden" in s["status"] and len(s["devices"]) == len(res["devices"])
        assert s["tables"]["stubs_count"] == str(len(res["stubs"])) and s["toggles"]["stubs"][1] == "false"

    def test_toggle_group_hides_when_it_has_no_pill(self, run, client, tmp_path):
        assert not run[1]["layers"]["all"]["toggles_hidden"]
        lone = run_script(client, tmp_path, (LONE,))[1]["layers"]
        assert lone["all"]["toggles_hidden"] and not lone["l2"]["toggles_hidden"]  # L2: "unlinked devices" has something to show

    def test_a_new_analysis_starts_with_everything(self, run):
        assert run[1]["layers"]["after_new_analysis"] == "true"

    def test_empty_layer(self, client, tmp_path):
        s = run_script(client, tmp_path, (HQ,))[1]["layers"]["l2"]
        assert s["view"] is None and s["svg"] is None and s["svg_disabled"] and s["text"] == UI["topo_view_empty"]["en"]
        assert s["json"]["map_view"]["devices"] == []


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestLabelSpacing:
    @staticmethod
    def gap(a: list[float], b: list[float]) -> float:
        """Free space between two boxes; negative when they overlap."""
        return max(a[0] - b[0] - b[2], b[0] - a[0] - a[2], a[1] - b[1] - b[3], b[1] - a[1] - a[3])

    @pytest.mark.parametrize("lang", ["th", "en"])
    @pytest.mark.parametrize("configs", [TRIANGLE, NETWORK[:5], NETWORK], ids=len)
    def test_nothing_overlaps_in_any_layer(self, client, tmp_path, configs, lang):
        _, r = run_script(client, tmp_path, configs, lang)
        for key, s in r["layers"].items():
            if key == "after_new_analysis" or s["view"] is None:
                continue
            boxes = s["view"]["boxes"] + s["view"]["label_boxes"]
            bad = [(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:] if self.gap(a, b) < 0]
            assert bad == [], key

    @pytest.mark.parametrize("lang", ["th", "en"])
    def test_bottom_link_of_the_triangle(self, client, tmp_path, lang):
        """BR1-RTR-02 - BR2-RTR-03: the two port labels line up, beside the line, with nothing between them."""
        _, r = run_script(client, tmp_path, TRIANGLE, lang)
        view = r["layers"]["l3"]["view"]
        labels = list(zip((text for _, text in view["labels"]), view["label_boxes"]))
        a, b = (next(box for text, box in labels if text == f"G0/0/1|10.0.23.{n}/30") for n in (1, 2))
        assert a[1] == pytest.approx(b[1]) and self.gap(a, b) > 40
        assert not any("10.0.23.0/30" in text or "OSPF" in text for text, _ in labels)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestDiagramLook:
    @pytest.fixture(scope="class")
    def run(self, tmp_path_factory):
        yield run_script(TestClient(app), tmp_path_factory.mktemp("look"), NETWORK)

    def test_icons_follow_role_and_status(self, run):
        res, r = run
        icon = {"edge_router": "router", "router": "router", "l3_switch": "l3_switch", "access_switch": "switch"}
        want = {d["name"]: icon.get(d["role"], "unknown") for d in res["devices"]}
        want |= {s["id"]: "server" if s["service"] else "cloud" if s["status"] == "external" else "peer" for s in res["stubs"]}
        assert {n: i for n, i, _ in r["icons"]} == want and {"router", "switch", "cloud", "server"} <= set(want.values())
        assert all(drawn for _, _, drawn in r["icons"])

    def test_node_text_is_name_and_platform_only(self, run):
        res, r = run
        rows = {"".join(n[:-1]): n[-1] for n in r["layers"]["l3_no_cross"]["view"]["names"] if n[-1].startswith("Cisco")}
        assert rows == dict.fromkeys(ROUTERS, "Cisco IOS-XE")  # no role text, no guessed hardware model

    def test_canvas_has_only_ports_and_addresses(self, run):
        _, r = run
        for key in ("all", "l3", "l2"):
            for at, text in r["layers"][key]["view"]["labels"]:
                assert at in ("a", "b") and re.fullmatch(r"(G\d[\d/]*|Vlan\d+)(\|\d+(\.\d+){3}/\d+)?", text), text

    def test_details_card(self, run):
        res, r = run
        d, link = r["detail"], res["links"][0]
        assert d["before"] is False and d["hover"] and d["active"] == "true" and d["passive"]
        a, b = (res["devices"][link[k]]["name"] for k in ("a", "b"))
        for part in (a, b, link["subnet"], *link["protocols"], UI["topo_evidence"]["en"], UI["topo_link_l3"]["en"], UI["topo_layer_l3"]["en"]):
            assert part in d["text"] and part in d["aria"], part
        left, top = (float(d["at"][k].removesuffix("px")) for k in ("left", "top"))
        assert 0 <= left <= 1000 - 288 and 0 <= top <= 600 - 160  # kept inside the 1000 x 600 map
        assert not (left < 900 < left + 288 and top < 500 < top + 160)  # never under the pointer
        assert d["after_leave"] == [False, True]

    def test_pinned_card(self, run):
        d = run[1]["detail"]
        assert d["pinned"] == [True, False, True]  # stays while the pointer moves over other items
        assert all(d[k] for k in ("closed_by_button", "closed_by_escape", "opened_by_enter", "closed_by_background", "closed_by_redraw"))
        assert d["label_highlights"] and d["label_highlights"][0] in ("data-link-kind", "data-stub-link")

    def test_cross_layer_is_said_in_the_details_and_the_file(self, run):
        svg = run[1]["layers"]["l3"]["svg"]["text"]
        assert run[1]["titles_on_page"] == 0  # the page has the card: no second, native tooltip
        assert svg.count("<title>") >= 6 and UI["topo_cross"]["en"] in svg and "10.0.23.0/30" in svg
        assert "data-map-item" not in svg and "tabindex" not in svg

    def test_markup(self, client):
        html = client.get("/topology?lang=en").text
        card = re.search(r'<div id="topo-detail" class="([^"]*)"', html).group(1).split()
        assert {"hidden", "absolute", "dark:bg-slate-900"} <= set(card) and html.count('id="topo-map-wrap"') == 1
        legend = html[html.index('id="topo-map"'):html.index('id="topo-ai"')]
        assert all(UI[f"dir_{x}"]["en"] in legend for x in ("uplink", "downlink", "peer"))
        assert not re.search(r"(document|window)\.addEventListener\(.key", (STATIC / "js/topology.js").read_text(encoding="utf-8"))


def on_page(box: list[float], canvas: list[float]) -> list[float]:
    """A box of the drawing in the 1000 x 600 map area of the harness."""
    k = min(1000 / canvas[0], 600 / canvas[1])
    return [(1000 - canvas[0] * k) / 2 + box[0] * k, (600 - canvas[1] * k) / 2 + box[1] * k, box[2] * k, box[3] * k]


def line_points(d: str) -> list[tuple[float, float]]:
    x1, y1, cx, cy, x2, y2 = (float(v) for v in re.findall(r"-?\d+(?:\.\d+)?(?:e-?\d+)?", d))
    ts = [i / 200 for i in range(201)]
    return [((1 - t) ** 2 * x1 + 2 * t * (1 - t) * cx + t * t * x2, (1 - t) ** 2 * y1 + 2 * t * (1 - t) * cy + t * t * y2) for t in ts]


def peer_port(n: int, to: str, net: str) -> str:
    return f"interface {G}{n}\n description to {to}\n ip address {net}.1 {P30}\n"


def crossings(lines: list[list[str]]) -> int:
    """How many pairs of straight links without a common end cross each other."""
    ends = [(d, line_points(d)[0], line_points(d)[-1]) for _, d in lines]

    def side(p, q, r) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return sum(not {a, b} & {c, d} and side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0
               for i, (_, a, b) in enumerate(ends) for _, c, d in ends[i + 1:])


# Four devices, every pair linked: two links cross in the middle of the map. Peers at the bottom and the side.
MESH = (
    router("HQ-EDGE-RTR-01", ("0", f"10.0.12.1 {P30}"), ("1", f"10.0.13.1 {P30}"), ("2", f"10.0.14.1 {P30}"),
           extra=f"interface {G}3\n description ISP uplink\n ip address 203.0.113.2 {P30}\nip route 0.0.0.0 0.0.0.0 203.0.113.1\nntp server 10.1.10.50\n"),
    router("HQ-CORE-SW-01", ("0", f"10.0.12.2 {P30}"), ("1", f"10.0.23.1 {P30}"), ("2", f"10.0.24.1 {P30}"), ("3", "10.1.10.1 255.255.255.0")),
    router("HQ-CORE-SW-02", ("0", f"10.0.13.2 {P30}"), ("1", f"10.0.23.2 {P30}"), ("2", f"10.0.34.1 {P30}"), extra=peer_port(5, "BR9-ACC-SW-07", "10.0.99")),
    router("BR1-RTR-02", ("0", f"10.0.14.2 {P30}"), ("1", f"10.0.24.2 {P30}"), ("2", f"10.0.34.2 {P30}"), extra=peer_port(6, "BR1-FW-01", "10.0.98")),
)


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestDeviceOrder:
    """Where the devices sit on the map: links do not cut through the middle when another order avoids it."""

    @pytest.mark.parametrize("order", [(0, 1, 2, 3, 4, 5, 6), (5, 0, 3, 2, 6, 1, 4), (3, 5, 4, 2, 1, 0, 6)], ids=str)
    def test_no_crossing_whatever_the_upload_order(self, client, tmp_path, order):
        res, r = run_script(client, tmp_path, [NETWORK[i] for i in order])
        for key in ("all", "l3", "l2", "no_stubs"):
            assert crossings(r["layers"][key]["lines"]) == 0, key
        # only the drawing moves: the data keeps the upload order
        assert [n for n, _ in r["layers"]["all"]["devices"]] == [d["name"] for d in res["devices"]]

    def test_full_mesh_keeps_its_one_crossing_and_the_upload_order(self, client, tmp_path):
        _, r = run_script(client, tmp_path, MESH)
        view, lines = r["layers"]["all"], r["layers"]["all"]["lines"]
        assert len(lines) == 6 and crossings(lines) == 1
        at = {}
        for text, d in lines:
            pts = line_points(d)
            for name, p in zip((end.split(" ")[0] for end in text.split(" — ")[0].split(" ⇄ ")), (pts[0], pts[-1])):
                at[name] = p
        (w, h), names_ = view["view"]["canvas"], [n for n, _ in view["devices"]]
        top, right, bottom, left = (at[n] for n in names_)
        assert top[1] < right[1] < bottom[1] and left[0] < w / 2 < right[0] and max(p[1] for p in at.values()) < h


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestNodeFocus:
    @pytest.fixture(scope="class", params=[NETWORK, MESH], ids=["network", "mesh"])
    def run(self, request, tmp_path_factory):
        yield run_script(TestClient(app), tmp_path_factory.mktemp("focus"), request.param)

    @staticmethod
    def cleared(state: dict) -> bool:
        return not (state["card"] or state["focused"] or state["rings"] or state["dimmed"] or state["faded"] or state["pressed"] or state["status"])

    def test_node_links_and_neighbours_stay_and_the_rest_is_dimmed(self, run):
        res, r = run
        name = [d["name"] for d in res["devices"]]
        pairs = [(name[l["a"]], name[l["b"]]) for l in res["links"]] + [(name[l["device"]], l["stub"]) for l in res["stub_links"]]
        assert set(r["focus"]["nodes"]) == {*name, *(s["id"] for s in res["stubs"])}
        for node, s in r["focus"]["nodes"].items():
            mine = [p for p in pairs if node in p]
            assert set(s["lit_nodes"]) == {node}.union(*mine), node
            assert len(s["lit_links"]) == len(mine) and s["focused"] == s["pressed"] == [node] and s["rings"] == 1 and s["card"]
            assert all(any(text.replace("|", " ") in link for link in s["lit_links"]) for text in s["lit_labels"]), node
            assert s["dimmed"] > 0 and f"{len(mine)} links to {len(s['lit_nodes']) - 1} connected nodes" in s["status"]

    def test_every_way_to_clear(self, run):
        f = run[1]["focus"]
        for key in ("none", "same_node_again", "enter_again", "escape", "background", "card_closed_escape", "escape_in_card", "redraw"):
            assert self.cleared(f[key]), key
        assert f["enter"]["card"] and f["enter"]["focused"]

    def test_closing_the_card_keeps_the_highlight(self, run):
        s = run[1]["focus"]["card_closed"]
        assert not s["card"] and s["focused"] and s["dimmed"] and s["focus_back"]  # Escape on the node still clears it

    def test_link_card_with_a_highlight(self, run):
        f = run[1]["focus"]
        own, other = f["own_link"], f["other_link"]
        assert own["card"] and own["focused"] == f["enter"]["focused"] and own["clicked"].split(" — ")[0] in own["title"]
        assert other["card"] and not other["focused"] and not other["dimmed"] and other["pressed"] == [other["clicked"]]

    def test_svg_file_shows_the_highlight(self, run):
        f = run[1]["focus"]
        shown, svg = f["shown"], f["svg"]
        assert svg.count('data-dimmed="true"') == shown["dimmed"] and svg.count('data-focused="true"') == svg.count("data-focus-ring") == 1
        assert svg.count(' opacity="') == shown["faded"] > 0 and html_lib.escape(shown["status"], quote=False) in svg
        assert "aria-pressed" not in svg and f["json"]["highlighted_node"] == shown["focused"][0]
        assert run[1]["layers"]["all"]["json"]["map_view"]["highlighted_node"] is None

    def test_card_keeps_clear_of_the_node_and_its_neighbours(self, run):
        _, r = run
        canvas = r["map_services"]["canvas"]
        for node, s in r["focus"]["nodes"].items():
            card = [*s["at"], 288, 160]
            assert 0 <= card[0] <= 712 and 0 <= card[1] <= 440, node
            assert all(TestLabelSpacing.gap(card, on_page(b, canvas)) >= 0 for b in s["own"] + s["lit_boxes"]), node

    def test_card_leaves_room_around_port_labels(self, run):
        """The card covers no port label at all and keeps a visible margin to the highlighted ones and their nodes."""
        _, r = run
        canvas, gap = r["map_services"]["canvas"], TestLabelSpacing.gap
        for node, s in r["focus"]["nodes"].items():
            card = [*s["at"], 288, 160]
            labels = [(x, gap(card, on_page(x["box"], canvas))) for x in s["label_boxes"]]
            assert [x["text"] for x, free in labels if free < 0] == [], node
            near = [free for x, free in labels if x["lit"]] + [gap(card, on_page(b, canvas)) for b in s["own"] + s["lit_boxes"]]
            assert min(near) >= 12, node

    def test_label_reads_as_its_own_link(self, run):
        """Crossing links: no label lies on another line, and labels keep more than the bare minimum distance."""
        _, r = run
        view = r["map_services"]
        lines = [(name, line_points(d)) for name, d in r["focus"]["lines"]]
        for (_, text), (x, y, w, h) in zip(view["labels"], view["label_boxes"]):
            hit = [n for n, pts in lines if text.replace("|", " ") not in n and any(x < px < x + w and y < py < y + h for px, py in pts)]
            assert hit == [], text
        boxes = view["label_boxes"]
        assert min(TestLabelSpacing.gap(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:]) >= 6


def test_focus_strings_and_styles(client):
    for lang in ("th", "en"):
        assert html_lib.escape(UI["topo_map_hint"][lang], quote=False) in client.get(f"/topology?lang={lang}").text
    html = client.get("/topology?lang=en").text
    assert re.search(r'id="topo-view-status" aria-live="polite" class="[^"]*min-h-4', html)  # the map does not jump on a click
    assert "[data-map-item]:focus-visible" in html  # the keyboard focus shows while a card is pinned


def test_layers_change_no_safety_rule(client):
    """Display only: no deploy / storage import, and secrets still never reach the answer or the AI summary."""
    source = (REPO / "backend/core/topology_layers.py").read_text(encoding="utf-8")
    assert not re.search(r"^\s*(from|import)\s.*(deploy|netmiko|history_service|backend\.db|ai_translator)", source, re.M)
    body = client.post("/api/topology/analyze", files=[("files", ("a.txt", ("enable password TopSecretPw\n" + HQ).encode(), "text/plain"))]).json()
    assert body["devices"][0]["layers"] == ["l3"] and "TopSecretPw" not in json.dumps(body)
