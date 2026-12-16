"""Compatibility import for the authoritative board configuration reader."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'platform'))
from fpga_contracts import nix_boards as implementation
sys.modules[__name__] = implementation
