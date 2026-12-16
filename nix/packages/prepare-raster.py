"""Prepare the canonical scene-independent raster runtime in a fresh output."""
import hashlib
import importlib.util
import json
from pathlib import Path
import shutil
import sys


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}


def prepare(source, out, script, entry):
    sys.path.insert(0, str(source/"projects/raster-engine"))
    spec = importlib.util.spec_from_file_location('raster_prepare', source/script)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    out.mkdir()
    shutil.copytree(source/'hardware', out/'hardware')
    shutil.copytree(source/'projects/anana-i', out/'projects/anana-i')
    generated = module.prepare_immutable((out/entry).parent, out/'runtime-metadata')
    if generated != out/entry:
        raise ValueError('unexpected generated raster entry')
    directory = generated.parent
    if (directory/'fpga/font.bin').exists() or (directory/'fpga/scene.bin').exists():
        raise ValueError('runtime preparation must not embed assets')
    for original, staged in [('projects/font/exports/Anana-Regular-v2.bin', 'fonts/Anana-Regular-v2.bin'),
                             ('projects/raster-engine/scene-font-metrics.json', 'scene-font-metrics.json')]:
        if (source/original).read_bytes() != (directory/staged).read_bytes():
            raise ValueError('raster asset staging differs: '+original)
    receipt = dict(schema=1, stage='prepare', entry=entry, source=str(source),
                   inputs=hashes(source), outputs=hashes(out), scene='runtime-only', font='runtime-only')
    (out/'preparation-receipt.json').write_text(json.dumps(receipt, sort_keys=True, indent=2)+'\n')


if __name__ == '__main__':
    prepare(Path(sys.argv[1]), Path(sys.argv[2]), *sys.argv[3:])
