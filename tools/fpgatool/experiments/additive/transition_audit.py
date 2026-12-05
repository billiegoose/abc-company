"""Compare actual fixture implementations at a sequential layer boundary."""

from collections import defaultdict


def register_cells(contract, inventory):
    for layer in inventory.prefix:
        spec = contract["layers"][layer]
        registers = spec["registers"]
        if layer == "A":
            registers = [name for name in registers if name != "count[2:0]"]
            registers += [f"count[{bit}]" for bit in range(3)]
        for name in registers:
            logical = f"{spec['instance']}.{name}"
            yield inventory.register(logical), logical, layer


def stable_cells(contract, inventory):
    """Name the cells that have stable logical identities across synthesis runs."""
    cells = {}
    if not inventory.chip:
        cells.update({name: (name, name[2].upper()) for name in inventory.cells
                      if name.startswith(("u_a/", "u_b/", "u_c/"))})
    for cell, logical, layer in register_cells(contract, inventory):
        cells[cell] = logical, layer
    for layer in inventory.prefix:
        for port in contract["layers"][layer]["pins"]:
            cells[inventory.ports[port][3]] = f"{port} buffer", layer
            if inventory.chip:
                cells[port] = f"{port} pad", layer
    cells[inventory.clock_driver()[0]] = "sys_clk buffer", contract["clocks"]["sys_clk"]["owner"]
    return cells


def site_cells(inventory, cells):
    by_site = defaultdict(lambda: defaultdict(list))
    for name, (_, layer) in cells.items():
        site = inventory.cells[name][1]
        if site:
            by_site[site][layer].append(name)
    return by_site


def placement_issues(parent, candidate, old_cells, new_cells, layer, occupied, reserved):
    old_layout = {old_cells[name][0]: placement for name, placement in parent.cells.items() if name in old_cells}
    new_layout = {new_cells[name][0]: placement for name, placement in candidate.cells.items() if name in new_cells}
    for logical, old in sorted(old_layout.items()):
        actual = new_layout.get(logical)
        if actual != old:
            yield f"{logical}: predecessor placement {old[2]} changed to {actual[2] if actual else 'missing'}"

    parent_bels = {bel: primitive for primitive, _, bel in parent.cells.values()}
    candidate_bels = {bel: primitive for primitive, _, bel in candidate.cells.values()}
    for bel, primitive in sorted(parent_bels.items()):
        if candidate_bels.get(bel) != primitive:
            yield f"{bel}: predecessor BEL binding changed or was removed"

    owners = site_cells(candidate, new_cells)
    seen_sites = set()
    for name, (_, site, bel) in sorted(candidate.cells.items()):
        if not site:
            continue
        # The fixture's attachments grant routing resources. Every BEL in a
        # predecessor site is already held, including the unoccupied BELs.
        if ("site", site) in occupied and bel not in parent_bels:
            yield f"{bel}: cell {name} newly occupies a BEL in predecessor site {site}"
        if site not in owners:
            if site not in seen_sites:
                yield f"{site}: occupied candidate site has no layer identity"
                seen_sites.add(site)
            continue
        members = owners[site]
        # OpenXC7's anonymous packed glue can inherit a homogeneous slice's
        # owner. Any shared slice already fails the whole-site rule.
        inferred = next(iter(members)) if len(members) == 1 else None
        if new_cells.get(name, (None, inferred))[1] != layer:
            continue
        if site not in seen_sites:
            seen_sites.add(site)
            earlier = next((owner for owner in members if owner != layer), None)
            if earlier:
                yield (f"{site}: layer {layer} cell {name} shares a site with "
                       f"earlier layer {earlier} cell {members[earlier][0]}")
            if ("site", site) in occupied:
                yield f"{site}: layer {layer} claims a site occupied by the frozen parent"
            reservation = reserved.get(("site", site))
            if reservation and reservation[0] != layer:
                yield f"{site}: layer {layer} claims a site reserved for {reservation[0]}"
        if ("bel", bel) in occupied:
            yield f"{bel}: layer {layer} claims a BEL occupied by the frozen parent"


def route_bindings(inventory, cells):
    drivers = defaultdict(list)
    sinks = defaultdict(set)
    for pin, (net, direction) in inventory.pins.items():
        physical = inventory.pin_name(pin)
        if direction == "OUT":
            cell, port = pin
            logical = (cells[cell][0], port) if cell in cells else physical
            drivers[net].append((logical, physical))
        elif direction == "IN":
            sinks[net].add(("sink", physical))

    routes = {}
    for name, route in inventory.nets.items():
        has_fabric_route = bool(route.wires or route.pips)
        if not (has_fabric_route or drivers[name] or sinks[name]):
            continue
        if not drivers[name] and not has_fabric_route:
            # A top-level input can have a leaf sink and no leaf driver.
            # Compare that binding by the external net name.
            driver = ("external", name, "input")
            driver_binding = set()
        else:
            (driver, physical), = drivers[name]
            driver_binding = {("driver", physical)}
        resources = ({(inventory.wire_kind, wire) for wire in route.wires}
                     | {("pip", pip) for pip in route.pips} | driver_binding | sinks[name])
        if driver in routes:
            raise ValueError(f"Multiple routes from driver {driver}")
        routes[driver] = (name, resources)
    return routes


def protected_routing_sites(occupied, reserved, layer):
    protected_sites = {site for kind, site in occupied if kind == "site"}
    protected_sites.update(site for (kind, site), claim in reserved.items()
                           if kind == "site" and claim[0] != layer)
    return protected_sites


def unattributed_vivado_routes(parent, candidate):
    """Find duplicated native route listings without endpoints for the new sinks."""
    unattributed = {}
    for name in sorted(candidate.nets.keys() - parent.nets.keys()):
        report = candidate.nets[name]
        if not report.pips:
            continue
        sinks = sorted(pin for pin, connection in candidate.pins.items() if connection == (name, "IN"))
        if not sinks or any(candidate.pin_nodes[pin] for pin in sinks):
            continue
        aliases = sorted(old for old, route in parent.nets.items()
                         if route == report and candidate.nets.get(old) == route)
        if not aliases:
            continue
        unattributed[name] = {
            "same_report_as": aliases,
            "reported_nodes": sorted(report.wires),
            "reported_pips": sorted(report.pips),
            "sinks_without_fabric_nodes": [candidate.pin_name(pin) for pin in sinks],
        }
    return unattributed


def routing_issues(parent, candidate, old_cells, new_cells, layer, reserved, extensions, *, unattributed=()):
    before = route_bindings(parent, old_cells)
    after = route_bindings(candidate, new_cells)
    previous_resources = parent.occupied
    protected_sites = protected_routing_sites(previous_resources, reserved, layer)
    # Vivado reports used site PIPs by site, without their owning nets.
    # A change there has no verified per-net attachment to authorize it.
    for pip in sorted(parent.site_pips.keys() - candidate.site_pips.keys()):
        yield f"{parent.site_pips[pip]}: removed predecessor site PIP {pip}"
    for pip in sorted(candidate.site_pips.keys() - parent.site_pips.keys()):
        site = candidate.site_pips[pip]
        if site in protected_sites:
            yield f"{site}: newly uses site PIP {pip} in protected site"
    old_occupants = defaultdict(set)
    for driver, (name, resources) in before.items():
        for resource in resources:
            old_occupants[resource].add(name)
        _, current = after.get(driver, (None, set()))
        lost = resources - current
        for kind, label in [("pip", "PIPs"), (parent.wire_kind, f"{parent.wire_kind}s"),
                            ("driver", "drivers"), ("sink", "sinks")]:
            removed = sorted(value for key, value in lost if key == kind)
            if removed:
                yield f"{name}: removed {len(removed)} predecessor {label} ({', '.join(removed[:3])})"

    for driver, (name, current) in after.items():
        old_name, old = before.get(driver, (None, set()))
        added = current - old
        allowed = extensions.get(name, set())
        if old_name and added - allowed:
            kind, value = min(added - allowed)
            yield (f"{old_name}: added {len(added - allowed)} resources outside declared "
                   f"attachments (including {kind} {value})")
        for resource in sorted(added):
            kind, value = resource
            # A duplicated listing with no new endpoint is uncertain. It
            # remains an admission gap rather than a proven physical claim.
            if name in unattributed and kind in (candidate.wire_kind, "pip"):
                continue
            if resource not in allowed:
                for site in sorted(candidate.routing_sites(kind, value) & protected_sites):
                    yield f"{name}: newly uses {kind} {value} in protected site {site}"
            occupied = old_occupants[resource]
            if occupied:
                yield f"{name}: newly uses predecessor {kind} {value} from {', '.join(sorted(occupied))}"
            elif resource in previous_resources:
                yield f"{name}: newly uses occupied predecessor {kind} {value}"
            reservation = reserved.get(resource)
            if reservation and (reservation[0] != layer or (reservation[1] and resource not in allowed)):
                yield f"{name}: newly uses {kind} {value} reserved for {reservation[0]}"
