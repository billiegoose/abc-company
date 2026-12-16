#!/usr/bin/env python3
"""Combine physical, constraint, frame and timing checks for the Vivado chain."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
from subprocess import SubprocessError

from audit_locked_vivado import FIXTURE, audit as native_audit, load_inventory
from audit_sequence_frames import PART, XrayFields, audit as frame_audit
from check_prebound import check as prebound_check
from effective_constraints import preserved_constraints, projection


def contents(path):
    return path.read_text()


def timing_coverage(timing):
    """Require both the check_timing index and detailed sections to agree."""
    _, marker, report = timing.partition("check_timing report")
    if not marker:
        raise ValueError("Missing check_timing report")
    details, marker, _ = report.partition("| Design Timing Summary")
    if not marker:
        raise ValueError("Missing Design Timing Summary")
    result = {}
    for name in ("no_clock", "unconstrained_internal_endpoints"):
        counts = re.findall(rf"^\d+\. checking {name} \((\d+)\)[ \t]*$", details, re.M)
        if len(counts) != 2 or counts[0] != counts[1]:
            raise ValueError(f"Missing or inconsistent check_timing section: {name}")
        section = re.search(rf"^\d+\. checking {name} \(\d+\)\s*\n-+\n(.*?)(?=^\d+\. checking |\Z)",
                            details, re.M | re.S)
        if section is None:
            raise ValueError(f"Missing detailed check_timing section: {name}")
        body = section[1]
        if name == "no_clock":
            pattern = r"There (?:are|is) (\d+) register/latch pins? with no clock\."
        else:
            pattern = r"There (?:are|is) (\d+) pins? that (?:are|is) not constrained for maximum delay(?: due to constant clock)?\."
        observed = [int(value) for value in re.findall(pattern, body)]
        if len(observed) != (1 if name == "no_clock" else 2):
            raise ValueError(f"Incomplete detailed check_timing counts: {name}")
        # Conservatively reject if any detailed count or the summary is nonzero.
        result[name] = max(int(counts[0]), *observed)
    return result


def drc_summary(drc):
    """Require an unlimited, full-design default DRC report with consistent totals."""
    if not re.search(r"^Report DRC[ \t]*$", drc, re.M):
        raise ValueError("Missing Report DRC")
    section = re.search(r"^1\. REPORT SUMMARY[ \t]*\n-+\n(.*?)^2\. REPORT DETAILS[ \t]*\n-+\n",
                        drc, re.M | re.S)
    if section is None:
        raise ValueError("Missing complete DRC summary/details")
    summary = section[1]
    for pattern in (r"^\s*Design limits: <entire design considered>[ \t]*$",
                    r"^\s*Ruledeck: default[ \t]*$", r"^\s*Max checks: <unlimited>[ \t]*$"):
        if not re.search(pattern, summary, re.M):
            raise ValueError("DRC is not a complete default full-design check")
    totals = re.findall(r"^\s*Checks found: (\d+)[ \t]*$", summary, re.M)
    if len(totals) != 1:
        raise ValueError("Missing DRC checks total")
    table = re.search(r"^\+[-+]+\+\n\|\s*Rule\s*\|\s*Severity\s*\|\s*Description\s*\|\s*Checks\s*\|\n\+[-+]+\+\n(.*?)^\+[-+]+\+[ \t]*$",
                      summary, re.M | re.S)
    if table is None:
        raise ValueError("Missing DRC severity table")
    counts = {"Error": 0, "Critical Warning": 0, "Warning": 0, "Advisory": 0}
    for line in table[1].splitlines():
        row = re.fullmatch(r"\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|[^|]+\|\s*(\d+)\s*\|", line)
        if row is None or row[2] not in counts or int(row[3]) == 0:
            raise ValueError("Malformed DRC severity row")
        counts[row[2]] += int(row[3])
    if sum(counts.values()) != int(totals[0]):
        raise ValueError("DRC severity rows disagree with checks total")
    return counts


def timing_and_resources(directory, prefix):
    timing = contents(directory / "timing.rpt")
    rows = re.findall(
        r"^sys_clk\s+([.\d-]+)\s+[.\d-]+\s+(\d+)\s+(\d+)\s+"
        r"([.\d-]+)\s+[.\d-]+\s+(\d+)\s+(\d+)", timing, re.M,
    )
    expected = 2 * len(prefix) + 2
    coverage = timing_coverage(timing)
    route = contents(directory / "route.rpt")
    drc = drc_summary(contents(directory / "drc.rpt"))
    utilization = contents(directory / "utilization.rpt")
    counts = {}
    for name in ("Slice LUTs", "Slice Registers", "Block RAM Tile", "DSPs"):
        values = set(re.findall(r"^\| " + name + r"\s+\|\s*(\d+)\s*\|\s*\d+\s*\|\s*\d+\s*\|\s*(\d+)",
                                utilization, re.M))
        if len(values) != 1:
            raise ValueError(f"Missing {name} counts in {directory}")
        counts[name] = list(map(int, next(iter(values))))
    if len(rows) != 1:
        raise ValueError(f"Missing sys_clk timing row in {directory}")
    setup, setup_fail, setup_total, hold, hold_fail, hold_total = rows[0]
    routed = []
    for name in ("routable nets", "fully routed nets", "nets with routing errors"):
        values = re.findall(rf"# of {name}\.*\s*:\s*(\d+)", route)
        if len(values) != 1:
            raise ValueError(f"Missing or ambiguous routing count: {name}")
        routed.append(int(values[0]))
    passed = (
        float(setup) >= 0 and float(hold) >= 0 and int(setup_fail) == int(hold_fail) == 0
        and int(setup_total) == int(hold_total) == expected
        and routed[0] == routed[1] and not routed[2]
        and not any(coverage.values())
        and drc["Error"] == drc["Critical Warning"] == 0
        and all(0 <= used <= capacity for used, capacity in counts.values())
    )
    return {"setup_ns": float(setup), "hold_ns": float(hold), "timed_registers": expected,
            "resources": counts, "check_timing": coverage, "drc": drc, "passed": passed}


def constraint_checks(before, after):
    old = load_inventory((before / "physical.tsv").read_bytes(), PART)
    new = load_inventory((after / "physical.tsv").read_bytes(), PART)
    added = (new.cells.keys() - old.cells.keys()) | (new.ports.keys() - old.ports.keys())
    return preserved_constraints(contents(before / "effective.xdc"), contents(after / "effective.xdc"),
                                 contents(before / "physical.tsv"), contents(after / "physical.tsv"), added,
                                 added_pblock=f"owned_{new.prefix[-1].lower()}" if old.prefix != new.prefix else None)


def reopened_issues(checkpoint_export, lock_export):
    old, new = (load_inventory(path.read_bytes(), PART) for path in (checkpoint_export, lock_export))
    return [field for field in ("cells", "ports", "nets", "pins", "pin_nodes", "site_pips", "pblocks")
            if getattr(old, field) != getattr(new, field)]


def admit(attempt, db):
    frame = frame_audit(attempt, db)
    prerequisite = attempt / "prepared-a/elapsed.tsv"
    origin = "independently_synthesized_a" if prerequisite.is_file() else "projected_abc"
    issues = []
    if origin == "projected_abc":
        issues.append("A comes from a projection of implemented ABC")
    elif not re.search(r"^Command: synth_design -top a(?:\s|$)", contents(attempt / "standalone.log"), re.M):
        issues.append("Independent A synthesis is absent from the native run log")
    else:
        verified, = prebound_check(attempt, standalone=True)
        if verified[1] != frame["stages"]["A"]["checkpoint_sha256"]:
            issues.append("The standalone A reservation check used another checkpoint")
    a_contract = projection(contents(FIXTURE / "a.xdc"))
    a_effective = projection(contents(attempt / "chain-ab/effective.xdc"))
    if any(a_effective.get(key) != value for key, value in a_contract.items()):
        issues.append("Frozen A constraints disagree with a.xdc")
    if frame["modeled_configuration_preservation"] != "passed":
        issues.append("Configuration or constant ownership is incomplete")
    transitions = {}
    before = None
    for prefix in ("AB", "ABC"):
        stage = attempt / f"chain-{prefix.lower()}"
        combined = stage / "combined"
        native = native_audit(attempt, "chain", prefix.lower())
        if before is not None:
            issues.extend(f"{prefix} reopen: {issue}" for issue in constraint_checks(before, stage))
        exported_parent = before or attempt / "prepared-a"
        issues.extend(f"{prefix} reopen: changed native {field} before adding a layer"
                      for field in reopened_issues(exported_parent / "physical.tsv", stage / "physical.tsv"))
        issues.extend(f"{prefix}: {issue}" for issue in constraint_checks(stage, combined))
        before = combined
        if (native["parent_checkpoint_sha256"] != frame["stages"][prefix[:-1]]["checkpoint_sha256"]
                or native["candidate_checkpoint_sha256"] != frame["stages"][prefix]["checkpoint_sha256"]):
            issues.append(f"{prefix}: checkpoint identities disagree")
        if (native["native_status"] or native["placement_issues"] or native["routing_issues"]
                or native["changed_cell_configuration"]
                or len(native["attachments"]["verified_attachments"]) != 2):
            issues.append(f"{prefix}: native preservation or attachment checks failed")
        timing = timing_and_resources(stage, prefix)
        if not timing["passed"]:
            issues.append(f"{prefix}: timing, routing or device resource checks failed")
        observations = frame["transitions"][prefix]
        for listing in native["unattributed_route_listings"].values():
            if not all(observations["tie_mux_fields"].get(pin, {}).get("local_constant_selection")
                       for pin in listing["sinks_without_fabric_nodes"]):
                issues.append(f"{prefix}: an opaque route listing remains unattributed")
        transitions[prefix] = {"native": native, "timing_and_resources": timing,
                               "constraints_sha256": {
                                   side: sha256((path / "effective.xdc").read_bytes()).hexdigest()
                                   for side, path in (("parent", stage), ("candidate", combined))
                               }}
    initial = timing_and_resources(attempt / "prepared-a", "A")
    if not initial["passed"]:
        issues.append("A: timing, routing or device resource checks failed")
    return {"origin": origin, "strict_software_admission": "unresolved" if issues else "passed",
            "qualification": "requires_authorized_physical_test", "issues": issues, "initial": initial,
            "transitions": transitions, "configuration": frame}


def main():
    from prjxray.util import get_fabric_for_part

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=Path)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    db = XrayFields(args.database, get_fabric_for_part(str(args.database), PART))
    for name in ("mapping/parts.yaml", "mapping/devices.yaml", f"{PART}/part.yaml"):
        db.read(name)
    try:
        result = admit(args.attempt, db)
    except (OSError, ValueError, KeyError, SubprocessError) as error:
        result = {"strict_software_admission": "unresolved", "issues": [str(error)]}
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(result["strict_software_admission"] != "passed")


if __name__ == "__main__":
    raise SystemExit(main())
