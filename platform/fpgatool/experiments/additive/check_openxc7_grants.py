"""Derive fixture grants from a planning run and verify an independent replay."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from attachment_audit import frozen_taps, reachable, reservations, source_pin, verified_extensions
from locked_openxc7 import compare, module, preserves_parent, restore_names, splice
from openxc7_resources import ChipResources
from physical_inventory import openxc7_inventory
from transition_audit import placement_issues, routing_issues, stable_cells

FIXTURE = Path(__file__).parent
STAGES = {"A": "full-a", "AB": "add-ab", "ABC": "add-abc"}


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def branch(parent, candidate, net):
    pips = sorted(candidate.nets[net].pips - parent.nets[net].pips)
    edges = {candidate.edge(pip): pip for pip in pips}
    roots = {src for src, _ in edges} - {dst for _, dst in edges}
    if len(edges) != len(pips) or len(roots) != 1:
        raise ValueError(f"{net}: expected one unambiguous attachment root")
    root, = roots
    return root, [{"wire": dst, "pip": pip} for (_, dst), pip in sorted(edges.items())]


def pins_added(parent, candidate, net):
    return {pin for pin, connection in candidate.pins.items()
            if connection == (net, "IN") and pin not in parent.pins}


def ties(parent, candidate, layer, spec):
    result = {}
    for value, pin in (("GND", "SR"), ("VCC", "CE")):
        net = f"$PACKER_{value}_NET"
        root, branch_pips = branch(parent, candidate, net)
        sinks = pins_added(parent, candidate, net)
        registers = {(candidate.register(f"{spec['instance']}.{name}"), pin) for name in spec["registers"]}
        if sinks != registers or not root.endswith(f"/{value}_WIRE") or ("wire", root) in parent.occupied:
            raise ValueError(f"{layer} {net}: unexpected constant endpoints")
        edges = [candidate.edge(hop["pip"]) for hop in branch_pips]
        end = set().union(*(candidate.nodes_at(sink) for sink in sinks))
        if (not end <= reachable({root}, edges)
                or not {dst for _, dst in edges} <= reachable(end, [(dst, src) for src, dst in edges])):
            raise ValueError(f"{layer} {net}: path does not terminate at the new register ties")
        wires = {root} | {hop["wire"] for hop in branch_pips}
        if wires != candidate.nets[net].wires - parent.nets[net].wires:
            raise ValueError(f"{layer} {net}: unaccounted constant resources")
        result[net] = {
            "root": root, "branch": branch_pips, "sinks": sorted(candidate.pin_name(pin) for pin in sinks),
        }
    return result


def read_design(attempt, prefix, chip, contract):
    directory = attempt / STAGES[prefix]
    design = openxc7_inventory((directory / "routed.json").read_bytes(), chip)
    if design.prefix != prefix:
        raise ValueError(f"Expected {prefix} inventory, got {design.prefix}")
    design.io_owners(contract)
    return design


def verify_input(attempt, prefix, chip):
    parent = attempt / STAGES[prefix[:-1]] / "checkpoint.json"
    donor = attempt / f"full-{prefix.lower()}" / "checkpoint.json"
    expected = json.loads(parent.read_bytes())
    packed = module(expected)
    layer = prefix[-1].lower()
    rules = attempt / "donor-plan.json"
    plan = json.loads(rules.read_text()).get(layer) if rules.is_file() else None
    splice(packed, module(json.loads(donor.read_bytes())), layer, chip, donor_plan=plan)
    restore_names(packed, chip, lock=True)
    actual = json.loads((attempt / STAGES[prefix] / "input.json").read_bytes())
    if expected != actual:
        raise ValueError(f"{prefix} did not consume its immediate locked checkpoint")


def derive(attempt, chip, contract):
    designs = {prefix: read_design(attempt, prefix, chip, contract) for prefix in STAGES}
    manifest = {"wire_kind": "wire", "reserved_sites": {}, "bindings": [], "ties": {}}
    a = designs["A"]
    for prefix in ("AB", "ABC"):
        verify_input(attempt, prefix, chip)
        layer = prefix[-1]
        old, new = designs[prefix[:-1]], designs[prefix]
        for logical in (prefix[-2:], "sys_clk"):
            driver = source_pin(contract, new, logical)
            net, _ = new.pins[driver]
            root, hops = branch(old, new, net)
            manifest["bindings"].append({
                "net": logical, "consumer": layer, "physical_net": net, "tap_wire": root, "branch": hops,
                "sinks": sorted(new.pin_name(pin) for pin in pins_added(old, new, net)),
            })
        manifest["reserved_sites"][layer] = sorted({site for cell, (_, site, _) in new.cells.items()
                                                    if site and cell not in old.cells})
        manifest["ties"][layer] = ties(old, new, layer, contract["layers"][layer])
    manifest["parent_sha256"] = digest(attempt / STAGES["A"] / "checkpoint.json")
    reserved, _ = reservations(contract, manifest)
    if a.occupied & reserved.keys():
        raise ValueError("The standalone A checkpoint occupies a future reservation")
    for layer, nets in manifest["ties"].items():
        for net, data in nets.items():
            resources = {("wire", data["root"])} | {("sink", sink) for sink in data["sinks"]}
            resources.update(("wire", hop["wire"]) for hop in data["branch"])
            resources.update(("pip", hop["pip"]) for hop in data["branch"])
            for kind, name in sorted(resources):
                if (kind, name) in reserved or (kind, name) in a.occupied:
                    raise ValueError(f"{layer} constant route collides at {kind} {name}")
                reserved[kind, name] = layer, net, kind, name

    for prefix in ("AB", "ABC"):
        layer = prefix[-1]
        old, new = designs[prefix[:-1]], designs[prefix]
        taps, issues = frozen_taps(contract, manifest, designs, prefix[:-1], layer)
        extensions, verified, _, failures = verified_extensions(contract, manifest, old, new, layer, reserved, taps)
        if issues or failures or len(verified) != 2:
            raise ValueError("Unverified registered attachment: " + "; ".join(issues + failures))
        for net in manifest["ties"][layer]:
            extensions[net].update(resource for resource, claim in reserved.items() if claim[:2] == (layer, net))
        prior_cells, next_cells = (stable_cells(contract, inventory) for inventory in (old, new))
        issues = list(placement_issues(old, new, prior_cells, next_cells, layer, old.occupied, reserved))
        issues.extend(routing_issues(old, new, prior_cells, next_cells, layer, reserved, extensions))
        if issues:
            raise ValueError(f"{prefix} resource ownership: " + "; ".join(issues))
        old_stage, new_stage = (attempt / STAGES[key] for key in (prefix[:-1], prefix))
        for export in ("checkpoint.json", "routed.json"):
            before, after = (module(json.loads((stage / export).read_bytes())) for stage in (old_stage, new_stage))
            if not preserves_parent(compare(before, after, chip), layer.lower()):
                raise ValueError(f"{prefix} modifies its predecessor in {export}")
    return manifest


def qualification(attempt, references, plan):
    import acceptance

    frame_audit = json.loads((attempt / "frame-audit.json").read_text())
    identities = {}
    verdicts = {}
    for prefix, stage in STAGES.items():
        directory = attempt / stage
        bitstream = directory / "output.bit"
        if digest(bitstream) != frame_audit["bitstream_sha256"][stage]:
            raise ValueError(f"{prefix} packed artifact differs from the frame audit")
        mapped = json.loads((references / prefix.lower() / "mapped.json").read_bytes())["modules"][prefix.lower()]
        route = json.loads((directory / "routed.json").read_bytes())
        timing = json.loads((directory / "timing.json").read_bytes())
        transcript = (directory / "route.log").read_text()
        acceptance.check_device(bitstream, "xc7a35tcpg236-1")
        acceptance.check_setup(timing, {"clk": 100}, acceptance.generic_clock_resolver(mapped))
        verdict = acceptance.check_route(timing, transcript, route)
        verdict["sequential_clock_coverage"] = acceptance.check_sequential_coverage(mapped, timing, transcript)
        verdict["mapped_resources"] = acceptance.check_basys3_resources(mapped)
        verdicts[prefix] = verdict
        identities[prefix] = {name: digest(directory / name)
                              for name in ("checkpoint.json", "routed.json", "routed.fasm", "timing.json",
                                           "route.log", "output.bit", "readback.frames")}
    passed = frame_audit["modeled_frame_preservation"]
    return {"strict_software_admission": "passed" if passed else "rejected",
            "verified_grants": True, "modeled_frame_preservation": passed, "grants_sha256": digest(plan),
            "frame_audit_sha256": digest(attempt / "frame-audit.json"), "artifacts": identities, "timing": verdicts}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=Path)
    parser.add_argument("--chipdb", type=Path, required=True)
    parser.add_argument("--constids", type=Path, required=True)
    parser.add_argument("--plan", type=Path, help="compare with grants produced before this attempt")
    parser.add_argument("--references", type=Path, help="mapped references for strict timing qualification")
    args = parser.parse_args()
    if args.references and not args.plan:
        parser.error("--references requires --plan")
    contract = json.loads((FIXTURE / "ownership.example.json").read_text())
    database = json.loads((FIXTURE / "reservations-openxc7.json").read_text())
    if digest(args.constids) != database["constids_sha256"]:
        parser.error("Constids differ from the pinned fixture")
    chip = ChipResources(args.chipdb, args.constids.read_text(), database["chipdb_sha256"])
    try:
        planned = derive(args.attempt, chip, contract)
        if args.plan and json.loads(args.plan.read_text()) != planned:
            raise ValueError("Actual grants differ from the predeclared plan")
        if args.references:
            planned = qualification(args.attempt, args.references, args.plan)
    except (KeyError, ValueError) as error:
        parser.exit(1, f"{error}\n")
    print(json.dumps(planned, indent=2, sort_keys=True))
    return int(planned.get("strict_software_admission") == "rejected")


if __name__ == "__main__":
    main()
