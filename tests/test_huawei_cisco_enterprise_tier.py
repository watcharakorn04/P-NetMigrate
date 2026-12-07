"""Enterprise-tier Huawei VRP -> Cisco IOS-XE refinements (after commit 5da498f).

1. VRRP/HSRP authentication keys are secrets (stripped before AI and output); an emitted SNMPv3
   group gets a SYSTEM advisory because its users (`snmp-agent usm-user` / `snmp-server user`) are
   always stripped.
2. VRRP preemption `preempt-mode [timer delay <s>]` / `preempt-mode disable` <-> `[no] vrrp <g> preempt
   [delay minimum <s>]`; interface tracking via a global track object (never `vrrp <g> track <if>`).
3. DAI per-VLAN -> one `ip arp inspection vlan <list>`, trust -> `ip arp inspection trust`; IPSG per
   interface -> `ip verify source`, per VLAN -> "ไม่ต้องใช้คำสั่งนี้"; `ip verify source` never inside
   a Cisco `vlan <id>` block.
4. QoS MQC: behavior actions merged under `class <c>` in the applied `policy-map` (prompt + guard).
5. PortFast `stp edged-port enable|disable` -> `[no] spanning-tree portfast`; global MSTP before interfaces.
"""

from __future__ import annotations

import pytest

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, RenderedLine
from backend.core.renderers.cisco_iosxe import guard_vlan_ip_verify_source, normalize_huawei_leaks, order_global_stp
from backend.core.renderers.common import (
    ADVISORY_SNMPV3_USER,
    WARN_CISCO_EMPTY_POLICY_MAP,
    WARN_CISCO_PORTFAST_SYNTAX,
    WARN_CISCO_VLAN_IP_VERIFY,
    WARN_DAI_TRUST_DERIVED,
    WARN_SNMPV3_USER_MANUAL,
)
from backend.core.secret_stripper import contains_secret, strip_secrets
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, block, c2h, cmd, comments_with, commands, has_cmd, h2c

AI_ONLY, HYBRID = ConversionMode.AI_ONLY, ConversionMode.HYBRID
CISCO_PROMPT = _system_prompt(H, C)


class FakeTranslator:
    def __init__(self, answer: list[str]):
        self.answer = answer
        self.calls: list[str] = []

    def translate_items(self, items, source, target):
        self.calls.extend(line for item in items for line in item.lines)
        return {item.id: list(self.answer) for item in items}

    def translate_config(self, text, source, target):
        self.calls.append(text)
        return list(self.answer)


def _ai_only(answer: list[str], source: str = "sysname SW1\n", src_vendor=H, dst_vendor=C):
    fake = FakeTranslator(answer)
    return convert(source, src_vendor, dst_vendor, mode=AI_ONLY, translator=fake), fake


def _deploy(result) -> list[str]:
    lines = [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in result.lines]
    return [c.strip() for c in build_plan(lines, result.target_vendor).commands]


def _rl(text: str, prov: Provenance = Provenance.AI, comment: bool = False) -> RenderedLine:
    return RenderedLine(text=text, provenance=prov, is_comment=comment)


# ----------------------------------------------------------------------------- 1. secrets / SNMPv3

VRRP_KEY = "VrrpKey123"
VRRP_AUTH_SRC = f"""interface Vlanif10
 ip address 10.0.10.2 255.255.255.0
 vrrp vrid 1 virtual-ip 10.0.10.1
 vrrp vrid 1 authentication-mode md5 {VRRP_KEY}
quit
"""


class TestVrrpAuthenticationSecret:
    @pytest.mark.parametrize("line", [
        f"vrrp vrid 1 authentication-mode md5 {VRRP_KEY}",
        f" vrrp vrid 10 authentication-mode simple plain {VRRP_KEY}",
        f"vrrp 1 authentication text {VRRP_KEY}",
        f"vrrp 1 authentication md5 key-string {VRRP_KEY}",
        f"standby 1 authentication md5 key-string {VRRP_KEY}",
        f"standby 1 authentication {VRRP_KEY}",
    ])
    def test_classified_as_secret(self, line):
        assert contains_secret(line)

    def test_vrrp_lines_without_auth_are_not_secret(self):
        assert not contains_secret("vrrp vrid 1 virtual-ip 10.0.10.1")
        assert not contains_secret("vrrp 1 preempt delay minimum 20")

    def test_key_never_in_output(self):
        r = h2c(VRRP_AUTH_SRC)
        assert VRRP_KEY not in r.annotated_text
        assert has_cmd(r, "vrrp 1 ip 10.0.10.1")
        assert any("VRRP" in l.text for l in r.lines if l.is_comment and l.provenance is Provenance.SYSTEM)

    @pytest.mark.parametrize("mode", [AI_ONLY, HYBRID])
    def test_key_never_reaches_ai(self, mode):
        fake = FakeTranslator(["!"])
        convert(VRRP_AUTH_SRC, H, C, mode=mode, translator=fake)
        assert all(VRRP_KEY not in call for call in fake.calls)

    def test_cisco_key_never_reaches_ai_or_huawei_output(self):
        src = f"interface Vlan10\n vrrp 1 ip 10.0.10.1\n vrrp 1 authentication text {VRRP_KEY}\n"
        fake = FakeTranslator(["#"])
        r = convert(src, C, H, mode=AI_ONLY, translator=fake)
        assert all(VRRP_KEY not in call for call in fake.calls)
        assert VRRP_KEY not in r.annotated_text

    def test_ai_answer_with_vrrp_key_is_dropped(self):
        r, _ = _ai_only(["interface Vlan10", f" vrrp 1 authentication text {VRRP_KEY}", "exit"])
        assert VRRP_KEY not in r.annotated_text


class TestSnmpV3OrphanGroup:
    SRC = ("snmp-agent group v3 NMS privacy\n"
           "snmp-agent usm-user v3 admin NMS authentication-mode sha Auth1234 privacy-mode aes128 Priv1234\n")

    def test_usm_user_stripped_before_ai(self):
        fake = FakeTranslator(["snmp-server group NMS v3 priv"])
        convert(self.SRC, H, C, mode=AI_ONLY, translator=fake)
        sent = "\n".join(fake.calls)
        assert "usm-user" not in sent and "Auth1234" not in sent and "Priv1234" not in sent
        assert "snmp-agent group v3 NMS privacy" in sent

    def test_cisco_group_gets_advisory_and_warning(self):
        r, _ = _ai_only(["snmp-server group NMS v3 priv"], self.SRC)
        idx = next(i for i, l in enumerate(r.lines) if l.text.strip() == "snmp-server group NMS v3 priv")
        advisory = r.lines[idx - 1]
        assert advisory.is_comment and advisory.provenance is Provenance.SYSTEM
        assert ADVISORY_SNMPV3_USER in advisory.text and advisory.text.startswith("!")
        assert WARN_SNMPV3_USER_MANUAL in r.warnings
        assert len(comments_with(r, ADVISORY_SNMPV3_USER)) == 1
        assert "Auth1234" not in r.annotated_text

    def test_huawei_group_gets_advisory(self):
        src = "snmp-server group NMS v3 priv\nsnmp-server user admin NMS v3 auth sha Auth1234\n"
        r, fake = _ai_only(["snmp-agent group v3 NMS privacy"], src, C, H)
        assert all("Auth1234" not in c for c in fake.calls)
        adv = comments_with(r, ADVISORY_SNMPV3_USER)
        assert len(adv) == 1 and adv[0].text.startswith("#") and adv[0].provenance is Provenance.SYSTEM
        assert WARN_SNMPV3_USER_MANUAL in r.warnings

    def test_no_group_no_advisory(self):
        r = h2c("sysname SW1\n")
        assert not comments_with(r, ADVISORY_SNMPV3_USER)
        assert WARN_SNMPV3_USER_MANUAL not in r.warnings

    def test_advisory_holds_no_secret_and_is_not_deployed(self):
        assert not contains_secret(f"! {ADVISORY_SNMPV3_USER}")
        r, _ = _ai_only(["snmp-server group NMS v3 priv"], self.SRC)
        assert all(ADVISORY_SNMPV3_USER not in c for c in _deploy(r))


# ----------------------------------------------------------------------------- 2. VRRP preempt / track

def _vrrp_src(*extra: str) -> str:
    body = "".join(f" {e}\n" for e in extra)
    return ("interface Vlanif10\n ip address 10.0.10.2 255.255.255.0\n vrrp vrid 1 virtual-ip 10.0.10.1\n"
            f"{body}quit\n")


class TestVrrpPreempt:
    def test_timer_delay(self):
        r = h2c(_vrrp_src("vrrp vrid 1 preempt-mode timer delay 20"))
        assert cmd(r, "vrrp 1 preempt delay minimum 20").provenance is Provenance.RULE
        assert not any("timers preempt" in t for t in commands(r))

    def test_bare_preempt_mode(self):
        r = h2c(_vrrp_src("vrrp vrid 1 preempt-mode"))
        assert cmd(r, "vrrp 1 preempt").provenance is Provenance.RULE

    def test_disable(self):
        r = h2c(_vrrp_src("vrrp vrid 1 preempt-mode disable"))
        assert cmd(r, "no vrrp 1 preempt").provenance is Provenance.RULE

    def test_preempt_inside_interface_after_virtual_ip(self):
        r = h2c(_vrrp_src("vrrp vrid 1 preempt-mode timer delay 20"))
        lines = block(r, "interface Vlan10")
        assert lines.index(" vrrp 1 ip 10.0.10.1") < lines.index(" vrrp 1 preempt delay minimum 20")

    def test_delay_out_of_range_unconverted(self):
        r = h2c(_vrrp_src("vrrp vrid 1 preempt-mode timer delay 5000"))
        assert not any("preempt" in t for t in commands(r))
        assert any(l.provenance is Provenance.UNCONVERTED and "preempt-mode" in l.text for l in r.lines)

    def test_cisco_to_huawei(self):
        r = c2h("interface Vlan10\n ip address 10.0.10.2 255.255.255.0\n vrrp 1 ip 10.0.10.1\n"
                " vrrp 1 preempt delay minimum 20\n")
        assert cmd(r, "vrrp vrid 1 preempt-mode timer delay 20").provenance is Provenance.RULE
        r = c2h("interface Vlan10\n vrrp 1 ip 10.0.10.1\n no vrrp 1 preempt\n")
        assert cmd(r, "vrrp vrid 1 preempt-mode disable").provenance is Provenance.RULE

    def test_cisco_bare_preempt_still_not_needed(self):
        r = c2h("interface Vlan10\n vrrp 1 ip 10.0.10.1\n vrrp 1 preempt\n")
        assert any(l.provenance is Provenance.NOT_NEEDED and "vrrp 1 preempt" in l.text for l in r.lines)

    def test_prompt_forbids_timers_preempt(self):
        assert "NEVER output 'vrrp <g> timers preempt ...'" in CISCO_PROMPT
        assert "'vrrp <g> preempt delay minimum <sec>'" in CISCO_PROMPT


class TestVrrpTrack:
    def test_track_object_and_decrement(self):
        r = h2c(_vrrp_src("vrrp vrid 1 track interface GigabitEthernet0/0/24 reduced 30"))
        track = cmd(r, "track 1 interface GigabitEthernet0/0/24 line-protocol")
        assert track.provenance is Provenance.SYSTEM
        assert cmd(r, "vrrp 1 track 1 decrement 30").provenance is Provenance.RULE
        assert not any(t.strip().startswith("vrrp 1 track GigabitEthernet") for t in commands(r))
        out = commands(r)
        assert out.index("track 1 interface GigabitEthernet0/0/24 line-protocol") < out.index("interface Vlan10")

    def test_prompt_requires_track_object(self):
        assert "NEVER output 'vrrp <g> track <interface>' directly" in CISCO_PROMPT
        assert "'track <obj_id> interface <cisco_if> line-protocol'" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 3. DAI / IPSG

DAI_SRC = """vlan batch 10 20 30
vlan 10
 arp anti-attack check user-bind enable
quit
vlan 20
 arp anti-attack check user-bind enable
 ip source check user-bind enable
quit
vlan 30
 arp anti-attack check user-bind enable
quit
interface GigabitEthernet0/0/1
 port link-type access
 port default vlan 10
 ip source check user-bind enable
quit
interface GigabitEthernet0/0/23
 port link-type trunk
 port trunk allow-pass vlan 10 20 30
 arp anti-attack check user-bind trust
quit
interface GigabitEthernet0/0/24
 port link-type trunk
 port trunk allow-pass vlan 10 20 30
 dhcp snooping trusted
quit
"""


class TestDynamicArpInspection:
    def test_per_vlan_aggregated_to_one_global_line(self):
        r = h2c(DAI_SRC)
        assert cmd(r, "ip arp inspection vlan 10,20,30").provenance is Provenance.RULE
        assert not any("arp anti-attack" in l.text for l in r.lines)
        for vlan in ("vlan 10", "vlan 20", "vlan 30"):
            assert not any("arp" in t for t in block(r, vlan))

    def test_global_line_before_interfaces(self):
        out = commands(h2c(DAI_SRC))
        assert out.index("ip arp inspection vlan 10,20,30") < out.index("interface GigabitEthernet0/0/1")

    def test_explicit_trust(self):
        r = h2c(DAI_SRC)
        lines = block(r, "interface GigabitEthernet0/0/23")
        assert " ip arp inspection trust" in lines

    def test_dhcp_snooping_trusted_uplink_gets_dai_trust(self):
        r = h2c(DAI_SRC)
        lines = block(r, "interface GigabitEthernet0/0/24")
        assert " ip dhcp snooping trust" in lines and " ip arp inspection trust" in lines
        trust = [l for l in r.lines if l.text == " ip arp inspection trust" and l.warning == WARN_DAI_TRUST_DERIVED]
        assert len(trust) == 1 and trust[0].provenance is Provenance.RULE

    def test_no_dai_no_derived_trust(self):
        r = h2c("interface GigabitEthernet0/0/24\n port link-type trunk\n dhcp snooping trusted\nquit\n")
        assert has_cmd(r, "ip dhcp snooping trust")
        assert not has_cmd(r, "ip arp inspection trust")

    def test_dai_lines_deployable(self):
        deployed = _deploy(h2c(DAI_SRC))
        assert "ip arp inspection vlan 10,20,30" in deployed and "ip verify source" in deployed

    def test_prompt_rules(self):
        assert "ONE global 'ip arp inspection vlan <comma_separated_vlans>'" in CISCO_PROMPT
        assert "' ip arp inspection trust'" in CISCO_PROMPT


class TestIpSourceGuard:
    def test_interface_ipsg(self):
        r = h2c(DAI_SRC)
        assert " ip verify source" in block(r, "interface GigabitEthernet0/0/1")
        assert cmd(r, "ip verify source").provenance is Provenance.RULE

    def test_vlan_ipsg_intentional_unconverted(self):
        """Not a target default (the VLAN loses IPSG): intentional "แปลงไม่ได้", never NOT_NEEDED."""
        r = h2c(DAI_SRC)
        assert not any("verify" in t for t in block(r, "vlan 20"))
        assert not any(l.provenance is Provenance.NOT_NEEDED and "ip source check" in l.text for l in r.lines)
        notes = [l for l in r.lines if l.provenance is Provenance.UNCONVERTED and "ip source check" in l.text]
        assert len(notes) == 1 and notes[0].is_comment
        assert "ip verify source" in notes[0].text and "access ports" in notes[0].text  # TH + EN advice

    def test_vlan_ipsg_never_sent_to_ai_in_hybrid(self):
        src = "vlan 20\n ip source check user-bind enable\n lldp-something\nquit\n"
        fake = FakeTranslator(["!"])
        convert(src, H, C, mode=HYBRID, translator=fake)
        assert not any("ip source check" in c for c in fake.calls)

    def test_cisco_to_huawei(self):
        r = c2h("interface GigabitEthernet0/1\n switchport mode access\n ip verify source\n")
        assert cmd(r, "ip source check user-bind enable").provenance is Provenance.RULE

    def test_guard_comments_ai_ip_verify_inside_vlan(self):
        r, _ = _ai_only(["vlan 20", " ip verify source", "exit",
                         "interface GigabitEthernet0/0/1", " ip verify source", "exit"])
        assert has_cmd(r, "ip verify source")  # interface one kept
        flagged = [l for l in r.lines if l.is_comment and "ip verify source" in l.text
                   and l.warning == WARN_CISCO_VLAN_IP_VERIFY]
        assert len(flagged) == 1 and flagged[0].provenance is Provenance.AI
        assert WARN_CISCO_VLAN_IP_VERIFY in r.warnings
        assert " ip verify source" not in block(r, "vlan 20")

    def test_guard_unit_unindented_and_after_exit(self):
        lines = [_rl("vlan 20"), _rl("ip verify source"), _rl("vlan 30"), _rl(" exit"),
                 _rl("interface Gi0/1"), _rl(" ip verify source")]
        out = guard_vlan_ip_verify_source(lines)
        assert out[1].is_comment and out[1].warning == WARN_CISCO_VLAN_IP_VERIFY
        assert not out[5].is_comment

    def test_prompt_forbids_vlan_ip_verify(self):
        assert "NEVER output 'ip verify source' inside a Cisco 'vlan <id>' block" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 4. QoS MQC

QOS_SRC = ("traffic classifier VOICE\n if-match dscp ef\nquit\ntraffic behavior MARK\n remark dscp ef\nquit\n"
           "traffic policy QOS\n classifier VOICE behavior MARK\nquit\n"
           "interface GigabitEthernet0/0/1\n traffic-policy QOS inbound\nquit\n")


class TestQosMqc:
    def test_prompt_requires_merge(self):
        assert "ONE 'policy-map <p>' containing ' class <c>'" in CISCO_PROMPT
        assert "NEVER emit a separate 'policy-map <b>'" in CISCO_PROMPT

    def test_empty_applied_policy_map_flagged(self):
        r, _ = _ai_only(["class-map match-all VOICE", " match dscp ef", "policy-map MARK", " set dscp ef",
                         "policy-map QOS", "interface GigabitEthernet0/0/1", " service-policy input QOS"], QOS_SRC)
        header = cmd(r, "policy-map QOS")
        assert header.warning == WARN_CISCO_EMPTY_POLICY_MAP
        assert cmd(r, "policy-map MARK").warning is None  # not applied: left alone
        assert WARN_CISCO_EMPTY_POLICY_MAP in r.warnings

    def test_merged_policy_map_not_flagged(self):
        r, _ = _ai_only(["class-map match-all VOICE", " match dscp ef", "policy-map QOS", " class VOICE",
                         "  set dscp ef", "interface GigabitEthernet0/0/1", " service-policy input QOS"], QOS_SRC)
        assert cmd(r, "policy-map QOS").warning is None
        assert WARN_CISCO_EMPTY_POLICY_MAP not in r.warnings


# ----------------------------------------------------------------------------- 5. PortFast / MSTP

class TestPortFast:
    def test_edged_port_enable_and_disable(self):
        r = h2c("interface GigabitEthernet0/0/1\n stp edged-port enable\nquit\n"
                "interface GigabitEthernet0/0/24\n stp edged-port disable\nquit\n")
        assert " spanning-tree portfast" in block(r, "interface GigabitEthernet0/0/1")
        assert cmd(r, "no spanning-tree portfast").provenance is Provenance.RULE
        assert not any(t.strip().startswith("spanning-tree portfast ") for t in commands(r))

    def test_cisco_no_portfast_to_huawei(self):
        r = c2h("interface GigabitEthernet0/24\n no spanning-tree portfast\n")
        assert cmd(r, "stp edged-port disable").provenance is Provenance.RULE

    @pytest.mark.parametrize("leak, fixed", [(" spanning-tree portfast enable", " spanning-tree portfast"),
                                             (" spanning-tree portfast disable", " no spanning-tree portfast")])
    def test_normalize_leak_keeps_provenance(self, leak, fixed):
        out = normalize_huawei_leaks([_rl("interface Gi0/1"), _rl(leak)])
        assert out[1].text == fixed and out[1].provenance is Provenance.AI
        assert out[1].warning == WARN_CISCO_PORTFAST_SYNTAX

    def test_ai_only_leak_normalized(self):
        r, _ = _ai_only(["interface GigabitEthernet0/0/1", " spanning-tree portfast enable", "exit"])
        assert cmd(r, "spanning-tree portfast").provenance is Provenance.AI
        assert not has_cmd(r, "spanning-tree portfast enable")

    def test_prompt(self):
        assert "NEVER output 'spanning-tree portfast enable' or 'spanning-tree portfast disable'" in CISCO_PROMPT


class TestGlobalMstpOrdering:
    def test_ai_only_mst_moved_before_interfaces(self):
        r, _ = _ai_only(["hostname SW1", "interface GigabitEthernet0/0/1", " spanning-tree portfast", "exit",
                         "spanning-tree mode mst", "spanning-tree mst configuration", " name REGION1",
                         " revision 1", " instance 1 vlan 10,20", " exit",
                         "interface GigabitEthernet0/0/2", " shutdown", "exit"])
        out = commands(r)
        first_if = out.index("interface GigabitEthernet0/0/1")
        assert out.index("spanning-tree mode mst") < first_if
        mst = out.index("spanning-tree mst configuration")
        assert mst < first_if
        assert out[mst + 1:mst + 4] == [" name REGION1", " revision 1", " instance 1 vlan 10,20"]
        assert out.index("hostname SW1") < out.index("spanning-tree mode mst")

    def test_unit_already_ordered_untouched(self):
        lines = [_rl("spanning-tree mode mst"), _rl("interface Gi0/1"), _rl(" shutdown")]
        assert order_global_stp(lines) == lines

    def test_unit_interface_level_spanning_tree_not_moved(self):
        lines = [_rl("interface Gi0/1"), _rl(" spanning-tree portfast"), _rl("spanning-tree mst 1 priority 4096")]
        out = order_global_stp(lines)
        assert [l.text for l in out] == ["spanning-tree mst 1 priority 4096", "interface Gi0/1", " spanning-tree portfast"]

    def test_no_write_memory_auto_fill(self):
        r = h2c("sysname SW1\nstp mode rstp\n")
        assert not has_cmd(r, "write memory")

    def test_prompt(self):
        assert "'spanning-tree mst configuration' block are global commands" in CISCO_PROMPT
