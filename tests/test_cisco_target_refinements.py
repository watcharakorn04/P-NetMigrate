"""Huawei VRP -> Cisco IOS/IOS-XE refinements (after commit 994687e).

1. `ip ssh server enable` does not exist on Cisco: Huawei `stelnet server enable` is
   "ไม่ต้องใช้คำสั่งนี้" with an explanation, the Cisco AI prompt forbids it, and the final
   assembly (`cisco_iosxe.guard_ip_ssh_server_enable`, every mode) comments it out.
2. `login authentication <list>` on `line con` / `line vty` is kept only when `aaa new-model`
   and `aaa authentication login <list>` are in the output (`guard_orphan_login_authentication`).
3. Deployment warnings (no auto-fill): trunk encapsulation, DTP on shutdown ports without a
   `switchport mode`, and 3-tuple (`0/0/x`) interface numbering.
"""

from __future__ import annotations

from backend.core.engine import convert, convert_selected
from backend.core.ir import ConversionMode, Provenance
from backend.core.renderers.common import (
    WARN_CISCO_AAA_LIST_MISSING,
    WARN_CISCO_DTP_DEFAULT,
    WARN_CISCO_NO_SSH_SERVER_ENABLE,
    WARN_CISCO_PORT_NUMBERING,
    WARN_CISCO_TRUNK_ENCAP,
)
from backend.core.rules.tier2_services import REASON_STELNET
from backend.i18n import translate_message
from backend.services.ai_translator import _system_prompt
from backend.services.deploy_service import build_plan
from tests.helpers import C, H, c2h, comments_with, has_cmd, h2c

AI_ONLY, HYBRID = ConversionMode.AI_ONLY, ConversionMode.HYBRID
CISCO_PROMPT = _system_prompt(H, C)


class FakeTranslator:
    def __init__(self, answer: list[str]):
        self.answer = answer

    def translate_items(self, items, source, target):
        return {item.id: list(self.answer) for item in items}

    def translate_config(self, text, source, target):
        return list(self.answer)


def _ai_only(answer: list[str], source: str = "sysname R1\n"):
    return convert(source, H, C, mode=AI_ONLY, translator=FakeTranslator(answer))


def _deploy(result) -> list[str]:
    lines = [{"text": l.text, "provenance": l.provenance.name, "is_comment": l.is_comment} for l in result.lines]
    return [c.strip() for c in build_plan(lines, result.target_vendor).commands]


# ----------------------------------------------------------------------------- 1. ip ssh server enable

def test_stelnet_is_not_needed_with_ssh_explanation():
    r = h2c("stelnet server enable\n")
    line = next(l for l in r.lines if "stelnet server enable" in l.text)
    assert line.provenance is Provenance.NOT_NEEDED and line.is_comment
    assert "ip domain name" in REASON_STELNET and "crypto key generate rsa" in REASON_STELNET
    assert "ip ssh version 2" in REASON_STELNET
    assert not has_cmd(r, "ip ssh server enable")


def test_stelnet_reason_has_english():
    en = translate_message(REASON_STELNET, "en")
    assert en != REASON_STELNET and "ip ssh server enable" in en


def test_rule_only_never_emits_ip_ssh_server_enable():
    r = h2c("stelnet server enable\nuser-interface vty 0 4\n authentication-mode aaa\n protocol inbound ssh\n")
    assert not any("ip ssh server enable" in l.text and not l.is_comment for l in r.lines)


def test_ai_only_ip_ssh_server_enable_is_commented_out():
    r = _ai_only(["configure terminal", "hostname R1", "ip ssh server enable", "ip ssh version 2", "end"])
    assert not has_cmd(r, "ip ssh server enable")
    flagged = comments_with(r, "ip ssh server enable")
    assert flagged and flagged[0].warning == WARN_CISCO_NO_SSH_SERVER_ENABLE
    assert WARN_CISCO_NO_SSH_SERVER_ENABLE in r.warnings
    assert has_cmd(r, "ip ssh version 2")
    assert "ip ssh server enable" not in _deploy(r)


def test_hybrid_ip_ssh_server_enable_is_commented_out():
    # An unknown Huawei command goes to AI in hybrid; the AI answer is still guarded.
    r = convert("sysname R1\nfoo-unknown-cmd 1\n", H, C, mode=HYBRID,
                translator=FakeTranslator(["ip ssh server enable"]))
    assert not has_cmd(r, "ip ssh server enable")
    assert WARN_CISCO_NO_SSH_SERVER_ENABLE in r.warnings


def test_selected_ip_ssh_server_enable_is_commented_out():
    src = "sysname R1\nfoo-unknown-cmd 1\n"
    r = convert_selected(src, H, C, [2], FakeTranslator(["ip ssh server enable"]))
    assert not has_cmd(r, "ip ssh server enable")


def test_cisco_prompt_forbids_ip_ssh_server_enable():
    assert "NO 'ip ssh server enable'" in CISCO_PROMPT
    assert "'stelnet server enable' returns no command" in CISCO_PROMPT
    assert "crypto key generate rsa" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 2. login authentication

def test_orphan_login_authentication_on_vty_is_flagged():
    r = _ai_only(["line vty 0 4", " login authentication aaa", " transport input ssh", "end"])
    assert not has_cmd(r, "login authentication aaa")
    flagged = comments_with(r, "login authentication aaa")
    assert flagged and flagged[0].warning == WARN_CISCO_AAA_LIST_MISSING
    assert WARN_CISCO_AAA_LIST_MISSING in r.warnings
    assert has_cmd(r, "transport input ssh")
    assert "login authentication aaa" not in _deploy(r)


def test_orphan_login_authentication_on_console_is_flagged():
    r = _ai_only(["line con 0", " login authentication VTY-LIST", "end"])
    assert not has_cmd(r, "login authentication VTY-LIST")


def test_login_authentication_needs_aaa_new_model_too():
    r = _ai_only(["aaa authentication login aaa local", "line vty 0 4", " login authentication aaa", "end"])
    assert not has_cmd(r, "login authentication aaa")


def test_login_authentication_with_matching_list_is_kept():
    r = _ai_only([
        "aaa new-model", "aaa authentication login VTY local",
        "line vty 0 4", " login authentication VTY", "end",
    ])
    assert has_cmd(r, "login authentication VTY")
    assert WARN_CISCO_AAA_LIST_MISSING not in r.warnings


def test_login_authentication_with_other_list_is_flagged():
    r = _ai_only([
        "aaa new-model", "aaa authentication login default local",
        "line vty 0 4", " login authentication aaa", "end",
    ])
    assert not has_cmd(r, "login authentication aaa")


def test_rule_vty_uses_login_local():
    r = h2c("user-interface vty 0 4\n authentication-mode aaa\n")
    assert has_cmd(r, "login local")
    assert WARN_CISCO_AAA_LIST_MISSING not in r.warnings


def test_cisco_prompt_forbids_orphan_login_authentication():
    assert "NEVER emit 'login authentication aaa'" in CISCO_PROMPT
    assert "'aaa new-model' AND 'aaa authentication login <that list> ...'" in CISCO_PROMPT
    assert "'login local'" in CISCO_PROMPT


# ----------------------------------------------------------------------------- 3. deployment warnings

def test_trunk_encapsulation_warning_without_auto_fill():
    r = h2c("interface GigabitEthernet0/0/1\n port link-type trunk\n port trunk allow-pass vlan 10\n")
    assert has_cmd(r, "switchport mode trunk")
    assert WARN_CISCO_TRUNK_ENCAP in r.warnings
    assert not any("encapsulation dot1q" in l.text and not l.is_comment for l in r.lines)


def test_trunk_encapsulation_warning_for_ai_output():
    r = _ai_only(["interface GigabitEthernet0/0/1", " switchport mode trunk", "end"])
    assert WARN_CISCO_TRUNK_ENCAP in r.warnings


def test_no_trunk_warning_for_access_port():
    r = h2c("interface GigabitEthernet0/0/1\n port link-type access\n port default vlan 10\n")
    assert WARN_CISCO_TRUNK_ENCAP not in r.warnings


def test_dtp_warning_for_shutdown_port_without_mode():
    r = h2c("interface GigabitEthernet0/0/2\n shutdown\n")
    assert WARN_CISCO_DTP_DEFAULT in r.warnings
    assert not has_cmd(r, "switchport nonegotiate") and not has_cmd(r, "switchport mode access")


def test_no_dtp_warning_when_mode_is_explicit():
    r = h2c("interface GigabitEthernet0/0/2\n port link-type access\n shutdown\n")
    assert WARN_CISCO_DTP_DEFAULT not in r.warnings


def test_no_dtp_warning_for_routed_or_virtual_ports():
    r = h2c("interface Vlanif10\n ip address 10.0.0.1 255.255.255.0\n shutdown\n"
            "interface GigabitEthernet0/0/3\n undo portswitch\n shutdown\n")
    assert WARN_CISCO_DTP_DEFAULT not in r.warnings


def test_three_tuple_numbering_warning_once():
    r = h2c("interface GigabitEthernet0/0/1\n description a\ninterface GigabitEthernet0/0/2\n description b\n")
    assert r.warnings.count(WARN_CISCO_PORT_NUMBERING) == 1
    assert has_cmd(r, "interface GigabitEthernet0/0/1")  # numbers are never translated


def test_no_numbering_warning_for_virtual_interfaces_only():
    r = h2c("interface LoopBack0\n ip address 1.1.1.1 255.255.255.255\ninterface Vlanif10\n description x\n")
    assert WARN_CISCO_PORT_NUMBERING not in r.warnings


def test_cisco_deploy_warnings_only_for_huawei_source():
    r = c2h("interface GigabitEthernet0/0/1\n switchport mode trunk\n")
    assert WARN_CISCO_TRUNK_ENCAP not in r.warnings
    assert WARN_CISCO_PORT_NUMBERING not in r.warnings


def test_new_warnings_have_english():
    for w in (WARN_CISCO_NO_SSH_SERVER_ENABLE, WARN_CISCO_AAA_LIST_MISSING, WARN_CISCO_TRUNK_ENCAP,
              WARN_CISCO_DTP_DEFAULT, WARN_CISCO_PORT_NUMBERING):
        assert translate_message(w, "en") != w
