"""Enterprise / Core upgrades (after commit 2a569f5): MSTP, BGP, VRRP, DAI testing.

1. Every Huawei sub-view block ends with an explicit `quit` (renderer + final assembly
   `huawei_vrp.close_views`, every mode): interface, port-group, user-interface,
   radius-server / hwtacacs-server template, stp region-configuration, bgp (+ ipv4-family).
2. Cisco VRRP `vrrp <g> track <obj> decrement <dec>` resolves through the global
   `track <obj> interface <if> line-protocol` object, like HSRP.
3. `bgp log-neighbor-changes` <-> `log-peer-change` at bgp view level.
4. `ip arp inspection vlan ...` is intentionally "แปลงไม่ได้" and never auto-sent to AI.
5. SNMPv3 group ACL range 2000–3999 in the AI prompt; a group whose ACL is missing from the
   converted file gets a review warning.
"""

from __future__ import annotations

import re

import pytest

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, RenderedLine
from backend.core.renderers.common import WARN_HSRP_TO_VRRP, WARN_SNMP_ACL_MISSING
from backend.core.renderers.huawei_vrp import close_views, guard_snmp_acl_refs
from backend.core.rules.base import auto_ai_eligible
from backend.core.rules.tier1_interface import REASON_TRACK_UNKNOWN, REASON_TRACK_UNUSED
from backend.core.rules.tier2_services import REASON_DAI_PER_VIEW
from backend.i18n import translate_message
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, c2h, cmd, commands, has_cmd, h2c

HYBRID, AI_ONLY = ConversionMode.HYBRID, ConversionMode.AI_ONLY
HUAWEI_PROMPT = _system_prompt(C, H)


class FakeTranslator:
    """Records what would leave the machine; answers with fixed lines."""

    def __init__(self, items_answer: list[str] | None = None, config_answer: list[str] | None = None):
        self.items_answer = items_answer or []
        self.config_answer = config_answer or []
        self.sent_items: list = []

    def translate_items(self, items, source, target):
        self.sent_items.extend(items)
        return {item.id: list(self.items_answer) for item in items}

    def translate_config(self, text, source, target):
        return list(self.config_answer)


def _ai_only(answer: list[str]):
    return convert("hostname R1\n", C, H, mode=AI_ONLY, translator=FakeTranslator(config_answer=answer))


def _deploy(result) -> list[str]:
    lines = [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in result.lines]
    return [c.strip() for c in build_plan(lines, result.target_vendor).commands]


def _reasons(result) -> dict[int, str]:
    return {i.line_no: i.reason for i in result.unconverted_items}


def _after(cmds: list[str], header: str) -> list[str]:
    """Commands from `header` up to and including the closing top-level `quit`."""
    start = cmds.index(header)
    out = [cmds[start]]
    for text in cmds[start + 1:]:
        out.append(text)
        if text == "quit":
            break
    return out


# =========================================================================== 1. explicit quit


class TestRendererClosesViews:
    def test_interface_without_exit_is_closed(self):
        result = c2h("interface GigabitEthernet0/0/1\n description UPLINK\n"
                     "interface GigabitEthernet0/0/2\n shutdown\n")
        cmds = commands(result)
        assert _after(cmds, "interface GigabitEthernet0/0/1") == [
            "interface GigabitEthernet0/0/1", " description UPLINK", "quit"]
        assert _after(cmds, "interface GigabitEthernet0/0/2") == [
            "interface GigabitEthernet0/0/2", " shutdown", "quit"]

    def test_quit_is_a_rule_line_and_deployed(self):
        result = c2h("interface GigabitEthernet0/0/1\n description UPLINK\n")
        quits = [l for l in result.lines if not l.is_comment and l.text == "quit"]
        assert quits and all(l.provenance is Provenance.RULE for l in quits)
        assert _deploy(result) == ["interface GigabitEthernet0/0/1", "description UPLINK", "quit"]

    def test_source_exit_is_not_doubled(self):
        result = c2h("interface GigabitEthernet0/0/1\n description UPLINK\n exit\n")
        assert commands(result).count("quit") == 1

    def test_port_group_is_closed(self):
        result = c2h("interface range GigabitEthernet0/0/1 - 4\n switchport mode access\n")
        cmds = commands(result)
        header = next(c for c in cmds if c.startswith("port-group"))
        assert _after(cmds, header)[-1] == "quit"

    def test_user_interfaces_are_closed(self):
        result = c2h("line con 0\n login local\nline vty 0 4\n login local\n transport input ssh\n")
        cmds = commands(result)
        assert _after(cmds, "user-interface con 0") == ["user-interface con 0", " authentication-mode aaa", "quit"]
        assert _after(cmds, "user-interface vty 0 4")[-1] == "quit"

    def test_bgp_closes_ipv4_family_then_bgp(self):
        result = c2h("router bgp 65001\n neighbor 10.0.0.2 remote-as 65002\nip route 0.0.0.0 0.0.0.0 10.0.0.2\n")
        cmds = commands(result)
        assert _after(cmds, "bgp 65001") == [
            "bgp 65001", " peer 10.0.0.2 as-number 65002", " ipv4-family unicast", "  peer 10.0.0.2 enable",
            " quit", "quit"]
        assert cmds.index("quit", cmds.index("bgp 65001")) < next(
            i for i, c in enumerate(cmds) if c.startswith("ip route-static"))

    def test_bgp_source_exit_not_doubled(self):
        result = c2h("router bgp 65001\n neighbor 10.0.0.2 remote-as 65002\n exit\n")
        cmds = commands(result)
        assert _after(cmds, "bgp 65001")[-2:] == [" quit", "quit"]
        assert cmds.count("quit") == 1 and cmds.count(" quit") == 1


class TestCloseViewsAssembly:
    @pytest.mark.parametrize(
        "header,child",
        [
            ("radius-server template RAD1", " radius-server authentication 10.1.1.10 1812"),
            ("hwtacacs-server template TAC1", " hwtacacs-server authentication 10.1.1.20"),
            ("stp region-configuration", " region-name CORE"),
            ("port-group group-member GigabitEthernet0/0/1 to GigabitEthernet0/0/4", " port link-type access"),
            ("user-interface vty 0 4", " authentication-mode aaa"),
            ("interface Vlanif10", " ip address 10.0.10.1 255.255.255.0"),
        ],
    )
    def test_ai_only_blocks_are_closed(self, header, child):
        result = _ai_only([header, child, "sysname CORE1"])
        cmds = commands(result)
        assert cmds[cmds.index(header):cmds.index(header) + 3] == [header, child, "quit"]
        quit = next(l for l in result.lines if not l.is_comment and l.text == "quit")
        assert quit.provenance is Provenance.AI  # never deployed with an unreviewed block

    def test_ai_bgp_family_closed_before_bgp(self):
        result = _ai_only(["bgp 65001", " peer 10.0.0.2 as-number 65002", " ipv4-family unicast",
                           "  peer 10.0.0.2 enable", "ip route-static 0.0.0.0 0.0.0.0 10.0.0.2"])
        assert _after(commands(result), "bgp 65001")[-3:] == ["  peer 10.0.0.2 enable", " quit", "quit"]

    def test_ai_bgp_family_closed_but_bgp_open(self):
        result = _ai_only(["bgp 65001", " ipv4-family unicast", "  peer 10.0.0.2 enable", " quit", "sysname X"])
        assert _after(commands(result), "bgp 65001")[-2:] == [" quit", "quit"]

    def test_already_closed_blocks_untouched(self):
        lines = [RenderedLine(text=t, provenance=Provenance.AI) for t in (
            "bgp 65001", " ipv4-family unicast", "  peer 10.0.0.2 enable", " quit", "quit",
            "interface Vlanif10", " ip address 10.0.10.1 255.255.255.0", "quit")]
        assert [l.text for l in close_views(lines)] == [l.text for l in lines]

    def test_quit_before_return_and_separator(self):
        lines = [RenderedLine(text=t, provenance=Provenance.AI, is_comment=t.startswith("#")) for t in (
            "stp region-configuration", " region-name CORE", " active region-configuration", "#", "return")]
        assert [l.text for l in close_views(lines)] == [
            "stp region-configuration", " region-name CORE", " active region-configuration", "quit", "#", "return"]

    def test_vlan_and_ospf_not_affected(self):
        lines = [RenderedLine(text=t, provenance=Provenance.RULE) for t in ("vlan 10", "sysname X")]
        assert [l.text for l in close_views(lines)] == ["vlan 10", "sysname X"]

    def test_prompt_requires_quit(self):
        assert "close EVERY sub-view block with 'quit'" in HUAWEI_PROMPT
        assert "'stp region-configuration'" in HUAWEI_PROMPT
        assert "close 'ipv4-family unicast' with ' quit' first" in HUAWEI_PROMPT


# =========================================================================== 2. VRRP object tracking

CISCO_VRRP = """track 1 interface GigabitEthernet0/0/1 line-protocol
interface Vlan10
 ip address 10.0.10.2 255.255.255.0
 vrrp 10 ip 10.0.10.1
 vrrp 10 priority 110
 vrrp 10 preempt
 vrrp 10 track 1 decrement 20
"""


class TestCiscoVrrpTracking:
    def test_vrrp_track_object_resolved(self):
        result = c2h(CISCO_VRRP)
        assert _after(commands(result), "interface Vlanif10") == [
            "interface Vlanif10",
            " ip address 10.0.10.2 255.255.255.0",
            " vrrp vrid 10 virtual-ip 10.0.10.1",
            " vrrp vrid 10 priority 110",
            " vrrp vrid 10 track interface GigabitEthernet0/0/1 reduced 20",
            "quit",
        ]
        assert cmd(result, "vrrp vrid 10 track interface GigabitEthernet0/0/1 reduced 20").provenance is Provenance.RULE

    def test_global_track_consumed_never_leaks(self):
        result = c2h(CISCO_VRRP)
        assert not result.unconverted_items
        assert not any("track 1" in l.text or "bfd" in l.text for l in result.lines if not l.is_comment
                       and not l.text.strip().startswith("vrrp"))
        llm = FakeTranslator()
        hybrid = convert(CISCO_VRRP, C, H, mode=HYBRID, translator=llm)
        assert llm.sent_items == [] and hybrid.ai_sent_line_numbers == []

    def test_cisco_vrrp_has_no_hsrp_warning(self):
        result = c2h(CISCO_VRRP)
        assert not any(l.warning and WARN_HSRP_TO_VRRP in l.warning for l in result.lines)

    def test_vrrp_preempt_not_needed(self):
        result = c2h(CISCO_VRRP)
        line = next(l for l in result.lines if "vrrp 10 preempt" in l.text)
        assert line.provenance is Provenance.NOT_NEEDED

    def test_track_defined_after_use(self):
        src = "interface Vlan10\n vrrp 10 ip 10.0.10.1\n vrrp 10 track 7 decrement 30\n" \
              "track 7 interface GigabitEthernet0/0/2 line-protocol\n"
        assert has_cmd(c2h(src), "vrrp vrid 10 track interface GigabitEthernet0/0/2 reduced 30")

    def test_unknown_track_object(self):
        result = c2h("interface Vlan10\n vrrp 10 ip 10.0.10.1\n vrrp 10 track 9 decrement 20\n")
        assert _reasons(result) == {3: REASON_TRACK_UNKNOWN}
        assert not auto_ai_eligible(REASON_TRACK_UNKNOWN)

    def test_unused_track_object(self):
        result = c2h("track 3 interface GigabitEthernet0/0/1 line-protocol\n")
        assert _reasons(result) == {1: REASON_TRACK_UNUSED}

    def test_round_trip_keeps_vrrp(self):
        huawei = "\n".join(l.text for l in c2h(CISCO_VRRP).lines if not l.is_comment)
        back = commands(h2c(huawei))
        assert " vrrp 10 ip 10.0.10.1" in back and " vrrp 10 track 1 decrement 20" in back
        assert not any("standby" in c for c in back)

    def test_prompt_has_vrrp_tracking(self):
        assert "'vrrp <vrid> track <obj> decrement <dec>'" in HUAWEI_PROMPT
        assert "track interface <huawei_if> reduced <dec>" in HUAWEI_PROMPT


# =========================================================================== 3. BGP neighbor logging


class TestBgpLogNeighborChanges:
    SRC = "router bgp 65001\n bgp log-neighbor-changes\n neighbor 10.0.0.2 remote-as 65002\n"

    def test_cisco_to_huawei_bgp_view(self):
        cmds = commands(c2h(self.SRC))
        block = _after(cmds, "bgp 65001")
        assert block.index(" log-peer-change") < block.index(" ipv4-family unicast")
        assert "  log-peer-change" not in block  # never inside ipv4-family
        assert not any("trap-modify-enable" in c or "log-neighbor-changes" in c for c in cmds)

    def test_rule_label(self):
        result = c2h(self.SRC)
        assert cmd(result, "log-peer-change").provenance is Provenance.RULE
        assert not result.unconverted_items

    def test_huawei_to_cisco(self):
        result = h2c("bgp 65001\n log-peer-change\n peer 10.0.0.2 as-number 65002\n")
        assert " bgp log-neighbor-changes" in commands(result)
        assert not result.unconverted_items

    def test_inside_address_family(self):
        src = "router bgp 65001\n address-family ipv4\n  bgp log-neighbor-changes\n exit-address-family\n"
        block = _after(commands(c2h(src)), "bgp 65001")
        assert " log-peer-change" in block and "  log-peer-change" not in block

    def test_prompt_rule(self):
        assert "'bgp log-neighbor-changes' -> ' log-peer-change'" in HUAWEI_PROMPT
        assert "NEVER 'trap-modify-enable'" in HUAWEI_PROMPT
        assert "NOT inside 'ipv4-family unicast'" in HUAWEI_PROMPT


# =========================================================================== 4. Dynamic ARP Inspection


class TestDynamicArpInspection:
    SRC = "hostname SW1\nip arp inspection vlan 10,20\n"

    def test_unconverted_intentional(self):
        result = c2h(self.SRC)
        assert _reasons(result) == {2: REASON_DAI_PER_VIEW}
        line = next(l for l in result.lines if "ip arp inspection" in l.text)
        assert line.is_comment and line.provenance is Provenance.UNCONVERTED
        assert "arp anti-attack check user-bind enable" in REASON_DAI_PER_VIEW
        assert not any("arp" in c for c in commands(result))

    def test_never_sent_to_ai_in_hybrid(self):
        assert not auto_ai_eligible(REASON_DAI_PER_VIEW)
        llm = FakeTranslator(items_answer=["arp anti-attack check user-bind enable"])
        result = convert(self.SRC, C, H, mode=HYBRID, translator=llm)
        assert llm.sent_items == []
        assert 2 not in result.ai_sent_line_numbers
        assert _reasons(result) == {2: REASON_DAI_PER_VIEW}

    def test_english_warning(self):
        english = translate_message(REASON_DAI_PER_VIEW, "en")
        assert not re.search("[฀-๿]", english)
        assert "per interface or per VLAN view" in english and "system-view" in english
        assert translate_message(REASON_DAI_PER_VIEW, "th") == REASON_DAI_PER_VIEW

    def test_prompt_rule(self):
        assert "'ip arp inspection vlan <vlans>' has NO system-view equivalent" in HUAWEI_PROMPT


# =========================================================================== 5. SNMPv3 group ACL


class TestSnmpGroupAcl:
    def test_prompt_range_basic_only(self):
        # Superseded: snmp-agent group accepts Basic ACL 2000-2999 only (Advanced 3000-3999 is invalid).
        assert "in the range 2000-2999 ONLY" in HUAWEI_PROMPT
        assert "Basic ACL 2000-2999 mapped from a Cisco standard ACL" in HUAWEI_PROMPT
        assert "(3000-3999, the mapped number" not in HUAWEI_PROMPT

    def test_missing_acl_warns(self):
        result = _ai_only(["snmp-agent group v3 NMS privacy read-view ALL acl 2000"])
        line = next(l for l in result.lines if not l.is_comment and l.text.startswith("snmp-agent group"))
        assert WARN_SNMP_ACL_MISSING in line.warning
        assert WARN_SNMP_ACL_MISSING in result.warnings
        advisory = next(l for l in result.lines if l.is_comment and "Basic ACL 2000" in l.text)
        assert advisory.provenance is Provenance.SYSTEM

    def test_defined_acl_no_warning(self):
        result = _ai_only(["acl number 2000", " rule 5 permit source 10.10.99.0 0.0.0.255", "quit",
                           "snmp-agent group v3 NMS privacy read-view ALL acl 2000"])
        assert WARN_SNMP_ACL_MISSING not in result.warnings
        assert not any(l.warning and WARN_SNMP_ACL_MISSING in l.warning for l in result.lines)

    def test_blocked_source_acl_warns_in_hybrid(self):
        # ACL 10 has an unconvertible entry -> rejected as a whole (REASON_ACL_PARTIAL), so its
        # Huawei Basic ACL 2000 is never emitted; the SNMP group AI line must be flagged.
        src = ("access-list 10 permit 10.10.99.0 0.0.0.255\naccess-list 10 permit any log\n"
               "snmp-server location DC1\n")
        llm = FakeTranslator()
        base = convert(src, C, H, mode=HYBRID, translator=llm)
        assert not any(l.text.startswith("acl number") for l in base.lines if not l.is_comment)
        lines = base.lines[:-1] + [RenderedLine(text="snmp-agent group v3 NMS privacy acl 2000",
                                                provenance=Provenance.AI, source_line=3)] + base.lines[-1:]
        flagged = guard_snmp_acl_refs(lines)
        hit = next(l for l in flagged if l.text.startswith("snmp-agent group"))
        assert hit.warning == WARN_SNMP_ACL_MISSING
        assert any(l.is_comment and "Basic ACL 2000" in l.text for l in flagged)

    def test_other_snmp_lines_untouched(self):
        lines = [RenderedLine(text="snmp-agent sys-info location DC1", provenance=Provenance.RULE)]
        assert guard_snmp_acl_refs(lines) == lines

    def test_english_warning(self):
        english = translate_message(WARN_SNMP_ACL_MISSING, "en")
        assert not re.search("[฀-๿]", english) and "2000–2999" in english
