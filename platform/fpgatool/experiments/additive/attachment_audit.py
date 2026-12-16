"""Resolve and verify the fixture’s scheduled physical attachments."""

from collections import defaultdict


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


def reservations(contract, manifest):
    claims = {}
    starts = {}

    def reserve(claim, start):
        kind, resource = claim[2:]
        if (kind, resource) in claims:
            raise ValueError(f"Resource reserved twice: {kind} {resource}")
        claims[kind, resource] = claim
        starts[kind, resource] = start

    prefix_at = {prefix[-1]: prefix for prefix in contract["prefix_order"]}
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
    return claims, starts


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


def verified_extensions(contract, manifest, parent, candidate, layer, active_reservations, taps):
    issues = []
    extensions = defaultdict(set)
    occupied = parent.occupied
    verified_taps = set()
    verified_claims = set()
    for binding in manifest["bindings"]:
        net, tap = binding["net"], binding["tap_wire"]
        claim = layer, net, "attach", tap
        if binding["consumer"] != layer or claim not in taps:
            continue
        native_net, _ = candidate.pins[source_pin(contract, candidate, net)]
        try:
            verify_crossing(contract, candidate, {**binding, "physical_net": native_net})
        except ValueError as error:
            issues.append(f"actual candidate: {error}")
        else:
            branch = {key for key, reservation in active_reservations.items()
                      if reservation[:2] == (layer, net)}
            if branch & occupied:
                kind, name = min(branch & occupied)
                issues.append(f"{net}: candidate branch uses predecessor {kind} {name} beyond its tap")
            else:
                verified_taps.add(claim)
                extensions[native_net].update(branch)
                verified_claims.update(active_reservations[key] for key in branch)
    return extensions, verified_taps, verified_claims, issues
