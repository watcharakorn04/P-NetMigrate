"""Huawei VRP -> Cisco IOS/IOS-XE refinements from the Medium-tier `ai_only` / `hybrid` tests
(after commit 98697ce).

1. Global STP: `stp bpdu-protection` -> `spanning-tree portfast bpduguard default` (never without
   `portfast`); `stp root primary|secondary` -> `spanning-tree vlan <declared VLANs> root ...`
   (never a bare `spanning-tree root ...`; no declared VLAN -> "แปลงไม่ได้").
2. Per-VLAN `dhcp snooping enable` -> one global `ip dhcp snooping vlan <list>` next to `ip dhcp snooping`.
3. `ssh server compatible-ssh1x disable` -> `ip ssh version 2` (no cipher lists, no `write memory`).
4. Voice VLAN hybrid ports: `port hybrid tagged vlan <voice>` / `port hybrid untagged vlan <pvid>`
   -> "ไม่ต้องใช้คำสั่งนี้"; `port link-type hybrid` / `port hybrid pvid vlan <pvid>` -> access port.
5. `switchport mode access` before `switchport port-security` / `switchport voice vlan`.
6. `interface Port-channel<id>` trunk settings are copied into every `channel-group <id>` member.
"""

from __future__ import annotations

import re

import pytest

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance
from backend.core.renderers.common import (
    WARN_CISCO_ACCESS_MODE_ADDED,
    WARN_PORT_CHANNEL_MEMBER_L2,
    WARN_STP_ROOT_PVST_VLANS,
)
from backend.core.rules.tier1_vlan import REASON_HYBRID, REASON_VOICE_HYBRID_ABSORBED
from backend.core.rules.tier2_services import REASON_STP_ROOT_CONFLICT, REASON_STP_ROOT_NO_VLANS
from backend.i18n import translate_message
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, block, cmd, commands, comments_with, has_cmd, h2c

AI_ONLY, HYBRID = ConversionMode.AI_ONLY, ConversionMode.HYBRID
CISCO_PROMPT = _system_prompt(H, C)


class FakeTranslator:
    def __init__(self, answer: list[str]):
        self.answer = answer
        self.calls: list[list[str]] = []

    def translate_items(self, items, source, target):
        self.calls.append([item.text for item in items])
        return {item.id: list(self.answer) for item in items}

    def translate_config(self, text, source, target):
        self.calls.append([text])
        return list(self.answer)


def _ai_only(answer: list[str], source: str = "sysname SW1\n"):
    return convert(source, H, C, mode=AI_ONLY, translator=FakeTranslator(answer))


def _deploy(result) -> list[str]:
    lines = [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in result.lines]
    return [c.strip() for c in build_plan(lines, result.target_vendor).commands]


def _status(result, needle: str):
    """The single output line (command or comment) whose text contains `needle`."""
    found = [l for l in result.lines if needle in l.text]
    assert len(found) == 1, f"expected one line with {needle!r}:\n{result.annotated_text}"
    return found[0]


# ----------------------------------------------------------------------------- 1. global STP


class TestGlobalStp:
    def test_bpdu_protection_keeps_portfast(self):
        r = h2c("stp bpdu-protection\n")
        assert cmd(r, "spanning-tree portfast bpduguard default").provenance is Provenance.RULE
        assert not has_cmd(r, "spanning-tree bpduguard default")

    @pytest.mark.parametrize("role", ["primary", "secondary"])
    def test_stp_root_uses_declared_vlans(self, role):
        r = h2c(f"vlan batch 10 20 30\nstp root {role}\n")
        line = cmd(r, f"spanning-tree vlan 10,20,30 root {role}")
        assert line.provenance is Provenance.RULE and line.source_line == 2
        assert line.warning == WARN_STP_ROOT_PVST_VLANS
        assert not any(re.match(r"^spanning-tree\s+root\b", t) for t in commands(r))

    def test_vlans_declared_after_stp_root_are_used(self):
        r = h2c("stp root primary\nvlan 10\nvlan 20\n quit\nvlan batch 30 to 32\n")
        assert has_cmd(r, "spanning-tree vlan 10,20,30-32 root primary")

    def test_no_declared_vlans_stays_unconverted(self):
        r = h2c("sysname SW1\nstp root primary\n")
        line = _status(r, "stp root primary")
        assert line.is_comment and line.provenance is Provenance.UNCONVERTED
        assert REASON_STP_ROOT_NO_VLANS in line.text
        assert not any(t.startswith("spanning-tree") for t in commands(r))

    def test_primary_wins_over_secondary(self):
        r = h2c("vlan batch 10 20\nstp root secondary\nstp root primary\n")
        assert has_cmd(r, "spanning-tree vlan 10,20 root primary")
        assert not any("root secondary" in t for t in commands(r))
        assert REASON_STP_ROOT_CONFLICT in _status(r, "stp root secondary").text

    def test_stp_root_is_deployed(self):
        r = h2c("vlan batch 10 20\nstp root primary\n")
        assert "spanning-tree vlan 10,20 root primary" in _deploy(r)

    def test_prompt_rules(self):
        assert "'stp bpdu-protection' -> 'spanning-tree portfast bpduguard default' (NEVER omit 'portfast'" in CISCO_PROMPT
        assert "'spanning-tree vlan <vlan_list> root primary|secondary'" in CISCO_PROMPT
        assert "NEVER output a bare 'spanning-tree root primary|secondary'" in CISCO_PROMPT
        assert "return a '!' review comment instead" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 2. DHCP snooping VLANs


class TestDhcpSnoopingAggregation:
    SRC = "dhcp enable\ndhcp snooping enable\nvlan 10\n dhcp snooping enable\nvlan 20\n dhcp snooping enable\nvlan 30\n"

    def test_per_vlan_aggregated_into_one_global_line(self):
        r = h2c(self.SRC)
        assert cmd(r, "ip dhcp snooping").provenance is Provenance.RULE
        assert cmd(r, "ip dhcp snooping vlan 10,20").provenance is Provenance.RULE
        assert block(r, "vlan 10") == ["vlan 10"]  # nothing snooping-related inside the VLAN
        assert not any("dhcp snooping" in t and t.startswith(" ") for t in commands(r))

    def test_hybrid_never_sends_snooping_to_ai(self):
        t = FakeTranslator(["! nothing"])
        r = convert(self.SRC, H, C, mode=HYBRID, translator=t)
        assert t.calls == [] and has_cmd(r, "ip dhcp snooping vlan 10,20")

    def test_prompt_rule(self):
        assert "ONE global 'ip dhcp snooping vlan <comma_separated_vlans>'" in CISCO_PROMPT
        assert "alongside 'ip dhcp snooping'" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 3. SSH version


class TestSshVersion:
    def test_compatible_ssh1x_disable_maps_to_version_2(self):
        r = h2c("ssh server compatible-ssh1x disable\n")
        assert cmd(r, "ip ssh version 2").provenance is Provenance.RULE
        assert not any("3des" in l.text or "algorithm" in l.text for l in r.lines)
        assert not has_cmd(r, "write memory")

    def test_prompt_rule(self):
        assert "'ssh server compatible-ssh1x disable' -> 'ip ssh version 2' exactly" in CISCO_PROMPT
        assert "3des-cbc" in CISCO_PROMPT and "NEVER add 'write memory' unless the source has 'save'" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 4. voice VLAN hybrid port

VOICE_PORT = (
    "interface GigabitEthernet0/0/3\n"
    " port link-type hybrid\n"
    " port hybrid pvid vlan 10\n"
    " port hybrid untagged vlan 10\n"
    " port hybrid tagged vlan 100\n"
    " voice-vlan 100 enable\n"
)


class TestVoiceHybrid:
    def test_becomes_access_port_with_voice_vlan(self):
        r = h2c(VOICE_PORT)
        assert block(r, "interface GigabitEthernet0/0/3") == [
            "interface GigabitEthernet0/0/3", " switchport mode access", " switchport access vlan 10",
            " switchport voice vlan 100"]
        assert cmd(r, "switchport mode access").source_line == 2
        assert cmd(r, "switchport access vlan 10").source_line == 3

    @pytest.mark.parametrize("needle", ["port hybrid untagged vlan 10", "port hybrid tagged vlan 100"])
    def test_tagged_and_untagged_are_not_needed(self, needle):
        line = _status(h2c(VOICE_PORT), needle)
        assert line.is_comment and line.provenance is Provenance.NOT_NEEDED
        assert REASON_VOICE_HYBRID_ABSORBED in line.text

    def test_no_trunk_commands(self):
        r = h2c(VOICE_PORT)
        assert not any("trunk" in t for t in commands(r))
        assert not any(l.provenance is Provenance.UNCONVERTED for l in r.lines)

    def test_reason_has_english(self):
        en = translate_message(REASON_VOICE_HYBRID_ABSORBED, "en")
        assert en != REASON_VOICE_HYBRID_ABSORBED and not re.search("[฀-๿]", en)
        assert "switchport voice vlan" in en

    def test_extra_tagged_vlan_stays_for_review(self):
        src = VOICE_PORT.replace("tagged vlan 100", "tagged vlan 100 200")
        r = h2c(src)
        assert _status(r, "port link-type hybrid").provenance is Provenance.UNCONVERTED
        assert REASON_HYBRID in _status(r, "port link-type hybrid").text
        assert _status(r, "port hybrid tagged vlan 100 200").provenance is Provenance.UNCONVERTED
        assert _status(r, "port hybrid untagged vlan 10").provenance is Provenance.UNCONVERTED
        assert not has_cmd(r, "switchport mode access") and not has_cmd(r, "switchport access vlan 10")

    def test_hybrid_without_voice_is_unchanged(self):
        r = h2c("interface GigabitEthernet0/0/3\n port link-type hybrid\n port hybrid tagged vlan 100\n")
        assert _status(r, "port link-type hybrid").provenance is Provenance.UNCONVERTED
        assert _status(r, "port hybrid tagged vlan 100").provenance is Provenance.UNCONVERTED
        assert not any(t.strip().startswith("switchport") for t in commands(r))

    def test_hybrid_mode_does_not_send_absorbed_lines_to_ai(self):
        t = FakeTranslator(["! nothing"])
        r = convert(VOICE_PORT, H, C, mode=HYBRID, translator=t)
        assert t.calls == []
        assert has_cmd(r, "switchport voice vlan 100")

    def test_not_needed_lines_never_deployed(self):
        plan = _deploy(h2c(VOICE_PORT))
        assert plan == ["interface GigabitEthernet0/0/3", "switchport mode access", "switchport access vlan 10",
                        "switchport voice vlan 100"]

    def test_prompt_rule(self):
        assert "NEVER translate the hybrid tagged/untagged lines into 'switchport mode trunk'" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 5. access mode before port-security


class TestAccessModeFirst:
    def test_port_security_without_link_type(self):
        r = h2c("interface GigabitEthernet0/0/4\n port-security enable\n port-security max-mac-num 1\n")
        out = block(r, "interface GigabitEthernet0/0/4")
        assert out == ["interface GigabitEthernet0/0/4", " switchport mode access", " switchport port-security",
                       " switchport port-security maximum 1"]
        line = cmd(r, "switchport mode access")
        assert line.provenance is Provenance.RULE and line.source_line == 2
        assert line.warning == WARN_CISCO_ACCESS_MODE_ADDED

    def test_voice_vlan_only(self):
        r = h2c("interface GigabitEthernet0/0/6\n voice-vlan 100 enable\n")
        out = block(r, "interface GigabitEthernet0/0/6")
        assert out.index(" switchport mode access") < out.index(" switchport voice vlan 100")

    def test_voice_and_port_security_mode_before_both(self):
        r = h2c(VOICE_PORT + " port-security enable\n")
        out = block(r, "interface GigabitEthernet0/0/3")
        assert out.count(" switchport mode access") == 1
        assert out.index(" switchport mode access") < out.index(" switchport port-security")
        assert out.index(" switchport mode access") < out.index(" switchport voice vlan 100")

    def test_explicit_access_not_duplicated(self):
        r = h2c("interface GigabitEthernet0/0/5\n port link-type access\n port default vlan 10\n port-security enable\n")
        assert commands(r).count(" switchport mode access") == 1
        assert cmd(r, "switchport mode access").warning is None

    def test_trunk_port_security_keeps_trunk(self):
        r = h2c("interface GigabitEthernet0/0/7\n port link-type trunk\n port trunk allow-pass vlan 10\n port-security enable\n")
        assert not has_cmd(r, "switchport mode access") and has_cmd(r, "switchport mode trunk")

    def test_routed_port_gets_no_access_mode(self):
        r = h2c("interface GigabitEthernet0/0/8\n undo portswitch\n port-security enable\n")
        assert not has_cmd(r, "switchport mode access")

    def test_access_mode_is_deployed(self):
        plan = _deploy(h2c("interface GigabitEthernet0/0/4\n port-security enable\n"))
        assert plan.index("switchport mode access") < plan.index("switchport port-security")

    def test_warning_has_english(self):
        en = translate_message(WARN_CISCO_ACCESS_MODE_ADDED, "en")
        assert en != WARN_CISCO_ACCESS_MODE_ADDED and not re.search("[฀-๿]", en)

    def test_prompt_rule(self):
        assert "emit ' switchport mode access' BEFORE 'switchport port-security' and 'switchport voice vlan'" in CISCO_PROMPT
        assert "is a dynamic port" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 6. Port-channel -> members

ETH_TRUNK = (
    "interface Eth-Trunk1\n"
    " mode lacp-static\n"
    " port link-type trunk\n"
    " port trunk allow-pass vlan 10 20\n"
    "interface GigabitEthernet0/0/1\n"
    " eth-trunk 1\n"
    "interface GigabitEthernet0/0/2\n"
    " eth-trunk 1\n"
)


class TestPortChannelMembers:
    def test_rule_mode_copies_trunk_lines_to_every_member(self):
        r = h2c(ETH_TRUNK)
        for port in ("GigabitEthernet0/0/1", "GigabitEthernet0/0/2"):
            assert block(r, f"interface {port}") == [
                f"interface {port}", " switchport mode trunk", " switchport trunk allowed vlan 10,20",
                " channel-group 1 mode active"]
        copies = [l for l in r.lines if l.text == " switchport mode trunk"]
        assert len(copies) == 3 and all(l.provenance is Provenance.RULE and l.source_line == 3 for l in copies)
        assert WARN_PORT_CHANNEL_MEMBER_L2 in r.warnings

    def test_rule_mode_members_deployed_with_trunk_lines(self):
        plan = _deploy(h2c(ETH_TRUNK))
        start = plan.index("interface GigabitEthernet0/0/1")
        assert plan[start:start + 4] == ["interface GigabitEthernet0/0/1", "switchport mode trunk",
                                         "switchport trunk allowed vlan 10,20", "channel-group 1 mode active"]

    def test_ai_only_propagates_with_ai_label(self):
        r = _ai_only([
            "configure terminal",
            "interface Port-channel1", " switchport mode trunk", " switchport trunk native vlan 99",
            " switchport trunk allowed vlan 10,20,99",
            "interface range GigabitEthernet0/0/1 - 2", " channel-group 1 mode active",
            "interface GigabitEthernet0/0/3", " channel-group 1 mode active",
            "end",
        ])
        for header in ("interface range GigabitEthernet0/0/1 - 2", "interface GigabitEthernet0/0/3"):
            assert block(r, header) == [
                header, " switchport mode trunk", " switchport trunk native vlan 99",
                " switchport trunk allowed vlan 10,20,99", " channel-group 1 mode active"]
        native = [l for l in r.lines if l.text.strip() == "switchport trunk native vlan 99"]
        assert len(native) == 3 and all(l.provenance is Provenance.AI for l in native)
        assert "switchport trunk native vlan 99" not in _deploy(r)

    def test_member_order_independent(self):
        r = _ai_only([
            "interface GigabitEthernet0/0/1", " channel-group 2 mode active",
            "interface Port-channel2", " switchport mode trunk",
        ])
        assert block(r, "interface GigabitEthernet0/0/1") == [
            "interface GigabitEthernet0/0/1", " switchport mode trunk", " channel-group 2 mode active"]

    def test_member_settings_not_duplicated(self):
        r = _ai_only([
            "interface Port-channel1", " switchport mode trunk", " switchport trunk allowed vlan 10",
            "interface GigabitEthernet0/0/1", " switchport mode trunk", " channel-group 1 mode active",
        ])
        assert block(r, "interface GigabitEthernet0/0/1") == [
            "interface GigabitEthernet0/0/1", " switchport mode trunk", " switchport trunk allowed vlan 10",
            " channel-group 1 mode active"]

    def test_other_groups_and_access_port_channels_untouched(self):
        r = _ai_only([
            "interface Port-channel1", " switchport mode access", " switchport access vlan 10",
            "interface Port-channel2", " switchport mode trunk",
            "interface GigabitEthernet0/0/1", " channel-group 1 mode active",
            "interface GigabitEthernet0/0/2", " channel-group 3 mode active",
        ])
        assert block(r, "interface GigabitEthernet0/0/1") == ["interface GigabitEthernet0/0/1", " channel-group 1 mode active"]
        assert block(r, "interface GigabitEthernet0/0/2") == ["interface GigabitEthernet0/0/2", " channel-group 3 mode active"]
        assert WARN_PORT_CHANNEL_MEMBER_L2 not in r.warnings

    def test_commented_trunk_line_not_copied(self):
        r = _ai_only([
            "interface Port-channel1", "! switchport mode trunk",
            "interface GigabitEthernet0/0/1", " channel-group 1 mode active",
        ])
        assert block(r, "interface GigabitEthernet0/0/1") == ["interface GigabitEthernet0/0/1", " channel-group 1 mode active"]

    def test_warning_has_english(self):
        en = translate_message(WARN_PORT_CHANNEL_MEMBER_L2, "en")
        assert en != WARN_PORT_CHANNEL_MEMBER_L2 and not re.search("[฀-๿]", en)

    def test_prompt_rule(self):
        assert "copy those exact switchport trunk lines into EVERY member interface" in CISCO_PROMPT


# ----------------------------------------------------------------------------- i18n / end to end


@pytest.mark.parametrize("message", [WARN_STP_ROOT_PVST_VLANS, REASON_STP_ROOT_NO_VLANS])
def test_stp_messages_have_english(message):
    en = translate_message(message, "en")
    assert en != message and not re.search("[฀-๿]", en)


MEDIUM = """sysname ACC-SW1
vlan batch 10 20 100
stp bpdu-protection
stp root secondary
dhcp enable
dhcp snooping enable
vlan 10
 dhcp snooping enable
 quit
ssh server compatible-ssh1x disable
interface Eth-Trunk1
 mode lacp-static
 port link-type trunk
 port trunk allow-pass vlan 10 20 100
 quit
interface GigabitEthernet0/0/1
 eth-trunk 1
 quit
interface GigabitEthernet0/0/3
 port link-type hybrid
 port hybrid pvid vlan 10
 port hybrid untagged vlan 10
 port hybrid tagged vlan 100
 voice-vlan 100 enable
 port-security enable
 port-security max-mac-num 2
 quit
return
"""


def test_medium_tier_end_to_end_rule_only():
    r = h2c(MEDIUM)
    for text in ("spanning-tree portfast bpduguard default", "spanning-tree vlan 10,20,100 root secondary",
                 "ip dhcp snooping", "ip dhcp snooping vlan 10", "ip ssh version 2"):
        assert has_cmd(r, text), text
    member = block(r, "interface GigabitEthernet0/0/1")
    assert member[1:3] == [" switchport mode trunk", " switchport trunk allowed vlan 10,20,100"]
    voice = block(r, "interface GigabitEthernet0/0/3")
    assert voice[:4] == ["interface GigabitEthernet0/0/3", " switchport mode access", " switchport access vlan 10",
                         " switchport voice vlan 100"]
    assert voice.index(" switchport mode access") < voice.index(" switchport port-security")
    assert not any(l.provenance is Provenance.UNCONVERTED for l in r.lines)
    assert len(comments_with(r, REASON_VOICE_HYBRID_ABSORBED)) == 2
