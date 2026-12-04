#!/usr/bin/env python3
"""Audit the locked Vivado experiments using native physical exports."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from physical_inventory import vivado_inventory
from transition_audit import placement_issues, routing_issues

FIXTURE = Path(__file__).resolve().parent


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
    before, after = (vivado_inventory(data, contract["part"]) for data in (parent, candidate))
    if (before.prefix, after.prefix) != (prefix[:-1].upper(), prefix.upper()):
        raise ValueError("Unexpected predecessor or combined prefix")
    before.io_owners(contract)
    after.io_owners(contract)
    old_cells = {name: (name, name[0].upper() if name.startswith("b_") else "A") for name in before.cells}
    new_cells = {name: old_cells.get(name, (name, layer)) for name in after.cells}
    missing_taps = []
    for binding in schedule["bindings"]:
        if binding["consumer"] != layer:
            continue
        name = {"AB": "a_out_OBUF", "BC": "b_observed", "sys_clk": "clk_IBUF_BUFG"}[binding["net"]]
        if binding["tap_wire"] not in before.nets[name].wires:
            missing_taps.append({"interface": binding["net"], "tap": binding["tap_wire"]})

    old_parameters = configuration(directory / "cell-configuration.tsv")
    new_parameters = configuration(combined / "cell-configuration.tsv")
    report.update(
        candidate_inventory_sha256=sha256(candidate).hexdigest(),
        candidate_effective_xdc_sha256=sha256((combined / "effective.xdc").read_bytes()).hexdigest(),
        placement_issues=list(placement_issues(before, after, old_cells, new_cells,
                                              layer, before.occupied, {})),
        changed_cell_configuration=sorted(name for name, value in old_parameters.items()
                                          if new_parameters.get(name) != value),
        missing_prebound_taps=missing_taps,
        old_net_pip_changes=describe_paths(before, after),
        routing_issues=list(routing_issues(before, after, old_cells, new_cells, layer, {}, {})),
        unattested=["exact branch grants and unused reservations", "complete configuration and effective constraint ownership"],
    )
    if (directory / "routed.dcp").exists():
        report["candidate_checkpoint_sha256"] = sha256((directory / "routed.dcp").read_bytes()).hexdigest()
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=Path)
    parser.add_argument("mode", choices=["locked", "attach-edit"])
    parser.add_argument("prefix", choices=["ab", "abc"])
    args = parser.parse_args()
    print(json.dumps(audit(args.attempt, args.mode, args.prefix), indent=2, sort_keys=True))
    # The inventory is diagnostic. It cannot attest complete configuration ownership.
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
