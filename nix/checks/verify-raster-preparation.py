"""Check exact staged inputs, canonical overlay and independent RFV2 asset."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def inventory(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}


def check(source, prepared):
    receipt = json.loads((prepared/'preparation-receipt.json').read_text())
    assert receipt['inputs'] == inventory(source)
    files = inventory(prepared)
    files.pop('preparation-receipt.json')
    assert receipt['outputs'] == files
    assert receipt['scene'] == receipt['font'] == 'runtime-only'
    entry = prepared/receipt['entry']
    staged = entry.parent
    project = source/'projects/raster-engine'
    # This check must actually exercise immutable store inputs.
    for p in (project/'fpga').glob('*.py'):
        assert p.stat().st_mode & 0o222 == 0, p
    for p in (project/'firmware/fpga').glob('*.py'):
        expected = p.read_text().replace('from firmware.fpga.', 'from fpga.').replace('from compiler.', 'from ').replace('from compiler import ', 'import ')
        assert expected == (staged/'fpga'/p.name).read_text(), p.name
    assert (project/'scene-font-metrics.json').read_bytes() == (staged/'scene-font-metrics.json').read_bytes()
    assert (source/'projects/font/exports/Anana-Regular-v2.bin').read_bytes() == (staged/'fonts/Anana-Regular-v2.bin').read_bytes()
    assert not (staged/'fpga/font.bin').exists() and not (staged/'fpga/scene.bin').exists()
    assert (prepared/'hardware/python/hardware/font_v2/memory.py').is_file()
    subprocess.run([sys.executable, '-B', '-c', 'from fpga.font_v2 import load_font; assert len(load_font().binary) == 4256'], cwd=staged, check=True)


if __name__ == '__main__':
    check(*map(Path, sys.argv[1:]))
