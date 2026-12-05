"""Audit native crossing evidence and try the fixture's claims against each predecessor."""

import argparse
from copy import deepcopy
from functools import partial
import hashlib
import json
from pathlib import Path

from attachment_audit import frozen_taps, reservations, verified_extensions, verify_crossing
from openxc7_resources import ChipResources
from physical_inventory import openxc7_inventory, vivado_inventory
from transition_audit import (
    placement_issues, protected_routing_sites, routing_issues, site_cells, stable_cells,
    unattributed_vivado_routes,
)


def verified_bytes(path, digest):
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"{path}: digest differs from the bound specimen")
    return data


def site_ownership(contract, inventory):
    inventory.io_owners(contract)
    owners = {}
    for site, layers in site_cells(inventory, stable_cells(contract, inventory)).items():
        if len(layers) != 1:
            raise ValueError(f"Site {site} contains cells from multiple layers")
        owners[site], = layers
    sites = {site for _, site, _ in inventory.cells.values() if site}
    if owners.keys() != sites:
        raise ValueError(f"Unattributed occupied sites: {sorted(sites - owners.keys())}")
    return owners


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
    verify_spare_sites(contract, manifest, inventory, owners)
    for layer in contract["layers"]:
        port = f"{layer.lower()}_out"
        launch = inventory.register(f"{contract['layers'][layer]['instance']}.data_out")
        buffer = inventory.ports[port][3]
        input_pin = buffer, "IN" if inventory.chip else "I"
        if inventory.pins[input_pin][0] != inventory.pins[launch, "Q"][0]:
            raise ValueError(f"{port}: observation buffer is disconnected from its layer")
    for binding in bindings:
        verify_crossing(contract, inventory, binding)
    return reservations(contract, manifest)


def verify_spare_sites(contract, manifest, inventory, owners):
    spare_sites = manifest.get("reserved_sites", {})
    for layer in contract["layers"]:
        spare = set(spare_sites.get(layer, []))
        if spare & owners.keys():
            raise ValueError(f"{layer}: spare reservation overlaps an occupied site")
        if inventory.chip:
            unknown = spare - inventory.chip.sites.keys()
            if unknown:
                raise ValueError(f"{layer}: unknown device sites {sorted(unknown)}")
        else:
            name = f"owned_{layer.lower()}"
            hard, sites = inventory.pblocks.get(name, (False, set()))
            occupied = {site for site, owner in owners.items() if owner == layer and site.startswith("SLICE_")}
            expected = occupied | spare
            if not hard or sites != expected:
                raise ValueError(f"{layer}: hard Pblock membership differs. "
                                 f"Missing {sorted(expected - sites)}, extra {sorted(sites - expected)}")


def claim_failure(claim, active_layer, occupied, reserved, taps, candidate):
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
    if key not in candidate:
        return "resource is outside the actual candidate"
    return None


def audit_transition(contract, manifest, sequence, projection, transition, extra_claims=()):
    parent_prefix, layer = transition[:-1], transition[-1]
    parent, candidate = sequence[parent_prefix], sequence[transition]
    occupied = parent.occupied
    candidate_resources = candidate.occupied
    reserved, starts = projection
    active_reservations = {key: claim for key, claim in reserved.items()
                           if transition.startswith(starts[key])}
    taps, missing = frozen_taps(contract, manifest, sequence, parent_prefix, layer)
    route = min(key for key in occupied if key[0] == "pip")
    unused = min(key for key, claim in reserved.items()
                 if parent_prefix.startswith(starts[key]) and key not in occupied
                 and claim[0] != layer and key[0] in ("site", "pip"))
    for resource, reason in [(route, "occupied by the frozen parent"), (unused, "reserved for another claim")]:
        denied = claim_failure((layer, None, *resource), layer, occupied, reserved, taps, candidate_resources)
        if reason not in (denied or ""):
            raise ValueError(f"{transition}: expected rejection at {resource}")
        print(f"{transition} negative control: {resource[0]} {resource[1]}: {denied}")

    extensions, verified_taps, verified_claims, issues = verified_extensions(
        contract, manifest, parent, candidate, layer, active_reservations, taps)
    issues = missing + issues
    old_cells, new_cells = (stable_cells(contract, design) for design in (parent, candidate))
    issues.extend(placement_issues(parent, candidate, old_cells, new_cells, layer, occupied, active_reservations))
    unattributed = {} if parent.chip else unattributed_vivado_routes(parent, candidate)
    issues.extend(f"{name}: physical ownership unverified for a duplicated route listing without sink fabric nodes"
                  for name in unattributed)
    issues.extend(routing_issues(parent, candidate, old_cells, new_cells, layer, active_reservations, extensions,
                                 unattributed=unattributed))
    protected_sites = protected_routing_sites(occupied, active_reservations, layer)
    for claim in extra_claims:
        reason = claim_failure(claim, layer, occupied, active_reservations, verified_taps, candidate_resources)
        if not reason and claim not in verified_claims:
            sites = candidate.routing_sites(*claim[2:]) & protected_sites
            if sites:
                reason = f"requires a verified attachment at protected sites {', '.join(sorted(sites))}"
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
    invalid_site = deepcopy(manifest)
    invalid_site.setdefault("reserved_sites", {}).setdefault("B", []).append("NONEXISTENT_SITE")
    reservation_error = "unknown device sites" if inventory.chip else "hard Pblock membership"
    for bad, expected in [(wrong, "registered sinks"), (swapped, "site ownership"),
                          (disconnected, "must connect the tap"), (invalid_site, reservation_error)]:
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
    parser.add_argument("--sequence", nargs=3, type=Path, metavar=("A", "AB", "ABC"),
                        help="actual implementation exports for both transitions")
    parser.add_argument("--transition", choices=["AB", "ABC"])
    parser.add_argument("--claim", nargs=4, action="append", default=[],
                        metavar=("LAYER", "NET", "KIND", "RESOURCE"))
    parser.add_argument("--chipdb", type=Path)
    parser.add_argument("--constids", type=Path)
    args = parser.parse_args()
    if (args.transition or args.claim) and not args.sequence:
        parser.error("--transition and --claim require --sequence")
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
    if not args.sequence:
        return

    sequence = {}
    for prefix, path in zip(contract["prefix_order"], args.sequence, strict=True):
        design = load(verified_bytes(path, manifest["sequence_export_sha256"][prefix]))
        if design.prefix != prefix:
            raise ValueError(f"Expected {prefix} implementation, got {design.prefix}")
        design.io_owners(contract)
        sequence[prefix] = design
    extra = [(layer, None if net == "-" else net, kind, value) for layer, net, kind, value in args.claim]
    for transition in ([args.transition] if args.transition else ["AB", "ABC"]):
        issues = audit_transition(contract, manifest, sequence, projection, transition, extra)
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
