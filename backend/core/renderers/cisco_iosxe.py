"""Cisco IOS-XE renderer: IR -> Cisco text lines with provenance labels."""

from __future__ import annotations

import re

from typing import Optional

from backend.core.ir import AclRefIR, DeviceConfigIR, InterfaceIR, InterfaceRef, Provenance, RenderedLine, SyntaxCategory, Vendor
from backend.core.renderers.common import (
    WARN_CISCO_AAA_LIST_MISSING,
    WARN_CISCO_DTP_DEFAULT,
    WARN_CISCO_NO_SSH_SERVER_ENABLE,
    WARN_CISCO_SNMP_ENGINE_ID,
    WARN_CISCO_ACCESS_MODE_ADDED,
    WARN_CISCO_PORT_NUMBERING,
    WARN_CISCO_TRUNK_ENCAP,
    WARN_PORT_CHANNEL_MEMBER_L2,
    WARN_STP_ROOT_PVST_VLANS,
    WARN_WRITE_MEMORY,
    WARN_STP_EDGE_DEFAULT,
    WARN_STP_RSTP,
    WARN_CISCO_VRRP,
    WARN_CISCO_EMPTY_POLICY_MAP,
    WARN_CISCO_PORTFAST_SYNTAX,
    WARN_CISCO_VLAN_IP_VERIFY,
    WARN_CISCO_PORT_CHANNEL_NO_SHUT,
    WARN_CISCO_SNOOPING_TRUST_GLOBAL,
    WARN_CISCO_SNOOPING_TRUST_RELOCATED,
    WARN_DAI_TRUST_DERIVED,
    WARN_TRACK_OBJECT_ASSIGNED,
    interface_header,
    WARN_ACL_NUMBER_ASSIGNED,
    WARN_CISCO_SSH,
    WARN_RIP_NO_VERSION,
    WARN_STATIC_DEFAULT_PREFERENCE,
    LineWriter,
    acl_default_action_warning,
    cisco_redistribute,
    hdlc_warning,
    interface_warnings,
    render_banner,
    rip_pid_warning,
    trunk_warning,
)
from backend.core.rules.interface_names import display_name
from backend.core.rules.tier1_vlan import format_cisco_vlan_list
from backend.core.rules.tier2_services import CISCO_LOG_LEVELS, format_cisco_timezone
from backend.core.rules.tier3_bgp_acl import BASIC, cisco_number, format_cisco_entry

D, T, S = SyntaxCategory.DIRECT, SyntaxCategory.TRANSFORM, SyntaxCategory.STRUCTURAL
C = Vendor.CISCO_IOS_XE
SYSTEM = Provenance.SYSTEM


def _first(lines: list[int]):
    return lines[0] if lines else None


def _acl_ref_text(ref: AclRefIR) -> str:
    # Parsers reject Huawei numbers without a Cisco equivalent, so cisco_number() is never None here.
    return ref.name if ref.name else str(cisco_number(ref.kind, ref.ordinal))


def _render_acls(w: LineWriter, ir: DeviceConfigIR) -> None:
    for acl in ir.acls:
        src = _first(acl.source_lines)
        flavour = "standard" if acl.kind == BASIC else "extended"
        if acl.name:
            w.cmd(f"ip access-list {flavour} {acl.name}", T, src)
        else:
            number = cisco_number(acl.kind, acl.ordinal)
            w.cmd(f"ip access-list {flavour} {number}", T, src, WARN_ACL_NUMBER_ASSIGNED, SYSTEM)
        for entry in acl.entries:
            w.cmd(f" {format_cisco_entry(entry)}", T, entry.source_line)
        w.notes(acl.notes)
        if "exit" in acl.field_lines:
            w.exit_view(acl.field_lines["exit"])
        w.separator()


def _trunk_is_lacp(ir: DeviceConfigIR, group: int) -> bool:
    return any(i.if_type == "eth-trunk" and i.number == str(group) and i.lacp_static for i in ir.interfaces)


def _track_objects(ir: DeviceConfigIR) -> dict[tuple[str, str], tuple[int, bool]]:
    """Tracked interface -> (track object number, assigned by the system?).

    Cisco HSRP/VRRP tracks a global `track <obj> interface <if> line-protocol` object. A number
    from the Cisco source is reused; otherwise (Huawei source) the system assigns the lowest free one.
    """
    out: dict[tuple[str, str], tuple[int, bool]] = {}
    tracks = [t for i in ir.interfaces for g in i.vrrp_groups for t in g.tracks]
    for t in tracks:
        if t.track_object is not None:
            out.setdefault((t.interface.if_type, t.interface.number), (t.track_object, False))
    used = {n for n, _ in out.values()}
    next_free = 1
    for t in tracks:
        key = (t.interface.if_type, t.interface.number)
        if key in out:
            continue
        while next_free in used:
            next_free += 1
        out[key] = (next_free, True)
        used.add(next_free)
    return out


def _render_track_objects(w: LineWriter, ir: DeviceConfigIR) -> dict[tuple[str, str], tuple[int, bool]]:
    objects = _track_objects(ir)
    sources = {(t.interface.if_type, t.interface.number): t.source_line
               for i in ir.interfaces for g in i.vrrp_groups for t in g.tracks}
    for (if_type, number), (obj, assigned) in sorted(objects.items(), key=lambda kv: kv[1][0]):
        name = display_name(InterfaceRef(if_type=if_type, number=number), C)
        if assigned:
            w.cmd(f"track {obj} interface {name} line-protocol", S, sources[(if_type, number)],
                  WARN_TRACK_OBJECT_ASSIGNED, SYSTEM)
        else:
            w.cmd(f"track {obj} interface {name} line-protocol", S, sources[(if_type, number)])
    if objects:
        w.separator()
    return objects


def _render_fhrp(w: LineWriter, iface: InterfaceIR, objects: dict[tuple[str, str], tuple[int, bool]]) -> None:
    for g in iface.vrrp_groups:
        word = "standby" if g.protocol == "hsrp" else "vrrp"
        lines: list[tuple[str, object]] = []
        if g.virtual_ip is not None:
            lines.append((f" {word} {g.vrid} ip {g.virtual_ip}", g.field_lines.get("virtual_ip")))
        if g.priority is not None:
            lines.append((f" {word} {g.vrid} priority {g.priority}", g.field_lines.get("priority")))
        for t in g.tracks:
            obj = objects[(t.interface.if_type, t.interface.number)][0]
            lines.append((f" {word} {g.vrid} track {obj} decrement {t.decrement}", t.source_line))
        if word == "vrrp" and g.preempt is not None:
            # Never `vrrp <g> timers preempt ...` (`timers` before `preempt` is invalid syntax).
            if g.preempt is False:
                text = f" no vrrp {g.vrid} preempt"
            elif g.preempt_delay is not None:
                text = f" vrrp {g.vrid} preempt delay minimum {g.preempt_delay}"
            else:
                text = f" vrrp {g.vrid} preempt"
            lines.append((text, g.field_lines.get("preempt")))
        for i, (text, src) in enumerate(lines):
            w.cmd(text, T, src, WARN_CISCO_VRRP if word == "vrrp" and i == 0 else None)


_PORT_SECURITY_ATTRS = ("port_security", "port_security_max", "port_security_action", "port_security_sticky")
_UNRESOLVED_MODE = re.compile(r"^port\s+(link-type|hybrid|trunk)\b", re.IGNORECASE)


def _access_mode_source(iface: InterfaceIR) -> Optional[int]:
    """Source line of the voice VLAN / port-security setting that requires `switchport mode access`
    on Cisco (`% ... is a dynamic port` otherwise); None when no access mode is needed or the
    port's mode is left for review (routed, member, virtual, unconverted link-type / hybrid lines)."""
    if iface.port_mode or iface.routed or iface.is_virtual or iface.channel_group is not None:
        return None
    if any(n.provenance is Provenance.UNCONVERTED and _UNRESOLVED_MODE.match(n.text) for n in iface.notes):
        return None
    fl = iface.field_lines
    for attr in ("voice_vlan", *_PORT_SECURITY_ATTRS):
        if getattr(iface, attr) not in (None, False) and attr in fl:
            return fl[attr]
    return None


def _render_interface(w: LineWriter, ir: DeviceConfigIR, iface: InterfaceIR, objects=None) -> None:
    name = display_name(iface.ref, C)
    fl = iface.field_lines
    w.cmd(interface_header(iface, C), D, iface.source_lines[0], interface_warnings(iface, name))
    if iface.routed:
        w.cmd(" no switchport", D, fl.get("routed"))
    if iface.description:
        w.cmd(f" description {iface.description}", D, fl.get("description"))
    if iface.channel_group is not None:
        mode = "active" if _trunk_is_lacp(ir, iface.channel_group) else "on"
        w.cmd(f" channel-group {iface.channel_group} mode {mode}", S, fl.get("channel_group"))
    if iface.link_protocol:
        warn = hdlc_warning(name) if iface.link_protocol == "hdlc" else None
        w.cmd(f" encapsulation {iface.link_protocol}", D, fl.get("link_protocol"), warn)
    if iface.port_mode:
        w.cmd(f" switchport mode {iface.port_mode}", D, fl.get("port_mode"), trunk_warning(iface, name))
    elif (src := _access_mode_source(iface)) is not None:
        w.cmd(" switchport mode access", S, src, WARN_CISCO_ACCESS_MODE_ADDED)
    if iface.access_vlan is not None:
        w.cmd(f" switchport access vlan {iface.access_vlan}", D, fl.get("access_vlan"))
    if iface.voice_vlan is not None:
        w.cmd(f" switchport voice vlan {iface.voice_vlan}", D, fl.get("voice_vlan"))
    if iface.trunk_allowed_vlans:
        vlans = format_cisco_vlan_list(iface.trunk_allowed_vlans)
        w.cmd(f" switchport trunk allowed vlan {vlans}", T, fl.get("trunk_allowed_vlans"))
    if iface.ipv4:
        w.cmd(f" ip address {iface.ipv4.ip} {iface.ipv4.netmask}", D, fl.get("ipv4"))
    _render_fhrp(w, iface, objects or {})
    for server in iface.dhcp_relay_servers:
        w.cmd(f" ip helper-address {server}", D, fl.get(f"dhcp_relay {server}"))
    for attr, direction in (("acl_in", "in"), ("acl_out", "out")):
        ref = getattr(iface, attr)
        if ref is not None:
            warn = acl_default_action_warning(ir.acl(ref.key), C)
            w.cmd(f" ip access-group {_acl_ref_text(ref)} {direction}", T, fl.get(attr), warn)
    if iface.ospf_network_p2p:
        w.cmd(" ip ospf network point-to-point", D, fl.get("ospf_network_p2p"))
    if iface.ospf_cost is not None:
        w.cmd(f" ip ospf cost {iface.ospf_cost}", D, fl.get("ospf_cost"))
    if iface.ospf_priority is not None:
        w.cmd(f" ip ospf priority {iface.ospf_priority}", D, fl.get("ospf_priority"))
    if iface.stp_edge:
        w.cmd(" spanning-tree portfast", D, fl.get("stp_edge"))
    elif iface.stp_edge is False:  # never `spanning-tree portfast disable` (invalid on IOS-XE)
        w.cmd(" no spanning-tree portfast", D, fl.get("stp_edge"))
    if iface.port_security:
        w.cmd(" switchport port-security", D, fl.get("port_security"))
    if iface.port_security_max is not None:
        w.cmd(f" switchport port-security maximum {iface.port_security_max}", D, fl.get("port_security_max"))
    if iface.port_security_action:
        w.cmd(f" switchport port-security violation {iface.port_security_action}", T, fl.get("port_security_action"))
    if iface.port_security_sticky:
        w.cmd(" switchport port-security mac-address sticky", D, fl.get("port_security_sticky"))
    if iface.dhcp_snooping_trusted:
        w.cmd(" ip dhcp snooping trust", D, fl.get("dhcp_snooping_trusted"))
    elif iface.dhcp_snooping_trusted is False:
        w.cmd(" no ip dhcp snooping trust", D, fl.get("dhcp_snooping_trusted"))
    if iface.dai_trusted:
        w.cmd(" ip arp inspection trust", D, fl.get("dai_trusted"))
    elif ir.dai_vlans and iface.dhcp_snooping_trusted and ir.source_vendor is Vendor.HUAWEI_VRP:
        # Huawei DAI trusts every `dhcp snooping trusted` port; Cisco DAI needs its own trust line,
        # otherwise ARP from the uplink is dropped. A translation of the source trust line.
        w.cmd(" ip arp inspection trust", S, fl.get("dhcp_snooping_trusted"), WARN_DAI_TRUST_DERIVED)
    if iface.ip_source_guard:
        w.cmd(" ip verify source", D, fl.get("ip_source_guard"))
    for storm in iface.storm_control:
        level = f"{storm.max_percent}" if storm.min_percent == storm.max_percent else f"{storm.max_percent} {storm.min_percent}"
        w.cmd(f" storm-control {storm.traffic} level {level}", T, storm.source_line)
    if iface.shutdown is not None:
        w.cmd(" shutdown" if iface.shutdown else " no shutdown", D, fl.get("shutdown"))
    w.notes(iface.notes)
    if "exit" in fl:
        w.exit_view(fl["exit"])
    w.separator()


def _render_ospf(w: LineWriter, ir: DeviceConfigIR) -> None:
    ospf = ir.ospf
    src, fl = _first(ospf.source_lines), ospf.field_lines
    w.cmd(f"router ospf {ospf.process_id}", S, src)
    if ospf.router_id:
        w.cmd(f" router-id {ospf.router_id}", S, fl.get("router_id"))
    if ospf.silent_all:
        w.cmd(" passive-interface default", S, fl.get("silent_all"))
    for ref in ospf.non_silent_interfaces:
        w.cmd(f" no passive-interface {display_name(ref, C)}", S, fl.get(f"non_silent {ref.if_type}{ref.number}"))
    for ref in ospf.silent_interfaces:
        w.cmd(f" passive-interface {display_name(ref, C)}", S, src)
    for area in ospf.areas:
        for net in area.networks:
            w.cmd(f" network {net.address} {net.wildcard} area {area.area_id}", S, net.source_line)
    for area in ospf.areas:
        if area.stub:
            w.cmd(f" area {area.area_id} stub", S, area.field_lines.get("stub"))
    if ospf.default_originate:
        w.cmd(" default-information originate", S, fl.get("default_originate"))
    if ospf.log_adjacency_changes:
        w.cmd(" log-adjacency-changes", D, fl.get("log_adjacency_changes"))
    for r in ospf.redistribute:
        w.cmd(f" {cisco_redistribute(r, 'ospf')}", T, r.source_line)
    w.notes(ospf.notes)
    if "exit" in fl:
        w.exit_view(fl["exit"])
    w.separator()


def _render_rip(w: LineWriter, ir: DeviceConfigIR) -> None:
    rip = ir.rip
    src, fl = _first(rip.source_lines), rip.field_lines
    warnings = [x for x in (rip_pid_warning(rip.process_id), WARN_RIP_NO_VERSION if rip.version is None else None) if x]
    w.cmd("router rip", T, src, " | ".join(warnings) or None)
    if rip.version is not None:
        w.cmd(f" version {rip.version}", D, fl.get("version"))
    if rip.auto_summary is not None:
        w.cmd(" auto-summary" if rip.auto_summary else " no auto-summary", D, fl.get("auto_summary"))
    for ref in rip.silent_interfaces:
        w.cmd(f" passive-interface {display_name(ref, C)}", D, fl.get(f"silent {ref.if_type}{ref.number}"))
    for net in rip.networks:
        w.cmd(f" network {net}", D, fl.get(f"network {net}"))
    if rip.default_originate:
        w.cmd(" default-information originate", D, fl.get("default_originate"))
    for r in rip.redistribute:
        w.cmd(f" {cisco_redistribute(r, 'rip')}", T, r.source_line)
    w.notes(rip.notes)
    if "exit" in fl:
        w.exit_view(fl["exit"])
    w.separator()


def _render_bgp(w: LineWriter, ir: DeviceConfigIR) -> None:
    bgp = ir.bgp
    src = _first(bgp.source_lines)
    w.cmd(f"router bgp {bgp.asn}", S, src)
    if bgp.router_id:
        w.cmd(f" bgp router-id {bgp.router_id}", S, bgp.field_lines.get("router_id"))
    if bgp.log_neighbor_changes:
        w.cmd(" bgp log-neighbor-changes", T, bgp.field_lines.get("log_neighbor_changes"))
    # Cisco activates every neighbor for IPv4 unicast unless told otherwise. If the source
    # left some peers disabled, keep them disabled (never activate what the source did not).
    selective = any(not n.enabled for n in bgp.neighbors)
    if selective:
        w.cmd(" no bgp default ipv4-unicast", S, src)
    for n in bgp.neighbors:
        w.cmd(f" neighbor {n.address} remote-as {n.remote_as}", S, n.source_line)
        if n.description:
            w.cmd(f" neighbor {n.address} description {n.description}", S, n.field_lines.get("description"))
    for net in bgp.networks:
        w.cmd(f" network {net.prefix.network_address} mask {net.prefix.netmask}", S, net.source_line)
    for r in bgp.redistribute:
        w.cmd(f" {cisco_redistribute(r, 'bgp')}", T, r.source_line)
    if selective:
        w.cmd(" address-family ipv4", S, src)
        for n in bgp.neighbors:
            if n.enabled:
                w.cmd(f"  neighbor {n.address} activate", S, n.source_line)
        w.cmd(" exit-address-family", S, src)
    w.notes(bgp.notes)
    if "exit" in bgp.field_lines:
        w.exit_view(bgp.field_lines["exit"])
    w.separator()


def _render_vty(w: LineWriter, ir: DeviceConfigIR) -> None:
    # Console first (Cisco order), then VTY.
    for vty in sorted(ir.vty_lines, key=lambda v: v.kind != "console"):
        fl = vty.field_lines
        if vty.kind == "console":
            header = f"line con {vty.first}"
        else:
            header = f"line vty {vty.first} {vty.last}" if vty.last != vty.first else f"line vty {vty.first}"
        w.cmd(header, D, _first(vty.source_lines))
        if vty.login_local:
            w.cmd(" login local", D, fl.get("login_local"))
        if vty.transport:
            warn = WARN_CISCO_SSH if "ssh" in vty.transport else None
            w.cmd(f" transport input {' '.join(vty.transport)}", D, fl.get("transport"), warn)
        w.notes(vty.notes)
        if "exit" in fl:
            w.exit_view(fl["exit"])
        w.separator()


def render(ir: DeviceConfigIR) -> list[RenderedLine]:
    w = LineWriter(C)
    for c in ir.comments:
        w.comment(c)
    w.separator()

    if "config_mode" in ir.field_lines:  # `system-view` -> always the first command
        w.cmd("configure terminal", D, ir.field_lines["config_mode"])
    if ir.hostname:
        w.cmd(f"hostname {ir.hostname}", D, ir.field_lines.get("hostname"))
    if ir.domain_name:
        w.cmd(f"ip domain name {ir.domain_name}", D, ir.field_lines.get("domain_name"))
    if ir.snmp_location:
        w.cmd(f"snmp-server location {ir.snmp_location}", D, ir.field_lines.get("snmp_location"))
    for view in ir.snmp_views:
        kind = "included" if view.included else "excluded"
        w.cmd(f"snmp-server view {view.name} {view.oid} {kind}", T, view.source_line)
    if ir.clock_timezone:
        tz = ir.clock_timezone
        w.cmd(f"clock timezone {tz.name} {format_cisco_timezone(tz.offset_minutes)}", T, tz.source_line)
    if ir.stp_bpdu_protection:
        w.cmd("spanning-tree portfast bpduguard default", D, ir.field_lines.get("stp_bpdu_protection"))
    if ir.stp_mode == "rstp":
        w.cmd("spanning-tree mode rapid-pvst", T, ir.field_lines.get("stp_mode"), WARN_STP_RSTP)
    if ir.stp_edge_default:
        w.cmd("spanning-tree portfast default", D, ir.field_lines.get("stp_edge_default"), WARN_STP_EDGE_DEFAULT)
    if ir.stp_root and ir.stp_root_vlans:
        vlans = format_cisco_vlan_list(ir.stp_root_vlans)
        warn = WARN_STP_ROOT_PVST_VLANS if ir.source_vendor is Vendor.HUAWEI_VRP else None
        w.cmd(f"spanning-tree vlan {vlans} root {ir.stp_root}", T, ir.field_lines.get("stp_root"), warn)
    for banner in ir.banners:
        render_banner(w, banner)
    w.separator()

    for vlan in ir.vlans:
        w.cmd(f"vlan {vlan.vlan_id}", D, _first(vlan.source_lines))
        if vlan.name:
            warn = (
                f"VLAN {vlan.vlan_id}: ชื่อมีช่องว่าง ซึ่ง Cisco อาจไม่รับ กรุณาตรวจสอบ"
                if any(ch.isspace() for ch in vlan.name)
                else None
            )
            w.cmd(f" name {vlan.name}", D, vlan.field_lines.get("name"), warn)
        w.notes(vlan.notes)
        if "exit" in vlan.field_lines:
            w.exit_view(vlan.field_lines["exit"])
        w.separator()

    if ir.dhcp_snooping:
        snooping = ir.dhcp_snooping
        if snooping.enabled:
            w.cmd("ip dhcp snooping", D, snooping.field_lines.get("enabled"))
        if snooping.vlans:
            w.cmd(f"ip dhcp snooping vlan {format_cisco_vlan_list(snooping.vlans)}", S, snooping.field_lines.get("vlans"))
        w.separator()
    if ir.dai_vlans:  # Huawei per-VLAN `arp anti-attack check user-bind enable`, aggregated
        w.cmd(f"ip arp inspection vlan {format_cisco_vlan_list(ir.dai_vlans)}", S, ir.field_lines.get("dai_vlans"))
        w.separator()

    _render_acls(w, ir)

    for group in ir.snmp_groups:  # after the ACLs they reference
        parts = [f"snmp-server group {group.name} v3 {group.security}"]
        for word, view in (("read", group.read_view), ("write", group.write_view), ("notify", group.notify_view)):
            if view:
                parts.append(f"{word} {view}")
        if group.acl is not None:
            parts.append(f"access {_acl_ref_text(group.acl)}")
        w.cmd(" ".join(parts), T, group.source_line)
    if ir.snmp_groups:
        w.separator()

    objects = _render_track_objects(w, ir)  # global track objects before the HSRP/VRRP lines using them
    for iface in ir.interfaces:
        _render_interface(w, ir, iface, objects)

    if ir.ospf:
        _render_ospf(w, ir)
    if ir.rip:
        _render_rip(w, ir)
    if ir.bgp:
        _render_bgp(w, ir)

    for route in ir.static_routes:
        parts = ["ip route", str(route.destination.network_address), str(route.destination.netmask)]
        if route.exit_interface:
            parts.append(display_name(route.exit_interface, C))
        if route.next_hop:
            parts.append(str(route.next_hop))
        if route.preference is not None:
            parts.append(str(route.preference))
        warn = WARN_STATIC_DEFAULT_PREFERENCE if route.preference is None else None
        w.cmd(" ".join(parts), T, _first(route.source_lines), warn)
    if ir.default_gateway:
        w.cmd(f"ip default-gateway {ir.default_gateway}", D, ir.field_lines.get("default_gateway"))
    if ir.static_routes or ir.default_gateway:
        w.separator()

    for server in ir.ntp_servers:
        w.cmd(f"ntp server {server.address}", D, server.source_line)
    for host in ir.syslog_hosts:
        w.cmd(f"logging host {host.address}", D, host.source_line)
    if ir.syslog_source:
        w.cmd(f"logging source-interface {display_name(ir.syslog_source, C)}", D, ir.field_lines.get("syslog_source"))
    if ir.logging_trap_level is not None:
        w.cmd(f"logging trap {CISCO_LOG_LEVELS[ir.logging_trap_level]}", T, ir.field_lines.get("logging_trap_level"))
    if ir.ntp_servers or ir.syslog_hosts or ir.syslog_source or ir.logging_trap_level is not None:
        w.separator()

    if ir.ssh_server:
        ssh, fl = ir.ssh_server, ir.ssh_server.field_lines
        if ssh.version2_only:
            w.cmd("ip ssh version 2", T, fl.get("version2_only"))
        if ssh.timeout is not None:
            w.cmd(f"ip ssh time-out {ssh.timeout}", D, fl.get("timeout"))
        if ssh.auth_retries is not None:
            w.cmd(f"ip ssh authentication-retries {ssh.auth_retries}", D, fl.get("auth_retries"))
        if ssh.source_interface is not None:
            w.cmd(f"ip ssh source-interface {display_name(ssh.source_interface, C)}", D, fl.get("source_interface"))
        w.separator()
    _render_vty(w, ir)

    w.top_level_notes(ir.notes)
    w.cmd("end", D)
    if "save" in ir.field_lines:  # after end: write memory is a privileged EXEC command
        w.cmd("write memory", T, ir.field_lines["save"], WARN_WRITE_MEMORY)
    return w.lines


# ----------------------------------------------------------------------------- final assembly checks
# Run on the assembled Cisco output in every mode (rule, hybrid, ai_only, user-selected), so they
# also catch AI answers. They never add commands (no auto-fill): they comment out or warn.

_IP_SSH_SERVER_ENABLE = re.compile(r"^ip\s+ssh\s+server\s+enable\b", re.IGNORECASE)
_AAA_NEW_MODEL = re.compile(r"^aaa\s+new-model$", re.IGNORECASE)
_AAA_LOGIN_LIST = re.compile(r"^aaa\s+authentication\s+login\s+(\S+)", re.IGNORECASE)
_LINE_HEADER = re.compile(r"^line\s+(?:con|console|vty)\b", re.IGNORECASE)
_LOGIN_AUTH = re.compile(r"^login\s+authentication\s+(\S+)$", re.IGNORECASE)
_TRUNK_MODE = re.compile(r"^switchport\s+mode\s+trunk$", re.IGNORECASE)
_IF_HEADER = re.compile(r"^interface\s+(?:range\s+)?([A-Za-z-]+)\s*(\d+(?:/\d+)*)", re.IGNORECASE)
_VIRTUAL_IF = re.compile(r"^(?:vlan|loopback|port-channel|tunnel|null|bdi|nve)$", re.IGNORECASE)


def _commented(line: RenderedLine, why: str) -> RenderedLine:
    """Turn a command into a review comment (never deployed), keeping its provenance."""
    flagged = RenderedLine(
        text=f"{C.comment_marker} [{line.provenance.value}] {line.text.strip()} -- {why}",
        provenance=line.provenance,
        source_line=line.source_line,
        is_comment=True,
    )
    flagged.warning = why
    return flagged


def guard_ip_ssh_server_enable(lines: list[RenderedLine]) -> list[RenderedLine]:
    """`ip ssh server enable` does not exist on Cisco IOS/IOS-XE (SSH starts once a domain name and
    an RSA key exist): any such command becomes a review comment with `WARN_CISCO_NO_SSH_SERVER_ENABLE`."""
    return [
        _commented(l, WARN_CISCO_NO_SSH_SERVER_ENABLE)
        if not l.is_comment and _IP_SSH_SERVER_ENABLE.match(l.text.strip()) else l
        for l in lines
    ]


def guard_orphan_login_authentication(lines: list[RenderedLine]) -> list[RenderedLine]:
    """`login authentication <list>` inside `line con` / `line vty` is kept only when the output also
    has `aaa new-model` and `aaa authentication login <list> ...`; otherwise it is a review comment
    with `WARN_CISCO_AAA_LIST_MISSING` (an undefined list locks admins out)."""
    commands = [l.text.strip() for l in lines if not l.is_comment]
    new_model = any(_AAA_NEW_MODEL.match(t) for t in commands)
    lists = {m[1].lower() for t in commands if (m := _AAA_LOGIN_LIST.match(t))}
    out: list[RenderedLine] = []
    in_line = False
    for line in lines:
        text = line.text.strip()
        if not line.is_comment and text and not line.text[:1].isspace():
            in_line = bool(_LINE_HEADER.match(text))
        m = _LOGIN_AUTH.match(text) if not line.is_comment else None
        if in_line and m and not (new_model and m[1].lower() in lists):
            out.append(_commented(line, WARN_CISCO_AAA_LIST_MISSING))
            continue
        out.append(line)
    return out


def _physical_interface(text: str) -> Optional[str]:
    """Interface number of a physical-port `interface` header, else None."""
    m = _IF_HEADER.match(text)
    if not m or _VIRTUAL_IF.match(m[1]):
        return None
    return m[2]


def advise_cisco_deploy(lines: list[RenderedLine]) -> list[str]:
    """Deployment warnings for Huawei -> Cisco output (never adds commands):
    trunk encapsulation on older Catalyst models, DTP `dynamic auto` on shutdown ports without a
    `switchport mode`, and 3-tuple (`0/0/x`) interface numbering to verify against the target model."""
    warnings: list[str] = []

    def add(w: str) -> None:
        if w not in warnings:
            warnings.append(w)

    number: Optional[str] = None  # physical interface currently open
    shut = mode = routed = False

    def close() -> None:
        if number is not None and shut and not mode and not routed:
            add(WARN_CISCO_DTP_DEFAULT)

    for line in lines:
        if line.is_comment:
            continue
        text = line.text.strip()
        if not line.text[:1].isspace():
            close()
            number = _physical_interface(text)
            shut = mode = routed = False
            if number is not None and len(number.split("/")) >= 3:
                add(WARN_CISCO_PORT_NUMBERING)
            continue
        low = text.lower()
        if _TRUNK_MODE.match(text):
            add(WARN_CISCO_TRUNK_ENCAP)
        if number is None:
            continue
        if low == "shutdown":
            shut = True
        elif low.startswith("switchport mode"):
            mode = True
        elif low == "no switchport" or low.startswith("ip address") or low.startswith("channel-group"):
            routed = True
    close()
    return warnings


# Port-channel L2 trunk settings that every LACP member must repeat (Cisco suspends a member whose
# switchport settings differ from its Port-channel).
_PORT_CHANNEL_HEADER = re.compile(r"^interface\s+port-channel\s*(\d+)$", re.IGNORECASE)
_CHANNEL_GROUP = re.compile(r"^channel-group\s+(\d+)\s+mode\b", re.IGNORECASE)
_MEMBER_TRUNK_L2 = (
    ("mode", re.compile(r"^switchport\s+mode\s+trunk$", re.IGNORECASE), re.compile(r"^switchport\s+mode\b", re.IGNORECASE)),
    ("native", re.compile(r"^switchport\s+trunk\s+native\s+vlan\s+\d+$", re.IGNORECASE),
     re.compile(r"^switchport\s+trunk\s+native\b", re.IGNORECASE)),
    ("allowed", re.compile(r"^switchport\s+trunk\s+allowed\s+vlan\s+\S.*$", re.IGNORECASE),
     re.compile(r"^switchport\s+trunk\s+allowed\b", re.IGNORECASE)),
)


def _top_level_blocks(lines: list[RenderedLine]) -> list[tuple[int, int]]:
    """(start, end) index ranges of top-level command blocks (comments stay in the open block)."""
    starts = [i for i, l in enumerate(lines) if not l.is_comment and l.text.strip() and not l.text[:1].isspace()]
    return [(s, starts[n + 1] if n + 1 < len(starts) else len(lines)) for n, s in enumerate(starts)]


def propagate_port_channel_l2(lines: list[RenderedLine]) -> list[RenderedLine]:
    """Copy `switchport mode trunk` (+ `switchport trunk native vlan` / `switchport trunk allowed vlan`)
    from `interface Port-channel<id>` into every member block (`interface` or `interface range`)
    with `channel-group <id> mode ...`, right before the channel-group line. The copy keeps the
    Port-channel line's provenance (an AI line stays "มาจาก AI ต้องตรวจสอบก่อนใช้"); a setting
    the member already states is left alone. Runs in every mode, so it also fixes AI output."""
    blocks = _top_level_blocks(lines)
    trunks: dict[str, dict[str, RenderedLine]] = {}
    for start, end in blocks:
        m = _PORT_CHANNEL_HEADER.match(lines[start].text.strip())
        if not m:
            continue
        found: dict[str, RenderedLine] = {}
        for line in lines[start + 1:end]:
            for key, pattern, _ in _MEMBER_TRUNK_L2:
                if not line.is_comment and pattern.match(line.text.strip()):
                    found.setdefault(key, line)
        if "mode" in found:
            trunks[str(int(m[1]))] = found
    if not trunks:
        return lines

    inserts: dict[int, list[RenderedLine]] = {}
    for start, end in blocks:
        header = lines[start].text.strip()
        if not header.lower().startswith("interface") or _PORT_CHANNEL_HEADER.match(header):
            continue
        body = [(i, l) for i, l in enumerate(lines[start + 1:end], start + 1) if not l.is_comment]
        group = next(((i, m) for i, l in body if (m := _CHANNEL_GROUP.match(l.text.strip()))), None)
        if group is None or str(int(group[1][1])) not in trunks:
            continue
        index, _ = group
        source = trunks[str(int(group[1][1]))]
        indent = lines[index].text[: len(lines[index].text) - len(lines[index].text.lstrip())] or " "
        copies: list[RenderedLine] = []
        for key, _, present in _MEMBER_TRUNK_L2:
            if key not in source or any(present.match(l.text.strip()) for _, l in body):
                continue
            pc_line = source[key]
            copies.append(RenderedLine(
                text=f"{indent}{pc_line.text.strip()}",
                provenance=pc_line.provenance,
                category=SyntaxCategory.STRUCTURAL,
                source_line=pc_line.source_line,
                warning=None if copies else WARN_PORT_CHANNEL_MEMBER_L2,
            ))
        if copies:
            inserts[index] = copies
    if not inserts:
        return lines
    out: list[RenderedLine] = []
    for i, line in enumerate(lines):
        out.extend(inserts.get(i, ()))
        out.append(line)
    return out


# Huawei syntax that leaks into Cisco output (mostly AI answers): rewritten to the Cisco form, keeping
# the line's provenance (an AI line stays "มาจาก AI ต้องตรวจสอบก่อนใช้").
_SYSNAME = re.compile(r"^sysname\s+(\S+)$", re.IGNORECASE)
_RANGE_TO = re.compile(
    r"^interface\s+range\s+([A-Za-z][A-Za-z-]*)\s*((?:\d+/)+)(\d+)\s+to\s+"
    r"(?:([A-Za-z][A-Za-z-]*)\s*)?((?:\d+/)+)(\d+)$",
    re.IGNORECASE,
)


_VLANIF_HEADER = re.compile(r"^interface\s+vlanif\s*(\d+)$", re.IGNORECASE)
_CLASS_MAP_OR = re.compile(r"^class-map\s+(?:(type\s+\S+)\s+)?match-or\s+(\S+)$", re.IGNORECASE)
_IP_SNMP_MIB_VIEW = re.compile(r"^ip\s+snmp\s+mib-view\s+(\S.*)$", re.IGNORECASE)
_HUAWEI_VIEW_ARGS = re.compile(r"^(included|excluded)\s+(\S+)\s+(\S+)$", re.IGNORECASE)
_OSPF_NETWORK = re.compile(r"^ospf\s+network(?:-type)?\s+(\S+)$", re.IGNORECASE)
# Huawei OSPF network-type keywords -> Cisco `ip ospf network` keywords.
_OSPF_NETWORK_TYPES = {"p2p": "point-to-point", "p2mp": "point-to-multipoint", "nbma": "non-broadcast"}


def _normalized_leak(text: str) -> Optional[str]:
    if m := _SYSNAME.match(text):
        return f"hostname {m[1]}"
    if m := _VLANIF_HEADER.match(text):
        return f"interface Vlan{m[1]}"
    if m := _CLASS_MAP_OR.match(text):
        return f"class-map {m[1] + ' ' if m[1] else ''}match-any {m[2]}"
    if m := _IP_SNMP_MIB_VIEW.match(text):
        args = m[1].strip()
        # Huawei order `included|excluded <view> <oid>` -> Cisco `<view> <oid> included|excluded`.
        if v := _HUAWEI_VIEW_ARGS.match(args):
            args = f"{v[2]} {v[3]} {v[1].lower()}"
        return f"snmp-server view {args}"
    m = _RANGE_TO.match(text)
    if m and m[2] == m[5] and (m[4] is None or m[4].lower() == m[1].lower()):
        return f"interface range {m[1]}{m[2]}{m[3]} - {m[6]}"
    return None


# `snmp-server engineID local` needs a hex engine ID; bare (or with a non-hex word) it fails with
# `% Incomplete command` (AI output for Huawei `snmp-agent sys-info version v3`).
_BARE_ENGINE_ID = re.compile(r"^snmp-server\s+engine[iI][dD]\s+local(?!\s+[0-9A-Fa-f]{10,64}\s*$).*$", re.IGNORECASE)
_PORTFAST_ON_OFF = re.compile(r"^spanning-tree\s+portfast\s+(enable|disable)$", re.IGNORECASE)


def normalize_huawei_leaks(lines: list[RenderedLine]) -> list[RenderedLine]:
    """Top-level `sysname <name>` -> `hostname <name>`, and `interface range <type><prefix><a> to
    [<type>]<prefix><b>` -> `interface range <type><prefix><a> - <b>` (Cisco rejects Huawei's `to`).
    Port numbers are kept verbatim; a range across different prefixes or types is left alone.
    Interface `spanning-tree portfast enable|disable` (Huawei `stp edged-port enable|disable` leaking
    through AI) -> `spanning-tree portfast` / `no spanning-tree portfast`.
    Also: `interface Vlanif<id>` -> `interface Vlan<id>`; `class-map match-or <name>` (Huawei
    `operator or`) -> `class-map match-any <name>`; `ip snmp mib-view <args>` -> `snmp-server view <args>`
    (Huawei argument order `included|excluded <view> <oid>` reordered); interface-level
    `ospf network <type>` -> `ip ospf network <type>` (`p2p` -> `point-to-point`). A top-level
    `snmp-server engineID local` without a hex engine ID becomes a review comment with
    `WARN_CISCO_SNMP_ENGINE_ID` (Cisco answers `% Incomplete command`). Finally, global-mode
    `ip dhcp snooping trust` / `ip arp inspection trust` are relocated (`guard_global_snooping_trust`) and
    `ip arp inspection trust` is derived next to `ip dhcp snooping trust` (`inject_arp_inspection_trust`)."""
    out: list[RenderedLine] = []
    in_interface = False
    for line in lines:
        text = line.text.strip()
        if line.is_comment or not text:
            out.append(line)
            continue
        if line.text[:1].isspace():
            indent = line.text[: len(line.text) - len(line.text.lstrip())]
            if m := _PORTFAST_ON_OFF.match(text):
                fixed = "spanning-tree portfast" if m[1].lower() == "enable" else "no spanning-tree portfast"
                out.append(line.model_copy(update={"text": f"{indent}{fixed}", "warning": WARN_CISCO_PORTFAST_SYNTAX}))
                continue
            if in_interface and (m := _OSPF_NETWORK.match(text)):
                kind = _OSPF_NETWORK_TYPES.get(m[1].lower(), m[1])
                out.append(line.model_copy(update={"text": f"{indent}ip ospf network {kind}"}))
                continue
            out.append(line)
            continue
        if _BARE_ENGINE_ID.match(text):
            out.append(_commented(line, WARN_CISCO_SNMP_ENGINE_ID))
            in_interface = False
            continue
        fixed = _normalized_leak(text)
        in_interface = bool(_ANY_IF_HEADER.match(fixed or text))
        out.append(line.model_copy(update={"text": fixed}) if fixed else line)
    # Interface-only DHCP snooping / DAI trust: relocate global strays, then derive the DAI trust line.
    return inject_arp_inspection_trust(guard_global_snooping_trust(out))


_NESTED_TRACK = re.compile(r"^track\s+\d+\s+interface\s+\S", re.IGNORECASE)


def hoist_nested_track(lines: list[RenderedLine]) -> list[RenderedLine]:
    """`track <id> interface <if> line-protocol` is a global command (it opens the track sub-mode). One
    nested inside an `interface` block (mostly AI output, e.g. under `interface Vlan10`) moves out,
    unindented and with its provenance, to just before that `interface` header. Nothing is dropped."""
    moves: dict[int, list[RenderedLine]] = {}
    moved: set[int] = set()
    for start, end in _top_level_blocks(lines):
        if not _ANY_IF_HEADER.match(lines[start].text.strip()):
            continue
        for i in range(start + 1, end):
            line = lines[i]
            if not line.is_comment and line.text[:1].isspace() and _NESTED_TRACK.match(line.text.strip()):
                moves.setdefault(start, []).append(line.model_copy(update={"text": line.text.strip()}))
                moved.add(i)
    if not moves:
        return lines
    out: list[RenderedLine] = []
    for i, line in enumerate(lines):
        out.extend(moves.get(i, ()))
        if i not in moved:
            out.append(line)
    return out


_VLAN_HEADER = re.compile(r"^vlan\s+\d", re.IGNORECASE)
_IP_VERIFY_SOURCE = re.compile(r"^ip\s+verify\s+source\b", re.IGNORECASE)


def guard_vlan_ip_verify_source(lines: list[RenderedLine]) -> list[RenderedLine]:
    """`ip verify source` exists only in Cisco interface mode; inside a `vlan <id>` block it fails with
    `% Invalid input detected`. Any such line (rule or AI output) becomes a review comment with
    `WARN_CISCO_VLAN_IP_VERIFY`."""
    out: list[RenderedLine] = []
    in_vlan = False
    for line in lines:
        text = line.text.strip()
        if not line.is_comment and text and not line.text[:1].isspace():
            in_vlan = bool(_VLAN_HEADER.match(text))
            # A top-level `ip verify source` right after a VLAN header is still VLAN-mode input.
            if not in_vlan and _IP_VERIFY_SOURCE.match(text) and out and _in_vlan_block(out):
                out.append(_commented(line, WARN_CISCO_VLAN_IP_VERIFY))
                in_vlan = True
                continue
        if in_vlan and not line.is_comment and _IP_VERIFY_SOURCE.match(text):
            out.append(_commented(line, WARN_CISCO_VLAN_IP_VERIFY))
            continue
        out.append(line)
    return out


def _in_vlan_block(previous: list[RenderedLine]) -> bool:
    """True when the last top-level command before this point opened a `vlan <id>` block (no `exit`)."""
    for line in reversed(previous):
        text = line.text.strip()
        if line.is_comment or not text:
            continue
        if line.text[:1].isspace():
            if text.lower() == "exit":
                return False
            continue
        return bool(_VLAN_HEADER.match(text))
    return False


_GLOBAL_STP = re.compile(r"^spanning-tree\s+(?:mode|mst)\b", re.IGNORECASE)
_ANY_IF_HEADER = re.compile(r"^interface\s", re.IGNORECASE)
_MST_CONFIGURATION = re.compile(r"^spanning-tree\s+mst\s+configuration$", re.IGNORECASE)


def order_global_stp(lines: list[RenderedLine]) -> list[RenderedLine]:
    """Global `spanning-tree mode ...` and `spanning-tree mst ...` blocks (incl. the
    `spanning-tree mst configuration` sub-mode; mostly AI output placed in source order) found after
    the first `interface` block move, in order, to just before that first `interface` block (the global
    Spanning-Tree section). Nothing is added or dropped."""
    blocks = _top_level_blocks(lines)
    first_if = next((s for s, _ in blocks if _ANY_IF_HEADER.match(lines[s].text.strip())), None)
    if first_if is None:
        return lines
    moving: list[tuple[int, int]] = []
    for n, (s, e) in enumerate(blocks):
        if s <= first_if or not _GLOBAL_STP.match(lines[s].text.strip()):
            continue
        # A column-0 `exit` closing `spanning-tree mst configuration` moves with it (never orphaned).
        if (_MST_CONFIGURATION.match(lines[s].text.strip()) and n + 1 < len(blocks)
                and lines[blocks[n + 1][0]].text.strip().lower() == "exit"):
            e = blocks[n + 1][1]
        moving.append((s, e))
    if not moving:
        return lines
    moved = {i for s, e in moving for i in range(s, e)}
    out: list[RenderedLine] = []
    for i, line in enumerate(lines):
        if i == first_if:
            for s, e in moving:
                out.extend(lines[s:e])
        if i not in moved:
            out.append(line)
    return out


_POLICY_MAP = re.compile(r"^policy-map\s+(\S+)$", re.IGNORECASE)
_SERVICE_POLICY = re.compile(r"^service-policy\s+(?:input|output)\s+(\S+)$", re.IGNORECASE)


# Policy-map body commands an AI answer may write without indentation (they stay in the policy-map).
_POLICY_BODY = re.compile(
    r"^(?:class|exit|police|set|bandwidth|priority|shape|drop|description|queue-limit|random-detect|"
    r"fair-queue|service-policy|conform-action|exceed-action|violate-action)\b",
    re.IGNORECASE,
)


def _policy_map_has_class(lines: list[RenderedLine], start: int) -> bool:
    """True when a `class <name>` line belongs to the `policy-map` opened at `start`. Scans every
    following line (indented or not), skipping comments, blank lines, `!` text and `exit` lines; the
    block ends at the first column-0 command that is not a policy-map body command."""
    for line in lines[start + 1:]:
        text = line.text.strip()
        if line.is_comment or not text or text.startswith(C.comment_marker):
            continue
        if re.match(r"^class\s+\S", text, re.IGNORECASE):
            return True
        if line.text[:1].isspace() or _POLICY_BODY.match(text):
            continue
        return False
    return False


def guard_empty_policy_map(lines: list[RenderedLine]) -> list[RenderedLine]:
    """An applied (`service-policy input|output <name>`) `policy-map <name>` without any `class` line
    does nothing on Cisco: typically the Huawei `traffic behavior` actions landed in a separate
    `policy-map <behavior>` instead of under `class <classifier>`. Its header gets
    `WARN_CISCO_EMPTY_POLICY_MAP` (never auto-merged)."""
    applied = {m[1].lower() for l in lines if not l.is_comment and (m := _SERVICE_POLICY.match(l.text.strip()))}
    if not applied:
        return lines
    flagged: set[int] = set()
    for start, line in enumerate(lines):
        if line.is_comment or line.text[:1].isspace():
            continue
        m = _POLICY_MAP.match(line.text.strip())
        if m and m[1].lower() in applied and not _policy_map_has_class(lines, start):
            flagged.add(start)
    if not flagged:
        return lines
    return [l.model_copy(update={"warning": WARN_CISCO_EMPTY_POLICY_MAP}) if i in flagged else l
            for i, l in enumerate(lines)]


# Top-level commands that open a Cisco configuration sub-mode (a following column-0 `exit` closes it).
_SUBMODE_OPENER = re.compile(
    r"^(?:interface|line|vlan\s+\d+|router|policy-map|class-map|ip\s+access-list|mac\s+access-list|"
    r"spanning-tree\s+mst\s+configuration|track\s+\d+|ip\s+dhcp\s+pool|aaa\s+group\s+server|key\s+chain|"
    r"control-plane|ip\s+sla\s+\d+|vrf\s+definition|ip\s+vrf|route-map|crypto\s+(?:map|isakmp|ipsec|pki)|"
    r"archive|redundancy|object-group|parameter-map|zone|radius\s+server|tacacs\s+server|controller)\b",
    re.IGNORECASE,
)
# Nested sub-modes one level below their parent block (`policy-map` > `class`, `router bgp` > `address-family`).
_NESTED_OPENER = re.compile(r"^(?:class|address-family)\s", re.IGNORECASE)
_NESTED_EXIT = re.compile(r"^(?:exit|exit-address-family)$", re.IGNORECASE)
# Global-only commands: after one of them the device is back in `(config)#`.
_GLOBAL_ONLY = re.compile(
    r"^(?:hostname|configure\s+terminal|ip\s+route|ip\s+domain|ip\s+name-server|ntp|logging|snmp-server|"
    r"service|clock|ip\s+dhcp\s+snooping|ip\s+arp\s+inspection\s+vlan|ip\s+ssh|ip\s+routing|no\s+ip\s+domain|"
    r"aaa\s+new-model|aaa\s+authentication|spanning-tree\s+(?:mode|vlan|extend|portfast\s+(?:default|bpduguard))|"
    r"access-list|vtp|cdp\s+run|lldp\s+run|errdisable|end)\b",
    re.IGNORECASE,
)
_CISCO_BANNER_START = re.compile(r"^banner\s+\S+\s+(\S)", re.IGNORECASE)


def strip_stray_global_exit(lines: list[RenderedLine]) -> list[RenderedLine]:
    """A column-0 `exit` at global configuration level (no open `interface`, `line`, `vlan`, `router`,
    `policy-map`, `class-map`, `ip access-list`, `spanning-tree mst configuration`, `track`, ... sub-mode)
    drops `(config)#` to `#`, so the next command or `end` fails with `% Invalid input detected`. Such a
    stray navigation line (no configuration meaning) is removed; every `exit` that closes a sub-mode stays.
    Banner bodies are skipped."""
    out: list[RenderedLine] = []
    depth = 0  # 0 = global config, 1 = sub-mode, 2 = nested sub-mode
    delimiter: Optional[str] = None
    for line in lines:
        text = line.text.strip()
        if delimiter is not None:  # inside a multi-line banner body
            if delimiter in text:
                delimiter = None
            out.append(line)
            continue
        if line.is_comment or not text or text.startswith(C.comment_marker):
            out.append(line)
            continue
        if m := _CISCO_BANNER_START.match(text):
            if text.count(m[1]) < 2:
                delimiter = m[1]
            depth = 0
            out.append(line)
            continue
        indented = line.text[:1].isspace()
        if depth and _NESTED_OPENER.match(text):
            depth = 2
        elif _NESTED_EXIT.match(text):
            if depth == 0 and not indented and text.lower() == "exit":
                continue  # stray `exit` in global configuration mode
            depth = max(depth - 1, 0)
        elif not indented:
            if _SUBMODE_OPENER.match(text):
                depth = 1
            elif _GLOBAL_ONLY.match(text):
                depth = 0
        out.append(line)
    return out


# Interface-only trust commands (an AI answer sometimes writes them in global configuration mode).
_IF_TRUST = re.compile(r"^ip\s+(?:dhcp\s+snooping|arp\s+inspection)\s+trust$", re.IGNORECASE)
_SNOOPING_TRUST = re.compile(r"^ip\s+dhcp\s+snooping\s+trust$", re.IGNORECASE)
_ARP_TRUST = re.compile(r"^ip\s+arp\s+inspection\s+trust$", re.IGNORECASE)
_DAI_VLAN = re.compile(r"^ip\s+arp\s+inspection\s+vlan\s+\S", re.IGNORECASE)
_SHUTDOWN = re.compile(r"^(?:no\s+)?shutdown$", re.IGNORECASE)


def _interface_spans(lines: list[RenderedLine]) -> list[tuple[int, list[int]]]:
    """(header index, member command indices) of every `interface` block, following the device's mode
    the way a pasted script would: unindented interface commands (common in AI answers) stay in the
    interface until a column-0 `exit` / `end`, another sub-mode opener or a global-only command."""
    spans: list[tuple[int, list[int]]] = []
    current: Optional[list[int]] = None
    for i, line in enumerate(lines):
        text = line.text.strip()
        if line.is_comment or not text or text.startswith(C.comment_marker):
            continue
        if line.text[:1].isspace():
            if current is not None:
                current.append(i)
            continue
        if _ANY_IF_HEADER.match(text):
            current = []
            spans.append((i, current))
            continue
        if current is None:
            continue
        if (text.lower() in ("exit", "end") or _SUBMODE_OPENER.match(text)
                or (_GLOBAL_ONLY.match(text) and not _IF_TRUST.match(text))):
            current = None
            continue
        current.append(i)
    return spans


def _insert_after(lines: list[RenderedLine], inserts: dict[int, list[RenderedLine]],
                  drop: frozenset[int] | set[int] = frozenset()) -> list[RenderedLine]:
    out: list[RenderedLine] = []
    for i, line in enumerate(lines):
        if i not in drop:
            out.append(line)
        out.extend(inserts.get(i, ()))
    return out


def guard_global_snooping_trust(lines: list[RenderedLine]) -> list[RenderedLine]:
    """`ip dhcp snooping trust` / `ip arp inspection trust` exist only in interface mode. One written in
    global configuration mode (AI output) moves into the uplink interface (the first
    `interface Port-channel<N>`, else the first interface with `switchport mode trunk`), keeping its
    provenance, with `WARN_CISCO_SNOOPING_TRUST_RELOCATED`. When an interface already has that trust
    command, or no uplink exists, the global line becomes a review comment with
    `WARN_CISCO_SNOOPING_TRUST_GLOBAL`. Nothing is dropped."""
    spans = _interface_spans(lines)
    inside = {h for h, _ in spans} | {k for _, m in spans for k in m}
    strays = [i for i, l in enumerate(lines)
              if i not in inside and not l.is_comment and not l.text[:1].isspace() and _IF_TRUST.match(l.text.strip())]
    if not strays:
        return lines
    uplink = next((s for s in spans if _PORT_CHANNEL_HEADER.match(lines[s[0]].text.strip())), None)
    if uplink is None:
        uplink = next((s for s in spans if any(_TRUNK_MODE.match(lines[k].text.strip()) for k in s[1])), None)
    present = {lines[k].text.strip().lower() for _, m in spans for k in m if _IF_TRUST.match(lines[k].text.strip())}
    inserts: dict[int, list[RenderedLine]] = {}
    replace: dict[int, RenderedLine] = {}
    drop: set[int] = set()
    for i in strays:
        line = lines[i]
        key = " ".join(line.text.split()).lower()
        if key in present or uplink is None:
            replace[i] = _commented(line, WARN_CISCO_SNOOPING_TRUST_GLOBAL)
            continue
        present.add(key)
        header, members = uplink
        anchor = members[-1] if members else header
        inserts.setdefault(anchor, []).append(line.model_copy(update={
            "text": f" {' '.join(line.text.split())}", "warning": WARN_CISCO_SNOOPING_TRUST_RELOCATED,
            "category": SyntaxCategory.STRUCTURAL}))
        drop.add(i)
    lines = [replace.get(i, l) for i, l in enumerate(lines)]
    return _insert_after(lines, inserts, drop)


def inject_arp_inspection_trust(lines: list[RenderedLine]) -> list[RenderedLine]:
    """With Dynamic ARP Inspection on (`ip arp inspection vlan ...`), every interface with
    `ip dhcp snooping trust` also needs `ip arp inspection trust` (otherwise Cisco drops the uplink's
    ARP). A missing line is added right after the snooping trust line, keeping its provenance (AI stays
    AI), with `WARN_DAI_TRUST_DERIVED`."""
    if not any(not l.is_comment and not l.text[:1].isspace() and _DAI_VLAN.match(l.text.strip()) for l in lines):
        return lines
    inserts: dict[int, list[RenderedLine]] = {}
    for _, members in _interface_spans(lines):
        snoop = next((k for k in members if _SNOOPING_TRUST.match(lines[k].text.strip())), None)
        if snoop is None or any(_ARP_TRUST.match(lines[k].text.strip()) for k in members):
            continue
        src = lines[snoop]
        indent = src.text[: len(src.text) - len(src.text.lstrip())] or " "
        inserts[snoop] = [src.model_copy(update={"text": f"{indent}ip arp inspection trust",
                                                 "warning": WARN_DAI_TRUST_DERIVED,
                                                 "category": SyntaxCategory.STRUCTURAL})]
    return _insert_after(lines, inserts) if inserts else lines


def ensure_port_channel_no_shutdown(lines: list[RenderedLine]) -> list[RenderedLine]:
    """Every `interface Port-channel<N>` block without `shutdown` / `no shutdown` gets ` no shutdown` after
    its last command, so the bundle is not left administratively down. The added line is AI when the
    header is AI (never deployed unreviewed), otherwise SYSTEM, with `WARN_CISCO_PORT_CHANNEL_NO_SHUT`."""
    inserts: dict[int, list[RenderedLine]] = {}
    for header, members in _interface_spans(lines):
        head = lines[header]
        if not _PORT_CHANNEL_HEADER.match(head.text.strip()):
            continue
        if any(_SHUTDOWN.match(lines[k].text.strip()) for k in members):
            continue
        provenance = Provenance.AI if head.provenance is Provenance.AI else SYSTEM
        inserts[members[-1] if members else header] = [RenderedLine(
            text=" no shutdown", provenance=provenance, category=SyntaxCategory.STRUCTURAL,
            source_line=head.source_line, warning=WARN_CISCO_PORT_CHANNEL_NO_SHUT)]
    return _insert_after(lines, inserts) if inserts else lines
