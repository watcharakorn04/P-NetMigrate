"""Tier 1 — System-level rules (proposal §2.3.1 item 1.3.1).

  hostname <name>                         <-> sysname <name>          (D)
  ip domain-name <d> / ip domain name <d> <-> dns domain <d>          (D)
  configure terminal (conf t)             <-> system-view (sys)       (D, rendered first)
  end                                     <-> return                  (D, file assembly)
  exit (top level, closes no view)         -> "ไม่ต้องใช้คำสั่งนี้" (the file already ends
                                              with end/return); `exit` that closes a view is
                                              a child rule (base.view_exit): exit <-> quit
  write [memory] / copy run start         <-> save force / save       (T, rendered after
                                              end/return, with a warning)
  snmp-server location <text>             <-> snmp-agent sys-info location <text>   (D)
  snmp-server view <name> <oid> included|excluded
                                          <-> snmp-agent mib-view included|excluded <name> <oid> (T;
                                              never without `mib-view`; wildcard OIDs not converted)
  no ip domain-lookup                      -> "ไม่ต้องใช้คำสั่งนี้" (Huawei default)
  ip routing                               -> "ไม่ต้องใช้คำสั่งนี้" (VRP L3 switches route
                                              IPv4 by default; there is no `ip routing`)
  enable (bare, not enable secret/password) -> "ไม่ต้องใช้คำสั่งนี้" (no separate exec modes)
  service password-encryption              -> "ไม่ต้องใช้คำสั่งนี้" (cipher encrypts by default)
  aaa group server tacacs+ <name> (block)  -> "ไม่ต้องใช้คำสั่งนี้" (VRP uses hwtacacs-server template directly)
  aaa new-model                            -> "ไม่ต้องใช้คำสั่งนี้" (VRP runs AAA by default and has no
                                              `aaa-enable` / AAA on-switch command)
  (Huawei) snmp-agent (bare)               -> "ไม่ต้องใช้คำสั่งนี้" (Cisco starts the SNMP agent as soon
                                              as any snmp-server command is configured). C->H never
                                              emits it: final assembly writes the comment advisory
                                              `# แนะนำ: snmp-agent ...` instead (huawei_vrp.advise_snmp_agent)
  (Huawei) snmp-agent sys-info version v1|v2c|v3|all ...
                                           -> "ไม่ต้องใช้คำสั่งนี้" (Cisco enables SNMPv3 and generates the
                                              local engine ID once `snmp-server group ... v3` exists; never a
                                              bare `snmp-server engineID local`, see cisco_iosxe.guard_snmp_engine_id)
  logging synchronous (top level or inside  -> "ไม่ต้องใช้คำสั่งนี้" (VRP does not interrupt
    any line block, even an unclaimed one)      typed CLI input with logs by default)
  Building configuration... / Current configuration : <n> bytes / version <x>
                                           -> "ไม่ต้องใช้คำสั่งนี้" (`show running-config` output
                                              boilerplate, not configuration intent)
  "!" comment                             <-> "#" comment             (D, comment prefix)
  banner login <d>text<d>                 <-> header login information <d>text<d>   (T)
  banner motd <d>text<d>                  <-> header shell information <d>text<d>   (T)
                                              (never `header banner ...`; multi-line text is
                                              kept line by line; other banner kinds -> no rule)

Mode-navigation and save lines are not configuration intent: they are recorded only in
`DeviceConfigIR.field_lines` (excluded from IR round-trip comparison).
"""

from __future__ import annotations

import re
from typing import Callable, Optional

from backend.core.ir import BannerIR, SnmpViewIR, SyntaxCategory, Vendor
from backend.core.rules.base import (
    REASON_BAD_VALUE,
    REASON_NO_RULE,
    Block,
    BlockHandler,
    Line,
    LineKind,
    LineStatus,
    ParseContext,
)

D, T = SyntaxCategory.DIRECT, SyntaxCategory.TRANSFORM

REASON_DOMAIN_LOOKUP = (
    "Huawei VRP ไม่เปิดการแปลงชื่อผ่าน DNS (domain lookup) เป็นค่าเริ่มต้นอยู่แล้ว จึงไม่ต้องสั่งปิด"
)
REASON_IP_ROUTING = (
    "Huawei VRP (สวิตช์ Layer 3) เปิดการ route IPv4 เป็นค่าเริ่มต้นอยู่แล้ว และไม่มีคำสั่ง ip routing"
)
REASON_TOP_LEVEL_EXIT = "ไฟล์ผลลัพธ์ปิดท้ายด้วยคำสั่งออกจากโหมดตั้งค่า (end/return) ให้อยู่แล้ว"
REASON_LOGGING_SYNCHRONOUS = (
    "Huawei VRP ไม่ขัดจังหวะคำสั่งที่กำลังพิมพ์ด้วยข้อความ log บน console/VTY เป็นค่าเริ่มต้นอยู่แล้ว"
)
REASON_ENABLE = (
    "Huawei VRP ไม่มีโหมด user/privileged exec แยกกัน สิทธิ์ควบคุมด้วย user privilege level"
)
REASON_AAA_NEW_MODEL = (
    "Huawei VRP เปิดใช้งาน AAA เป็นค่าเริ่มต้นอยู่แล้ว และไม่มีคำสั่งเปิด AAA แยก (ไม่มี aaa-enable)"
)
REASON_AAA_TACACS_GROUP = (
    "Huawei VRP ใช้ hwtacacs-server template <name> โดยตรง ไม่มีคำสั่งสร้างกลุ่มเซิร์ฟเวอร์แยก (ไม่มี acs-group)"
)
REASON_SNMP_AGENT = (
    "Cisco เปิด SNMP agent ให้อัตโนมัติเมื่อมีคำสั่ง snmp-server ใด ๆ จึงไม่มีคำสั่งเปิดบริการแยก"
)
REASON_SNMP_SYS_INFO_VERSION = (
    "Cisco IOS-XE เปิด SNMP แต่ละเวอร์ชันเองตามคำสั่งที่ตั้ง: SNMPv3 เปิดใช้งานและสร้าง Engine ID ภายใน (local engine ID) "
    "ให้อัตโนมัติเมื่อมี snmp-server group ... v3 (v1/v2c เปิดเมื่อมี community) จึงไม่มีคำสั่งเลือกเวอร์ชันแยก "
    "— ห้ามใช้ snmp-server engineID local โดยไม่มีค่า Engine ID ฐานสิบหก (Cisco จะแจ้ง % Incomplete command)"
)
REASON_SERVICE_PASSWORD_ENCRYPTION = (
    "Huawei VRP เข้ารหัสรหัสผ่านที่ตั้งด้วย cipher ให้อัตโนมัติเป็นค่าเริ่มต้นอยู่แล้ว"
)
REASON_SHOW_RUN_BOILERPLATE = (
    "บรรทัดหัวข้อจากผลลัพธ์ show running-config ไม่ใช่คำสั่งตั้งค่า"
)

# Cisco lines that are redundant on Huawei wherever they appear: at top level and inside
# any block (also blocks no rule claims, e.g. `line con 0`), so hybrid never sends them to AI.
CISCO_NOT_NEEDED_ANYWHERE: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"^logging\s+synchronous(\s|$)", re.IGNORECASE), REASON_LOGGING_SYNCHRONOUS),
]


def cisco_not_needed_reason(body: str) -> Optional[str]:
    """Reason when a Cisco line is "ไม่ต้องใช้คำสั่งนี้" wherever it appears, else None."""
    for pattern, reason in CISCO_NOT_NEEDED_ANYWHERE:
        if pattern.match(body):
            return reason
    return None

_CISCO_COMMENT = re.compile(r"^!+\s*(.*)$")
_HUAWEI_COMMENT = re.compile(r"^[#!]+\s*(.*)$")  # VRP output also uses "!Software Version ..."


def comment_body(body: str, vendor: Vendor) -> Optional[str]:
    """Text of a comment line ("" for a bare separator); None if the line is not a comment."""
    m = (_CISCO_COMMENT if vendor is Vendor.CISCO_IOS_XE else _HUAWEI_COMMENT).match(body)
    return m[1].strip() if m else None


def _abbrev(word: str, full: str, minimum: int) -> bool:
    word = word.lower()
    return len(word) >= minimum and full.startswith(word)


def is_cisco_configure_terminal(body: str) -> bool:
    """`configure terminal` and its abbreviations (`conf t`, `config term`, ...)."""
    words = body.split()
    return len(words) == 2 and _abbrev(words[0], "configure", 4) and _abbrev(words[1], "terminal", 1)


def is_huawei_system_view(body: str) -> bool:
    """`system-view` and its abbreviations (`sys`, `system`, ...)."""
    words = body.split()
    return len(words) == 1 and _abbrev(words[0], "system-view", 3)


# A line rule: (predicate on the body, action(ctx, line) -> category or None for not-needed).
_LineRule = tuple[Callable[[str], bool], Callable[[ParseContext, Line], Optional[SyntaxCategory]]]


def _regex(pattern: str) -> Callable[[str], bool]:
    compiled = re.compile(pattern, re.IGNORECASE)
    return lambda body: compiled.match(body) is not None


def _capture(pattern: str, field: str) -> _LineRule:
    """hostname / domain / SNMP location: store the single argument on the IR."""
    compiled = re.compile(pattern, re.IGNORECASE)

    def action(ctx: ParseContext, line: Line) -> SyntaxCategory:
        setattr(ctx.ir, field, compiled.match(line.body)[1])
        ctx.ir.field_lines[field] = line.no
        return D

    return (lambda body: compiled.match(body) is not None), action


# SNMP MIB view. The OID is a numeric OID or a MIB object name; Cisco wildcard OIDs (`*`)
# have no Huawei equivalent without a mask, so they do not match and stay unconverted.
_OID = r"([A-Za-z0-9][A-Za-z0-9.\-]*)"


def _snmp_view(pattern: str, name_group: int, oid_group: int, kind_group: int) -> _LineRule:
    """`snmp-server view <name> <oid> included|excluded` <-> `snmp-agent mib-view included|excluded <name> <oid>`."""
    compiled = re.compile(pattern, re.IGNORECASE)

    def action(ctx: ParseContext, line: Line) -> SyntaxCategory:
        m = compiled.match(line.body)
        ctx.ir.snmp_views.append(SnmpViewIR(
            name=m[name_group], oid=m[oid_group], included=m[kind_group].lower() == "included",
            source_line=line.no,
        ))
        return T

    return (lambda body: compiled.match(body) is not None), action


def _mark(field: str, category: SyntaxCategory) -> Callable[[ParseContext, Line], SyntaxCategory]:
    def action(ctx: ParseContext, line: Line) -> SyntaxCategory:
        ctx.ir.field_lines[field] = line.no
        return category

    return action


def _plain(category: SyntaxCategory) -> Callable[[ParseContext, Line], SyntaxCategory]:
    return lambda ctx, line: category


def _not_needed(reason: str) -> Callable[[ParseContext, Line], None]:
    def action(ctx: ParseContext, line: Line) -> None:
        ctx.not_needed(line, reason, ctx.ir.notes)

    return action


def _system_handler(name: str, rules: list[_LineRule]) -> BlockHandler:
    def handler(block: Block, ctx: ParseContext) -> bool:
        line = block.header
        for matches, action in rules:
            if matches(line.body):
                break
        else:
            return False
        category = action(ctx, line)
        if category is not None:
            ctx.rule(line, category)
        ctx.unconverted_children(block, REASON_NO_RULE, ctx.ir.notes)
        return True

    handler.__name__ = name
    return handler


cisco_system = _system_handler(
    "cisco_system",
    [
        _capture(r"^hostname\s+(\S+)$", "hostname"),
        _capture(r"^ip\s+domain[-\s]name\s+(\S+)$", "domain_name"),
        _capture(r"^snmp-server\s+location\s+(\S.*)$", "snmp_location"),
        _snmp_view(rf"^snmp-server\s+view\s+(\S+)\s+{_OID}\s+(included|excluded)$", 1, 2, 3),
        (_regex(r"^ip\s+routing$"), _not_needed(REASON_IP_ROUTING)),
        (is_cisco_configure_terminal, _mark("config_mode", D)),
        (_regex(r"^end$"), _plain(D)),
        (_regex(r"^exit$"), _not_needed(REASON_TOP_LEVEL_EXIT)),
        (_regex(r"^no\s+ip\s+domain[-\s]lookup$"), _not_needed(REASON_DOMAIN_LOOKUP)),
        (_regex(r"^enable$"), _not_needed(REASON_ENABLE)),
        (_regex(r"^service\s+password-encryption$"), _not_needed(REASON_SERVICE_PASSWORD_ENCRYPTION)),
        (_regex(r"^aaa\s+new-model$"), _not_needed(REASON_AAA_NEW_MODEL)),
        (_regex(r"^building\s+configuration\s*\.\.\.$"), _not_needed(REASON_SHOW_RUN_BOILERPLATE)),
        (_regex(r"^current\s+configuration\s*:\s*\d+\s+bytes$"), _not_needed(REASON_SHOW_RUN_BOILERPLATE)),
        (_regex(r"^version\s+\d+(\.\w+)*$"), _not_needed(REASON_SHOW_RUN_BOILERPLATE)),
        (lambda body: cisco_not_needed_reason(body) is not None,
         lambda ctx, line: ctx.not_needed(line, cisco_not_needed_reason(line.body), ctx.ir.notes)),
        (_regex(r"^(wr(ite)?(\s+mem(ory)?)?|copy\s+run(ning-config)?\s+start(up-config)?)$"), _mark("save", T)),
    ],
)
huawei_system = _system_handler(
    "huawei_system",
    [
        _capture(r"^sysname\s+(\S+)$", "hostname"),
        _capture(r"^dns\s+domain\s+(\S+)$", "domain_name"),
        _capture(r"^snmp-agent\s+sys-info\s+location\s+(\S.*)$", "snmp_location"),
        _snmp_view(rf"^snmp-agent\s+mib-view\s+(included|excluded)\s+(\S+)\s+{_OID}$", 2, 3, 1),
        (is_huawei_system_view, _mark("config_mode", D)),
        (_regex(r"^return$"), _plain(D)),
        (_regex(r"^quit$"), _not_needed(REASON_TOP_LEVEL_EXIT)),
        (_regex(r"^snmp-agent$"), _not_needed(REASON_SNMP_AGENT)),
        (_regex(r"^snmp-agent\s+sys-info\s+version(?:\s+(?:v1|v2c|v3|all))+$"), _not_needed(REASON_SNMP_SYS_INFO_VERSION)),
        (_regex(r"^save(\s+force)?$"), _mark("save", T)),
    ],
)

# ----------------------------------------------------------------------------- banners

_CISCO_BANNER = re.compile(r"^banner\s+(motd|login)\s+(\S.*)$", re.IGNORECASE)
_HUAWEI_BANNER = re.compile(r"^header\s+(shell|login)\s+information\s+(\S.*)$", re.IGNORECASE)
_BANNER_KIND = {"motd": "motd", "login": "login", "shell": "motd"}


def _banner_match(body: str, vendor: Vendor) -> Optional[re.Match[str]]:
    return (_CISCO_BANNER if vendor is Vendor.CISCO_IOS_XE else _HUAWEI_BANNER).match(body)


def _split_delimiter(rest: str) -> tuple[str, str]:
    """`rest` starts at the delimiter. `^C` (how IOS shows the ETX character) is one delimiter."""
    if rest.startswith("^C"):
        return "^C", rest[2:]
    return rest[0], rest[1:]


def banner_open(body: str, vendor: Vendor) -> Optional[str]:
    """Delimiter of a banner whose text continues on the next lines; None if it is not a
    banner or the banner closes on its own line. Used by the parser to keep the text lines
    (which may look like comments or commands) together with the banner header."""
    m = _banner_match(body, vendor)
    if not m:
        return None
    delimiter, remainder = _split_delimiter(m[2])
    return None if delimiter in remainder else delimiter


def banner_closes(text: str, delimiter: str) -> bool:
    return delimiter in text


def banner_header(body: str, vendor: Vendor) -> Optional[str]:
    """Only the keywords and the delimiter of a banner header (`banner motd ^C`,
    `header login information "`), none of its text: stands in for a header line that
    strip_secrets removed, so the banner still opens and its text lines stay banner text."""
    m = _banner_match(body, vendor)
    if not m:
        return None
    return body[: m.start(2)] + _split_delimiter(m[2])[0]


def _banner_handler(name: str, vendor: Vendor) -> BlockHandler:
    def handler(block: Block, ctx: ParseContext) -> bool:
        m = _banner_match(block.header.body, vendor)
        if not m:
            return False
        delimiter, remainder = _split_delimiter(m[2])
        texts: list[str] = []
        closed = False
        if delimiter in remainder:
            head, tail = remainder.split(delimiter, 1)
            texts.append(head)
            closed = not tail.strip()
        else:
            texts.append(remainder)
            for child in block.children:
                if delimiter in child.header.body:
                    head, tail = child.header.body.split(delimiter, 1)
                    texts.append(head)
                    closed = not tail.strip() and child is block.children[-1]
                    break
                texts.append(child.header.body)
        if not closed:
            ctx.unconverted_block(block, REASON_BAD_VALUE, ctx.ir.notes)
            return True
        # A delimiter on its own line leaves an empty first/last entry, not banner text.
        if block.children and not texts[0].strip():
            texts = texts[1:]
        if block.children and texts and not texts[-1].strip():
            texts = texts[:-1]
        ctx.ir.banners.append(
            BannerIR(
                kind=_BANNER_KIND[m[1].lower()],
                lines=[t.rstrip() for t in texts],
                delimiter=delimiter if len(delimiter) == 1 else None,
                source_lines=[l.no for l in block.lines()],
            )
        )
        ctx.rule(block.header, T)
        for child in block.children:
            if child.header.body.strip():
                ctx.rule(child.header, T)
            else:
                ctx.status[child.header.no] = LineStatus(LineKind.IGNORED, "")
        return True

    handler.__name__ = name
    return handler


cisco_banner = _banner_handler("cisco_banner", Vendor.CISCO_IOS_XE)

_CISCO_TACACS_GROUP = re.compile(r"^aaa\s+group\s+server\s+tacacs\+\s+\S+$", re.IGNORECASE)


def cisco_aaa_tacacs_group(block: Block, ctx: ParseContext) -> bool:
    """`aaa group server tacacs+ <name>` (and its `server name ...` children) -> "ไม่ต้องใช้คำสั่งนี้":
    VRP references the `hwtacacs-server template <name>` directly, there is no group object."""
    if not _CISCO_TACACS_GROUP.match(block.header.body):
        return False
    for line in block.lines():
        if line.no not in ctx.status:
            ctx.not_needed(line, REASON_AAA_TACACS_GROUP, ctx.ir.notes)
    return True
huawei_banner = _banner_handler("huawei_banner", Vendor.HUAWEI_VRP)

CISCO_HANDLERS: list[BlockHandler] = [cisco_system, cisco_banner, cisco_aaa_tacacs_group]
HUAWEI_HANDLERS: list[BlockHandler] = [huawei_system, huawei_banner]
