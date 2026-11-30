"""Lightweight Huawei `ai_only` safeguards (after commit 7511e73).

1. Huawei AI prompt: ACL ports use `destination-port eq` / `source-port eq` (never bare
   `destination eq`), VTY `access-class <acl> in` is kept as `acl <num> inbound`, and
   `storm-control action` only accepts `block` / `normal` (never `protect`).
2. Final assembly `huawei_vrp.guard_invalid_ipv4`: any emitted command with an IPv4 octet
   above 255 (LLM typo such as `255.255.255.3255`) becomes a review comment and is never deployed.
"""

from __future__ import annotations

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, RenderedLine
from backend.core.renderers.common import WARN_INVALID_IPV4
from backend.core.renderers.huawei_vrp import guard_invalid_ipv4, has_invalid_ipv4
from backend.i18n import translate_message
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, c2h, comments_with, has_cmd

AI_ONLY = ConversionMode.AI_ONLY
HUAWEI_PROMPT = _system_prompt(C, H)


class WholeFile:
    """ai_only translator returning a fixed Huawei answer."""

    def __init__(self, answer: list[str]):
        self.answer = answer

    def translate_config(self, text, source, target):
        return list(self.answer)


def _deploy(result) -> list[str]:
    lines = [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in result.lines]
    return [c.strip() for c in build_plan(lines, result.target_vendor).commands]


def _lines(texts, provenance=Provenance.AI):
    return [RenderedLine(text=t, provenance=provenance) for t in texts]


# =========================================================================== 1. prompt rules


class TestPromptRules:
    def test_acl_port_keywords(self):
        assert "destination-port eq <port>" in HUAWEI_PROMPT
        assert "source-port eq <port>" in HUAWEI_PROMPT
        assert "NEVER write bare 'destination eq <port>'" in HUAWEI_PROMPT

    def test_vty_access_class_preserved(self):
        assert "'access-class <acl> in'" in HUAWEI_PROMPT
        assert "acl <huawei_acl_number> inbound" in HUAWEI_PROMPT
        assert "NEVER omit a VTY ACL binding" in HUAWEI_PROMPT

    def test_storm_control_action(self):
        assert "ONLY accepts 'block' or 'normal'" in HUAWEI_PROMPT
        assert "NEVER emit 'storm-control action protect'" in HUAWEI_PROMPT

    def test_ipv4_octets(self):
        assert "every octet MUST be 0-255" in HUAWEI_PROMPT

    def test_cisco_prompt_unchanged(self):
        assert "destination-port eq" not in _system_prompt(H, C)


# =========================================================================== 2. IPv4 octet guard


class TestHasInvalidIpv4:
    def test_detects_typos(self):
        assert has_invalid_ipv4("ip address 10.0.0.1 255.255.255.3255")
        assert has_invalid_ipv4("ip route-static 0.0.0.0 0.0.0.0 10.1.1.256")
        assert has_invalid_ipv4("ntp-service unicast-server 300.1.1.1")

    def test_valid_addresses_and_non_ip_tokens(self):
        for text in ("ip address 10.0.0.1 255.255.255.252", "ospf 1 router-id 1.1.1.1",
                     "area 0.0.0.0", "interface GigabitEthernet0/0/1.100", "network 10.0.0.0 0.0.0.255",
                     "sysname SW-1.2.3", "rule 5 permit ip source 192.168.1.0 0.0.0.255"):
            assert not has_invalid_ipv4(text), text


class TestGuardInvalidIpv4:
    def test_flags_command_as_comment(self):
        out = guard_invalid_ipv4(_lines(["interface Vlanif10", " ip address 10.0.0.1 255.255.255.3255", "quit"]))
        bad = out[1]
        assert bad.is_comment and bad.text.startswith("#")
        assert "255.255.255.3255" in bad.text and WARN_INVALID_IPV4 in bad.text
        assert bad.warning == WARN_INVALID_IPV4
        assert bad.provenance is Provenance.AI
        assert [l.text for l in out if not l.is_comment] == ["interface Vlanif10", "quit"]

    def test_valid_lines_untouched_and_idempotent(self):
        lines = _lines(["interface Vlanif10", " ip address 10.0.0.1 255.255.255.252", "quit"])
        assert guard_invalid_ipv4(lines) == lines
        once = guard_invalid_ipv4(_lines([" ip address 10.0.0.1 255.255.255.3255"]))
        assert [l.text for l in guard_invalid_ipv4(once)] == [l.text for l in once]

    def test_banner_body_left_alone(self):
        texts = ['header login information "Welcome', "build 1.2.3.999", 'bye"',
                 "ip route-static 0.0.0.0 0.0.0.0 10.0.0.300"]
        out = guard_invalid_ipv4(_lines(texts, Provenance.RULE))
        assert [l.text for l in out[:3]] == texts[:3]
        assert out[3].is_comment

    def test_ai_only_end_to_end_never_deployed(self):
        src = "hostname SW1\ninterface Vlan10\n ip address 10.0.0.1 255.255.255.252\n"
        answer = ["sysname SW1", "interface Vlanif10", " ip address 10.0.0.1 255.255.255.3255", "quit"]
        result = convert(src, C, H, AI_ONLY, translator=WholeFile(answer))
        assert not has_cmd(result, "ip address 10.0.0.1 255.255.255.3255")
        assert len(comments_with(result, "255.255.255.3255")) == 1
        assert WARN_INVALID_IPV4 in result.warnings
        assert not any("3255" in c for c in _deploy(result))

    def test_rule_output_unaffected(self):
        result = c2h("interface Vlan10\n ip address 10.0.0.1 255.255.255.252\n")
        assert has_cmd(result, "ip address 10.0.0.1 255.255.255.252")
        assert not comments_with(result, WARN_INVALID_IPV4)

    def test_warning_translated_to_english(self):
        assert translate_message(WARN_INVALID_IPV4, "en").startswith("Removed: an IPv4 address/mask")
