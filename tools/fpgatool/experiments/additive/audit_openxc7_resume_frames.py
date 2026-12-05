#!/usr/bin/env python3
"""Check decoded OpenXC7 frames against occupied sites and emitted FASM fields."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
from subprocess import SubprocessError

from audit_sequence_frames import (
    PART, PART_FRAMES, XrayFields, configuration_delta, control_packets, format_bits, read_bit, site_mask,
    verified_frames,
)


def features(grid, path):
    import fasm

    fields = {}
    for line in fasm.parse_fasm_filename(path):
        if line.set_feature is None:
            continue
        for feature in fasm.canonical_features(line.set_feature):
            tile, name = feature.feature.split(".", 1)
            info = grid.gridinfo_at_tilename(tile)
            segbits = grid.get_tile_segbits_at_tilename(tile)
            for _, bit in segbits.feature_to_bits(info.bits, f"{info.tile_type}.{name}", feature.start or 0):
                word, index = divmod(bit.word_bit, 32)
                coordinate = bit.word_column, word, index
                if fields.setdefault(coordinate, bit.isset) != bit.isset:
                    raise ValueError(f"Conflicting configuration at {coordinate} in {path}")
    return fields


def stage(directory, db, grid):
    payload = (directory / "output.bit").read_bytes()
    frames = verified_frames(payload, directory / "readback.frames", db.root / PART / "part.yaml")
    if len(frames) != PART_FRAMES:
        raise ValueError(f"Expected {PART_FRAMES} frames")
    fasm = features(grid, directory / "routed.fasm")
    if any(read_bit(frames, bit) != wanted for bit, wanted in fasm.items()):
        raise ValueError(f"Decoded payload disagrees with FASM at {directory}")
    top, = json.loads((directory / "routed.json").read_bytes())["modules"].values()
    sites = {cell["attributes"]["NEXTPNR_BEL"].split("/")[0]
             for cell in top["cells"].values() if cell["type"] not in {"PSEUDO_GND", "PSEUDO_VCC"}}
    tiles, missing = site_mask(db, sites, frames)
    if missing:
        raise ValueError(f"Unmapped occupied sites: {missing}")
    return frames, fasm, tiles, control_packets(payload), sha256(payload).hexdigest()


def audit(attempt, db, grid):
    stages = {name: stage(attempt / name, db, grid) for name in ("full-a", "replay", "add-ab", "add-abc")}
    results = {}
    for before, after in (("full-a", "replay"), ("full-a", "add-ab"), ("add-ab", "add-abc")):
        old_frames, old_fasm, old_tiles, old_control, _ = stages[before]
        new_frames, new_fasm, _, new_control, _ = stages[after]
        changed, ecc = configuration_delta(old_frames, new_frames)
        protected = old_tiles | old_fasm.keys()
        results[after] = {
            "parent": before,
            "predecessor_bits": len(protected),
            "changed_predecessor_feature_bits": format_bits(changed & old_fasm.keys()),
            "changed_occupied_tile_window_bits": format_bits(changed & old_tiles),
            "unattributed_changed_bits": format_bits(changed - new_fasm.keys()),
            "configuration_delta": len(changed),
            "ecc_delta": ecc,
            "control_packets_preserved": old_control == new_control,
        }
    passed = all(result["control_packets_preserved"] and not any(result[key] for key in (
        "changed_predecessor_feature_bits", "changed_occupied_tile_window_bits", "unattributed_changed_bits",
    )) for result in results.values())
    return {"modeled_frame_preservation": passed, "transitions": results,
            "bitstream_sha256": {name: data[-1] for name, data in stages.items()}, "database_files_sha256": db.files}


def main():
    from prjxray.db import Database
    from prjxray.util import get_fabric_for_part

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("attempt", type=Path)
    parser.add_argument("database", type=Path)
    args = parser.parse_args()
    fabric = get_fabric_for_part(str(args.database), PART)
    db = XrayFields(args.database, fabric)
    try:
        result = audit(args.attempt, db, Database(str(args.database), PART).grid())
    except (OSError, ValueError, KeyError, SubprocessError) as error:
        result = {"modeled_frame_preservation": False, "error": str(error)}
    print(json.dumps(result, indent=2, sort_keys=True))
    return int(not result["modeled_frame_preservation"])


if __name__ == "__main__":
    raise SystemExit(main())
