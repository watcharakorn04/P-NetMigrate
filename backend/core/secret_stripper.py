"""Deterministic credential filter — the security gate.

Security Non-Negotiables #1 and #2 (see CLAUDE.md §4):
  * Runs BEFORE any request to an external AI service is assembled, in every mode.
  * Stripped values never reach output files, not even inside comments; a fixed-text
    advisory is emitted instead telling the admin to reconfigure manually.

Design choices:
  * Pure regex rules, no AI. Same input -> same output.
  * Both vendors' rule sets are ALWAYS applied, whatever vendor was declared, so a
    mis-labelled upload cannot leak secrets.
  * Whole lines are removed (not redacted in place): usernames are sensitive too, and
    a half-redacted line is not a valid command anyway.
  * Advisory text is built only from fixed strings + the line number; it never
    interpolates any part of the original line.
  * Bias toward false positives: a stripped harmless line costs one advisory, a missed
    secret is a breach.
  * A leading `no` / `undo` never hides a credential: `undo local-user admin` still names the
    account, `no tacacs-server key X` still carries the key.
  * Multi-line key / certificate material (PEM armor, `crypto pki certificate chain`,
    `crypto key pubkey-chain`, paste-in `crypto pki import|authenticate` / `crypto key import`,
    Huawei `rsa peer-public-key` / `public-key-code`) is stripped line by line: each body line
    gets its own fixed advisory, so line numbers stay aligned with the source.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Optional

from backend.core.ir import Provenance, Vendor

_BLOCK_CATEGORY = "ใบรับรอง/คีย์ (certificate/key)"

# (compiled pattern, category shown in the advisory). Patterns run against the line with
# leading whitespace and any leading comment marker removed. Order = first match wins.
_RULES: list[tuple[re.Pattern[str], str]] = [
    # ---- Cisco IOS-XE
    (r"^username\s", "บัญชีผู้ใช้ (username)"),
    (r"^enable\s+(secret|password)\b", "รหัสผ่าน enable"),
    (r"^snmp-server\s+(community|user|host)\b", "SNMP community/user"),
    (r"^(tacacs|radius)(-server)?\b.*\bkey\b", "คีย์ TACACS+/RADIUS"),
    # AAA server-group / radius-server sub-mode keys (`server-private <ip> key …`, `pac key …`).
    (r"^server-private\b.*\bkey\b", "คีย์ TACACS+/RADIUS"),
    (r"^pac\s+key\b", "คีย์ TACACS+/RADIUS"),
    (r"^neighbor\s+\S+\s+password\b", "รหัสผ่าน BGP neighbor"),
    (r"^ip\s+ospf\s+(message-digest-key|authentication-key)\b", "คีย์ยืนยันตัวตน OSPF"),
    # The group number is optional: `standby authentication <key>` configures group 0.
    (r"^(vrrp|standby)\s+(\d+\s+)?authentication\b", "คีย์ยืนยันตัวตน VRRP/HSRP"),
    (r"^glbp\s+(\d+\s+)?authentication\b", "คีย์ยืนยันตัวตน GLBP"),
    (r"^ntp\s+authentication-key\b", "คีย์ยืนยันตัวตน NTP"),
    (r"^crypto\s+(key|isakmp\s+key|pki|ca)\b", "คีย์เข้ารหัส (crypto key)"),
    (r"^key-string\b", "key-string"),
    (r"^key\s+\d*\s*\S+", "คีย์ (key)"),
    (r"^tunnel\s+key\b", "คีย์ (key)"),
    # ---- Huawei VRP
    (r"^local-user\s", "บัญชีผู้ใช้ (local-user)"),
    (r"^super\s+password\b", "รหัสผ่าน super"),
    (r"^set\s+authentication\s+password\b", "รหัสผ่าน VTY/Console"),
    (r"^snmp-agent\s+(community|usm-user|target-host)\b", "SNMP community/user"),
    (r"^peer\s+\S+\s+password\b", "รหัสผ่าน BGP peer"),
    # IS-IS: any domain / interface authentication mode carries a key (or a keychain name).
    (r"^(isis\s+|domain-)authentication-mode\b", "คีย์ยืนยันตัวตน IS-IS"),
    (r"^(ospf\s+|area-)?authentication-mode\s+(md5|hmac-sha256|simple|keychain)\b", "คีย์ยืนยันตัวตน OSPF"),
    (r"^rip\s+authentication-mode\s+(md5|hmac-sha256|simple)\b", "คีย์ยืนยันตัวตน RIP"),
    (r"^vrrp\s+vrid\s+\d+\s+authentication-mode\b", "คีย์ยืนยันตัวตน VRRP"),
    (r"^ntp-service\s+authentication-keyid\b", "คีย์ยืนยันตัวตน NTP"),
    (r"^(hwtacacs|radius)-server\b.*\bshared-key\b", "คีย์ HWTACACS/RADIUS"),
    (r"^ssh\s+user\s", "บัญชีผู้ใช้ SSH"),
    # ---- PPP / dialer authentication usernames (both vendors; the password forms hit the catch-all)
    (r"^ppp\s+(chap\s+(hostname|user)|pap\s+(sent-username|local-user)|eap\s+(identity|local\s+password))\b",
     "บัญชีผู้ใช้ PPP"),
    (r"^dialer\s+(remote-name|user|hostname)\b", "บัญชีผู้ใช้ PPP"),
    # ---- Lines of a multi-line key / certificate block that are recognisable on their own
    (r"-----(BEGIN|END)\b[^-]*-----", _BLOCK_CATEGORY),
    (r"^(rsa|dsa|ecc|sm2)\s+peer-public-key\b", _BLOCK_CATEGORY),
    (r"^(public-key-code\s+(begin|end)|peer-public-key\s+end)\b", _BLOCK_CATEGORY),
    # ---- Generic catch-all (any vendor, any position, including comments)
    (r"\b(password|passwd|secret|cipher|irreversible-cipher|shared-key|community|username"
     r"|pass-?phrase|wpa-psk|psk)\b", "ข้อมูลลับ"),
    # `authentication-mode <algorithm|simple|plain> <key>` anywhere in the line (NTP, BFD, ...).
    (r"\bauthentication-mode\s+(md5|hmac-\S+|sha\S*|simple|plain|cipher|keychain)\b", "ข้อมูลลับ"),
]
_COMPILED = [(re.compile(p, re.IGNORECASE), cat) for p, cat in _RULES]

# Lines that contain a trigger word but hold no secret value.
_ALLOW = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"^(no\s+)?service\s+password-(encryption|recovery)\s*$",
        r"^authentication-mode\s+(aaa|password|none)\s*$",
    )
]

_LEADING_COMMENT = re.compile(r"^[!#]+\s*")
_NEGATION = re.compile(r"^(?:(?:no|undo)\s+)+", re.IGNORECASE)


def _body(line: str) -> str:
    """The line as the rules see it: no surrounding blanks, comment marker or `no`/`undo` prefix."""
    return _NEGATION.sub("", _LEADING_COMMENT.sub("", line.strip()))


@dataclass
class SanitizedResult:
    """Output of the security gate.

    sanitized_text         — input minus every credential line; the ONLY text allowed to be
                             sent to an external AI service.
    stripped_line_numbers  — 1-based source line numbers that were removed.
    advisory_lines         — one comment per stripped line, in the advisory vendor's comment
                             syntax, containing zero secret material.
    """

    sanitized_text: str
    stripped_line_numbers: list[int] = field(default_factory=list)
    advisory_lines: list[str] = field(default_factory=list)


def _classify(line: str) -> Optional[str]:
    body = _body(line)
    if not body:
        return None
    if any(a.match(body) for a in _ALLOW):
        return None
    for pattern, category in _COMPILED:
        if pattern.search(body):
            return category
    return None


def contains_secret(line: str) -> bool:
    """True if this single line holds a credential / username / key."""
    return _classify(line) is not None


# Interactive commands: they prompt ([Y/N], key modulus size, ...) and hang a scripted CLI
# push. Key generation is also secret material the admin must create on the device. They are
# never emitted, never deployed; an AI answer containing one is replaced by an advisory.
_INTERACTIVE = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"^(rsa|dsa|ecc|sm2)\s+local-key-pair\s+create\b",  # Huawei VRP key generation
        r"^crypto\s+key\s+generate\b",  # Cisco IOS-XE key generation
    )
]


def is_interactive_command(line: str) -> bool:
    """True for commands that prompt interactively (e.g. `rsa local-key-pair create`)."""
    body = line.strip()
    return bool(body) and not body.startswith(("!", "#")) and any(p.match(body) for p in _INTERACTIVE)


# ---- Multi-line key / certificate blocks (state machine over the whole text)
_PEM_BEGIN = re.compile(r"-----BEGIN\b[^-]*-----")
_PEM_END = re.compile(r"-----END\b[^-]*-----")
_HEX_LINE = re.compile(r"^[0-9a-f]+(\s+[0-9a-f]+)*$", re.IGNORECASE)
_CODE_END = re.compile(r"^public-key-code\s+end\b", re.IGNORECASE)
_PEER_END = re.compile(r"^peer-public-key\s+end\b", re.IGNORECASE)
_BLOCK_OPENERS = [
    (re.compile(p, re.IGNORECASE), mode)
    for p, mode in (
        # Indented body (certificates / named keys, hex, `quit`) up to the next column-0 command.
        (r"^crypto\s+(pki|ca)\s+certificate\s+chain\b", "chain"),
        (r"^crypto\s+key\s+pubkey-chain\b", "chain"),
        # Pasted certificate / key input: ends with `quit` or a blank line, like the device prompt.
        (r"^crypto\s+(pki\s+(import|authenticate)|key\s+import)\b", "paste"),
        (r"^key-string\b", "hex"),
        (r"^(rsa|dsa|ecc|sm2)\s+peer-public-key\b", "peer"),
        (r"^public-key-code\s+begin\b", "code"),
    )
]


def _line_categories(lines: list[str]) -> list[Optional[str]]:
    """Advisory category per line (None = keep). A credential line is classified on its own;
    a line inside a key / certificate block is stripped because of where it is, whatever it says.
    An unterminated PEM block strips everything after it (fail closed)."""
    cats: list[Optional[str]] = []
    mode: Optional[str] = None
    outer: Optional[str] = None  # mode a PEM block returns to (a paste-in prompt)
    for raw in lines:
        text = raw.rstrip("\r\n")
        body = _body(raw)
        low = body.lower()
        indented = text[:1] in (" ", "\t")
        if mode == "pem":
            cats.append(_BLOCK_CATEGORY)
            if _PEM_END.search(body):
                mode, outer = (outer or "pem_tail"), None
            continue
        begin = _PEM_BEGIN.search(body)
        if begin:
            cats.append(_classify(raw) or _BLOCK_CATEGORY)
            if not _PEM_END.search(body, begin.end()):  # armor that opens and closes on one line ends here
                outer = mode if mode == "paste" else None
                mode = "pem"
            continue
        if mode == "paste":
            if not body:
                mode = None
                cats.append(None)
                continue
            cats.append(_BLOCK_CATEGORY)
            if low == "quit":
                mode = None
            continue
        if mode == "pem_tail":
            mode = None
            if low == "quit":
                cats.append(_BLOCK_CATEGORY)
                continue
        elif mode == "hex":
            mode = None
            if _HEX_LINE.match(body):
                mode = "hex"
                cats.append(_BLOCK_CATEGORY)
                continue
            if low == "quit":
                cats.append(_BLOCK_CATEGORY)
                continue
        elif mode == "chain":
            if body and (indented or _HEX_LINE.match(body) or low == "quit" or low.startswith("certificate")):
                cats.append(_BLOCK_CATEGORY)
                continue
            mode = None
        elif mode == "peer":
            if _PEER_END.match(body):
                cats.append(_BLOCK_CATEGORY)
                mode = None
                continue
            if body and (indented or _HEX_LINE.match(body) or low.startswith("public-key-code")):
                cats.append(_BLOCK_CATEGORY)
                continue
            mode = None
        elif mode == "code":
            if _CODE_END.match(body):
                cats.append(_BLOCK_CATEGORY)
                mode = None
                continue
            if _HEX_LINE.match(body):
                cats.append(_BLOCK_CATEGORY)
                continue
            mode = None
        category = _classify(raw)
        for opener, new_mode in _BLOCK_OPENERS:
            if opener.match(body):
                mode = new_mode
                category = category or _BLOCK_CATEGORY
                break
        cats.append(category)
    return cats


_ADVISORY_TAIL = "— ระบบไม่แปลงรหัสผ่าน/บัญชีผู้ใช้ กรุณาตั้งค่าใหม่ด้วยตนเองบนอุปกรณ์ปลายทาง"


def _advisory(marker: str, line_no: int, category: str) -> str:
    return f"{marker} [{Provenance.SYSTEM.value}] บรรทัด {line_no}: ตัดข้อมูลลับออก ({category}) {_ADVISORY_TAIL}"


# The exact shape of `_advisory` output, for every category the rules can name. The category
# labels themselves contain trigger words ("community", "username"), so persistence guards need
# to recognise this fixed text; nothing else that merely carries the SYSTEM label qualifies.
_ADVISORY_RE = re.compile(
    r"^\s*[!#] \[" + re.escape(Provenance.SYSTEM.value) + r"\] บรรทัด \d+: ตัดข้อมูลลับออก \((?:"
    + "|".join(sorted({re.escape(cat) for _p, cat in _RULES}))
    + r")\) " + re.escape(_ADVISORY_TAIL) + r"\s*$"
)


def is_secret_advisory(line: str) -> bool:
    """True only for the fixed-text advisory `strip_secrets` writes in place of a credential line."""
    return bool(_ADVISORY_RE.match(line))


def strip_secrets(
    text: str,
    vendor: Vendor,
    advisory_vendor: Optional[Vendor] = None,
) -> SanitizedResult:
    """Remove every credential line from `text`.

    vendor           — declared source vendor (informational; all rules run regardless).
    advisory_vendor  — vendor whose comment marker is used for advisories; pass the TARGET
                       vendor when the advisories go into a converted file. Defaults to `vendor`.
    """
    marker = (advisory_vendor or vendor).comment_marker
    kept: list[str] = []
    stripped: list[int] = []
    advisories: list[str] = []

    lines = text.splitlines(keepends=True)
    for idx, (raw, category) in enumerate(zip(lines, _line_categories(lines)), start=1):
        if category is None:
            kept.append(raw)
        else:
            stripped.append(idx)
            advisories.append(_advisory(marker, idx, category))

    return SanitizedResult(
        sanitized_text="".join(kept),
        stripped_line_numbers=stripped,
        advisory_lines=advisories,
    )


def strip_secrets_keep_lines(text: str, vendor: Vendor) -> str:
    """Like `strip_secrets`, but each stripped line is REPLACED by its fixed-text advisory
    (in `vendor`'s comment syntax) instead of removed, so line N of the result is still
    line N of the source. Used for text that is persisted (audit history before/after view).
    """
    sanitized = strip_secrets(text, vendor)
    advisory = dict(zip(sanitized.stripped_line_numbers, sanitized.advisory_lines))
    out = [advisory.get(no, line) for no, line in enumerate(text.splitlines(), start=1)]
    return "\n".join(out) + ("\n" if out else "")
