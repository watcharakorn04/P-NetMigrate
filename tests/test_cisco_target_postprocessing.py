"""Final Cisco-target post-processing and prompt fixes (after commit 34f41ad), found in High-tier
`ai_only` / `hybrid` testing.

1. The `exit` closing `spanning-tree mst configuration` moves with the hoisted MSTP block; stray
   column-0 `exit` lines in global configuration mode are stripped.
2. `interface Vlanif<id>` -> `interface Vlan<id>`.
3. `track <id> interface ...` nested in an `interface` block moves to global config before that block.
4. `class-map match-or <name>` -> `class-map match-any <name>`.
5. Interface-level `ospf network <type>` -> `ip ospf network <type>`.
6. `ip snmp mib-view <args>` -> `snmp-server view <args>`; the empty `policy-map` check sees every
   `class` line of the block (indentation, comments, `exit`).
"""

from __future__ import annotations

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, RenderedLine
from backend.core.renderers.cisco_iosxe import (
    guard_empty_policy_map,
    hoist_nested_track,
    normalize_huawei_leaks,
    order_global_stp,
    strip_stray_global_exit,
)
from backend.core.renderers.common import WARN_CISCO_EMPTY_POLICY_MAP
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, cmd, commands, has_cmd, h2c

AI_ONLY = ConversionMode.AI_ONLY
CISCO_PROMPT = _system_prompt(H, C)


class FakeTranslator:
    def __init__(self, answer: list[str]):
        self.answer = answer

    def translate_items(self, items, source, target):
        return {item.id: list(self.answer) for item in items}

    def translate_config(self, text, source, target):
        return list(self.answer)


def _ai_only(answer: list[str], source: str = "sysname SW1\n"):
    return convert(source, H, C, mode=AI_ONLY, translator=FakeTranslator(answer))


def _rl(text: str, prov: Provenance = Provenance.AI, comment: bool = False) -> RenderedLine:
    return RenderedLine(text=text, provenance=prov, is_comment=comment)


def _texts(lines: list[RenderedLine]) -> list[str]:
    return [l.text for l in lines]


# ----------------------------------------------------------------------------- 1. MSTP exit / stray exit

class TestMstpExitHoisting:
    def test_column0_exit_moves_with_mst_configuration(self):
        lines = [_rl("interface Gi0/1"), _rl(" shutdown"), _rl("exit"),
                 _rl("spanning-tree mode mst"), _rl("spanning-tree mst configuration"), _rl(" name R1"),
                 _rl(" revision 1"), _rl("exit"), _rl("interface Gi0/2"), _rl(" shutdown"), _rl("exit")]
        out = _texts(order_global_stp(lines))
        assert out[:5] == ["spanning-tree mode mst", "spanning-tree mst configuration", " name R1",
                           " revision 1", "exit"]
        assert out[5:] == ["interface Gi0/1", " shutdown", "exit", "interface Gi0/2", " shutdown", "exit"]

    def test_ai_only_mst_exit_not_orphaned(self):
        r = _ai_only(["hostname SW1", "interface GigabitEthernet0/0/1", " spanning-tree portfast", "exit",
                      "spanning-tree mode mst", "spanning-tree mst configuration", " name REGION1",
                      " instance 1 vlan 10,20", "exit", "end"])
        out = commands(r)
        mst = out.index("spanning-tree mst configuration")
        assert out[mst + 1:mst + 4] == [" name REGION1", " instance 1 vlan 10,20", "exit"]
        assert out[mst + 4] == "interface GigabitEthernet0/0/1"
        assert out.count("exit") == 2
        assert out[-1] == "end"

    def test_prompt(self):
        assert "Keep the 'exit' that closes 'spanning-tree mst configuration'" in CISCO_PROMPT
        assert "NEVER write a bare 'exit' in global configuration mode" in CISCO_PROMPT


class TestStrayGlobalExit:
    def test_exit_after_global_command_stripped(self):
        lines = [_rl("hostname SW1"), _rl("exit"), _rl("ip domain name lab.local"), _rl("end")]
        assert _texts(strip_stray_global_exit(lines)) == ["hostname SW1", "ip domain name lab.local", "end"]

    def test_double_exit_after_interface_stripped(self):
        lines = [_rl("interface Gi0/1"), _rl(" shutdown"), _rl("exit"), _rl("exit"), _rl("end")]
        assert _texts(strip_stray_global_exit(lines)) == ["interface Gi0/1", " shutdown", "exit", "end"]

    def test_submode_exits_kept(self):
        lines = [_rl(t) for t in (
            "vlan 20", " name V20", "exit",
            "line vty 0 4", " login local", "exit",
            "router ospf 1", " network 10.0.0.0 0.0.0.255 area 0", "exit",
            "ip access-list extended WEB", " permit tcp any any eq 80", "exit",
            "class-map match-any VOICE", " match dscp ef", "exit",
            "policy-map QOS", "class VOICE", "set dscp ef", "exit", "exit",
            "track 1 interface GigabitEthernet0/0/1 line-protocol", "exit",
            "spanning-tree mst configuration", " name R1", "exit",
            "router bgp 65001", " address-family ipv4", " exit-address-family", "exit",
        )]
        assert strip_stray_global_exit(lines) == lines

    def test_indented_exit_and_comments_untouched(self):
        lines = [_rl("! note", comment=True), _rl("interface Gi0/1"), _rl(" exit"), _rl("! x", comment=True)]
        assert strip_stray_global_exit(lines) == lines

    def test_banner_body_skipped(self):
        lines = [_rl("banner motd ^"), _rl("exit"), _rl("^"), _rl("hostname R1")]
        assert strip_stray_global_exit(lines) == lines

    def test_ai_only_end_to_end_and_deploy(self):
        r = _ai_only(["hostname SW1", "exit", "ip dhcp snooping", "exit",
                      "interface GigabitEthernet0/0/1", " shutdown", "exit", "end"])
        out = commands(r)
        assert out == ["hostname SW1", "ip dhcp snooping", "interface GigabitEthernet0/0/1",
                       " shutdown", "exit", "end"]

    def test_rule_output_exits_kept(self):
        r = h2c("vlan 20\n description V20\nquit\ninterface GigabitEthernet0/0/1\n description up\nquit\n")
        assert commands(r).count("exit") == 2


# ----------------------------------------------------------------------------- 2. Vlanif -> Vlan

class TestVlanifNormalized:
    def test_unit(self):
        out = normalize_huawei_leaks([_rl("interface Vlanif10"), _rl("interface vlanif 20", Provenance.RULE)])
        assert _texts(out) == ["interface Vlan10", "interface Vlan20"]
        assert out[0].provenance is Provenance.AI and out[1].provenance is Provenance.RULE

    def test_ai_only(self):
        r = _ai_only(["interface Vlanif10", " ip address 10.0.10.1 255.255.255.0", "exit"])
        assert cmd(r, "interface Vlan10").provenance is Provenance.AI
        assert not any("Vlanif" in t for t in commands(r))

    def test_prompt(self):
        assert "NEVER output 'Vlanif' on Cisco" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 3. nested track

class TestNestedTrackHoisted:
    def test_unit(self):
        lines = [_rl("hostname R1"), _rl("interface Vlan10"), _rl(" ip address 10.0.10.2 255.255.255.0"),
                 _rl(" track 1 interface GigabitEthernet0/0/1 line-protocol"),
                 _rl(" vrrp 10 track 1 decrement 30"), _rl("exit")]
        out = hoist_nested_track(lines)
        assert _texts(out) == ["hostname R1", "track 1 interface GigabitEthernet0/0/1 line-protocol",
                               "interface Vlan10", " ip address 10.0.10.2 255.255.255.0",
                               " vrrp 10 track 1 decrement 30", "exit"]
        assert out[1].provenance is Provenance.AI

    def test_global_track_untouched(self):
        lines = [_rl("track 1 interface Gi0/1 line-protocol"), _rl("interface Vlan10"), _rl(" vrrp 1 track 1")]
        assert hoist_nested_track(lines) == lines

    def test_ai_only_vlanif_with_nested_track(self):
        r = _ai_only(["interface Vlanif10", " track 2 interface GigabitEthernet0/0/2 line-protocol",
                      " vrrp 10 ip 10.0.10.254", "exit"])
        out = commands(r)
        assert out.index("track 2 interface GigabitEthernet0/0/2 line-protocol") < out.index("interface Vlan10")
        assert out.count("exit") == 1

    def test_prompt(self):
        assert "'track <obj_id> interface <cisco_if> line-protocol' is a GLOBAL command" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 4. class-map match-or

class TestClassMapMatchOr:
    def test_unit(self):
        out = normalize_huawei_leaks([_rl("class-map match-or VOICE"), _rl("class-map match-all DATA")])
        assert _texts(out) == ["class-map match-any VOICE", "class-map match-all DATA"]

    def test_ai_only(self):
        r = _ai_only(["class-map match-or VOICE", " match dscp ef", "exit"])
        assert cmd(r, "class-map match-any VOICE").provenance is Provenance.AI
        assert not has_cmd(r, "class-map match-or VOICE")

    def test_prompt(self):
        assert "NEVER output 'class-map match-or'" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 5. ospf network

class TestOspfNetworkInterface:
    def test_unit(self):
        out = normalize_huawei_leaks([_rl("interface Gi0/1"), _rl(" ospf network p2p"),
                                      _rl("interface Gi0/2"), _rl(" ospf network broadcast"),
                                      _rl("interface Gi0/3"), _rl(" ospf network-type p2mp")])
        assert _texts(out)[1::2] == [" ip ospf network point-to-point", " ip ospf network broadcast",
                                     " ip ospf network point-to-multipoint"]

    def test_outside_interface_untouched(self):
        lines = [_rl("router ospf 1"), _rl(" ospf network p2p")]
        assert normalize_huawei_leaks(lines) == lines

    def test_ai_only(self):
        r = _ai_only(["interface GigabitEthernet0/0/1", " ospf network point-to-point", "exit"])
        assert cmd(r, "ip ospf network point-to-point").provenance is Provenance.AI

    def test_prompt(self):
        assert "NEVER output a bare 'ospf network ...' line" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 6. snmp view / policy-map

class TestSnmpMibView:
    def test_unit_cisco_order(self):
        out = normalize_huawei_leaks([_rl("ip snmp mib-view V1 iso included")])
        assert _texts(out) == ["snmp-server view V1 iso included"]

    def test_unit_huawei_order(self):
        out = normalize_huawei_leaks([_rl("ip snmp mib-view included V1 1.3.6.1")])
        assert _texts(out) == ["snmp-server view V1 1.3.6.1 included"]

    def test_ai_only(self):
        r = _ai_only(["ip snmp mib-view excluded V1 1.3.6.1.6"])
        assert cmd(r, "snmp-server view V1 1.3.6.1.6 excluded").provenance is Provenance.AI

    def test_prompt(self):
        assert "NEVER output 'ip snmp mib-view'" in CISCO_PROMPT


class TestEmptyPolicyMapCheck:
    APPLY = [_rl("interface Gi0/1"), _rl(" service-policy input QOS"), _rl("exit")]

    def _warned(self, body: list[RenderedLine]) -> bool:
        return any(l.warning == WARN_CISCO_EMPTY_POLICY_MAP for l in guard_empty_policy_map(body + self.APPLY))

    def test_unindented_class_no_false_positive(self):
        assert not self._warned([_rl("policy-map QOS"), _rl("class VOICE"), _rl("set dscp ef"), _rl("exit"), _rl("exit")])

    def test_comment_and_exit_before_class(self):
        assert not self._warned([_rl("policy-map QOS"), _rl("! behavior", comment=True), _rl("! raw text"),
                                 _rl(" exit"), _rl(" class VOICE"), _rl("  set dscp ef")])

    def test_indented_class(self):
        assert not self._warned([_rl("policy-map QOS"), _rl(" class VOICE"), _rl("  police 8000"), _rl(" exit")])

    def test_really_empty_still_warned(self):
        assert self._warned([_rl("policy-map QOS"), _rl("exit"), _rl("policy-map MARK"), _rl(" class VOICE")])

    def test_ai_only_no_false_warning(self):
        r = _ai_only(["class-map match-or VOICE", " match dscp ef", "exit",
                      "policy-map QOS", "class VOICE", "set dscp ef", "exit", "exit",
                      "interface GigabitEthernet0/0/1", " service-policy input QOS", "exit"])
        assert WARN_CISCO_EMPTY_POLICY_MAP not in r.warnings
        assert commands(r).count("exit") == 4


def test_ai_lines_never_deployed():
    r = _ai_only(["interface Vlanif10", " track 1 interface GigabitEthernet0/0/1 line-protocol", "exit"])
    lines = [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in r.lines]
    assert build_plan(lines, r.target_vendor).commands == []
