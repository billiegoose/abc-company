"""Bind successful route acceptance to packing and publish verified bitstream evidence."""
import hashlib
import re
import importlib.util
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'toolchains/fpgatool/toolchain/openxc7'))
from acceptance import check_device

spec = importlib.util.spec_from_file_location('bundle', Path(__file__).with_name('implementation-bundle.py'))
bundle = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bundle)


def identity(root):
    return {'storePath': str(root), 'manifestSha256': bundle.sha(root/'stage-manifest.json')}


def gate(mapped, routed, accepted, part, recipe_file):
    bundle.verify(mapped, 'map', part)
    route = bundle.verify(routed, 'route', part)
    admission = bundle.verify(accepted, 'accept', part)
    if admission['inputs'] != dict(mapped=identity(mapped), routed=identity(routed)):
        raise ValueError('acceptance manifest does not bind exact packing inputs')
    report = bundle.load(accepted/'acceptance.json')
    expected = dict(schema=1, stage='accept', status='passed', device=part,
                    recipe_sha256=bundle.sha(recipe_file),
                    mapped=str(mapped), routed=str(routed), seed=route['options']['seed'],
                    mapped_manifest_sha256=bundle.sha(mapped/'stage-manifest.json'),
                    route_manifest_sha256=bundle.sha(routed/'stage-manifest.json'),
                    fasm_sha256=bundle.sha(routed/'top.fasm'))
    if any(report.get(k) != v for k, v in expected.items()) or route['inputs']['upstream'] != identity(mapped):
        raise ValueError('acceptance does not bind exact packing inputs')
    return report


def prepare(mapped, routed, accepted, scratch, part, recipe_file):
    gate(mapped, routed, accepted, part, recipe_file)
    top = scratch/'pipelinec/top'
    bundle.copy(mapped/'netlist.json', top/'top.json')
    bundle.copy(routed/'top.fasm', top/'top.fasm')


def configuration(data):
    """Exclude only the pre-sync header, preserving the entire packet stream."""
    header, sync, payload = data.partition(bytes.fromhex('aa995566'))
    if not sync or not payload or len(payload) % 4:
        raise ValueError('invalid Series-7 configuration packet stream')
    return dict(configurationSha256=hashlib.sha256(payload).hexdigest(), configurationBytes=len(payload),
                headerSha256=hashlib.sha256(header).hexdigest(), headerHex=header.hex())


def publish(mapped, routed, accepted, native, out, receipt, log, recipe_file):
    manifest = bundle.load(receipt)
    part = manifest['device']
    gate(mapped, routed, accepted, part, recipe_file)
    top = native/'pipelinec/top'
    check_device(top/'top.bit', part)
    bit = (top/'top.bit').read_bytes()
    evidence = dict(configuration(bit), bitstreamSha256=hashlib.sha256(bit).hexdigest(),
                    bitstreamBytes=len(bit), device=part, deviceIdentity='passed', physicalQualification='not-performed')
    if not (top/'top.frames').stat().st_size:
        raise ValueError('empty packed frames')
    stem = bundle.load(recipe_file)['implementation']['bitstream']
    if not re.fullmatch(r'[A-Za-z0-9_-]+', stem):
        raise ValueError('invalid bitstream name')
    out.mkdir()
    for src, dest in [(top/'top.bit', stem+'.bit'), (top/'top.frames', 'top.frames'),
                      (top/'top.fasm', 'packed.fasm'), (accepted/'acceptance.json', 'acceptance.json'),
                      (log, 'reports/pack.log')]:
        bundle.copy(src, out/dest)
    bundle.write(out/'bitstream-identity.json', evidence)
    manifest['inputs'] = dict(mapped=identity(mapped), routed=identity(routed),
                              accepted=dict(identity(accepted), acceptanceSha256=bundle.sha(accepted/'acceptance.json')))
    bundle.write(out/'input-receipt.json', manifest)
    manifest.update(status='succeeded', artifacts=list(bundle.inventory(out).values()))
    bundle.write(out/'stage-manifest.json', manifest)


if __name__ == '__main__':
    action, *args = sys.argv[1:]
    if action == 'prepare':
        prepare(*map(Path, args[:-2]), args[-2], Path(args[-1]))
    elif action == 'publish':
        publish(*map(Path, args))
    else:
        raise ValueError(action)
