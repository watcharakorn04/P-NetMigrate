"""Bidirectional post-processing guardrails for `ai_only` / `hybrid` (after commit 730293e).

Huawei VRP target:
1. A premature `quit` right after a sub-view header (AI turning Cisco `!` into `quit`) is removed;
   consecutive duplicate `quit` lines collapse.
2. Bare `vrrp vrid <g> preempt-mode` -> `vrrp vrid <g> preempt-mode timer delay 0`.
3. `snmp-agent group ... acl 3000-3999` (Advanced, invalid on VRP) -> matching Basic ACL (num - 1000)
   when defined, otherwise a review comment.
4. No auto-fill: `save` / `save force` is stripped unless the source had a save command.

Cisco IOS-XE target:
5. Global `ip dhcp snooping trust` / `ip arp inspection trust` move to the uplink interface (or become a
   review comment); `ip arp inspection trust` is derived wherever `ip dhcp snooping trust` exists and
   `ip arp inspection vlan` is configured.
6. Every `interface Port-channel<N>` gets `no shutdown` unless it states an admin state.
7. No auto-fill: `write memory` is stripped unless the source had a save command.
"""

from __future__ import annotations

import re

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, RenderedLine
from backend.core.renderers.cisco_iosxe import (
    ensure_port_channel_no_shutdown,
    guard_global_snooping_trust,
    inject_arp_inspection_trust,
)
from backend.core.renderers.common import (
    WARN_CISCO_PORT_CHANNEL_NO_SHUT,
    WARN_CISCO_SNOOPING_TRUST_GLOBAL,
    WARN_CISCO_SNOOPING_TRUST_RELOCATED,
    WARN_DAI_TRUST_DERIVED,
    WARN_HUAWEI_VRRP_PREEMPT_DELAY,
    WARN_SNMP_ACL_ADVANCED,
    WARN_SNMP_ACL_ADVANCED_REMAPPED,
    strip_unrequested_save,
)
from backend.core.renderers.huawei_vrp import fix_bare_vrrp_preempt, guard_snmp_advanced_acl, strip_premature_quit
from backend.i18n import translate_message
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, cmd, commands, has_cmd, h2c

AI_ONLY = ConversionMode.AI_ONLY
HYBRID = ConversionMode.HYBRID
HUAWEI_PROMPT = _system_prompt(C, H)
CISCO_PROMPT = _system_prompt(H, C)
THAI = re.compile("[฀-๿]")


class FakeTranslator:
    def __init__(self, answer: list[str]):
        self.answer = answer
        self.calls = 0

    def translate_items(self, items, source, target):
        self.calls += 1
        return {item.id: list(self.answer) for item in items}

    def translate_config(self, text, source, target):
        self.calls += 1
        return list(self.answer)


def _c2h_ai(answer: list[str], source: str = "hostname SW1\n"):
    return convert(source, C, H, mode=AI_ONLY, translator=FakeTranslator(answer))


def _h2c_ai(answer: list[str], source: str = "sysname SW1\n"):
    return convert(source, H, C, mode=AI_ONLY, translator=FakeTranslator(answer))


def _rl(text: str, prov: Provenance = Provenance.AI, comment: bool = False) -> RenderedLine:
    return RenderedLine(text=text, provenance=prov, is_comment=comment)


def _texts(lines: list[RenderedLine]) -> list[str]:
    return [l.text for l in lines]


def _plan(r, vendor) -> list[str]:
    rows = [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in r.lines]
    return build_plan(rows, vendor).commands


def _english(message: str) -> None:
    en = translate_message(message, "en")
    assert en != message and not THAI.search(en)
    assert translate_message(message, "th") == message


# =========================================================================== 1. premature quit


class TestPrematureQuit:
    def test_quit_after_interface_header_removed(self):
        lines = [_rl("interface GigabitEthernet0/0/1"), _rl("quit"), _rl(" description Uplink"),
                 _rl(" port link-type trunk"), _rl("quit")]
        assert _texts(strip_premature_quit(lines)) == [
            "interface GigabitEthernet0/0/1", " description Uplink", " port link-type trunk", "quit"]

    def test_every_guarded_header(self):
        for header in ("interface Vlanif10", "port-group group-member GE0/0/1", "user-interface vty 0 4",
                       "acl number 3000", "ospf 1 router-id 1.1.1.1", "bgp 65001"):
            out = _texts(strip_premature_quit([_rl(header), _rl("quit"), _rl(" x"), _rl("quit")]))
            assert out == [header, " x", "quit"], header

    def test_comment_between_header_and_quit_ignored(self):
        lines = [_rl("interface GigabitEthernet0/0/1"), _rl("#", comment=True), _rl("quit"),
                 _rl(" shutdown"), _rl("quit")]
        assert [t for t in _texts(strip_premature_quit(lines)) if t != "#"] == [
            "interface GigabitEthernet0/0/1", " shutdown", "quit"]

    def test_empty_block_kept(self):
        lines = [_rl("interface LoopBack0"), _rl("quit"), _rl("sysname R1")]
        assert _texts(strip_premature_quit(lines)) == ["interface LoopBack0", "quit", "sysname R1"]

    def test_unguarded_header_untouched(self):
        lines = [_rl("vlan 10"), _rl("quit"), _rl(" description X")]
        assert _texts(strip_premature_quit(lines)) == ["vlan 10", "quit", " description X"]

    def test_duplicate_quit_collapsed(self):
        lines = [_rl("interface GigabitEthernet0/0/1"), _rl(" shutdown"), _rl("quit"), _rl("#", comment=True),
                 _rl("quit"), _rl("sysname R1")]
        out = _texts(strip_premature_quit(lines))
        assert out.count("quit") == 1 and out[-1] == "sysname R1"

    def test_nested_quits_not_collapsed(self):
        lines = [_rl("ospf 1"), _rl(" area 0.0.0.0"), _rl("  network 10.0.0.0 0.0.0.255"), _rl(" quit"),
                 _rl("quit")]
        assert _texts(strip_premature_quit(lines)) == _texts(lines)

    def test_ai_only_end_to_end(self):
        r = _c2h_ai(["system-view", "sysname SW1", "interface GigabitEthernet0/0/1", "quit",
                     " description Uplink", " port link-type trunk", "quit", "quit", "return"])
        out = commands(r)
        i = out.index("interface GigabitEthernet0/0/1")
        assert out[i:i + 4] == ["interface GigabitEthernet0/0/1", " description Uplink",
                                " port link-type trunk", "quit"]
        assert out[i + 4] == "return"

    def test_rule_output_unchanged(self):
        src = "hostname R1\ninterface GigabitEthernet0/0/1\n description Up\n shutdown\n!\n"
        r = convert(src, C, H)
        out = commands(r)
        i = out.index("interface GigabitEthernet0/0/1")
        assert out[i + 1] == " description Up" and "quit" in out[i:]

    def test_prompt(self):
        assert "NEVER translate it into 'quit'" in HUAWEI_PROMPT
        assert "NEVER emit 'quit' right after opening a block" in HUAWEI_PROMPT


# =========================================================================== 2. bare preempt-mode


class TestBareVrrpPreempt:
    def test_rewritten(self):
        out = fix_bare_vrrp_preempt([_rl(" vrrp vrid 10 preempt-mode")])
        assert out[0].text == " vrrp vrid 10 preempt-mode timer delay 0"
        assert out[0].provenance is Provenance.AI
        assert out[0].warning == WARN_HUAWEI_VRRP_PREEMPT_DELAY

    def test_complete_forms_untouched(self):
        lines = [_rl(" vrrp vrid 10 preempt-mode timer delay 20"), _rl(" vrrp vrid 10 preempt-mode disable")]
        assert _texts(fix_bare_vrrp_preempt(lines)) == _texts(lines)

    def test_ai_only_end_to_end(self):
        r = _c2h_ai(["system-view", "interface Vlanif10", " vrrp vrid 1 virtual-ip 10.0.0.1",
                     " vrrp vrid 1 preempt-mode", "quit", "return"])
        assert has_cmd(r, "vrrp vrid 1 preempt-mode timer delay 0")
        assert not has_cmd(r, "vrrp vrid 1 preempt-mode")
        assert WARN_HUAWEI_VRRP_PREEMPT_DELAY in r.warnings

    def test_english(self):
        _english(WARN_HUAWEI_VRRP_PREEMPT_DELAY)

    def test_prompt(self):
        assert "ALWAYS write ' vrrp vrid <g> preempt-mode timer delay 0'" in HUAWEI_PROMPT
        assert "NEVER a bare 'vrrp vrid <g> preempt-mode'" in HUAWEI_PROMPT


# =========================================================================== 3. SNMP group Advanced ACL


class TestSnmpAdvancedAcl:
    def test_remapped_to_defined_basic(self):
        lines = [_rl("acl number 2000"), _rl(" rule 5 permit source 10.0.0.0 0.0.0.255"), _rl("quit"),
                 _rl("snmp-agent group v3 NMS privacy read-view ALL acl 3000")]
        out = guard_snmp_advanced_acl(lines)
        assert out[-1].text == "snmp-agent group v3 NMS privacy read-view ALL acl 2000"
        assert out[-1].warning == WARN_SNMP_ACL_ADVANCED_REMAPPED and not out[-1].is_comment

    def test_flagged_without_basic(self):
        out = guard_snmp_advanced_acl([_rl("snmp-agent group v3 NMS privacy acl 3005")])
        assert out[0].is_comment and out[0].text.startswith("#")
        assert WARN_SNMP_ACL_ADVANCED in out[0].text

    def test_basic_untouched(self):
        lines = [_rl("snmp-agent group v3 NMS privacy acl 2001")]
        assert _texts(guard_snmp_advanced_acl(lines)) == _texts(lines)

    def test_ai_only_remap_end_to_end(self):
        r = _c2h_ai(["system-view", "acl number 2001", " rule 5 permit source 10.0.0.0 0.0.0.255", "quit",
                     "snmp-agent group v3 NMS privacy read-view ALL acl 3001", "return"])
        assert has_cmd(r, "snmp-agent group v3 NMS privacy read-view ALL acl 2001")
        assert WARN_SNMP_ACL_ADVANCED_REMAPPED in r.warnings

    def test_ai_only_flag_end_to_end(self):
        r = _c2h_ai(["system-view", "snmp-agent group v3 NMS privacy acl 3001", "return"])
        assert not any(l.startswith("snmp-agent group") for l in commands(r))
        assert WARN_SNMP_ACL_ADVANCED in r.warnings

    def test_english(self):
        _english(WARN_SNMP_ACL_ADVANCED)
        _english(WARN_SNMP_ACL_ADVANCED_REMAPPED)

    def test_prompt(self):
        assert "in the range 2000-2999 ONLY" in HUAWEI_PROMPT
        assert "NEVER an Advanced ACL 3000-3999" in HUAWEI_PROMPT


# =========================================================================== 4 + 7. no auto-fill save


class TestNoAutoSave:
    def test_helper_per_vendor(self):
        lines = [_rl("sysname R1"), _rl("return"), _rl("save"), _rl("save force")]
        assert _texts(strip_unrequested_save(lines, H)) == ["sysname R1", "return"]
        cisco = [_rl("hostname R1"), _rl("end"), _rl("write memory"), _rl("wr"), _rl("copy run start")]
        assert _texts(strip_unrequested_save(cisco, C)) == ["hostname R1", "end"]

    def test_huawei_ai_only_stripped(self):
        r = _c2h_ai(["system-view", "sysname SW1", "return", "save force"])
        assert not has_cmd(r, "save force") and not has_cmd(r, "save")

    def test_huawei_kept_when_source_saves(self):
        r = _c2h_ai(["system-view", "sysname SW1", "return", "save force"],
                    source="hostname SW1\nend\nwrite memory\n")
        assert has_cmd(r, "save force")

    def test_huawei_hybrid_stripped(self):
        fake = FakeTranslator(["http server enable", "save"])
        r = convert("hostname R1\nip http server\n", C, H, mode=HYBRID, translator=fake)
        assert fake.calls == 1
        assert has_cmd(r, "http server enable") and not has_cmd(r, "save")

    def test_cisco_ai_only_stripped(self):
        r = _h2c_ai(["configure terminal", "hostname SW1", "end", "write memory"])
        assert not has_cmd(r, "write memory")

    def test_cisco_kept_when_source_saves(self):
        r = _h2c_ai(["configure terminal", "hostname SW1", "end", "write memory"],
                    source="sysname SW1\nreturn\nsave\n")
        assert has_cmd(r, "write memory")

    def test_cisco_hybrid_stripped(self):
        fake = FakeTranslator(["ip http server", "write memory"])
        r = convert("sysname R1\nhttp server enable\n", H, C, mode=HYBRID, translator=fake)
        assert fake.calls == 1
        assert has_cmd(r, "ip http server") and not has_cmd(r, "write memory")

    def test_rule_save_kept(self):
        assert has_cmd(convert("hostname R1\nend\nwrite memory\n", C, H), "save force")
        assert has_cmd(h2c("sysname R1\nreturn\nsave\n"), "write memory")

    def test_prompts(self):
        assert "NEVER add 'save' or 'save force' unless the source has" in HUAWEI_PROMPT
        assert "NEVER add 'write memory' (or 'copy running-config startup-config') unless" in CISCO_PROMPT


# =========================================================================== 5. snooping / DAI trust


class TestSnoopingTrust:
    def test_global_trust_relocated_to_port_channel(self):
        lines = [_rl("ip dhcp snooping"), _rl("ip dhcp snooping trust"), _rl("interface GigabitEthernet1/0/1"),
                 _rl(" switchport mode trunk"), _rl("interface Port-channel1"), _rl(" switchport mode trunk"),
                 _rl("end")]
        out = guard_global_snooping_trust(lines)
        texts = _texts(out)
        assert "ip dhcp snooping trust" not in texts
        pc = texts.index("interface Port-channel1")
        assert texts[pc + 2] == " ip dhcp snooping trust"
        assert out[pc + 2].warning == WARN_CISCO_SNOOPING_TRUST_RELOCATED
        assert out[pc + 2].provenance is Provenance.AI

    def test_relocated_to_trunk_without_port_channel(self):
        lines = [_rl("ip dhcp snooping trust"), _rl("interface GigabitEthernet1/0/1"), _rl(" switchport mode access"),
                 _rl("exit"), _rl("interface GigabitEthernet1/0/24"), _rl(" switchport mode trunk"), _rl("exit")]
        texts = _texts(guard_global_snooping_trust(lines))
        assert texts == ["interface GigabitEthernet1/0/1", " switchport mode access", "exit",
                         "interface GigabitEthernet1/0/24", " switchport mode trunk", " ip dhcp snooping trust",
                         "exit"]

    def test_no_uplink_commented(self):
        out = guard_global_snooping_trust([_rl("hostname SW1"), _rl("ip dhcp snooping trust")])
        assert out[1].is_comment and WARN_CISCO_SNOOPING_TRUST_GLOBAL in out[1].text

    def test_already_on_interface_commented(self):
        lines = [_rl("interface Port-channel1"), _rl(" ip dhcp snooping trust"), _rl("exit"),
                 _rl("ip dhcp snooping trust")]
        out = guard_global_snooping_trust(lines)
        assert out[-1].is_comment and _texts(out).count(" ip dhcp snooping trust") == 1

    def test_unindented_inside_interface_not_global(self):
        lines = [_rl("interface Port-channel1"), _rl("switchport mode trunk"), _rl("ip dhcp snooping trust")]
        assert _texts(guard_global_snooping_trust(lines)) == _texts(lines)

    def test_after_global_command_is_global(self):
        lines = [_rl("interface Port-channel1"), _rl(" switchport mode trunk"), _rl("ip dhcp snooping vlan 10"),
                 _rl("ip dhcp snooping trust")]
        assert _texts(guard_global_snooping_trust(lines))[:3] == [
            "interface Port-channel1", " switchport mode trunk", " ip dhcp snooping trust"]

    def test_arp_trust_injected_with_dai(self):
        lines = [_rl("ip arp inspection vlan 10,20"), _rl("interface Port-channel1"), _rl(" switchport mode trunk"),
                 _rl(" ip dhcp snooping trust"), _rl("exit")]
        out = inject_arp_inspection_trust(lines)
        assert _texts(out)[4] == " ip arp inspection trust"
        assert out[4].warning == WARN_DAI_TRUST_DERIVED and out[4].provenance is Provenance.AI

    def test_arp_trust_not_injected_without_dai(self):
        lines = [_rl("interface Port-channel1"), _rl(" ip dhcp snooping trust")]
        assert _texts(inject_arp_inspection_trust(lines)) == _texts(lines)

    def test_arp_trust_not_duplicated(self):
        lines = [_rl("ip arp inspection vlan 10"), _rl("interface Port-channel1"), _rl(" ip dhcp snooping trust"),
                 _rl(" ip arp inspection trust")]
        assert _texts(inject_arp_inspection_trust(lines)) == _texts(lines)

    def test_ai_only_end_to_end(self):
        r = _h2c_ai(["configure terminal", "hostname SW1", "ip dhcp snooping", "ip dhcp snooping vlan 10",
                     "ip arp inspection vlan 10", "ip dhcp snooping trust", "interface Port-channel1",
                     " switchport mode trunk", " no shutdown", "exit", "end"])
        out = commands(r)
        assert "ip dhcp snooping trust" not in out
        pc = out.index("interface Port-channel1")
        block = out[pc:out.index("exit", pc)]
        assert " ip dhcp snooping trust" in block and " ip arp inspection trust" in block
        assert WARN_CISCO_SNOOPING_TRUST_RELOCATED in r.warnings and WARN_DAI_TRUST_DERIVED in r.warnings

    def test_rule_path_unchanged(self):
        src = ("vlan 10\n arp anti-attack check user-bind enable\nquit\n"
               "interface GigabitEthernet0/0/1\n dhcp snooping trusted\nquit\n")
        out = commands(h2c(src))
        assert out.count(" ip arp inspection trust") == 1

    def test_english(self):
        _english(WARN_CISCO_SNOOPING_TRUST_RELOCATED)
        _english(WARN_CISCO_SNOOPING_TRUST_GLOBAL)

    def test_prompt(self):
        assert "are INTERFACE-level commands, NEVER global configuration commands" in CISCO_PROMPT
        assert "apply BOTH ' ip dhcp snooping trust' and ' ip arp inspection trust'" in CISCO_PROMPT


# =========================================================================== 6. Port-channel no shutdown


class TestPortChannelNoShutdown:
    def test_added_after_last_command(self):
        lines = [_rl("interface Port-channel1"), _rl(" switchport mode trunk"), _rl("exit")]
        out = ensure_port_channel_no_shutdown(lines)
        assert _texts(out) == ["interface Port-channel1", " switchport mode trunk", " no shutdown", "exit"]
        assert out[2].provenance is Provenance.AI and out[2].warning == WARN_CISCO_PORT_CHANNEL_NO_SHUT

    def test_explicit_state_kept(self):
        for state in (" shutdown", " no shutdown"):
            lines = [_rl("interface Port-channel2"), _rl(" description X"), _rl(state)]
            assert _texts(ensure_port_channel_no_shutdown(lines)) == _texts(lines)

    def test_other_interfaces_untouched(self):
        lines = [_rl("interface GigabitEthernet1/0/1"), _rl(" switchport mode trunk")]
        assert _texts(ensure_port_channel_no_shutdown(lines)) == _texts(lines)

    def test_empty_block(self):
        out = _texts(ensure_port_channel_no_shutdown([_rl("interface Port-channel3"), _rl("end")]))
        assert out == ["interface Port-channel3", " no shutdown", "end"]

    def test_rule_path_system_and_deployable(self):
        r = h2c("interface Eth-Trunk1\n port link-type trunk\n#\ninterface GigabitEthernet0/0/1\n eth-trunk 1\n")
        line = cmd(r, "no shutdown")
        assert line.provenance is Provenance.SYSTEM
        assert WARN_CISCO_PORT_CHANNEL_NO_SHUT in r.warnings
        assert "no shutdown" in [c.strip() for c in _plan(r, C)]

    def test_rule_path_shutdown_respected(self):
        r = h2c("interface Eth-Trunk1\n port link-type trunk\n shutdown\n#\n")
        assert has_cmd(r, "shutdown") and not has_cmd(r, "no shutdown")

    def test_ai_only_not_deployable(self):
        r = _h2c_ai(["configure terminal", "interface Port-channel1", " switchport mode trunk", "exit", "end"])
        assert cmd(r, "no shutdown").provenance is Provenance.AI
        assert "no shutdown" not in [c.strip() for c in _plan(r, C)]

    def test_english(self):
        _english(WARN_CISCO_PORT_CHANNEL_NO_SHUT)

    def test_prompt(self):
        assert "every 'interface Port-channel<id>' block MUST contain ' no shutdown'" in CISCO_PROMPT
