"""Normalize the fixture's native placement, port connectivity and routing exports."""

from dataclasses import dataclass, field
import json

from openxc7_resources import ChipResources


@dataclass
class Net:
    wires: set
    pips: set


@dataclass
class Inventory:
    prefix: str
    cells: dict = field(default_factory=dict)  # cell -> (primitive, site, BEL)
    ports: dict = field(default_factory=dict)  # port -> (package pin, standard, device site, buffer)
    nets: dict = field(default_factory=dict)
    pins: dict = field(default_factory=dict)   # pin -> (net, direction)
    edges: dict = field(default_factory=dict)
    pin_nodes: dict = field(default_factory=dict)
    pblocks: dict = field(default_factory=dict)  # name -> (hard exclusion, effective sites)
    route_sites: dict = field(default_factory=dict)  # (resource kind, ID) -> sites
    site_pips: dict = field(default_factory=dict)  # used local Vivado PIP -> site
    chip: ChipResources | None = None
    register_overrides: dict = field(default_factory=dict)  # logical ID -> native cell

    def pin_name(self, pin):
        cell, port = pin
        return f"{self.cells[cell][2]}.{port}" if self.chip else f"{cell}/{port}"

    def nodes_at(self, pin):
        cell, port = pin
        if self.chip:
            return {self.chip.pin_wire(self.cells[cell][2], port)}
        return self.pin_nodes[pin]

    def edge(self, pip):
        return self.chip.edge(pip) if self.chip else self.edges[pip]

    def route_edges(self, net):
        for pip in self.nets[net].pips:
            source, dest = self.edge(pip)
            yield source, dest
            if not self.chip and "<<->>" in pip:
                # Vivado exports the endpoints in device order for a
                # bidirectional PIP, including on a route driven in reverse.
                yield dest, source

    def routing_sites(self, kind, resource):
        if self.chip and kind == "wire" and resource.startswith("SITEWIRE/"):
            return {resource.split("/")[1]}
        if self.chip and kind == "pip":
            return self.chip.pip_sites(resource)
        if kind == "site_pip" and resource in self.site_pips:
            return {self.site_pips[resource]}
        return self.route_sites.get((kind, resource), set())

    def matching_pin(self, net, direction, primitive, port):
        pin, = (pin for pin, connection in self.pins.items()
                if connection == (net, direction) and pin[1] == port
                and self.cells[pin[0]][0] == primitive)
        return pin

    def register(self, logical):
        if self.chip:
            return self.matching_pin(logical, "OUT", "FDRE", "Q")[0]
        instance, name = logical.split(".")
        base, bracket, bit = name.partition("[")
        register = self.register_overrides.get(logical, f"{instance}/{base}_reg{bracket}{bit}")
        if self.cells[register][0] != "FDRE":
            raise ValueError(f"{register} must be an FDRE")
        return register

    @property
    def occupied(self):
        return ({("site", site) for _, site, _ in self.cells.values() if site}
                | {("bel", bel) for _, _, bel in self.cells.values()}
                | {(self.wire_kind, wire) for net in self.nets.values() for wire in net.wires}
                | {("pip", pip) for net in self.nets.values() for pip in net.pips}
                | {("site_pip", pip) for pip in self.site_pips}
                | {("sink" if direction == "IN" else "driver", self.pin_name(pin))
                   for pin, (_, direction) in self.pins.items() if direction in ("IN", "OUT")})

    @property
    def wire_kind(self):
        return "wire" if self.chip else "node"

    def io_owners(self, contract):
        expected = {port: (layer, package)
                    for layer in self.prefix
                    for port, package in contract["layers"][layer]["pins"].items()}
        if self.ports.keys() != expected.keys():
            raise ValueError(f"Port inventory does not match prefix {self.prefix}")
        owners = {}
        for port, (layer, package) in expected.items():
            pin, standard, site, buffer = self.ports[port]
            kind, placed_site, _ = self.cells[buffer]
            expected_kind = "IBUF" if port == "clk" else "OBUF"
            if (pin, standard, placed_site, kind) != (package, "LVCMOS33", site, expected_kind):
                raise ValueError(f"Effective pin or buffer differs for {port} ({package})")
            if site in owners:
                raise ValueError(f"Multiple ports use device site {site}")
            owners[site] = layer
        return owners

    def clock_driver(self):
        buffer = self.ports["clk"][3]
        net, _ = self.pins[buffer, "OUT" if self.chip else "O"]
        cell, _ = self.matching_pin(net, "IN", "BUFGCTRL" if self.chip else "BUFG",
                                    "I0" if self.chip else "I")
        return cell, "O"


def openxc7_inventory(data, chip):
    module, = json.loads(data)["modules"].values()
    prefix = "".join(layer for layer in "ABC" if f"{layer.lower()}_out" in module["ports"])
    inventory = Inventory(prefix, chip=chip)
    net_names = {}
    for name, net in module["netnames"].items():
        bits = tuple(net["bits"])
        if bits in net_names:
            raise ValueError(f"Unexpected net alias in fixture export: {name}")
        net_names[bits] = name
        routing = net["attributes"].get("ROUTING", "").strip()
        fields = routing.split(";") if routing else []
        if len(fields) % 3 or len(set(fields[::3])) != len(fields[::3]):
            raise ValueError(f"Malformed ROUTING for {name}")
        inventory.nets[name] = Net(set(fields[::3]), set(filter(None, fields[1::3])))

    for name, cell in module["cells"].items():
        attr = cell["attributes"]
        bel = attr["NEXTPNR_BEL"]
        site = bel.split("/")[0]
        inventory.cells[name] = (attr.get("X_ORIG_TYPE", cell["type"]), site if site in chip.sites else None, bel)
        direction = {"input": "IN", "output": "OUT", "inout": "INOUT"}
        for port, bits in cell["connections"].items():
            if bits:
                inventory.pins[name, port] = (net_names[tuple(bits)], direction[cell["port_directions"][port]])

    for name, port in module["ports"].items():
        pad = module["cells"][name]
        attrs = pad["attributes"]
        pin = attrs["PACKAGE_PIN"]
        site = chip.package_site(pin)
        if inventory.cells[name][:2] != ("PAD", site) or pad["connections"]["PAD"] != port["bits"]:
            raise ValueError(f"PAD does not match package pin {pin} on port {name}")
        net = net_names[tuple(port["bits"])]
        kind, direction, terminal = ("IBUF", "IN", "PAD") if name == "clk" else ("OBUF", "OUT", "OUT")
        buffer, _ = inventory.matching_pin(net, direction, kind, terminal)
        inventory.ports[name] = (pin, attrs["IOSTANDARD"], site, buffer)
    return inventory


def tcl_words(field):
    # The fixture uses scalar names and bus bits. Tcl braces quote the latter.
    return [word.strip("{}") for word in field.split()]


def vivado_inventory(data, part):
    lines = data.decode().splitlines()
    tag, device = lines[0].split("\t")
    if tag != "device":
        raise ValueError("Missing Vivado device header")
    if device != part:
        raise ValueError(f"Vivado export targets {device}, expected {part}")
    inventory = Inventory("")
    for line in lines[1:]:
        kind, name, *fields = line.split("\t")
        if kind == "cell":
            primitive, site, bel, _, _ = fields
            inventory.cells[name] = (primitive, site, f"{site}/{bel}")
        elif kind == "pblock":
            soft, exclude, sites = fields
            inventory.pblocks[name] = (soft == "0" and exclude == "1", set(tcl_words(sites)))
        elif kind == "port":
            pin, standard, site, buffer = fields
            inventory.ports[name] = (pin, standard, site, buffer)
        elif kind == "net":
            _, nodes, pips, _ = fields
            inventory.nets[name] = Net(set(tcl_words(nodes)), set(tcl_words(pips)))
        elif kind == "edge":
            source, destination = fields
            inventory.edges[name] = (source, destination)
        elif kind == "route_site":
            resource, sites = fields
            inventory.route_sites[name, resource] = set(tcl_words(sites))
        elif kind == "site_pip":
            site, = fields
            inventory.site_pips[name] = site
        elif kind == "pin":
            net, direction, nodes = fields
            pin = tuple(name.rsplit("/", 1))
            inventory.pins[pin] = (net, direction)
            inventory.pin_nodes[pin] = set(tcl_words(nodes))
        else:
            raise ValueError(f"Unknown Vivado inventory row: {kind}")
    inventory.prefix = "".join(layer for layer in "ABC" if f"{layer.lower()}_out" in inventory.ports)
    return inventory
