"""Check both backends' physical reservation specimens and exercise admission."""

import argparse
import hashlib
import json
from pathlib import Path


def permissions(manifest):
    allowed = set()
    resources = set()
    taps = set()

    def reserve(layer, net, kind, name):
        resource = kind, name
        if resource in resources:
            raise ValueError(f"Resource reserved twice: {resource}")
        resources.add(resource)
        allowed.add((layer, net, *resource))

    for site_group in ("owned_sites", "reserved_sites"):
        for owner, sites in manifest.get(site_group, {}).items():
            for site in sites:
                reserve(owner, None, "site", site)
    for binding in manifest["bindings"]:
        consumer, net = binding["consumer"], binding["net"]
        tap = binding["tap_wire"]
        taps.add((manifest["wire_kind"], tap))
        allowed.add((consumer, net, "attach", tap))
        for pin in binding["sinks"]:
            reserve(consumer, net, "sink", pin)
        for hop in binding["branch"]:
            reserve(consumer, net, manifest["wire_kind"], hop["wire"])
            reserve(consumer, net, "pip", hop["pip"])
    if resources & taps:
        raise ValueError("A branch reserves a wire already owned as an attachment")
    return allowed


def openxc7_inventory(data, manifest):
    module, = json.loads(data)["modules"].values()
    cells_by_bel = {
        cell["attributes"]["NEXTPNR_BEL"]: cell for cell in module["cells"].values()
    }
    sites = {bel.rsplit("/", 1)[0] for bel in cells_by_bel}
    nets = {}
    for binding in manifest["bindings"]:
        physical = binding["physical_net"]
        net = module["netnames"][physical]
        fields = net["attributes"]["ROUTING"].split(";")
        if len(fields) % 3:
            raise ValueError(f"Malformed ROUTING for {physical}")
        routes = dict(zip(fields[::3], fields[1::3], strict=True))
        pins = {
            f"{bel}.{pin}"
            for bel, cell in cells_by_bel.items()
            for pin, bits in cell["connections"].items()
            if bits == net["bits"] and cell["port_directions"][pin] == "input"
        }
        nets[physical] = (set(routes), set(routes.items()), pins)
    return sites, nets


def vivado_inventory(data, manifest):
    sites = set()
    nets = {}
    site_owners = {
        site: owner for owner, group in manifest["owned_sites"].items() for site in group
    }
    for line in data.decode().splitlines():
        kind, name, *fields = line.split("\t")
        if kind == "cell":
            site = fields[1]
            sites.add(site)
            if name.startswith(("u_a/", "u_b/", "u_c/")):
                owner = name[2].upper()
                if site_owners.get(site) != owner:
                    raise ValueError(f"{name} is placed outside its layer's sites: {site}")
        elif kind == "net":
            _, nodes, pips, pins = fields
            # Vivado's Tcl list quotes bus subscripts with braces.
            nets[name] = (
                set(nodes.split()), set(pips.split()),
                {pin.strip("{}") for pin in pins.split()},
            )
        else:
            raise ValueError(f"Unknown Vivado inventory row: {kind}")
    return sites, nets


def verify_routed_specimen(manifest, data):
    expected = manifest["reference_sha256"]
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Reference digest differs from the bound specimen")
    vivado = manifest["backend"] == "vivado"
    if vivado:
        sites, nets = vivado_inventory(data, manifest)
    else:
        sites, nets = openxc7_inventory(data, manifest)

    for layer_sites in manifest["owned_sites"].values():
        if not set(layer_sites) <= sites:
            raise ValueError("Missing occupied site")
    for reserved in manifest.get("reserved_sites", {}).values():
        if set(reserved) & sites:
            raise ValueError("Found placement at a reserved empty site")
    for binding in manifest["bindings"]:
        wires, pips, pins = nets[binding["physical_net"]]
        if binding["tap_wire"] not in wires or not set(binding["sinks"]) <= pins:
            raise ValueError(f"Missing tap or sink on {binding['physical_net']}")
        for hop in binding["branch"]:
            pip = hop["pip"] if vivado else (hop["wire"], hop["pip"])
            if hop["wire"] not in wires or pip not in pips:
                raise ValueError(f"Missing routed hop {hop}")


def probe_admission(contract, manifest):
    if manifest["part"] != contract["part"] or manifest["version"] != contract["version"]:
        raise ValueError("Specimen part or version differs from the contract")
    expected_crossings = {
        (net, link["owner"], link["consumer"])
        for net, link in contract["interfaces"].items()
    }
    expected_crossings.update(
        (net, clock["owner"], consumer)
        for net, clock in contract["clocks"].items()
        for consumer in clock["consumers"]
        if consumer != clock["owner"]
    )
    crossings = [(link["net"], link["owner"], link["consumer"]) for link in manifest["bindings"]]
    if sorted(crossings) != sorted(expected_crossings):
        raise ValueError("Specimen must cover each declared crossing once")

    allowed = permissions(manifest)
    for owner, sites in manifest.get("reserved_sites", {}).items():
        for site in sites:
            claimants = {
                layer for layer in contract["layers"] if (layer, None, "site", site) in allowed
            }
            if claimants != {owner}:
                raise ValueError(f"Reserved site {site} is available outside layer {owner}")

    for binding in manifest["bindings"]:
        owner, consumer, net = (binding[key] for key in ("owner", "consumer", "net"))
        tap = binding["tap_wire"]
        wire_kind = manifest["wire_kind"]
        for claim, expected in [
            ((consumer, net, "attach", tap), True),
            ((consumer, net, "attach", "undeclared-tap"), False),
            ((consumer, net, wire_kind, tap), False),
            ((consumer, "undeclared-net", "attach", tap), False),
            ((owner, net, "attach", tap), False),
            ((consumer, net, "sink", binding["sinks"][0]), True),
            ((consumer, net, "sink", "undeclared-sink"), False),
            ((consumer, None, "site", manifest["owned_sites"][owner][0]), False),
            ((consumer, net, wire_kind, binding["branch"][0]["wire"]), True),
            ((consumer, net, "pip", binding["branch"][0]["pip"]), True),
            ((consumer, "undeclared-net", "pip", binding["branch"][0]["pip"]), False),
            ((owner, net, "pip", binding["branch"][0]["pip"]), False),
        ]:
            if (claim in allowed) != expected:
                raise ValueError(f"Unexpected admission result for {claim}: wanted {expected}")
    print(f"{manifest['backend']}: {len(manifest['bindings'])} crossings passed admission probes")
    return allowed


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("backend", choices=["openxc7", "vivado"])
    parser.add_argument("--routed", type=Path, help="ABC routed.json or physical.tsv")
    parser.add_argument("--claim", nargs=4, action="append", default=[],
                        metavar=("LAYER", "NET", "KIND", "RESOURCE"))
    args = parser.parse_args()
    fixture = Path(__file__).parent
    manifest = json.loads((fixture / f"reservations-{args.backend}.json").read_text())
    if manifest["backend"] != args.backend:
        raise ValueError("Specimen backend differs from the command")
    contract = json.loads((fixture / "ownership.example.json").read_text())
    if args.routed:
        verify_routed_specimen(manifest, args.routed.read_bytes())
        print("Verified specimen IDs against routed ABC")
    permissions_set = probe_admission(contract, manifest)
    for layer, net, kind, resource in args.claim:
        if (layer, None if net == "-" else net, kind, resource) not in permissions_set:
            raise SystemExit(f"Claim denied: {layer} {net} {kind} {resource}")
        print(f"Claim admitted: {layer} {net} {kind} {resource}")
