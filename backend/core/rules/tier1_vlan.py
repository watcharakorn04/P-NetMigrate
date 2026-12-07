"""Tier 1 — VLAN & switchport rules (proposal §2.3.1 item 1.3.2).

  vlan <id> + name <n>                    <-> vlan <id> + description <n>        (D)
  vlan 10,20,30-32 (no name)              <-> vlan batch 10 20 30 to 32          (T, expanded per VLAN)
  switchport mode access|trunk            <-> port link-type access|trunk        (D)
  switchport access vlan <id>             <-> port default vlan <id>             (D)
  switchport trunk allowed vlan 10,30-35  <-> port trunk allow-pass vlan 10 30 to 35  (T)
  spanning-tree portfast [edge]           <-> stp edged-port enable              (D)
  switchport trunk encapsulation dot1q     -> "ไม่ต้องใช้คำสั่งนี้" (Huawei is 802.1Q only)
  switchport nonegotiate                   -> "ไม่ต้องใช้คำสั่งนี้" (Huawei VRP has no DTP; never
                                              `undo negotiation auto`, which disables Ethernet
                                              speed/duplex auto-negotiation instead)
  switchport port-security                <-> port-security enable               (D)
  switchport port-security maximum <n>    <-> port-security max-mac-num <n>      (D; never max-mac-number)
  switchport port-security violation protect|restrict|shutdown
                                          <-> port-security protect-action protect|restrict|error-down (T)
  switchport port-security mac-address sticky <-> port-security mac-address sticky (D)
  ip dhcp snooping trust                  <-> dhcp snooping trusted              (D)
  no ip dhcp snooping trust               <-> undo dhcp snooping trusted         (D)
  spanning-tree bpduguard enable (interface / interface range)
                                           -> intentional "แปลงไม่ได้" (not a target default, the
                                              per-port protection is lost): on Huawei S-series
                                              `stp bpdu-protection` is a system-view command that
                                              protects every `stp edged-port enable` port; it is
                                              never written inside interface / port-group views
                                              (global Cisco `spanning-tree portfast bpduguard default`
                                              <-> `stp bpdu-protection`, see tier2_services)
  (Huawei, inside `vlan <id>`) dhcp snooping enable -> Cisco ip dhcp snooping vlan <list> (S)
  (Huawei, inside `vlan <id>`) arp anti-attack check user-bind enable
                                -> Cisco ip arp inspection vlan <list> (S, one global line)
  (Huawei, inside `vlan <id>`) ip source check user-bind enable
                                -> intentional "แปลงไม่ได้" (REASON_IPSG_VLAN: Cisco IPSG is per interface;
                                   `ip verify source` is invalid in Cisco `vlan <id>` mode)
  stp edged-port disable                 <-> no spanning-tree portfast           (D)
  ip source check user-bind enable       <-> ip verify source  (interface)       (D)
  arp anti-attack check user-bind trust   -> ip arp inspection trust (interface) (D)
  storm-control broadcast|multicast|unicast level <max> [<min>]
                                          <-> storm-control <type> min-rate percent <min> max-rate percent <max> (T)
                                              (ALWAYS `percent`: bare numbers are pps on Huawei VRP;
                                              whole percentages 1–100 only, never rounded)
  switchport voice vlan <id>              <-> voice-vlan <id> enable             (D; renderer warns that
                                              access + voice needs a Huawei hybrid port)

Huawei voice VLAN hybrid port -> Cisco access port (S, the inverse of the Cisco -> Huawei
hybrid normalization), only when every hybrid line fits the voice pattern:
  port link-type hybrid                    -> switchport mode access
  port hybrid pvid vlan <pvid>             -> switchport access vlan <pvid>
  port hybrid untagged vlan <pvid>         -> "ไม่ต้องใช้คำสั่งนี้" (REASON_VOICE_HYBRID_ABSORBED)
  port hybrid tagged vlan <voice_id>       -> "ไม่ต้องใช้คำสั่งนี้" (REASON_VOICE_HYBRID_ABSORBED)
  (with `voice-vlan <voice_id> enable` -> switchport voice vlan <voice_id>)

Intentionally unconverted (§2.3.2 item 7): `vlan 10,20` followed by `name X`,
`port trunk allow-pass vlan all`, `port link-type hybrid` (outside the voice VLAN pattern above).
"""

from __future__ import annotations

import re
from typing import Optional

from backend.core.ir import DhcpSnoopingIR, InterfaceIR, StormControlIR, SyntaxCategory, VlanIR
from backend.core.rules.base import (
    CISCO_EXIT_RULES,
    HUAWEI_EXIT_RULES,
    REASON_BAD_VALUE,
    REASON_NO_RULE,
    Block,
    BlockHandler,
    Line,
    LineKind,
    ParseContext,
    apply_child_rules,
    compile_rules,
    reason_intentional,
    reason_not_supported,
)

D, T = SyntaxCategory.DIRECT, SyntaxCategory.TRANSFORM
MIN_VLAN, MAX_VLAN = 1, 4094

# Not a target default: the VLAN loses IP Source Guard unless the admin configures the ports, so the
# line is intentional "แปลงไม่ได้" (pre-scan does not count it as covered; hybrid never auto-sends it).
REASON_IPSG_VLAN = reason_intentional(
    "IP Source Guard ของ Cisco ตั้งได้เฉพาะที่ interface (ip verify source) ไม่มีใน vlan <id> mode "
    "(% Invalid input detected) — กรุณาสั่ง ip verify source ที่พอร์ต access ของ VLAN นี้เอง "
    "/ Cisco IP Source Guard is per interface only: apply 'ip verify source' on the access ports of this VLAN"
)
REASON_BAD_VLAN = "หมายเลข VLAN ไม่ถูกต้อง (ต้องอยู่ระหว่าง 1–4094)"
REASON_VLAN_LIST_WITH_NAME = reason_intentional(
    "คำสั่ง vlan หลายหมายเลขที่ตามด้วย name จะตั้งชื่อเดียวกันให้ทุก VLAN ซึ่งแปลงตรง ๆ ไม่ได้โดยไม่เปลี่ยนความหมาย"
)
REASON_ALLOW_ALL = reason_intentional(
    'ระบบเก็บรายการ VLAN เป็นหมายเลขที่ระบุชัดทีละตัว จึงไม่มีที่ให้เก็บคำว่า "ทั้งหมด"'
)
REASON_HYBRID = reason_intentional("Cisco ไม่มีพอร์ตแบบ hybrid ที่ความหมายตรงกัน")
REASON_DOT1Q = "Huawei รองรับเฉพาะ 802.1Q อยู่แล้ว จึงไม่ต้องกำหนด encapsulation"
REASON_NONEGOTIATE = (
    "Huawei VRP ไม่มีโปรโตคอล DTP จึงไม่ต้องปิดการเจรจา trunk "
    "(ห้ามแปลงเป็น undo negotiation auto ซึ่งเป็นการปิด auto-negotiation ความเร็ว/duplex ของพอร์ต)"
)
# Not a target default: Huawei has no per-port BPDU guard and does not protect ports unless
# `stp bpdu-protection` is set, so the line is intentional "แปลงไม่ได้", never "ไม่ต้องใช้คำสั่งนี้".
REASON_BPDUGUARD_INTERFACE = reason_intentional(
    "Huawei S-series ไม่มี BPDU guard รายพอร์ต — stp bpdu-protection เป็นคำสั่งระดับ system-view เท่านั้น "
    "(ป้องกันทุกพอร์ตที่ตั้ง stp edged-port enable) จึงไม่ใส่ไว้ใน interface/port-group — "
    "หากต้องการให้ตั้ง stp bpdu-protection ที่ system-view เอง "
    "(ต้นทาง Cisco: spanning-tree portfast bpduguard default ระบบแปลงให้อัตโนมัติ)"
)
REASON_STORM_FRACTION = reason_intentional(
    "Huawei รับค่า storm-control แบบเปอร์เซ็นต์เป็นจำนวนเต็มเท่านั้น ระบบไม่ปัดเศษค่าให้ "
    "กรุณาระบุเป็นจำนวนเต็ม (1–100) แล้วแปลงใหม่"
)
REASON_VOICE_HYBRID_ABSORBED = (
    "Cisco รองรับ Voice VLAN (tagged) และ Data VLAN (untagged) บนพอร์ต access ได้เองด้วย "
    "switchport voice vlan และ switchport access vlan — ไม่ต้องใช้คำสั่ง trunk / allowed VLAN"
)
MAX_PORT_SECURITY_MACS = 4096
_PORT_SECURITY_ACTION = {"protect": "protect", "restrict": "restrict", "shutdown": "shutdown", "error-down": "shutdown"}


# ----------------------------------------------------------------------------- VLAN list syntax


def _valid(ids: list[int]) -> Optional[list[int]]:
    if not ids or any(not MIN_VLAN <= i <= MAX_VLAN for i in ids):
        return None
    return sorted(set(ids))


def parse_cisco_vlan_list(text: str) -> Optional[list[int]]:
    """'10,20,30-35' -> [10, 20, 30, ..., 35]; None if malformed."""
    ids: list[int] = []
    for token in text.split(","):
        m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", token)
        if not m:
            return None
        lo, hi = int(m[1]), int(m[2] or m[1])
        if hi < lo:
            return None
        ids.extend(range(lo, hi + 1))
    return _valid(ids)


def parse_huawei_vlan_list(text: str) -> Optional[list[int]]:
    """'10 20 30 to 35' -> [10, 20, 30, ..., 35]; None if malformed."""
    tokens = text.split()
    ids: list[int] = []
    i = 0
    while i < len(tokens):
        if not tokens[i].isdigit():
            return None
        lo = int(tokens[i])
        if i + 2 < len(tokens) and tokens[i + 1].lower() == "to" and tokens[i + 2].isdigit():
            hi = int(tokens[i + 2])
            if hi < lo:
                return None
            ids.extend(range(lo, hi + 1))
            i += 3
        else:
            ids.append(lo)
            i += 1
    return _valid(ids)


def _runs(ids: list[int]) -> list[tuple[int, int]]:
    runs: list[tuple[int, int]] = []
    for i in sorted(set(ids)):
        if runs and i == runs[-1][1] + 1:
            runs[-1] = (runs[-1][0], i)
        else:
            runs.append((i, i))
    return runs


def _format(ids: list[int], sep: str, range_fmt: str) -> str:
    parts: list[str] = []
    for lo, hi in _runs(ids):
        if hi - lo >= 2:
            parts.append(range_fmt.format(lo=lo, hi=hi))
        else:
            parts.extend(str(i) for i in range(lo, hi + 1))
    return sep.join(parts)


def format_cisco_vlan_list(ids: list[int]) -> str:
    return _format(ids, ",", "{lo}-{hi}")


def format_huawei_vlan_list(ids: list[int]) -> str:
    return _format(ids, " ", "{lo} to {hi}")


# ----------------------------------------------------------------------------- VLAN blocks


def _vlan(ctx: ParseContext, vlan_id: int, line: Line) -> VlanIR:
    for v in ctx.ir.vlans:
        if v.vlan_id == vlan_id:
            break
    else:
        v = VlanIR(vlan_id=vlan_id)
        ctx.ir.vlans.append(v)
    v.source_lines.append(line.no)
    return v


def _set_vlan_name(m: re.Match, line: Line, ctx: ParseContext, vlan: VlanIR) -> None:
    vlan.name = m[m.lastindex]
    vlan.field_lines["name"] = line.no
    ctx.rule(line, D)


_CISCO_VLAN = re.compile(r"^vlan\s+([\d,\-\s]+)$", re.IGNORECASE)
_CISCO_VLAN_CHILD = compile_rules([(r"^name\s+(.+)$", _set_vlan_name)]) + CISCO_EXIT_RULES
_HUAWEI_VLAN = re.compile(r"^vlan\s+(\d+)$", re.IGNORECASE)
_HUAWEI_VLAN_BATCH = re.compile(r"^vlan\s+batch\s+(.+)$", re.IGNORECASE)


def _vlan_dhcp_snooping(m: re.Match, line: Line, ctx: ParseContext, vlan: VlanIR) -> None:
    """Huawei per-VLAN `dhcp snooping enable` (inside `vlan <id>`) -> IR DHCP snooping VLAN list."""
    snooping = ctx.ir.dhcp_snooping or DhcpSnoopingIR()
    ctx.ir.dhcp_snooping = snooping
    if vlan.vlan_id not in snooping.vlans:
        snooping.vlans = sorted({*snooping.vlans, vlan.vlan_id})
    snooping.field_lines.setdefault("vlans", line.no)
    ctx.rule(line, SyntaxCategory.STRUCTURAL)


def _vlan_dai(m: re.Match, line: Line, ctx: ParseContext, vlan: VlanIR) -> None:
    """Huawei per-VLAN `arp anti-attack check user-bind enable` -> IR DAI VLAN list (one global Cisco
    `ip arp inspection vlan <list>`)."""
    if vlan.vlan_id not in ctx.ir.dai_vlans:
        ctx.ir.dai_vlans = sorted({*ctx.ir.dai_vlans, vlan.vlan_id})
    ctx.ir.field_lines.setdefault("dai_vlans", line.no)
    ctx.rule(line, SyntaxCategory.STRUCTURAL)


def _vlan_ipsg(m: re.Match, line: Line, ctx: ParseContext, vlan: VlanIR) -> None:
    ctx.unconverted(line, REASON_IPSG_VLAN, vlan.notes)


_HUAWEI_VLAN_CHILD = compile_rules(
    [
        (r"^(description|name)\s+(.+)$", _set_vlan_name),
        (r"^dhcp\s+snooping\s+enable$", _vlan_dhcp_snooping),
        (r"^arp\s+anti-attack\s+check\s+user-bind\s+enable$", _vlan_dai),
        (r"^ip\s+source\s+check\s+user-bind\s+enable$", _vlan_ipsg),
    ]
) + HUAWEI_EXIT_RULES


def cisco_vlan(block: Block, ctx: ParseContext) -> bool:
    m = _CISCO_VLAN.match(block.header.body)
    if not m:
        return False
    ids = parse_cisco_vlan_list(m[1])
    if ids is None:
        ctx.unconverted_block(block, REASON_BAD_VLAN, ctx.ir.notes)
        return True
    is_list = not m[1].strip().isdigit()
    if is_list and any(re.match(r"^name\b", c.header.body, re.IGNORECASE) for c in block.children):
        ctx.unconverted_block(block, REASON_VLAN_LIST_WITH_NAME, ctx.ir.notes)
        return True
    vlans = [_vlan(ctx, i, block.header) for i in ids]
    ctx.rule(block.header, T if is_list else D)
    if is_list:
        ctx.unconverted_children(block, REASON_NO_RULE, ctx.ir.notes)
    else:
        apply_child_rules(block, ctx, _CISCO_VLAN_CHILD, vlans[0], vlans[0].notes)
    return True


def huawei_vlan(block: Block, ctx: ParseContext) -> bool:
    if m := _HUAWEI_VLAN_BATCH.match(block.header.body):
        ids = parse_huawei_vlan_list(m[1])
        if ids is None:
            ctx.unconverted_block(block, REASON_BAD_VLAN, ctx.ir.notes)
            return True
        for i in ids:
            _vlan(ctx, i, block.header)
        ctx.rule(block.header, T)
        ctx.unconverted_children(block, REASON_NO_RULE, ctx.ir.notes)
        return True
    if m := _HUAWEI_VLAN.match(block.header.body):
        ids = _valid([int(m[1])])
        if ids is None:
            ctx.unconverted_block(block, REASON_BAD_VLAN, ctx.ir.notes)
            return True
        vlan = _vlan(ctx, ids[0], block.header)
        ctx.rule(block.header, D)
        apply_child_rules(block, ctx, _HUAWEI_VLAN_CHILD, vlan, vlan.notes)
        return True
    return False


# ----------------------------------------------------------------------------- switchport (interface children)


def _set(iface: InterfaceIR, attr: str, value, line: Line) -> None:
    setattr(iface, attr, value)
    iface.field_lines[attr] = line.no


def _mode(m, line, ctx, iface):
    _set(iface, "port_mode", m[1].lower(), line)
    ctx.rule(line, D)


def _access_vlan(m, line, ctx, iface):
    ids = _valid([int(m[1])])
    if ids is None:
        ctx.unconverted(line, REASON_BAD_VLAN, iface.notes)
        return
    _set(iface, "access_vlan", ids[0], line)
    ctx.rule(line, D)


def _trunk_list(parser, accumulate: bool):
    def fn(m, line, ctx, iface):
        ids = parser(m[1])
        if ids is None:
            ctx.unconverted(line, REASON_BAD_VLAN, iface.notes)
            return
        if accumulate and iface.trunk_allowed_vlans:  # Huawei allow-pass lines add up
            ids = sorted(set(iface.trunk_allowed_vlans) | set(ids))
        _set(iface, "trunk_allowed_vlans", ids, line)
        ctx.rule(line, T)

    return fn


def _stp_edge(m, line, ctx, iface):
    _set(iface, "stp_edge", True, line)
    ctx.rule(line, D)


def _stp_edge_off(m, line, ctx, iface):
    """Huawei `stp edged-port disable` <-> Cisco `no spanning-tree portfast` (never
    `spanning-tree portfast disable`, which IOS-XE rejects)."""
    _set(iface, "stp_edge", False, line)
    ctx.rule(line, D)


def _not_needed_dot1q(m, line, ctx, iface):
    ctx.not_needed(line, REASON_DOT1Q, iface.notes)


def _not_needed_nonegotiate(m, line, ctx, iface):
    ctx.not_needed(line, REASON_NONEGOTIATE, iface.notes)


def _unconverted_bpduguard(m, line, ctx, iface):
    ctx.unconverted(line, REASON_BPDUGUARD_INTERFACE, iface.notes)


def _flag(attr: str, value: bool = True):
    def fn(m, line, ctx, iface):
        _set(iface, attr, value, line)
        ctx.rule(line, D)

    return fn


def _port_security_max(m, line, ctx, iface):
    value = int(m[1])
    if not 1 <= value <= MAX_PORT_SECURITY_MACS:
        ctx.unconverted(line, REASON_BAD_VALUE, iface.notes)
        return
    _set(iface, "port_security_max", value, line)
    ctx.rule(line, D)


def _port_security_action(m, line, ctx, iface):
    _set(iface, "port_security_action", _PORT_SECURITY_ACTION[m[1].lower()], line)
    ctx.rule(line, T)


def _unconverted(reason: str):
    def fn(m, line, ctx, iface):
        ctx.unconverted(line, reason, iface.notes)

    return fn


def _voice_vlan(m, line, ctx, iface):
    ids = _valid([int(m[1])])
    if ids is None:
        ctx.unconverted(line, REASON_BAD_VLAN, iface.notes)
        return
    _set(iface, "voice_vlan", ids[0], line)
    ctx.rule(line, D)


def _hybrid_line(kind: str):
    """Huawei hybrid-port lines stay "แปลงไม่ได้" unless the voice VLAN finalizer absorbs them."""
    reason = REASON_HYBRID if kind == "link" else REASON_NO_RULE

    def fn(m, line, ctx, iface):
        records: dict[int, dict] = ctx.data.setdefault("huawei_hybrid", {})
        record = records.setdefault(id(iface), {"iface": iface, "lines": []})
        record["lines"].append((kind, m[1] if m.lastindex else None, line))
        ctx.unconverted(line, reason, iface.notes)
        ctx.add_finalizer(_finalize_voice_hybrid)

    return fn


def _promote(ctx: ParseContext, iface: InterfaceIR, line: Line, kind: LineKind, reason: Optional[str] = None) -> None:
    """Re-label an unconverted hybrid line (finalizer only)."""
    iface.notes = [n for n in iface.notes if n.source_line != line.no]
    if kind is LineKind.NOT_NEEDED:
        ctx.not_needed(line, reason or "", iface.notes)
        iface.notes.sort(key=lambda n: n.source_line)
    else:
        ctx.rule(line, SyntaxCategory.STRUCTURAL)


def _finalize_voice_hybrid(ctx: ParseContext) -> None:
    """A Huawei voice port (`voice-vlan <v> enable`) whose hybrid lines are exactly
    `port link-type hybrid` / `port hybrid pvid vlan <p>` / `port hybrid untagged vlan <p>` /
    `port hybrid tagged vlan <v>` is a Cisco access port with a voice VLAN (see module docstring).
    Anything else (extra VLANs, trunk / default VLAN set too) stays "แปลงไม่ได้" for review."""
    for record in ctx.data.get("huawei_hybrid", {}).values():
        iface: InterfaceIR = record["iface"]
        voice = iface.voice_vlan
        if voice is None or iface.port_mode is not None:
            continue
        lines = record["lines"]
        pvids = [_valid([int(v)]) for k, v, _ in lines if k == "pvid"]
        if any(p is None for p in pvids) or len({p[0] for p in pvids}) > 1:
            continue
        pvid = pvids[0][0] if pvids else None
        if pvid is not None and iface.access_vlan not in (None, pvid):
            continue
        expected = {"tagged": voice, "untagged": pvid}
        if not all(k in ("link", "pvid") or parse_huawei_vlan_list(v) == [expected[k]] for k, v, _ in lines):
            continue
        ctx.current_rule = "huawei_voice_hybrid"
        for kind, _, line in lines:
            if kind == "link":
                _set(iface, "port_mode", "access", line)
                _promote(ctx, iface, line, LineKind.RULE)
            elif kind == "pvid":
                _set(iface, "access_vlan", pvid, line)
                _promote(ctx, iface, line, LineKind.RULE)
            else:
                _promote(ctx, iface, line, LineKind.NOT_NEEDED, REASON_VOICE_HYBRID_ABSORBED)
        ctx.current_rule = None


_PERCENT = re.compile(r"(\d{1,3})(?:\.(\d+))?")


def _percent(text: str) -> tuple[Optional[int], bool]:
    """'10' / '10.00' -> (10, False); '10.5' -> (None, True) (fraction); out of 1–100 -> (None, False)."""
    m = _PERCENT.fullmatch(text)
    if not m:
        return None, False
    if m[2] and int(m[2]) != 0:
        return None, True
    value = int(m[1])
    return (value if 1 <= value <= 100 else None), False


def _store_storm(iface: InterfaceIR, traffic: str, high: int, low: int, line: Line, ctx: ParseContext) -> None:
    iface.storm_control = [s for s in iface.storm_control if s.traffic != traffic]
    iface.storm_control.append(StormControlIR(traffic=traffic, max_percent=high, min_percent=low, source_line=line.no))
    ctx.rule(line, T)


def _cisco_storm(m, line, ctx, iface):
    high, high_fraction = _percent(m[2])
    low, low_fraction = _percent(m[3]) if m[3] else (high, high_fraction)
    if high_fraction or low_fraction:
        ctx.unconverted(line, REASON_STORM_FRACTION, iface.notes)
        return
    if high is None or low is None or low > high:
        ctx.unconverted(line, REASON_BAD_VALUE, iface.notes)
        return
    _store_storm(iface, m[1].lower(), high, low, line, ctx)


def _huawei_storm(m, line, ctx, iface):
    low, _ = _percent(m[2])
    high, _ = _percent(m[3])
    if high is None or low is None or low > high:
        ctx.unconverted(line, REASON_BAD_VALUE, iface.notes)
        return
    _store_storm(iface, m[1].lower(), high, low, line, ctx)


CISCO_SWITCHPORT_RULES = compile_rules(
    [
        (r"^switchport\s+mode\s+(access|trunk)$", _mode),
        (r"^switchport\s+access\s+vlan\s+(\d+)$", _access_vlan),
        (r"^switchport\s+trunk\s+allowed\s+vlan\s+([\d,\-]+)$", _trunk_list(parse_cisco_vlan_list, False)),
        (r"^switchport\s+trunk\s+allowed\s+vlan\s+(all|none|add|remove|except)\b",
         _unconverted(reason_not_supported("รายการ VLAN แบบ all/none/add/remove/except"))),
        (r"^switchport\s+trunk\s+encapsulation\s+dot1q$", _not_needed_dot1q),
        (r"^switchport\s+nonegotiate$", _not_needed_nonegotiate),
        (r"^spanning-tree\s+portfast(\s+edge)?$", _stp_edge),
        (r"^no\s+spanning-tree\s+portfast(\s+edge)?$", _stp_edge_off),
        (r"^ip\s+verify\s+source$", _flag("ip_source_guard")),
        (r"^spanning-tree\s+bpduguard\s+enable$", _unconverted_bpduguard),
        (r"^switchport\s+port-security$", _flag("port_security")),
        (r"^switchport\s+port-security\s+maximum\s+(\d+)$", _port_security_max),
        (r"^switchport\s+port-security\s+violation\s+(protect|restrict|shutdown)$", _port_security_action),
        (r"^switchport\s+port-security\s+mac-address\s+sticky$", _flag("port_security_sticky")),
        (r"^ip\s+dhcp\s+snooping\s+trust$", _flag("dhcp_snooping_trusted")),
        (r"^no\s+ip\s+dhcp\s+snooping\s+trust$", _flag("dhcp_snooping_trusted", False)),
        (r"^switchport\s+voice\s+vlan\s+(\d+)$", _voice_vlan),
        (r"^storm-control\s+(broadcast|multicast|unicast)\s+level\s+(\d+(?:\.\d+)?)(?:\s+(\d+(?:\.\d+)?))?$",
         _cisco_storm),
    ]
)

HUAWEI_SWITCHPORT_RULES = compile_rules(
    [
        (r"^port\s+link-type\s+(access|trunk)$", _mode),
        (r"^port\s+link-type\s+hybrid$", _hybrid_line("link")),
        (r"^port\s+hybrid\s+pvid\s+vlan\s+(\d+)$", _hybrid_line("pvid")),
        (r"^port\s+hybrid\s+tagged\s+vlan\s+((?:\d+|to|\s)+)$", _hybrid_line("tagged")),
        (r"^port\s+hybrid\s+untagged\s+vlan\s+((?:\d+|to|\s)+)$", _hybrid_line("untagged")),
        (r"^port\s+default\s+vlan\s+(\d+)$", _access_vlan),
        (r"^port\s+trunk\s+allow-pass\s+vlan\s+all$", _unconverted(REASON_ALLOW_ALL)),
        (r"^port\s+trunk\s+allow-pass\s+vlan\s+((?:\d+|to|\s)+)$", _trunk_list(parse_huawei_vlan_list, True)),
        (r"^stp\s+edged-port\s+enable$", _stp_edge),
        (r"^stp\s+edged-port\s+disable$", _stp_edge_off),
        (r"^ip\s+source\s+check\s+user-bind\s+enable$", _flag("ip_source_guard")),
        (r"^arp\s+anti-attack\s+check\s+user-bind\s+trust$", _flag("dai_trusted")),
        (r"^port-security\s+enable$", _flag("port_security")),
        (r"^port-security\s+max-mac-num\s+(\d+)$", _port_security_max),
        (r"^port-security\s+protect-action\s+(protect|restrict|error-down)$", _port_security_action),
        (r"^port-security\s+mac-address\s+sticky$", _flag("port_security_sticky")),
        (r"^dhcp\s+snooping\s+trusted$", _flag("dhcp_snooping_trusted")),
        (r"^undo\s+dhcp\s+snooping\s+trusted$", _flag("dhcp_snooping_trusted", False)),
        (r"^voice-vlan\s+(\d+)\s+enable$", _voice_vlan),
        (r"^storm-control\s+(broadcast|multicast|unicast)\s+min-rate\s+percent\s+(\d+)\s+max-rate\s+percent\s+(\d+)$",
         _huawei_storm),
    ]
)

CISCO_HANDLERS: list[BlockHandler] = [cisco_vlan]
HUAWEI_HANDLERS: list[BlockHandler] = [huawei_vlan]
