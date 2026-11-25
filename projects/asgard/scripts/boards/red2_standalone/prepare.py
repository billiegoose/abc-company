"""Prepare autonomous peripherals around the existing qualified mapped RED2 core."""

import argparse
import hashlib
import json
import math
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT))
from scripts.experiments.red2_cfg_pilot.rtl_trace import PortLayout  # noqa: E402
from scripts.workspace import toolchain_root  # noqa: E402


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument(
        "--report",
        type=Path,
        default=ROOT / "docs/handoffs/red2-finite-quantum-results.json",
    )
    p.add_argument("--variant", default="finite-quantum")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--router2-bb-expand-max", type=int, default=12)
    p.add_argument("--router2-cong-mult", type=float, default=1.2)
    a = p.parse_args()
    if not 0 <= a.seed < 1 << 32:
        p.error("seed must fit an unsigned 32-bit field")
    if a.router2_bb_expand_max < 0:
        p.error("routing expansion must be nonnegative")
    if not math.isfinite(a.router2_cong_mult) or a.router2_cong_mult <= 0:
        p.error("routing congestion multiplier must be finite and positive")
    subprocess.run(
        [
            sys.executable,
            str(HERE.parent / "red2_basys3/prepare.py"),
            "--report",
            str(a.report),
            "--variant",
            a.variant,
            "--no-relocate-response-byte",
            "--output",
            str(a.output),
        ],
        check=True,
    )
    out = a.output.resolve()
    record = json.loads((out / "provenance.json").read_text())
    # Fail if hand-written signal slices no longer match the qualified ABI.
    layout = PortLayout(Path(record["mapped_core_path"]).parent)
    lines = [
        "// Packed public ABI, verified against the qualified core during preparation."
    ]
    for prefix, typ in [("IN", layout.input_type), ("OUT", layout.output_type)]:
        offset = 0
        for name, sub in layout.records[typ]:
            width = layout.schema(sub)[0]
            lines.append(
                f"`define {prefix}_{name.upper()} {offset + width - 1}:{offset}"
            )
            offset += width
    state_type = next(
        sub for name, sub in layout.records[layout.input_type] if name == "state"
    )
    offset = 376
    for name, sub in layout.records[state_type]:
        width = layout.schema(sub)[0]
        lines.append(f"`define IN_STATE_{name.upper()} {offset + width - 1}:{offset}")
        offset += width
    assert (HERE / "layout.vh").read_text() == "\n".join(lines) + "\n"
    for name in ["board.v", "controller.v", "restart.v", "flash.v", "layout.vh"]:
        shutil.copy2(HERE / name, out / name)
    ys = (
        (out / "board.ys")
        .read_text()
        .replace(
            "uart.v monitor.v packed.v board.v",
            "uart.v flash.v restart.v controller.v packed.v board.v",
        )
    )
    (out / "board.ys").write_text(ys)
    pins = {
        "QspiDQ0": "D18",
        "QspiDQ1": "D19",
        "QspiDQ2": "G18",
        "QspiDQ3": "F18",
        "QspiCSn": "K19",
    }
    with (out / "board.xdc").open("a") as f:
        for port, pin in pins.items():
            f.write(f"set_property LOC {pin} [get_ports {{{port}}}]\n")
            f.write(f"set_property IOSTANDARD LVCMOS33 [get_ports {{{port}}}]\n")
        f.write("set_property PULLUP true [get_ports QspiDQ1]\n")
    # Reuse the exact backend that produced the qualified image. Avoid a new
    # Nix evaluation or chip database build during a board integration change.
    runtime = ROOT / "build/red2-basys3-shared-multiplier"
    for name in ["frozen-runtime-env.sh", "backend-pin.json", "fast-fasm2frames.py"]:
        shutil.copy2(runtime / name, out / name)
    pin = json.loads((out / "backend-pin.json").read_text())
    shim = (toolchain_root(ROOT) / "toolchain/compat/nextpnr-xilinx").read_text()
    shim = shim.replace("__FPGATOOL_REAL_NEXTPNR_HIMBAECHEL__", pin["path"])
    bash = "/nix/store/v8llyqw71lygr2llhmcc8ya5bdlzq45v-bash-5.3p9/bin/bash"
    shim = shim.replace("#!/usr/bin/env bash", "#!" + bash, 1)
    (out / "nextpnr-xilinx").write_text(shim)
    (out / "nextpnr-xilinx").chmod(0o755)
    shutil.copy2(
        toolchain_root(ROOT) / "toolchain/compat/complete-bufg-fasm.py",
        out / "complete-bufg-fasm.py",
    )
    (out / "check-backend.py").write_text(
        "import hashlib,json\nfrom pathlib import Path\n"
        "p=json.loads(Path('backend-pin.json').read_text())\n"
        "assert hashlib.sha256(Path(p['path']).read_bytes()).hexdigest()==p['sha256']\n"
        "assert Path(p['chipdb']).is_file()\n"
    )
    implement = (
        (out / "implement.sh")
        .read_text()
        .replace(
            'fasm2frames --part "$part" --db-root "$PRJXRAY_DB_DIR/artix7" '
            "board.fasm > board.frames",
            'python3 fast-fasm2frames.py --part "$part" '
            '--db-root "$PRJXRAY_DB_DIR/artix7" board.fasm board.frames',
        )
    )
    # FASM writes flush many small lines. Export on the VM's local filesystem;
    # writing those lines through the macOS shared mount adds minutes of I/O.
    implement = implement.replace(
        "--fasm board.fasm --report board-route-report.json --write board-routed.json",
        "--fasm /tmp/red2-board.fasm --report /tmp/red2-board-route-report.json "
        "--write /tmp/red2-board-routed.json",
    ).replace(
        'python3 audit.py "$placement" board-routed.json',
        "cp /tmp/red2-board.fasm board.fasm\n"
        "cp /tmp/red2-board.fasm.bufg.json board-bufg-routethroughs.json\n"
        "cp /tmp/red2-board-route-report.json board-route-report.json\n"
        "cp /tmp/red2-board-routed.json board-routed.json\n"
        'python3 audit.py "$placement" board-routed.json',
    )
    implement = implement.replace(
        "'board-resources.json', 'board-timing.json', 'backend-versions.txt',",
        "'board-resources.json', 'board-timing.json', 'backend-versions.txt',\n"
        "    'board-bufg-routethroughs.json', 'board.fasm', 'board.frames',",
    )
    assert implement.count("--seed 1") == 2
    assert "--router2-bb-expand-max 12 --router2-cong-mult 1.2" in implement
    implement = implement.replace("--seed 1", f"--seed {a.seed}").replace(
        "--router2-bb-expand-max 12 --router2-cong-mult 1.2",
        f"--router2-bb-expand-max {a.router2_bb_expand_max} "
        f"--router2-cong-mult {a.router2_cong_mult}",
    )
    (out / "implement.sh").write_text(implement)
    command = [
        "podman",
        "run",
        "--rm",
        "--network",
        "none",
        "-v",
        "fpgatool-nix:/nix",
        "-v",
        f"{out}:/design",
        "-w",
        "/design",
        "--entrypoint",
        bash,
        record["container_image"],
        "-c",
        "set -euo pipefail\nsource frozen-runtime-env.sh\n"
        "export PATH=/design:$PATH\npython3 check-backend.py\nbash implement.sh",
    ]
    (out / "build.sh").write_text(
        "#!/usr/bin/env bash\nset -euo pipefail\n" + shlex.join(command) + "\n"
    )
    record["standalone"] = {
        "flash_offset": 0x220000,
        "image_format": "RED2FLSH v1",
        "clock": "64-bit milliseconds since successful program load",
        "uart": "physical 115200 baud, 8N1; no serial debug monitor",
        "quantum_supervisor": (
            "finish q=0 reconstruction; relocate reachable residual; "
            "LOAD_STATE with a fresh image-selected budget"
        ),
    }
    record["implementation_options"] = {
        "seed": a.seed,
        "router2_bb_expand_max": a.router2_bb_expand_max,
        "router2_cong_mult": a.router2_cong_mult,
    }
    record["files_sha256"] = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(out.iterdir())
        if p.name != "provenance.json"
    }
    (out / "provenance.json").write_text(json.dumps(record, indent=2) + "\n")


if __name__ == "__main__":
    main()
