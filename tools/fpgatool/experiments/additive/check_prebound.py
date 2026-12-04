#!/usr/bin/env python3
"""Verify the prepared Vivado checkpoints before locking any predecessor."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re

from attachment_audit import frozen_taps, reservations, verify_crossing
from audit_locked_vivado import FIXTURE, load_inventory


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def check(attempt, *, standalone=False):
    contract = json.loads((FIXTURE / "ownership.example.json").read_text())
    schedule = json.loads((FIXTURE / "reservations-vivado.json").read_text())
    specimen = attempt / "specimen.tsv"
    if digest(specimen) != schedule["reference_sha256"]:
        raise ValueError("Wrong reservation specimen export")
    reference = load_inventory(specimen.read_bytes(), contract["part"])
    for binding in schedule["bindings"]:
        verify_crossing(contract, reference, binding)
    claims, starts = reservations(contract, schedule)
    histories = {}
    records = []
    template_digest = digest(attempt / "prebound-templates.tsv")
    milestones = (("A", "B"),) if standalone else (("A", "B"), ("AB", "C"))
    for prefix, consumer in milestones:
        directory = attempt / f"prepared-{prefix.lower()}"
        status = (directory / "route.rpt").read_text()
        count = [int(re.search(rf"# of {field}\.*\s*:\s*(\d+)", status)[1])
                 for field in ("routable nets", "fully routed nets", "nets with routing errors")]
        if count[0] != count[1] or count[2]:
            raise ValueError(f"Prepared {prefix} is not fully routed")
        export = directory / "physical.tsv"
        parent = load_inventory(export.read_bytes(), contract["part"])
        if parent.prefix != prefix:
            raise ValueError(f"Expected predecessor {prefix}, got {parent.prefix}")
        parent.io_owners(contract)
        histories[prefix] = parent
        taps, failures = frozen_taps(contract, schedule, histories, prefix, consumer)
        if failures:
            raise ValueError("; ".join(failures))
        for binding in schedule["bindings"]:
            net = binding["physical_net"]
            if binding["owner"] not in prefix:
                continue
            expected = reference.nets[net].pips - {
                hop["pip"] for b in schedule["bindings"]
                if b["physical_net"] == net and b["consumer"] not in prefix for hop in b["branch"]
            }
            if parent.nets[net].pips != expected:
                raise ValueError(f"Prepared {prefix} does not retain the specimen’s projected {net} tree")
        premature = sorted(resource for resource, claim in claims.items()
                           if prefix.startswith(starts[resource]) and claim[0] not in prefix
                           and resource in parent.occupied)
        if premature:
            raise ValueError(f"Prepared {prefix} occupies future reservations: {premature}")
        records.append((prefix, digest(directory / "routed.dcp"), template_digest, digest(export), sorted(taps)))
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=Path)
    parser.add_argument("--standalone", action="store_true", help="verify only the independently compiled A")
    args = parser.parse_args()
    records = check(args.attempt, standalone=args.standalone)
    with (args.attempt / "verified-parents.tsv").open("x") as receipt:
        for prefix, checkpoint, templates, inventory, taps in records:
            print(prefix, checkpoint, templates, inventory, sep="\t", file=receipt)
            print(f"Verified {prefix} ({checkpoint}) with free branches at {taps}")


if __name__ == "__main__":
    main()
