"""Cisco IOS-XE parser: source text -> vendor-neutral IR. Never emits target syntax."""

from backend.core.ir import Vendor
from backend.core.parsers.common import ParseResult, Source, parse as _parse
from backend.core.rules import CISCO_HANDLERS


def parse(source: Source) -> ParseResult:
    return _parse(source, Vendor.CISCO_IOS_XE, CISCO_HANDLERS)
