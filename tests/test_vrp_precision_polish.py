"""Final VRP precision polish (after commit 38f2949), Rule Engine + Huawei AI prompt.

1. Cisco `aaa group server tacacs+ <name>` -> "ไม่ต้องใช้คำสั่งนี้" (VRP uses `hwtacacs-server template`
   directly); the AI prompt forbids `acs-group`.
2. `mode lacp-static` is the FIRST command of `interface Eth-Trunk<id>` (renderer + final assembly).
3. AI prompt: `ntp server <ip>` -> `ntp-service unicast-server <ip>` (never `ntp-service server ip`).
4. AI prompt: worked HSRP object-tracking -> `vrrp vrid <g> track interface <if> reduced <dec>` example.
5. `ip helper-address <ip>` -> ` dhcp select relay` + ` dhcp relay server-ip <ip>` in the interface;
   `dhcp enable` stays a comment advisory.
6. `ip ssh source-interface <if>` <-> `ssh server source-interface <huawei_if>` (never `source-ip`).
"""

from __future__ import annotations

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, RenderedLine
from backend.core.parsers import parse_config
from backend.core.renderers.common import ADVISORY_DHCP_RELAY
from backend.core.renderers.huawei_vrp import order_lacp_static
from backend.core.rules.base import REASON_UNKNOWN_IF
from backend.core.rules.tier1_system import REASON_AAA_TACACS_GROUP
from backend.i18n import translate_message
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, block, c2h, cmd, commands, comments_with, h2c, has_cmd

HYBRID, AI_ONLY = ConversionMode.HYBRID, ConversionMode.AI_ONLY
HUAWEI_PROMPT = _system_prompt(C, H)


class NoAI:
    """Hybrid translator that fails the test if the rules leave anything for AI."""

    def translate_items(self, items, source, target):  # pragma: no cover
        raise AssertionError(f"rules should cover every line, AI got {[i.lines for i in items]}")


class WholeFile:
    """ai_only translator returning a fixed Huawei answer."""

    def __init__(self, answer: list[str]):
        self.answer = answer

    def translate_config(self, text, source, target):
        return list(self.answer)


def _deploy(result) -> list[str]:
    lines = [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in result.lines]
    return [c.strip() for c in build_plan(lines, result.target_vendor).commands]


def _round_trip(src: str):
    first = parse_config(src, C).ir.intent()
    again = parse_config("\n".join(l.text for l in c2h(src).lines), H).ir.intent()
    return first, again


# =========================================================================== 1. TACACS+ server group


class TestAaaTacacsGroup:
    SRC = "hostname SW1\naaa group server tacacs+ TAC-GRP\n server name ISE1\n server name ISE2\n"

    def test_whole_block_not_needed(self):
        result = c2h(self.SRC)
        lines = [l for l in result.lines if "TAC-GRP" in l.text or "server name" in l.text]
        assert len(lines) == 3
        for line in lines:
            assert line.is_comment and line.provenance is Provenance.NOT_NEEDED
            assert REASON_AAA_TACACS_GROUP in line.text
        assert "hwtacacs-server template" in REASON_AAA_TACACS_GROUP
        assert not result.unconverted_items

    def test_never_sent_to_ai_or_deployed(self):
        result = convert(self.SRC, C, H, HYBRID, translator=NoAI())
        assert _deploy(result) == ["sysname SW1"]
        assert not any("acs-group" in t for t in commands(result))

    def test_reason_translated_to_english(self):
        assert "hwtacacs-server template" in translate_message(REASON_AAA_TACACS_GROUP, "en")

    def test_prompt_forbids_acs_group(self):
        assert "aaa group server tacacs+ <name>" in HUAWEI_PROMPT
        assert "NEVER invent 'acs-group'" in HUAWEI_PROMPT


# =========================================================================== 2. mode lacp-static first


class TestLacpStaticFirst:
    SRC = (
        "interface Port-channel1\n description UPLINK\n switchport mode trunk\n"
        " switchport trunk allowed vlan 10,20\n"
        "interface GigabitEthernet0/0/1\n channel-group 1 mode active\n"
    )

    def test_renderer_puts_lacp_static_first(self):
        trunk = block(c2h(self.SRC), "interface Eth-Trunk1")
        assert trunk[1] == " mode lacp-static"
        assert trunk.index(" mode lacp-static") < trunk.index(" port link-type trunk")
        assert all(trunk.index(" mode lacp-static") < trunk.index(t) for t in trunk if t.startswith(" port "))

    def test_deploy_order(self):
        cmds = _deploy(convert(self.SRC, C, H, HYBRID, translator=NoAI()))
        assert cmds.index("mode lacp-static") == cmds.index("interface Eth-Trunk1") + 1

    def test_routed_eth_trunk_keeps_undo_portswitch_first(self):
        src = ("interface Port-channel2\n no switchport\n ip address 10.0.0.1 255.255.255.252\n"
               "interface GigabitEthernet0/0/2\n channel-group 2 mode active\n")
        trunk = block(c2h(src), "interface Eth-Trunk2")
        assert trunk[1:3] == [" undo portswitch", " mode lacp-static"]

    def test_ai_only_output_is_reordered(self):
        answer = ["interface Eth-Trunk1", " port link-type trunk", " port trunk allow-pass vlan 10 20",
                  " mode lacp-static", "quit"]
        result = convert(self.SRC, C, H, AI_ONLY, translator=WholeFile(answer))
        trunk = block(result, "interface Eth-Trunk1")
        assert trunk == ["interface Eth-Trunk1", " mode lacp-static", " port link-type trunk",
                         " port trunk allow-pass vlan 10 20"]

    def test_assembly_after_undo_portswitch_and_idempotent(self):
        texts = ["interface Eth-Trunk3", " undo portswitch", " description X", " mode lacp-static", "quit"]
        lines = [RenderedLine(text=t, provenance=Provenance.AI) for t in texts]
        once = order_lacp_static(lines)
        assert [l.text for l in once] == ["interface Eth-Trunk3", " undo portswitch", " mode lacp-static",
                                          " description X", "quit"]
        assert [l.text for l in order_lacp_static(once)] == [l.text for l in once]

    def test_assembly_ignores_non_trunk_interfaces(self):
        texts = ["interface GigabitEthernet0/0/1", " description X", " mode lacp-static"]
        lines = [RenderedLine(text=t, provenance=Provenance.AI) for t in texts]
        assert [l.text for l in order_lacp_static(lines)] == texts

    def test_prompt_requires_lacp_static_first(self):
        assert "' mode lacp-static' MUST be the FIRST command inside 'interface Eth-Trunk<id>'" in HUAWEI_PROMPT
        assert "BEFORE any Layer 2 setting" in HUAWEI_PROMPT


# =========================================================================== 3. NTP prompt


class TestNtpPrompt:
    def test_rule_engine_unicast_server(self):
        assert has_cmd(c2h("ntp server 10.9.9.1\n"), "ntp-service unicast-server 10.9.9.1")

    def test_prompt_exact_syntax(self):
        assert "'ntp server <ip>' -> 'ntp-service unicast-server <ip>'" in HUAWEI_PROMPT
        assert "NEVER 'ntp-service server ip <ip>'" in HUAWEI_PROMPT


# =========================================================================== 4. HSRP tracking prompt


class TestHsrpTrackingPrompt:
    def test_worked_example(self):
        assert "'track 1 interface GigabitEthernet0/0/1 line-protocol'" in HUAWEI_PROMPT
        assert "'standby 10 track 1 decrement 20'" in HUAWEI_PROMPT
        assert "' vrrp vrid 10 track interface GigabitEthernet0/0/1 reduced 20'" in HUAWEI_PROMPT
        assert "inside 'interface Vlanif10'" in HUAWEI_PROMPT and "NEVER omit this line" in HUAWEI_PROMPT

    def test_rule_engine_object_tracking(self):
        src = ("track 1 interface GigabitEthernet0/0/1 line-protocol\n"
               "interface Vlan10\n ip address 10.10.10.2 255.255.255.0\n standby 10 ip 10.10.10.1\n"
               " standby 10 track 1 decrement 20\n")
        assert " vrrp vrid 10 track interface GigabitEthernet0/0/1 reduced 20" in block(c2h(src), "interface Vlanif10")


# =========================================================================== 5. dhcp select relay


class TestDhcpSelectRelay:
    SRC = "interface Vlan10\n ip address 10.10.10.1 255.255.255.0\n ip helper-address 10.0.0.10\n ip helper-address 10.0.0.11\n"

    def test_select_relay_before_server_ips_once(self):
        result = c2h(self.SRC)
        assert block(result, "interface Vlanif10")[2:] == [
            " dhcp select relay", " dhcp relay server-ip 10.0.0.10", " dhcp relay server-ip 10.0.0.11"]
        line = cmd(result, "dhcp select relay")
        assert line.provenance is Provenance.RULE and line.source_line == 3

    def test_deployed_but_dhcp_enable_stays_advisory(self):
        result = convert(self.SRC, C, H, HYBRID, translator=NoAI())
        cmds = _deploy(result)
        assert cmds.count("dhcp select relay") == 1
        assert cmds.index("dhcp select relay") < cmds.index("dhcp relay server-ip 10.0.0.10")
        assert "dhcp enable" not in cmds and "stelnet server enable" not in cmds
        assert len(comments_with(result, ADVISORY_DHCP_RELAY)) == 1

    def test_round_trip_intent(self):
        first, again = _round_trip(self.SRC)
        assert first["interfaces"] == again["interfaces"]

    def test_prompt(self):
        assert "' dhcp select relay' followed by ' dhcp relay server-ip <ip>'" in HUAWEI_PROMPT
        assert "'# แนะนำ:' advisory comments" in HUAWEI_PROMPT


# =========================================================================== 6. SSH source-interface


class TestSshSourceInterface:
    def test_cisco_to_huawei(self):
        result = c2h("ip ssh source-interface Loopback0\nip ssh source-interface Vlan10\n")
        assert has_cmd(result, "ssh server source-interface Vlanif10")
        assert cmd(result, "ssh server source-interface Vlanif10").provenance is Provenance.RULE
        assert not any("source-ip" in t for t in commands(result))
        assert not result.unconverted_items

    def test_loopback_name(self):
        result = convert("ip ssh source-interface Loopback0\n", C, H, HYBRID, translator=NoAI())
        assert _deploy(result) == ["ssh server source-interface LoopBack0"]

    def test_huawei_to_cisco(self):
        result = h2c("ssh server source-interface LoopBack0\n")
        assert has_cmd(result, "ip ssh source-interface Loopback0") and not result.unconverted_items

    def test_unknown_interface_unconverted(self):
        result = c2h("ip ssh source-interface Bogus7\n")
        assert REASON_UNKNOWN_IF in {i.reason for i in result.unconverted_items}

    def test_round_trip_intent(self):
        first, again = _round_trip("ip ssh version 2\nip ssh source-interface Vlan10\n")
        assert first == again

    def test_prompt(self):
        assert "'ip ssh source-interface <if>' -> 'ssh server source-interface <huawei_if>'" in HUAWEI_PROMPT
        assert "NEVER 'ssh server source-ip'" in HUAWEI_PROMPT
