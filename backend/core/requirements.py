"""Free-text user requirements -> adjustments of the 3-level advisory templates (module 7.3-7.6).

Rules first: every clause (one line, or one sentence) is matched against the intents below, in Thai or
English, and only changes template parameters or adds lines built from values the user typed. A clause no
rule recognises is reported back as such; it goes to AI only when the user ticked that option, and only if
the whole text held no credential. The AI answer passes the same gates as every other AI answer (no
credentials, no interactive key generation) plus: no mode / save / reload / erase commands.

The result is a preview. Nothing here can reach `deploy_service`: lines are plain text without provenance.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv4Network
from typing import Optional

from backend.core.advisory import Adjustments
from backend.core.ir import DeviceConfigIR, Provenance, Vendor
from backend.core.renderers.huawei_vrp import has_invalid_ipv4
from backend.core.rules.interface_names import display_name, resolve
from backend.core.secret_stripper import contains_secret, is_interactive_command

MAX_REQUIREMENT_CHARS = 2000

# Free text is not CLI, so the line rules of secret_stripper are widened here. Bias to false positives.
_SECRET_WORDS = re.compile(
    r"passw|passphrase|passcode|\bpwd\b|\bpsk\b|pre-?shared|credential|\buser\s*-?name|\bkey\b|\btoken\b|\bcommunity\b"
    r"|\badmin\s*[/:=]\s*\S|\$\d\$|รหัสผ่าน|รหัสลับ|พาสเวิร์ด|คีย์|ชื่อผู้ใช้", re.IGNORECASE)

_IP = r"(?<![\d.])\d{1,3}(?:\.\d{1,3}){3}(?:/\d{1,2})?(?![\d.])"
_IF_NAME = re.compile(r"(?<![A-Za-z\-])[A-Za-z]{2,}\s?\d+(?:/\d+)+(?:\.\d+)?")
_NEGATION = re.compile(r"\b(?:no|not|never|without|don'?t|avoid|disable|block|deny|remove|stop|except)\b"
                       r"|ไม่|ห้าม|อย่า|ปิด|บล็อก|ลบ|ยกเว้น", re.IGNORECASE)
_OFF = (r"(?:\b(?:no|without|disable|skip|omit|remove|exclude|avoid|turn off)\b|\b(?:do not|don'?t|not)\s+"
        r"(?:use|want|need|add|apply|enable|include|configure|require)\b|ไม่(?:ใช้|ต้อง|เอา)|ห้ามใช้|งด|ปิด)")
_DOUBLE_NEGATIVE = re.compile(r"\b(?:do not|don'?t|never|not)\s+(?:disable|skip|omit|remove|exclude|avoid|turn off)\b"
                              r"|(?:ห้าม|อย่า|ไม่ต้อง)\s*(?:ปิด|งด)", re.IGNORECASE)
_BREAK = r"(?:(?!\bbut\b|\bwith\b|\bonly\b|แต่|;).){0,40}?"  # an "off" word reaches over a short list, not over "but"
_FEATURES = {
    "qos": (r"\bqos\b|quality of service|คุณภาพการใช้งาน", ("ไม่ใช้ QoS", "QoS left out")),
    "port_security": (r"port[- ]?security", ("ไม่ใช้ Port Security", "Port security left out")),
    "dhcp_snooping": (r"dhcp[- ]?snooping", ("ไม่ใช้ DHCP Snooping", "DHCP snooping left out")),
    "root_guard": (r"root[- ]?(?:guard|protection)", ("ไม่ใช้ Root Guard", "Root guard left out")),
    "inter_subnet_acl": (r"inter[- ]?(?:subnet|vlan)(?:\s+acl)?|ระหว่าง\s*(?:vlan|เครือข่ายย่อย)",
                         ("ไม่ใช้ ACL ระหว่างเครือข่ายย่อย", "Inter-subnet ACL left out")),
}


@dataclass
class Clause:
    """One sentence of the user's text and what was done with it (each entry is a (th, en) pair)."""

    text: str
    applied: list[tuple[str, str]] = field(default_factory=list)
    problems: list[tuple[str, str]] = field(default_factory=list)

    def as_dict(self) -> dict:
        def pairs(items: list[tuple[str, str]]) -> list[dict]:
            return [{"th": th, "en": en} for th, en in items]

        return {"text": self.text, "applied": pairs(self.applied), "problems": pairs(self.problems)}


@dataclass
class Requirements:
    adjustments: Adjustments
    clauses: list[Clause]
    secrets_removed: int = 0  # lines dropped because they looked like they hold a credential

    @property
    def unmatched(self) -> list[str]:
        return [c.text for c in self.clauses if not c.applied and not c.problems]


def looks_secret(line: str) -> bool:
    return contains_secret(line) or bool(_SECRET_WORDS.search(line))


def _negated(text: str, start: int, across_and: bool = False) -> bool:
    """A negation in the same part of the sentence before `start` ("do not limit ... to 50 Mbps").
    `across_and`: "and" does not end the part. Fails safe: a doubtful value is not applied."""
    breaks = r"\bbut\b|แต่" if across_and else r"[,;]|\bbut\b|\band\b|แต่|และ"
    return bool(_NEGATION.search(re.split(breaks, text[:start], flags=re.I)[-1]))


class _Parser:
    def __init__(self, ir: DeviceConfigIR):
        self.ir = ir
        self.adj = Adjustments()
        self.known_vlans = {v.vlan_id for v in ir.vlans}

    def parse(self, clause: Clause) -> None:
        # "no more than 5" is a limit, not a negation.
        text = re.sub(r"\b(?:no|not)\s+(?:more|longer|greater|higher)\s+than\b|ไม่เกิน", "max", clause.text, flags=re.I)
        self._features(clause, text)
        self._addresses(clause, text)
        self._rate(clause, text)
        self._numbers(clause, text)
        self._ports(clause, text)
        self._vlans(clause, text)

    def _features(self, c: Clause, text: str) -> None:
        if not _DOUBLE_NEGATIVE.search(text):
            for key, (pattern, label) in _FEATURES.items():
                if re.search(rf"{_OFF}{_BREAK}(?:{pattern})", text, re.I) or (
                        key == "inter_subnet_acl" and re.search(rf"\b(?:allow|permit)\b{_BREAK}(?:{pattern})|อนุญาต{_BREAK}(?:{pattern})", text, re.I)):
                    self.adj.disabled.add(key)
                    c.applied.append(label)
        if re.search(r"\bunused\b|ไม่ได้ใช้", text, re.I) and (
                re.search(r"(?:do not|don'?t|never|no)\s+(?:shut|disable|clos)|ไม่ต้องปิด|ห้ามปิด|อย่าปิด", text, re.I)
                or re.search(r"\b(?:keep|leave)\b.*\b(?:up|open|enabled|on|alone)\b|เปิดไว้", text, re.I)):
            self.adj.disabled.add("shut_unused")
            c.applied.append(("ไม่ปิดพอร์ตที่ไม่ได้ใช้", "Unused ports are not shut down"))

    def _addresses(self, c: Clause, text: str) -> None:
        """Each address belongs to the last service keyword before it (NTP / syslog / management)."""
        rx = re.compile(rf"(?P<ntp>\bntp\b|time server)|(?P<syslog>\bsyslog\b|\blogging\b|\blog (?:server|host)\b|\bloghost\b)"
                        rf"|(?P<mgmt>\bmanagement\b|\bmgmt\b|\bssh\b|จัดการ)|(?P<ip>{_IP})", re.I)
        current = None
        for m in rx.finditer(text):
            if m.lastgroup != "ip":
                current = m.lastgroup
                continue
            # "ntp should not be X" / "disable SSH from X": never turn it into the opposite request.
            if current is None or _negated(text, m.start(), across_and=True):
                continue
            try:
                if current == "mgmt":
                    net = IPv4Network(m["ip"], strict=False)
                    if net.prefixlen < 8:
                        raise ValueError
                    if net not in self.adj.mgmt:
                        self.adj.mgmt.append(net)
                    c.applied.append((f"จำกัดการจัดการอุปกรณ์เฉพาะ {net}", f"Management access limited to {net}"))
                    continue
                ip = IPv4Address(m["ip"])
                if ip.is_multicast or ip.is_loopback or ip.is_unspecified or int(ip) == 0xFFFFFFFF:
                    raise ValueError
            except ValueError:
                c.problems.append((f"ที่อยู่ IP ใช้ไม่ได้: {m['ip']}", f"Unusable IP address: {m['ip']}"))
                continue
            servers = self.adj.ntp_servers if current == "ntp" else self.adj.syslog_hosts
            if ip not in servers:
                servers.append(ip)
            name = "NTP" if current == "ntp" else "Syslog"
            c.applied.append((f"เพิ่ม {name} Server {ip}", f"{name} server {ip} added"))

    def _rate(self, c: Clause, text: str) -> None:
        if not re.search(r"limit|rate|bandwidth|polic|shap|speed|uplink|จำกัด|ความเร็ว|แบนด์วิดท์", text, re.I):
            return
        m = re.search(r"(\d+(?:\.\d+)?)\s*([kmg])(?:bps|bits?(?:/s)?|b/s|b)\b", text, re.I)
        if m is None or _negated(text, m.start()):
            return
        kbps = round(float(m[1]) * {"k": 1, "m": 1000, "g": 1_000_000}[m[2].lower()])
        if not 64 <= kbps <= 100_000_000:
            c.problems.append(("ความเร็วต้องอยู่ระหว่าง 64 kbps ถึง 100 Gbps", "The rate must be between 64 kbps and 100 Gbps"))
            return
        self.adj.uplink_kbps = kbps
        c.applied.append((f"จำกัดความเร็วลิงก์ระหว่างอุปกรณ์ที่ {kbps:,} kbps", f"Inter-device links limited to {kbps:,} kbps"))

    def _number(self, c: Clause, text: str, pattern: str, low: int, high: int, what: tuple[str, str]) -> Optional[int]:
        m = re.search(pattern, text, re.I)
        if m is None or _negated(text, m.start()):
            return None
        value = int(next(g for g in m.groups() if g))
        if not low <= value <= high:
            c.problems.append((f"{what[0]} ต้องอยู่ระหว่าง {low}–{high}", f"{what[1]} must be between {low} and {high}"))
            return None
        c.applied.append((f"{what[0]}: {value}", f"{what[1]}: {value}"))
        return value

    def _numbers(self, c: Clause, text: str) -> None:
        if v := self._number(c, text, r"(\d+)\s*(?:mac\b|แมค)|\bmac\b[^\d;]{0,40}(\d+)(?![\d.:]|\s*(?:min|นาที|%))", 1, 1024,
                             ("จำนวน MAC สูงสุดต่อพอร์ต", "Max MAC addresses per port")):
            self.adj.max_mac = v
        if v := self._number(c, text, r"(?:time-?\s?out|idle|หมดเวลา)[^\d;]{0,30}(\d+)\s*(?:m\b|min|นาที)|(\d+)[\s-]*(?:min\w*|นาที)\s+(?:idle|time-?\s?out)",
                             1, 1440, ("หมดเวลาเมื่อไม่ใช้งาน (นาที)", "Idle timeout (minutes)")):
            self.adj.idle_minutes = v
        if v := self._number(c, text, r"(?:voice|voip|เสียง)[^\d;]{0,30}(\d+)\s*(?:%|percent|เปอร์เซ็นต์)", 1, 80,
                             ("สัดส่วนคิวเสียง % (เฉพาะแม่แบบ Cisco)", "Voice queue % (Cisco template only)")):
            self.adj.voice_percent = v
        m = re.search(r"(?:violation|ละเมิด)\W*(?:\w+\W+){0,3}?(shutdown|restrict|protect)\b|\b(shutdown|restrict|protect)\b\s+(?:\w+\s+){0,2}?violation", text, re.I)
        if m and not _negated(text, m.start()):
            action = (m[1] or m[2]).lower()
            self.adj.violation = action
            c.applied.append((f"เมื่อละเมิด Port Security: {action}", f"Port-security violation action: {action}"))

    def _ports(self, c: Clause, text: str) -> None:
        names = list(_IF_NAME.finditer(text))
        if not names:
            return
        before = text[:names[0].start()]
        if not (re.search(r"\b(?:skip|exclude|except|ignore)\b|ยกเว้น|ข้าม", before, re.I)
                or (_NEGATION.search(before) and re.search(
                    r"\b(?:touch|change|modify|configure|edit|alter|adjust)\b|แตะ|ยุ่ง|แก้|เปลี่ยน|ตั้งค่า", before, re.I))
                or re.search(r"\bleave\b", before, re.I)):
            return
        ports = {(i.if_type, i.number) for i in self.ir.interfaces if not i.is_virtual}
        vendors = sorted(Vendor, key=lambda v: v is not self.ir.source_vendor)
        for m in names:
            ref = next((r for v in vendors if (r := resolve(m[0], v)) and (r.if_type, r.number) in ports), None)
            if ref is None:
                c.problems.append((f"ไม่มีพอร์ตนี้ในไฟล์: {m[0]}", f"No such port in this configuration: {m[0]}"))
                continue
            self.adj.skip_ports.add((ref.if_type, ref.number))
            shown = display_name(ref, self.ir.source_vendor)
            c.applied.append((f"ไม่เพิ่มคำสั่งระดับ 2–3 ที่ {shown}", f"No Level 2–3 commands on {shown}"))

    def _vlans(self, c: Clause, text: str) -> None:
        m = re.search(r"\b(?:add|create|new)\b|เพิ่ม|สร้าง", text, re.I)
        if m is None or _negated(text, m.start()):
            return
        for v in re.finditer(r"vlan\s*(?:id\s*)?(\d+)(?:\s*(?:\(|name[d]?\s+|called\s+|ชื่อ\s*)\s*\"?([A-Za-z][\w\-]{0,30}))?", text[m.end():], re.I | re.ASCII):
            vid = int(v[1])
            if not 2 <= vid <= 4094 or 1002 <= vid <= 1005:
                c.problems.append((f"หมายเลข VLAN ใช้ไม่ได้: {vid}", f"Unusable VLAN ID: {vid}"))
            elif vid in self.known_vlans:
                c.problems.append((f"มี VLAN {vid} ในไฟล์อยู่แล้ว", f"VLAN {vid} already exists in this configuration"))
            else:
                self.adj.vlans[vid] = v[2]
                label = f"VLAN {vid}" + (f" ({v[2]})" if v[2] else "")
                c.applied.append((f"เพิ่ม {label}", f"{label} added"))


def parse_requirements(text: str, ir: DeviceConfigIR) -> Requirements:
    """Deterministic: same text + same IR -> same result. Credential-like lines are dropped whole."""
    parser, clauses, secrets = _Parser(ir), [], 0
    for line in text.splitlines():
        if looks_secret(line):
            secrets += 1
            continue
        for part in re.split(r";|(?<=[^\d\s])\.(?=\s|$)|(?<=\d)\.(?=\s+[^\d\s]|$)", line):
            part = part.strip().lstrip("-*•").strip()
            if part:
                clause = Clause(part)
                parser.parse(clause)
                clauses.append(clause)
    return Requirements(parser.adj, clauses, secrets)


def ai_facts(ir: DeviceConfigIR, ports: list[dict]) -> dict:
    """What the AI may know about the device: no hostname, no descriptions, no addresses, no raw text."""
    return {"source_vendor": ir.source_vendor.value, "vlans": [v.vlan_id for v in ir.vlans],
            "ports": [{k: p[k] for k in ("name", "role", "mode", "access_vlan", "direction")} for p in ports]}


# --------------------------------------------------------------------------------- AI answer gates

_MODE_OR_SAVE = re.compile(
    r"^(?:(?:do\s+)?(?:wr(?:ite)?(?:\s+mem\w*)?|copy\s+run\S*\s+start\S*)|conf(?:igure)?(?:\s+t(?:erminal)?)?|end|en(?:able)?"
    r"|system-view|return|save(?:\s+force)?)$", re.IGNORECASE)
_DESTRUCTIVE = re.compile(
    r"^(?:do\s+)?(?:reload|reboot|erase|delete|format|write\s+erase|factory-reset|reset\s+saved-configuration|rm|copy|debug|debugging)\b",
    re.IGNORECASE)


def ai_section(lines: list[str], vendor: Vendor) -> list[str]:
    """Gate + label the AI lines of one vendor. Refused commands become a fixed-text comment."""
    mark = vendor.comment_marker
    out: list[str] = []
    for line in lines:
        text = line.strip()
        if not text or _MODE_OR_SAVE.match(text):
            continue
        if contains_secret(text) or is_interactive_command(text):
            out.append(f"{mark} [{Provenance.SYSTEM.value}] ตัดคำสั่งที่เกี่ยวกับข้อมูลลับออก — ให้ตั้งค่าเองบนอุปกรณ์")
        elif _DESTRUCTIVE.match(text):
            out.append(f"{mark} [{Provenance.SYSTEM.value}] ตัดคำสั่งที่อาจทำให้อุปกรณ์หยุดทำงานหรือข้อมูลหายออก")
        elif has_invalid_ipv4(text):
            out.append(f"{mark} [{Provenance.AI.value}] ที่อยู่ IP ไม่ถูกต้อง: {text}")
        elif re.search(r"<[^<>]+>", text) and text[0] not in "!#":
            out.append(f"{mark} {text}")  # a placeholder is not a command yet
        elif text[0] in "!#":
            out.append(f"{mark} {text.lstrip('!# ')}")  # always the target vendor's comment marker
        else:
            out.append(line.rstrip())
    if not any(l.strip() and not l.startswith(mark) for l in out):
        return []
    return [f"{mark} {'=' * 60}", f"{mark} [{Provenance.AI.value}] ส่วนที่ AI เสนอเพิ่มตามความต้องการ / AI suggestion, review before use"] + out
