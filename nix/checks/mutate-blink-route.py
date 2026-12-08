"""Deliberately reseal a live route with a single bad timing claim."""
import importlib.util
from pathlib import Path
import shutil
import sys

spec = importlib.util.spec_from_file_location('bundle', sys.argv[1])
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)
source, out = map(Path, sys.argv[2:4])
mode = sys.argv[4]
manifest = bundle.verify(source, 'route', 'xc7a35tcpg236-1')
out.mkdir()
for name in bundle.inventory(source):
    bundle.copy(source/name, out/name)
if mode == 'hold':
    path = out/'reports/route.log'
    text = path.read_text()
    end = 'Info: Program finished normally.'
    if text.count(end) != 1:
        raise ValueError('expected one final routing completion')
    path.write_text(text.replace(end, 'Info: 1 Hold/min time violations (showing 1 worst paths):\n'+end))
elif mode == 'clock':
    path = out/'reports/timing.json'
    report = bundle.load(path)
    if not report['fmax']:
        raise ValueError('expected live clock evidence')
    report['fmax'].clear()
    bundle.write(path, report)
else:
    raise ValueError(mode)
manifest['artifacts'] = list(bundle.inventory(out).values())
bundle.write(out/'stage-manifest.json', manifest)
bundle.verify(out, 'route', 'xc7a35tcpg236-1')
