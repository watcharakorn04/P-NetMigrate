"""VRP semantic & syntax refinements (after commit 9039690).

1. STP root conflict: Huawei `stp mode rstp` is a single instance, so when the Cisco source has
   both `root primary` and `root secondary`, only `stp root primary` is emitted (whatever the
   source order); every secondary line is intentionally "แปลงไม่ได้" (MSTP needed). Prompt rule too.
2. ACL `any` is implicit on Huawei (never `source any` / `destination any`); SNMP views
   `snmp-server view <n> <oid> included|excluded` <-> `snmp-agent mib-view included|excluded <n> <oid>`;
   SNMPv3 group ACL must be numeric. Prompt rules + rule engine.
3. DHCP snooping trust: `ip dhcp snooping trust` <-> `dhcp snooping trusted`,
   `no ip dhcp snooping trust` <-> `undo dhcp snooping trusted`, global `ip dhcp snooping` <->
   `dhcp snooping enable`; prompt makes `dhcp snooping trusted` mandatory. No auto-fill.
"""

from __future__ import annotations

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance
from backend.core.parsers import parse_config
from backend.core.prescan import prescan_config
from backend.core.rules.base import auto_ai_eligible
from backend.core.rules.tier2_services import REASON_STP_ROOT_CONFLICT
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, c2h, cmd, commands, has_cmd, h2c

HUAWEI_PROMPT = _system_prompt(C, H)
CISCO_PROMPT = _system_prompt(H, C)


def _deploy(result) -> list[str]:
    lines = [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in result.lines]
    return [c.strip() for c in build_plan(lines, result.target_vendor).commands]


def _reasons(result) -> dict[int, str]:
    return {i.line_no: i.reason for i in result.unconverted_items}


class NoAI:
    """Hybrid translator that fails the test if the rules leave anything for AI."""

    def translate_items(self, items, source, target):  # pragma: no cover
        raise AssertionError(f"rules should cover every line, AI got {[i.lines for i in items]}")


# =========================================================================== 1. STP root conflict


class TestStpRootConflictRules:
    def test_primary_then_secondary_keeps_primary(self):
        result = c2h("spanning-tree vlan 10 root primary\nspanning-tree vlan 20 root secondary\n")
        assert has_cmd(result, "stp root primary")
        assert not has_cmd(result, "stp root secondary")
        assert _reasons(result) == {2: REASON_STP_ROOT_CONFLICT}

    def test_secondary_then_primary_keeps_primary(self):
        result = c2h(
            "spanning-tree vlan 20 root secondary\n"
            "spanning-tree vlan 10 root primary\n"
            "spanning-tree vlan 30 root secondary\n"
        )
        assert commands(result).count("stp root primary") == 1
        assert not has_cmd(result, "stp root secondary")
        assert cmd(result, "stp root primary").provenance is Provenance.RULE
        assert _reasons(result) == {1: REASON_STP_ROOT_CONFLICT, 3: REASON_STP_ROOT_CONFLICT}

    def test_conflict_is_intentional_never_auto_ai(self):
        assert not auto_ai_eligible(REASON_STP_ROOT_CONFLICT)
        assert "stp mode mstp" in REASON_STP_ROOT_CONFLICT

    def test_hybrid_does_not_send_demoted_secondary_to_ai(self):
        src = "spanning-tree vlan 20 root secondary\nspanning-tree vlan 10 root primary\n"
        result = convert(src, C, H, ConversionMode.HYBRID, ai_available=True, translator=NoAI())
        assert has_cmd(result, "stp root primary") and not has_cmd(result, "stp root secondary")

    def test_deploy_pushes_primary_only(self):
        plan = _deploy(c2h("spanning-tree vlan 20 root secondary\nspanning-tree vlan 10 root primary\n"))
        assert "stp root primary" in plan
        assert "stp root secondary" not in plan

    def test_ir_keeps_primary_vlans_only(self):
        ir = parse_config("spanning-tree vlan 20 root secondary\nspanning-tree vlan 10 root primary\n", C).ir
        assert ir.stp_root == "primary"
        assert ir.stp_root_vlans == [10]

    def test_single_secondary_still_converts(self):
        assert cmd(c2h("spanning-tree vlan 1-4094 root secondary\n"), "stp root secondary").provenance is Provenance.RULE


class TestStpRootConflictPrompt:
    def test_prompt_forbids_secondary_after_primary(self):
        assert "emit ONLY 'stp root primary' and NEVER emit 'stp root secondary'" in HUAWEI_PROMPT
        assert "overwrites the primary root role" in HUAWEI_PROMPT
        assert "stp mode mstp is required for per-VLAN root" in HUAWEI_PROMPT

    def test_cisco_prompt_unchanged(self):
        assert "stp mode mstp" not in CISCO_PROMPT


# =========================================================================== 2. ACL any + SNMP


class TestAclAnyImplicit:
    def test_prompt_rule(self):
        assert "NEVER write 'source any' or 'destination any'" in HUAWEI_PROMPT
        assert "'permit ip any any' -> 'rule permit ip'" in HUAWEI_PROMPT
        assert ("'permit tcp 10.10.99.0 0.0.0.255 any eq 22' -> 'rule permit tcp source 10.10.99.0 0.0.0.255 "
                "destination-port eq 22'") in HUAWEI_PROMPT

    def test_rule_engine_omits_any(self):
        result = c2h(
            "ip access-list extended MGMT\n"
            " permit tcp 10.10.99.0 0.0.0.255 any eq 22\n"
            " permit ip any any\n"
        )
        assert has_cmd(result, "rule 5 permit tcp source 10.10.99.0 0.0.0.255 destination-port eq 22")
        assert has_cmd(result, "rule 10 permit ip")
        assert not any(" any" in c for c in commands(result))


class TestSnmpViewRules:
    def test_cisco_to_huawei_included(self):
        line = cmd(c2h("snmp-server view V3VIEW iso included\n"), "snmp-agent mib-view included V3VIEW iso")
        assert line.provenance is Provenance.RULE

    def test_cisco_to_huawei_numeric_oid_and_excluded(self):
        result = c2h("snmp-server view V3VIEW 1.3.6.1 included\nsnmp-server view V3VIEW 1.3.6.1.6.3 excluded\n")
        assert has_cmd(result, "snmp-agent mib-view included V3VIEW 1.3.6.1")
        assert has_cmd(result, "snmp-agent mib-view excluded V3VIEW 1.3.6.1.6.3")
        # never without the `mib-view` keyword
        assert not any(c.startswith("snmp-agent included") for c in commands(result))

    def test_huawei_to_cisco(self):
        result = h2c("snmp-agent mib-view included V3VIEW 1.3.6.1\nsnmp-agent mib-view excluded V3VIEW 1.3.6.1.6.3\n")
        assert cmd(result, "snmp-server view V3VIEW 1.3.6.1 included").provenance is Provenance.RULE
        assert has_cmd(result, "snmp-server view V3VIEW 1.3.6.1.6.3 excluded")

    def test_source_order_kept(self):
        result = c2h("snmp-server view B 1.3.6.1.2 included\nsnmp-server view A 1.3.6.1.4 included\n")
        cmds = commands(result)
        assert cmds.index("snmp-agent mib-view included B 1.3.6.1.2") < cmds.index("snmp-agent mib-view included A 1.3.6.1.4")

    def test_wildcard_oid_not_converted_by_rules(self):
        result = c2h("snmp-server view W 1.3.*.1 included\n")
        assert not any(c.startswith("snmp-agent mib-view") for c in commands(result))
        assert 1 in _reasons(result)

    def test_snmp_agent_advisory_written(self):
        result = c2h("snmp-server view V3VIEW iso included\n")
        assert any(l.is_comment and "snmp-agent" in l.text for l in result.lines)
        assert "snmp-agent" not in _deploy(result)  # never the bare command

    def test_deployable(self):
        assert "snmp-agent mib-view included V3VIEW iso" in _deploy(c2h("snmp-server view V3VIEW iso included\n"))

    def test_round_trip_ir(self):
        src = "snmp-server view V3VIEW iso included\nsnmp-server view V3VIEW 1.3.6.1.6.3 excluded\n"
        original = parse_config(src, C).ir
        back = parse_config(c2h(src).text, H).ir
        assert back.intent() == original.intent()
        assert [(v.name, v.oid, v.included) for v in original.snmp_views] == [
            ("V3VIEW", "iso", True), ("V3VIEW", "1.3.6.1.6.3", False)]

    def test_prescan_counts_snmp_view_as_supported(self):
        report = prescan_config("snmp-server view V3VIEW iso included\n", C, H)
        assert report.unsupported_lines == 0


class TestSnmpPromptRules:
    def test_mib_view_keyword(self):
        assert "'snmp-agent mib-view included|excluded <name> <oid>'" in HUAWEI_PROMPT
        assert "snmp-agent mib-view included <view_name> <oid>" in HUAWEI_PROMPT
        assert "NEVER omit the 'mib-view' keyword" in HUAWEI_PROMPT

    def test_snmpv3_group_numeric_acl(self):
        assert "'snmp-agent group v3 ... acl <num>'" in HUAWEI_PROMPT
        assert "3000-3999" in HUAWEI_PROMPT
        assert "NEVER a named ACL string" in HUAWEI_PROMPT


# =========================================================================== 3. DHCP snooping trust


class TestDhcpSnoopingTrustRules:
    def test_trust_both_directions(self):
        assert cmd(c2h("interface GigabitEthernet0/0/1\n ip dhcp snooping trust\n"),
                   "dhcp snooping trusted").provenance is Provenance.RULE
        assert cmd(h2c("interface GigabitEthernet0/0/1\n dhcp snooping trusted\n"),
                   "ip dhcp snooping trust").provenance is Provenance.RULE

    def test_negated_trust_both_directions(self):
        result = c2h("interface GigabitEthernet0/0/2\n no ip dhcp snooping trust\n")
        assert cmd(result, "undo dhcp snooping trusted").provenance is Provenance.RULE
        assert not has_cmd(result, "dhcp snooping trusted")
        back = h2c("interface GigabitEthernet0/0/2\n undo dhcp snooping trusted\n")
        assert cmd(back, "no ip dhcp snooping trust").provenance is Provenance.RULE
        assert not has_cmd(back, "ip dhcp snooping trust")

    def test_global_enable_both_directions(self):
        assert cmd(c2h("ip dhcp snooping\n"), "dhcp snooping enable").provenance is Provenance.RULE
        assert cmd(h2c("dhcp snooping enable\n"), "ip dhcp snooping").provenance is Provenance.RULE

    def test_uplink_trust_full_file_no_ai_and_ordered(self):
        src = (
            "ip dhcp snooping\n"
            "ip dhcp snooping vlan 10\n"
            "interface GigabitEthernet0/0/24\n"
            " switchport mode trunk\n"
            " switchport trunk allowed vlan 10\n"
            " ip dhcp snooping trust\n"
            "interface GigabitEthernet0/0/1\n"
            " no ip dhcp snooping trust\n"
        )
        result = convert(src, C, H, ConversionMode.HYBRID, ai_available=True, translator=NoAI())
        cmds = [c.strip() for c in commands(result)]
        assert cmds.index("dhcp snooping enable") < cmds.index("dhcp snooping trusted")
        assert "undo dhcp snooping trusted" in cmds
        plan = _deploy(result)
        assert "dhcp snooping trusted" in plan and "undo dhcp snooping trusted" in plan

    def test_no_auto_fill(self):
        result = c2h("ip dhcp snooping\ninterface GigabitEthernet0/0/24\n ip dhcp snooping trust\n")
        plan = _deploy(result)
        for forbidden in ("dhcp enable", "stelnet server enable", "save", "save force"):
            assert forbidden not in plan

    def test_round_trip_ir_negated(self):
        src = "interface GigabitEthernet0/0/1\n ip dhcp snooping trust\ninterface GigabitEthernet0/0/2\n no ip dhcp snooping trust\n"
        original = parse_config(src, C).ir
        back = parse_config(c2h(src).text, H).ir
        assert back.intent() == original.intent()


class TestDhcpSnoopingTrustPrompt:
    def test_trust_mandatory(self):
        assert "'ip dhcp snooping trust' MUST contain ' dhcp snooping trusted'" in HUAWEI_PROMPT
        assert "Offer/ACK" in HUAWEI_PROMPT
        assert "'no ip dhcp snooping trust' -> ' undo dhcp snooping trusted'" in HUAWEI_PROMPT
        assert "'ip dhcp snooping' -> 'dhcp snooping enable'" in HUAWEI_PROMPT

    def test_no_auto_fill_policy_kept(self):
        assert "Do NOT auto-add 'stelnet server enable' or 'save'" in HUAWEI_PROMPT
        assert "NEVER invent or auto-add 'stelnet server enable'" in HUAWEI_PROMPT
