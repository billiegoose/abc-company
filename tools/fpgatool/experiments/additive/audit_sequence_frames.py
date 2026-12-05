#!/usr/bin/env python3
"""Compare decoded Vivado frames against conservative, pinned X-Ray ownership masks."""

import argparse
from collections import defaultdict
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
import re
import struct
import subprocess
from tempfile import TemporaryDirectory

from audit_locked_vivado import load_inventory
from transition_audit import unattributed_vivado_routes

PART = "xc7a35tcpg236-1"
PART_FRAMES = 5408
FRAME_WORDS = 101
# Series-7 frame ECC occupies bits 12:0 of the center word.
ECC_WORD = 50
ECC_MASK = 0x1FFF


def read_frames(path):
    frames = {}
    frame = None
    for line in path.read_text().splitlines():
        if line.startswith(".frame "):
            frame = int(line.split()[1], 16)
            if frame in frames:
                raise ValueError(f"Duplicate frame {frame:#x}")
            frames[frame] = []
        elif frame is None:
            raise ValueError("Expected a bitread .frame header")
        else:
            frames[frame].extend(int(word, 16) for word in line.split())
    if not frames or any(len(words) != FRAME_WORDS or any(word >> 32 for word in words)
                         for words in frames.values()):
        raise ValueError("Incomplete or malformed Series-7 frames")
    return frames


def configuration_delta(before, after):
    if before.keys() != after.keys():
        raise ValueError("Frame address coverage changed")
    changed = set()
    ecc_bits = 0
    for address, words in before.items():
        for word, (old, new) in enumerate(zip(words, after[address], strict=True)):
            delta = old ^ new
            if word == ECC_WORD:
                ecc_bits += (delta & ECC_MASK).bit_count()
                delta &= ~ECC_MASK
            while delta:
                bit = delta & -delta
                changed.add((address, word, bit.bit_length() - 1))
                delta ^= bit
    return changed, ecc_bits


def control_packets(bitstream):
    """Preserve native packet headers and non-frame, non-CRC register writes."""
    _, sync, payload = bitstream.partition(bytes.fromhex("aa995566"))
    if not sync or len(payload) % 4:
        raise ValueError("Invalid Series-7 packet stream")
    words = [word for word, in struct.iter_unpack(">I", payload)]
    index = 0
    previous = None
    result = []
    while index < len(words):
        header = words[index]
        result.append(header)
        index += 1
        packet, opcode = header >> 29, header >> 27 & 3
        if header in (0, 0xFFFFFFFF) or (packet, opcode) == (1, 0):
            continue
        if packet == 1 and opcode == 2:
            register, count = (header >> 13) & 0x3FFF, header & 0x7FF
            previous = register if count == 0 else None
        elif packet == 2 and opcode == 2 and previous is not None:
            register, count = previous, header & 0x7FFFFFF
            previous = None
        else:
            raise ValueError(f"Unexpected Series-7 packet {header:#010x}")
        if index + count > len(words):
            raise ValueError("Truncated Series-7 packet")
        if register not in (0, 2):  # CRC and FDRI, respectively
            result.extend(words[index:index + count])
        index += count
    return result


class XrayFields:
    def __init__(self, root, fabric):
        self.root = root
        self.files = {}
        self.tiles = json.loads(self.read(f"{fabric}/tilegrid.json"))
        self.sites = {site: tile for tile, info in self.tiles.items() for site in info["sites"]}

    def read(self, name):
        data = (self.root / name).read_bytes()
        self.files[name] = sha256(data).hexdigest()
        return data

    @lru_cache(maxsize=None)
    def fields(self, kind, table):
        path = f"{table}_{kind.lower()}.db"
        if not (self.root / path).is_file():
            return {}
        return {key: terms for line in self.read(path).decode().splitlines() if line.strip()
                for key, *terms in (line.split(),)}

    def tile_bits(self, tile):
        result = set()
        for geometry in self.tiles[tile]["bits"].values():
            base = int(geometry["baseaddr"], 16)
            offset = geometry["offset"]
            result.update((frame, word, bit)
                          for frame in range(base, base + geometry["frames"])
                          for word in range(offset, offset + geometry["words"])
                          for bit in range(32) if word != ECC_WORD or bit >= 13)
        return result

    def feature(self, tile, key):
        terms = self.fields(self.tiles[tile]["type"], "segbits").get(key)
        geometry = self.tiles[tile]["bits"].get("CLB_IO_CLK")
        if (not terms or not geometry or "alias" in geometry
                or not all(re.fullmatch(r"!?\d+_\d+", term) for term in terms)):
            return {}
        values = {}
        for term in terms:
            minor, bit = map(int, term.lstrip("!").split("_"))
            word, bit = divmod(bit, 32)
            if minor >= geometry["frames"] or word >= geometry["words"]:
                raise ValueError(f"Feature {key} outside tile frame geometry")
            address = int(geometry["baseaddr"], 16) + minor
            word += geometry["offset"]
            if word == ECC_WORD and bit < 13:
                raise ValueError(f"Feature {key} overlaps frame ECC")
            values[address, word, bit] = int(not term.startswith("!"))
        return values

    def pip(self, pip, frames):
        tile, name = pip.split("/", 1)
        kind = self.tiles[tile]["type"]
        _, edge = name.split(".", 1)
        source, direction, sink = re.split(r"(<<->>|->>|->)", edge)
        keys = [f"{kind}.{sink}.{source}"]
        if direction == "<<->>":
            keys.append(f"{kind}.{source}.{sink}")
        if any(self.fields(kind, "ppips").get(key) == ["always"] for key in keys):
            return "fixed", {}
        if direction != "<<->>" and self.fields(kind, "ppips").get(keys[0]) == ["default"]:
            # Resolve the documented default by ruling out the modeled
            # alternatives and comparing their entire select field.
            alternatives = [self.feature(tile, key) for key in self.fields(kind, "segbits")
                            if key.startswith(f"{kind}.{sink}.")]
            if (alternatives and all(alternatives)
                    and not any(all(read_bit(frames, bit) == wanted for bit, wanted in values.items())
                                for values in alternatives)):
                return "modeled_default", {bit: read_bit(frames, bit)
                                           for values in alternatives for bit in values}
            return "unresolved", {}
        # The fixture's clock-pad bypass is a pseudo-PIP encoded by two
        # ILOGIC fields. The pinned Xilinx FASM writer identifies ZINV_D
        # for the direct path and IDELMUXE3.P0 for the delayed path. X-Ray
        # gives the direct (P1) selector as a required zero bit.
        if (kind, source, sink) == ("RIOI3", "RIOI_ILOGIC0_D", "IOI_ILOGIC0_O"):
            inversion = self.feature(tile, "RIOI3.ILOGIC_Y0.ZINV_D")
            direct = self.feature(tile, "RIOI3.ILOGIC_Y0.IDELMUXE3.P1")
            values = {**inversion, **direct}
            if inversion and direct and all(read_bit(frames, bit) == wanted for bit, wanted in values.items()):
                return "mapped", values
            return "unresolved", {}
        matches = [values for key in keys if (values := self.feature(tile, key))
                   and all(read_bit(frames, bit) == value for bit, value in values.items())]
        return ("mapped", matches[0]) if len(matches) == 1 else ("unresolved", {})

    def tie_mux(self, site, pin):
        tile = self.sites[site]
        info = self.tiles[tile]
        slices = sorted((name for name in info["sites"] if name.startswith("SLICE_")),
                        key=lambda name: int(name.split("_X")[1].split("Y")[0]))
        return self.feature(tile, f"{info['type']}.{info['sites'][site]}_X{slices.index(site)}.{pin}USEDMUX")


def read_bit(frames, bit):
    address, word, index = bit
    return frames[address][word] >> index & 1


def placed_sites(inventory):
    return {site for _, site, _ in inventory.cells.values()}


def listed_pips(inventory):
    return {pip for net in inventory.nets.values() for pip in net.pips}


def site_mask(db, sites, frames):
    tile_mask = set()
    missing_sites = []
    for site in sorted(sites):
        tile = db.sites.get(site)
        bits = db.tile_bits(tile) if tile else set()
        if bits:
            tile_mask.update(bits)
        else:
            missing_sites.append(site)
    if {address for address, _, _ in tile_mask} - frames.keys():
        raise ValueError("Occupied tile mask extends outside decoded frames")
    return tile_mask, missing_sites


def pip_mask(db, pips, frames):
    route_mask = set()
    categories = defaultdict(list)
    for pip in sorted(pips):
        if pip.split("/", 1)[0] in db.tiles:
            status, values = db.pip(pip, frames)
        else:
            status, values = "unresolved", {}
        categories[status].append(pip)
        route_mask.update(values)
    return route_mask, categories


def format_bits(bits):
    return [f"{address:08x}:{word}:{bit}" for address, word, bit in sorted(bits)]


def verified_frames(bitstream, archived, part_file):
    """Decode the exact bytes being audited and verify the archived frame dump."""
    with TemporaryDirectory() as scratch:
        source = Path(scratch) / "input.bit"
        decoded = Path(scratch) / "output.frames"
        source.write_bytes(bitstream)
        subprocess.run(["bitread", "-C", "-part_file", str(part_file), "-o", str(decoded),
                        str(source)], check=True, timeout=45, stdout=subprocess.DEVNULL)
        frames = read_frames(decoded)
    if frames != read_frames(archived):
        raise ValueError(f"Bitstream does not match archived frames at {archived}")
    return frames


def configuration_payload(bitstream):
    """Compare the entire native packet stream, excluding only the .bit header."""
    _, sync, payload = bitstream.partition(bytes.fromhex("aa995566"))
    if not sync or not payload or len(payload) % 4:
        raise ValueError("Invalid Series-7 packing reference")
    return payload


def verify_packing(directory, checkpoint, bitstream):
    """Bind the audited packet stream to a native pack of this exact DCP.

    The packing reference and its receipt are emitted by pack-vivado.tcl,
    not reconstructed from the candidate under audit. A separate reference
    permits verification of historical bitstreams with different timestamps.
    """
    receipt = (directory / "packing.tsv").read_bytes()
    reference = (directory / "packing-reference.bit").read_bytes()
    expected = ["vivado_version\t2024.2", f"checkpoint_sha256\t{checkpoint}",
                f"bitstream_sha256\t{sha256(reference).hexdigest()}"]
    if receipt.decode().splitlines() != expected:
        raise ValueError(f"Packing receipt does not bind reference to checkpoint in {directory}")
    if configuration_payload(bitstream) != configuration_payload(reference):
        raise ValueError(f"Bitstream payload does not match checkpoint packing reference in {directory}")
    return {"packing_receipt_sha256": sha256(receipt).hexdigest(),
            "packing_reference_sha256": sha256(reference).hexdigest()}


def stage(directory, inventory_path, part_file):
    bitstream = (directory / "output.bit").read_bytes()
    checkpoint = sha256((directory / "routed.dcp").read_bytes()).hexdigest()
    packing = verify_packing(directory, checkpoint, bitstream)
    inventory = load_inventory(inventory_path.read_bytes(), PART)
    frames = verified_frames(bitstream, directory / "output.frames", part_file)
    if len(frames) != PART_FRAMES:
        raise ValueError(f"Expected {PART_FRAMES} frames for {PART}, got {len(frames)}")
    trace_bytes = (directory / "ties.tsv").read_bytes()
    header, *rows = [line.split("\t") for line in trace_bytes.decode().splitlines()]
    if header != ["checkpoint_sha256", checkpoint]:
        raise ValueError("Tie trace is for another checkpoint")
    traces = {name: fields for tag, name, *fields in rows if tag == "pin"}
    return inventory, frames, traces, control_packets(bitstream), {
        **packing,
        "checkpoint_sha256": checkpoint,
        "bitstream_sha256": sha256(bitstream).hexdigest(),
        "frames_sha256": sha256((directory / "output.frames").read_bytes()).hexdigest(),
        "ties_sha256": sha256(trace_bytes).hexdigest(),
    }


def audit(attempt, db):
    part_file = db.root / PART / "part.yaml"
    stages = {
        "A": stage(attempt / "prepared-a", attempt / "prepared-a/physical.tsv", part_file),
        "AB": stage(attempt / "chain-ab", attempt / "chain-ab/combined/physical.tsv", part_file),
        "ABC": stage(attempt / "chain-abc", attempt / "chain-abc/combined/physical.tsv", part_file),
    }
    results = {}
    for prefix in ("AB", "ABC"):
        old, before, _, old_control, provenance = stages[prefix[:-1]]
        new, after, traces, new_control, _ = stages[prefix]
        parent = (attempt / f"chain-{prefix.lower()}/result.tsv").read_text().split("\t")[0]
        if sha256((attempt / parent).read_bytes()).hexdigest() != provenance["checkpoint_sha256"]:
            raise ValueError("Checkpoint lineage does not match frame lineage")
        delta, ecc_bits = configuration_delta(before, after)
        tiles, missing = site_mask(db, placed_sites(old), before)
        routes, categories = pip_mask(db, listed_pips(old), before)
        fallback = {}
        fallback_mask = set()
        for pip in categories["unresolved"]:
            tile = pip.split("/", 1)[0]
            window = db.tile_bits(tile) if tile in db.tiles else set()
            fallback_mask.update(window)
            fallback[pip] = {"tile_window_bits": len(window), "changed_bits": format_bits(delta & window)}
        added_tiles, _ = site_mask(db, placed_sites(new) - placed_sites(old), after)
        added_routes, added_categories = pip_mask(db, listed_pips(new) - listed_pips(old), after)
        additions = added_tiles | added_routes
        ties = {}
        for (cell, pin), (_, direction) in sorted(new.pins.items()):
            if pin not in ("CE", "R") or direction != "IN":
                continue
            site = new.cells[cell][1]
            key = pin if pin == "CE" else "SR"
            fields = db.tie_mux(site, key)
            name = f"{cell}/{pin}"
            net, type_, traced_site, _, endpoint, _, fabric_nodes, nodes, _ = traces[name]
            if traced_site != site or net != new.pins[cell, pin][0]:
                raise ValueError(f"Native tie trace binding mismatch for {name}")
            after_values = [read_bit(after, bit) for bit in sorted(fields)]
            mux = sorted(pip for pip, owner in new.site_pips.items() if owner == site and f"/{key}USEDMUX:" in pip)
            logical_value = "1" if pin == "CE" else "0"
            ties[name] = {
                "site": site, "input_select_bits": format_bits(fields),
                "native_site_mux": mux,
                "before": [read_bit(before, bit) for bit in sorted(fields)],
                "after": after_values,
                "native_net_type": type_,
                "reported_fabric_endpoint": bool(endpoint or set(fabric_nodes.split()) & set(nodes.split())),
                "local_constant_selection": after_values == [0] and not endpoint
                and not (set(fabric_nodes.split()) & set(nodes.split()))
                and type_ == ("POWER" if pin == "CE" else "GROUND")
                and mux == [f"{site}/{key}USEDMUX:{logical_value}"],
            }
        duplicate_power_listings = unattributed_vivado_routes(old, new)
        for listing in duplicate_power_listings.values():
            fields = []
            for pip in listing["reported_pips"]:
                status, values = db.pip(pip, before)
                fields.append({
                    "pip": pip, "mapping": status, "bits": format_bits(values),
                    "before": [read_bit(before, bit) for bit in sorted(values)],
                    "after": [read_bit(after, bit) for bit in sorted(values)],
                })
            listing["predecessor_frame_fields"] = fields
        results[prefix] = {
            "changed_configuration_bits": len(delta),
            "changed_ecc_bits": ecc_bits,
            "control_packets_preserved": old_control == new_control,
            "occupied_tile_mask_bits": len(tiles),
            "routed_pip_mask_bits": len(routes),
            "changed_occupied_tile_bits": format_bits(delta & tiles),
            "changed_routed_pip_bits": format_bits(delta & routes),
            "changed_bits_in_added_tile_or_pip_masks": len(delta & additions),
            "unattributed_changed_bits": format_bits(delta - additions),
            "unresolved_pip_tile_windows": fallback,
            "predecessor_mask_union_bits": len(tiles | routes | fallback_mask),
            "mapped_predecessor_pips": len(categories["mapped"]),
            "fixed_predecessor_pips": len(categories["fixed"]),
            "modeled_default_predecessor_pips": len(categories["modeled_default"]),
            "unresolved_predecessor_pips": categories["unresolved"],
            "unresolved_added_pips": added_categories["unresolved"],
            "sites_without_tile_masks": missing,
            "tie_mux_fields": ties,
            "duplicate_constant_route_listings": duplicate_power_listings,
        }
    passed = all(
        result["control_packets_preserved"]
        and not any(result[name] for name in (
            "changed_occupied_tile_bits", "changed_routed_pip_bits", "unattributed_changed_bits",
            "sites_without_tile_masks", "unresolved_predecessor_pips", "unresolved_added_pips",
        ))
        and all(tie["local_constant_selection"] for tie in result["tie_mux_fields"].values())
        for result in results.values()
    )
    return {"modeled_configuration_preservation": "passed" if passed else "not_established",
            "frame_count": len(stages["A"][1]),
            "stages": {name: record[4] for name, record in stages.items()},
            "transitions": results, "database_files_sha256": db.files}


def main():
    from prjxray.util import get_fabric_for_part

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=Path)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    db = XrayFields(args.database, get_fabric_for_part(str(args.database), PART))
    for name in ("mapping/parts.yaml", "mapping/devices.yaml", f"{PART}/part.yaml"):
        db.read(name)
    print(json.dumps(audit(args.attempt, db), indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
