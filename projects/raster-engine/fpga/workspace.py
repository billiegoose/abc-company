"""Resolve first-party workspace dependencies without requiring PATH symlinks."""
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
WORKSPACE = ROOT.parent.parent


def fpgatool_command():
    launcher = WORKSPACE / 'fpga'
    return str(launcher) if launcher.is_file() else 'fpgatool'


def resolve_tool_root():
    candidate = WORKSPACE / 'tools/fpgatool'
    if (candidate / 'fpgatool.py').is_file():
        return candidate
    executable = shutil.which('fpgatool')
    if executable:
        candidate = Path(executable).resolve().parent
        if (candidate / 'fpgatool.py').is_file():
            return candidate
    raise ValueError('Cannot locate workspace fpgatool; run the root ./setup')


def font_root():
    candidate = WORKSPACE / 'libs/anana-regular'
    return candidate if (candidate / 'generate_font.py').is_file() else ROOT.parent / 'anana-regular'
