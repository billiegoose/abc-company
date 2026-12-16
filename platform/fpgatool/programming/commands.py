"""Construct programmer arguments without importing the CLI."""
from pathlib import Path
import host_environment
from fpga_contracts.errors import FPGAToolError

def openfpgaloader_command(board: dict, bitstream: Path, *, persistent: bool, require_tool=host_environment.require_tool) -> list[str]:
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
        cmd.extend(["-f", "--verify"])
    cmd += ["--bitstream", str(bitstream)]
    return cmd
