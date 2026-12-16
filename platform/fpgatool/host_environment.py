"""Canonical host paths and low-level environment access."""
from pathlib import Path
import shutil
import subprocess
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / name) for name in ('platform', 'hardware/python')]
from fpga_contracts.configuration import load_toml, board_config as evaluate_board
from fpga_contracts.errors import FPGAToolError

ROOT = Path(__file__).resolve().parent
WORKSPACE = ROOT.parent.parent
STATE_DIR = ROOT / '.fpgatool'
CACHE_DIR = STATE_DIR / 'cache'
BUILD_ROOT = ROOT / 'build'
TOOLCHAIN_DIR = WORKSPACE / 'toolchains/fpgatool/toolchain'
LOCK_FILE = TOOLCHAIN_DIR.parent / 'toolchain.lock.toml'

def lock_config(*, path=None):
    return load_toml(LOCK_FILE if path is None else path)

def board_config(name, *, workspace=None):
    return evaluate_board(WORKSPACE if workspace is None else workspace, name)

def require_tool(name):
    path = shutil.which(name)
    if path is None:
        raise FPGAToolError(f'required host tool not found on PATH: {name}')
    return path

def output(cmd, *, cwd=None):
    return subprocess.check_output(cmd, cwd=cwd, text=True).strip()

def build_dir(board, source):
    return BUILD_ROOT / board / source.stem
