#!/usr/bin/env python3
"""Small host-side orchestrator for reproducible FPGA builds and programming.

The synthesis toolchain runs inside Podman + Nix.  Programming intentionally
stays on the host so USB/JTAG passthrough is not part of the build environment.
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import os
import re
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import tempfile
import tomllib

# CLI discovery and description must not persist Python import caches.
sys.dont_write_bytecode = True

from applepie import LeaseError, guarded, lease_command, operation, run_hardware

ROOT = Path(__file__).resolve().parent
STATE_DIR = ROOT / ".fpgatool"
CACHE_DIR = STATE_DIR / "cache"
PIPELINEC_DIR = CACHE_DIR / "PipelineC"
ADJACENT_PIPELINEC_DIR = ROOT.parent / "PipelineC"
BUILD_ROOT = ROOT / "build"
LOCK_FILE = ROOT / "toolchain.lock.toml"
TOOLCHAIN_DIR = ROOT / "toolchain"
NIX_VOLUME = "fpgatool-nix"
DEFAULT_BOARD = "basys3"
DEFAULT_SOURCE = ROOT / "examples" / "blink.py"
VERBOSE = False


class FPGAToolError(RuntimeError):
    pass


def run(
    cmd: list[str],
    *,
    check: bool = True,
    cwd: Path | None = None,
    log_path: Path | None = None,
) -> subprocess.CompletedProcess:
    if VERBOSE:
        print("+ " + shlex.join(str(x) for x in cmd), flush=True)
    from build_guard import current_guard
    guard = current_guard()
    if guard is not None and len(cmd) >= 2 and cmd[:2] == ['podman', 'run'] and log_path is not None:
        from vivado_backend import podman_storage, remove_container
        from nix_execution import create_marker, verify_absent
        from bounded_podman import monitor_bounded_command
        import uuid
        config, backing = podman_storage()
        guard.paths.update((config, backing))
        guard.check()
        name = 'abc-build-' + uuid.uuid4().hex
        log_path.parent.mkdir(parents=True, exist_ok=True)
        log_path.unlink(missing_ok=True)
        marker = create_marker(name, log_path.parent, 'legacy-build')
        try:
            result = monitor_bounded_command([*cmd[:2], '--name', name, *cmd[2:]], log_path, guard.check, seconds=3600)
        finally:
            remove_container(name)
            verify_absent(name)
            marker.unlink()
        if VERBOSE:
            print(log_path.read_text(errors='replace'), end='', flush=True)
        if check:
            result.check_returncode()
        return result
    if log_path is None:
        return subprocess.run(cmd, check=check, cwd=cwd)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("w") as log:
        if VERBOSE:
            with subprocess.Popen(cmd, cwd=cwd, stdout=subprocess.PIPE,
                                  stderr=subprocess.STDOUT, text=True) as process:
                for line in process.stdout:
                    log.write(line)
                    print(line, end="", flush=True)
                result = subprocess.CompletedProcess(cmd, process.wait())
            if check:
                result.check_returncode()
            return result
        return subprocess.run(
            cmd,
            check=check,
            cwd=cwd,
            stdout=log,
            stderr=subprocess.STDOUT,
        )


def run_programmer(cmd: list[str], *, log_path: Path, on_start=None) -> None:
    if VERBOSE:
        print("+ " + shlex.join(cmd), flush=True)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with operation(), log_path.open("w") as log:
        run_hardware(cmd, stdout=log, stderr=subprocess.STDOUT, on_start=on_start)
    if VERBOSE:
        print(log_path.read_text(errors="replace"), end="", flush=True)


@guarded()
def run_data_programmer(cmd: list[str], *, log_path: Path, on_start=None) -> None:
    """Require completed readback verification, including on a zero exit code.

    openFPGALoader can print an SPI failure and still return success. Reject
    that before requesting application activation or reporting verified data.
    """
    run_programmer(cmd, log_path=log_path, on_start=on_start)
    transcript = re.sub(r"\x1b\[[0-?]*[ -/]*[@-~]", "", log_path.read_text(errors="replace"))
    error = re.search(r"(?im)^[^\n]*\b(?:error|fail|failed|failure)\b[^\n]*", transcript)
    if error:
        raise FPGAToolError(f"data programming failed: {error.group().strip()}; see {log_path}")
    verified = re.search(r"Verifying write\b.*?Reading\s*:\s*\[[^\]]*\]\s*100(?:\.0+)?%",
                         transcript, re.DOTALL | re.IGNORECASE)
    if not verified:
        raise FPGAToolError(f"programmer did not complete readback verification; see {log_path}")


def output(cmd: list[str], *, cwd: Path | None = None) -> str:
    return subprocess.check_output(cmd, cwd=cwd, text=True).strip()


def load_toml(path: Path) -> dict:
    with path.open("rb") as f:
        return tomllib.load(f)


def lock_config() -> dict:
    return load_toml(LOCK_FILE)


def board_config(name: str) -> dict:
    from nix_boards import BoardError, board_config as evaluate_board
    try:
        return evaluate_board(ROOT.parent.parent, name)
    except BoardError as exc:
        raise FPGAToolError(str(exc)) from exc


def require_tool(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise FPGAToolError(f"required host tool not found on PATH: {name}")
    return path


def ensure_podman() -> None:
    require_tool("podman")
    # On Linux this is a harmless no-op/failure; on macOS it starts the VM.
    subprocess.run(
        ["podman", "machine", "start"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    probe = subprocess.run(
        ["podman", "info"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if probe.returncode != 0:
        raise FPGAToolError("Podman is installed but its engine is not available")


def ensure_nix_volume() -> None:
    probe = subprocess.run(
        ["podman", "volume", "inspect", NIX_VOLUME],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if probe.returncode != 0:
        run(["podman", "volume", "create", NIX_VOLUME])


def checkout_matches_pipelinec_pin(path: Path, repo: str, rev: str) -> bool:
    # .git is a directory for ordinary clones and a file for Git worktrees.
    if not (path / ".git").exists():
        return False
    try:
        actual_repo = output(["git", "remote", "get-url", "origin"], cwd=path)
        current = output(["git", "rev-parse", "HEAD"], cwd=path)
        dirty = output(["git", "status", "--porcelain"], cwd=path)
    except subprocess.CalledProcessError:
        return False
    normalized_actual = actual_repo.rstrip("/").removesuffix(".git")
    normalized_expected = repo.rstrip("/").removesuffix(".git")
    return normalized_actual == normalized_expected and current == rev and not dirty


def ensure_pipelinec() -> Path:
    require_tool("git")
    cfg = lock_config()["pipelinec"]
    repo = cfg["repo"]
    rev = cfg["rev"]

    # Reuse a sibling checkout when it is exactly the pinned revision and clean.
    # This is only an optimization; correctness still comes from the lock file.
    if checkout_matches_pipelinec_pin(ADJACENT_PIPELINEC_DIR, repo, rev):
        if VERBOSE:
            print(f"Using pinned PipelineC checkout: {ADJACENT_PIPELINEC_DIR}")
        return ADJACENT_PIPELINEC_DIR

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not (PIPELINEC_DIR / ".git").is_dir():
        run(["git", "clone", "--filter=blob:none", "--no-checkout", repo, str(PIPELINEC_DIR)])
    else:
        actual_repo = output(["git", "remote", "get-url", "origin"], cwd=PIPELINEC_DIR)
        if actual_repo.rstrip("/").removesuffix(".git") != repo.rstrip("/").removesuffix(".git"):
            raise FPGAToolError(
                f"cached PipelineC checkout has unexpected origin {actual_repo!r}; expected {repo!r}"
            )

    have = subprocess.run(
        ["git", "cat-file", "-e", f"{rev}^{{commit}}"],
        cwd=PIPELINEC_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    ).returncode == 0
    if not have:
        run(["git", "fetch", "--depth", "1", "origin", rev], cwd=PIPELINEC_DIR)

    current = ""
    try:
        current = output(["git", "rev-parse", "HEAD"], cwd=PIPELINEC_DIR)
    except subprocess.CalledProcessError:
        pass
    if current != rev:
        run(["git", "checkout", "--detach", rev], cwd=PIPELINEC_DIR)

    dirty = output(["git", "status", "--porcelain"], cwd=PIPELINEC_DIR)
    if dirty:
        raise FPGAToolError(f"cached PipelineC checkout is dirty: {PIPELINEC_DIR}")
    return PIPELINEC_DIR


def normalize_source(path: str | Path) -> Path:
    source = Path(path).expanduser()
    if not source.is_absolute():
        # Prefer an explicit path in the invoking directory. When absent,
        # resolve bundled examples and build outputs from the checkout so
        # the CLI works through ~/bin/fpgatool from any directory.
        local = (Path.cwd() / source).resolve()
        source = local if local.is_file() else (ROOT / source).resolve()
    else:
        source = source.resolve()
    if not source.is_file():
        raise FPGAToolError(f"design source does not exist: {source}")
    try:
        source.relative_to(ROOT)
    except ValueError as exc:
        raise FPGAToolError(
            "this first fpgatool version requires the design source to live under the fpgatool checkout"
        ) from exc
    return source


def build_dir(board: str, source: Path) -> Path:
    return BUILD_ROOT / board / source.stem


def bitstream_path(board: str, source: Path) -> Path:
    return build_dir(board, source) / f"{source.stem}.bit"


def podman_base(*, pipelinec_dir: Path, interactive: bool = False) -> list[str]:
    cmd = ["podman", "run", "--rm"]
    if interactive:
        cmd += ["-it"]
    cmd += [
        "-v", f"{NIX_VOLUME}:/nix",
        "-v", f"{ROOT}:/workspace",
        "-v", f"{pipelinec_dir}:/opt/PipelineC:ro",
        "-w", "/workspace",
        lock_config()["container"]["nix_image"],
    ]
    return cmd


def container_design_path(source: Path) -> str:
    return "/workspace/" + source.relative_to(ROOT).as_posix()


def container_build_dir(board: str, source: Path) -> str:
    return "/workspace/" + build_dir(board, source).relative_to(ROOT).as_posix()


def validate_final_timing(log: Path) -> None:
    """Reject the final pin-constrained route, even if nextpnr exits zero."""
    if not log.is_file():
        raise FPGAToolError(f"final routing report is missing: {log}")
    clocks = {}
    for name, achieved, status, required in re.findall(
        r"Max frequency for clock\s+'([^']+)': ([0-9.]+) MHz \((PASS|FAIL) at ([0-9.]+) MHz\)",
        log.read_text(),
    ):
        # Placement estimates precede routed results; keep the last per clock.
        clocks[name] = (achieved, status, required)
    failed = [f"{name}: {rate} MHz vs {goal} MHz" for name, (rate, status, goal)
              in clocks.items() if status == "FAIL"]
    if failed:
        raise FPGAToolError(f"final routing misses timing: {'; '.join(failed)}; see {log}")


def cmd_build(args: argparse.Namespace) -> Path:
    from build_guard import build_guard
    if getattr(args, 'capacity_owner_sha256', None) is not None:
        return _cmd_build(args)
    try:
        with build_guard(ROOT.parent.parent):
            return _cmd_build(args)
    except ValueError as exc:
        raise FPGAToolError(str(exc)) from exc


def _cmd_build(args: argparse.Namespace) -> Path:
    if isinstance(getattr(args, 'target', None), str):
        from targets import build_target
        return build_target(sys.modules[__name__], args)
    source = normalize_source(args.source)
    if source.suffix.lower() == ".bit":
        raise FPGAToolError("build expects a design source; use load or program for an existing .bit file")
    backend = getattr(args, 'backend', None)
    from nix_targets import STANDARD_TARGETS
    from recipes import discover_recipes
    standard_sources = {recipe.entry: recipe.id for recipe in discover_recipes().recipes
                        if recipe.id in STANDARD_TARGETS - {'examples/blink'}}
    if source in standard_sources:
        from generate_inputs import prepare_build_inputs
        from targets import build_target
        prepare_build_inputs(ROOT.parent.parent, check=getattr(args, 'command', None) == 'build-prod')
        return build_target(sys.modules[__name__], argparse.Namespace(**{**vars(args), 'target': standard_sources[source]}))
    if backend is not None:
        from recipes import discover_recipes
        from targets import build_target
        candidates = [recipe for recipe in discover_recipes().recipes
                      if recipe.backend == f'fpgatool-{backend}' and recipe.board == args.board
                      and recipe.entry is not None and recipe.entry.resolve() == source.resolve()
                      and (backend == 'vivado' or recipe.implementation.verify)]
        if len(candidates) > 1:
            raise FPGAToolError('multiple recipes match the source; select one with --target')
        if not candidates and backend == 'vivado':
            raise FPGAToolError('Vivado source needs a reviewed board recipe; see ./fpga targets')
        if candidates:
            recipe = candidates[0]
            if args.comb and recipe.implementation.synthesis != 'explicit-registers':
                raise FPGAToolError(f'{recipe.id} uses a timing sweep; omit --comb or select an explicit-registers recipe')
            return build_target(sys.modules[__name__], argparse.Namespace(**{**vars(args), 'target': recipe.id}))
    board = board_config(args.board)
    if board["backend"]["type"] != "pipelinec-openxc7":
        raise FPGAToolError(f"unsupported backend type: {board['backend']['type']}")

    out_dir = build_dir(args.board, source)
    out_dir.mkdir(parents=True, exist_ok=True)
    # Keep the lock inode in place. Removing it could split concurrent openers
    # across two inodes and let both mutate the same legacy build directory.
    with (out_dir / ".build.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise FPGAToolError(f"another build owns {out_dir}") from exc
        return build_legacy_locked(args, source, board, out_dir)


def build_legacy_locked(args, source, board, out_dir):
    from netlist_compression import capture_reservation, compress_retained_netlists

    reservation = capture_reservation(ROOT.parent.parent)
    print("Preparing toolchain...")
    ensure_podman()
    ensure_nix_volume()
    pipelinec_dir = ensure_pipelinec()

    final_bit = bitstream_path(args.board, source)
    if final_bit.exists():
        final_bit.unlink()

    pc_constraints = board["backend"]["constraints"]
    container_cmd = podman_base(pipelinec_dir=pipelinec_dir) + [
        "nix",
        "--extra-experimental-features", "nix-command flakes",
        "develop", "path:/workspace/toolchain",
        "--command", "bash", "/workspace/toolchain/build-pipelinec.sh",
        "/opt/PipelineC",
        container_design_path(source),
        container_build_dir(args.board, source),
        pc_constraints,
        board["fpga"]["part"],
        board["fpga"]["chipdb"],
    ]
    if getattr(args, "comb", False):
        container_cmd.append("--comb")
    build_log = out_dir / "build.log"
    print(f"Building {source.relative_to(ROOT)} for {board['name']}...")
    try:
        run(container_cmd, log_path=build_log)
    except subprocess.CalledProcessError as exc:
        raise FPGAToolError(f"build failed; see {build_log}") from exc

    generated = out_dir / "pipelinec" / "top" / "top.bit"
    if not generated.is_file():
        raise FPGAToolError(f"PipelineC completed without producing expected bitstream: {generated}")
    validate_final_timing(out_dir / "pipelinec" / "top" / "open_tools_final.log")
    shutil.copy2(generated, final_bit)
    compress_retained_netlists(out_dir, reservation)
    print(f"✓ Built {final_bit.relative_to(ROOT)}")
    return final_bit


def parse_offset(value: str) -> int:
    try:
        parsed = int(value, 0)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"invalid offset: {value!r}") from exc
    if parsed < 0:
        raise argparse.ArgumentTypeError("offset must be non-negative")
    return parsed


def flash_layout(board: dict) -> tuple[int, int, int]:
    flash = board.get("flash")
    if not isinstance(flash, dict):
        raise FPGAToolError(f"board {board.get('name', '<unknown>')!r} does not define a flash layout")
    try:
        size = int(flash["size_bytes"])
        user_start = int(flash["user_data_offset"])
        erase_block = int(flash["erase_block_bytes"])
    except (KeyError, TypeError, ValueError) as exc:
        raise FPGAToolError("invalid board flash layout") from exc
    if not (0 <= user_start < size) or erase_block <= 0:
        raise FPGAToolError("invalid board flash layout bounds")
    if erase_block & (erase_block - 1):
        raise FPGAToolError("flash erase block size must be a power of two")
    if user_start % erase_block:
        raise FPGAToolError("user-data start must be erase-block aligned")
    if size % erase_block:
        raise FPGAToolError("flash size must be erase-block aligned")
    return size, user_start, erase_block


def validate_data_flash_write(board: dict, binary: Path, offset: int | None) -> tuple[int, int, int]:
    if not binary.is_file():
        raise FPGAToolError(f"binary file does not exist: {binary}")
    size, user_start, erase_block = flash_layout(board)
    if offset is None:
        offset = user_start
    length = binary.stat().st_size
    if length <= 0:
        raise FPGAToolError(f"binary file is empty: {binary}")
    if offset < user_start:
        raise FPGAToolError(
            f"offset 0x{offset:x} overlaps the FPGA configuration region; "
            f"user data starts at 0x{user_start:x}"
        )
    end = offset + length
    if end > size:
        raise FPGAToolError(
            f"binary does not fit in flash: 0x{offset:x} + 0x{length:x} "
            f"extends past 0x{size:x}"
        )
    return offset, length, erase_block


def openfpgaloader_data_command(board: dict, binary: Path, offset: int, *,
                               live: bool = False, serial: str | None = None,
                               xvc_port: int | None = None) -> list[str]:
    programmer = board["programmer"]
    if programmer["type"] != "openfpgaloader":
        raise FPGAToolError(f"unsupported programmer type: {programmer['type']}")
    if programmer.get("program_mode") != "flash":
        raise FPGAToolError(
            f"unsupported program_mode: {programmer.get('program_mode')!r}; expected 'flash'"
        )
    exe = require_tool("openFPGALoader")
    cmd = [
        exe,
        "--board", programmer["board"],
        "-f",
        "--file-type", "bin",
        "--offset", str(offset),
        "--verify",
        "--bitstream", str(binary),
    ]
    if live:
        cmd += ["--skip-load-bridge", "--skip-reset"]
    if xvc_port is not None:
        cmd += ['--cable', 'xvc-client', '--ip', '127.0.0.1', '--port', str(xvc_port)]
    elif serial:
        cmd += ["--ftdi-serial", serial]
    return cmd


def openfpgaloader_command(board: dict, bitstream: Path, *, persistent: bool) -> list[str]:
    programmer = board["programmer"]
    if programmer["type"] != "openfpgaloader":
        raise FPGAToolError(f"unsupported programmer type: {programmer['type']}")
    expected_mode = "flash" if persistent else "sram"
    mode_key = "program_mode" if persistent else "load_mode"
    if programmer.get(mode_key) != expected_mode:
        raise FPGAToolError(
            f"unsupported {mode_key}: {programmer.get(mode_key)!r}; expected {expected_mode!r}"
        )
    exe = require_tool("openFPGALoader")
    cmd = [exe, "--board", programmer["board"]]
    if persistent:
        cmd.append("-f")
    cmd += ["--bitstream", str(bitstream)]
    return cmd


def require_bitstream(path: str | Path) -> Path:
    bitstream = normalize_source(path)
    if bitstream.suffix.lower() != ".bit":
        raise FPGAToolError(f"expected a .bit file: {bitstream}")
    return bitstream


def load_bitstream(board_name: str, bitstream: Path, *, serial: str | None = None) -> None:
    board = board_config(board_name)
    if not bitstream.is_file():
        raise FPGAToolError(f"bitstream does not exist: {bitstream}")
    load_log = bitstream.parent / "load.log"
    print(f"Loading {board['name']} (volatile SRAM)...")
    try:
        command = openfpgaloader_command(board, bitstream, persistent=False)
        if serial:
            command += ['--ftdi-serial', serial]
        run_programmer(command, log_path=load_log)
    except subprocess.CalledProcessError as exc:
        raise FPGAToolError(f"load failed; see {load_log}") from exc
    print(f"✓ Loaded {board['name']}")


def program_bitstream(board_name: str, bitstream: Path) -> None:
    board = board_config(board_name)
    if not bitstream.is_file():
        raise FPGAToolError(f"bitstream does not exist: {bitstream}")
    program_log = bitstream.parent / "program.log"
    print(f"Programming {board['name']} flash (persistent)...")
    try:
        run_programmer(openfpgaloader_command(board, bitstream, persistent=True), log_path=program_log)
    except subprocess.CalledProcessError as exc:
        raise FPGAToolError(f"programming failed; see {program_log}") from exc
    print(f"✓ Programmed {board['name']} flash")


def cmd_load(args: argparse.Namespace) -> None:
    load_bitstream(args.board, require_bitstream(args.source))


def cmd_program(args: argparse.Namespace) -> None:
    program_bitstream(args.board, require_bitstream(args.source))


def cmd_program_data(args: argparse.Namespace) -> None:
    board = board_config(args.board)
    # Unlike design sources, host-side asset files do not need to live under the
    # fpgatool checkout: they are consumed directly by the native programmer.
    binary = Path(args.source).expanduser().resolve()
    offset, length, erase_block = validate_data_flash_write(board, binary, args.offset)
    live = getattr(args, "live", False)
    reload = getattr(args, "reload", False)
    if reload and not live:
        raise FPGAToolError('--reload requires program-data --live')
    if live and board.get('live_programming', {}).get('transport') != 'digilent-xc7-user2-v1':
        raise FPGAToolError('board has no supported resident live-flash transport')
    touched_start = offset & ~(erase_block - 1)
    touched_end = (offset + length + erase_block - 1) & ~(erase_block - 1)
    log = ROOT / "build" / args.board / "program-data.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    print(
        f"Programming {length} bytes to {board['name']} user flash "
        f"at 0x{offset:06x}..0x{offset + length - 1:06x}..."
    )
    if touched_start != offset or touched_end != offset + length:
        print(
            f"Note: SPI flash erase granularity is 0x{erase_block:x}; "
            f"the programmer may erase 0x{touched_start:06x}..0x{touched_end - 1:06x}."
        )
    try:
        if live:
            from programming.live_flash import program_live_data
            serial = args.ftdi_serial
            program_live_data(binary, lambda relay: run_data_programmer(openfpgaloader_data_command(
                board, binary, offset, live=True, xvc_port=relay.port), log_path=log,
                on_start=relay.expect_programmer), serial=serial,
                reload=reload, reload_timeout=getattr(args, 'reload_timeout', 3))
        else:
            run_data_programmer(openfpgaloader_data_command(board, binary, offset,
                serial=getattr(args, "ftdi_serial", None)), log_path=log)
    except subprocess.CalledProcessError as exc:
        raise FPGAToolError(f"data programming failed; see {log}") from exc
    print(f"✓ Programmed and verified {binary} at 0x{offset:06x}")
    if live:
        print('✓ Device reload acknowledged; FPGA kept running' if reload else
              '✓ Flash ownership released; FPGA kept running')


def cmd_program_file(args: argparse.Namespace) -> None:
    """Append a named content-addressed blob through the live QSPI/JTAG proxy."""
    board = board_config(args.board)
    if board.get('live_programming', {}).get('transport') != 'digilent-xc7-user2-v1':
        raise FPGAToolError('board has no supported resident live-flash transport')
    if getattr(args, 'offset', None) is not None:
        raise FPGAToolError('program-file allocates its own address; omit --offset')
    source = Path(args.source).expanduser().resolve()
    if not source.is_file():
        raise FPGAToolError(f'file does not exist: {source}')
    from programming.mini_filesystem import TYPE_NAMES, program_live_file
    name = args.name if args.name is not None else source.name
    print(f'Uploading {name!r} ({source.stat().st_size} bytes) to mini-filesystem...')
    if args.format_filesystem:
        print('Resetting only the filesystem index sector (existing blob data preserved)...')
    entry, changed = program_live_file(
        source, board=board, name=name, object_type=TYPE_NAMES[args.type],
        format_filesystem=args.format_filesystem, serial=args.ftdi_serial,
        reload_timeout=args.reload_timeout)
    print(f"✓ {'Committed' if changed else 'Already current'} {name!r}: "
          f'{entry.content_id.hex()} at 0x{entry.address:06x} ({entry.length} bytes)')
    if changed or args.format_filesystem:
        print('✓ Filesystem reload acknowledged; FPGA kept running')


def cmd_run(args: argparse.Namespace) -> None:
    source = normalize_source(args.source)
    if source.suffix.lower() == ".bit":
        raise FPGAToolError("run expects a design source; use load for an existing .bit file")
    bitstream = cmd_build(args)
    load_bitstream(args.board, bitstream)


def positive_int(value: str) -> int:
    try:
        n = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected a positive integer") from exc
    if n <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return n


def prepare_native_runtime(pipelinec: Path) -> Path:
    """Prepare the same patched runtime for native simulation and development."""
    modules = ("pypeline.py", "PY_TO_LOGIC.py", "OPEN_TOOLS.py", "pypeline_sim.py",
               "AUTO_PIPELINE.py")
    patches = (
        "pypeline-native-clock-wires.patch",
        "pypeline-sim-factory-annotations.patch",
        "pypeline-boolop-instance-names.patch",
        "pipelinec-timing-snapshot-memory.patch",
    )
    sources = [pipelinec / "src" / name for name in modules]
    patch_files = [TOOLCHAIN_DIR / "patches" / name for name in patches]
    digest = hashlib.sha256()
    for path in sources + patch_files:
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    fingerprint = digest.hexdigest()
    compat = STATE_DIR / "sim-runtime"
    stamp = compat / "fingerprint"
    if (stamp.is_file() and stamp.read_text() == fingerprint
            and all((compat / "src" / name).is_file() for name in modules)):
        return compat / "src"

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=STATE_DIR) as temp:
        staging = Path(temp)
        (staging / "src").mkdir()
        for source in sources:
            shutil.copy2(source, staging / "src" / source.name)
        for patch in patch_files:
            run([require_tool("patch"), "--batch", "--forward", "-p1", "-d", str(staging),
                 "-i", str(patch)], log_path=staging / f"{patch.stem}.log")
        # Drop old bytecode as well as sources when the toolchain or patches change.
        if compat.exists():
            shutil.rmtree(compat)
        staging.rename(compat)
    stamp.write_text(fingerprint)
    return compat / "src"


def cmd_sim(args: argparse.Namespace) -> None:
    source = normalize_source(args.source)
    if source.suffix.lower() != ".py":
        raise FPGAToolError("sim expects a Pypeline .py design")
    if args.board != "basys3":
        raise FPGAToolError("VGA simulation currently supports the basys3 board")
    if args.sim_backend == "hdl":
        from simulation.compiled import simulate
        simulate(args, source, None)
        return
    pipelinec = ensure_pipelinec()
    if getattr(args, "uart_file", None):
        raise FPGAToolError("--uart-file requires the HDL simulation backend")
    compat = prepare_native_runtime(pipelinec)
    cmd = [sys.executable, str(ROOT / "simulation" / "run.py"), str(source),
           "--pipelinec", str(pipelinec), "--compat", str(compat),
           "--out", str(build_dir(args.board, source) / "sim"),
           "--frames", str(args.frames or 1)]
    if args.cycles:
        cmd += ["--cycles", str(args.cycles)]
    if args.vga_mode:
        cmd += ["--vga-mode", args.vga_mode]
    if args.no_open:
        cmd.append("--no-open")
    if args.screenshot:
        cmd += ["--screenshot", str(Path(args.screenshot).expanduser().resolve())]
    run(cmd)


def status_line(label: str, ok: bool, detail: str) -> None:
    mark = "✓" if ok else "✗"
    print(f"{label:<14} {mark} {detail}")


def cmd_doctor(args: argparse.Namespace) -> None:
    board = board_config(args.board)
    print(f"Board: {board['name']}\n")

    podman = shutil.which("podman")
    status_line("Podman", bool(podman), podman or "not found")
    if podman:
        subprocess.run(["podman", "machine", "start"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        info = subprocess.run(["podman", "info"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
        status_line("Podman engine", info.returncode == 0, "available" if info.returncode == 0 else "not running")

    git = shutil.which("git")
    status_line("Git", bool(git), git or "not found")

    loader = shutil.which("openFPGALoader")
    status_line("Programmer", bool(loader), loader or "openFPGALoader not found (build-only is still possible)")

    lock = lock_config()
    print(f"\nPipelineC     {lock['pipelinec']['rev']}")
    print(f"OpenXC7       {lock['openxc7']['rev']}")
    print(f"FPGA           {board['fpga']['part']}")
    print(f"Build output   {bitstream_path(args.board, normalize_source(args.source))}")


def cmd_test(args: argparse.Namespace) -> None:
    """Run the selected workspace project's complete regression suites."""
    project = getattr(args, 'project', None) or 'fpgatool'
    if project == 'asgard':
        root = ROOT.parent.parent / 'projects/asgard'
        run([require_tool('uv'), 'run', '--frozen', '--project', str(root),
             'python', '-m', 'pytest', '-n', '4', '--dist', 'loadfile'], cwd=root)
        return
    if project == 'raster-engine':
        root = ROOT.parent.parent / 'projects/raster-engine'
        run([require_tool('python3'), str(root / 'scripts/test.py')], cwd=root)
        return
    if project in ('font', 'anana-regular'):
        root = ROOT.parent.parent / 'projects/font'
        python = root / '.venv/bin/python'
        if not python.is_file():
            raise FPGAToolError('run the workspace ./setup font first')
        run([str(python), '-m', 'unittest', 'discover', '-s', 'tests', '-v'], cwd=root)
        return
    run([str(ROOT / "test.sh")], cwd=ROOT)
    node = require_tool("node")
    run([node, "--test", str(ROOT / "tools" / "filesystem-visualizer" / "filesystem.test.mjs")], cwd=ROOT)


def cmd_shell(args: argparse.Namespace) -> None:
    ensure_podman()
    ensure_nix_volume()
    pipelinec_dir = ensure_pipelinec()
    cmd = podman_base(pipelinec_dir=pipelinec_dir, interactive=True) + [
        "nix",
        "--extra-experimental-features", "nix-command flakes",
        "develop", "path:/workspace/toolchain",
        "--command", "bash",
    ]
    run(cmd)


def parser() -> argparse.ArgumentParser:
    from qualification import CLI_DESCRIPTIONS, configure_parser as configure_qualification
    from storage_reclaim import configure_parser as configure_storage

    command_parsers = {}

    class CommandParser(argparse.ArgumentParser):
        def parse_args(self, args=None, namespace=None):
            result = super().parse_args(args, namespace)
            if result.command is not None:
                validate_command(result, command_parsers[result.command])
            return result

    p = CommandParser(
        prog="fpga",
        description="ANANA FPGA engineering: build, test, simulate, qualify, and program workspace designs.",
        epilog="Use fpga COMMAND --help for command-specific options. "
               "Builds, tests and simulations do not program a board.",
        allow_abbrev=False,
    )
    p.set_defaults(source=None)
    commands = p.add_subparsers(dest='command', title='commands', metavar='COMMAND',
                                parser_class=argparse.ArgumentParser)
    p.command_parsers = command_parsers

    def command(name, summary, *, description=None, epilog=None):
        child = commands.add_parser(name, help=summary, description=description or summary,
                                    epilog=epilog, allow_abbrev=False)
        command_parsers[name] = child
        return child

    def board(child):
        child.add_argument('--board', default=DEFAULT_BOARD, help=f'board profile (default: {DEFAULT_BOARD})')

    def verbose(child):
        child.add_argument('-v', '--verbose', action='store_true', help='stream full toolchain output and commands')

    def engine(child):
        child.add_argument('--engine', choices=('legacy', 'nix'), default='legacy',
                           help='named-target implementation engine (default: legacy)')

    def capacity(child):
        child.add_argument('--capacity-owner-sha256', metavar='SHA256', help='optional compatibility override for explicit maintenance leases')

    def comb(child):
        child.add_argument('--comb', action='store_true', help='disable PipelineC auto-pipelining for a source build')

    def serial(child):
        child.add_argument('--ftdi-serial', metavar='SERIAL', help='select the USB/JTAG adapter by FTDI serial number')

    test = command('test', 'Run a workspace project’s regression suite.',
                   epilog='For filtered Python tests, use tools/fpgatool/test.sh.')
    test.add_argument('--project', choices=('fpgatool', 'font', 'anana-regular', 'raster-engine', 'asgard'),
                      default='fpgatool', help='project to test (default: fpgatool; anana-regular is an alias for font)')
    verbose(test)

    def build_options(build, developer):
        # argparse renders an optional positional in a mutually exclusive group
        # as optional in the generated usage, even when the group is required.
        build.usage = "%(prog)s SOURCE [options]\n       %(prog)s --target ID [options]"
        selection = build.add_mutually_exclusive_group(required=True)
        selection.add_argument('source', nargs='?', metavar='SOURCE', help='design source (e.g. examples/blink.py)')
        selection.add_argument('--target', metavar='ID', help='named build recipe ID or alias; owns its implementation settings')
        source_options = build.add_argument_group('source build options')
        comb(source_options)
        named_options = build.add_argument_group('named target options')
        engine(named_options)
        capacity(named_options)
        named_options.add_argument('--peak-bytes', type=positive_int, metavar='BYTES',
                                   help='operation allocation bound for a Nix named build')
        build.add_argument('--backend', choices=('openxc7', 'vivado'),
                           help='select a legacy backend (Vivado requires a reviewed recipe; omit for Nix)')
        board(build)
        verbose(build)
        if developer:
            from nix_developer import configure_options
            configure_options(build)
            build.usage += "\n       %(prog)s .#packages.x86_64-linux.NAME [developer options]\n       %(prog)s .#checks.x86_64-linux.NAME [developer options]"

    build_options(command('build', 'Build a Linux Nix stage or check for development (legacy source/target syntax retained).',
                          epilog='Refresh generated target inputs for development. For clean named release builds use fpga build-prod. Example: fpga build .#packages.x86_64-linux.examples--blink--elaborate.'), True)
    build_options(command('build-prod', 'Build a named release or legacy source bitstream without programming hardware.',
                          epilog='Reject stale generated target inputs without modifying them. Use fpga targets to discover recipes.'), False)

    sim = command('sim', 'Simulate a Pypeline design and capture VGA frames.')
    sim.add_argument('source', metavar='SOURCE', help='Pypeline .py design')
    board(sim)
    verbose(sim)
    sim.add_argument('--sim-backend', choices=('hdl', 'python'), default='hdl',
                     help='compiled hardware (default) or native Python debugging')
    sim.add_argument('--frames', type=positive_int, metavar='N',
                     help='stop after N complete frames (default: continuous in HDL, one with --no-open or Python)')
    sim.add_argument('--cycles', type=positive_int, metavar='N', help='maximum clock events before stopping')
    sim.add_argument('--no-open', action='store_true', help='save frames without opening the monitor')
    sim.add_argument('--screenshot', metavar='PNG', help='also save the last complete frame to this PNG path')
    hdl = sim.add_argument_group('HDL simulation options')
    capacity(hdl)
    hdl.add_argument('--uart-file', metavar='FILE', help='send this file as 8-N-1 serial bits to RsRx')
    hdl.add_argument('--uart-baud', type=positive_int, metavar='BAUD', help='UART stimulus baud rate (default: 115200)')
    python = sim.add_argument_group('Python simulation options')
    python.add_argument('--vga-mode', choices=('640x480', '800x600', '1280x720', '1920x1080'),
                        help='override automatically discovered VGA timing')

    listing = command('targets', 'List available named build and simulation recipes.')
    listing.add_argument('--project', metavar='PROJECT', help='filter recipes by owning workspace project')
    listing.add_argument('--check', action='store_true', help='validate the full Git-backed Nix flake registry against the working-tree modules (no builds)')
    listing.add_argument('--json', action='store_true', help='emit resolved Nix target definitions as JSON')
    engine(listing)
    describe = command('describe', 'Show a named recipe and its build settings as JSON.')
    describe.add_argument('source', metavar='TARGET', help='recipe ID or alias')
    engine(describe)

    hardware = 'Requires an APPLEPIE board lease (see fpga lease --help).'
    run_parser = command('run', 'Build a source and load it into volatile FPGA RAM.', epilog=hardware)
    run_parser.add_argument('source', metavar='SOURCE', help='design source (e.g. examples/blink.py)')
    comb(run_parser)
    board(run_parser)
    verbose(run_parser)

    load = command('load', 'Load an existing bitstream into volatile FPGA RAM.', epilog=hardware)
    program = command('program', 'Write an existing bitstream to persistent flash.', epilog=hardware)
    for child in (load, program):
        child.add_argument('source', metavar='BITSTREAM', help='existing .bit file')
        board(child)
        verbose(child)

    data = command('program-data', 'Write and verify raw bytes in user-data flash.',
                   epilog=hardware + ' Without --live, the FPGA may be reset.')
    data.add_argument('source', metavar='FILE', help='local binary or data file')
    board(data)
    verbose(data)
    serial(data)
    data.add_argument('--offset', type=parse_offset, metavar='BYTES',
                      help='flash byte offset (decimal or 0x-prefixed hex; default: board user-data start)')
    live = data.add_argument_group('live programming options')
    live.add_argument('--live', action='store_true', help='use the resident JTAG flash bridge without resetting the FPGA')
    live.add_argument('--reload', action='store_true', help='with --live, request device validation/reload and wait for acknowledgement')
    live.add_argument('--reload-timeout', type=positive_int, metavar='SECONDS',
                      help='maximum wait for --reload acknowledgement (default: 3 seconds)')

    file_parser = command('program-file', 'Upload a named file to the live flash mini-filesystem.',
                          epilog=hardware + ' Requires a resident live-flash bridge; addresses are allocated automatically.')
    file_parser.add_argument('source', metavar='FILE', help='local file to upload')
    board(file_parser)
    verbose(file_parser)
    serial(file_parser)
    file_parser.add_argument('--name', metavar='NAME', help='stored UTF-8 filename (default: local basename; max 32 bytes)')
    file_parser.add_argument('--type', choices=('blob', 'text', 'font', 'scene'), default='text',
                             help='object type metadata (default: text)')
    file_parser.add_argument('--format-filesystem', action='store_true',
                             help='reset the filesystem index, discarding filenames but preserving existing blob sectors')
    file_parser.add_argument('--reload-timeout', type=positive_int, default=3, metavar='SECONDS',
                             help='maximum wait for filesystem reload acknowledgement (default: 3 seconds)')

    for name, description in CLI_DESCRIPTIONS.items():
        configure_qualification(command(name, description), name, positive_int)

    lease = command('lease', 'Manage exclusive APPLEPIE board access.',
                    epilog='Use fpga lease ACTION --help for action-specific options.')
    actions = lease.add_subparsers(dest='action', required=True, title='actions', metavar='ACTION')
    checkout = actions.add_parser('checkout', help='Request or resume checkout of a board lease.', allow_abbrev=False)
    checkout.add_argument('--thread-id', required=True, help='actual T3 thread ID')
    checkout.add_argument('--display-name', required=True, help='thread name displayed to the operator')
    for action, summary in (
        ('status', 'Show this session’s board access and queue status.'),
        ('check-in', 'Release the current session’s board lease.'),
        ('cancel', 'Cancel a queued checkout request.'),
    ):
        actions.add_parser(action, help=summary, description=summary, allow_abbrev=False)
    configure_storage(command('storage', 'Inspect, admit, or reclaim FPGA build storage.'))

    doctor = command('doctor', 'Check the toolchain, board, and expected build path.')
    doctor.add_argument('source', nargs='?', default=str(DEFAULT_SOURCE), metavar='SOURCE',
                        help='design used to report the expected build path (default: examples/blink.py)')
    board(doctor)
    verbose(command('shell', 'Open a shell in the pinned FPGA toolchain.'))
    return p


def validate_command(args: argparse.Namespace, p: argparse.ArgumentParser) -> None:
    """Validate dependencies between options before discovery or execution."""
    if args.command in ('build', 'build-prod'):
        if args.command == 'build' and args.source and args.source.startswith('.#'):
            from nix_developer import validate_installable
            try: validate_installable(args.source)
            except ValueError as exc: p.error(str(exc))
            if args.target or args.engine != 'legacy' or args.backend or args.capacity_owner_sha256 or args.comb or args.board != DEFAULT_BOARD or args.verbose:
                p.error('Nix development uses only developer options; see fpga build --help')
            return
        if any(getattr(args, name, None) is not None for name in ('seconds', 'profile', 'no_link', 'print_build_logs', 'no_export')):
            p.error('developer options require a local Linux flake installable')
        if args.command == 'build-prod' and args.source and args.source.startswith('.#'):
            p.error('use fpga build for a Nix flake installable')
        if args.engine == 'nix' and not args.target:
            p.error('--engine nix requires --target')
        if args.engine == 'nix' and args.backend is not None:
            p.error('the Nix target owns its backend; omit --backend')
        if args.peak_bytes is not None and not (args.engine == 'nix' and args.target and args.capacity_owner_sha256):
            p.error('--peak-bytes is only supported with an explicit legacy capacity lease')
        if args.capacity_owner_sha256 is not None and not args.target:
            p.error('--capacity-owner-sha256 requires --target')
        if args.target is not None and args.comb:
            p.error('--comb requires a source build; the target owns its implementation recipe')
        # Named and backend-selected source builds read the entire live registry.
        # Do not run this for help, malformed arguments, or raw source builds.
        if args.target is not None or args.backend is not None:
            from generate_inputs import ClosureError, prepare_build_inputs
            try:
                prepare_build_inputs(ROOT.parent.parent, check=args.command == 'build-prod')
            except (ClosureError, OSError, subprocess.SubprocessError) as exc:
                p.error(str(exc))
        if args.target is not None:
            from recipes import RecipeError
            from targets import registry_for
            try:
                registry_for(args.engine).resolve(args.target)
            except (RecipeError, OSError, subprocess.SubprocessError) as exc:
                p.error(str(exc))
    elif args.command == 'program-data':
        if args.reload and not args.live:
            p.error('--reload requires --live')
        if args.reload_timeout is not None and not args.reload:
            p.error('--reload-timeout requires --reload')
        if args.reload_timeout is None:
            args.reload_timeout = 3
    elif args.command == 'sim':
        if args.sim_backend == 'hdl' and args.vga_mode is not None:
            p.error('--vga-mode requires --sim-backend python')
        if args.sim_backend == 'python' and any(value is not None for value in
                (args.capacity_owner_sha256, args.uart_file, args.uart_baud)):
            p.error('--capacity-owner-sha256, --uart-file and --uart-baud require --sim-backend hdl')
        if args.uart_baud is not None and args.uart_file is None:
            p.error('--uart-baud requires --uart-file')
        if args.uart_baud is None:
            args.uart_baud = 115200


def main() -> int:
    global VERBOSE
    p = parser()
    args = p.parse_args()
    VERBOSE = getattr(args, 'verbose', False)
    if args.command is None:
        p.print_help()
        return 0
    if args.command == 'build' and args.source and args.source.startswith('.#'):
        from nix_developer import run_cli
        return run_cli(args, args.source)
    if args.command == 'storage':
        from storage_reclaim import run_cli
        return run_cli(args, p.command_parsers[args.command])
    if args.command == 'lease':
        try:
            lease_command(args)
            return 0
        except LeaseError as exc:
            print(f'fpgatool: {exc}', file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            return 130
    if args.command in ('qualify', 'qualify-physical', 'qualify-observe'):
        from qualification import run_cli, QualificationError
        from recipes import RecipeError
        try:
            return run_cli(sys.modules[__name__], args.command, args, p.command_parsers[args.command])
        except (QualificationError, RecipeError, FPGAToolError, OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            print(f'fpgatool: qualification error: {exc}', file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            return 130
    try:
        from recipes import RecipeError
        from targets import list_targets, describe_target
        {
            "targets": lambda a: list_targets(a.project, engine=a.engine, check=a.check, as_json=a.json),
            "describe": lambda a: describe_target(sys.modules[__name__], a.source, engine=a.engine),
            "test": cmd_test,
            "build": cmd_build,
            "build-prod": cmd_build,
            "load": cmd_load,
            "run": cmd_run,
            "sim": cmd_sim,
            "program": cmd_program,
            "program-data": cmd_program_data,
            "program-file": cmd_program_file,
            "doctor": cmd_doctor,
            "shell": cmd_shell,
        }[args.command](args)
        return 0
    except (FPGAToolError, LeaseError, OSError, subprocess.SubprocessError, RecipeError) as exc:
        print(f"fpgatool: error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    # Helpers share this orchestrator's configuration and exception type.
    sys.modules["fpgatool"] = sys.modules[__name__]
    raise SystemExit(main())
