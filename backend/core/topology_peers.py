"""Link direction and stub nodes for peers outside the uploaded file set (module 7.1 / 7.2).

Pure rules on the IR. Nothing is fabricated:
  * a stub only carries what the configurations state (an IP address, a name written in an interface
    description, a remote AS) or what the subnet proves (the only other host of a /30 or /31, marked
    `inferred_p2p`). Vendor, model and role of a stub are never guessed.
  * every stub is `unuploaded` (an internal device whose file is missing) or `external` (ISP / public
    address / other AS), so it can never be mistaken for an analysed device.

Direction is always seen from the device that owns the port:
  uplink   = towards the core / WAN / Internet (traffic leaves: "outbound")
  downlink = towards users / lower tiers       (traffic enters from below: "inbound")
  peer     = same tier ("both")
Evidence is used strongest first, and the rule that decided is reported as `direction_reason`:
NAT role > default route > interface description > device tier (name, then role heuristic).
If the two ends contradict each other, that evidence is skipped instead of picking a side.
"""

from __future__ import annotations

import re
from ipaddress import IPv4Address, IPv4Network
from typing import Optional

from backend.core.ir import DeviceConfigIR, InterfaceIR, Vendor
from backend.core.rules.interface_names import display_name, resolve

UP, DOWN, PEER, UNKNOWN = "uplink", "downlink", "peer", "unknown"
DIRECTIONS = (UP, DOWN, PEER, UNKNOWN)
DIRECTION_REASONS = ("nat", "default_route", "description", "ebgp", "tier", "static_route", "lan_subnet", "access_port")
STUB_CATEGORIES = ("isp", "next_hop", "bgp", "p2p", "description", "subnet", "ntp", "syslog", "dhcp")
SERVICE_CATEGORIES = frozenset(("ntp", "syslog", "dhcp"))
TRAFFIC = {UP: "outbound", DOWN: "inbound", PEER: "both", UNKNOWN: None}
_FLIP = {UP: DOWN, DOWN: UP, PEER: PEER, UNKNOWN: UNKNOWN}
_DEFAULT = IPv4Network("0.0.0.0/0")

_INTERNAL = [IPv4Network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "169.254.0.0/16")]

_TIER_WORDS = {
    **dict.fromkeys(("isp", "wan", "internet"), 5),
    **dict.fromkeys(("edge", "border", "gw", "fw", "firewall", "gateway"), 4),
    "core": 3,
    **dict.fromkeys(("dist", "distribution", "agg", "aggregation"), 2),
    **dict.fromkeys(("acc", "access"), 1),
}
_ROLE_TIER = {"edge_router": 4, "router": 3, "l3_switch": 2, "access_switch": 1}

_NAT_OUT = re.compile(r"^(ip\s+nat\s+outside|nat\s+(outbound|server|static))\b", re.IGNORECASE)
_NAT_IN = re.compile(r"^ip\s+nat\s+inside\b", re.IGNORECASE)


def _word(words: str) -> re.Pattern[str]:
    return re.compile(rf"(?<![A-Za-z])(?:{words})(?![A-Za-z])", re.IGNORECASE)


# Explicit direction words win over place names, so "Uplink to LAN core" is an uplink.
_DESC_RULES = (
    (_word("uplink|upstream"), _word("downlink|downstream")),
    (_word("isp|wan|internet"), _word("lan|users?|clients?")),
)
_ISP = _word("isp|internet|wan")

_DEVICE_WORDS = frozenset(
    "sw switch r rtr router core edge dist distribution agg acc access fw firewall gw gateway border asr isr pe ce "
    "cpe isp spine leaf srv server ap wlc".split())
_NOT_A_NAME = re.compile(r"^(vlan|lan|port|floor|fl|room|bldg|building|rack|area|as|mpls|link|line|user|pc|p2p)s?[-_]?\d*$",
                         re.IGNORECASE)
_PREFIX = re.compile(r"^(?:(?:up|down)?link|connect(?:s|ed|ion)?|conn|to|trunk|p2p|peer)[\s:_\-]+", re.IGNORECASE)
_PORT_SUFFIX = re.compile(r"[\s:_\-]+(?:g|gi|gig|ge|te|ten|xge|fa|eth|e|se|po|port)[a-z\-]*\d[\d/.]*$", re.IGNORECASE)
_AFTER_TO = re.compile(r"(?:^|[^A-Za-z0-9])(?:to|->|→|=>)[\s:_\-]+([^\s,;()\[\]]+)", re.IGNORECASE)


def peer_name(description: Optional[str]) -> Optional[str]:
    """Device name written in an interface description, or None. Only names that look like a device
    (`LINK-TO-SW-CORE-01`, `uplink CORE1`); free text such as `Users floor 2` gives None."""
    text = (description or "").strip()
    after = _AFTER_TO.search(text)
    candidates = ([(after[1], True)] if after else []) + [(t, False) for t in re.split(r"[\s,;()\[\]|]+", text)]
    for token, explicit in candidates:
        while (shorter := _PREFIX.sub("", token)) != token:
            token = shorter
        token = _PORT_SUFFIX.sub("", token).strip("-_.:")
        if not re.fullmatch(r"[A-Za-z][\w.\-]{1,62}", token, re.ASCII) or _NOT_A_NAME.match(token):
            continue
        if any(resolve(token, v) for v in Vendor):  # an interface name, not a device
            continue
        parts = [re.sub(r"\d", "", p).lower() for p in re.split(r"[-_.]", token)]
        if not re.search(r"[\d\-_]", token):
            continue
        if explicit or any(p in _DEVICE_WORDS for p in parts):
            return token
    return None


def name_tier(name: Optional[str]) -> Optional[int]:
    for part in re.split(r"[^A-Za-z]+", name or ""):
        if part.lower() in _TIER_WORDS:
            return _TIER_WORDS[part.lower()]
    return None


def is_public(ip: IPv4Address) -> bool:
    return not any(ip in n for n in _INTERNAL)


class _Device:
    """Read-only view of one analysed device."""

    def __init__(self, dev: dict, ir: DeviceConfigIR):
        self.id: int = dev["id"]
        self.name: str = dev["name"]
        self.vendor = Vendor(dev["vendor"])
        self.ir = ir
        self.tier = name_tier(self.name) or _ROLE_TIER.get(dev["role"])
        self.ports = {display_name(i.ref, self.vendor): i for i in ir.interfaces}
        self.port_of = {id(i): n for n, i in self.ports.items()}
        self.defaults: list[Optional[IPv4Address]] = [r.next_hop for r in ir.static_routes if r.destination == _DEFAULT]
        self.default_exits = {(r.exit_interface.if_type, r.exit_interface.number) for r in ir.static_routes
                              if r.destination == _DEFAULT and r.exit_interface}
        if ir.default_gateway:
            self.defaults.append(ir.default_gateway)
        self.dynamic = bool(ir.ospf or ir.rip or ir.bgp)

    def live(self) -> list[InterfaceIR]:
        """Addressed interfaces that can reach a neighbour (not loopback, not shut down)."""
        return [i for i in self.ir.interfaces if i.ipv4 is not None and not i.shutdown
                and i.if_type != "loopback" and i.ipv4.network.prefixlen < 32]

    def connected(self, ip: IPv4Address) -> Optional[InterfaceIR]:
        hits = [i for i in self.live() if ip in i.ipv4.network]  # type: ignore[union-attr]
        return max(hits, key=lambda i: i.ipv4.network.prefixlen, default=None)  # type: ignore[union-attr]

    def egress(self, ip: IPv4Address) -> Optional[InterfaceIR]:
        """Interface towards `ip`, only when the file proves it: connected subnet, a specific static
        route, or the default route of a device that runs no dynamic routing protocol."""
        if (direct := self.connected(ip)) is not None:
            return direct
        routes = [r for r in self.ir.static_routes if ip in r.destination
                  and (r.destination != _DEFAULT or not self.dynamic)]
        best = max(routes, key=lambda r: r.destination.prefixlen, default=None)
        if best is None:
            return self.connected(self.ir.default_gateway) if self.ir.default_gateway and not self.dynamic else None
        if best.exit_interface:
            return next((i for i in self.ir.interfaces if i.ref == best.exit_interface), None)
        return self.connected(best.next_hop) if best.next_hop else None


# ------------------------------------------------------------------------------------ direction


def _nat(iface: Optional[InterfaceIR]) -> Optional[str]:
    texts = [n.text.strip() for n in iface.notes] if iface else []
    if any(_NAT_OUT.match(t) for t in texts):
        return UP
    return DOWN if any(_NAT_IN.match(t) for t in texts) else None


def _default(dev: _Device, iface: Optional[InterfaceIR], peer_ips: set[str]) -> Optional[str]:
    if any(h is not None and str(h) in peer_ips for h in dev.defaults):
        return UP
    return UP if iface is not None and (iface.if_type, iface.number) in dev.default_exits else None


def _described(iface: Optional[InterfaceIR]) -> Optional[str]:
    text = (iface.description if iface else None) or ""
    for up, down in _DESC_RULES:
        hits = (bool(up.search(text)), bool(down.search(text)))
        if hits != (False, False):
            return UP if hits == (True, False) else DOWN if hits == (False, True) else None
    return None


def _by_tier(mine: Optional[int], theirs: Optional[int]) -> Optional[str]:
    if mine is None or theirs is None:
        return None
    return UP if theirs > mine else DOWN if theirs < mine else PEER


def _iface_ips(iface: Optional[InterfaceIR]) -> set[str]:
    if iface is None:
        return set()
    own = {str(iface.ipv4.ip)} if iface.ipv4 else set()
    return own | {str(g.virtual_ip) for g in iface.vrrp_groups if g.virtual_ip}


def _link_direction(a: _Device, ia: Optional[InterfaceIR], b: _Device, ib: Optional[InterfaceIR]) -> tuple[str, Optional[str]]:
    evidence = (
        ("nat", _nat(ia), _nat(ib)),
        ("default_route", _default(a, ia, _iface_ips(ib)), _default(b, ib, _iface_ips(ia))),
        ("description", _described(ia), _described(ib)),
        ("tier", _by_tier(a.tier, b.tier), None),
    )
    for reason, va, vb in evidence:
        votes = {v for v in (va, _FLIP[vb] if vb else None) if v}
        if len(votes) == 1:
            return votes.pop(), reason
    return UNKNOWN, None


def _set_direction(link: dict, direction: str, reason: Optional[str]) -> None:
    link.update(direction=direction, traffic=TRAFFIC[direction], direction_reason=reason)


# ---------------------------------------------------------------------------------------- stubs


class _Stubs:
    def __init__(self) -> None:
        self.items: list[dict] = []
        self.links: list[dict] = []

    def get(self, *, ip: Optional[str] = None, name: Optional[str] = None, subnet: Optional[str] = None,
            key: Optional[str] = None) -> dict:
        """Find or create. Identity = the IP address, else the described name, else `key` (a subnet or
        an unnamed ISP port, which must never merge with another one)."""
        low = name.lower() if name else None
        for s in self.items:
            if (ip and ip in s["ips"]) or (low and (s["name"] or "").lower() == low) or (key and s["_key"] == key):
                break
        else:
            s = {"id": f"stub-{len(self.items)}", "label": "", "name": None, "name_source": None, "ips": [],
                 "subnet": None, "asn": None, "networks": [], "categories": [], "status": "unuploaded", "_key": key}
            self.items.append(s)
        if name and not s["name"]:
            s["name"], s["name_source"] = name, "description"
        if ip and ip not in s["ips"]:
            s["ips"].append(ip)
        s["subnet"] = s["subnet"] or subnet
        return s

    @staticmethod
    def tag(stub: dict, category: str) -> None:
        if category not in stub["categories"]:
            stub["categories"].append(category)

    def link(self, dev: _Device, iface: Optional[InterfaceIR], stub: dict, kind: str, ip: Optional[str],
             ip_source: Optional[str]) -> dict:
        port = dev.port_of[id(iface)] if iface is not None else None
        for l in self.links:
            if (l["device"], l["port"], l["stub"]) == (dev.id, port, stub["id"]):
                if l["remote_ip"] is None:
                    l["remote_ip"], l["remote_ip_source"] = ip, ip_source
                return l
        link = {
            "device": dev.id, "port": port, "local_ip": str(iface.ipv4) if iface and iface.ipv4 else None,
            "stub": stub["id"], "remote_ip": ip, "remote_ip_source": ip_source,
            "subnet": str(iface.ipv4.network) if iface and iface.ipv4 else None, "kind": kind, "source": "rule",
            "direction": UNKNOWN, "traffic": None, "direction_reason": None,
        }
        self.links.append(link)
        return link


def _p2p_peer(iface: InterfaceIR) -> Optional[IPv4Address]:
    """The only other host of a /30 or /31."""
    ip, net = iface.ipv4.ip, iface.ipv4.network  # type: ignore[union-attr]
    if net.prefixlen not in (30, 31):
        return None
    others = [h for h in net.hosts() if h != ip]
    return others[0] if len(others) == 1 else None


def _device_stubs(dev: _Device, stubs: _Stubs, owned: set[str], names: list[str], linked: set[tuple[int, str]]) -> None:
    ir = dev.ir
    hops: dict[str, list[IPv4Network]] = {}
    for r in ir.static_routes:
        if r.next_hop and str(r.next_hop) not in owned:
            hops.setdefault(str(r.next_hop), []).append(r.destination)
    if ir.default_gateway and str(ir.default_gateway) not in owned:
        hops.setdefault(str(ir.default_gateway), []).append(_DEFAULT)
    neighbors = {str(n.address): n for n in (ir.bgp.neighbors if ir.bgp else []) if str(n.address) not in owned}

    def attach(ip: str, iface: Optional[InterfaceIR], name: Optional[str] = None) -> None:
        stub = stubs.get(ip=ip, name=name)
        source = "next_hop" if ip in hops else "bgp_neighbor" if ip in neighbors else "inferred_p2p"
        kind = {"next_hop": "next_hop", "bgp_neighbor": "bgp", "inferred_p2p": "connected"}[source]
        stubs.link(dev, iface, stub, kind, ip, source)
        if ip in hops:
            stubs.tag(stub, "next_hop")
            stub["networks"] += [str(n) for n in hops[ip] if str(n) not in stub["networks"]]
        if ip in neighbors:
            stubs.tag(stub, "bgp")
            stub["asn"] = neighbors[ip].remote_as
            if neighbors[ip].remote_as != ir.bgp.asn:  # type: ignore[union-attr]
                stub["status"] = "external"
        if source == "inferred_p2p":
            stubs.tag(stub, "p2p")
        if iface is not None and (_nat(iface) == UP or _ISP.search(iface.description or "")):
            stub["status"] = "external"
            stubs.tag(stub, "isp")
        if is_public(IPv4Address(ip)):
            stub["status"] = "external"

    done: set[str] = set()
    for iface in ir.interfaces:
        if iface.shutdown or iface.if_type == "loopback":
            continue
        port = dev.port_of[id(iface)]
        desc = (iface.description or "").lower()
        # VLAN interface descriptions name the VLAN, access-port ones the end host: neither is a peer device.
        describes_peer = iface.if_type != "vlanif" and iface.port_mode != "access"
        to_uploaded = any(len(n) >= 3 and n.lower() in desc for n in names if n != dev.name)
        name = peer_name(iface.description) if describes_peer and not to_uploaded else None
        if name and name.lower() in {n.lower() for n in names}:
            name = None
        is_linked = (dev.id, port) in linked
        if iface.ipv4 is not None and iface.ipv4.network.prefixlen < 32:
            here = [ip for ip in {**hops, **neighbors} if dev.connected(IPv4Address(ip)) is iface]
            if not here and not is_linked and (other := _p2p_peer(iface)) and str(other) not in owned:
                here = [str(other)]
            # One peer on the port: the described name is its name. Several: the name is ambiguous.
            for ip in here:
                attach(ip, iface, name if len(here) == 1 else None)
            done |= set(here)
            if here and (len(here) == 1 or not name):
                continue
        if is_linked or not describes_peer:
            continue
        if name:
            stub = stubs.get(name=name)
            stubs.tag(stub, "description")
            stubs.link(dev, iface, stub, "description", None, None)
        elif _ISP.search(iface.description or "") and not to_uploaded:
            stub = stubs.get(key=f"isp:{dev.id}:{port}", subnet=str(iface.ipv4.network) if iface.ipv4 else None)
            stubs.link(dev, iface, stub, "description", None, None)
        elif iface.ipv4 is not None and iface.ipv4.network.prefixlen < 30:
            net = str(iface.ipv4.network)
            stub = stubs.get(key=f"net:{net}", subnet=net)
            stubs.tag(stub, "subnet")
            stubs.link(dev, iface, stub, "subnet", None, None)
            continue
        else:
            continue
        if _ISP.search(iface.description or ""):
            stub["status"] = "external"
            stubs.tag(stub, "isp")
    for ip in {**hops, **neighbors}:
        if ip not in done:  # recursive next hop / multihop BGP: the local port is only given when provable
            attach(ip, dev.egress(IPv4Address(ip)))

    services = [("ntp", s.address) for s in ir.ntp_servers] + [("syslog", s.address) for s in ir.syslog_hosts]
    services += [("dhcp", a) for i in ir.interfaces for a in i.dhcp_relay_servers]
    for category, address in services:
        ip = str(address)
        if ip in owned:
            continue
        stub = stubs.get(ip=ip)
        stubs.tag(stub, category)
        if is_public(address):
            stub["status"] = "external"
        stubs.link(dev, dev.egress(address), stub, "service", ip, category)


def _stub_direction(dev: _Device, iface: Optional[InterfaceIR], link: dict, stub: dict) -> tuple[str, Optional[str]]:
    tier = 5 if "isp" in stub["categories"] else name_tier(stub["name"])
    foreign_as = stub["asn"] is not None and dev.ir.bgp is not None and stub["asn"] != dev.ir.bgp.asn
    specific_only = "next_hop" in stub["categories"] and "0.0.0.0/0" not in stub["networks"]
    evidence = [
        ("nat", _nat(iface)),
        ("default_route", _default(dev, iface, set(stub["ips"]) if link["kind"] != "service" else set())),
        ("description", _described(iface)),
        ("ebgp", UP if foreign_as else None),
        ("tier", _by_tier(dev.tier, tier)),
        # Only specific prefixes sit behind this next hop while the default route leaves elsewhere.
        ("static_route", DOWN if specific_only and (dev.defaults or dev.default_exits) else None),
        ("lan_subnet", DOWN if link["kind"] == "subnet" else None),
    ]
    return next(((d, r) for r, d in evidence if d), (UNKNOWN, None))


def _label(stub: dict) -> str:
    if stub["name"]:
        return stub["name"]
    if "isp" in stub["categories"]:
        return "ISP / WAN"
    return stub["ips"][0] if stub["ips"] else stub["subnet"] or "?"


def annotate(devices: list[dict], irs: list[DeviceConfigIR], links: list[dict]) -> tuple[list[dict], list[dict]]:
    """Adds direction fields to `links` and to every device port; returns (stubs, stub_links)."""
    views = [_Device(d, ir) for d, ir in zip(devices, irs)]
    for l in links:
        a, b = views[l["a"]], views[l["b"]]
        direction, reason = _link_direction(a, a.ports.get(l["a_port"]), b, b.ports.get(l["b_port"]))
        _set_direction(l, direction, reason)
        l["b_direction"] = _FLIP[direction]

    owned = {ip for v in views for i in v.ir.interfaces for ip in _iface_ips(i)}
    linked = {(l[e], l[f"{e}_port"]) for l in links for e in ("a", "b") if l[f"{e}_port"]}
    stubs = _Stubs()
    for v in views:
        _device_stubs(v, stubs, owned, [x.name for x in views], linked)

    by_id = {s["id"]: s for s in stubs.items}
    for l in stubs.links:
        v = views[l["device"]]
        _set_direction(l, *_stub_direction(v, v.ports.get(l["port"]), l, by_id[l["stub"]]))
    # A service is reached through a port: it has that port's direction, when known.
    for l in stubs.links:
        if l["kind"] == "service" and l["direction"] == UNKNOWN and l["port"]:
            known = [x for x in stubs.links if (x["device"], x["port"]) == (l["device"], l["port"]) and x["direction"] != UNKNOWN]
            if known:
                _set_direction(l, known[0]["direction"], known[0]["direction_reason"])
    for s in stubs.items:
        s["label"] = _label(s)
        # Only a server the device uses, not a next hop / neighbour: the map keeps it behind a toggle.
        s["service"] = bool(s["categories"]) and SERVICE_CATEGORIES.issuperset(s["categories"])
        del s["_key"]

    for dev, v in zip(devices, views):
        for port in dev["ports"]:
            iface = v.ports[port["name"]]
            ends = [(l["direction"], l["direction_reason"]) for l in links if (l["a"], l["a_port"]) == (v.id, port["name"])]
            ends += [(l["b_direction"], l["direction_reason"]) for l in links if (l["b"], l["b_port"]) == (v.id, port["name"])]
            ends += [(l["direction"], l["direction_reason"]) for l in stubs.links
                     if (l["device"], l["port"]) == (v.id, port["name"]) and l["kind"] != "service"]
            ends = [e for e in ends if e[0] != UNKNOWN]
            if not ends and port["role"] != "unused" and not iface.shutdown:
                ends = [(d, r) for r, d in (("nat", _nat(iface)), ("description", _described(iface)),
                                            ("access_port", DOWN if port["role"] == "access" else None)) if d][:1]
            agreed = len({d for d, _ in ends}) == 1
            _set_direction(port, *(ends[0] if agreed else (UNKNOWN, None)))
    return stubs.items, stubs.links
