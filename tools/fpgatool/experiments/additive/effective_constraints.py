"""Fail-closed ownership checks for the fixture's effective Vivado XDC subset."""

import re


PROPERTY = re.compile(r"set_property (.+) \[get_(ports|cells|nets|pblocks) (.+)\]")
RULES = {
    "ports": {"PACKAGE_PIN", "IOSTANDARD"},
    "cells": {"LOC", "BEL", "INIT"},
    "nets": {"DONT_TOUCH"},
    "pblocks": {"EXCLUDE_PLACEMENT", "IS_SOFT"},
}


def projection(xdc):
    """Normalize scalar/dict spelling and scope pblock membership per cell."""
    rules = {}
    for raw in xdc.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or line == "current_instance -quiet":
            continue
        match = PROPERTY.fullmatch(line)
        if match:
            value, kind, name = match.groups()
            if kind == "nets" and value.startswith("FIXED_ROUTE {") and value.endswith("}"):
                # Route data is compared by canonical PIPs and native lock
                # state. Vivado can omit this command when reopening a DCP.
                continue
            fields = value[7:-1].split() if value.startswith("-dict {") and value.endswith("}") else value.split()
            if not fields or len(fields) % 2:
                raise ValueError(f"Malformed effective property: {line}")
            for key, named_value in zip(fields[::2], fields[1::2], strict=True):
                if key not in RULES[kind]:
                    raise ValueError(f"Unreviewed effective property: {line}")
                identity = kind, name, key
                if identity in rules and rules[identity] != named_value:
                    raise ValueError(f"Conflicting effective properties: {line}")
                rules[identity] = named_value
            continue
        match = re.fullmatch(r"create_clock -period ([\d.]+) -name (\w+) \[get_ports (\w+)\]", line)
        if match:
            period, clock, port = match.groups()
            rules["clocks", clock, port] = float(period)
            continue
        match = re.fullmatch(r"create_pblock (\w+)", line)
        if match:
            rules["pblocks", match[1], "create"] = True
            continue
        match = re.fullmatch(r"resize_pblock \[get_pblocks (\w+)\] -add \{([^{}]+)\}", line)
        if match:
            rules["pblocks", match[1], "range"] = match[2]
            continue
        match = re.fullmatch(r"add_cells_to_pblock \[get_pblocks (\w+)\] \[get_cells -quiet \[list ([^\]]+)\]\]", line)
        if match:
            for cell in match[2].split():
                rules["members", cell, match[1]] = True
            continue
        raise ValueError(f"Unreviewed effective command: {line}")
    return rules


def fixed_routes(physical):
    return {name for tag, name, *fields in (line.split("\t") for line in physical.splitlines())
            if tag == "net" and fields[0] == "1"}


def preserved_constraints(before, after, old_physical, new_physical, added, *, added_pblock=None):
    old, new = map(projection, (before, after))
    issues = []
    for rule in sorted(old.keys() | new.keys()):
        kind, target, key = rule
        if old.get(rule) == new.get(rule):
            continue
        if rule not in old:
            if kind == "nets" and key == "DONT_TOUCH" and new[rule] in {"true", "1", "TRUE"}:
                continue
            if target in added and (kind in {"ports", "cells"} or kind == "members" and key == added_pblock):
                continue
        issues.append(f"{kind} {target} {key}: {old.get(rule)!r} -> {new.get(rule)!r}")
    for route in sorted(fixed_routes(old_physical) - fixed_routes(new_physical)):
        issues.append(f"Predecessor route lock lost: {route}")
    return issues
