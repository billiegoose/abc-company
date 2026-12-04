"""Audit native crossing evidence and try the fixture's claims against each predecessor."""

import argparse
from collections import defaultdict
from copy import deepcopy
from functools import partial
import hashlib
import json
from pathlib import Path

from openxc7_resources import ChipResources
from physical_inventory import openxc7_inventory, vivado_inventory


def verified_bytes(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"{path}: digest differs from the bound specimen")
    return data


def site_ownership(contract, inventory):
    owners = inventory.io_owners(contract)
    owners[inventory.cells[inventory.clock_driver()[0]][1]] = contract["clocks"]["sys_clk"]["owner"]
    if inventory.chip:
        # The packed LUTs and carry cells in this fixture occupy slices with
        # identifiable layer FFs. Require every occupied slice to be anchored.
        roots = ((layer, f"{spec['instance']}.{register}")
                 for layer, spec in contract["layers"].items()
                 for register in spec["registers"]
                 if "[" not in register)
        roots = [*roots, *(("A", f"u_a.count[{index}]") for index in range(3))]
        placed = [(layer, inventory.register(logical)) for layer, logical in roots]
    else:
        placed = [(name[2].upper(), name) for name in inventory.cells
                  if name.startswith(("u_a/", "u_b/", "u_c/"))]
    for layer, name in placed:
        site = inventory.cells[name][1]
        if owners.setdefault(site, layer) != layer:
            raise ValueError(f"Site {site} contains cells from multiple layers")
    sites = {site for _, site, _ in inventory.cells.values() if site}
    if owners.keys() != sites:
        raise ValueError(f"Unattributed occupied sites: {sorted(sites - owners.keys())}")
    return owners


def reachable(start, edges):
    links = defaultdict(set)
    for source, dest in edges:
        links[source].add(dest)
    seen = set(start)
    pending = list(start)
    while pending:
        for dest in links[pending.pop()] - seen:
            seen.add(dest)
            pending.append(dest)
    return seen


def source_pin(contract, inventory, net):
    if net in contract["clocks"]:
        return inventory.clock_driver()
    return inventory.register(contract["interfaces"][net]["driver"]), "Q"


def verify_crossing(contract, inventory, binding):
    net, layer = binding["net"], binding["consumer"]
    source = source_pin(contract, inventory, net)
    physical = binding["physical_net"]
    if inventory.pins[source] != (physical, "OUT"):
        raise ValueError(f"{net}: physical net does not have its declared driver")
    if net in contract["clocks"]:
        spec = contract["layers"][layer]
        port = "CK" if inventory.chip else "C"
        sinks = {(inventory.register(f"{spec['instance']}.{register}"), port)
                 for register in spec["registers"]}
    else:
        sinks = {(inventory.register(contract["interfaces"][net]["sink_register"]), "D")}

    native_sinks = {inventory.pin_name(pin) for pin in sinks}
    if sorted(binding["sinks"]) != sorted(native_sinks):
        raise ValueError(f"{net}: declared sinks differ from registered sinks of {layer}")
    if any(inventory.pins[pin] != (physical, "IN") for pin in sinks):
        raise ValueError(f"{net}: registered sink is disconnected")

    route = inventory.nets[physical]
    tap = binding["tap_wire"]
    if tap not in route.wires or tap not in reachable(inventory.nodes_at(source), inventory.route_edges(physical)):
        raise ValueError(f"{net}: tap is unreachable from the registered or clock driver")

    branch = []
    for hop in binding["branch"]:
        pip, wire = hop["pip"], hop["wire"]
        if pip not in route.pips or wire not in route.wires:
            raise ValueError(f"{net}: missing routed hop {hop}")
        edge = inventory.edge(pip)
        if edge[1] != wire:
            raise ValueError(f"{net}: PIP does not drive claimed wire {wire}")
        branch.append(edge)
    reached = reachable({tap}, branch)
    sink_nodes = [inventory.nodes_at(pin) for pin in sinks]
    leads_to_sink = reachable(set().union(*sink_nodes), [(dst, src) for src, dst in branch])
    if (not branch or any(not (nodes & reached) for nodes in sink_nodes)
            or any(src not in reached or dst not in leads_to_sink for src, dst in branch)):
        raise ValueError(f"{net}: claimed branch must connect the tap to the registered sinks")


def verify_specimen(contract, manifest, inventory):
    if (manifest["part"] != contract["part"] or manifest["version"] != contract["version"]
            or inventory.prefix != "ABC" or inventory.wire_kind != manifest["wire_kind"]):
        raise ValueError("Specimen device, version or prefix differs from the contract")
    expected = {(net, link["owner"], link["consumer"])
                for net, link in contract["interfaces"].items()}
    expected.update((net, clock["owner"], layer)
                    for net, clock in contract["clocks"].items() for layer in clock["consumers"]
                    if layer != clock["owner"])
    bindings = manifest["bindings"]
    if sorted(expected) != sorted((b["net"], b["owner"], b["consumer"]) for b in bindings):
        raise ValueError("Specimen must cover each declared crossing once")

    owners = site_ownership(contract, inventory)
    claimed = [(site, layer) for layer, sites in manifest["owned_sites"].items() for site in sites]
    if sorted(claimed) != sorted(owners.items()):
        raise ValueError("Occupied site ownership differs from native cells and effective pins")
    for layer in contract["layers"]:
        port = f"{layer.lower()}_out"
        launch = inventory.register(f"{contract['layers'][layer]['instance']}.data_out")
        buffer = inventory.ports[port][3]
        input_pin = buffer, "IN" if inventory.chip else "I"
        if inventory.pins[input_pin][0] != inventory.pins[launch, "Q"][0]:
            raise ValueError(f"{port}: observation buffer is disconnected from its layer")
    for binding in bindings:
        verify_crossing(contract, inventory, binding)
    return reservations(contract, manifest, owners)


def reservations(contract, manifest, owners):
    claims = {}
    starts = {}

    def reserve(claim, start):
        kind, resource = claim[2:]
        if (kind, resource) in claims:
            raise ValueError(f"Resource reserved twice: {kind} {resource}")
        claims[kind, resource] = claim
        starts[kind, resource] = start

    prefix_at = {prefix[-1]: prefix for prefix in contract["prefix_order"]}
    for site, layer in owners.items():
        reserve((layer, None, "site", site), prefix_at[layer])
    for layer, sites in manifest.get("reserved_sites", {}).items():
        for site in sites:
            reserve((layer, None, "site", site), prefix_at[layer])
    taps = set()
    for binding in manifest["bindings"]:
        layer, net = binding["consumer"], binding["net"]
        link = contract["clocks"].get(net) or contract["interfaces"][net]
        start = link["reserve_at_prefix"]
        taps.add((layer, net, "attach", binding["tap_wire"]))
        for sink in binding["sinks"]:
            reserve((layer, net, "sink", sink), start)
        for hop in binding["branch"]:
            reserve((layer, net, manifest["wire_kind"], hop["wire"]), start)
            reserve((layer, net, "pip", hop["pip"]), start)
    if any((manifest["wire_kind"], tap) in claims for _, _, _, tap in taps):
        raise ValueError("A branch reserves a wire used as an attachment")
    return claims, starts, taps


def claim_failure(claim, active_layer, occupied, reserved, taps):
    layer, _, kind, resource = claim
    if layer != active_layer:
        return f"transition adds {active_layer}, not {layer}"
    if kind == "attach":
        if claim not in taps:
            return "tap is unavailable in the frozen parent"
        return None
    key = kind, resource
    if key in occupied:
        return "resource is occupied by the frozen parent"
    if key in reserved and reserved[key] != claim:
        return "resource is reserved for another claim"
    if key not in reserved:
        return "resource is outside the candidate projection"
    return None


def frozen_taps(contract, manifest, parents, parent_prefix, layer):
    accepted, missing = set(), []
    for binding in manifest["bindings"]:
        if binding["consumer"] != layer:
            continue
        logical, tap = binding["net"], binding["tap_wire"]
        link = contract["clocks"].get(logical) or contract["interfaces"][logical]
        origins = dict.fromkeys((link["reserve_at_prefix"], parent_prefix))
        for prefix in origins:
            parent = parents[prefix]
            driver = source_pin(contract, parent, logical)
            net, _ = parent.pins[driver]
            if tap not in parent.nets[net].wires:
                missing.append(f"{logical} tap {tap} is missing from frozen {prefix}")
                break
            if tap not in reachable(parent.nodes_at(driver), parent.route_edges(net)):
                missing.append(f"{logical} tap {tap} is disconnected in frozen {prefix}")
                break
        else:
            accepted.add((layer, logical, "attach", tap))
    return accepted, missing


def audit_transition(contract, manifest, parents, projection, transition, extra_claims=()):
    parent_prefix, layer = transition[:-1], transition[-1]
    occupied = parents[parent_prefix].occupied
    reserved, starts, proposed_taps = projection
    taps, missing = frozen_taps(contract, manifest, parents, parent_prefix, layer)
    route = min(key for key in occupied if key[0] == "pip")
    unused = min(key for key, claim in reserved.items()
                 if parent_prefix.startswith(starts[key]) and key not in occupied
                 and claim[0] != layer and key[0] in ("site", "pip"))
    for resource, reason in [(route, "occupied by the frozen parent"), (unused, "reserved for another claim")]:
        denied = claim_failure((layer, None, *resource), layer, occupied, reserved, taps)
        if reason not in (denied or ""):
            raise ValueError(f"{transition}: expected rejection at {resource}")
        print(f"{transition} negative control: {resource[0]} {resource[1]}: {denied}")

    claims = [claim for claim in (*reserved.values(), *sorted(proposed_taps)) if claim[0] == layer]
    issues = list(missing)
    for claim in (*claims, *extra_claims):
        reason = claim_failure(claim, layer, occupied, reserved, taps)
        if reason:
            issues.append(f"{claim[2]} {claim[3]}: {reason}")
    return issues


def negative_specimens(contract, manifest, inventory):
    index = next(i for i, binding in enumerate(manifest["bindings"]) if binding["net"] == "AB")
    wrong = deepcopy(manifest)
    buffer = inventory.ports["a_out"][3]
    wrong["bindings"][index]["sinks"] = [inventory.pin_name((buffer, "IN" if inventory.chip else "I"))]
    swapped = deepcopy(manifest)
    for layer, other in [("A", "B"), ("B", "A")]:
        sites = swapped["owned_sites"][layer]
        port_site = inventory.ports[f"{layer.lower()}_out"][2]
        sites[sites.index(port_site)] = inventory.ports[f"{other.lower()}_out"][2]
    disconnected = deepcopy(manifest)
    branch = disconnected["bindings"][index]["branch"]
    branch.pop(len(branch) // 2)
    for bad, expected in [(wrong, "registered sinks"), (swapped, "site ownership"),
                          (disconnected, "must connect the tap")]:
        try:
            verify_specimen(contract, bad, inventory)
        except ValueError as error:
            if expected in str(error):
                print(f"Rejected mutated specimen: {error}")
                continue
            raise
        raise ValueError(f"Accepted mutated specimen that should fail {expected}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=["openxc7", "vivado"])
    parser.add_argument("--routed", required=True, type=Path, help="ABC routed.json or physical.tsv")
    parser.add_argument("--parents", nargs=2, type=Path, metavar=("A", "AB"))
    parser.add_argument("--transition", choices=["AB", "ABC"])
    parser.add_argument("--claim", nargs=4, action="append", default=[],
                        metavar=("LAYER", "NET", "KIND", "RESOURCE"))
    parser.add_argument("--chipdb", type=Path)
    parser.add_argument("--constids", type=Path)
    args = parser.parse_args()
    if (args.transition or args.claim) and not args.parents:
        parser.error("--transition and --claim require --parents")
    if args.claim and not args.transition:
        parser.error("--claim requires --transition")

    fixture = Path(__file__).parent
    manifest = json.loads((fixture / f"reservations-{args.backend}.json").read_text())
    contract = json.loads((fixture / "ownership.example.json").read_text())
    if manifest["backend"] != args.backend:
        raise ValueError("Specimen backend differs from the command")
    if args.backend == "openxc7":
        if not args.chipdb or not args.constids:
            parser.error("OpenXC7 requires --chipdb and --constids")
        constids = verified_bytes(args.constids, manifest["constids_sha256"]).decode()
        chip = ChipResources(args.chipdb, constids, manifest["chipdb_sha256"])
        load = partial(openxc7_inventory, chip=chip)
    else:
        load = partial(vivado_inventory, part=contract["part"])
    inventory = load(verified_bytes(args.routed, manifest["reference_sha256"]))
    projection = verify_specimen(contract, manifest, inventory)
    negative_specimens(contract, manifest, inventory)
    print(f"{args.backend}: verified ABC site owners and registered branch paths")
    if not args.parents:
        return

    parents = {}
    for prefix, path in zip(("A", "AB"), args.parents, strict=True):
        parent = load(verified_bytes(path, manifest["parent_export_sha256"][prefix]))
        if parent.prefix != prefix:
            raise ValueError(f"Expected {prefix} parent, got {parent.prefix}")
        parent.io_owners(contract)
        parents[prefix] = parent
    extra = [(layer, None if net == "-" else net, kind, value) for layer, net, kind, value in args.claim]
    for transition in ([args.transition] if args.transition else ["AB", "ABC"]):
        issues = audit_transition(contract, manifest, parents, projection, transition, extra)
        for issue in issues:
            print(f"{transition}: {issue}")
        print(f"{transition}: ineligible for strict admission. "
              "Missing a bound parent manifest with configuration and complete constraints.")
    return 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (KeyError, ValueError) as error:
        raise SystemExit(str(error)) from error
