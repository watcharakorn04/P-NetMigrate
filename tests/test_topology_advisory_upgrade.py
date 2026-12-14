"""Module 7 upgrade: link direction, stub nodes for peers that were not uploaded, configuration audit and the
advisory tailored to free-text requirements (rules first, optional AI). Also the guardrails: nothing is
fabricated, no credential leaves the machine or reaches the answer, and nothing here can be deployed.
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

from backend.core.advisory import Adjustments, advise_sections
from backend.core.ir import Provenance, Vendor
from backend.core.requirements import ai_section, parse_requirements
from backend.core.topology import TopologyInput, ai_summary, analyze
from backend.core.topology_peers import peer_name
from backend.deps import get_translator
from backend.i18n import UI
from backend.main import app
from tests.test_ai_hybrid import FakeLLM

REPO = Path(__file__).resolve().parent.parent
STATIC = REPO / "frontend" / "static"
C, H = "cisco_ios_xe", "huawei_vrp"

HQ = """hostname HQ-EDGE-R1
username admin secret 9 $9$HqSecretHash
enable password HqEnablePw
snmp-server community HqCommunity RW
interface GigabitEthernet0/0/0
 description LINK-TO-SW-CORE-01
 ip address 172.16.1.2 255.255.255.252
 ip nat inside
interface GigabitEthernet0/0/1
 ip address 10.9.0.1 255.255.255.0
interface GigabitEthernet0/0/3
 description ISP uplink
 ip address 203.0.113.2 255.255.255.252
 ip nat outside
router ospf 1
 network 172.16.1.0 0.0.0.3 area 0
ip route 0.0.0.0 0.0.0.0 203.0.113.1
ip route 10.20.0.0 255.255.0.0 172.16.1.1
ip http server
ntp server 10.20.0.5
logging host 10.20.0.6
line vty 0 4
 transport input telnet ssh
"""
CORE = """sysname SW-CORE-01
#
interface GigabitEthernet0/0/24
 undo portswitch
 ip address 172.16.1.1 255.255.255.252
#
interface GigabitEthernet0/0/1
 description to SW-ACC-07
 port link-type trunk
 port trunk allow-pass vlan 10
#
ip route-static 0.0.0.0 0.0.0.0 172.16.1.2
#
return
"""
ACCESS = """hostname SW-ACC-01
vlan 10
 name USERS
vlan 20
interface GigabitEthernet1/0/1
 switchport mode access
 switchport access vlan 10
 spanning-tree portfast
interface GigabitEthernet1/0/2
 switchport mode access
 switchport access vlan 20
interface GigabitEthernet1/0/3
interface GigabitEthernet1/0/24
 description uplink CORE9
 switchport mode trunk
interface Vlan10
 ip address 192.168.10.2 255.255.255.0
interface Vlan20
 ip address 192.168.20.2 255.255.255.0
"""
SECRETS = ("$9$HqSecretHash", "HqEnablePw", "HqCommunity")


def topo(*texts: str) -> dict:
    return analyze([TopologyInput(f"f{i}.txt", t) for i, t in enumerate(texts)])


def stub_of(result: dict, port: str, kind: str | None = None) -> tuple[dict, dict]:
    link = next(l for l in result["stub_links"] if l["port"] == port and (kind is None or l["kind"] == kind))
    return next(s for s in result["stubs"] if s["id"] == link["stub"]), link


def port(result: dict, name: str, device: int = 0) -> dict:
    return next(p for p in result["devices"][device]["ports"] if p["name"] == name)


def findings(text: str) -> dict[str, dict]:
    return {f["id"]: f for f in topo(text)["devices"][0]["audit"]["findings"]}


@pytest.fixture
def client():
    app.dependency_overrides[get_translator] = lambda: None
    yield TestClient(app)
    app.dependency_overrides.pop(get_translator, None)


# ------------------------------------------------------------------------------------------- stubs


class TestStubs:
    def test_core_switch_named_in_description(self):
        stub, link = stub_of(topo(HQ), "GigabitEthernet0/0/0")
        assert stub["name"] == stub["label"] == "SW-CORE-01" and stub["name_source"] == "description"
        assert stub["ips"] == ["172.16.1.1"] and stub["status"] == "unuploaded" and stub["networks"] == ["10.20.0.0/16"]
        assert link["local_ip"] == "172.16.1.2/30" and link["remote_ip"] == "172.16.1.1" and link["subnet"] == "172.16.1.0/30"
        assert link["direction"] == "downlink" and link["traffic"] == "inbound"

    def test_isp_next_hop(self):
        stub, link = stub_of(topo(HQ), "GigabitEthernet0/0/3")
        assert stub["status"] == "external" and "isp" in stub["categories"] and stub["ips"] == ["203.0.113.1"]
        assert stub["name"] is None and stub["label"] == "ISP / WAN"  # the provider's name is not in the file
        assert link["remote_ip_source"] == "next_hop" and link["direction"] == "uplink" and link["traffic"] == "outbound"

    def test_services_and_bare_subnet(self):
        r = topo(HQ)
        ntp = next(s for s in r["stubs"] if s["ips"] == ["10.20.0.5"])
        assert ntp["categories"] == ["ntp"]
        # reached through the specific static route, so the local port is proven
        assert next(l for l in r["stub_links"] if l["stub"] == ntp["id"])["port"] == "GigabitEthernet0/0/0"
        assert any(s["categories"] == ["syslog"] and s["ips"] == ["10.20.0.6"] for s in r["stubs"])
        stub, link = stub_of(r, "GigabitEthernet0/0/1")
        assert stub["categories"] == ["subnet"] and stub["subnet"] == "10.9.0.0/24" and link["remote_ip"] is None

    def test_nothing_is_fabricated(self):
        r = topo(HQ)
        for s in r["stubs"]:
            assert not {"vendor", "model", "role"} & set(s)
            assert s["status"] in ("unuploaded", "external")
        assert len(r["devices"]) == 1 and r["links"] == []  # stubs never become devices or links

    def test_upload_replaces_the_stub(self):
        r = topo(HQ, CORE)
        assert all(s["name"] != "SW-CORE-01" and "172.16.1.1" not in s["ips"] for s in r["stubs"])
        link = r["links"][0]
        assert link["a_port"] == "GigabitEthernet0/0/0" and link["b_port"] == "GigabitEthernet0/0/24"
        stub, _ = stub_of(r, "GigabitEthernet0/0/1", "description")  # trunk of the core: named peer, no IP
        assert stub["name"] == "SW-ACC-07" and stub["ips"] == []

    def test_p2p_peer_is_marked_inferred(self):
        r = topo("hostname R1\ninterface GigabitEthernet0/1\n ip address 10.0.0.1 255.255.255.252\n")
        stub, link = stub_of(r, "GigabitEthernet0/1")
        assert stub["ips"] == ["10.0.0.2"] and stub["categories"] == ["p2p"] and link["remote_ip_source"] == "inferred_p2p"
        assert link["direction"] == "unknown" and link["direction_reason"] is None  # no evidence -> no guess

    def test_ebgp_peer(self):
        r = topo("sysname R1\n#\ninterface GigabitEthernet0/0/1\n ip address 10.0.0.1 255.255.255.0\n#\n"
                 "bgp 65001\n peer 10.0.0.9 as-number 65002\n#\nreturn\n")
        stub, link = stub_of(r, "GigabitEthernet0/0/1")
        assert stub["asn"] == 65002 and stub["status"] == "external" and link["kind"] == "bgp"
        assert (link["direction"], link["direction_reason"]) == ("uplink", "ebgp")

    def test_egress_port_unknown_with_dynamic_routing(self):
        text = HQ.replace("ip route 10.20.0.0 255.255.0.0 172.16.1.1\n", "")
        ntp = next(l for l in topo(text)["stub_links"] if l["remote_ip"] == "10.20.0.5")
        assert ntp["port"] is None and ntp["direction"] == "unknown"  # OSPF may know a better path

    def test_shutdown_port_has_no_peer(self):
        r = topo("hostname R1\ninterface GigabitEthernet0/1\n description TO-SW-9\n ip address 10.0.0.1 255.255.255.252\n shutdown\n")
        assert r["stubs"] == []

    def test_vrrp_virtual_ip_of_an_uploaded_device_is_not_a_stub(self):
        gw = "hostname GW1\ninterface Vlan10\n ip address 10.1.1.2 255.255.255.0\n vrrp 1 ip 10.1.1.1\n"
        sw = "hostname SW1\ninterface Vlan10\n ip address 10.1.1.9 255.255.255.0\nip default-gateway 10.1.1.1\n"
        r = topo(gw, sw)
        assert r["stubs"] == []
        assert (r["links"][0]["direction"], r["links"][0]["direction_reason"]) == ("downlink", "default_route")

    def test_two_unnamed_isps_stay_separate(self):
        r = topo("hostname R1\ninterface GigabitEthernet0/1\n description ISP\ninterface GigabitEthernet0/2\n description ISP\n")
        assert len(r["stubs"]) == 2 and all(s["status"] == "external" for s in r["stubs"])

    def test_service_flag_covers_only_pure_servers(self):
        flags = {s["label"]: s["service"] for s in topo(HQ)["stubs"]}
        assert flags == {"SW-CORE-01": False, "10.9.0.0/24": False, "ISP / WAN": False, "10.20.0.5": True, "10.20.0.6": True}
        # a server that is also a next hop is a network peer: it stays on the map
        r = topo(HQ + "ntp server 203.0.113.1\n")
        both = next(s for s in r["stubs"] if "203.0.113.1" in s["ips"])
        assert {"next_hop", "ntp"} <= set(both["categories"]) and both["service"] is False

    @pytest.mark.parametrize("text,name", [
        ("LINK-TO-SW-CORE-01", "SW-CORE-01"), ("Link to SW-CORE-01 Gi1/0/1", "SW-CORE-01"), ("Uplink-to-CORE1", "CORE1"),
        ("TO_R2_G0/0/1", "R2"), ("*** Connected to DIST-SW2 (Gi1/0/1) ***", "DIST-SW2"), ("WAN to ISP-TRUE", "ISP-TRUE"),
        ("ISP uplink", None), ("Users floor 2", None), ("VLAN10 users", None), ("LAN-10", None), ("to the internet", None),
        ("to GigabitEthernet0/0/1", None), ("", None), (None, None)])
    def test_peer_name(self, text, name):
        assert peer_name(text) == name


class TestDirection:
    def test_link_between_uploaded_devices(self):
        link = topo(HQ, CORE)["links"][0]
        assert (link["direction"], link["b_direction"], link["traffic"]) == ("downlink", "uplink", "inbound")
        assert link["direction_reason"] == "nat"

    def test_default_route_then_tier(self):
        a = "hostname SW-A\ninterface GigabitEthernet0/1\n no switchport\n ip address 10.0.0.1 255.255.255.0\n{}"
        b = "hostname SW-B\ninterface GigabitEthernet0/1\n no switchport\n ip address 10.0.0.2 255.255.255.0\n"
        link = topo(a.format("ip route 0.0.0.0 0.0.0.0 10.0.0.2\n"), b)["links"][0]
        assert (link["direction"], link["direction_reason"]) == ("uplink", "default_route")
        assert topo(a.format(""), b)["links"][0]["direction"] == "peer"  # same tier
        by_name = topo(a.format("").replace("SW-A", "SW-ACC-1"), b.replace("SW-B", "SW-CORE-1"))["links"][0]
        assert (by_name["direction"], by_name["direction_reason"]) == ("uplink", "tier")

    def test_contradicting_ends_do_not_pick_a_side(self):
        one = "hostname X1\ninterface GigabitEthernet0/1\n description uplink\n ip address 10.0.0.{} 255.255.255.252\n"
        link = topo(one.format(1), one.format(2).replace("X1", "X2"))["links"][0]
        assert link["direction_reason"] == "tier" and link["direction"] == "peer"

    def test_ports(self):
        r = topo(HQ)
        assert port(r, "GigabitEthernet0/0/3")["direction"] == "uplink"
        assert port(r, "GigabitEthernet0/0/1")["direction_reason"] == "lan_subnet"
        acc = topo(ACCESS)
        assert (port(acc, "GigabitEthernet1/0/1")["direction"], port(acc, "GigabitEthernet1/0/1")["direction_reason"]) == ("downlink", "access_port")
        assert port(acc, "GigabitEthernet1/0/3")["direction"] == "unknown"
        assert port(acc, "GigabitEthernet1/0/24")["direction"] == "uplink"

    def test_huawei_nat_outbound(self):
        r = topo("sysname R1\n#\ninterface GigabitEthernet0/0/1\n ip address 10.0.0.1 255.255.255.252\n nat outbound 2000\n#\nreturn\n")
        assert (port(r, "GigabitEthernet0/0/1")["direction"], port(r, "GigabitEthernet0/0/1")["direction_reason"]) == ("uplink", "nat")


# ------------------------------------------------------------------------------------------- audit


class TestAudit:
    def test_hq_edge_findings(self):
        f = findings(HQ)
        expected = {"security.telnet": "high", "security.wan_no_acl": "high", "security.weak_credentials": "high",
                    "security.snmp_v2c": "high", "routing.nat_incomplete": "medium", "security.http": "medium",
                    "security.vty_no_acl": "medium", "security.vty_no_aaa": "medium", "routing.ospf_not_advertised": "medium",
                    "ntp.single": "low", "logging.no_source": "low", "ha.single_default": "low", "qos.none": "low",
                    "interface.no_description": "low"}
        assert {k: f[k]["severity"] for k in expected} == expected
        assert f["security.wan_no_acl"]["ports"] == ["GigabitEthernet0/0/3"]
        assert f["security.weak_credentials"]["lines"] == [3] and f["security.snmp_v2c"]["lines"] == [4]
        assert "10.9.0.0/24" in f["routing.ospf_not_advertised"]["detail_en"]
        assert "203.0.113.0" not in f["routing.ospf_not_advertised"]["detail_en"]  # the ISP link must not be advertised

    def test_sorted_bilingual_and_counted(self):
        audit = topo(HQ)["devices"][0]["audit"]
        order = [("high", "medium", "low").index(x["severity"]) for x in audit["findings"]]
        assert order == sorted(order) and sum(audit["counts"].values()) == len(order)
        for x in audit["findings"]:
            assert x["title_th"] and x["title_en"] and x["title_th"] != x["title_en"] and set(x["suggestion"]) == {C, H}

    def test_unknown_values_are_commented_placeholders(self):
        for text in (HQ, CORE, ACCESS):
            for x in findings(text).values():
                for vendor, mark in ((C, "!"), (H, "#")):
                    for line in x["suggestion"][vendor]:
                        assert "<" not in line or line.startswith(mark), (x["id"], line)

    def test_credentials_never_in_the_result(self):
        r = topo(HQ)
        r.pop("_irs")
        for secret in SECRETS:
            assert secret not in json.dumps(r) and secret not in json.dumps(ai_summary(r))

    def test_access_switch(self):
        f = findings(ACCESS)
        assert f["security.no_dhcp_snooping"]["suggestion"][C] == ["ip dhcp snooping vlan 10,20", "ip dhcp snooping"]
        assert "dhcp snooping enable vlan" not in "\n".join(f["security.no_dhcp_snooping"]["suggestion"][H])
        assert f["security.no_bpdu_guard"]["suggestion"][H] == ["stp bpdu-protection"]
        assert f["interface.unused_open"]["ports"] == ["GigabitEthernet1/0/3"]
        assert f["interface.trunk_all_vlans"]["ports"] == ["GigabitEthernet1/0/24"]
        assert {"ntp.none", "logging.no_host", "security.vty_missing"} <= set(f)

    def test_acl_and_policy_references(self):
        text = HQ.replace(" ip nat outside\n", " ip nat outside\n ip access-group 120 in\n service-policy output QP\n")
        f = findings(text)
        assert "ACL: 120" in f["security.acl_undefined"]["detail_en"] and f["security.acl_undefined"]["lines"]
        assert "QP" in f["qos.policy_undefined"]["detail_en"] and "security.wan_no_acl" not in f
        f = findings(text + "access-list 120 permit ip any any\npolicy-map QP\n class class-default\n")
        assert "security.acl_undefined" not in f and "qos.policy_undefined" not in f
        assert f["security.wan_acl_permit_any"]["severity"] == "high"

    def test_huawei_acl_reference(self):
        base = "sysname R1\n#\n{}user-interface vty 0 4\n acl 2000 inbound\n authentication-mode aaa\n protocol inbound ssh\n#\nreturn\n"
        assert "security.acl_undefined" in findings(base.format(""))
        f = findings(base.format("acl number 2000\n rule 5 permit source 10.0.0.0 0.0.0.255\n#\n"))
        assert not {"security.acl_undefined", "security.vty_no_acl", "security.vty_no_aaa", "security.telnet"} & set(f)

    def test_complete_settings_are_not_reported(self):
        good = ("hostname R1\nip ssh version 2\nno ip http server\nlogging host 10.0.0.5\nlogging source-interface Loopback0\n"
                "ntp server 10.0.0.5\nntp server 10.0.0.6\nip access-list standard MG\n permit 10.0.0.0 0.0.0.255\n"
                "line vty 0 4\n access-class MG in\n login local\n transport input ssh\n")
        assert not [x for x in findings(good) if x.split(".")[0] in ("security", "logging", "ntp")]


# ------------------------------------------------------------------------------------ requirements


def req(text: str, config: str = ACCESS):
    return parse_requirements(text, topo(config)["_irs"][0])


class TestRequirementRules:
    def test_values(self):
        a = req("NTP 10.1.1.1, 10.1.1.2 and syslog 10.1.1.9\nLimit uplinks to 50 Mbps. Max 5 MAC per port\nidle timeout 5 minutes\n"
                "SSH only from 10.9.0.0/24\nviolation action shutdown\nvoice gets 30%\nadd VLAN 30 name GUEST and VLAN 40").adjustments
        assert [str(i) for i in a.ntp_servers] == ["10.1.1.1", "10.1.1.2"] and [str(i) for i in a.syslog_hosts] == ["10.1.1.9"]
        assert (a.uplink_kbps, a.max_mac, a.idle_minutes, a.violation, a.voice_percent) == (50_000, 5, 5, "shutdown", 30)
        assert [str(n) for n in a.mgmt] == ["10.9.0.0/24"] and a.vlans == {30: "GUEST", 40: None}

    def test_thai(self):
        a = req("ไม่ใช้ QoS\nMAC ไม่เกิน 4 ต่อพอร์ต\nเพิ่ม VLAN 60 ชื่อ CAM\nไม่ต้องปิดพอร์ตที่ไม่ได้ใช้\nจำกัดความเร็ว 20 Mbps").adjustments
        assert a.disabled == {"qos", "shut_unused"} and a.max_mac == 4 and a.vlans == {60: "CAM"} and a.uplink_kbps == 20_000

    @pytest.mark.parametrize("text", [
        "do not limit uplinks to 50 Mbps", "ntp server should not be 10.1.1.1", "disable SSH from 10.0.0.0/8",
        "do not disable port security", "do not add VLAN 30", "use VRRP on the gateways"])
    def test_negated_or_unknown_is_never_applied(self, text):
        r = req(text)
        assert r.adjustments == Adjustments() and r.unmatched == [text]

    @pytest.mark.parametrize("text", [
        "ntp 999.1.1.1", "management from 0.0.0.0/0", "add VLAN 4095", "add VLAN 10", "do not touch Gi9/9/9", "max 0 MAC per port",
        "limit uplink to 1 kbps"])
    def test_unusable_values_are_reported(self, text):
        r = req(text)
        assert r.adjustments == Adjustments() and r.clauses[0].problems and not r.clauses[0].applied and not r.unmatched

    def test_secret_lines_are_dropped_whole(self):
        r = req("the admin password is hunter2\nadd VLAN 30\nรหัสผ่านคือ abc\npre-shared key X9")
        assert r.secrets_removed == 3 and [c.text for c in r.clauses] == ["add VLAN 30"]

    def test_templates_follow_the_adjustments(self):
        r = topo(ACCESS)
        ir = r["_irs"][0]
        adj = parse_requirements("no QoS\nmax 5 MAC per port\ndo not touch Gi1/0/2\nkeep unused ports up\nno dhcp snooping\n"
                                 "allow inter-vlan traffic\nNTP 10.1.1.1\nsyslog 10.1.1.9\nadd VLAN 30 name GUEST\nSSH only from 10.9.0.0/24", ir).adjustments
        s = advise_sections(ir, set(), adj)
        assert "ntp server 10.1.1.1" in s[1][C] and "ntp-service unicast-server 10.1.1.1" in s[1][H]
        assert "logging host 10.1.1.9" in s[1][C] and "info-center loghost 10.1.1.9" in s[1][H]
        assert s[1][C][s[1][C].index("vlan 30") + 1] == " name GUEST" and " description GUEST" in s[1][H]
        for vendor in (C, H):
            assert all(l[0] in "!#" for l in s[2][vendor])  # QoS left out, only comments
            sec = "\n".join(s[3][vendor])
            assert "snooping" not in sec and "INTER-SUBNET" not in sec and "10.9.0.0 0.0.0.255" in sec
            assert "GigabitEthernet1/0/2" not in sec and "GigabitEthernet1/0/3" not in sec
        assert " switchport port-security maximum 5" in s[3][C] and " port-security max-mac-num 5" in s[3][H]

    def test_default_adjustments_change_nothing(self):
        r = topo(HQ, ACCESS)
        for ir in r["_irs"]:
            assert advise_sections(ir, set()) == advise_sections(ir, set(), Adjustments())


class TestAiSection:
    def test_gates(self):
        out = ai_section(["configure terminal", "interface Vlan10", " vrrp 1 ip 192.168.10.1", "username x secret y", "reload",
                          "crypto key generate rsa", "ip route 10.0.0.0 255.255.255.2555 10.1.1.1", "# note", "end", "write memory",
                          "ntp server <NTP_IP>"],
                         Vendor.CISCO_IOS_XE)
        commands = [l for l in out if not l.startswith("!")]
        assert commands == ["interface Vlan10", " vrrp 1 ip 192.168.10.1"]
        assert Provenance.AI.value in out[1] and "secret y" not in "\n".join(out) and "! note" in out
        assert "! ntp server <NTP_IP>" in out

    def test_nothing_usable(self):
        assert ai_section(["end", "reload"], Vendor.HUAWEI_VRP) == []


# --------------------------------------------------------------------------------------------- API


class TestTailorApi:
    URL = "/api/topology/tailor"

    def post(self, client, requirement: str, text: str = HQ, **data):
        return client.post(self.URL, files=[("files", ("hq.txt", text.encode(), "text/plain"))],
                           data={"requirement": requirement, **data})

    def use_ai(self, reply):
        llm = FakeLLM(reply)
        app.dependency_overrides[get_translator] = llm.translator
        return llm

    def test_analyze_returns_the_new_parts(self, client):
        body = client.post("/api/topology/analyze", files=[("files", ("hq.txt", HQ.encode(), "text/plain"))]).json()
        assert body["stubs"] and body["stub_links"] and body["devices"][0]["audit"]["findings"]
        assert body["summary"]["not_uploaded_stubs"] == body["stubs"]
        assert not any(s in json.dumps(body) for s in SECRETS)

    def test_rules_only_preview(self, client):
        body = self.post(client, "NTP 10.1.1.10\nuse VRRP").json()
        assert body["name"] == "HQ-EDGE-R1" and body["deployable"] is False and body["ai"]["status"] == "not_requested"
        assert "ntp server 10.1.1.10" in body["advisory"]["1"][C]
        for vendor, mark in ((C, "!"), (H, "#")):
            assert all(l.startswith(f"{mark} ⚠") for l in body["advisory"]["notice"][vendor])
        assert [bool(c["applied"]) for c in body["clauses"]] == [True, False]
        assert not any(s in json.dumps(body) for s in SECRETS)

    def test_validation(self, client):
        assert self.post(client, "   ").status_code == 422
        assert self.post(client, "x" * 2001).status_code == 422
        assert self.post(client, "no QoS", device="5").status_code == 422
        assert self.post(client, "no QoS", device="-1").status_code == 422

    def test_device_is_selected(self, client):
        files = [("files", (n, t.encode(), "text/plain")) for n, t in (("a.txt", HQ), ("b.txt", ACCESS))]
        body = client.post(self.URL, files=files, data={"requirement": "no QoS", "device": "1"}).json()
        assert body["name"] == "SW-ACC-01"

    def test_ai_gets_only_unmatched_clauses_and_no_identity(self, client):
        llm = self.use_ai(lambda p: {C: ["interface Vlan10", " vrrp 1 ip <VIP>"], H: ["interface Vlanif10", "snmp-agent community read cipher Leak1"]})
        body = self.post(client, "NTP 10.1.1.10\nuse VRRP on the gateways", use_ai="true").json()
        assert body["ai"] == {"status": "ok", "label": "มาจาก AI ต้องตรวจสอบก่อนใช้"}
        assert "VRRP" in llm.sent and "10.1.1.10" not in llm.sent
        assert not any(s in llm.sent for s in (*SECRETS, "HQ-EDGE-R1", "SW-CORE-01", "203.0.113", "admin"))
        assert "มาจาก AI ต้องตรวจสอบก่อนใช้" in "\n".join(body["advisory"]["ai"][C])
        assert "Leak1" not in json.dumps(body)

    def test_ai_is_never_called_without_consent_or_need(self, client):
        llm = self.use_ai(lambda p: {C: ["x"], H: ["x"]})
        assert self.post(client, "use VRRP").json()["ai"]["status"] == "not_requested"
        assert self.post(client, "no QoS", use_ai="true").json()["ai"]["status"] == "not_needed"
        assert llm.requests == []

    def test_a_secret_blocks_ai_completely(self, client):
        llm = self.use_ai(lambda p: {C: ["x"], H: ["x"]})
        body = self.post(client, "the password is\nhunter2\nuse VRRP", use_ai="true").json()
        assert body["ai"]["status"] == "blocked_secret" and body["secrets_removed"] == 1 and llm.requests == []

    @pytest.mark.parametrize("reply", [{"text": "no"}, {C: "not a list", H: []}, {C: ["reload"], H: ["reboot"]}])
    def test_bad_ai_answer_falls_back_to_rules(self, client, reply):
        self.use_ai(lambda p: reply)
        body = self.post(client, "NTP 10.1.1.10\nuse VRRP", use_ai="true").json()
        assert body["ai"]["status"] == "failed" and body["advisory"]["ai"] == {C: [], H: []}
        assert "ntp server 10.1.1.10" in body["advisory"]["1"][C]

    def test_no_ai_available(self, client):
        assert self.post(client, "use VRRP", use_ai="true").json()["ai"]["status"] == "unavailable"

    def test_never_deployed_nor_stored(self):
        for name in ("core/advisory.py", "core/config_audit.py", "core/requirements.py", "core/topology_peers.py", "routes/topology.py"):
            source = (REPO / "backend" / name).read_text(encoding="utf-8")
            assert not re.search(r"^\s*(from|import)\s.*(deploy|netmiko|history_service|backend\.db)", source, re.M), name
        assert "/api/deploy\"" not in (STATIC / "js" / "topology.js").read_text(encoding="utf-8")


# ---------------------------------------------------------------------------------------------- UI


def run_script(client, tmp_path, *configs: str) -> tuple[dict, dict]:
    """(analyze answer, harness report) of the real page script for these configs."""
    files = [("files", (f"f{i}.txt", t.encode(), "text/plain")) for i, t in enumerate(configs)]
    res = client.post("/api/topology/analyze", files=files).json()
    (tmp_path / "a.json").write_text(json.dumps(res), encoding="utf-8")
    run = subprocess.run([shutil.which("node"), str(REPO / "tests/js/topology_harness.js"), str(STATIC / "js/app.js"),
                          str(STATIC / "js/topology.js"), str(STATIC / "samples"), str(tmp_path / "a.json")],
                         capture_output=True, text=True, timeout=60, encoding="utf-8")
    assert run.returncode == 0, run.stderr
    return res, json.loads(run.stdout.strip().splitlines()[-1])


def overlaps(a: list[float], b: list[float]) -> bool:
    return a[0] < b[0] + b[2] and b[0] < a[0] + a[2] and a[1] < b[1] + b[3] and b[1] < a[1] + a[3]


LONG_NAME = "BRANCH-CHIANGMAI-DISTRIBUTION-ROUTER-02"
BRANCH = f"""hostname BR-R2
interface GigabitEthernet0/0
 description LINK-TO-{LONG_NAME}
 ip address 172.16.9.1 255.255.255.252
interface GigabitEthernet0/1
 ip address 10.9.0.2 255.255.255.0
ntp server 10.20.0.5
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
class TestMap:
    def test_service_nodes_are_off_the_map_until_toggled(self, client, tmp_path):
        res, r = run_script(client, tmp_path, HQ, CORE)
        service = {s["id"] for s in res["stubs"] if s["service"]}
        primary = [s["id"] for s in res["stubs"] if not s["service"]]
        before, after = r["map_default"], r["map_services"]
        assert len(service) == 2 and before["stubs"] == primary and not service & set(before["stub_links"])
        assert (before["hidden"], before["label"], before["pressed"]) == (False, "SHOW 2", "false")
        assert after["stubs"] == [s["id"] for s in res["stubs"]] and (after["label"], after["pressed"]) == ("HIDE 2", "true")
        # nothing is lost while they are hidden: the table and the export always have them
        assert service <= {i for i, _ in r["stub_rows"]} and r["export_json"]["stubs"] == res["stubs"]

    def test_no_toggle_without_service_nodes(self, client, tmp_path):
        assert run_script(client, tmp_path, ACCESS)[1]["map_default"]["hidden"] is True

    @pytest.mark.parametrize("configs", [(HQ,), (HQ, CORE), (HQ, CORE, BRANCH), (HQ, CORE, BRANCH, ACCESS)], ids=len)
    def test_boxes_and_labels_never_overlap(self, client, tmp_path, configs):
        _, r = run_script(client, tmp_path, *configs)
        for view in (r["map_default"], r["map_services"]):
            boxes, (width, height) = view["boxes"], view["canvas"]
            assert all(x >= 0 and y >= 0 and x + w <= width and y + h <= height for x, y, w, h in boxes)
            everything = boxes + view["label_boxes"]
            clashes = [(a, b) for i, a in enumerate(everything) for b in everything[i + 1:] if overlaps(a, b)]
            assert clashes == []

    def test_crowded_map_still_fits(self, client, tmp_path):
        many = "hostname R1\n" + "".join(
            f"interface GigabitEthernet0/{i}\n description to SW-ACC-{i:02d}\n ip address 10.0.{i}.1 255.255.255.252\n" for i in range(40))
        _, r = run_script(client, tmp_path, many, CORE, BRANCH)
        boxes = r["map_default"]["boxes"]
        assert len(boxes) > 40 and not any(overlaps(a, b) for i, a in enumerate(boxes) for b in boxes[i + 1:])

    def test_long_names_wrap_instead_of_being_cut(self, client, tmp_path):
        _, r = run_script(client, tmp_path, BRANCH)
        rows = next(n for n in r["map_default"]["names"] if n[0].startswith("BRANCH"))
        assert "…" not in "".join(rows) and "".join(rows).startswith(LONG_NAME) and rows[0] != LONG_NAME

    def test_direction_belongs_to_each_interface(self, client, tmp_path):
        res, r = run_script(client, tmp_path, HQ, CORE)
        assert r["link_table_directions"] == ["downlink"] and r["link_table_peer_directions"] == ["uplink"]
        hq, core = r["link_tips"][0]
        assert hq.startswith("HQ-EDGE-R1 GigabitEthernet0/0/0: ▼ DOWN (in)") and "SW-CORE-01 ENTERS HQ-EDGE-R1" in hq
        assert core.startswith("SW-CORE-01 GigabitEthernet0/0/24: ▲ UP (out)") and "LEAVES TO HQ-EDGE-R1" in core
        assert hq.endswith("EVIDENCE: WHY_NAT") and core.endswith("EVIDENCE: WHY_NAT")
        labels = [tuple(x) for x in r["map_default"]["labels"]]
        link = res["links"][0]
        ip = {(d["name"], p["name"]): p["ip"] for d in res["devices"] for p in d["ports"]}
        # port + its own address on the canvas; the direction is the arrow on the line
        assert ("a", f"G0/0/0|{ip['HQ-EDGE-R1', link['a_port']]}") in labels and ("b", f"G0/0/24|{ip['SW-CORE-01', link['b_port']]}") in labels
        assert ("a", "G0/0/3|203.0.113.2/30") in labels  # ISP side of the edge router
        assert r["export_svg"].count('data-dir-marker="downlink"') >= 1 and r["export_svg"].count('data-dir-marker="uplink"') >= 2
        assert any(t.startswith("HQ-EDGE-R1 GigabitEthernet0/0/3: ▲") and "LEAVES TO ISP / WAN" in t for t in r["card_tips"])


class TestUi:
    def test_thai_direction_wording(self):
        assert (UI["dir_uplink"]["th"], UI["dir_downlink"]["th"]) == ("ขาออก", "ขาเข้า")

    def test_service_toggle_markup(self, client):
        html = client.get("/topology?lang=th").text
        button = re.search(r'<button id="topo-services"[^>]*>', html).group(0)
        assert 'aria-pressed="false"' in button and re.search(r'class="[^"]*\bhidden\b', button)
        for key in ("topo_services_show", "topo_services_hide"):
            assert "{n}" in UI[key]["th"] and "{n}" in UI[key]["en"]
        for direction in ("uplink", "downlink", "peer"):
            assert all("{node}" in UI[f"dirtip_{direction}"][x] and "{peer}" in UI[f"dirtip_{direction}"][x] for x in ("th", "en"))

    def test_markup_both_languages(self, client):
        for lang in ("en", "th"):
            html = client.get(f"/topology?lang={lang}").text
            for id_ in ("topo-stubs", "topo-stubs-count", "audit-device", "audit-list", "req-text", "req-ai", "req-apply",
                        "req-reset", "req-result", "req-clauses"):
                assert html.count(f'id="{id_}"') == 1, id_
            for key in ("topo_stubs", "topo_stub_legend", "topo_direction", "aud_title", "req_title", "req_preview", "adv_never_deployed"):
                assert html_lib.escape(UI[key][lang], quote=False) in html, key
        assert re.search(r'id="req-ai"[^>]*disabled', html) and re.search(r'id="req-apply"[^>]*disabled', html)

    @pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
    def test_script(self, client, tmp_path):
        files = [("files", (n, t.encode(), "text/plain")) for n, t in (("hq.txt", HQ), ("core.txt", CORE), ("acc.txt", ACCESS))]
        res = client.post("/api/topology/analyze", files=files).json()
        tailored = client.post("/api/topology/tailor", files=files,
                               data={"requirement": "NTP 10.1.1.10\nuse VRRP\nntp 999.1.1.1\npassword abc"}).json()
        (tmp_path / "a.json").write_text(json.dumps(res), encoding="utf-8")
        (tmp_path / "t.json").write_text(json.dumps(tailored), encoding="utf-8")
        run = subprocess.run([shutil.which("node"), str(REPO / "tests/js/topology_harness.js"), str(STATIC / "js/app.js"),
                              str(STATIC / "js/topology.js"), str(STATIC / "samples"), str(tmp_path / "a.json"), str(tmp_path / "t.json")],
                             capture_output=True, text=True, timeout=60, encoding="utf-8")
        assert run.returncode == 0, run.stderr
        r = json.loads(run.stdout.strip().splitlines()[-1])

        assert {(i, s) for i, s, _ in r["map"]["stubs"]} == {(s["id"], s["status"]) for s in res["stubs"]}
        assert all(("EXTERNAL" if s == "external" else "NOT UPLOADED") in text for _, s, text in r["map"]["stubs"])
        assert [(i, d) for i, d, _ in r["map"]["stub_links"]] == [(l["stub"], l["direction"]) for l in res["stub_links"]]
        isp = next(text for _, d, text in r["map"]["stub_links"] if d == "uplink" and "203.0.113.1" in text)
        assert "G0/0/3 203.0.113.2/30 → 203.0.113.1" in isp and "UP (out)" in isp
        assert r["map"]["link_directions"] == r["link_table_directions"] == [l["direction"] for l in res["links"]]
        assert [i for i, _ in r["stub_rows"]] == [l["stub"] for l in res["stub_links"]] and r["stubs_count"] == str(len(res["stubs"]))
        assert "uplink" in r["card_directions"] and "unknown" not in r["card_directions"]

        assert r["audit"]["ids"] == [f["id"] for f in res["devices"][0]["audit"]["findings"]]
        assert r["audit"]["counts"] == [str(res["devices"][0]["audit"]["counts"][s]) for s in ("high", "medium", "low")]
        assert r["audit_last"] == [f["id"] for f in res["devices"][-1]["audit"]["findings"]] and r["req"]["synced_device"]

        q = r["req"]
        assert q["disabled_empty"] and q["enabled"] and not q["result_hidden"]
        assert q["posted"][-3:] == [["requirement", "no QoS"], ["device", "0"], ["use_ai", "false"]]
        assert [n for k, n in q["posted"] if k == "files"] == ["cisco_sample.txt", "huawei_sample.txt", "core.cfg"]  # files behind the result
        assert q["clauses"] == ["applied", "unmatched", "problem"] and q["notes"] == "1 DROPPED"
        assert q["cisco"].startswith("! ⚠") and "ntp server 10.1.1.10" in q["cisco"] and q["huawei"].startswith("# ⚠")
        assert q["reset"] == {"same": True, "hidden": True}
        assert r["export_json"]["stubs"] == res["stubs"] and r["export_json"]["stub_links"] == res["stub_links"]
        assert not any("deploy" in u for u in r["urls"])


class TestRowLayout:
    """v0.6.21: port rows, link rows and peer rows wrap only at deliberate places."""

    def test_address_wraps_left_aligned_under_the_port(self, client):
        html = client.get("/topology").text
        assert '.nm-port::after { content: ""; flex: 1 1 0; order: 1; }' in html and ".nm-port-addr { order: 2;" in html
        assert 'id="topo-devices" class="grid gap-4 md:grid-cols-2 2xl:grid-cols-3"' in html

    @pytest.mark.skipif(shutil.which("node") is None, reason="Node.js not installed")
    def test_rows(self, client, tmp_path):
        res, r = run_script(client, tmp_path, HQ, CORE, BRANCH)
        rows = r["layout"]
        assert len(rows["ports"]) == sum(len(d["ports"]) for d in res["devices"])
        assert all("ml-auto" not in cls and "truncate" not in cls for row in rows["ports"] for cls in row)
        assert any("nm-port-addr" in row[-1] and "whitespace-nowrap" in row[-1] for row in rows["ports"])
        # both ends of a link: one grid, [label, badge, label, badge]
        assert rows["link_directions"] == [["SPAN", "data-direction", "SPAN", "data-peer-direction"]] * len(res["links"])
        l = res["links"][0]
        a, b = res["devices"][l["a"]]["name"], res["devices"][l["b"]]["name"]
        assert rows["link_ends"][0] == [f"{a} {l['a_port']} ⇄", f"{b} {l['b_port']}"]
        # the peer's description is a line of its own, not squeezed next to name + status badge
        assert all(n == 2 for n in rows["peer_lines"]) and len(rows["peer_lines"]) == len(res["stub_links"])
