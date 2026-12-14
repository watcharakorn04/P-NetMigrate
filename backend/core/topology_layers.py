"""Which network layer every device, link and stub link belongs to (module 7 map filter).

Pure rules on the IR; the result only decides what the map and the tables show, never any configuration.
`layers` is a list out of "l2" / "l3":
  * device: l2 when it has VLANs, access / trunk ports or a VLAN interface; l3 when it runs a routing protocol,
    has an addressed routed port, or has two or more addressed VLAN interfaces. A single addressed VLAN
    interface is only how a layer-2 switch is managed. Neither: both, so a device never disappears silently.
  * link: the layer its evidence belongs to. An IP subnet that ends on a VLAN interface is carried by that VLAN,
    so it belongs to both.
A link whose two ends have no layer in common (router to access switch) crosses layers; the page shows it dimmed.
"""

from __future__ import annotations

from typing import Optional

from backend.core.ir import DeviceConfigIR, InterfaceIR, Vendor
from backend.core.rules.interface_names import display_name

L2, L3 = "l2", "l3"
BOTH = [L2, L3]


def device_layers(ir: DeviceConfigIR) -> list[str]:
    svis = [i for i in ir.interfaces if i.if_type == "vlanif" and i.ipv4 is not None]
    routed = any(i.ipv4 is not None and i.if_type not in ("vlanif", "loopback") for i in ir.interfaces)
    l2 = bool(ir.vlans or svis or any(i.port_mode in ("access", "trunk") for i in ir.interfaces))
    l3 = bool(ir.ospf or ir.rip or ir.bgp or routed or len(svis) > 1)
    return [name for name, on in ((L2, l2), (L3, l3)) if on] or list(BOTH)


def _ip_layers(*ends: Optional[InterfaceIR]) -> list[str]:
    return list(BOTH) if any(i is not None and i.if_type == "vlanif" for i in ends) else [L3]


def _port_layers(iface: Optional[InterfaceIR], fallback: list[str]) -> list[str]:
    """A link known only from a description has the layer of the port it is written on."""
    if iface is not None and iface.ipv4 is not None:
        return _ip_layers(iface)
    if iface is not None and iface.port_mode in ("access", "trunk"):
        return [L2]
    return list(fallback)


def annotate_layers(devices: list[dict], irs: list[DeviceConfigIR], links: list[dict], stub_links: list[dict]) -> None:
    """Adds `layers` to every device, link and stub link."""
    ports = []
    for dev, ir in zip(devices, irs):
        dev["layers"] = device_layers(ir)
        ports.append({display_name(i.ref, Vendor(dev["vendor"])): i for i in ir.interfaces})
    for l in links:
        ends = ports[l["a"]].get(l["a_port"]), ports[l["b"]].get(l["b_port"])
        if l["kind"] == "description":
            common = [x for x in devices[l["a"]]["layers"] if x in devices[l["b"]]["layers"]]
            l["layers"] = _port_layers(ends[0], common or BOTH)
        else:
            l["layers"] = _ip_layers(*ends)
    for l in stub_links:
        iface = ports[l["device"]].get(l["port"])
        if l["kind"] == "service":
            l["layers"] = [L3]
        elif l["kind"] == "description":
            l["layers"] = _port_layers(iface, devices[l["device"]]["layers"])
        else:
            l["layers"] = _ip_layers(iface)
