"""`show running-config` boilerplate (L1): header lines a Cisco device prints around the
configuration (`Building configuration...`, `Current configuration : N bytes`, `version X`)
are not configuration intent. They are "ไม่ต้องใช้คำสั่งนี้" (shown as a target comment, never
dropped), count as supported in the pre-scan, are never auto-sent to AI and never deployed.
"""

from __future__ import annotations

import pytest

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, Vendor
from backend.core.prescan import prescan_config
from backend.services.deploy_service import build_plan
from tests.test_ai_hybrid import FakeLLM, echo_items

C, H = Vendor.CISCO_IOS_XE, Vendor.HUAWEI_VRP

BOILERPLATE = ["Building configuration...", "Current configuration : 1234 bytes", "version 17.3"]
SHOW_RUN = (
    "Building configuration...\n"
    "\n"
    "Current configuration : 1234 bytes\n"
    "!\n"
    "! Last configuration change at 10:00:00 UTC Mon Jan 1 2024\n"
    "!\n"
    "version 17.3\n"
    "hostname R1\n"
    "!\n"
    "end\n"
)


@pytest.mark.parametrize("line", BOILERPLATE + [
    "Building configuration ...", "building configuration...", "Current configuration: 98765 bytes",
    "version 15.2", "version 16.12",
])
def test_boilerplate_line_is_not_needed(line):
    result = convert(f"{line}\nhostname R1\n", C, H)
    lines = [l for l in result.lines if line in l.text]
    assert len(lines) == 1, result.text
    assert lines[0].provenance is Provenance.NOT_NEEDED
    assert lines[0].is_comment and lines[0].text.startswith("#")
    assert not [l for l in result.lines if l.provenance is Provenance.UNCONVERTED]


def test_prescan_full_coverage_and_no_unsupported_items():
    report = prescan_config(SHOW_RUN, C, H)
    assert report.coverage_percent == 100.0
    assert report.unsupported_items == []


def test_rule_only_lists_nothing_to_send():
    result = convert(SHOW_RUN, C, H, mode=ConversionMode.RULE_ONLY)
    assert not [l for l in result.lines if l.provenance is Provenance.UNCONVERTED]
    assert any(l.text.strip() == "sysname R1" and l.provenance is Provenance.RULE for l in result.lines)


def test_hybrid_never_sends_boilerplate_to_ai():
    llm = FakeLLM(echo_items())
    result = convert(SHOW_RUN, C, H, mode=ConversionMode.HYBRID, translator=llm.translator())
    for text in BOILERPLATE:
        assert text not in llm.sent
    assert not [l for l in result.lines if l.provenance is Provenance.AI]


def test_boilerplate_never_deployed():
    result = convert(SHOW_RUN, C, H, mode=ConversionMode.RULE_ONLY)
    plan = build_plan([{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment}
                       for l in result.lines], H)
    pushed = "\n".join(plan.commands)
    for text in BOILERPLATE:
        assert text not in pushed
    assert "sysname R1" in pushed


def test_version_inside_router_rip_is_still_converted():
    result = convert("router rip\n version 2\n network 10.0.0.0\n", C, H)
    assert any(l.text.strip() == "version 2" and l.provenance is Provenance.RULE for l in result.lines), result.text


def test_unrelated_version_like_line_is_not_swallowed():
    # Only the exact boilerplate shapes are recognised; anything else stays as before.
    result = convert("version\nhostname R1\n", C, H)
    assert [l for l in result.lines if l.text.lstrip("# ").startswith("version")
            and l.provenance is Provenance.NOT_NEEDED] == []


def test_reason_has_english_translation():
    import re

    from backend.core.rules.tier1_system import REASON_SHOW_RUN_BOILERPLATE
    from backend.i18n import translate_message

    english = translate_message(REASON_SHOW_RUN_BOILERPLATE, "en")
    assert english != REASON_SHOW_RUN_BOILERPLATE and not re.search("[฀-๿]", english)
    assert translate_message(REASON_SHOW_RUN_BOILERPLATE, "th") == REASON_SHOW_RUN_BOILERPLATE
