"""Final precision refinements (Cisco IOS-XE -> Huawei VRP).

1. Huawei AI prompt: never output `ip routing` (rule engine keeps it "not needed").
2. Huawei AI prompt: `channel-group <id> mode active` -> ` mode lacp-static` inside `interface Eth-Trunk<id>`.
3. Access VLAN + voice VLAN -> Huawei hybrid port (rule engine and AI prompt).
4. OSPF `default-route-advertise` at `ospf` view level, after every `area` block is closed with `quit`.
5. Huawei AI prompt: HWTACACS uses `hwtacacs-server authentication <ip>`, never `auth-ip`.
"""

from __future__ import annotations

from backend.core.ir import Provenance
from backend.core.renderers.common import WARN_VOICE_VLAN_HYBRID_PORT
from backend.i18n import translate_message
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, block, c2h, cmd, commands, comments_with, h2c, has_cmd


def ospf_view(result, header: str) -> list[str]:
    """The `ospf` block including its closing top-level `quit`."""
    out = commands(result)
    start = out.index(header)
    view = block(result, header)
    return out[start : start + len(view) + 1]

PROMPT = _system_prompt(C, H)


# --------------------------------------------------------------------------- 1. ip routing
class TestIpRouting:
    def test_prompt_forbids_ip_routing(self):
        assert "NEVER output 'ip routing'" in PROMPT
        assert "route IPv4 by default" in PROMPT

    def test_rule_engine_never_emits_ip_routing(self):
        result = c2h("ip routing\nhostname R1\n")
        assert not has_cmd(result, "ip routing")
        assert comments_with(result, "ip routing")[0].provenance is Provenance.NOT_NEEDED

    def test_prompt_only_for_huawei_target(self):
        assert "NEVER output 'ip routing'" not in _system_prompt(H, C)


# --------------------------------------------------------------------------- 2. LACP static
class TestLacpStatic:
    def test_prompt_requires_mode_lacp_static(self):
        assert "'channel-group <id> mode active', ALWAYS include ' mode lacp-static' inside " \
               "'interface Eth-Trunk<id>'" in PROMPT

    def test_rule_engine_puts_lacp_static_in_eth_trunk(self):
        result = c2h("interface Port-channel1\n switchport mode trunk\n"
                     "interface GigabitEthernet0/0/1\n channel-group 1 mode active\n")
        assert " mode lacp-static" in block(result, "interface Eth-Trunk1")
        assert " mode lacp-static" not in block(result, "interface GigabitEthernet0/0/1")


# --------------------------------------------------------------------------- 3. voice VLAN hybrid
VOICE = ("interface GigabitEthernet0/0/5\n switchport mode access\n switchport access vlan 10\n"
         " switchport voice vlan 20\n")
HYBRID = [" port link-type hybrid", " port hybrid pvid vlan 10", " port hybrid untagged vlan 10",
          " port hybrid tagged vlan 20", " voice-vlan 20 enable"]


class TestVoiceVlanHybrid:
    def test_access_plus_voice_becomes_hybrid(self):
        assert block(c2h(VOICE), "interface GigabitEthernet0/0/5")[1:] == HYBRID

    def test_without_explicit_mode(self):
        result = c2h("interface GigabitEthernet0/0/5\n switchport access vlan 10\n switchport voice vlan 20\n")
        assert block(result, "interface GigabitEthernet0/0/5")[1:] == HYBRID

    def test_voice_before_access_order_is_still_hybrid(self):
        result = c2h("interface GigabitEthernet0/0/5\n switchport voice vlan 20\n switchport access vlan 10\n")
        assert block(result, "interface GigabitEthernet0/0/5")[1:] == HYBRID

    def test_no_access_port_commands(self):
        out = commands(c2h(VOICE))
        assert " port link-type access" not in out and " port default vlan 10" not in out

    def test_source_lines_and_labels(self):
        result = c2h(VOICE)
        assert cmd(result, "port link-type hybrid").source_line == 2
        assert cmd(result, "port hybrid pvid vlan 10").source_line == 3
        assert cmd(result, "port hybrid tagged vlan 20").source_line == 4
        assert all(cmd(result, t.strip()).provenance is Provenance.RULE for t in HYBRID)
        assert not result.unconverted_items

    def test_hybrid_lines_are_deployable(self):
        result = c2h(VOICE)
        lines = [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in result.lines]
        plan = build_plan(lines, H)
        for text in HYBRID:
            assert text in plan.commands

    def test_trunk_with_voice_is_not_hybrid(self):
        result = c2h("interface GigabitEthernet0/0/5\n switchport mode trunk\n switchport voice vlan 20\n")
        assert has_cmd(result, "port link-type trunk") and not has_cmd(result, "port link-type hybrid")

    def test_access_without_voice_unchanged(self):
        result = c2h("interface GigabitEthernet0/0/5\n switchport mode access\n switchport access vlan 10\n")
        assert has_cmd(result, "port link-type access") and has_cmd(result, "port default vlan 10")

    def test_warning_has_english(self):
        assert cmd(c2h(VOICE), "port link-type hybrid").warning == WARN_VOICE_VLAN_HYBRID_PORT
        english = translate_message(WARN_VOICE_VLAN_HYBRID_PORT, "en")
        assert english != WARN_VOICE_VLAN_HYBRID_PORT and "hybrid" in english

    def test_prompt_describes_hybrid_structure(self):
        assert "'port link-type access' rejects 'voice-vlan <vid> enable'" in PROMPT
        assert ("'port link-type hybrid', 'port hybrid pvid vlan <avid>', 'port hybrid untagged vlan <avid>', "
                "'port hybrid tagged vlan <vvid>', 'voice-vlan <vvid> enable'") in PROMPT


# --------------------------------------------------------------------------- 4. OSPF nesting
OSPF = ("router ospf 1\n router-id 1.1.1.1\n network 10.0.0.0 0.0.0.255 area 0\n"
        " network 10.1.0.0 0.0.0.255 area 1\n default-information originate\n")


class TestOspfDefaultRouteNesting:
    def test_default_route_after_areas(self):
        assert ospf_view(c2h(OSPF), "ospf 1 router-id 1.1.1.1") == [
            "ospf 1 router-id 1.1.1.1",
            " area 0.0.0.0",
            "  network 10.0.0.0 0.0.0.255",
            " quit",
            " area 0.0.0.1",
            "  network 10.1.0.0 0.0.0.255",
            " quit",
            " default-route-advertise",
            "quit",
        ]

    def test_never_nested_inside_area(self):
        out = block(c2h(OSPF), "ospf 1 router-id 1.1.1.1")
        i = out.index(" default-route-advertise")
        assert out[i - 1] == " quit"
        assert "  default-route-advertise" not in out

    def test_ospf_block_closed_once_with_source_exit(self):
        out = ospf_view(c2h(OSPF + "exit\n"), "ospf 1 router-id 1.1.1.1")
        assert out[-2:] == [" default-route-advertise", "quit"] and out.count("quit") == 1

    def test_without_default_route(self):
        out = ospf_view(c2h("router ospf 1\n network 10.0.0.0 0.0.0.255 area 0\n"), "ospf 1")
        assert out[-2:] == [" quit", "quit"] and "default-route-advertise" not in " ".join(out)

    def test_round_trip_back_to_cisco(self):
        huawei = "\n".join(commands(c2h(OSPF))) + "\n"
        back = h2c(huawei)
        assert has_cmd(back, "default-information originate")
        assert has_cmd(back, "network 10.1.0.0 0.0.0.255 area 1")

    def test_prompt_states_nesting(self):
        assert "'default-route-advertise' at the 'ospf <id>' view level only, AFTER closing every " \
               "'area <id>' block with ' quit'" in PROMPT
        assert "NEVER nest it inside 'area 0.0.0.0'" in PROMPT
        assert "Close the 'ospf <id>' block with 'quit'" in PROMPT


# --------------------------------------------------------------------------- 5. HWTACACS
class TestHwtacacsPrompt:
    def test_system_view_template_and_authentication_keyword(self):
        assert "'hwtacacs-server template <name>' is a system-view command" in PROMPT
        assert "' hwtacacs-server authentication <ip>'" in PROMPT
        assert "NEVER 'auth-ip'" in PROMPT

    def test_no_auto_stelnet_or_save(self):
        assert "Do NOT auto-add 'stelnet server enable' or 'save' unless present in the source" in PROMPT
        assert "NEVER invent or auto-add 'stelnet server enable'" in PROMPT
