#!/usr/bin/env python3
"""Reopen Xilinx reporting JSON and probe a locked, fixture-specific packed splice."""

import argparse
from collections import defaultdict
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

from openxc7_resources import ChipResources

FIXTURE = Path(__file__).resolve().parent
BOUNDARY_NETS = ("u_a.clk", "$PACKER_GND_NET", "$PACKER_VCC_NET")
LOCKED = "5"


def module(data):
    top, = data["modules"].values()
    return top


def triplets(net):
    fields = net["attributes"].get("ROUTING", "").strip().split(";")
    if fields == [""]:
        return []
    return list(zip(fields[::3], fields[1::3], fields[2::3], strict=True))


def restore_names(top, chip, *, lock=False):
    for cell in top["cells"].values():
        attrs = cell["attributes"]
        bel = attrs["NEXTPNR_BEL"]
        if bel.split("/")[0] in chip.sites:
            tile, row = chip.bel(bel)
            attrs["NEXTPNR_BEL"] = f"{chip.tile_name(tile)}/{chip.name(row)}"
        elif bel.split("/")[0] not in chip.tiles:
            raise ValueError(f"Unknown BEL {bel}")
        if lock:
            attrs["BEL_STRENGTH"] = f"{int(LOCKED):032b}"
    for net in top["netnames"].values():
        entries = []
        for wire, pip, strength in triplets(net):
            if wire.startswith("SITEWIRE/"):
                _, site, _ = wire.split("/")
                tile, _ = chip.sites[site]
                native, = (f"{chip.tile_name(tile)}/{name}"
                           for idx, name in enumerate(chip.tile_wires(tile))
                           if chip.wire_name(tile, idx) == wire)
                wire = native
            entries.extend((wire, pip, LOCKED if lock else strength))
        if entries:
            net["attributes"]["ROUTING"] = ";".join(entries)
        else:
            net["attributes"].pop("ROUTING", None)


def omit_clock_root(top):
    # Diagnostic control for route_clocks() binding the root unconditionally.
    net = top["netnames"]["u_a.clk"]
    surviving = [entry for entry in triplets(net) if entry[1]]
    if len(triplets(net)) - len(surviving) != 1:
        raise ValueError("Expected exactly one serialized BUFG root wire")
    net["attributes"]["ROUTING"] = ";".join(field for entry in surviving for field in entry)


def splice(parent, donor, layer, chip, *, donor_plan=None):
    """Take only the new output cone, ending at the data, clock and constant nets."""
    previous = chr(ord(layer) - 1)
    output = f"{layer}_out"
    boundaries = (*BOUNDARY_NETS, f"u_{previous}.data_out")
    bit_map = {donor["netnames"][name]["bits"][0]: parent["netnames"][name]["bits"][0]
               for name in boundaries}
    drivers = {}
    for name, cell in donor["cells"].items():
        for pin, bits in cell["connections"].items():
            if bits and cell["port_directions"][pin] == "output":
                bit, = bits
                if bit in drivers:
                    raise ValueError(f"Multiple drivers for bit {bit}")
                drivers[bit] = name

    added = {}

    def visit(name):
        if name in added:
            return
        cell = donor["cells"][name]
        added[name] = deepcopy(cell)
        for pin, bits in cell["connections"].items():
            if bits and cell["port_directions"][pin] != "output":
                bit, = bits
                if bit not in bit_map:
                    visit(drivers[bit])

    visit(output)  # The output PAD is a sink in the packed fixture.
    if len(added) != 5 or output in parent["ports"]:
        raise ValueError(f"Unexpected packed output cone for {output}: {sorted(added)}")
    donor_plan = donor_plan or {}
    if donor_plan.keys() - {"bels"}:
        raise ValueError("Unrecognized donor planning field")
    donor_bels = donor_plan.get("bels", {})
    if donor_bels:
        added_bels = {cell["attributes"]["NEXTPNR_BEL"] for cell in added.values()}
        if not donor_bels.keys() <= added_bels:
            raise ValueError("Donor BEL overrides must refer to cells in the added layer")
        for cell in added.values():
            attrs = cell["attributes"]
            attrs["NEXTPNR_BEL"] = donor_bels.get(attrs["NEXTPNR_BEL"], attrs["NEXTPNR_BEL"])
        if len({cell["attributes"]["NEXTPNR_BEL"] for cell in added.values()}) != len(added):
            raise ValueError("Multiple new cells claim the same BEL")
    next_bit = max(bit for net in parent["netnames"].values() for bit in net["bits"]) + 1
    for name, net in donor["netnames"].items():
        bit, = net["bits"]
        if bit in bit_map or drivers.get(bit) not in added:
            continue
        if name in parent["netnames"]:
            raise ValueError(f"New net {name} collides with its predecessor")
        bit_map[bit] = next_bit
        parent["netnames"][name] = {**deepcopy(net), "bits": [next_bit]}
        parent["netnames"][name]["attributes"].pop("ROUTING", None)
        next_bit += 1
    sites = {chip.bel_site(cell["attributes"]["NEXTPNR_BEL"]) for cell in parent["cells"].values()} - {None}
    for name, cell in added.items():
        bel = cell["attributes"]["NEXTPNR_BEL"]
        if name in parent["cells"]:
            raise ValueError(f"New cell {name} conflicts with a predecessor cell name")
        if chip.bel_site(bel) in sites:
            raise ValueError(f"New cell {name} claims the predecessor site at {bel}")
        cell["connections"] = {pin: [bit_map[bit] for bit in bits]
                               for pin, bits in cell["connections"].items()}
        parent["cells"][name] = cell
    port = donor["ports"][output]
    parent["ports"][output] = {**port, "bits": [bit_map[bit] for bit in port["bits"]]}
    # Keep the packed/placed settings and explicitly rerun routing.
    parent["settings"].pop("route", None)


def pin_sets(top):
    result = defaultdict(set)
    for name, cell in top["cells"].items():
        for pin, bits in cell["connections"].items():
            if bits:
                bit, = bits
                result[bit].add(f"{name}.{pin}")
    return result


def compare(parent, candidate, chip):
    """Compare actual cell configuration, old exact route trees and endpoint changes."""
    parent, candidate = deepcopy(parent), deepcopy(candidate)
    for top in (parent, candidate):
        restore_names(top, chip)
    changes = {"cells": {}, "ports": {}, "routes": {}, "new_cells_in_parent_sites": {}}
    old_pins, new_pins = map(pin_sets, (parent, candidate))
    before_names, after_names = (
        {net["bits"][0]: name for name, net in top["netnames"].items()}
        for top in (parent, candidate)
    )
    before, after = parent["cells"], candidate["cells"]
    sites = {chip.bel_site(cell["attributes"]["NEXTPNR_BEL"]) for cell in before.values()} - {None}
    for name, cell in before.items():
        other = after.get(name, {})
        fields = [key for key in ("type", "parameters", "port_directions")
                  if cell.get(key) != other.get(key)]
        old_connections, new_connections = (
            {pin: [names[bit] for bit in bits] for pin, bits in entry.get("connections", {}).items()}
            for entry, names in ((cell, before_names), (other, after_names))
        )
        if old_connections != new_connections:
            fields.append("connections")
        if cell["attributes"]["NEXTPNR_BEL"] != other.get("attributes", {}).get("NEXTPNR_BEL"):
            fields.append("NEXTPNR_BEL")
        # Lock strength is recorded by placement, while all other exported
        # attributes can carry packed pin mappings or pad configuration.
        old_attrs, new_attrs = (
            {key: value for key, value in entry.get("attributes", {}).items()
             if key not in ("NEXTPNR_BEL", "BEL_STRENGTH")}
            for entry in (cell, other)
        )
        if old_attrs != new_attrs:
            fields.append("attributes")
        if fields:
            changes["cells"][name] = fields
    for name in after.keys() - before.keys():
        bel = after[name]["attributes"]["NEXTPNR_BEL"]
        if chip.bel_site(bel) in sites:
            changes["new_cells_in_parent_sites"][name] = bel
    for name, port in parent["ports"].items():
        other = candidate["ports"].get(name, {})
        if (port["direction"] != other.get("direction") or
                [before_names[bit] for bit in port["bits"]] !=
                [after_names[bit] for bit in other.get("bits", [])]):
            changes["ports"][name] = candidate["ports"].get(name)
    for name, net in parent["netnames"].items():
        other = candidate["netnames"].get(name)
        old_bit, = net["bits"]
        new_bit, = other["bits"] if other else (None,)
        prior = {(wire, pip) for wire, pip, _ in triplets(net)}
        current = {(wire, pip) for wire, pip, _ in triplets(other)} if other else set()
        diff = {"removed_bindings": sorted(prior - current), "added_bindings": sorted(current - prior),
                "removed_pins": sorted(old_pins[old_bit] - new_pins[new_bit]),
                "added_pins": sorted(new_pins[new_bit] - old_pins[old_bit])}
        if other is None or any(diff.values()):
            changes["routes"][name] = {"present": other is not None, **diff}
    return changes


def preserves_parent(changes, layer=None):
    if changes["cells"] or changes["ports"] or changes["new_cells_in_parent_sites"]:
        return False
    extensions = (*BOUNDARY_NETS, f"u_{chr(ord(layer) - 1)}.data_out") if layer else ()
    return all(name in extensions and route["present"] and not route["removed_bindings"]
               and not route["removed_pins"] for name, route in changes["routes"].items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("reopen", "continue", "extend", "compare"))
    parser.add_argument("parent", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--layer", choices=("b", "c"))
    parser.add_argument("--donor-plan", type=Path, help="planned BELs for new layers")
    parser.add_argument("--omit-clock-root", action="store_true", help="diagnostic control only")
    parser.add_argument("--require-preservation", action="store_true",
                        help="reject loss of predecessor bindings or extension of a private net")
    parser.add_argument("--chipdb", type=Path, required=True)
    parser.add_argument("--constids", type=Path, required=True)
    args = parser.parse_args()
    if args.mode in ("extend", "compare") and not args.candidate:
        parser.error(f"{args.mode} requires --candidate")
    if args.mode == "extend" and not args.layer:
        parser.error("extend requires --layer")
    if args.omit_clock_root and args.mode != "extend":
        parser.error("--omit-clock-root requires extend")
    if args.require_preservation and args.mode != "compare":
        parser.error("--require-preservation requires compare")
    if args.donor_plan and args.mode != "extend":
        parser.error("--donor-plan requires extend")
    pin = json.loads((FIXTURE / "reservations-openxc7.json").read_text())
    constids = args.constids.read_bytes()
    if sha256(constids).hexdigest() != pin["constids_sha256"]:
        raise ValueError("Constids differ from the pinned fixture")
    chip = ChipResources(args.chipdb, constids.decode(), pin["chipdb_sha256"])
    parent_bytes = args.parent.read_bytes()
    parent = json.loads(parent_bytes)
    top = module(parent)
    if args.mode == "compare":
        candidate_bytes = args.candidate.read_bytes()
        result = compare(top, module(json.loads(candidate_bytes)), chip)
        result["input_sha256"] = {"parent": sha256(parent_bytes).hexdigest(),
                                  "candidate": sha256(candidate_bytes).hexdigest()}
    else:
        if args.mode == "extend":
            donor_plan = json.loads(args.donor_plan.read_text()).get(args.layer) if args.donor_plan else None
            splice(top, module(json.loads(args.candidate.read_bytes())), args.layer, chip, donor_plan=donor_plan)
        if args.mode == "continue":
            top["settings"].pop("route", None)
        restore_names(top, chip, lock=args.mode != "reopen")
        if args.omit_clock_root:
            omit_clock_root(top)
        result = parent
    with args.output.open("x") as stream:
        print(json.dumps(result, indent=2, sort_keys=True), file=stream)
    if args.require_preservation and not preserves_parent(result, args.layer):
        parser.exit(1, f"Predecessor bindings failed preservation checks: {args.output}\n")


if __name__ == "__main__":
    main()
