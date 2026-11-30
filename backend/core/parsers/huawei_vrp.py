"""Huawei VRP parser: source text -> vendor-neutral IR. Never emits target syntax."""

from backend.core.ir import Vendor
from backend.core.parsers.common import ParseResult, Source, parse as _parse
from backend.core.rules import HUAWEI_HANDLERS


def parse(source: Source) -> ParseResult:
    return _parse(source, Vendor.HUAWEI_VRP, HUAWEI_HANDLERS)
