"""Configuration audit (module 7): what one device configuration lacks or does riskily, and what to add.

Pure rules, deterministic. A finding states what was (not) found in the uploaded file and proposes lines
for BOTH vendors. Proposals are advisory only (proposal 7.6): they are never sent to a device.
  * Values the file does not contain are never guessed: such lines are comments with a <PLACEHOLDER>.
  * Credentials: the raw text is only used for yes/no pattern checks. A finding carries line numbers and
    fixed text, never any part of a credential line.

kind: "gap" (missing), "incomplete" (present but unfinished), "risk" (present and unsafe).
"""

from __future__ import annotations

import re
from typing import Callable, Optional

from backend.core.hardware import PortState, port_state
from backend.core.ir import DeviceConfigIR, InterfaceIR, Vendor
from backend.core.rules.interface_names import display_name
from backend.core.topology_peers import is_public

C, H = Vendor.CISCO_IOS_XE, Vendor.HUAWEI_VRP
SEVERITIES = ("high", "medium", "low")
KINDS = ("gap", "incomplete", "risk")
CATEGORIES = ("routing", "security", "logging", "ntp", "ha", "qos", "interface")
MAX_SHOWN = 12


class _Audit:
    def __init__(self, dev: dict, ir: DeviceConfigIR, raw: str, stub_links: list[dict], stubs: list[dict]):
        self.dev, self.ir = dev, ir
        self.vendor = Vendor(dev["vendor"])
        self.lines = [l.strip() for l in raw.splitlines()]
        self.ports = {p["name"]: p for p in dev["ports"]}
        self.phys = [i for i in ir.interfaces if not i.is_virtual]
        self.used = [i for i in self.phys if not i.shutdown and port_state(i) is not PortState.UNUSED]
        external = {s["id"] for s in stubs if s["status"] == "external"}
        wan = {l["port"] for l in stub_links if l["stub"] in external and l["port"] and l["kind"] != "service"}
        self.wan = [i for i in self.phys if self.name(i) in wan]
        self.defaults = [r for r in ir.static_routes if r.destination.prefixlen == 0]
        self.is_router = dev["role"] in ("edge_router", "router", "l3_switch") or bool(self.wan)
        self.findings: list[dict] = []

    def name(self, iface: InterfaceIR, vendor: Optional[Vendor] = None) -> str:
        return display_name(iface.ref, vendor or self.vendor)

    def grep(self, pattern: str) -> list[int]:
        """Line numbers whose text matches (anchored at the start of the command)."""
        rx = re.compile(pattern, re.IGNORECASE)
        return [no for no, text in enumerate(self.lines, start=1) if rx.match(text)]

    def words(self, pattern: str) -> set[str]:
        """First capture group of every matching line (ACL / policy names; never used on credentials)."""
        rx = re.compile(pattern, re.IGNORECASE)
        return {m[1] for text in self.lines if (m := rx.match(text))}

    def per_port(self, ifaces: list[InterfaceIR], cisco: list[str], huawei: list[str]) -> dict[str, list[str]]:
        """The same sub-commands under every port (type name translated, number verbatim). When every
        sub-command is a commented placeholder the header is commented too: nothing half-pasteable."""
        out: dict[str, list[str]] = {}
        for v, body in ((C, cisco), (H, huawei)):
            mark = v.comment_marker
            prefix = f"{mark} " if all(b.startswith(mark) for b in body) else ""
            sub = [f"{mark}  {b[len(mark):].strip()}" if b.startswith(mark) else f" {b}" for b in body]
            out[v.value] = [x for i in ifaces for x in (f"{prefix}interface {self.name(i, v)}", *sub)]
        return out

    def add(self, id_: str, category: str, severity: str, kind: str, title: tuple[str, str], detail: tuple[str, str],
            cisco: Optional[list[str]] = None, huawei: Optional[list[str]] = None, *,
            ports: Optional[list[InterfaceIR]] = None, lines: Optional[list[int]] = None,
            suggest: Optional[dict[str, list[str]]] = None) -> None:
        self.findings.append({
            "id": id_, "category": category, "severity": severity, "kind": kind,
            "title_th": title[0], "title_en": title[1], "detail_th": detail[0], "detail_en": detail[1],
            "ports": [self.name(i) for i in (ports or [])][:MAX_SHOWN], "port_count": len(ports or []),
            "lines": (lines or [])[:MAX_SHOWN],
            "suggestion": suggest or {C.value: cisco or [], H.value: huawei or []},
        })


# --------------------------------------------------------------------------------------- checks


def _routing(a: _Audit) -> None:
    ir = a.ir
    addressed = [i for i in ir.interfaces if i.ipv4 is not None and i.if_type != "loopback" and not i.shutdown]
    if a.is_router and len(addressed) > 1 and not (ir.ospf or ir.rip or ir.bgp or ir.static_routes or ir.default_gateway):
        a.add("routing.none", "routing", "high", "gap",
              ("ไม่พบการจัดเส้นทาง", "No routing configured"),
              ("มีหลายเครือข่ายย่อย แต่ไม่มี Static Route หรือโปรโตคอลจัดเส้นทาง",
               "Several subnets are configured but there is no static route or routing protocol"),
              ["! ip route 0.0.0.0 0.0.0.0 <NEXT_HOP>"], ["# ip route-static 0.0.0.0 0.0.0.0 <NEXT_HOP>"])
    elif a.is_router and not a.defaults and not ir.default_gateway:
        a.add("routing.no_default", "routing", "medium", "gap",
              ("ไม่พบเส้นทางเริ่มต้น (Default Route)", "No static default route"),
              ("อาจได้รับจากโปรโตคอลจัดเส้นทางก็ได้ โปรดตรวจสอบบนอุปกรณ์จริง",
               "It may be learned dynamically; check the routing table on the device"),
              ["! ip route 0.0.0.0 0.0.0.0 <NEXT_HOP>"], ["# ip route-static 0.0.0.0 0.0.0.0 <NEXT_HOP>"])
    nets = [i.ipv4.network for i in addressed if i.ipv4]
    far = [r for r in ir.static_routes if r.next_hop and not any(r.next_hop in n for n in nets)]
    if far:
        routes = ", ".join(f"{r.destination} → {r.next_hop}" for r in far[:6])
        a.add("routing.next_hop_unreachable", "routing", "medium", "incomplete",
              ("Next Hop ไม่อยู่ในเครือข่ายที่ต่อตรง", "Next hop is not on a connected subnet"),
              (f"เส้นทางนี้ใช้งานได้เมื่อมีเส้นทางอื่นพาไปถึง Next Hop เท่านั้น: {routes}",
               f"The route only works if another route reaches the next hop: {routes}"),
              lines=[n for r in far for n in r.source_lines])
    if ir.ospf:
        _ospf(a)
    if ir.rip and ir.rip.version != 2:
        a.add("routing.rip_v1", "routing", "medium", "risk",
              ("RIP ไม่ได้ระบุ Version 2", "RIP is not set to version 2"),
              ("Version 1 ไม่ส่ง Subnet Mask ทำให้เส้นทางผิดได้", "Version 1 carries no subnet mask, so routes can be wrong"),
              ["router rip", " version 2"], [f"rip {ir.rip.process_id}", " version 2", " quit"])
    if ir.bgp:
        ext = [n for n in ir.bgp.neighbors if n.remote_as != ir.bgp.asn]
        filtered = a.grep(r"(neighbor|peer)\s+\S+\s+(prefix-list|route-map|filter-list|distribute-list|ip-prefix"
                          r"|route-policy|filter-policy|as-path-filter)\b")
        if ext and not filtered:
            peers = ", ".join(f"{n.address} (AS {n.remote_as})" for n in ext[:6])
            a.add("routing.ebgp_no_filter", "routing", "medium", "gap",
                  ("eBGP ไม่มีการกรองเส้นทาง", "eBGP session without route filtering"),
                  (f"รับและประกาศเส้นทางทั้งหมดกับ {peers} ควรกำหนดนโยบายกรองเส้นทางเอง",
                   f"Every route is accepted from and advertised to {peers}. Define a route filter yourself"),
                  ["! ip prefix-list <NAME> seq 5 permit <PREFIX>", f"! router bgp {ir.bgp.asn}",
                   f"!  neighbor {ext[0].address} prefix-list <NAME> out"],
                  ["# ip ip-prefix <NAME> index 5 permit <PREFIX> <LENGTH>", f"# bgp {ir.bgp.asn}",
                   f"#  peer {ext[0].address} ip-prefix <NAME> export"])


def _ospf(a: _Audit) -> None:
    ospf = a.ir.ospf
    assert ospf is not None
    if ospf.router_id is None:
        a.add("routing.ospf_no_router_id", "routing", "low", "gap",
              ("OSPF ไม่ได้กำหนด Router ID", "OSPF router ID is not set"),
              ("อุปกรณ์จะเลือกเองและอาจเปลี่ยนเมื่อเริ่มระบบใหม่", "The device picks one itself and it can change after a restart"),
              [f"! router ospf {ospf.process_id}", "!  router-id <ROUTER_ID>"],
              [f"# ospf {ospf.process_id} router-id <ROUTER_ID>"])

    def covered(i: InterfaceIR) -> bool:
        ip = int(i.ipv4.ip)  # type: ignore[union-attr]
        return any((ip ^ int(n.address)) & ~int(n.wildcard) & 0xFFFFFFFF == 0 for area in ospf.areas for n in area.networks)

    wan = {a.name(i) for i in a.wan}
    inside = [i for i in a.ir.interfaces
              if i.ipv4 is not None and not i.shutdown and i.if_type != "loopback" and a.name(i) not in wan]
    per_interface = a.grep(r"(ip\s+ospf\s+\d+\s+area|ospf\s+enable)\b")  # activation the IR does not model
    missing = [] if per_interface or any(r.protocol == "connected" for r in ospf.redistribute) \
        else [i for i in inside if not covered(i)]
    if missing:
        nets = [i.ipv4.network for i in missing if i.ipv4]
        shown = ", ".join(str(n) for n in nets[:6])
        a.add("routing.ospf_not_advertised", "routing", "medium", "incomplete",
              ("เครือข่ายย่อยไม่ได้ประกาศใน OSPF", "Connected subnets not advertised in OSPF"),
              (f"ไม่มีคำสั่ง network ครอบคลุม: {shown}", f"No network statement covers: {shown}"),
              [f"! router ospf {ospf.process_id}", *(f"!  network {n.network_address} {n.hostmask} area <AREA>" for n in nets)],
              [f"# ospf {ospf.process_id}", "#  area <AREA>", *(f"#   network {n.network_address} {n.hostmask}" for n in nets)],
              ports=missing)
    silent = {(r.if_type, r.number) for r in ospf.silent_interfaces}
    loud = [i for i in inside if covered(i) and not ospf.silent_all and (i.if_type, i.number) not in silent
            and (i.if_type == "vlanif" or a.ports.get(a.name(i), {}).get("direction_reason") == "lan_subnet")]
    if loud:
        a.add("routing.ospf_not_passive", "routing", "low", "risk",
              ("OSPF ส่ง Hello ไปฝั่งผู้ใช้", "OSPF hellos are sent towards user subnets"),
              ("ถ้าไม่มีเราเตอร์เพื่อนบ้านบน Interface เหล่านี้ ควรตั้งเป็น Passive / Silent",
               "If no OSPF neighbour sits on these interfaces, make them passive / silent"),
              [f"router ospf {ospf.process_id}", *(f" passive-interface {a.name(i, C)}" for i in loud)],
              [f"ospf {ospf.process_id}", *(f" silent-interface {a.name(i, H)}" for i in loud), " quit"], ports=loud)
    if not a.grep(r"(ip\s+ospf\s+(authentication|message-digest-key)|area\s+\S+\s+authentication|ospf\s+authentication-mode"
                  r"|authentication-mode\s+(md5|hmac|simple|keychain))"):
        a.add("routing.ospf_no_auth", "routing", "low", "gap",
              ("OSPF ไม่มีการยืนยันตัวตน", "OSPF neighbours are not authenticated"),
              ("ตั้งคีย์เองบนอุปกรณ์ทั้งสองฝั่ง ระบบไม่สร้างคีย์ให้",
               "Configure the key yourself on both ends; the system never creates keys"))


def _management(a: _Audit) -> None:
    vty = [v for v in a.ir.vty_lines if v.kind == "vty"]
    at = [n for v in vty for n in v.source_lines]
    if not vty:
        a.add("security.vty_missing", "security", "medium", "gap",
              ("ไม่พบการตั้งค่า VTY", "No VTY configuration"),
              ("ช่องทางจัดการระยะไกลใช้ค่าเริ่มต้นของอุปกรณ์", "Remote management runs on the device defaults"),
              ["line vty 0 4", " login local", " transport input ssh", " exec-timeout 10 0"],
              ["user-interface vty 0 4", " authentication-mode aaa", " protocol inbound ssh", " idle-timeout 10 0", " quit"])
    else:
        ssh_only = (["line vty 0 4", " transport input ssh"], ["user-interface vty 0 4", " protocol inbound ssh", " quit"])
        if any("telnet" in (v.transport or []) for v in vty):
            a.add("security.telnet", "security", "high", "risk",
                  ("เปิดให้เข้าผ่าน Telnet", "Telnet is allowed"),
                  ("Telnet ส่งข้อมูลเข้าสู่ระบบแบบไม่เข้ารหัส ควรเหลือเฉพาะ SSH", "Telnet sends logins in clear text; allow SSH only"),
                  *ssh_only, lines=at)
        elif any(v.transport is None for v in vty):
            a.add("security.vty_transport_default", "security", "medium", "risk",
                  ("VTY ไม่ได้ระบุโปรโตคอลที่อนุญาต", "VTY does not state the allowed protocol"),
                  ("ค่าเริ่มต้นต่างกันตามรุ่นและเวอร์ชัน บางรุ่นเปิด Telnet",
                   "The default depends on the release and can include Telnet"), *ssh_only, lines=at)
        if not a.grep(r"(access-class\s+\S+|acl\s+(name\s+)?\S+\s+inbound)\b"):
            a.add("security.vty_no_acl", "security", "medium", "gap",
                  ("VTY ไม่จำกัดเครือข่ายที่เข้าจัดการได้", "VTY is not restricted to a management network"),
                  ("ทุกเครือข่ายที่ส่งถึงอุปกรณ์ได้จะลองเข้าสู่ระบบได้", "Any network that can reach the device can try to log in"),
                  ["! ip access-list standard NM-MGMT", "!  permit <MGMT_NETWORK> <WILDCARD>", "! line vty 0 4",
                   "!  access-class NM-MGMT in"],
                  ["# acl number 2010", "#  rule 5 permit source <MGMT_NETWORK> <WILDCARD>", "# user-interface vty 0 4",
                   "#  acl 2010 inbound"], lines=at)
        if not any(v.login_local for v in vty) and not a.grep(
                r"(login\s+(local|authentication)|aaa\s+authentication\s+login|authentication-mode\s+aaa)\b"):
            a.add("security.vty_no_aaa", "security", "medium", "risk",
                  ("VTY ไม่ได้ยืนยันตัวตนรายบุคคล", "VTY has no per-user authentication"),
                  ("ควรใช้บัญชีผู้ใช้ในเครื่องหรือ AAA (สร้างบัญชีเองบนอุปกรณ์ก่อน)",
                   "Use local accounts or AAA (create the accounts on the device yourself first)"),
                  ["line vty 0 4", " login local"], ["user-interface vty 0 4", " authentication-mode aaa", " quit"], lines=at)
    if not (a.ir.ssh_server and a.ir.ssh_server.version2_only):
        a.add("security.ssh_v2", "security", "low", "gap",
              ("ไม่ได้บังคับใช้ SSH Version 2", "SSH version 2 is not enforced"),
              ("ควรปิดการรองรับ SSH Version 1 อย่างชัดเจน", "Refuse SSH version 1 explicitly"),
              ["ip ssh version 2"], ["ssh server compatible-ssh1x disable"])
    if http := a.grep(r"(ip\s+http\s+server|http\s+server\s+enable)\s*$"):
        a.add("security.http", "security", "medium", "risk",
              ("เปิดหน้าเว็บจัดการแบบ HTTP", "Plain HTTP management is enabled"),
              ("HTTP ไม่เข้ารหัส ควรปิดหากไม่ใช้", "HTTP is not encrypted; disable it if unused"),
              ["no ip http server"], ["undo http server enable"], lines=http)
    if weak := a.grep(r"(enable\s+password|username\s+\S+\s+(privilege\s+\d+\s+)?password)\b"):
        a.add("security.weak_credentials", "security", "high", "risk",
              ("เก็บข้อมูลเข้าสู่ระบบแบบอ่อนแอ", "Credentials stored in a weak form"),
              ("รูปแบบนี้ถอดกลับได้ง่าย ให้ตั้งใหม่แบบ Hash บนอุปกรณ์เอง (ระบบไม่แสดงค่า)",
               "This form is easily reversed; set it again as a hash on the device (the value is never shown)"), lines=weak)
    if comm := a.grep(r"(snmp-server|snmp-agent)\s+community\b"):
        rw = bool(a.grep(r"(snmp-server\s+community\s+\S+.*\brw\b|snmp-agent\s+community\s+write\b)"))
        a.add("security.snmp_v2c", "security", "high" if rw else "medium", "risk",
              ("ใช้ SNMP v1/v2c" + (" แบบเขียนได้" if rw else ""), "SNMP v1/v2c is in use" + (" with write access" if rw else "")),
              ("ข้อมูลส่งแบบไม่เข้ารหัส ควรย้ายไป SNMPv3 (สร้างผู้ใช้เองบนอุปกรณ์)",
               "It is not encrypted; move to SNMPv3 (create the users on the device yourself)"),
              ["snmp-server group NM-V3 v3 priv"], ["snmp-agent group v3 NM-V3 privacy"], lines=comm)


def _edge_filters(a: _Audit) -> None:
    open_wan = [i for i in a.wan if i.acl_in is None and not any(
        re.match(r"(ip\s+access-group\s+\S+\s+in\b|traffic-filter\s+inbound|zone-member|ip\s+inspect)", n.text.strip(), re.I)
        for n in i.notes)]
    if open_wan:
        a.add("security.wan_no_acl", "security", "high", "gap",
              ("พอร์ตฝั่งภายนอกไม่มี ACL ขาเข้า", "No inbound ACL on the external port"),
              ("ทราฟฟิกจากภายนอกเข้าถึงอุปกรณ์ได้โดยไม่ถูกกรอง ต้องกำหนดนโยบายเอง",
               "Outside traffic reaches the device unfiltered; define the policy yourself"),
              ["! ip access-list extended NM-WAN-IN", "!  permit <PROTOCOL> <SOURCE> <DESTINATION>",
               *(x for i in open_wan for x in (f"! interface {a.name(i, C)}", "!  ip access-group NM-WAN-IN in"))],
              ["# acl name NM-WAN-IN advance", "#  rule 5 permit <PROTOCOL> source <SOURCE> destination <DESTINATION>",
               *(x for i in open_wan for x in (f"# interface {a.name(i, H)}", "#  traffic-filter inbound acl name NM-WAN-IN"))],
              ports=open_wan)
    wide = []
    for i in a.wan:
        acl = a.ir.acl(i.acl_in.key) if i.acl_in else None
        if acl and acl.entries and acl.entries[0].action == "permit" and acl.entries[0].is_catch_all:
            wide.append(i)
    if wide:
        a.add("security.wan_acl_permit_any", "security", "high", "risk",
              ("ACL ฝั่งภายนอกอนุญาตทุกอย่าง", "The external ACL permits everything"),
              ("กฎแรกเป็น permit any จึงไม่ได้กรองอะไรเลย", "Its first entry is `permit any`, so nothing is filtered"), ports=wide)

    if a.vendor is C:
        used = a.words(r"(?:ip\s+access-group|access-class)\s+(\S+)")
        defined = a.words(r"access-list\s+(\S+)") | a.words(r"ip\s+access-list\s+(?:standard|extended)\s+(\S+)")
        policies = a.words(r"service-policy\s+(?:input|output)\s+(\S+)") - a.words(r"policy-map\s+(?:type\s+\S+\s+)?(\S+)")
    else:
        used = (a.words(r"traffic-filter\s+(?:inbound|outbound)\s+acl\s+(?:name\s+)?(\S+)")
                | a.words(r"acl\s+(?:name\s+)?(\S+)\s+(?:inbound|outbound)\b"))
        defined = a.words(r"acl\s+(?:number\s+|name\s+)?(\S+)(?=\s|$)(?!\s+(?:inbound|outbound)\b)")
        policies = a.words(r"traffic-policy\s+(\S+)\s+(?:inbound|outbound)") - a.words(r"traffic\s+policy\s+(\S+)")
    if undefined := sorted(used - defined):
        names = ", ".join(undefined)
        a.add("security.acl_undefined", "security", "high", "incomplete",
              ("อ้างถึง ACL ที่ไม่มีในไฟล์", "References an ACL that is not defined"),
              (f"ACL: {names} ผลลัพธ์ขึ้นกับรุ่น อาจอนุญาตหรือปิดกั้นทั้งหมด",
               f"ACL: {names}. Depending on the platform this permits or blocks everything"),
              lines=a.grep(r"(ip\s+access-group|access-class|traffic-filter|acl)\b.*\s(" + "|".join(map(re.escape, undefined)) + r")(\s|$)"))
    if policies:
        names = ", ".join(sorted(policies))
        a.add("qos.policy_undefined", "qos", "medium", "incomplete",
              ("ใช้ QoS Policy ที่ไม่มีในไฟล์", "Applies a QoS policy that is not defined"), (f"Policy: {names}", f"Policy: {names}"))

    marked, rule = a.grep(r"ip\s+nat\s+(inside|outside)\s*$"), a.grep(r"ip\s+nat\s+(inside|outside)\s+source\b")
    if marked and not rule:
        a.add("routing.nat_incomplete", "routing", "medium", "incomplete",
              ("ตั้งค่า NAT ไม่ครบ", "NAT is incomplete"),
              ("ระบุ Interface ฝั่ง inside/outside แล้ว แต่ไม่มีกฎ ip nat inside source",
               "Interfaces are marked inside/outside but there is no `ip nat inside source` rule"),
              ["! ip nat inside source list <ACL> interface <OUTSIDE_INTERFACE> overload"],
              ["# interface <OUTSIDE_INTERFACE>", "#  nat outbound <ACL>"], lines=marked)
    public = [i for i in a.wan if i.ipv4 is not None and is_public(i.ipv4.ip)]
    if public and not a.grep(r"(ip\s+nat|nat\s+(outbound|server|static|address-group))\b"):
        a.add("routing.no_nat", "routing", "low", "gap",
              ("ไม่พบ NAT ที่พอร์ตฝั่งภายนอก", "No NAT on the external port"),
              ("ต้องมีเมื่อเครือข่ายภายในใช้ Private IP และออกอินเทอร์เน็ตผ่านอุปกรณ์นี้",
               "Needed only if private internal networks reach the Internet through this device"),
              [f"! ip nat inside source list <ACL> interface {a.name(public[0], C)} overload"],
              [f"# interface {a.name(public[0], H)}", "#  nat outbound <ACL>"], ports=public)


def _access_ports(a: _Audit) -> None:
    ir = a.ir
    access = [i for i in a.used if i.port_mode == "access" and i.channel_group is None]
    if not access:
        return
    vlans = sorted({i.access_vlan for i in access if i.access_vlan})
    if vlans and not (ir.dhcp_snooping and (ir.dhcp_snooping.enabled or ir.dhcp_snooping.vlans)):
        a.add("security.no_dhcp_snooping", "security", "medium", "gap",
              ("ไม่มี DHCP Snooping", "DHCP snooping is off"),
              ("เครื่องผู้ใช้ตั้ง DHCP Server ปลอมได้ ต้องตั้งพอร์ต Uplink เป็น Trusted ก่อนเปิดใช้",
               "A user could run a rogue DHCP server. Mark the uplinks as trusted before enabling it"),
              [f"ip dhcp snooping vlan {','.join(str(v) for v in vlans)}", "ip dhcp snooping"],
              ["dhcp enable", "dhcp snooping enable", *(x for v in vlans for x in (f"vlan {v}", " dhcp snooping enable", " quit"))])
    unsafe = [i for i in access if not i.port_security]
    if unsafe:
        a.add("security.no_port_security", "security", "low", "gap",
              ("พอร์ตผู้ใช้ไม่จำกัดจำนวน MAC", "No MAC limit on end-user ports"),
              ("ควรจำกัดจำนวน MAC ต่อพอร์ต", "Limit the number of MAC addresses per port"), ports=unsafe,
              suggest=a.per_port(unsafe,
                                 ["switchport port-security maximum 2", "switchport port-security violation restrict",
                                  "switchport port-security"],
                                 ["port-security enable", "port-security max-mac-num 2",
                                  "port-security protect-action restrict", "quit"]))
    edge = [i for i in access if i.stp_edge]
    if edge and not ir.stp_bpdu_protection and not a.grep(
            r"spanning-tree\s+(bpduguard\s+enable|portfast\s+(edge\s+)?bpduguard\s+default)"):
        a.add("security.no_bpdu_guard", "security", "medium", "gap",
              ("พอร์ต Edge ไม่มี BPDU Guard", "Edge ports have no BPDU guard"),
              ("สวิตช์ที่ต่อเข้ามาอาจเปลี่ยนผัง Spanning Tree", "A switch plugged in there can change the spanning tree"),
              ["spanning-tree portfast bpduguard default"], ["stp bpdu-protection"], ports=edge)
    vlan1 = [i for i in access if i.access_vlan in (None, 1)]
    if vlan1:
        a.add("interface.vlan1", "interface", "low", "risk",
              ("พอร์ตผู้ใช้อยู่ใน VLAN 1", "End-user ports are in VLAN 1"),
              ("ควรแยกผู้ใช้ออกจาก VLAN เริ่มต้น", "Keep users out of the default VLAN"), ports=vlan1,
              suggest=a.per_port(vlan1, ["! switchport access vlan <VLAN_ID>"], ["# port default vlan <VLAN_ID>"]))


def _logging_and_time(a: _Audit) -> None:
    ir = a.ir
    if not ir.syslog_hosts:
        a.add("logging.no_host", "logging", "medium", "gap",
              ("ไม่ส่ง Log ไปเซิร์ฟเวอร์กลาง", "No central syslog server"),
              ("Log ในเครื่องหายเมื่อเริ่มระบบใหม่ ทำให้ตรวจสอบย้อนหลังไม่ได้",
               "Local logs are lost on reload, so incidents cannot be traced"),
              ["! logging host <SYSLOG_SERVER_IP>", "logging trap informational"],
              ["info-center enable", "# info-center loghost <SYSLOG_SERVER_IP>"])
    elif ir.syslog_source is None:
        a.add("logging.no_source", "logging", "low", "gap",
              ("ไม่ได้กำหนด Source ของ Syslog", "Syslog has no source interface"),
              ("ที่อยู่ต้นทางของ Log เปลี่ยนไปตามเส้นทาง", "The sender address changes with the route taken"),
              ["! logging source-interface <INTERFACE>"], ["# info-center loghost source <INTERFACE>"])
    if not ir.ntp_servers:
        a.add("ntp.none", "ntp", "medium", "gap",
              ("ไม่ได้ตั้งค่า NTP", "NTP is not configured"),
              ("เวลาของ Log จะเชื่อถือไม่ได้", "Log timestamps cannot be trusted"),
              ["! ntp server <NTP_SERVER_IP>"], ["# ntp-service unicast-server <NTP_SERVER_IP>"])
    elif len(ir.ntp_servers) == 1:
        a.add("ntp.single", "ntp", "low", "gap",
              ("มี NTP Server เพียงตัวเดียว", "Only one NTP server"),
              ("ควรมีตัวสำรองอย่างน้อยหนึ่งตัว", "Add at least one backup"),
              ["! ntp server <SECOND_NTP_SERVER_IP>"], ["# ntp-service unicast-server <SECOND_NTP_SERVER_IP>"])


def _resilience_and_qos(a: _Audit) -> None:
    ir = a.ir
    hops = {str(r.next_hop or r.exit_interface) for r in a.defaults}
    if a.is_router and len(hops) == 1:
        a.add("ha.single_default", "ha", "low", "gap",
              ("มีเส้นทางเริ่มต้นเพียงเส้นเดียว", "Single default route"),
              ("ถ้าลิงก์นี้ขาด จะออกนอกเครือข่ายไม่ได้ หากมีลิงก์สำรองให้เพิ่มเส้นทางสำรอง",
               "If this link fails nothing leaves the network. Add a floating route if a backup link exists"),
              ["! ip route 0.0.0.0 0.0.0.0 <BACKUP_NEXT_HOP> 250"],
              ["# ip route-static 0.0.0.0 0.0.0.0 <BACKUP_NEXT_HOP> preference 250"],
              lines=[n for r in a.defaults for n in r.source_lines])
    gateways = [i for i in ir.interfaces if i.if_type == "vlanif" and i.ipv4 is not None and not i.shutdown]
    if a.is_router and gateways and not any(i.vrrp_groups for i in gateways) and not a.grep(r"(standby|vrrp|glbp)\s"):
        a.add("ha.no_fhrp", "ha", "low", "gap",
              ("Gateway ของ VLAN ไม่มีตัวสำรอง (VRRP)", "VLAN gateways have no redundancy (VRRP)"),
              ("จำเป็นเมื่อมีสวิตช์ชั้น 3 สองเครื่องเท่านั้น", "Only relevant with a second layer-3 switch"), ports=gateways,
              suggest=a.per_port(gateways, ["! vrrp <GROUP> ip <VIRTUAL_IP>"], ["# vrrp vrid <GROUP> virtual-ip <VIRTUAL_IP>"]))
    if not a.grep(r"(service-policy|policy-map|mls\s+qos|auto\s+qos|qos\s|traffic-policy|traffic\s+policy|trust\s+dscp)"):
        voice = [i for i in a.phys if i.voice_vlan]
        detail = (("มีพอร์ต Voice VLAN แต่ไม่จัดลำดับความสำคัญของเสียง ดูแม่แบบระดับ 2 ด้านล่าง",
                   "Voice VLAN ports exist but voice is not prioritised; see the Level 2 template below") if voice else
                  ("ดูแม่แบบระดับ 2 ด้านล่าง หากลิงก์มีโอกาสแออัด", "See the Level 2 template below if links can congest"))
        a.add("qos.none", "qos", "medium" if voice else "low", "gap",
              ("ไม่มีการตั้งค่า QoS", "No QoS configured"), detail, ports=voice)


def _interfaces(a: _Audit) -> None:
    unnamed = [i for i in a.used if not i.description and i.port_mode != "access" and i.channel_group is None]
    if unnamed:
        a.add("interface.no_description", "interface", "low", "gap",
              ("พอร์ตเชื่อมต่อไม่มีคำอธิบาย", "Links without a description"),
              ("ระบุอุปกรณ์และพอร์ตปลายทาง ช่วยให้ระบบวาดผังได้ครบขึ้นด้วย",
               "Name the remote device and port; it also completes the topology map"), ports=unnamed,
              suggest=a.per_port(unnamed, ["! description TO-<PEER_DEVICE>-<PEER_PORT>"], ["# description TO-<PEER_DEVICE>-<PEER_PORT>"]))
    idle = [i for i in a.phys if port_state(i) is PortState.UNUSED and not i.shutdown]
    if idle:
        a.add("interface.unused_open", "interface", "low", "risk",
              ("พอร์ตที่ไม่ได้ใช้ยังเปิดอยู่", "Unused ports are not shut down"),
              ("ไม่มีคำสั่ง shutdown ในไฟล์ ตรวจสอบก่อนว่าไม่มีสายต่ออยู่",
               "No `shutdown` in the file; check that nothing is plugged in first"), ports=idle,
              suggest=a.per_port(idle, ["shutdown"], ["shutdown", "quit"]))
    trunks = [i for i in a.ir.interfaces
              if i.port_mode == "trunk" and i.trunk_allowed_vlans is None and not i.shutdown and i.channel_group is None]
    if a.vendor is H:  # a VRP trunk only carries VLAN 1 unless told otherwise
        trunks = [i for i in trunks if any(re.search(r"allow-pass\s+vlan\s+all", n.text, re.I) for n in i.notes)]
    if trunks:
        a.add("interface.trunk_all_vlans", "interface", "medium", "risk",
              ("Trunk อนุญาตทุก VLAN", "Trunk carries every VLAN"),
              ("ระบุเฉพาะ VLAN ที่ใช้จริง", "List only the VLANs that are needed"), ports=trunks,
              suggest=a.per_port(trunks, ["! switchport trunk allowed vlan <VLAN_LIST>"],
                                 ["# undo port trunk allow-pass vlan all", "# port trunk allow-pass vlan <VLAN_LIST>"]))


_CHECKS: tuple[Callable[[_Audit], None], ...] = (
    _routing, _management, _edge_filters, _access_ports, _logging_and_time, _resilience_and_qos, _interfaces)


def audit(dev: dict, ir: DeviceConfigIR, raw: str, stub_links: list[dict], stubs: list[dict]) -> dict:
    """{"findings": [most severe first], "counts": {severity: n}} for one analysed device."""
    a = _Audit(dev, ir, raw, stub_links, stubs)
    for check in _CHECKS:
        check(a)
    a.findings.sort(key=lambda f: SEVERITIES.index(f["severity"]))  # stable: keeps the check order
    return {"findings": a.findings,
            "counts": {s: sum(1 for f in a.findings if f["severity"] == s) for s in SEVERITIES}}
