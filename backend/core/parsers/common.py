"""Vendor-independent parsing pipeline: lines -> indentation tree -> rule handlers -> IR.

Parsers never emit target syntax. They return the IR plus a per-line status map, which
is what the pre-scan analyzer reports and what the mode engine uses for AI fallback.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Iterable, Optional, Union

from backend.core.ir import DeviceConfigIR, NoteIR, Provenance, Vendor
from backend.core.rules.base import (
    REASON_NO_RULE,
    REASON_ORPHAN,
    Block,
    BlockHandler,
    BlockResult,
    Line,
    LineKind,
    LineStatus,
    ParseContext,
    exit_word,
    out_of_scope_feature,
    reason_out_of_scope,
)
from backend.core.rules.tier1_system import banner_closes, banner_open, cisco_not_needed_reason, comment_body
from backend.core.secret_stripper import contains_secret

# Either raw text, or (original_line_no, text) pairs left after strip_secrets.
Source = Union[str, Iterable[tuple[int, str]]]


@dataclass
class ParseResult:
    ir: DeviceConfigIR
    line_status: dict[int, LineStatus] = field(default_factory=dict)
    blocks: list[BlockResult] = field(default_factory=list)


def _numbered(source: Source) -> list[tuple[int, str]]:
    if isinstance(source, str):
        return list(enumerate(source.splitlines(), start=1))
    return list(source)


def _banner_text_lines(numbered: list[tuple[int, str]], start: int, delimiter: str) -> Optional[list[tuple[int, str]]]:
    """Lines after a multi-line banner header up to (and including) the closing delimiter.
    None when the banner is never closed: the header is then left alone (-> unconverted)
    instead of swallowing the rest of the file."""
    out: list[tuple[int, str]] = []
    for no, raw in numbered[start + 1:]:
        text = raw.expandtabs(4).rstrip()
        out.append((no, text))
        if banner_closes(text, delimiter):
            return out
    return None

# --- Flat (unindented) interface views -------------------------------------------------------
# Hand-typed or flattened configs often write interface sub-commands at column 0. Pasted into the
# device they still run in interface mode, so they belong to the interface above them. Only
# interface views are tracked, and only commands that exist solely in interface view are adopted
# (an allow-list, never a guess): anything else (a global command, another view header, the exit
# word, a `!`/`#` separator or a blank line) ends the interface context, as on the device.
_FLAT_IF_HEADER = {
    Vendor.CISCO_IOS_XE: re.compile(r"^interface\s+\S", re.IGNORECASE),
    Vendor.HUAWEI_VRP: re.compile(r"^(?:interface\s+\S|port-group\s+\S)", re.IGNORECASE),
}
_FLAT_NEGATION = {
    Vendor.CISCO_IOS_XE: re.compile(r"^no\s+", re.IGNORECASE),
    Vendor.HUAWEI_VRP: re.compile(r"^undo\s+", re.IGNORECASE),
}
_FLAT_IF_CHILD = {
    Vendor.CISCO_IOS_XE: re.compile(
        r"^(?:description\b|shutdown$|switchport\b|channel-group\s|channel-protocol\s|standby\s|vrrp\s|"
        r"storm-control\s|speed\b|duplex\b|mtu\b|bandwidth\b|delay\b|encapsulation\b|keepalive\b|"
        r"negotiation\b|load-interval\b|power\s+inline\b|cdp\s+enable$|lldp\s+(?:transmit|receive)$|"
        r"udld\s+port\b|media-type\b|carrier-delay\b|flowcontrol\b|clock\s+rate\b|ppp\b|"
        r"service-policy\s+(?:input|output)\b|mls\s+qos\s+(?:trust|cos)\b|snmp\s+trap\s+link-status|"
        r"logging\s+event\s+link-status|"
        r"ip\s+(?:address|helper-address|ospf|access-group|verify\s+source|unnumbered|redirects|"
        r"unreachables|proxy-arp|mtu|policy\s+route-map)\b|"
        r"ip\s+nat\s+(?:inside|outside)$|"
        r"ip\s+(?:dhcp\s+snooping|arp\s+inspection)\s+(?:trust|limit)\b|"
        r"spanning-tree\s+(?:portfast(?:\s+(?:edge|trunk|disable))*$|bpduguard\b|bpdufilter\b|guard\b|"
        r"cost\b|port-priority\b|link-type\b|vlan\s+\S+\s+(?:cost|port-priority)\b))",
        re.IGNORECASE,
    ),
    Vendor.HUAWEI_VRP: re.compile(
        r"^(?:description\b|shutdown$|portswitch$|group-member\s|port\s+(?:link-type|default|trunk|hybrid)\b|"
        r"ip\s+(?:address|source\s+check)\b|eth-trunk\s+\d+$|mode\s+(?:lacp|manual)\b|port-security\b|"
        r"voice-vlan\s+\d+\s+enable$|dhcp\s+snooping\s+trusted$|dhcp\s+select\s+relay$|"
        r"dhcp\s+relay\s+server-ip\b|arp\s+anti-attack\s+check\s+user-bind\s+trust$|storm-control\s|"
        r"vrrp\s+vrid\s|ospf\s+(?:network-type|cost|timer|dr-priority|enable)\b|"
        r"stp\s+(?:edged-port\s+(?:enable|disable)$|bpdu-filter\b|cost\b|port\s+priority\b|"
        r"root-protection$|loop-protection$)|"
        r"traffic-filter\s+(?:inbound|outbound)\b|traffic-policy\s+\S+\s+(?:inbound|outbound)$|"
        r"speed\b|duplex\b|negotiation\s+auto$|mtu\b|jumboframe\b|link-protocol\b|port-isolate\s+enable\b|"
        r"load-balance\b|lacp\s+priority\b|trust\s+(?:dscp|8021p)\b)",
        re.IGNORECASE,
    ),
}


def _is_flat_interface_child(body: str, vendor: Vendor) -> bool:
    command = _FLAT_NEGATION[vendor].sub("", body, count=1)
    return _FLAT_IF_CHILD[vendor].match(command) is not None


def _adopt_flat_interface_children(
    entries: list[tuple[int, str, int]], base: int, breaks: set[int], vendor: Vendor,
    closed: set[int],
) -> list[tuple[int, str, int]]:
    """Re-indent column-0 interface sub-commands that follow a top-level interface header (with or
    without indented children above them) so they stay in that interface block. `breaks` holds the
    entry positions preceded by a separator/blank line; `closed` holds header lines that never take
    children (multi-line banners)."""
    out: list[tuple[int, str, int]] = []
    open_view = False
    child_indent: Optional[int] = None
    for pos, (no, body, indent) in enumerate(entries):
        if pos in breaks:
            open_view = False
        rel = indent - base
        if rel > 0:
            if open_view and child_indent is None:
                child_indent = rel
            out.append((no, body, indent))
            continue
        if no not in closed and _FLAT_IF_HEADER[vendor].match(body):
            open_view, child_indent = True, None
        elif open_view and no not in closed and _is_flat_interface_child(body, vendor):
            indent = base + (child_indent or 1)
        else:
            open_view = False
        out.append((no, body, indent))
    return out


def _build_tree(source: Source, ctx: ParseContext) -> list[Block]:
    entries: list[tuple[int, str, int]] = []  # (line_no, body, indent)
    banner_children: dict[int, list[tuple[int, str]]] = {}  # banner header line -> text lines
    breaks: set[int] = set()  # positions in `entries` preceded by a blank / separator line
    numbered = _numbered(source)
    skip_until = -1
    for idx, (no, raw) in enumerate(numbered):
        if idx <= skip_until:
            continue
        text = raw.expandtabs(4).rstrip()
        body = text.strip()
        delimiter = banner_open(body, ctx.vendor) if body else None
        if delimiter is not None and not contains_secret(body):
            # Banner text is free text: keep it verbatim (even lines that look like `!`/`#`
            # comments or commands). Credential lines were already removed by strip_secrets;
            # a remaining one is never stored.
            text_lines = _banner_text_lines(numbered, idx, delimiter)
            if text_lines is not None:
                kept = []
                for child_no, child_text in text_lines:
                    if contains_secret(child_text):
                        ctx.status[child_no] = LineStatus(LineKind.IGNORED, "")
                    else:
                        kept.append((child_no, child_text))
                banner_children[no] = kept
                skip_until = idx + len(text_lines)
                entries.append((no, body, len(text) - len(text.lstrip())))
                continue
        # Defence in depth: callers should strip_secrets first; a credential line that slips
        # through is never stored anywhere (not even as a note) so it cannot reach output.
        if not body or contains_secret(body):
            ctx.status[no] = LineStatus(LineKind.IGNORED, "")
            if not body:
                breaks.add(len(entries))
            continue
        comment = comment_body(body, ctx.vendor)
        if comment is not None:
            breaks.add(len(entries))
            ctx.status[no] = LineStatus(LineKind.IGNORED, body)
            if comment:
                ctx.ir.comments.append(
                    NoteIR(source_line=no, text=comment, provenance=Provenance.RULE, reason="comment")
                )
            continue
        entries.append((no, body, len(text) - len(text.lstrip())))

    base = min((indent for _, _, indent in entries), default=0)  # tolerate uniformly indented pastes
    entries = _adopt_flat_interface_children(entries, base, breaks, ctx.vendor, set(banner_children))
    roots: list[Block] = []
    stack: list[Block] = []
    for no, body, indent in entries:
        node = Block(Line(no=no, indent=indent - base, body=body))
        while stack and stack[-1].header.indent >= node.header.indent:
            stack.pop()
        (stack[-1].children if stack else roots).append(node)
        if no in banner_children:
            # Body keeps the text verbatim (leading spaces are part of the banner). The banner
            # is closed, so it never becomes the parent of the lines that follow it.
            for child_no, child_text in banner_children[no]:
                node.children.append(Block(Line(no=child_no, indent=node.header.indent + 1, body=child_text)))
            continue
        stack.append(node)
    return _attach_trailing_exits(roots, ctx.vendor)


def _attach_trailing_exits(roots: list[Block], vendor: Vendor) -> list[Block]:
    """Hand-written scripts often close a view with an UNindented `exit` (Cisco) / `quit`
    (Huawei). Read it as the last child of the block above, so it maps to the target's exit
    word for that block instead of becoming an orphan top-level line."""
    word = exit_word(vendor)
    out: list[Block] = []
    for root in roots:
        if (out and out[-1].children and not root.children and root.header.body.lower() == word
                and banner_open(out[-1].header.body, vendor) is None):
            root.header.indent = out[-1].children[0].header.indent
            out[-1].children.append(root)
        else:
            out.append(root)
    return out


def _relabel_not_needed_children(root: Block, ctx: ParseContext) -> None:
    """Cisco sub-commands that are redundant on Huawei wherever they appear (e.g.
    `logging synchronous` under `line con 0`, a block no rule claims): a line left
    "แปลงไม่ได้" only because no rule knew it becomes "ไม่ต้องใช้คำสั่งนี้", so hybrid never
    sends it to AI. Claimed blocks handle these lines with their own child rules."""
    if ctx.vendor is not Vendor.CISCO_IOS_XE:
        return
    for line in root.lines():
        if line is root.header:
            continue
        status = ctx.status.get(line.no)
        if status is None or status.kind is not LineKind.UNCONVERTED or status.reason != REASON_NO_RULE:
            continue
        reason = cisco_not_needed_reason(line.body)
        if reason is None:
            continue
        ctx.ir.notes = [n for n in ctx.ir.notes if n.source_line != line.no]
        ctx.not_needed(line, reason, ctx.ir.notes)


def parse(source: Source, vendor: Vendor, handlers: list[BlockHandler]) -> ParseResult:
    ctx = ParseContext(vendor)
    roots = _build_tree(source, ctx)
    claimed_by: dict[int, str | None] = {}

    for root in roots:
        claimed = None
        feature = out_of_scope_feature(root.header.body)
        if root.header.indent > 0:
            ctx.unconverted_block(root, REASON_ORPHAN, ctx.ir.notes)
        elif feature:
            ctx.unconverted_block(root, reason_out_of_scope(feature), ctx.ir.notes)
        else:
            for handler in handlers:
                ctx.current_rule = handler.__name__
                if handler(root, ctx):
                    claimed = handler.__name__
                    break
            else:
                ctx.current_rule = None
                ctx.unconverted_block(root, REASON_NO_RULE, ctx.ir.notes)
        ctx.current_rule = None
        # Safety net: a handler that forgot a line must not cause a silent drop.
        for line in root.lines():
            if line.no not in ctx.status:
                ctx.unconverted(line, REASON_NO_RULE, ctx.ir.notes)
        if claimed is None:
            _relabel_not_needed_children(root, ctx)
        claimed_by[root.header.no] = claimed

    for finalize in ctx.finalizers:
        finalize(ctx)

    # Completeness is computed after finalizers, which may demote lines of earlier blocks.
    blocks = [
        BlockResult(
            root.header.no,
            root.header.body,
            claimed_by[root.header.no],
            all(ctx.status[l.no].kind is not LineKind.UNCONVERTED for l in root.lines()),
        )
        for root in roots
    ]

    ir = ctx.ir
    ir.vlans.sort(key=lambda v: v.vlan_id)
    ir.notes.sort(key=lambda n: n.source_line)
    if ir.ospf is not None:
        ir.ospf.areas.sort(key=lambda a: a.area_id)
    return ParseResult(ir=ir, line_status=dict(sorted(ctx.status.items())), blocks=blocks)
