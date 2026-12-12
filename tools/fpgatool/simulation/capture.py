"""Registered UART fixture: four HDL frames and a blank no-UART control.

The assertion is a nonblank pixel difference, not exact rendered text.
"""
from argparse import Namespace
import hashlib
import json
import math
from pathlib import Path
import sys

ASSERTION = 'four complete frames, final frame differs from no-UART control; not exact text comparison'


def identity(path, root=None):
    return dict(path=str(path.relative_to(root)) if root else str(path),
                bytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())


def capture_metrics(directory):
    from PIL import Image, ImageChops
    with Image.open(directory/'frame.png') as stimulated, Image.open(directory/'control/frame.png') as blank:
        frame, control = stimulated.convert('RGB'), blank.convert('RGB')
        if frame.size != control.size or frame.size != (1920,1080):
            raise ValueError('incorrect HDL frame dimensions')
        difference = ImageChops.difference(frame, control)
        changed = sum(n for n, color in difference.getcolors(maxcolors=1920*1080) if color != (0,0,0))
        return dict(size=list(frame.size), colors=len(frame.getcolors(maxcolors=1920*1080) or []),
                    blank_colors=len(control.getcolors(maxcolors=1920*1080) or []), changed_pixels=changed)


def verify(directory):
    from PIL import Image
    for base in (directory, directory/'control'):
        capture = json.loads((base/'capture.json').read_text())
        expected = dict(backend='hdl', frames=4, width=1920, height=1080)
        if any(type(capture.get(k)) is not type(v) or capture[k] != v for k,v in expected.items()):
            raise ValueError('missing four complete 1080p HDL frames')
        elapsed = capture.get('elapsed_seconds')
        if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed <= 0:
            raise ValueError('invalid capture duration')
        frames = sorted(base.glob('frame-[0-9][0-9][0-9][0-9].png'))
        if [p.name for p in frames] != [f'frame-{i:04d}.png' for i in range(1,5)]:
            raise ValueError('incomplete retained HDL frames')
        if (base/'frame.png').read_bytes() != frames[-1].read_bytes():
            raise ValueError('final frame differs from retained fourth frame')
        for path in frames:
            with Image.open(path) as frame:
                if frame.size != (1920,1080):
                    raise ValueError('incorrect retained frame dimensions')
                if base != directory and frame.convert('RGB').getbbox() is not None:
                    raise ValueError('no-UART control is not black')
    metrics = capture_metrics(directory)
    if metrics['colors'] < 2 or metrics['blank_colors'] != 1 or metrics['changed_pixels'] <= 0:
        raise ValueError('no visible pattern in capture')
    return metrics


def main():
    from simulation.compiled import launch
    binary, stimulus, directory = map(Path, sys.argv[1:])
    args = Namespace(source='uart-text-capture', no_open=True, frames=4, cycles=100_000_000,
                     uart_file=str(stimulus), uart_baud=115200, screenshot=None)
    # Only used inside the immutable Nix check; host callers require admission.
    launch(binary, args, directory, admission=None)
    args.uart_file = None
    launch(binary, args, directory/'control', admission=None)
    metrics = verify(directory)
    (directory/'pixel-check.json').write_text(json.dumps(metrics, sort_keys=True)+'\n')
    files = sorted(p for p in directory.rglob('*') if p.is_file())
    elaboration = Path((binary.parent.parent/'elaboration').read_text().strip())
    proof = dict(schema=1, assertion=ASSERTION, baud=115200, cycles=100_000_000,
                 stimulus=identity(stimulus), executable=identity(binary),
                 elaboration=str(elaboration), rtl=identity(elaboration/'top.v'),
                 compiler=json.loads((elaboration/'compiler-identity.json').read_text()),
                 driver=identity(binary.parent.parent/'driver.cpp'),
                 inputs=json.loads((binary.parent.parent/'inputs.json').read_text()),
                 compilation=json.loads((binary.parent.parent/'compilation-inputs.json').read_text()),
                 pixels=metrics, files=[identity(p, directory) for p in files])
    (directory/'verification.json').write_text(json.dumps(proof, indent=2, sort_keys=True)+'\n')


if __name__ == '__main__':
    main()
