"""Audit fixes: interface context for unindented input, and honest NOT_NEEDED labels.

1. `_build_tree` (backend/core/parsers/common.py): hand-typed / flattened configs often write the
   interface sub-commands at column 0 (the device still is in interface mode, as a pasted script
   would be). Those lines must stay inside their `interface` / `interface range` / `port-group`
   block instead of becoming orphan top-level lines without interface context (which hybrid would
   then send to AI as fragments). Global commands, comment separators, another sub-mode header and
   the exit word still end the interface context. Indented blocks are unchanged.
2. `"ไม่ต้องใช้คำสั่งนี้"` (NOT_NEEDED) is only for commands made redundant by a target default.
   Per-port BPDU guard (C->H) and Huawei per-VLAN IP Source Guard (H->C) lose a security function
   on the target, so they are intentional `"แปลงไม่ได้"`: pre-scan does not count them as covered,
   and hybrid still never auto-sends them to AI.
"""

from __future__ import annotations

import pytest

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance
from backend.core.parsers import parse_config
from backend.core.prescan import prescan_config
from backend.core.rules.base import REASON_ORPHAN, LineKind, auto_ai_eligible
from backend.core.rules.tier1_vlan import REASON_BPDUGUARD_INTERFACE, REASON_IPSG_VLAN
from backend.i18n import translate_message
from backend.services.ai_translator import AIItem
from tests.helpers import C, H, block, c2h, cmd, commands, h2c, has_cmd

HYBRID = ConversionMode.HYBRID


class FakeAI:
    def __init__(self, answer=None):
        self.answer = list(answer or ["!"])
        self.sent: list[str] = []
        self.parents: list[str | None] = []

    def translate_items(self, items: list[AIItem], source, target):
        self.sent += [l.strip() for i in items for l in i.lines]
        self.parents += [i.parent_source for i in items]
        return {i.id: list(self.answer) for i in items}

    def translate_config(self, text, source, target):
        return []


def _statuses(text, vendor):
    return parse_config(text, vendor).line_status


# =========================================================================== 1. interface context


CISCO_FLAT = """hostname SW1
interface GigabitEthernet0/1
description USER-PORT
switchport mode access
switchport access vlan 10
spanning-tree portfast
no shutdown
exit
interface Vlan10
ip address 10.0.10.1 255.255.255.0
exit
ip route 0.0.0.0 0.0.0.0 10.0.0.1
"""

HUAWEI_FLAT = """sysname SW1
interface GigabitEthernet0/0/1
description USER-PORT
port link-type access
port default vlan 10
stp edged-port enable
undo shutdown
quit
interface Vlanif10
ip address 10.0.10.1 255.255.255.0
quit
ip route-static 0.0.0.0 0.0.0.0 10.0.0.1
"""


class TestUnindentedInterfaceContext:
    def test_cisco_flat_children_stay_in_interface(self):
        r = c2h(CISCO_FLAT)
        assert not r.unconverted_items, r.annotated_text
        assert block(r, "interface GigabitEthernet0/1") == [
            "interface GigabitEthernet0/1",
            " description USER-PORT",
            " port link-type access",
            " port default vlan 10",
            " stp edged-port enable",
            " undo shutdown",
        ]
        assert block(r, "interface Vlanif10") == ["interface Vlanif10", " ip address 10.0.10.1 255.255.255.0"]
        assert cmd(r, "ip route-static 0.0.0.0 0.0.0.0 10.0.0.1").provenance is Provenance.RULE
        assert cmd(r, "sysname SW1").provenance is Provenance.RULE

    def test_huawei_flat_children_stay_in_interface(self):
        r = h2c(HUAWEI_FLAT)
        assert not r.unconverted_items, r.annotated_text
        gi = block(r, "interface GigabitEthernet0/0/1")
        assert " description USER-PORT" in gi
        assert " switchport mode access" in gi
        assert " switchport access vlan 10" in gi
        assert " no shutdown" in gi
        assert " ip address 10.0.10.1 255.255.255.0" in block(r, "interface Vlan10")
        assert cmd(r, "ip route 0.0.0.0 0.0.0.0 10.0.0.1").provenance is Provenance.RULE

    def test_no_orphan_or_no_rule_lines(self):
        for text, vendor in ((CISCO_FLAT, C), (HUAWEI_FLAT, H)):
            statuses = _statuses(text, vendor)
            assert all(s.kind is not LineKind.UNCONVERTED for s in statuses.values()), statuses

    def test_hybrid_sends_nothing_for_flat_interfaces(self):
        for text, src, dst in ((CISCO_FLAT, C, H), (HUAWEI_FLAT, H, C)):
            fake = FakeAI()
            r = convert(text, src, dst, HYBRID, translator=fake)
            assert fake.sent == [], fake.sent
            assert not any(l.provenance is Provenance.AI for l in r.lines)

    def test_prescan_full_coverage_for_flat_interfaces(self):
        assert prescan_config(CISCO_FLAT, C, H).coverage_percent == 100.0
        assert prescan_config(HUAWEI_FLAT, H, C).coverage_percent == 100.0

    def test_flat_unknown_child_sent_with_interface_context(self):
        """An unconverted flat child is a child of its interface, so hybrid sends it in context."""
        fake = FakeAI([" !"])
        src = "interface GigabitEthernet0/1\nswitchport mode access\nmls qos trust dscp\nexit\n"
        convert(src, C, H, HYBRID, translator=fake)
        assert fake.sent == ["mls qos trust dscp"]
        assert fake.parents == ["interface GigabitEthernet0/1"]  # context, not an orphan fragment
        statuses = _statuses(src, C)
        assert statuses[3].reason != REASON_ORPHAN

    def test_global_command_ends_flat_interface(self):
        src = "interface GigabitEthernet0/1\nswitchport mode access\nhostname SW1\nntp server 10.0.0.5\n"
        r = c2h(src)
        assert cmd(r, "sysname SW1").text == "sysname SW1"  # top level
        assert cmd(r, "ntp-service unicast-server 10.0.0.5").text == "ntp-service unicast-server 10.0.0.5"
        assert block(r, "interface GigabitEthernet0/1") == [
            "interface GigabitEthernet0/1", " port link-type access"]

    def test_comment_separator_ends_flat_interface(self):
        """`!` / `#` separators close the flat context: a later ambiguous line is never adopted."""
        src = "interface GigabitEthernet0/1\nswitchport mode access\n!\ndescription STRAY\n"
        statuses = _statuses(src, C)
        assert statuses[2].kind is LineKind.RULE
        assert statuses[4].kind is LineKind.UNCONVERTED  # stays a top-level line, not inside the interface

    def test_next_interface_header_starts_new_block(self):
        src = ("interface GigabitEthernet0/1\nswitchport mode access\n"
               "interface GigabitEthernet0/2\nswitchport mode trunk\nswitchport trunk allowed vlan 10,20\n")
        r = c2h(src)
        assert block(r, "interface GigabitEthernet0/1") == ["interface GigabitEthernet0/1", " port link-type access"]
        g2 = block(r, "interface GigabitEthernet0/2")
        assert " port link-type trunk" in g2 and " port trunk allow-pass vlan 10 20" in g2

    def test_flat_interface_range_and_port_group(self):
        r = c2h("interface range GigabitEthernet0/1 - 4\nswitchport mode access\nswitchport access vlan 10\n")
        assert not r.unconverted_items, r.annotated_text
        r = h2c("port-group group-member GigabitEthernet0/0/1 to GigabitEthernet0/0/4\n"
                "port link-type access\nport default vlan 10\nquit\n")
        assert not r.unconverted_items, r.annotated_text
        assert has_cmd(r, "switchport access vlan 10")

    def test_loosely_indented_trailing_child_kept(self):
        """Indented children followed by a column-0 interface sub-command (mixed paste)."""
        src = "interface GigabitEthernet0/1\n description UPLINK\nswitchport mode trunk\n no shutdown\nexit\n"
        r = c2h(src)
        assert not r.unconverted_items, r.annotated_text
        gi = block(r, "interface GigabitEthernet0/1")
        assert " description UPLINK" in gi and " port link-type trunk" in gi and " undo shutdown" in gi

    def test_no_prefixed_global_not_adopted(self):
        src = "interface GigabitEthernet0/1\nswitchport mode access\nno ip domain-lookup\n"
        statuses = _statuses(src, C)
        assert statuses[3].kind is LineKind.NOT_NEEDED  # global rule still handles it

    def test_indented_input_unchanged(self):
        indented = "interface GigabitEthernet0/1\n description X\n switchport mode access\nexit\nhostname A\n"
        flat = "interface GigabitEthernet0/1\ndescription X\nswitchport mode access\nexit\nhostname A\n"
        assert commands(c2h(indented)) == commands(c2h(flat))


# =========================================================================== 2. honest NOT_NEEDED


class TestNotNeededReclassified:
    BPDU = "interface GigabitEthernet0/5\n spanning-tree portfast\n spanning-tree bpduguard enable\n"
    IPSG = "vlan 20\n ip source check user-bind enable\nquit\n"

    def test_bpduguard_interface_is_intentional_unconverted(self):
        status = _statuses(self.BPDU, C)[3]
        assert status.kind is LineKind.UNCONVERTED
        assert status.reason == REASON_BPDUGUARD_INTERFACE
        assert not auto_ai_eligible(status.reason)
        r = c2h(self.BPDU)
        notes = [l for l in r.lines if l.is_comment and "spanning-tree bpduguard enable" in l.text]
        assert notes and all(n.provenance is Provenance.UNCONVERTED for n in notes)
        assert not any(l.provenance is Provenance.NOT_NEEDED for l in r.lines)

    def test_ipsg_vlan_is_intentional_unconverted(self):
        status = _statuses(self.IPSG, H)[2]
        assert status.kind is LineKind.UNCONVERTED
        assert status.reason == REASON_IPSG_VLAN
        assert not auto_ai_eligible(status.reason)
        r = h2c(self.IPSG)
        notes = [l for l in r.lines if l.is_comment and "ip source check" in l.text]
        assert notes and all(n.provenance is Provenance.UNCONVERTED for n in notes)

    @pytest.mark.parametrize("src,source,target,line_no", [(BPDU, C, H, 3), (IPSG, H, C, 2)])
    def test_prescan_does_not_count_as_covered(self, src, source, target, line_no):
        report = prescan_config(src, source, target)
        assert report.coverage_percent < 100.0
        assert line_no in [i.line_no for i in report.unsupported_items]

    @pytest.mark.parametrize("src,source,target", [(BPDU, C, H), (IPSG, H, C)])
    def test_hybrid_never_auto_sends(self, src, source, target):
        fake = FakeAI()
        convert(src, source, target, HYBRID, translator=fake)
        assert fake.sent == []

    @pytest.mark.parametrize("reason", [REASON_BPDUGUARD_INTERFACE, REASON_IPSG_VLAN])
    def test_english_translation(self, reason):
        english = translate_message(reason, "en")
        assert english.startswith("Intentionally not converted")
        assert not any("฀" <= ch <= "๿" for ch in english)

    def test_true_defaults_stay_not_needed(self):
        status = _statuses("interface GigabitEthernet0/1\n switchport trunk encapsulation dot1q\n", C)[2]
        assert status.kind is LineKind.NOT_NEEDED
        status = _statuses("interface GigabitEthernet0/1\n switchport nonegotiate\n", C)[2]
        assert status.kind is LineKind.NOT_NEEDED
