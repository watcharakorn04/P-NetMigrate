"""Final Rule Engine & Huawei AI prompt refinements (after commit 40e0c6a).

1. Cisco `aaa new-model` -> "ไม่ต้องใช้คำสั่งนี้" (VRP runs AAA by default; no `aaa-enable`).
2. OSPF `log-adjacency-changes [detail]` <-> `log-peer-change` at the `ospf <id>` view level
   (after every `area` view is closed, next to `default-route-advertise`; never `... enable`).
3. `logging trap <level>` <-> `info-center source default channel 2 log level <level>`
   (never `info-center loghost trap`).
4. Interface `ip helper-address <ip>` <-> `dhcp relay server-ip <ip>` + a comment advisory that
   `dhcp enable` is needed in system-view (never auto-added).
5. When SNMP configuration is translated, the comment advisory `# แนะนำ: snmp-agent ...` is
   written (never an auto-added `snmp-agent` command); HWTACACS prompt rules are kept.
"""

from __future__ import annotations

import re

import pytest

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, RenderedLine
from backend.core.parsers import parse_config
from backend.core.renderers.common import (
    ADVISORY_DHCP_RELAY,
    ADVISORY_SNMP_AGENT,
    WARN_DHCP_RELAY,
    WARN_OSPF_LOG_DETAIL,
    WARN_SNMP_AGENT,
)
from backend.core.renderers.huawei_vrp import advise_snmp_agent
from backend.core.rules.base import REASON_BAD_VALUE
from backend.core.rules.tier1_system import REASON_AAA_NEW_MODEL, REASON_SNMP_AGENT
from backend.core.rules.tier2_services import REASON_DHCP_SELECT_RELAY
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


def _reasons(result) -> dict[int, str]:
    return {i.line_no: i.reason for i in result.unconverted_items}


def _index(result, text: str) -> int:
    return [l.text for l in result.lines].index(text)


def _round_trip(src: str):
    first = parse_config(src, C).ir.intent()
    again = parse_config("\n".join(l.text for l in c2h(src).lines), H).ir.intent()
    return first, again


# =========================================================================== 1. aaa new-model


class TestAaaNewModel:
    def test_not_needed_with_reason(self):
        result = c2h("aaa new-model\n")
        line = next(l for l in result.lines if "aaa new-model" in l.text)
        assert line.provenance is Provenance.NOT_NEEDED and line.is_comment
        assert REASON_AAA_NEW_MODEL in line.text
        assert not any("aaa-enable" in t for t in commands(result))

    def test_never_sent_to_ai_or_deployed(self):
        result = convert("hostname SW1\naaa new-model\n", C, H, HYBRID, translator=NoAI())
        assert "aaa new-model" not in " ".join(_deploy(result))
        assert not any("aaa" in c for c in _deploy(result))

    def test_prompt_forbids_aaa_enable(self):
        assert "aaa new-model" in HUAWEI_PROMPT and "NEVER output 'aaa-enable'" in HUAWEI_PROMPT


# =========================================================================== 2. OSPF log-peer-change


class TestOspfLogPeerChange:
    SRC = (
        "router ospf 1\n"
        " router-id 1.1.1.1\n"
        " log-adjacency-changes\n"
        " network 10.0.0.0 0.0.0.255 area 0\n"
        " network 10.1.0.0 0.0.0.255 area 1\n"
        " default-information originate\n"
    )

    def test_mapped_at_ospf_view_level_after_areas(self):
        result = c2h(self.SRC)
        line = cmd(result, "log-peer-change")
        assert line.text == " log-peer-change" and line.provenance is Provenance.RULE
        out = [l.text for l in result.lines if not l.is_comment]
        start = out.index("ospf 1 router-id 1.1.1.1")
        view = out[start:out.index("quit", start) + 1]
        # every area closed with ` quit` before it, alongside default-route-advertise, then `quit`
        assert view[-3:] == [" default-route-advertise", " log-peer-change", "quit"]
        last_area_quit = max(i for i, t in enumerate(view) if t == " quit")
        assert view.index(" log-peer-change") > last_area_quit
        assert "  log-peer-change" not in view  # never nested inside an area

    def test_never_enable_keyword(self):
        result = c2h(self.SRC)
        assert not any("log-peer-change enable" in t for t in commands(result))

    def test_detail_variant_with_warning(self):
        result = c2h("router ospf 1\n log-adjacency-changes detail\n network 10.0.0.0 0.0.0.255 area 0\n")
        line = cmd(result, "log-peer-change")
        assert line.warning == WARN_OSPF_LOG_DETAIL
        assert not _reasons(result)

    def test_plain_variant_has_no_warning(self):
        assert cmd(c2h(self.SRC), "log-peer-change").warning is None

    def test_rules_only_no_ai(self):
        result = convert(self.SRC, C, H, HYBRID, translator=NoAI())
        assert "log-peer-change" in _deploy(result)

    def test_huawei_to_cisco(self):
        src = "ospf 1\n log-peer-change\n area 0.0.0.0\n  network 10.0.0.0 0.0.0.255\n quit\nquit\n"
        result = h2c(src)
        assert " log-adjacency-changes" in block(result, "router ospf 1")
        assert not _reasons(result)

    def test_round_trip_intent(self):
        first, again = _round_trip(self.SRC)
        assert first["ospf"] == again["ospf"] and first["ospf"]["log_adjacency_changes"] is True

    def test_prompt_rule(self):
        assert "' log-peer-change'" in HUAWEI_PROMPT and "NEVER write 'log-peer-change enable'" in HUAWEI_PROMPT


# =========================================================================== 3. logging trap


class TestLoggingTrap:
    @pytest.mark.parametrize(
        "cisco, huawei",
        [("warnings", "warning"), ("informational", "informational"), ("errors", "error"),
         ("notifications", "notification"), ("alerts", "alert"), ("debugging", "debugging"),
         ("4", "warning"), ("0", "emergencies"), ("7", "debugging")],
    )
    def test_level_mapping(self, cisco, huawei):
        result = c2h(f"logging trap {cisco}\n")
        line = cmd(result, f"info-center source default channel 2 log level {huawei}")
        assert line.provenance is Provenance.RULE
        assert not any("loghost trap" in t for t in commands(result))

    @pytest.mark.parametrize("bad", ["8", "verbose"])
    def test_invalid_level_unconverted(self, bad):
        assert _reasons(c2h(f"logging trap {bad}\n")) == {1: REASON_BAD_VALUE}

    def test_with_loghost_and_rules_only(self):
        result = convert("logging host 10.0.0.5\nlogging trap informational\n", C, H, HYBRID, translator=NoAI())
        assert _deploy(result) == ["info-center loghost 10.0.0.5",
                                   "info-center source default channel 2 log level informational"]

    @pytest.mark.parametrize("channel", ["2", "loghost"])
    def test_huawei_to_cisco(self, channel):
        result = h2c(f"info-center source default channel {channel} log level warning\n")
        assert has_cmd(result, "logging trap warnings") and not _reasons(result)

    def test_round_trip_intent(self):
        first, again = _round_trip("logging trap 3\n")
        assert first["logging_trap_level"] == again["logging_trap_level"] == 3

    def test_prompt_rule(self):
        assert "'info-center source default channel 2 log level <level>'" in HUAWEI_PROMPT
        assert "NEVER 'info-center loghost trap'" in HUAWEI_PROMPT


# =========================================================================== 4. DHCP relay


class TestDhcpRelay:
    SRC = (
        "interface Vlan10\n ip address 10.10.10.1 255.255.255.0\n ip helper-address 10.0.0.10\n"
        "interface Vlan20\n ip address 10.20.20.1 255.255.255.0\n ip helper-address 10.0.0.10\n"
        " ip helper-address 10.0.0.11\n"
    )

    def test_maps_to_dhcp_relay_server_ip(self):
        result = c2h(self.SRC)
        assert block(result, "interface Vlanif10") == [
            "interface Vlanif10", " ip address 10.10.10.1 255.255.255.0", " dhcp select relay",
            " dhcp relay server-ip 10.0.0.10"]
        assert block(result, "interface Vlanif20")[-3:] == [" dhcp select relay",
            " dhcp relay server-ip 10.0.0.10", " dhcp relay server-ip 10.0.0.11"]
        assert not any("helper" in t or "ip relay" in t for t in commands(result))

    def test_dhcp_enable_advisory_once_never_a_command(self):
        result = c2h(self.SRC)
        advisories = comments_with(result, ADVISORY_DHCP_RELAY)
        assert len(advisories) == 1
        assert advisories[0].provenance is Provenance.SYSTEM and advisories[0].warning == WARN_DHCP_RELAY
        assert advisories[0].text == f"# {ADVISORY_DHCP_RELAY}" and "dhcp enable" in advisories[0].text
        assert not has_cmd(result, "dhcp enable")
        assert "dhcp enable" not in _deploy(result)

    def test_rules_only_and_deploy(self):
        result = convert(self.SRC, C, H, HYBRID, translator=NoAI())
        assert _deploy(result).count("dhcp relay server-ip 10.0.0.10") == 2

    def test_huawei_to_cisco(self):
        result = h2c("interface Vlanif10\n dhcp select relay\n dhcp relay server-ip 10.0.0.10\nquit\n")
        assert has_cmd(result, "ip helper-address 10.0.0.10")
        line = next(l for l in result.lines if "dhcp select relay" in l.text)
        assert line.provenance is Provenance.NOT_NEEDED and REASON_DHCP_SELECT_RELAY in line.text

    def test_round_trip_intent(self):
        first, again = _round_trip(self.SRC)
        assert first["interfaces"] == again["interfaces"]

    def test_prompt_prefers_dhcp_relay_server_ip(self):
        assert "' dhcp relay server-ip <ip>'" in HUAWEI_PROMPT
        assert "Do NOT auto-add 'dhcp enable'" in HUAWEI_PROMPT


# =========================================================================== 5. snmp-agent advisory


class TestSnmpAgentAdvisory:
    def test_advisory_before_translated_snmp_command(self):
        result = c2h("hostname SW1\nsnmp-server location DC1\n")
        advisories = comments_with(result, ADVISORY_SNMP_AGENT)
        assert len(advisories) == 1
        adv = advisories[0]
        assert adv.text.startswith("# แนะนำ: snmp-agent") and adv.provenance is Provenance.SYSTEM
        assert adv.warning == WARN_SNMP_AGENT
        assert _index(result, adv.text) + 1 == _index(result, "snmp-agent sys-info location DC1")

    def test_never_auto_adds_snmp_agent_command(self):
        result = c2h("snmp-server location DC1\n")
        assert not has_cmd(result, "snmp-agent")
        assert _deploy(result) == ["snmp-agent sys-info location DC1"]

    def test_no_advisory_without_snmp(self):
        assert not comments_with(c2h("hostname SW1\n"), "snmp-agent")

    def test_stripped_community_alone_is_not_translated_snmp(self):
        result = c2h("snmp-server community S3cr3t RO\n")
        assert not comments_with(result, ADVISORY_SNMP_AGENT)
        assert "S3cr3t" not in "\n".join(l.text for l in result.lines)

    def test_ai_output_gets_advisory(self):
        answer = ["system-view", "sysname SW1", "snmp-agent sys-info contact NOC", "return"]
        result = convert("hostname SW1\nsnmp-server contact NOC\n", C, H, AI_ONLY, translator=WholeFile(answer))
        texts = [l.text for l in result.lines]
        adv = f"# {ADVISORY_SNMP_AGENT}"
        assert texts.count(adv) == 1 and texts.index(adv) + 1 == texts.index("snmp-agent sys-info contact NOC")

    def test_final_assembly_is_idempotent(self):
        lines = [RenderedLine(text=t, provenance=Provenance.RULE) for t in ("sysname A", "snmp-agent sys-info location X")]
        once = advise_snmp_agent(lines)
        assert advise_snmp_agent(once) == once and len(once) == 3

    def test_huawei_bare_snmp_agent_not_needed_for_cisco(self):
        result = h2c("snmp-agent\nsnmp-agent sys-info location DC1\n")
        line = next(l for l in result.lines if l.text.endswith("snmp-agent -- " + REASON_SNMP_AGENT))
        assert line.provenance is Provenance.NOT_NEEDED
        assert has_cmd(result, "snmp-server location DC1")

    def test_prompt_rules(self):
        assert "NEVER auto-add a bare 'snmp-agent'" in HUAWEI_PROMPT
        # HWTACACS rules are kept
        assert "'hwtacacs-server template <name>' is a system-view command" in HUAWEI_PROMPT
        assert "' hwtacacs-server authentication <ip>'" in HUAWEI_PROMPT


# =========================================================================== combined + i18n


def test_enterprise_snippet_rules_only_in_hybrid():
    src = (
        "aaa new-model\nhostname CORE1\nsnmp-server location DC1\nlogging host 10.0.0.5\nlogging trap warnings\n"
        "interface Vlan10\n ip address 10.10.10.1 255.255.255.0\n ip helper-address 10.0.0.10\n"
        "router ospf 1\n router-id 1.1.1.1\n log-adjacency-changes detail\n"
        " network 10.10.10.0 0.0.0.255 area 0\n default-information originate\n"
    )
    result = convert(src, C, H, HYBRID, translator=NoAI())
    deploy = _deploy(result)
    for text in ("log-peer-change", "info-center source default channel 2 log level warning",
                 "dhcp relay server-ip 10.0.0.10", "snmp-agent sys-info location DC1"):
        assert text in deploy, text
    for forbidden in ("aaa-enable", "dhcp enable", "snmp-agent", "info-center loghost trap", "log-peer-change enable"):
        assert forbidden not in deploy, forbidden


@pytest.mark.parametrize(
    "message",
    [REASON_AAA_NEW_MODEL, REASON_SNMP_AGENT, REASON_DHCP_SELECT_RELAY, WARN_DHCP_RELAY, WARN_SNMP_AGENT,
     WARN_OSPF_LOG_DETAIL],
)
def test_new_messages_have_english(message):
    english = translate_message(message, "en")
    assert english != message and not re.search("[฀-๿]", english)
    assert translate_message(message, "th") == message
