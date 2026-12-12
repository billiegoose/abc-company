#!/usr/bin/env python3
"""Measure a diagnostic Vivado run at a maintained raster build's VHDL boundary."""

import argparse
from contextlib import contextmanager
from graphlib import TopologicalSorter
import json
from pathlib import Path, PurePosixPath
import re
import shlex
import shutil
import sys
import time


MMCM_SOURCE = "fpga_fixed_components_clock_components_clock"
REPORTS = ("version.txt", "phases.tsv", "clock-slack.tsv", "memories.tsv",
           "clocks.rpt", "pins.rpt", "route.rpt", "synth-utilization.rpt", "utilization.rpt",
           "hierarchy.rpt", "timing.rpt", "coverage.rpt", "clock-interaction.rpt", "cdc.rpt",
           "drc.rpt", "synth.dcp", "routed.dcp", "implement.log", "implement.jou")


def vivado_mmcm_generics(body):
    """Use the same decimal clock parameters with Vivado's primitive types."""
    parameters = r"CLKIN1_PERIOD|CLKFBOUT_MULT_F|CLKOUT0_DIVIDE_F|CLKOUT0_PHASE"
    declaration = rf'\b({parameters}) : string := "([0-9]+\.[0-9]+)"'
    mapping = rf'\b({parameters}) => "([0-9]+\.[0-9]+)"'
    if body.count(" : MMCME2_ADV") != 2:
        raise ValueError("unexpected raster clock primitive inventory")
    typed, declarations = re.subn(declaration, r"\1 : real := \2", body)
    typed, values = re.subn(mapping, r"\1 => \2", typed)
    if (declarations, values) != (4, 6):
        raise ValueError("unexpected raster MMCM real parameter inventory")
    return typed


def rtl_files(root, prefix):
    """Use the exact entity closure consumed by the qualified GHDL handoff."""
    command = shlex.split((root / "top/top_yosys.ys").read_text().splitlines()[0])
    if command[:3] != ["ghdl", "--std=08", "-frelaxed"] or command[-2:] != ["-e", "top"]:
        raise ValueError("unexpected PipelineC RTL handoff")
    files = [PurePosixPath(name).relative_to(prefix) for name in command[3:-2]]
    if not files or len(set(files)) != len(files) or any(
        ".." in name.parts or name.suffix != ".vhd"
        or not (root / name).resolve(strict=True).is_relative_to(root)
        or not (root / name).is_file()
        for name in files
    ):
        raise ValueError("invalid PipelineC VHDL closure")
    # GHDL imports the complete closure before binding. Feed Vivado each
    # generated work-library unit after the packages and entities it uses.
    units = {}
    dependencies = {}
    for path in files:
        body = re.sub(r"--[^\n]*", "", (root / path).read_text()).lower()
        definitions = re.findall(r"^\s*(?:entity|package)\s+(\w+)\s+is\b", body, re.M)
        if len(definitions) != 1 or definitions[0] in units:
            raise ValueError(f"unexpected work-library unit definition: {path}")
        units[definitions[0]] = path
        dependencies[path] = sorted(set(re.findall(r"\b(?:entity|use)\s+work\.(\w+)", body)))
    graph = {path: [units[unit] for unit in references if units[unit] != path]
             for path, references in dependencies.items()}
    return list(TopologicalSorter(graph).static_order())


@contextmanager
def guest_workdir(guest, phase, enabled):
    if not enabled:
        try:
            yield None
        finally:
            with phase('collect'):
                guest.collect(REPORTS)
        return
    from vivado_backend import check_storage, transfer_bytes

    guest.check_guest_storage('/var/tmp', 2 * 1024**3)
    directory = guest.machine('mktemp', '-d', '/var/tmp/abc-raster-benchmark.XXXXXXXX',
                              capture_output=True, text=True).stdout.strip()
    if not re.fullmatch(r'/var/tmp/abc-raster-benchmark\.[a-zA-Z0-9]{8}', directory):
        raise ValueError('unexpected guest staging directory')
    # Record the path before reports can fill the host destination.
    recovery = guest.build / 'guest-recovery.txt'
    recovery.write_text(directory + '\n')
    try:
        with phase('copy-to-guest'):
            guest.machine('cp', '-a', f'{guest.staged}/.', directory)
        yield directory
    finally:
        try:
            with phase('admit-report-transfer'):
                sizes = guest.machine('sh', '-ec',
                                      'cd "$1"; shift; for name do '
                                      'if test -f "$name" && ! test -L "$name"; then '
                                      'stat -c %s -- "$name"; fi; done',
                                      'measure-reports', directory, *REPORTS,
                                      capture_output=True, text=True).stdout.splitlines()
                if len(sizes) > len(REPORTS) or any(not re.fullmatch(r'[0-9]+', size) for size in sizes):
                    raise ValueError('invalid Vivado guest report sizes')
                check_storage(guest.reservation, transfer_bytes(map(int, sizes)), guest.staged)
            with phase('copy-from-guest'):
                guest.machine('sh', '-ec',
                              'src=$1; out=$2; shift 2; for name do '
                              'if test -f "$src/$name" && ! test -L "$src/$name"; then '
                              'cp -p -- "$src/$name" "$out/$name.partial"; '
                              'mv -fT -- "$out/$name.partial" "$out/$name"; fi; done',
                              'collect-reports', directory, str(guest.staged), *REPORTS)
            with phase('collect'):
                guest.collect(REPORTS)
            guest.machine('rm', '-rf', '--', directory)
        except BaseException as exc:
            exc.add_note(f'Guest recovery path: {directory} (recorded in {recovery})')
            raise
        recovery.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("openxc7_attempt", type=Path)
    parser.add_argument("vivado_attempt", type=Path)
    here = Path(__file__).resolve().parent
    parser.add_argument("--batch-seconds", type=int, default=600)
    parser.add_argument("--memory-gib", type=int, default=4)
    parser.add_argument("--file-size-mib", type=int, default=32)
    parser.add_argument("--synthesis-threads", type=int, choices=range(1, 5), default=4)
    parser.add_argument("--flatten-hierarchy", choices=("rebuilt", "full"), default="rebuilt")
    parser.add_argument("--guest-native-workdir", action="store_true")
    parser.add_argument("--workspace", type=Path, default=here.parents[3])
    args = parser.parse_args()
    if min(args.batch_seconds, args.memory_gib, args.file_size_mib) < 1:
        parser.error("batch time, memory and file size limits must be positive")

    workspace = args.workspace.resolve(strict=True)
    tool = workspace / "tools/fpgatool"
    sys.path.insert(0, str(tool))
    from build_manifest import digest, file_identity, source_identity
    from nix_targets import discover
    from targets import source_scope
    from storage_policy import build_reservation
    from vivado_backend import VivadoContainer, check_storage, podman_storage, transfer_bytes

    source = args.openxc7_attempt.resolve(strict=True)
    output = args.vivado_attempt.resolve()
    manifest_path = source / "build-manifest.json"
    upstream = json.loads(manifest_path.read_text())
    if (upstream["target"] != "raster-engine/runtime"
            or upstream["options"]["backend"] != "fpgatool-openxc7"
            or upstream["status"] not in {"succeeded", "failed"}
            or not any(stage["name"] == "elaborate" and stage["status"] == "passed"
                       for stage in upstream["stages"])):
        raise ValueError("a completed raster OpenXC7 attempt with successful elaboration is required")
    recipe = discover(workspace)[0].resolve("raster-engine/runtime")
    current = source_identity(workspace, source_scope(recipe))
    if (current["dirty"] or upstream["source"]["dirty"]
            or current["input_sha256"] != upstream["source"]["input_sha256"]):
        raise ValueError("workspace must match the OpenXC7 attempt's clean input scope")
    artifacts = {row["path"]: row for row in upstream["artifacts"]}
    reservation = build_reservation(workspace)
    elapsed = {}
    total_started = time.monotonic()
    manifest = {
        "openxc7_attempt": str(source), "openxc7_manifest": file_identity(manifest_path, source),
        "source_commit": upstream["source"]["commit"], "driver_commit": current["commit"],
        "source_input_sha256": upstream["source"]["input_sha256"],
        "staged_source_sha256": upstream["staged_source"]["sha256"], "elapsed_seconds": elapsed,
        "status": "failed", "batch_seconds": args.batch_seconds, "memory_gib": args.memory_gib,
        "file_size_mib": args.file_size_mib, "synthesis_threads": args.synthesis_threads,
        "flatten_hierarchy": args.flatten_hierarchy,
        "guest_native_workdir": args.guest_native_workdir,
    }

    @contextmanager
    def phase(name):
        start = time.monotonic()
        try:
            yield
        finally:
            elapsed[name] = round(time.monotonic() - start, 3)

    with reservation.lock_scratch():
        volumes = podman_storage()
        check_storage(reservation, 0, output, *volumes)
        output.mkdir()
        guest = VivadoContainer(reservation, output, volumes,
                                batch_seconds=args.batch_seconds, memory_gib=args.memory_gib,
                                file_size_mib=args.file_size_mib)
        try:
            with phase("stage"):
                root = source / "pipelinec"
                prefix = PurePosixPath("/workspace") / root.relative_to(tool)
                handoff = file_identity(root / "top/top_yosys.ys", source)
                if artifacts.get(handoff["path"]) != handoff:
                    raise ValueError("OpenXC7 RTL handoff differs from the attempt manifest")
                files = rtl_files(root, prefix)
                scripts = {"implement.tcl": here / "implement.tcl", "clocks.xdc": here / "clocks.xdc",
                           "board.xdc": tool / "boards/basys3/pins.xdc"}
                paths = {f"hdl-{index:04d}.vhd": root / name for index, name in enumerate(files)}
                paths.update(scripts)
                check_storage(reservation, transfer_bytes(path.stat().st_size for path in paths.values()), output)
                guest.staged.mkdir()
                rows = []
                mmcm_files = [path for path in paths.values() if path.parent.name == MMCM_SOURCE]
                if len(mmcm_files) != 1:
                    raise ValueError("expected the single production MMCM wrapper")
                mmcm_source = mmcm_files[0]
                for name, path in paths.items():
                    copy = guest.staged / name
                    shutil.copyfile(path, copy)
                    original = file_identity(path, root if name.endswith(".vhd") else path.parent)
                    if name.endswith(".vhd"):
                        original_path = "pipelinec/" + original["path"]
                        if artifacts.get(original_path) != (original | {"path": original_path}):
                            raise ValueError(f"OpenXC7 RTL differs from the attempt manifest: {path}")
                    if file_identity(copy, guest.staged)["sha256"] != original["sha256"]:
                        raise ValueError(f"input changed during staging: {path}")
                    row = {"original": original}
                    if path == mmcm_source:
                        copy.write_text(vivado_mmcm_generics(copy.read_text()))
                        row["compatibility"] = "MMCM decimal generics typed as real"
                    row["staged"] = file_identity(copy, guest.staged)
                    rows.append(row)
                settings = guest.staged / "settings.tcl"
                settings.write_text(f"set synthesis_threads {args.synthesis_threads}\n"
                                    f"set flatten_hierarchy {args.flatten_hierarchy}\n")
                rows.append({"staged": file_identity(settings, guest.staged)})
                manifest["inputs"] = rows
                rtl = [row["original"] for row in rows if row["staged"]["path"].endswith(".vhd")]
                manifest["rtl_sha256"] = digest(sorted(rtl, key=lambda row: row["path"]))
            started = time.monotonic()
            with guest.session():
                elapsed["mount"] = round(time.monotonic() - started, 3)
                manifest["image_id"] = guest.image
                with guest_workdir(guest, phase, args.guest_native_workdir) as workdir:
                    with phase("batch"):
                        guest.batch("implement", workdir=workdir).check_returncode()
                started = time.monotonic()
            elapsed["unmount"] = round(time.monotonic() - started, 3)
            manifest["status"] = "diagnostic-complete"
        except BaseException as exc:
            manifest["error"] = str(exc) or type(exc).__name__
            raise
        finally:
            failure = sys.exception()
            try:
                manifest["outputs"] = [file_identity(path, output) for path in sorted(output.iterdir()) if path.is_file()]
                elapsed["total"] = round(time.monotonic() - total_started, 3)
                (output / "benchmark.json").write_text(json.dumps(manifest, indent=2) + "\n")
            except OSError as exc:
                if failure is None:
                    raise
                failure.add_note(f'Could not write benchmark manifest: {exc}')


if __name__ == "__main__":
    main()
