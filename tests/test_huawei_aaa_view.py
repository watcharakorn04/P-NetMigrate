"""Huawei -> Cisco: a standalone `aaa` line only enters Huawei's AAA view.

Emitting a bare `aaa` on Cisco IOS gives `% Incomplete command.`, so the rule engine labels it
"ไม่ต้องใช้คำสั่งนี้" (NOT_NEEDED) and the Cisco AI prompt forbids it.
"""

from __future__ import annotations

from backend.core.ir import Provenance
from backend.core.rules.tier2_services import REASON_HUAWEI_AAA_VIEW
from backend.i18n import translate_message
from backend.services.ai_translator import _system_prompt
from tests.helpers import C, H, has_cmd, h2c


def test_bare_aaa_is_not_needed():
    r = h2c("sysname R1\naaa\n")
    line = next(l for l in r.lines if "] aaa --" in l.text)
    assert line.provenance is Provenance.NOT_NEEDED and line.is_comment
    assert "% Incomplete command." in line.text
    assert not has_cmd(r, "aaa")
    assert not any(l.text.strip() == "aaa" and not l.is_comment for l in r.lines)


def test_aaa_view_children_are_not_swallowed():
    r = h2c("aaa\n authentication-scheme default\n")
    header = next(l for l in r.lines if "aaa" in l.text and "authentication-scheme" not in l.text)
    assert header.provenance is Provenance.NOT_NEEDED
    child = next(l for l in r.lines if "authentication-scheme default" in l.text)
    assert child.provenance is Provenance.UNCONVERTED
    assert not any(l.text.strip() == "aaa" and not l.is_comment for l in r.lines)


def test_aaa_reason_mentions_view_and_incomplete_command():
    assert "aaa" in REASON_HUAWEI_AAA_VIEW and "% Incomplete command." in REASON_HUAWEI_AAA_VIEW
    en = translate_message(REASON_HUAWEI_AAA_VIEW, "en")
    assert en != REASON_HUAWEI_AAA_VIEW
    assert "AAA view" in en and "% Incomplete command." in en


def test_cisco_ai_prompt_forbids_bare_aaa():
    prompt = _system_prompt(H, C)
    assert "bare 'aaa'" in prompt and "% Incomplete command." in prompt
