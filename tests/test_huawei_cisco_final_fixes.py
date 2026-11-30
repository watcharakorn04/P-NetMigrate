"""Huawei VRP -> Cisco IOS/IOS-XE final syntax & hybrid post-processing fixes (after commit bc9d126).

1. Hybrid / user-selected AI snippets never carry `configure terminal` / `conf t` / `end`
   (inside an `interface` or `line` view they fail with `% Invalid input detected`).
2. `sysname <name>` -> `hostname <name>` (prompt rule + Cisco final assembly normalization).
3. `interface range <type><prefix><a> to <type><prefix><b>` -> `interface range <type><prefix><a> - <b>`.
4. `info-center source default channel 2 log level <level>` -> `logging trap <level>` (never
   `logging message-counter`); Eth-Trunk `description` is kept on `interface Port-channel<id>`.
"""

from __future__ import annotations

import pytest

from backend.core.engine import convert, convert_selected
from backend.core.ir import ConversionMode, Provenance, RenderedLine
from backend.core.renderers.cisco_iosxe import normalize_huawei_leaks
from backend.services.ai_translator import _system_prompt
from tests.helpers import C, H, block, cmd, commands, has_cmd, h2c

AI_ONLY, HYBRID = ConversionMode.AI_ONLY, ConversionMode.HYBRID
CISCO_PROMPT = _system_prompt(H, C)


class FakeTranslator:
    def __init__(self, answer: list[str]):
        self.answer = answer
        self.calls: list[list[str]] = []

    def translate_items(self, items, source, target):
        self.calls.append([item.lines for item in items])
        return {item.id: list(self.answer) for item in items}

    def translate_config(self, text, source, target):
        self.calls.append([text])
        return list(self.answer)


def _ai_only(answer: list[str], source: str = "sysname SW1\n"):
    return convert(source, H, C, mode=AI_ONLY, translator=FakeTranslator(answer))


# ----------------------------------------------------------------------------- 1. snippet mode lines


GLOBAL_SRC = "sysname SW1\nlldp enable\n"
IFACE_SRC = "interface GigabitEthernet0/0/1\n loopback-detect enable\nquit\n"
MODE_LINES = ("configure terminal", "conf t", "end")


class TestSnippetModeLines:
    @pytest.mark.parametrize("wrapper", [["configure terminal"], ["conf t"], [" configure terminal"]])
    def test_hybrid_global_snippet_drops_configure_terminal(self, wrapper):
        fake = FakeTranslator(wrapper + ["lldp run", "end"])
        r = convert(GLOBAL_SRC, H, C, mode=HYBRID, translator=fake)
        assert fake.calls, "the unconverted line must reach the AI"
        assert cmd(r, "lldp run").provenance is Provenance.AI
        ai_cmds = [l.text.strip() for l in r.lines if l.provenance is Provenance.AI and not l.is_comment]
        assert not any(t in MODE_LINES for t in ai_cmds)

    def test_hybrid_interface_snippet_drops_mode_lines(self):
        fake = FakeTranslator(["configure terminal", "interface GigabitEthernet0/0/1",
                               " keepalive", "end"])
        r = convert(IFACE_SRC, H, C, mode=HYBRID, translator=fake)
        assert fake.calls
        texts = [l.text.strip().lower() for l in r.lines if not l.is_comment]
        # Only the file's own `configure terminal` / `end` (rule terminators) may remain.
        assert texts.count("configure terminal") <= 1 and texts.count("end") <= 1
        assert not any(l.provenance is Provenance.AI and l.text.strip().lower() in MODE_LINES
                       for l in r.lines if not l.is_comment)
        assert has_cmd(r, "keepalive")

    def test_user_selected_snippet_drops_mode_lines(self):
        fake = FakeTranslator(["conf t", "lldp run", "end"])
        r = convert_selected(GLOBAL_SRC, H, C, [2], fake)
        assert fake.calls
        assert cmd(r, "lldp run").provenance is Provenance.AI
        assert not any(l.provenance is Provenance.AI and l.text.strip().lower() in MODE_LINES
                       for l in r.lines if not l.is_comment)

    def test_ai_only_keeps_full_file_navigation(self):
        r = _ai_only(["configure terminal", "hostname SW1", "end"])
        ai_cmds = [l.text.strip() for l in r.lines if l.provenance is Provenance.AI and not l.is_comment]
        assert ai_cmds == ["configure terminal", "hostname SW1", "end"]

    def test_snippet_lines_that_only_look_similar_are_kept(self):
        fake = FakeTranslator(["configuration mode exclusive", "lldp run"])
        r = convert(GLOBAL_SRC, H, C, mode=HYBRID, translator=fake)
        assert has_cmd(r, "configuration mode exclusive")

    def test_prompt_forbids_mode_lines_in_snippets(self):
        assert "MUST NEVER emit 'configure terminal', 'conf t' or 'end'" in CISCO_PROMPT
        assert "% Invalid input detected" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 2. sysname -> hostname


class TestSysnameToHostname:
    def test_rule_path_uses_hostname(self):
        r = h2c("sysname CORE-SW1\n")
        assert cmd(r, "hostname CORE-SW1").provenance is Provenance.RULE
        assert not any(t.strip().startswith("sysname") for t in commands(r))

    def test_ai_only_leak_is_normalized_keeping_ai_label(self):
        r = _ai_only(["configure terminal", "sysname CORE-SW1", "end"])
        line = cmd(r, "hostname CORE-SW1")
        assert line.provenance is Provenance.AI
        assert not any(t.strip().lower().startswith("sysname") for t in commands(r))

    def test_hybrid_leak_is_normalized(self):
        fake = FakeTranslator(["sysname EDGE-1"])
        r = convert(GLOBAL_SRC, H, C, mode=HYBRID, translator=fake)
        assert has_cmd(r, "hostname EDGE-1")
        assert not any(t.strip().lower().startswith("sysname") for t in commands(r))

    def test_comments_and_nested_lines_untouched(self):
        lines = [RenderedLine(text="! sysname X", provenance=Provenance.AI, is_comment=True),
                 RenderedLine(text=" sysname X", provenance=Provenance.AI)]
        assert [l.text for l in normalize_huawei_leaks(lines)] == ["! sysname X", " sysname X"]

    def test_prompt_rule(self):
        assert "'sysname <name>' -> 'hostname <name>'; NEVER emit 'sysname'" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 3. interface range dash


class TestInterfaceRangeDash:
    @pytest.mark.parametrize(
        "leaked, fixed",
        [
            ("interface range GigabitEthernet0/0/1 to GigabitEthernet0/0/2",
             "interface range GigabitEthernet0/0/1 - 2"),
            ("interface range GigabitEthernet0/1 to GigabitEthernet0/4", "interface range GigabitEthernet0/1 - 4"),
            ("interface range GigabitEthernet1/0/10 to 1/0/12", "interface range GigabitEthernet1/0/10 - 12"),
            ("interface range FastEthernet0/1 to FastEthernet0/24", "interface range FastEthernet0/1 - 24"),
        ],
    )
    def test_normalizer(self, leaked, fixed):
        line = RenderedLine(text=leaked, provenance=Provenance.AI, source_line=3)
        out = normalize_huawei_leaks([line])[0]
        assert out.text == fixed and out.provenance is Provenance.AI and out.source_line == 3

    @pytest.mark.parametrize(
        "kept",
        [
            "interface range GigabitEthernet0/0/1 to GigabitEthernet0/1/2",  # different prefix
            "interface range GigabitEthernet0/1 to FastEthernet0/4",  # different type
            "interface range GigabitEthernet0/1 - 4",  # already Cisco
        ],
    )
    def test_ambiguous_or_valid_ranges_left_alone(self, kept):
        assert normalize_huawei_leaks([RenderedLine(text=kept, provenance=Provenance.AI)])[0].text == kept

    def test_ai_only_range_normalized_and_members_still_propagated(self):
        r = _ai_only([
            "configure terminal",
            "interface Port-channel1",
            " switchport mode trunk",
            "interface range GigabitEthernet0/0/1 to GigabitEthernet0/0/2",
            " channel-group 1 mode active",
            "end",
        ])
        assert has_cmd(r, "interface range GigabitEthernet0/0/1 - 2")
        assert not any(" to " in t for t in commands(r))
        body = [t.strip() for t in block(r, "interface range GigabitEthernet0/0/1 - 2")]
        assert "switchport mode trunk" in body

    def test_rule_path_port_group_uses_dash(self):
        r = h2c("port-group group-member GigabitEthernet0/0/1 to GigabitEthernet0/0/4\n port link-type access\nquit\n")
        assert has_cmd(r, "interface range GigabitEthernet0/0/1 - 4")

    def test_prompt_rule(self):
        assert "'interface range GigabitEthernet0/0/1 - 2'" in CISCO_PROMPT
        assert "NEVER use Huawei's 'to' keyword" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 4. logging trap / Eth-Trunk description


class TestInfoCenterLoggingTrap:
    @pytest.mark.parametrize(
        "huawei, cisco",
        [
            ("info-center source default channel 2 log level informational", "logging trap informational"),
            ("info-center source default channel 2 log level informational state on", "logging trap informational"),
            ("info-center source default channel loghost log level warning", "logging trap warnings"),
            ("info-center source default channel 2 log level error", "logging trap errors"),
            ("info-center source default channel 2 log level notification state on", "logging trap notifications"),
        ],
    )
    def test_rule_mapping(self, huawei, cisco):
        r = h2c(huawei + "\n")
        assert cmd(r, cisco).provenance is Provenance.RULE
        assert not any("message-counter" in t for t in commands(r))

    def test_hybrid_does_not_call_ai(self):
        fake = FakeTranslator(["logging message-counter log"])
        r = convert("info-center source default channel 2 log level informational\n", H, C, mode=HYBRID,
                    translator=fake)
        assert not fake.calls
        assert has_cmd(r, "logging trap informational")

    def test_prompt_rule(self):
        assert "'logging trap <level>'" in CISCO_PROMPT
        assert "NEVER 'logging message-counter ...'" in CISCO_PROMPT


class TestEthTrunkDescription:
    def test_rule_path_keeps_description(self):
        r = h2c("interface Eth-Trunk1\n description Uplink-to-Core\n port link-type trunk\nquit\n")
        body = [t.strip() for t in block(r, "interface Port-channel1")]
        assert "description Uplink-to-Core" in body

    def test_prompt_rule(self):
        assert "' description <text>' line of 'interface Eth-Trunk<id>'" in CISCO_PROMPT
        assert "'interface Port-channel<id>' (never drop it)" in CISCO_PROMPT
