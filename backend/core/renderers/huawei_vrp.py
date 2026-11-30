"""Huawei VRP renderer: IR -> Huawei text lines with provenance labels."""

from __future__ import annotations

import re
from typing import Optional

from backend.core.ir import AclRefIR, DeviceConfigIR, InterfaceIR, Provenance, RenderedLine, SyntaxCategory, Vendor
from backend.core.renderers.common import (
    ADVISORY_TRUNK_ALLOW_ALL,
    WARN_HUAWEI_VTY_CLAMPED,
    WARN_SAVE_FORCE,
    interface_header,
    WARN_ACL_NUMBER_ASSIGNED,
    WARN_BGP_PEER_ENABLE,
    WARN_DEFAULT_GATEWAY,
    WARN_HUAWEI_ACL_NAME,
    WARN_HUAWEI_VTY_RANGE,
    WARN_RIP_NO_VERSION,
    WARN_STATIC_DEFAULT_PREFERENCE,
    ADVISORY_STELNET,
    ADVISORY_DHCP_ENABLE,
    ADVISORY_DHCP_RELAY,
    ADVISORY_SNMP_AGENT,
    ADVISORY_SNMP_ACL_MISSING,
    WARN_SNMP_ACL_MISSING,
    WARN_SNMP_ACL_ADVANCED,
    WARN_SNMP_ACL_ADVANCED_REMAPPED,
    WARN_HUAWEI_VRRP_PREEMPT_DELAY,
    WARN_DHCP_RELAY,
    WARN_OSPF_LOG_DETAIL,
    WARN_SNMP_AGENT,
    WARN_INVALID_IPV4,
    WARN_DHCP_ENABLE,
    WARN_DHCP_SNOOPING_VLAN_UNDECLARED,
    WARN_STELNET,
    WARN_STP_EDGE_DEFAULT,
    WARN_STP_RSTP,
    WARN_ETH_TRUNK_MEMBER,
    WARN_HSRP_TO_VRRP,
    WARN_STP_ROOT_SINGLE_INSTANCE,
    WARN_VOICE_VLAN_HYBRID,
    WARN_VOICE_VLAN_HYBRID_PORT,
    WARN_VRRP_NO_VIRTUAL_IP,
    LineWriter,
    acl_default_action_warning,
    hdlc_warning,
    huawei_import_route,
    interface_warnings,
    render_banner,
    trunk_warning,
)
from backend.core.rules.interface_names import display_name
from backend.core.rules.tier1_vlan import format_huawei_vlan_list
from backend.core.rules.tier2_services import HUAWEI_LOG_LEVELS, format_huawei_timezone
from backend.core.rules.tier3_bgp_acl import BASIC, format_huawei_rule, huawei_number

D, T, S = SyntaxCategory.DIRECT, SyntaxCategory.TRANSFORM, SyntaxCategory.STRUCTURAL
H = Vendor.HUAWEI_VRP
SYSTEM = Provenance.SYSTEM
_VALID_ACL_NAME = re.compile(r"^[A-Za-z]\S{0,31}$")
HUAWEI_VTY_SAFE_MAX = 4
_HUAWEI_PROTECT_ACTION = {"protect": "protect", "restrict": "restrict", "shutdown": "error-down"}


def _first(lines: list[int]):
    return lines[0] if lines else None


def _acl_ref_text(ref: AclRefIR) -> str:
    return f"name {ref.name}" if ref.name else str(huawei_number(ref.kind, ref.ordinal))


def _render_acls(w: LineWriter, ir: DeviceConfigIR) -> None:
    for acl in ir.acls:
        src = _first(acl.source_lines)
        if acl.name:
            flavour = "basic" if acl.kind == BASIC else "advance"
            warn = None if _VALID_ACL_NAME.match(acl.name) else WARN_HUAWEI_ACL_NAME
            w.cmd(f"acl name {acl.name} {flavour}", T, src, warn)
        else:
            w.cmd(f"acl number {huawei_number(acl.kind, acl.ordinal)}", T, src, WARN_ACL_NUMBER_ASSIGNED, SYSTEM)
        for i, entry in enumerate(acl.entries, start=1):
            w.cmd(f" rule {5 * i} {format_huawei_rule(entry)}", T, entry.source_line)
        w.notes(acl.notes)
        if "exit" in acl.field_lines:
            w.exit_view(acl.field_lines["exit"])
        w.separator()


def _render_interface(w: LineWriter, ir: DeviceConfigIR, iface: InterfaceIR) -> None:
    name = display_name(iface.ref, H)
    fl = iface.field_lines
    w.cmd(interface_header(iface, H), D, iface.source_lines[0], interface_warnings(iface, name))
    if iface.routed:  # always first: VRP rejects L3 commands until the port leaves switch mode
        w.cmd(" undo portswitch", D, fl.get("routed"))
    if iface.lacp_static:  # before any L2 port setting: VRP rejects a mode change once they are applied
        w.cmd(" mode lacp-static", S, fl.get("lacp_static"))
    if iface.description:
        w.cmd(f" description {iface.description}", D, fl.get("description"))
    if iface.channel_group is not None:
        w.cmd(f" eth-trunk {iface.channel_group}", S, fl.get("channel_group"), WARN_ETH_TRUNK_MEMBER)
    if iface.link_protocol:
        warn = hdlc_warning(name) if iface.link_protocol == "hdlc" else None
        w.cmd(f" link-protocol {iface.link_protocol}", D, fl.get("link_protocol"), warn)
    # access VLAN + voice VLAN: VRP rejects `voice-vlan` on an access port, so the port becomes hybrid
    # (pvid/untagged = access VLAN, tagged = voice VLAN).
    hybrid_voice = (iface.voice_vlan is not None and iface.access_vlan is not None
                    and iface.port_mode in (None, "access"))
    if hybrid_voice:
        av, vv = iface.access_vlan, iface.voice_vlan
        w.cmd(" port link-type hybrid", S, fl.get("port_mode", fl.get("access_vlan")), WARN_VOICE_VLAN_HYBRID_PORT)
        w.cmd(f" port hybrid pvid vlan {av}", S, fl.get("access_vlan"))
        w.cmd(f" port hybrid untagged vlan {av}", S, fl.get("access_vlan"))
        w.cmd(f" port hybrid tagged vlan {vv}", S, fl.get("voice_vlan"))
        w.cmd(f" voice-vlan {vv} enable", D, fl.get("voice_vlan"))
    elif iface.port_mode:
        w.cmd(f" port link-type {iface.port_mode}", D, fl.get("port_mode"), trunk_warning(iface, name))
        if iface.port_mode == "trunk" and iface.trunk_allowed_vlans is None:
            # Advice only (comment, never deployed): the proposal allows no auto-filled
            # command except the BGP activation block (§2.3.2 item 5).
            w.advisory(ADVISORY_TRUNK_ALLOW_ALL, fl.get("port_mode"))
    if iface.access_vlan is not None and not hybrid_voice:
        w.cmd(f" port default vlan {iface.access_vlan}", D, fl.get("access_vlan"))
    if iface.voice_vlan is not None and not hybrid_voice:
        w.cmd(f" voice-vlan {iface.voice_vlan} enable", D, fl.get("voice_vlan"), WARN_VOICE_VLAN_HYBRID)
    if iface.trunk_allowed_vlans:
        vlans = format_huawei_vlan_list(iface.trunk_allowed_vlans)
        w.cmd(f" port trunk allow-pass vlan {vlans}", T, fl.get("trunk_allowed_vlans"))
    if iface.stp_edge:
        w.cmd(" stp edged-port enable", D, fl.get("stp_edge"))
    elif iface.stp_edge is False:
        w.cmd(" stp edged-port disable", D, fl.get("stp_edge"))
    if iface.port_security:
        w.cmd(" port-security enable", D, fl.get("port_security"))
    if iface.port_security_max is not None:
        w.cmd(f" port-security max-mac-num {iface.port_security_max}", D, fl.get("port_security_max"))
    if iface.port_security_action:
        action = _HUAWEI_PROTECT_ACTION[iface.port_security_action]
        w.cmd(f" port-security protect-action {action}", T, fl.get("port_security_action"))
    if iface.port_security_sticky:
        w.cmd(" port-security mac-address sticky", D, fl.get("port_security_sticky"))
    if iface.dhcp_snooping_trusted:
        w.cmd(" dhcp snooping trusted", D, fl.get("dhcp_snooping_trusted"))
    elif iface.dhcp_snooping_trusted is False:
        w.cmd(" undo dhcp snooping trusted", D, fl.get("dhcp_snooping_trusted"))
    if iface.ip_source_guard:
        w.cmd(" ip source check user-bind enable", D, fl.get("ip_source_guard"))
    for storm in iface.storm_control:
        # Always `percent`: bare min-rate/max-rate numbers are packets per second on VRP.
        w.cmd(f" storm-control {storm.traffic} min-rate percent {storm.min_percent} "
              f"max-rate percent {storm.max_percent}", T, storm.source_line)
    if iface.ipv4:
        w.cmd(f" ip address {iface.ipv4.ip} {iface.ipv4.netmask}", D, fl.get("ipv4"))
    _render_vrrp(w, iface)  # after `ip address`: the virtual IP must sit in the interface subnet
    if iface.dhcp_relay_servers:  # the port must be put in relay mode before the server IPs
        w.cmd(" dhcp select relay", D, fl.get(f"dhcp_relay {iface.dhcp_relay_servers[0]}"))
    for server in iface.dhcp_relay_servers:  # VRP S-series syntax (never `ip relay address`)
        w.cmd(f" dhcp relay server-ip {server}", D, fl.get(f"dhcp_relay {server}"))
    if iface.dhcp_relay_servers and iface is next(i for i in ir.interfaces if i.dhcp_relay_servers):
        # `dhcp enable` is a system-view prerequisite, but only the BGP activation block is
        # ever auto-filled (§2.3.2 item 5): advice in a comment, once per file, never a command.
        w.advisory(ADVISORY_DHCP_RELAY, fl.get(f"dhcp_relay {iface.dhcp_relay_servers[0]}"), WARN_DHCP_RELAY)
    if iface.ospf_network_p2p:
        w.cmd(" ospf network-type p2p", D, fl.get("ospf_network_p2p"))
    if iface.ospf_cost is not None:
        w.cmd(f" ospf cost {iface.ospf_cost}", D, fl.get("ospf_cost"))
    if iface.ospf_priority is not None:
        w.cmd(f" ospf dr-priority {iface.ospf_priority}", D, fl.get("ospf_priority"))
    for attr, direction in (("acl_in", "inbound"), ("acl_out", "outbound")):
        ref = getattr(iface, attr)
        if ref is not None:
            warn = acl_default_action_warning(ir.acl(ref.key), H)
            w.cmd(f" traffic-filter {direction} acl {_acl_ref_text(ref)}", T, fl.get(attr), warn)
    if iface.shutdown is not None:
        w.cmd(" shutdown" if iface.shutdown else " undo shutdown", D, fl.get("shutdown"))
    w.notes(iface.notes)
    # Every interface / port-group view is closed with `quit`, written by the source or not.
    w.exit_view(fl.get("exit", iface.source_lines[0]))
    w.separator()


def _render_vrrp(w: LineWriter, iface: InterfaceIR) -> None:
    for g in iface.vrrp_groups:
        warnings = [WARN_HSRP_TO_VRRP if g.protocol == "hsrp" else None,
                    WARN_VRRP_NO_VIRTUAL_IP if g.virtual_ip is None else None]
        first_warn = " | ".join(x for x in warnings if x) or None
        lines: list[tuple[str, Optional[int]]] = []
        if g.virtual_ip is not None:  # the group must exist before priority / track
            lines.append((f" vrrp vrid {g.vrid} virtual-ip {g.virtual_ip}", g.field_lines.get("virtual_ip")))
        if g.priority is not None:
            lines.append((f" vrrp vrid {g.vrid} priority {g.priority}", g.field_lines.get("priority")))
        for t in g.tracks:
            # Interface tracking lives inside the VRRP group: never a standalone `bfd track` in system-view.
            lines.append((f" vrrp vrid {g.vrid} track interface {display_name(t.interface, H)} reduced {t.decrement}",
                          t.source_line))
        if g.preempt is False:
            lines.append((f" vrrp vrid {g.vrid} preempt-mode disable", g.field_lines.get("preempt")))
        elif g.preempt and g.preempt_delay is not None:
            lines.append((f" vrrp vrid {g.vrid} preempt-mode timer delay {g.preempt_delay}",
                          g.field_lines.get("preempt")))
        for i, (text, src) in enumerate(lines):
            w.cmd(text, T, src, first_warn if i == 0 else None)


def _ordered_interfaces(ir: DeviceConfigIR) -> list[InterfaceIR]:
    """Interfaces in IR order, except that every `interface Eth-Trunk<id>` comes before the
    first member that binds `eth-trunk <id>` (Huawei rejects binding to a missing trunk)."""
    out = list(ir.interfaces)
    for trunk in [i for i in ir.interfaces if i.if_type == "eth-trunk" and i.range_end is None]:
        members = [k for k, i in enumerate(out) if i.channel_group is not None and str(i.channel_group) == trunk.number]
        if members and out.index(trunk) > members[0]:
            out.remove(trunk)
            out.insert(members[0], trunk)
    return out


def _render_ospf(w: LineWriter, ir: DeviceConfigIR) -> None:
    ospf = ir.ospf
    src, fl = _first(ospf.source_lines), ospf.field_lines
    header = f"ospf {ospf.process_id}" + (f" router-id {ospf.router_id}" if ospf.router_id else "")
    w.cmd(header, S, src)
    if ospf.silent_all:
        w.cmd(" silent-interface all", S, fl.get("silent_all"))
    for ref in ospf.non_silent_interfaces:
        w.cmd(f" undo silent-interface {display_name(ref, H)}", S, fl.get(f"non_silent {ref.if_type}{ref.number}"))
    for ref in ospf.silent_interfaces:
        w.cmd(f" silent-interface {display_name(ref, H)}", S, src)
    for r in ospf.redistribute:
        w.cmd(f" {huawei_import_route(r, 'ospf')}", T, r.source_line)
    for area in ospf.areas:
        w.cmd(f" area {area.dotted}", S, src)
        if area.stub:
            w.cmd("  stub", S, area.field_lines.get("stub"))
        for net in area.networks:
            w.cmd(f"  network {net.address} {net.wildcard}", S, net.source_line)
        w.cmd(" quit", S, src)  # every `area` view is closed: what follows belongs to the `ospf` view
    if ospf.default_originate:  # `ospf` view level, never nested inside `area`
        w.cmd(" default-route-advertise", S, fl.get("default_originate"))
    if ospf.log_adjacency_changes:  # `ospf` view level too; never `log-peer-change enable`
        detail = "log_adjacency_detail" in fl
        w.cmd(" log-peer-change", T if detail else D, fl.get("log_adjacency_changes"),
              WARN_OSPF_LOG_DETAIL if detail else None)
    w.notes(ospf.notes)
    w.cmd("quit", D, fl.get("exit", src))  # close the `ospf` view cleanly
    w.separator()


def _render_rip(w: LineWriter, ir: DeviceConfigIR) -> None:
    rip = ir.rip
    src, fl = _first(rip.source_lines), rip.field_lines
    w.cmd(f"rip {rip.process_id}", T, src, WARN_RIP_NO_VERSION if rip.version is None else None)
    if rip.version is not None:
        w.cmd(f" version {rip.version}", D, fl.get("version"))
    if rip.auto_summary is not None:
        w.cmd(" summary" if rip.auto_summary else " undo summary", D, fl.get("auto_summary"))
    for ref in rip.silent_interfaces:
        w.cmd(f" silent-interface {display_name(ref, H)}", D, fl.get(f"silent {ref.if_type}{ref.number}"))
    for net in rip.networks:
        w.cmd(f" network {net}", D, fl.get(f"network {net}"))
    if rip.default_originate:
        w.cmd(" default-route originate", D, fl.get("default_originate"))
    for r in rip.redistribute:
        w.cmd(f" {huawei_import_route(r, 'rip')}", T, r.source_line)
    w.notes(rip.notes)
    if "exit" in fl:
        w.exit_view(fl["exit"])
    w.separator()


def _render_bgp(w: LineWriter, ir: DeviceConfigIR) -> None:
    bgp = ir.bgp
    src = _first(bgp.source_lines)
    w.cmd(f"bgp {bgp.asn}", S, src)
    if bgp.router_id:
        w.cmd(f" router-id {bgp.router_id}", S, bgp.field_lines.get("router_id"))
    if bgp.log_neighbor_changes:  # bgp view level: never inside ipv4-family, never trap-modify-enable
        w.cmd(" log-peer-change", T, bgp.field_lines.get("log_neighbor_changes"))
    for n in bgp.neighbors:
        w.cmd(f" peer {n.address} as-number {n.remote_as}", S, n.source_line)
        if n.description:
            w.cmd(f" peer {n.address} description {n.description}", S, n.field_lines.get("description"))
    # Proposal §2.3.2 item 3: Huawei peers exchange no IPv4 routes until enabled here.
    w.cmd(" ipv4-family unicast", S, src, WARN_BGP_PEER_ENABLE, SYSTEM)
    for net in bgp.networks:
        w.cmd(f"  network {net.prefix.network_address} {net.prefix.netmask}", S, net.source_line)
    for r in bgp.redistribute:
        w.cmd(f"  {huawei_import_route(r, 'bgp')}", T, r.source_line)
    for n in bgp.neighbors:
        if n.enabled:
            w.cmd(f"  peer {n.address} enable", S, n.source_line, WARN_BGP_PEER_ENABLE, SYSTEM)
    w.notes(bgp.notes)
    # Always closed: ` quit` leaves the ipv4-family view, then `quit` leaves the bgp view.
    w.exit_view(bgp.field_lines.get("exit", src), 2)
    w.separator()


def _render_dhcp_snooping(w: LineWriter, ir: DeviceConfigIR) -> None:
    snooping = ir.dhcp_snooping
    fl = snooping.field_lines
    first = fl.get("enabled", fl.get("vlans"))
    # `dhcp enable` is a prerequisite on Huawei, but the BGP activation block is the only
    # auto-filled command (§2.3.2 item 5): advice in a comment, never a command.
    w.advisory(ADVISORY_DHCP_ENABLE, first, WARN_DHCP_ENABLE)
    if snooping.enabled:
        w.cmd("dhcp snooping enable", D, fl.get("enabled"))
    declared = {v.vlan_id for v in ir.vlans}
    for vid in snooping.vlans:
        # Per-VLAN view: never the global `dhcp snooping enable vlan ...` form.
        warn = None if vid in declared else WARN_DHCP_SNOOPING_VLAN_UNDECLARED
        w.cmd(f"vlan {vid}", S, fl.get("vlans"), warn)
        w.cmd(" dhcp snooping enable", S, fl.get("vlans"))
        w.cmd("quit", S, fl.get("vlans"))
    w.separator()


def _render_ssh_server(w: LineWriter, ir: DeviceConfigIR) -> None:
    ssh, fl = ir.ssh_server, ir.ssh_server.field_lines
    if ssh.version2_only:
        w.cmd("ssh server compatible-ssh1x disable", T, fl.get("version2_only"))
    if ssh.timeout is not None:
        w.cmd(f"ssh server timeout {ssh.timeout}", D, fl.get("timeout"))
    if ssh.auth_retries is not None:
        w.cmd(f"ssh server authentication-retries {ssh.auth_retries}", D, fl.get("auth_retries"))
    if ssh.source_interface is not None:
        w.cmd(f"ssh server source-interface {display_name(ssh.source_interface, H)}", D, fl.get("source_interface"))
    w.separator()


def _render_vty(w: LineWriter, ir: DeviceConfigIR) -> None:
    for con in (v for v in ir.vty_lines if v.kind == "console"):
        fl = con.field_lines
        w.cmd(f"user-interface con {con.first}", D, _first(con.source_lines))
        if con.login_local:
            w.cmd(" authentication-mode aaa", D, fl.get("login_local"))
        w.notes(con.notes)
        w.exit_view(fl.get("exit", _first(con.source_lines)))  # always closed
        w.separator()
    ssh_lines = [v for v in ir.vty_lines if v.kind == "vty" and v.transport and "ssh" in v.transport]
    if ssh_lines:
        # Proposal §2.3.2 item 5: the BGP activation block is the ONLY auto-filled command.
        # The SSH service switch is therefore advice in a comment, not a generated command.
        w.advisory(ADVISORY_STELNET, ssh_lines[0].field_lines.get("transport"), WARN_STELNET)
    for vty in (v for v in ir.vty_lines if v.kind == "vty"):
        fl = vty.field_lines
        last, warn, category = vty.last, None, D
        if vty.first <= HUAWEI_VTY_SAFE_MAX < vty.last:
            # e.g. Cisco `line vty 0 15` -> `user-interface vty 0 4` (common Huawei maximum).
            last, warn, category = HUAWEI_VTY_SAFE_MAX, WARN_HUAWEI_VTY_CLAMPED, T
        elif vty.last > HUAWEI_VTY_SAFE_MAX:
            warn = WARN_HUAWEI_VTY_RANGE
        w.cmd(f"user-interface vty {vty.first} {last}", category, _first(vty.source_lines), warn)
        if vty.login_local:
            w.cmd(" authentication-mode aaa", D, fl.get("login_local"))
        if vty.transport:
            protocol = "all" if len(vty.transport) > 1 else vty.transport[0]
            w.cmd(f" protocol inbound {protocol}", D, fl.get("transport"))
        w.notes(vty.notes)
        w.exit_view(fl.get("exit", _first(vty.source_lines)))  # always closed
        w.separator()


def render(ir: DeviceConfigIR) -> list[RenderedLine]:
    w = LineWriter(H)
    for c in ir.comments:
        w.comment(c)
    w.separator()

    if "config_mode" in ir.field_lines:  # `configure terminal` -> always the first command
        w.cmd("system-view", D, ir.field_lines["config_mode"])
    if ir.hostname:
        w.cmd(f"sysname {ir.hostname}", D, ir.field_lines.get("hostname"))
    if ir.domain_name:
        w.cmd(f"dns domain {ir.domain_name}", D, ir.field_lines.get("domain_name"))
    if ir.snmp_location:
        w.cmd(f"snmp-agent sys-info location {ir.snmp_location}", D, ir.field_lines.get("snmp_location"))
    for view in ir.snmp_views:  # always with `mib-view`
        kind = "included" if view.included else "excluded"
        w.cmd(f"snmp-agent mib-view {kind} {view.name} {view.oid}", T, view.source_line)
    if ir.clock_timezone:
        tz = ir.clock_timezone
        w.cmd(f"clock timezone {tz.name} {format_huawei_timezone(tz.offset_minutes)}", T, tz.source_line)
    if ir.stp_bpdu_protection:  # system view only — never inside interface / port-group views
        w.cmd("stp bpdu-protection", D, ir.field_lines.get("stp_bpdu_protection"))
    if ir.stp_mode == "rstp":
        w.cmd("stp mode rstp", T, ir.field_lines.get("stp_mode"), WARN_STP_RSTP)
    if ir.stp_edge_default:
        w.cmd("stp edged-port default", D, ir.field_lines.get("stp_edge_default"), WARN_STP_EDGE_DEFAULT)
    if ir.stp_root:  # single RSTP instance: never a `vlan` parameter
        w.cmd(f"stp root {ir.stp_root}", T, ir.field_lines.get("stp_root"), WARN_STP_ROOT_SINGLE_INSTANCE)
    for banner in ir.banners:
        render_banner(w, banner)
    w.separator()

    for vlan in ir.vlans:
        w.cmd(f"vlan {vlan.vlan_id}", D, _first(vlan.source_lines))
        if vlan.name:
            w.cmd(f" description {vlan.name}", D, vlan.field_lines.get("name"))
        w.notes(vlan.notes)
        # Every VLAN view is closed with `quit`, written by the source or not, so consecutive
        # VLAN blocks never run into each other (same shape as the DHCP snooping VLAN blocks).
        w.exit_view(vlan.field_lines.get("exit", _first(vlan.source_lines)))
        w.separator()

    if ir.dhcp_snooping:
        _render_dhcp_snooping(w, ir)

    _render_acls(w, ir)  # before interfaces: traffic-filter references them

    for iface in _ordered_interfaces(ir):
        _render_interface(w, ir, iface)

    if ir.ospf:
        _render_ospf(w, ir)
    if ir.rip:
        _render_rip(w, ir)
    if ir.bgp:
        _render_bgp(w, ir)

    for route in ir.static_routes:
        parts = ["ip route-static", str(route.destination.network_address), str(route.destination.netmask)]
        if route.exit_interface:
            parts.append(display_name(route.exit_interface, H))
        if route.next_hop:
            parts.append(str(route.next_hop))
        if route.preference is not None:
            parts += ["preference", str(route.preference)]
        warn = WARN_STATIC_DEFAULT_PREFERENCE if route.preference is None else None
        w.cmd(" ".join(parts), T, _first(route.source_lines), warn)
    if ir.default_gateway:
        w.cmd(
            f"ip route-static 0.0.0.0 0.0.0.0 {ir.default_gateway}",
            T,
            ir.field_lines.get("default_gateway"),
            WARN_DEFAULT_GATEWAY,
        )
    if ir.static_routes or ir.default_gateway:
        w.separator()

    for server in ir.ntp_servers:
        w.cmd(f"ntp-service unicast-server {server.address}", D, server.source_line)
    for host in ir.syslog_hosts:
        w.cmd(f"info-center loghost {host.address}", D, host.source_line)
    if ir.syslog_source:  # never `info-center source <if>` (that configures log channels)
        w.cmd(f"info-center loghost source {display_name(ir.syslog_source, H)}", D, ir.field_lines.get("syslog_source"))
    if ir.logging_trap_level is not None:  # channel 2 = loghost; never `info-center loghost trap`
        level = HUAWEI_LOG_LEVELS[ir.logging_trap_level]
        w.cmd(f"info-center source default channel 2 log level {level}", T, ir.field_lines.get("logging_trap_level"))
    if ir.ntp_servers or ir.syslog_hosts or ir.syslog_source or ir.logging_trap_level is not None:
        w.separator()

    if ir.ssh_server:
        _render_ssh_server(w, ir)
    _render_vty(w, ir)

    w.top_level_notes(ir.notes)
    w.cmd("return", D)
    if "save" in ir.field_lines:  # after return: `save` is a user-view command
        w.cmd("save force", T, ir.field_lines["save"], WARN_SAVE_FORCE)
    return w.lines


# ----------------------------------------------------------------------------- final assembly

_VIEW_HEADER = re.compile(
    r"^(interface|port-group|vlan|ospf|rip|bgp|acl|user-interface|aaa|isis|ip\s+vpn-instance)\b", re.IGNORECASE
)
_IFACE_HEADER = re.compile(r"^(interface|port-group)\b", re.IGNORECASE)
_VLAN_HEADER = re.compile(r"^vlan\s+\d+$", re.IGNORECASE)


def order_global_dhcp_snooping(lines: list[RenderedLine]) -> list[RenderedLine]:
    """Huawei rejects `dhcp snooping trusted` until global `dhcp snooping enable` is set.

    The renderer already writes DHCP snooping before the interfaces; AI output (ai_only, or
    gap fills placed in source order) may not. When a global (system-view) `dhcp snooping
    enable` comes after an interface / port-group block that contains `dhcp snooping
    trusted`, move it, with the `dhcp enable` advisory or command right before it, in front
    of the first interface / port-group block. Per-VLAN ` dhcp snooping enable` is never moved.
    """
    marker = H.comment_marker

    def is_top(line: RenderedLine) -> bool:
        return not line.is_comment and not line.text[:1].isspace()

    first_iface = first_trusted = global_idx = None
    current_iface = None  # index of the interface/port-group block we are in
    in_vlan = False
    for i, line in enumerate(lines):
        text = line.text.strip().lower()
        if line.is_comment:
            if line.text.strip() == marker:
                in_vlan, current_iface = False, None
            continue
        if is_top(line) and _VIEW_HEADER.match(text):
            in_vlan = bool(_VLAN_HEADER.match(text))
            current_iface = i if _IFACE_HEADER.match(text) else None
            if current_iface is not None and first_iface is None:
                first_iface = i
            continue
        if text == "quit":
            in_vlan, current_iface = False, None
            continue
        if text == "dhcp snooping trusted" and current_iface is not None and first_trusted is None:
            first_trusted = current_iface
        if text == "dhcp snooping enable" and is_top(line) and not in_vlan and current_iface is None:
            global_idx = i
            break
    if global_idx is None or first_trusted is None or first_iface is None or global_idx < first_trusted:
        return lines

    start = global_idx
    while start - 1 > first_iface:
        prev = lines[start - 1]
        text = prev.text.strip().lower()
        if (prev.is_comment and text != marker and "dhcp enable" in text) or (is_top(prev) and text == "dhcp enable"):
            start -= 1
        else:
            break
    moved = lines[start:global_idx + 1]
    rest = lines[:start] + lines[global_idx + 1:]
    return rest[:first_iface] + moved + rest[first_iface:]


_SNMP_AGENT_CMD = re.compile(r"^snmp-agent\s+\S", re.IGNORECASE)


def advise_snmp_agent(lines: list[RenderedLine]) -> list[RenderedLine]:
    """Huawei needs `snmp-agent` (system view) before any SNMP setting takes effect; Cisco
    starts the agent by itself. The system never auto-adds that command (only the BGP
    activation block is auto-filled, §2.3.2 item 5), so when SNMP configuration was
    translated (rule or AI output), write the comment advisory `# แนะนำ: snmp-agent ...` once,
    right before the first SNMP command.
    """
    if any(l.is_comment and ADVISORY_SNMP_AGENT in l.text for l in lines):
        return lines
    first = next((i for i, l in enumerate(lines) if not l.is_comment and _SNMP_AGENT_CMD.match(l.text.strip())), None)
    if first is None:
        return lines
    advisory = RenderedLine(
        text=f"{H.comment_marker} {ADVISORY_SNMP_AGENT}",
        provenance=SYSTEM,
        source_line=lines[first].source_line,
        is_comment=True,
        warning=WARN_SNMP_AGENT,
    )
    return lines[:first] + [advisory] + lines[first:]


_DOTTED_QUAD = re.compile(r"(?<![\w.])(\d+)\.(\d+)\.(\d+)\.(\d+)(?![\w.])")
_BANNER_START = re.compile(r"^header\s+\S+\s+information\s+(\S)", re.IGNORECASE)


def has_invalid_ipv4(text: str) -> bool:
    """True when `text` contains a dotted-quad with an octet above 255 (or longer than 3 digits)."""
    return any(any(len(o) > 3 or int(o) > 255 for o in m.groups()) for m in _DOTTED_QUAD.finditer(text))


def guard_invalid_ipv4(lines: list[RenderedLine]) -> list[RenderedLine]:
    """Any emitted command whose IPv4 address/mask has an invalid octet (> 255, e.g. the LLM typo
    `255.255.255.3255`) becomes a review comment with `WARN_INVALID_IPV4`, so it is flagged and
    never deployed. Banner bodies (free text) are left alone."""
    out: list[RenderedLine] = []
    delimiter: Optional[str] = None
    for line in lines:
        text = line.text.strip()
        if delimiter is not None:  # inside a multi-line banner body
            if delimiter in text:
                delimiter = None
            out.append(line)
            continue
        if not line.is_comment and (m := _BANNER_START.match(text)):
            if text.count(m[1]) < 2:
                delimiter = m[1]
            out.append(line)
            continue
        if not line.is_comment and has_invalid_ipv4(text):
            flagged = _commented(line, WARN_INVALID_IPV4)
            flagged.warning = WARN_INVALID_IPV4
            out.append(flagged)
            continue
        out.append(line)
    return out


_ETH_TRUNK_HEADER = re.compile(r"^interface\s+eth-trunk\s*(\d+)$", re.IGNORECASE)
_ETH_TRUNK_BIND = re.compile(r"^eth-trunk\s+(\d+)$", re.IGNORECASE)


def _block_end(lines: list[RenderedLine], start: int) -> int:
    """Index just past the view block starting at `start` (its trailing `quit` and separator included)."""
    marker = H.comment_marker
    j = start + 1
    while j < len(lines):
        line, text = lines[j], lines[j].text.strip()
        if line.is_comment:
            if text == marker:
                return j + 1
        elif not line.text[:1].isspace():
            return j + 1 if text.lower() == "quit" else j
        j += 1
    return j


def _view_blocks(lines: list[RenderedLine], header: re.Pattern) -> list[tuple[int, int]]:
    """(start, end) of every top-level view whose header matches; `end` is exclusive and stops
    before the next top-level command (a closing `quit` is outside the range)."""
    out: list[tuple[int, int]] = []
    marker = H.comment_marker
    start = None
    for i, line in enumerate(lines):
        text = line.text.strip()
        ends = (line.is_comment and text == marker) or (not line.is_comment and not line.text[:1].isspace())
        if ends and start is not None:
            out.append((start, i))
            start = None
        if not line.is_comment and not line.text[:1].isspace() and header.match(text):
            start = i
    if start is not None:
        out.append((start, len(lines)))
    return out


def _children(lines: list[RenderedLine], start: int, end: int) -> list[int]:
    """Indices of the indented commands (not comments) inside a view block."""
    return [k for k in range(start + 1, end) if not lines[k].is_comment and lines[k].text[:1].isspace()]


def _commented(line: RenderedLine, why: str) -> RenderedLine:
    """Turn a command into a review comment (never deployed), keeping its provenance."""
    return RenderedLine(
        text=f"{H.comment_marker} [{line.provenance.value}] {line.text.strip()} -- {why}",
        provenance=line.provenance,
        source_line=line.source_line,
        is_comment=True,
    )


_PORTSWITCH = re.compile(r"^undo\s+portswitch$", re.IGNORECASE)


def order_undo_portswitch(lines: list[RenderedLine]) -> list[RenderedLine]:
    """`undo portswitch` must be the FIRST command of its interface view.

    VRP rejects `ip address`, `ospf network-type p2p`, ... on a switchport until `undo
    portswitch` has run. The renderer already writes it first; AI output (ai_only, or gap
    fills merged into an interface) may not, so move it right under the interface header.
    """
    lines = list(lines)
    for start, end in _view_blocks(lines, _IFACE_HEADER):
        kids = _children(lines, start, end)
        hit = next((k for k in kids if _PORTSWITCH.match(lines[k].text.strip())), None)
        if hit is None or hit == start + 1:
            continue
        line = lines.pop(hit)
        lines.insert(start + 1, line)
    return lines


_LACP_STATIC = re.compile(r"^mode\s+lacp-static$", re.IGNORECASE)


def order_lacp_static(lines: list[RenderedLine]) -> list[RenderedLine]:
    """`mode lacp-static` must be the FIRST command of `interface Eth-Trunk<id>` (only
    `undo portswitch` may precede it): VRP rejects a working-mode change once L2 settings such
    as `port link-type trunk` / `port trunk allow-pass` are applied. AI output may not respect
    that, so move it right under the header (or right under `undo portswitch`)."""
    lines = list(lines)
    for start, end in _view_blocks(lines, _ETH_TRUNK_HEADER):
        kids = _children(lines, start, end)
        hit = next((k for k in kids if _LACP_STATIC.match(lines[k].text.strip())), None)
        if hit is None:
            continue
        before = [k for k in kids if k < hit]
        if all(_PORTSWITCH.match(lines[k].text.strip()) for k in before):
            continue
        line = lines.pop(hit)
        portswitch = next((k for k in kids if k < hit and _PORTSWITCH.match(lines[k].text.strip())), None)
        lines.insert(portswitch + 1 if portswitch is not None else start + 1, line)
    return lines


_OSPF_HEADER_RID = re.compile(r"^ospf\s+\d+\s+router-id\s+(\S+)$", re.IGNORECASE)
_OSPF_CHILD_RID = re.compile(r"^(ospf\s+)?router-id\s+\S+$", re.IGNORECASE)
WHY_OSPF_RID_DUPLICATE = (
    "ตัดออก: router-id ซ้ำกับที่กำหนดไว้แล้วในหัว ospf <process> router-id <id> "
    "(Huawei กำหนด router-id ของ OSPF ที่หัว process เท่านั้น)"
)


def dedupe_ospf_router_id(lines: list[RenderedLine]) -> list[RenderedLine]:
    """When `ospf <id> router-id <rid>` already sets the router ID, a `router-id` /
    `ospf router-id` line inside that OSPF view (AI output) is turned into a review comment."""
    lines = list(lines)
    for start, end in _view_blocks(lines, re.compile(r"^ospf\b", re.IGNORECASE)):
        if not _OSPF_HEADER_RID.match(lines[start].text.strip()):
            continue
        for k in _children(lines, start, end):
            if _OSPF_CHILD_RID.match(lines[k].text.strip()):
                lines[k] = _commented(lines[k], WHY_OSPF_RID_DUPLICATE)
    return lines


_MEMBER_L2 = re.compile(r"^port\s+(link-type|default\s+vlan|trunk\s+(pvid|allow-pass))\b", re.IGNORECASE)
WHY_MEMBER_L2 = (
    "ตัดออก: พอร์ตสมาชิกของ Eth-Trunk ห้ามตั้ง port link-type / VLAN / pvid เอง "
    "ต้องตั้งที่ interface Eth-Trunk เท่านั้น (Huawei ไม่ยอมให้เพิ่มพอร์ตที่มีค่าเหล่านี้เข้า Eth-Trunk)"
)


def guard_eth_trunk_members(lines: list[RenderedLine]) -> list[RenderedLine]:
    """Inside an interface that binds `eth-trunk <id>`, AI-generated `port link-type ...`,
    `port trunk pvid|allow-pass ...` and `port default vlan ...` are redundant/rejected (they
    belong on `interface Eth-Trunk<id>`): turn them into review comments."""
    lines = list(lines)
    for start, end in _view_blocks(lines, _IFACE_HEADER):
        if _ETH_TRUNK_HEADER.match(lines[start].text.strip()):
            continue
        kids = _children(lines, start, end)
        if not any(_ETH_TRUNK_BIND.match(lines[k].text.strip()) for k in kids):
            continue
        for k in kids:
            if lines[k].provenance is Provenance.AI and _MEMBER_L2.match(lines[k].text.strip()):
                lines[k] = _commented(lines[k], WHY_MEMBER_L2)
    return lines


def order_eth_trunk(lines: list[RenderedLine]) -> list[RenderedLine]:
    """`interface Eth-Trunk<id>` must exist before a member binds `eth-trunk <id>`.

    The renderer already orders its own output; AI output (ai_only, or gap fills placed in
    source order) may not. Move each Eth-Trunk block in front of the first interface /
    port-group block that binds it.
    """
    for _ in range(len(lines)):
        current = None  # start of the interface / port-group block we are in
        first_member: dict[str, int] = {}
        trunks: dict[str, int] = {}
        for i, line in enumerate(lines):
            if line.is_comment:
                continue
            text = line.text.strip()
            if not line.text[:1].isspace():
                current = i if _IFACE_HEADER.match(text) else None
                if m := _ETH_TRUNK_HEADER.match(text):
                    trunks.setdefault(str(int(m[1])), i)
            elif current is not None and (m := _ETH_TRUNK_BIND.match(text)):
                first_member.setdefault(str(int(m[1])), current)
        misplaced = [(tid, start) for tid, start in trunks.items()
                     if first_member.get(tid) is not None and first_member[tid] < start]
        if not misplaced:
            return lines
        trunk_id, start = misplaced[0]
        member = first_member[trunk_id]
        end = _block_end(lines, start)
        block = lines[start:end]
        rest = lines[:start] + lines[end:]
        lines = rest[:member] + block + rest[member:]
    return lines


_CLOSED_VIEW_HEADER = re.compile(
    r"^(interface|port-group|user-interface|radius-server\s+template|hwtacacs-server\s+template"
    r"|stp\s+region-configuration|bgp)\b",
    re.IGNORECASE,
)
_BGP_FAMILY = re.compile(r"^ipv4-family\b", re.IGNORECASE)


def close_views(lines: list[RenderedLine]) -> list[RenderedLine]:
    """Every Huawei sub-view block ends with an explicit `quit`.

    Covers `interface`, `port-group`, `user-interface`, `radius-server template`,
    `hwtacacs-server template`, `stp region-configuration` and `bgp <asn>`. Inside `bgp`, an
    `ipv4-family ...` view nests one level deeper, so it is closed with ` quit` before the
    `bgp` view is closed with `quit`. The renderer already closes its own blocks; AI output
    (ai_only, or gap fills placed in source order) often omits the exit when the Cisco source
    switches context without `exit`. A missing `quit` is added right after the block's last
    command; it keeps the header's provenance when that is AI (so it is never deployed with an
    unreviewed block), otherwise it is a rule line.
    """
    marker = H.comment_marker
    out: list[RenderedLine] = []
    i, n = 0, len(lines)
    while i < n:
        head = lines[i]
        head_text = head.text.strip()
        if head.is_comment or head.text[:1].isspace() or not _CLOSED_VIEW_HEADER.match(head_text):
            out.append(head)
            i += 1
            continue
        is_bgp = head_text.lower().startswith("bgp")
        depth, last_cmd, j = 1, i, i + 1
        while j < n and depth:
            line, text = lines[j], lines[j].text.strip()
            if line.is_comment:
                if text == marker:
                    break
                j += 1
                continue
            if text.lower() == "quit":
                depth -= 1
            elif is_bgp and _BGP_FAMILY.match(text):
                depth = 2
            elif not line.text[:1].isspace():
                break  # next top-level command: the block ended without its `quit`
            last_cmd = j
            j += 1
        out.extend(lines[i:last_cmd + 1])
        provenance = Provenance.AI if head.provenance is Provenance.AI else Provenance.RULE
        for level in range(depth - 1, -1, -1):
            out.append(RenderedLine(text=" " * level + "quit", provenance=provenance, category=S,
                                    source_line=head.source_line))
        out.extend(lines[last_cmd + 1:j])
        i = j
    return out


_SNMP_GROUP_ACL = re.compile(r"^snmp-agent\s+group\s+v3\b.*\bacl\s+(\d+)\b", re.IGNORECASE)
_ACL_DEFINITION = re.compile(r"^acl\s+(?:number\s+)?(\d+)\b", re.IGNORECASE)


def guard_snmp_acl_refs(lines: list[RenderedLine]) -> list[RenderedLine]:
    """An `snmp-agent group v3 ... acl <num>` (rule or AI output) whose ACL is not defined by
    any emitted `acl [number] <num>` command (the source ACL was blocked / unconverted, or was
    never declared) gets `WARN_SNMP_ACL_MISSING` plus a SYSTEM comment advisory right after it,
    so the admin creates the Basic ACL (2000–2999) before applying the SNMP group."""
    defined = {
        int(m[1]) for l in lines
        if not l.is_comment and not l.text[:1].isspace() and (m := _ACL_DEFINITION.match(l.text.strip()))
    }
    out: list[RenderedLine] = []
    for line in lines:
        m = None if line.is_comment else _SNMP_GROUP_ACL.match(line.text.strip())
        if m is None or int(m[1]) in defined:
            out.append(line)
            continue
        flagged = line.model_copy()
        if WARN_SNMP_ACL_MISSING not in (flagged.warning or ""):
            flagged.warning = f"{flagged.warning} | {WARN_SNMP_ACL_MISSING}" if flagged.warning else WARN_SNMP_ACL_MISSING
        out.append(flagged)
        out.append(RenderedLine(
            text=f"{H.comment_marker} {ADVISORY_SNMP_ACL_MISSING.format(num=m[1])}",
            provenance=SYSTEM,
            source_line=line.source_line,
            is_comment=True,
            warning=WARN_SNMP_ACL_MISSING,
        ))
    return out


_QUIT_GUARDED_HEADER = re.compile(r"^(interface|port-group|user-interface|acl|ospf|bgp)\b", re.IGNORECASE)


def strip_premature_quit(lines: list[RenderedLine]) -> list[RenderedLine]:
    """AI output sometimes turns the Cisco `!` separator into `quit` right after a block header
    (`interface ...` / `quit` / ` description ...`): VRP leaves the view before any of its commands
    run, so they land in system view and fail. A `quit` directly after an `interface`, `port-group`,
    `user-interface`, `acl`, `ospf` or `bgp` header (comments between them are ignored) that is
    followed by the block's indented commands is removed. Consecutive duplicate `quit` lines (same
    indentation, comments between them ignored) collapse into one, since a second `quit` would leave
    system view. A legitimately empty block (`quit` followed by a top-level command) is kept."""
    def next_cmd(k: int) -> Optional[int]:
        while k < len(lines) and lines[k].is_comment:
            k += 1
        return k if k < len(lines) else None

    drop: set[int] = set()
    for i, line in enumerate(lines):
        if line.is_comment or line.text[:1].isspace() or not _QUIT_GUARDED_HEADER.match(line.text.strip()):
            continue
        q = next_cmd(i + 1)
        if q is None or lines[q].text.strip().lower() != "quit":
            continue
        after = next_cmd(q + 1)
        if after is not None and lines[after].text[:1].isspace() and lines[after].text.strip().lower() != "quit":
            drop.add(q)
    out: list[RenderedLine] = []
    last_cmd: Optional[RenderedLine] = None
    for i, line in enumerate(lines):
        if i in drop:
            continue
        if not line.is_comment:
            if (last_cmd is not None and line.text.strip().lower() == "quit"
                    and line.text.rstrip().lower() == last_cmd.text.rstrip().lower()):
                continue
            last_cmd = line
        out.append(line)
    return out


_BARE_VRRP_PREEMPT = re.compile(r"^(vrrp\s+vrid\s+\d+\s+preempt-mode)$", re.IGNORECASE)


def fix_bare_vrrp_preempt(lines: list[RenderedLine]) -> list[RenderedLine]:
    """A bare `vrrp vrid <g> preempt-mode` (no `timer delay` / `disable`, AI output) gives
    `Error: Incomplete command` on VRP: rewritten to `vrrp vrid <g> preempt-mode timer delay 0` (VRP's
    default immediate preemption), provenance kept, with `WARN_HUAWEI_VRRP_PREEMPT_DELAY`."""
    out: list[RenderedLine] = []
    for line in lines:
        m = None if line.is_comment else _BARE_VRRP_PREEMPT.match(line.text.strip())
        if m is None:
            out.append(line)
            continue
        indent = line.text[: len(line.text) - len(line.text.lstrip())]
        out.append(line.model_copy(update={"text": f"{indent}{m[1]} timer delay 0",
                                           "warning": WARN_HUAWEI_VRRP_PREEMPT_DELAY}))
    return out


_SNMP_GROUP_ANY_ACL = re.compile(r"^(snmp-agent\s+group\b.*\bacl\s+)(\d+)\b(.*)$", re.IGNORECASE)


def guard_snmp_advanced_acl(lines: list[RenderedLine]) -> list[RenderedLine]:
    """`snmp-agent group ... acl <num>` accepts only a Basic ACL (2000–2999) on VRP. An Advanced ACL
    number (3000–3999, AI output) is rewritten to the matching Basic number (num - 1000, e.g. 3000 ->
    2000) when that Basic ACL is defined in the output (`WARN_SNMP_ACL_ADVANCED_REMAPPED`); otherwise
    the group becomes a review comment with `WARN_SNMP_ACL_ADVANCED`. Provenance is kept."""
    defined = {
        int(m[1]) for l in lines
        if not l.is_comment and not l.text[:1].isspace() and (m := _ACL_DEFINITION.match(l.text.strip()))
    }
    out: list[RenderedLine] = []
    for line in lines:
        m = None if line.is_comment else _SNMP_GROUP_ANY_ACL.match(line.text.strip())
        if m is None or not 3000 <= int(m[2]) <= 3999:
            out.append(line)
            continue
        basic = int(m[2]) - 1000
        if basic in defined:
            out.append(line.model_copy(update={"text": f"{m[1]}{basic}{m[3]}",
                                               "warning": WARN_SNMP_ACL_ADVANCED_REMAPPED}))
        else:
            flagged = _commented(line, WARN_SNMP_ACL_ADVANCED)
            flagged.warning = WARN_SNMP_ACL_ADVANCED
            out.append(flagged)
    return out
