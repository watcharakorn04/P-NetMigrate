"""SNMPv3 rule-engine and post-processor polish (after commit b88a503).

1. Huawei `snmp-agent sys-info version v3` (and v1/v2c/all) -> "ไม่ต้องใช้คำสั่งนี้" for Cisco; a bare
   `snmp-server engineID local` (no hex engine ID) never reaches the Cisco output as a command.
2. Huawei `snmp-agent group v3 ...` keeps read-view / write-view / notify-view / acl, rendered as one
   deterministic `snmp-server group <g> v3 priv|auth|noauth [read] [write] [notify] [access]` line.
"""

from __future__ import annotations

import pytest

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, RenderedLine
from backend.core.renderers.cisco_iosxe import normalize_huawei_leaks
from backend.core.renderers.common import WARN_CISCO_SNMP_ENGINE_ID, WARN_SNMPV3_USER_MANUAL
from backend.core.rules.tier1_system import REASON_SNMP_SYS_INFO_VERSION
from backend.core.rules.tier2_services import REASON_SNMP_ACL_ADVANCED
from backend.core.rules.tier3_bgp_acl import REASON_ACL_BINDING_DROPPED
from backend.i18n import translate_message
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, cmd, commands, has_cmd, h2c

CISCO_PROMPT = _system_prompt(H, C)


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


def _plan_lines(r) -> list[dict]:
    return [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in r.lines]


def _status(r, needle: str) -> RenderedLine:
    found = [l for l in r.lines if needle in l.text]
    assert found, r.annotated_text
    return found[0]


# ----------------------------------------------------------------------------- 1. sys-info version

class TestSysInfoVersion:
    @pytest.mark.parametrize("line", [
        "snmp-agent sys-info version v3",
        "snmp-agent sys-info version v2c",
        "snmp-agent sys-info version v1",
        "snmp-agent sys-info version all",
        "snmp-agent sys-info version v2c v3",
    ])
    def test_not_needed(self, line):
        r = h2c(f"sysname SW1\nsnmp-agent\n{line}\n")
        flagged = _status(r, line)
        assert flagged.provenance is Provenance.NOT_NEEDED
        assert flagged.is_comment
        assert REASON_SNMP_SYS_INFO_VERSION in flagged.text
        assert not any("engineID" in l for l in commands(r))

    def test_location_still_converted(self):
        r = h2c("snmp-agent sys-info location DC1\nsnmp-agent sys-info version v3\n")
        assert cmd(r, "snmp-server location DC1").provenance is Provenance.RULE

    def test_hybrid_never_sends_to_ai(self):
        fake = FakeTranslator(["snmp-server engineID local"])
        r = convert("sysname SW1\nsnmp-agent sys-info version v3\n", H, C,
                    mode=ConversionMode.HYBRID, translator=fake)
        assert fake.calls == 0
        assert not has_cmd(r, "snmp-server engineID local")

    def test_reason_bilingual(self):
        assert "snmp-server group" in REASON_SNMP_SYS_INFO_VERSION
        assert "% Incomplete command" in REASON_SNMP_SYS_INFO_VERSION
        en = translate_message(REASON_SNMP_SYS_INFO_VERSION, "en")
        assert en != REASON_SNMP_SYS_INFO_VERSION
        assert "engine ID" in en and "snmp-server engineID local" in en

    def test_prompt_forbids_bare_engine_id(self):
        assert "snmp-server engineID local" in CISCO_PROMPT
        assert "sys-info version" in CISCO_PROMPT


class TestBareEngineIdGuard:
    def _rl(self, text: str, prov: Provenance = Provenance.AI) -> RenderedLine:
        return RenderedLine(text=text, provenance=prov)

    @pytest.mark.parametrize("text", [
        "snmp-server engineID local",
        "snmp-server engineid local",
        "snmp-server engineID local auto",
        "snmp-server engineID local 12345",
    ])
    def test_flagged(self, text):
        out = normalize_huawei_leaks([self._rl(text)])
        assert len(out) == 1 and out[0].is_comment
        assert out[0].warning == WARN_CISCO_SNMP_ENGINE_ID
        assert out[0].provenance is Provenance.AI

    def test_hex_engine_id_kept(self):
        text = "snmp-server engineID local 800000090300AABBCCDDEEFF"
        out = normalize_huawei_leaks([self._rl(text)])
        assert out[0].text == text and not out[0].is_comment

    def test_ai_only_end_to_end(self):
        fake = FakeTranslator(["hostname SW1", "snmp-server engineID local",
                               "snmp-server group ADMIN v3 priv", "end"])
        r = convert("sysname SW1\nsnmp-agent sys-info version v3\nsnmp-agent group v3 ADMIN privacy\n",
                    H, C, mode=ConversionMode.AI_ONLY, translator=fake)
        assert not has_cmd(r, "snmp-server engineID local")
        assert WARN_CISCO_SNMP_ENGINE_ID in r.warnings
        plan = build_plan(_plan_lines(r), C)
        assert not any("engineID" in c for c in plan.commands)

    def test_warning_bilingual(self):
        en = translate_message(WARN_CISCO_SNMP_ENGINE_ID, "en")
        assert en != WARN_CISCO_SNMP_ENGINE_ID and "Incomplete command" in en


# ----------------------------------------------------------------------------- 2. snmp-agent group v3

ACL_2001 = "acl number 2001\n rule 5 permit source 10.0.0.0 0.0.0.255\n#\n"


class TestSnmpGroupV3:
    def test_full_group_line(self):
        r = h2c(ACL_2001 + "snmp-agent mib-view included NMS iso\n"
                "snmp-agent group v3 ADMIN privacy read-view NMS write-view NMS notify-view NMS acl 2001\n")
        line = cmd(r, "snmp-server group ADMIN v3 priv read NMS write NMS notify NMS access 2")
        assert line.provenance is Provenance.RULE
        assert sum(l.startswith("snmp-server group") for l in commands(r)) == 1

    @pytest.mark.parametrize("src,expected", [
        ("snmp-agent group v3 G1 privacy", "snmp-server group G1 v3 priv"),
        ("snmp-agent group v3 G2 authentication read-view RV", "snmp-server group G2 v3 auth read RV"),
        ("snmp-agent group v3 G3", "snmp-server group G3 v3 noauth"),
        ("snmp-agent group v3 G4 noauthentication notify-view NV", "snmp-server group G4 v3 noauth notify NV"),
        ("snmp-agent group v3 G5 privacy write-view WV", "snmp-server group G5 v3 priv write WV"),
        ("snmp-agent group v3 G6 privacy acl name SNMP-MGR", "snmp-server group G6 v3 priv access SNMP-MGR"),
    ])
    def test_variants(self, src, expected):
        r = h2c(src + "\n")
        assert cmd(r, expected).provenance is Provenance.RULE

    def test_acl_rendered_before_group(self):
        r = h2c("snmp-agent group v3 ADMIN privacy read-view NMS acl 2001\n" + ACL_2001)
        out = commands(r)
        assert out.index("ip access-list standard 2") < out.index("snmp-server group ADMIN v3 priv read NMS access 2")

    def test_hybrid_does_not_call_ai_or_duplicate(self):
        fake = FakeTranslator(["snmp-server group ADMIN v3 priv"])
        r = convert(ACL_2001 + "snmp-agent group v3 ADMIN privacy read-view NMS write-view NMS acl 2001\n",
                    H, C, mode=ConversionMode.HYBRID, translator=fake)
        assert fake.calls == 0
        groups = [l for l in commands(r) if l.startswith("snmp-server group")]
        assert groups == ["snmp-server group ADMIN v3 priv read NMS write NMS access 2"]

    def test_orphan_user_advisory_still_written(self):
        r = h2c("snmp-agent group v3 ADMIN privacy read-view NMS\n")
        assert WARN_SNMPV3_USER_MANUAL in r.warnings

    def test_deployable(self):
        r = h2c(ACL_2001 + "snmp-agent group v3 ADMIN privacy read-view NMS acl 2001\n")
        plan = build_plan(_plan_lines(r), C)
        assert "snmp-server group ADMIN v3 priv read NMS access 2" in plan.commands

    def test_advanced_acl_intentionally_unconverted(self):
        r = h2c("snmp-agent group v3 ADMIN privacy acl 3001\n")
        flagged = _status(r, "snmp-agent group v3 ADMIN")
        assert flagged.provenance is Provenance.UNCONVERTED
        assert REASON_SNMP_ACL_ADVANCED in flagged.text
        assert not any(l.startswith("snmp-server group") for l in commands(r))
        assert translate_message(REASON_SNMP_ACL_ADVANCED, "en") != REASON_SNMP_ACL_ADVANCED

    def test_acl_range_gap_unconverted(self):
        r = h2c("snmp-agent group v3 ADMIN privacy acl 2900\n")
        assert _status(r, "snmp-agent group v3 ADMIN").provenance is Provenance.UNCONVERTED

    def test_unknown_clause_unconverted(self):
        r = h2c("snmp-agent group v3 ADMIN privacy read-view NMS context X\n")
        assert _status(r, "snmp-agent group v3 ADMIN").provenance is Provenance.UNCONVERTED
        assert not any(l.startswith("snmp-server group") for l in commands(r))

    def test_rejected_acl_drops_group(self):
        src = ("acl number 2001\n rule 5 permit source 10.0.0.0 0.0.0.255 time-range WORK\n#\n"
               "snmp-agent group v3 ADMIN privacy acl 2001\n")
        r = h2c(src)
        flagged = _status(r, "snmp-agent group v3 ADMIN")
        assert flagged.provenance is Provenance.UNCONVERTED
        assert REASON_ACL_BINDING_DROPPED in flagged.text
        assert not any(l.startswith("snmp-server group") for l in commands(r))
