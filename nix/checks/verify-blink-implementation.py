"""Replay native route acceptance against separate immutable stage outputs."""
import importlib.util
import json
from pathlib import Path
import shutil
import sys
import tempfile
import tomllib
from types import SimpleNamespace

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root/'tools/fpgatool'))
from implementation import generic_route_acceptance
from recipes import parse_implementation, parse_acceptance

spec = importlib.util.spec_from_file_location('bundle', root/'nix/packages/implementation-bundle.py')
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


def check(mapped, routed):
    raw = tomllib.loads((root/'tools/fpgatool/targets/blink/target.toml').read_text())
    impl = parse_implementation(raw['implementation'], raw['backend'])
    recipe = SimpleNamespace(id=raw['id'], implementation=impl, acceptance=parse_acceptance(raw['acceptance'], impl))
    part = 'xc7a35tcpg236-1'
    m = bundle.verify(mapped, 'map', part)
    r = bundle.verify(routed, 'route', part)
    if r['inputs']['upstream'] != {'storePath': str(mapped), 'manifestSha256': bundle.sha(mapped/'stage-manifest.json')}:
        raise ValueError('route does not bind the supplied mapped bundle')
    if m['options']['transforms'] != list(impl.transforms) or r['options']['timingModel'] != impl.timing_model:
        raise ValueError('unexpected implementation options')
    with tempfile.TemporaryDirectory() as temp:
        native = Path(temp)
        top = native/'pipelinec/top'
        top.mkdir(parents=True)
        for src, dst in [(mapped/'netlist.json', top/'top.json'), (routed/'routed.json', top/'routed.json'), (routed/'reports/timing.json', top/'timing.json'), (routed/'reports/route.log', native/'route.log')]:
            shutil.copyfile(src, dst)
        evidence = generic_route_acceptance(native, recipe)
    report = bundle.load(routed/'reports/timing.json')
    return {'seed': r['options']['seed'], 'mapped': str(mapped), 'routed': str(routed), 'clocks': report['fmax'], 'fasm_sha256': bundle.sha(routed/'top.fasm'), 'mapped_manifest_sha256': bundle.sha(mapped/'stage-manifest.json'), 'route_manifest_sha256': bundle.sha(routed/'stage-manifest.json'), 'evidence': evidence}


if __name__ == '__main__':
    print(json.dumps(check(Path(sys.argv[1]), Path(sys.argv[2])), indent=2, sort_keys=True))
