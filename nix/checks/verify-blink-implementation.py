"""Replay native route acceptance against separate immutable stage outputs."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root/'tools/fpgatool'))
from implementation import generic_route_acceptance
from recipes import parse_implementation, parse_acceptance
from transforms import config_for, evidence_files

spec = importlib.util.spec_from_file_location('bundle', root/'nix/packages/implementation-bundle.py')
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


def check(mapped, routed, *, raw):
    impl = parse_implementation(raw['implementation'], raw['backend'])
    recipe = SimpleNamespace(id=raw['id'], implementation=impl, acceptance=parse_acceptance(raw['acceptance'], impl))
    part = 'xc7a35tcpg236-1'
    m = bundle.verify(mapped, 'map', part)
    r = bundle.verify(routed, 'route', part)
    if r['inputs']['upstream'] != {'storePath': str(mapped), 'manifestSha256': bundle.sha(mapped/'stage-manifest.json')}:
        raise ValueError('route does not bind the supplied mapped bundle')
    expected_map = json.loads(json.dumps(config_for(impl)))
    if m['options'] != expected_map or r['options']['timingModel'] != impl.timing_model or r['options']['pinAudit'] != bool(impl.verify):
        raise ValueError('unexpected implementation options')
    for name in ('pins.xdc', 'clocks.py', 'clocks.json'):
        if bundle.sha(mapped/name) != bundle.sha(routed/name):
            raise ValueError('route constraint handoff differs: '+name)
    with tempfile.TemporaryDirectory() as temp:
        native = Path(temp)
        top = native/'pipelinec/top'
        top.mkdir(parents=True)
        for src, dst in [(mapped/'netlist.json', top/'top.json'), (routed/'routed.json', top/'routed.json'), (routed/'reports/timing.json', top/'timing.json'), (routed/'reports/route.log', native/'route.log')]:
            bundle.copy(src, dst)
        for relative in evidence_files(impl):
            name = Path(relative).name
            bundle.copy(mapped/'reports/mapping'/name, native/relative)
        if impl.verify:
            bundle.copy(routed/'reports/package_pins.csv', top/'package_pins.csv')
        evidence = generic_route_acceptance(native, recipe)
    report = bundle.load(routed/'reports/timing.json')
    return {'schema': 1, 'stage': 'accept', 'status': 'passed', 'device': part, 'seed': r['options']['seed'], 'mapped': str(mapped), 'routed': str(routed), 'clocks': report['fmax'], 'fasm_sha256': bundle.sha(routed/'top.fasm'), 'mapped_manifest_sha256': bundle.sha(mapped/'stage-manifest.json'), 'route_manifest_sha256': bundle.sha(routed/'stage-manifest.json'), 'evidence': evidence}


def check_file(mapped, routed, recipe_file):
    evidence = check(mapped, routed, raw=bundle.load(recipe_file))
    evidence['recipe_sha256'] = bundle.sha(recipe_file)
    return evidence


def publish(mapped, routed, out, receipt, recipe_file):
    evidence = check_file(mapped, routed, recipe_file)
    manifest = bundle.load(receipt)
    manifest['inputs'] = {name: {'storePath': str(path), 'manifestSha256': bundle.sha(path/'stage-manifest.json')}
                          for name, path in [('mapped', mapped), ('routed', routed)]}
    out.mkdir()
    bundle.write(out/'acceptance.json', evidence)
    bundle.write(out/'input-receipt.json', manifest)
    manifest.update(status='succeeded', artifacts=list(bundle.inventory(out).values()))
    bundle.write(out/'stage-manifest.json', manifest)


if __name__ == '__main__':
    if len(sys.argv) == 6:
        publish(*map(Path, sys.argv[1:]))
    else:
        print(json.dumps(check_file(*map(Path, sys.argv[1:])), indent=2, sort_keys=True))
