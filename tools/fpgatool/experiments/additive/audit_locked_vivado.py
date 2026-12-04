#!/usr/bin/env python3
"""Audit the locked Vivado experiments using native physical exports."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from attachment_audit import frozen_taps, reservations, verified_extensions
from physical_inventory import vivado_inventory
from transition_audit import placement_issues, routing_issues, unattributed_vivado_routes

FIXTURE = Path(__file__).resolve().parent
REGISTER_ALIASES = {
    f"u_{layer}.{register}": f"{layer}_{native}"
    for layer in ("b", "c")
    for register, native in (("sampled", "capture"), ("data_out", "launch"))
}


def load_inventory(data, part):
    inventory = vivado_inventory(data, part)
    for logical, cell in REGISTER_ALIASES.items():
        if cell not in inventory.cells:
            continue
        hierarchical = logical.replace(".", "/") + "_reg"
        if hierarchical in inventory.cells:
            raise ValueError(f"Ambiguous native register for {logical}")
        inventory.register_overrides[logical] = cell
    return inventory


def audit_attachments(contract, schedule, parents, candidate):
    parent_prefix, layer = candidate.prefix[:-1], candidate.prefix[-1]
    parent = parents[parent_prefix]
    aliases = {logical.replace(".", "/") + "_reg": actual
               for logical, actual in candidate.register_overrides.items()}
    # Translate the specimen’s declared endpoints to the direct-edit cell
    # names. An undeclared or wrong pin still fails the registered sink check.
    bindings = []
    for binding in schedule["bindings"]:
        sinks = []
        for sink in binding["sinks"]:
            cell, pin = sink.rsplit("/", 1)
            sinks.append(f"{aliases.get(cell, cell)}/{pin}")
        bindings.append({**binding, "sinks": sinks})
    schedule = {**schedule, "bindings": bindings}
    claims, starts = reservations(contract, schedule)
    active = {key: claim for key, claim in claims.items() if candidate.prefix.startswith(starts[key])}
    taps, unbound = frozen_taps(contract, schedule, parents, parent_prefix, layer)
    extensions, verified, _, issues = verified_extensions(
        contract, schedule, parent, candidate, layer, active, taps)
    return active, extensions, {"unbound_taps": unbound, "unverified_branches": issues,
                                "verified_attachments": sorted(verified)}


def configuration(path):
    return dict(row.split("\t", 1) for row in path.read_text().splitlines())


def describe_paths(before, after):
    return {
        name: {"pips_removed": sorted(route.pips - after.nets[name].pips),
               "pips_added": sorted(after.nets[name].pips - route.pips)}
        for name, route in before.nets.items()
        if name in after.nets and route.pips != after.nets[name].pips
    }


def audit(attempt, mode, prefix):
    contract = json.loads((FIXTURE / "ownership.example.json").read_text())
    schedule = json.loads((FIXTURE / "reservations-vivado.json").read_text())
    layer = prefix[-1].upper()
    directory = attempt / f"{mode}-{prefix}"
    combined = directory / "combined"
    parent_path, milliseconds, status, message = (directory / "result.tsv").read_text().rstrip("\n").split("\t")
    parent = (directory / "physical.tsv").read_bytes()
    report = {
        "strict_admission": "rejected",
        "parent_checkpoint_sha256": sha256((attempt / parent_path).read_bytes()).hexdigest(),
        "parent_inventory_sha256": sha256(parent).hexdigest(),
        "logical_contract_sha256": sha256((FIXTURE / "ownership.example.json").read_bytes()).hexdigest(),
        "reservation_specimen_sha256": sha256((FIXTURE / "reservations-vivado.json").read_bytes()).hexdigest(),
        "parent_effective_xdc_sha256": sha256((directory / "effective.xdc").read_bytes()).hexdigest(),
        "elapsed_ms": int(milliseconds),
        "native_status": int(status),
        "native_message": message,
    }
    if not (combined / "physical.tsv").exists():
        return {**report, "failure_stage": "before combined inventory"}
    candidate = (combined / "physical.tsv").read_bytes()
    before, after = (load_inventory(data, contract["part"]) for data in (parent, candidate))
    if (before.prefix, after.prefix) != (prefix[:-1].upper(), prefix.upper()):
        raise ValueError("Unexpected predecessor or combined prefix")
    before.io_owners(contract)
    after.io_owners(contract)
    old_cells = {name: (name, "B" if name.startswith(("b_", "u_b/")) else "A") for name in before.cells}
    new_cells = {name: old_cells.get(name, (name, layer)) for name in after.cells}
    parents = {before.prefix: before}
    if prefix == "abc":
        initial = attempt / f"{mode}-ab" / "physical.tsv"
        parents["A"] = load_inventory(initial.read_bytes(), contract["part"])
    active, extensions, attachment_report = audit_attachments(contract, schedule, parents, after)

    old_parameters = configuration(directory / "cell-configuration.tsv")
    new_parameters = configuration(combined / "cell-configuration.tsv")
    unattributed = unattributed_vivado_routes(before, after)
    unattested = ["complete configuration and effective constraint ownership"]
    if unattributed:
        unattested.append("physical ownership of duplicated route listings without sink fabric endpoints")
    report.update(
        candidate_inventory_sha256=sha256(candidate).hexdigest(),
        candidate_effective_xdc_sha256=sha256((combined / "effective.xdc").read_bytes()).hexdigest(),
        placement_issues=list(placement_issues(before, after, old_cells, new_cells,
                                              layer, before.occupied, active)),
        changed_cell_configuration=sorted(name for name, value in old_parameters.items()
                                          if new_parameters.get(name) != value),
        attachments=attachment_report,
        old_net_pip_changes=describe_paths(before, after),
        routing_issues=list(routing_issues(before, after, old_cells, new_cells, layer, active, extensions,
                                          unattributed=unattributed)),
        unattributed_route_listings=unattributed,
        unattested=unattested,
    )
    if (directory / "routed.dcp").exists():
        report["candidate_checkpoint_sha256"] = sha256((directory / "routed.dcp").read_bytes()).hexdigest()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=Path)
    parser.add_argument("mode", choices=["locked", "attach-edit", "prebound", "chain"])
    parser.add_argument("prefix", choices=["ab", "abc"])
    args = parser.parse_args()
    print(json.dumps(audit(args.attempt, args.mode, args.prefix), indent=2, sort_keys=True))
    # The inventory is diagnostic. It cannot attest complete configuration ownership.
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
