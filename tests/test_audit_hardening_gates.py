"""Audit hardening of the security gates (CLAUDE.md §5). Never weaken these tests.

* secret_stripper: credential forms that used to slip through every gate (AI payload, output
  file, history, deploy) — Huawei NTP keys, mid-line `authentication-mode <alg>` keys, HSRP
  group-0 keys, AAA `server-private … key`, `pac key`, usernames of FTP/HTTP clients, WPA
  pass-phrases, GRE tunnel keys.
* deploy_service.build_plan: one labelled `text` holding a line break must never smuggle a
  credential into the push, nor shift which line is removed.
* deploy_service.start_deployment: fails closed on any command that is multi-line, a credential,
  interactive or a comment, whoever the caller is.
* history_service: the advisory bypass of the persistence guard accepts only the stripper's own
  fixed advisory text, never any line that merely contains the SYSTEM label.
"""

from __future__ import annotations

import json

import pytest

from backend.core.engine import convert
from backend.core.ir import ConversionMode, Provenance, Vendor
from backend.core.prescan import prescan_config
from backend.core.secret_stripper import contains_secret, is_secret_advisory, strip_secrets, strip_secrets_keep_lines
from backend.services import deploy_service as deploy
from backend.services import history_service as history
from tests.test_ai_hybrid import FakeLLM, echo_items

C, H = Vendor.CISCO_IOS_XE, Vendor.HUAWEI_VRP

# (source vendor, line, unique secret token that must never leave the gate)
LEAKS = [
    (H, "ntp-service authentication-keyid 1 authentication-mode md5 plain NtpKeyTok1", "NtpKeyTok1"),
    (H, "ntp-service authentication-keyid 2 authentication-mode hmac-sha256 NtpKeyTok2", "NtpKeyTok2"),
    (H, " bfd authentication-mode simple plain BfdKeyTok3", "BfdKeyTok3"),
    (C, " standby authentication HsrpKeyTok4", "HsrpKeyTok4"),
    (C, " standby authentication md5 key-string HsrpKeyTok5", "HsrpKeyTok5"),
    (C, " glbp authentication text GlbpKeyTok6", "GlbpKeyTok6"),
    (C, " server-private 10.1.1.1 key 0 AaaKeyTok7", "AaaKeyTok7"),
    (C, " pac key 0 PacKeyTok8", "PacKeyTok8"),
    (C, "ip ftp username FtpUserTok9", "FtpUserTok9"),
    (C, "ip http client username HttpUserTok10", "HttpUserTok10"),
    (H, " security-policy wpa2 psk pass-phrase WpaKeyTok11 aes", "WpaKeyTok11"),
    (C, " wpa-psk ascii 0 WpaKeyTok12", "WpaKeyTok12"),
    (C, " tunnel key 99887766", "99887766"),
    (C, " ppp chap hostname PppUserTok13", "PppUserTok13"),
    (H, " ppp chap user PppUserTok14", "PppUserTok14"),
    (H, " ppp pap local-user PppUserTok15", "PppUserTok15"),
    # `no` / `undo` forms still name the account or carry the key.
    (C, "no username NoUserTok16 privilege 15", "NoUserTok16"),
    (H, "undo local-user UndoUserTok17", "UndoUserTok17"),
    (H, "undo snmp-agent usm-user v3 UsmUserTok18", "UsmUserTok18"),
    (H, "undo ssh user SshUserTok19", "SshUserTok19"),
    (C, " no ppp chap hostname PppUserTok20", "PppUserTok20"),
    (H, " undo ppp chap user PppUserTok21", "PppUserTok21"),
    (C, "no ntp authentication-key 1 md5 NtpKeyTok22", "NtpKeyTok22"),
    (C, " no standby 1 authentication HsrpKeyTok23", "HsrpKeyTok23"),
    (C, "no tacacs-server key TacKeyTok24", "TacKeyTok24"),
    (C, " no ip ospf message-digest-key 1 md5 OspfKeyTok25", "OspfKeyTok25"),
    (H, " undo vrrp vrid 1 authentication-mode md5 VrrpKeyTok26", "VrrpKeyTok26"),
    (C, "no snmp-server user SnmpUserTok27 G1 v3", "SnmpUserTok27"),
    (H, "undo ntp-service authentication-keyid 3 authentication-mode md5 NtpKeyTok28", "NtpKeyTok28"),
    (C, " no key-string KeyStrTok29", "KeyStrTok29"),
    # PPP / dialer / local-user forms that name an account without a password keyword.
    (C, " dialer remote-name DialUserTok30", "DialUserTok30"),
    (H, " dialer user DialUserTok31", "DialUserTok31"),
    (H, " undo dialer user DialUserTok32", "DialUserTok32"),
    (C, " ppp pap sent-username PapUserTok33", "PapUserTok33"),
    (C, " ppp eap identity EapIdTok34", "EapIdTok34"),
    (H, " local-user LocalUserTok35 service-type ssh", "LocalUserTok35"),
]
LEAK_IDS = [tok for _v, _l, tok in LEAKS]


class TestStripperCoverage:
    @pytest.mark.parametrize("vendor,line,token", LEAKS, ids=LEAK_IDS)
    def test_line_is_a_secret(self, vendor, line, token):
        assert contains_secret(line)
        assert contains_secret("# " + line.strip())  # also inside a comment
        out = strip_secrets(f"hostname R1\n{line}\n", vendor)
        assert token not in out.sanitized_text
        assert out.stripped_line_numbers == [2]
        assert all(token not in a for a in out.advisory_lines)

    @pytest.mark.parametrize("vendor,line,token", LEAKS, ids=LEAK_IDS)
    def test_never_reaches_ai_or_output(self, vendor, line, token):
        if vendor is C:
            src = f"hostname R1\ninterface GigabitEthernet0/1\n{line if line.startswith(' ') else ' description x'}\n"
            src += "" if line.startswith(" ") else f"{line}\n"
        else:
            src = f"sysname R1\ninterface GigabitEthernet0/0/1\n{line if line.startswith(' ') else ' description x'}\n"
            src += "" if line.startswith(" ") else f"{line}\n"
        target = H if vendor is C else C
        items = echo_items()
        # ai_only sends the whole config as text: echo it back line by line.
        fake = FakeLLM(lambda p: items(p) if isinstance(p, dict) else {"lines": p.splitlines()[2:]})
        for mode in (ConversionMode.HYBRID, ConversionMode.AI_ONLY):
            result = convert(src, vendor, target, mode=mode, ai_available=True, translator=fake.translator())
            assert token not in result.annotated_text
            assert all(token not in l.text for l in result.lines)
        assert token not in fake.sent

    @pytest.mark.parametrize("line", [
        "ntp-service unicast-server 10.0.0.1",
        " standby 1 ip 10.0.0.254",
        " standby 1 priority 110",
        " tunnel source GigabitEthernet0/1",
        " authentication-mode aaa",
        "ntp server 10.0.0.1",
        " description uplink to core",
        " no shutdown",
        " undo shutdown",
        " undo portswitch",
        "no ip domain-lookup",
        " dialer-group 1",
        " ppp authentication chap",
        " ppp ipcp dns admit-any",
        " quit",
    ])
    def test_no_false_positive_on_plain_config(self, line):
        assert not contains_secret(line)


class TestFixedAdvisory:
    def test_stripper_advisory_is_recognised(self):
        for vendor in (C, H):
            out = strip_secrets("snmp-server community PubTok RO\nusername a\n", C, advisory_vendor=vendor)
            assert out.advisory_lines and all(is_secret_advisory(a) for a in out.advisory_lines)
            assert all(is_secret_advisory("   " + a) for a in out.advisory_lines)  # indented in a block

    @pytest.mark.parametrize("line", [
        f"description [{Provenance.SYSTEM.value}] community PubTok",
        f"# [{Provenance.SYSTEM.value}] snmp-server community PubTok RO",
        f"# [{Provenance.SYSTEM.value}] บรรทัด 3: ตัดข้อมูลลับออก (SNMP community/user) — PubTok",
        f"# [{Provenance.SYSTEM.value}] บรรทัด 3: ตัดข้อมูลลับออก (made up) — ระบบไม่แปลงรหัสผ่าน/บัญชีผู้ใช้ "
        "กรุณาตั้งค่าใหม่ด้วยตนเองบนอุปกรณ์ปลายทาง password PubTok",
    ])
    def test_lookalike_is_not_an_advisory(self, line):
        assert not is_secret_advisory(line)

    @pytest.mark.parametrize("line", [
        f"description [{Provenance.SYSTEM.value}] community PubTok",
        f"# [{Provenance.SYSTEM.value}] snmp-server community PubTok RO",
    ])
    def test_history_never_persists_a_lookalike(self, line):
        assert "PubTok" not in history._safe_line(line)

    @pytest.mark.parametrize("sep", ["\n", "\r", "\u2028"])
    def test_history_never_persists_a_multiline_text(self, sep):
        assert "admin" not in history._safe_line(f"interface Vlanif1{sep}local-user admin privilege level 15")

    def test_history_keeps_the_real_advisory(self):
        kept = strip_secrets_keep_lines("snmp-server community PubTok RO\n", C).splitlines()[0]
        assert history._safe_line(kept) == kept
        assert "PubTok" not in kept

    def test_history_record_with_lookalike_output_line(self, db):
        src = "hostname R1\n"
        result = convert(src, C, H)
        result.lines[0].text = f"# [{Provenance.SYSTEM.value}] snmp-agent community read PubTok"
        cid = history.record_conversion(db, src, result, prescan_config(src, C, H))
        with db.connect() as conn:
            row = dict(conn.execute("SELECT * FROM conversions WHERE id = ?", (cid,)).fetchone())
        assert "PubTok" not in json.dumps(row, ensure_ascii=False)


class TestPlanLineBreaks:
    @pytest.mark.parametrize("sep", ["\n", "\r\n", "\r", "\u2028", "\x0b", "\x85"])
    def test_embedded_credential_is_removed_and_alignment_kept(self, sep):
        lines = [
            {"text": f"interface Vlanif1{sep}local-user admin privilege level 15", "provenance": "RULE"},
            {"text": "sysname R1", "provenance": "RULE"},
        ]
        plan = deploy.build_plan(lines, H)
        assert all("local-user" not in c and "admin" not in c for c in plan.commands)
        assert all(c.splitlines() == [c] for c in plan.commands)
        assert "sysname R1" in plan.commands
        assert "interface Vlanif1" in plan.commands
        creds = [r for r in plan.removed if r["reason"] == deploy.R_SECRET]
        assert creds == [{"line": 1, "text": "", "reason": deploy.R_SECRET}]

    def test_embedded_ai_line_keeps_its_label(self):
        lines = [{"text": "interface Vlanif1\n ip address 10.0.0.1 255.255.255.0", "provenance": "AI"}]
        plan = deploy.build_plan(lines, H)
        assert plan.commands == []
        assert plan.ai_review_count == 2
        assert set(plan.blocked_texts) == {"interface Vlanif1", "ip address 10.0.0.1 255.255.255.0"}


class TestStartDeploymentFailsClosed:
    @pytest.mark.parametrize("bad", [
        "interface Vlanif1\nlocal-user admin privilege level 15",
        "sysname R1\u2028undo info-center enable",
        "local-user admin password irreversible-cipher Tok",
        "snmp-agent community read PubTok",
        "rsa local-key-pair create",
        "# a comment",
        "! a comment",
        "",
    ])
    def test_unsafe_command_is_refused_and_nothing_recorded(self, db, bad):
        with pytest.raises(deploy.DeployError) as exc:
            deploy.start_deployment(db, vendor=H, commands=["sysname R1", bad], removed=[], sim_delay=0,
                                    runner=lambda fn: fn())
        assert exc.value.code == "unsafe_command"
        assert "Tok" not in str(exc.value) and "admin" not in str(exc.value)
        with db.connect() as conn:
            assert conn.execute("SELECT COUNT(*) FROM deployments").fetchone()[0] == 0

    def test_clean_commands_still_run(self, db):
        job = deploy.start_deployment(db, vendor=H, commands=["sysname R1", " quit"], removed=[], sim_delay=0,
                                      runner=lambda fn: fn())
        assert job.done and job.status == "success"


# ---------------------------------------------------------------------------------------------
# Multi-line key / certificate blocks: every body line is stripped on its own (fixed advisory per
# line), so line N of the sanitized history text is still line N of the source and nothing of
# the block reaches AI, output, history or a deploy plan.

BLOCKS = {
    "cisco_cert_chain": (C, [
        "crypto pki certificate chain TP-self-signed-1",
        " certificate self-signed 01",
        "  3082022B 30820194 A0030201 02020101 CafeF00dTok",
        "  00AABBCC 0E5D9F77 ABCDEF01",
        "  \tquit",
    ]),
    "cisco_pubkey_chain": (C, [
        "crypto key pubkey-chain rsa",
        " named-key R2.lab",
        "  key-string",
        "   30820122 300D0609 2A864886 F70D0101 CafeF00dTok",
        "   00010001",
        "  quit",
    ]),
    "cisco_key_import_pem": (C, [
        "crypto key import rsa K1 pem terminal",
        "-----BEGIN RSA PRIVATE KEY-----",
        "MIIEowIBAAKCAQEAuCafeF00dTok",
        "Proc-Type: 4,ENCRYPTED",
        "-----END RSA PRIVATE KEY-----",
        "quit",
    ]),
    "cisco_pki_authenticate": (C, [
        "crypto pki authenticate TP1",
        "MIIDdzCCAl+gAwIBAgIQCafeF00dTok",
        "ZW1wbGUuY29tMB4XDTI2MDEwMTAw",
        "quit",
    ]),
    "commented_pem": (C, [
        "! -----BEGIN PRIVATE KEY-----",
        "! MIIEvQIBADANBgkqhkiCafeF00dTok",
        "! -----END PRIVATE KEY-----",
    ]),
    "huawei_peer_public_key": (H, [
        "rsa peer-public-key R2",
        " public-key-code begin",
        "  3082010A 02820101 00C1D2E3 CafeF00dTok",
        "  0203 010001",
        " public-key-code end",
        " peer-public-key end",
    ]),
}
BLOCK_IDS = list(BLOCKS)


def _block_src(name: str) -> tuple[Vendor, str, list[int]]:
    vendor, body = BLOCKS[name]
    head = "hostname R1" if vendor is C else "sysname R1"
    tail = ["interface Loopback0" if vendor is C else "interface LoopBack0",
            " ip address 10.9.9.9 255.255.255.255"]
    lines = [head, *body, *tail]
    return vendor, "\n".join(lines) + "\n", list(range(2, 2 + len(body)))


class TestMultiLineSecretBlocks:
    @pytest.mark.parametrize("name", BLOCK_IDS)
    def test_every_block_line_is_stripped_and_nothing_else(self, name):
        vendor, src, block_lines = _block_src(name)
        out = strip_secrets(src, vendor)
        assert out.stripped_line_numbers == block_lines
        assert "CafeF00dTok" not in out.sanitized_text
        assert all("CafeF00dTok" not in a for a in out.advisory_lines)
        assert all(is_secret_advisory(a) for a in out.advisory_lines)
        assert out.sanitized_text.splitlines()[-2:] == src.splitlines()[-2:]  # the block ends where it ends

    @pytest.mark.parametrize("name", BLOCK_IDS)
    def test_keep_lines_preserves_line_numbers(self, name):
        vendor, src, block_lines = _block_src(name)
        kept = strip_secrets_keep_lines(src, vendor).splitlines()
        assert len(kept) == len(src.splitlines())
        for no, line in enumerate(kept, start=1):
            assert is_secret_advisory(line) == (no in block_lines)
            assert f"บรรทัด {no}:" in line if no in block_lines else line == src.splitlines()[no - 1]

    @pytest.mark.parametrize("name", BLOCK_IDS)
    def test_never_reaches_ai_output_or_history(self, name, db):
        vendor, src, _ = _block_src(name)
        target = H if vendor is C else C
        items = echo_items()
        fake = FakeLLM(lambda p: items(p) if isinstance(p, dict) else {"lines": p.splitlines()})
        for mode in (ConversionMode.HYBRID, ConversionMode.AI_ONLY, ConversionMode.RULE_ONLY):
            result = convert(src, vendor, target, mode=mode, ai_available=True, translator=fake.translator())
            assert "CafeF00dTok" not in result.annotated_text
            assert all("CafeF00dTok" not in i.command for i in result.unconverted_items)
            cid = history.record_conversion(db, src, result, prescan_config(src, vendor, target))
            with db.connect() as conn:
                row = dict(conn.execute("SELECT * FROM conversions WHERE id = ?", (cid,)).fetchone())
            assert "CafeF00dTok" not in json.dumps(row, ensure_ascii=False)
        assert "CafeF00dTok" not in fake.sent

    @pytest.mark.parametrize("name", BLOCK_IDS)
    def test_never_reaches_a_deploy_plan(self, name):
        vendor, src, _ = _block_src(name)
        plan = deploy.plan_from_text(src, vendor)
        assert all("CafeF00dTok" not in c for c in plan.commands)
        assert all("CafeF00dTok" not in str(r) for r in plan.removed)
        assert " ip address 10.9.9.9 255.255.255.255" in plan.commands
        commands, removed = deploy.final_commands(src, vendor)
        assert all("CafeF00dTok" not in c for c in commands)

    def test_unterminated_pem_fails_closed(self):
        src = "hostname R1\n-----BEGIN EC PRIVATE KEY-----\nMHcCAQEEICafeF00dTok\nhostname R2\n"
        out = strip_secrets(src, C)
        assert out.stripped_line_numbers == [2, 3, 4]
        assert "CafeF00dTok" not in out.sanitized_text

    def test_pem_armor_line_is_a_secret_on_its_own(self):
        assert contains_secret("-----BEGIN RSA PRIVATE KEY-----")
        assert contains_secret(" public-key-code begin")
        assert contains_secret("rsa peer-public-key R2")

    def test_key_chain_key_string_does_not_swallow_the_next_command(self):
        src = "key chain K1\n key 1\n  key-string KeyTok\n  cryptographic-algorithm hmac-sha-256\nhostname R1\n"
        out = strip_secrets(src, C)
        assert out.stripped_line_numbers == [1, 2, 3]  # `key chain` / `key 1` are stripped as `key …` lines
        assert "cryptographic-algorithm" in out.sanitized_text and "hostname R1" in out.sanitized_text


# ---------------------------------------------------------------------------------------------
# Multi-line banners: when strip_secrets removes the closing line (or the header) of a banner, the
# banner must stay one closed block; its text lines must never become stray global lines that
# hybrid sends to AI or reports as unconverted.

BANNERS = {
    "closing_line_stripped": (C, [
        "banner motd ^C",
        "Authorized users only BannerTextA",
        "Forgot your password? call x1234 ^C",
    ]),
    "header_stripped": (C, [
        "banner login ^C Change your password regularly",
        "Authorized users only BannerTextA",
        "^C",
    ]),
    "middle_line_stripped": (C, [
        "banner motd #",
        "Authorized users only BannerTextA",
        "Never share your password",
        "#",
    ]),
    "huawei_closing_line_stripped": (H, [
        'header login information "',
        "Authorized users only BannerTextA",
        'Ask NOC for a password reset "',
    ]),
}


class TestBannerClosingLine:
    @pytest.mark.parametrize("name", list(BANNERS))
    def test_banner_text_never_goes_to_ai(self, name):
        vendor, body = BANNERS[name]
        head = "hostname R1" if vendor is C else "sysname R1"
        loop = ["interface Loopback0", " ip address 10.9.9.9 255.255.255.255"] if vendor is C else \
               ["interface LoopBack0", " ip address 10.9.9.9 255.255.255.255"]
        src = "\n".join([head, *body, *loop]) + "\n"
        target = H if vendor is C else C
        fake = FakeLLM(echo_items())
        result = convert(src, vendor, target, mode=ConversionMode.HYBRID, ai_available=True,
                         translator=fake.translator())
        assert "BannerTextA" not in fake.sent
        assert result.ai_sent_line_numbers == []
        assert [l for l in result.lines if l.provenance is Provenance.AI] == []
        assert result.unconverted_items == []
        rendered = [l.text for l in result.lines if not l.is_comment]
        assert any("BannerTextA" in t for t in rendered)  # the banner text itself is kept
        assert "password" not in " ".join(rendered).lower()  # the stripped line is not
        report = prescan_config(src, vendor, target)
        assert report.unsupported_items == []
        # A stripped header / closing line is never counted as a converted line, even though its
        # stand-in (keywords + delimiter only) keeps the banner closed.
        assert report.secret_stripped_count == 1
        assert report.total_lines == len(src.splitlines()) - 1
