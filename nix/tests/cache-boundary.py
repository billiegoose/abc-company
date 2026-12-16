#!/usr/bin/env python3
"""Measure real Nix graph identities under isolated Git-visible mutations.

Run from a clean, dedicated task worktree. No build, hardware or guest access.
Every edit is restored even on failure; never run against a user's dirty tree.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from contextlib import contextmanager

ROOT = Path(__file__).resolve().parents[2]
NIX = ['nix', '--extra-experimental-features', 'nix-command flakes', '--offline', '--option', 'eval-cache', 'false', 'eval', '--read-only', '--no-update-lock-file', '--json']
ROWS = 'p: builtins.mapAttrs (_: v: { drv = v.drvPath; output = v.outPath; }) p'


def run(*args):
    return subprocess.check_output(args, cwd=ROOT, text=True)


def evaluate(attr, apply):
    return json.loads(run(*NIX, '.#'+attr, '--apply', apply))


def graph(*, check_oracles=True):
    result = evaluate('packages.x86_64-linux', ROWS)
    if check_oracles:
        result.update({'check:'+k:v for k,v in evaluate('checks.x86_64-linux', ROWS).items()})
    # Exercise the actual host-generated development HDL request, not merely
    # the registered capture graph. Intercept realization only after the
    # normal source selector constructs the exact Nix expression.
    sys.path.insert(0, str(ROOT/'platform/fpgatool'))
    from simulation.nix import elaborate
    from unittest.mock import patch
    with patch('nix_developer.build') as build:
        build.side_effect = lambda *a, **kw: (_ for _ in ()).throw(StopIteration(kw['apply']))
        try:
            elaborate(ROOT/'platform/fpgatool/cache_boundary_design.py', SimpleNamespace(peak=1))
        except StopIteration as exc:
            expression = str(exc.value)
        else:
            raise AssertionError('expected development evaluation request')
    drv = json.loads(run(*NIX, '--impure', '.#fpgaSimulation.x86_64-linux', '--apply', expression))
    result['development:simulation'] = {'drv':drv}
    from nix_targets import discover
    from vivado_nix import graph as private_graph, semantic_source, TARGETS
    registry, raw = discover(ROOT)
    # Fixed private input fixture: actual evaluated graph, without vendor execution
    # or changing the operator's enrolled proprietary installation receipt.
    for target in sorted(TARGETS):
        result['private:'+target] = {
            'graph': private_graph(ROOT, raw[target], {'sha256':'a'*64}),
            'source': semantic_source(ROOT, registry.resolve(target))['input_sha256'],
        }

    import fpgatool as tool
    from qualification import semantic_qualification
    for recipe in registry.recipes:
        result['qualification:'+recipe.id] = {'sha256': semantic_qualification(tool, recipe)['sha256']}
    return result


@contextmanager
def mutation(path, change):
    path = ROOT/path
    original = path.read_bytes() if path.exists() else None
    try:
        updated = change(original or b'')
        assert updated != original, f'mutation did not change {path}'
        path.write_bytes(updated)
        if original is None:
            run('git', 'add', '-N', '--', str(path))
        yield
    finally:
        if original is None:
            run('git', 'reset', '--', str(path))
            path.unlink(missing_ok=True)
        else:
            path.write_bytes(original)


def delta(before, after):
    assert before.keys() == after.keys(), 'graph inventory changed'
    return sorted(k for k in before if before[k] != after[k])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--alternate-compiler', type=Path, help='JSON from nix flake prefetch for a different PipelineC revision')
    args = parser.parse_args()
    if run('git', 'status', '--porcelain'):
        raise SystemExit('requires clean dedicated worktree')
    with mutation('platform/fpgatool/cache_boundary_design.py', lambda _: (ROOT/'platform/fpgatool/examples/vga_test_bars.py').read_bytes()):
        run_probes(args)
    assert not run('git','status','--porcelain')


def run_probes(args):
    base = graph()
    results = {'baseline':base, 'probes':{}}
    def probe(label, path, change, *, expected=None, check_oracles=True):
        with mutation(path, change):
            after = graph(check_oracles=check_oracles)
            reference = base if check_oracles else {k:v for k,v in base.items() if not k.startswith('check:')}
            changed = delta(reference, after)
        results['probes'][label] = {'file':path, 'changed':changed, 'identities':{k:after[k] for k in changed}}
        print(label, len(changed), flush=True)
        if expected is not None:
            assert changed == ['check:target-modules'], (label,changed)
        return changed
    comment = lambda data: data+b'\n# cache-boundary host-only probe\n'
    cli = 'platform/fpgatool/fpgatool.py'
    with mutation('platform/fpgatool/cache_boundary_host_feature.py', lambda _: b'def run(args):\n    print("host-only feature works")\n'):
        def feature(data):
            data = data.replace(b'    listing = command(\'targets\'', b'    command(\'cache-boundary-probe\', \'Host-only diagnostic feature.\')\n    listing = command(\'targets\'')
            return data.replace(b'    if args.command == \'storage\':', b'    if args.command == \'cache-boundary-probe\':\n        from cache_boundary_host_feature import run\n        run(args)\n        return 0\n    if args.command == \'storage\':',1)
        with mutation(cli, feature):
            assert run('./fpga','cache-boundary-probe').strip() == 'host-only feature works'
            after = graph()
            changed = delta(base, after)
            results['probes']['new-cli-feature'] = {'changed':changed, 'identities':{k:after[k] for k in changed}}
            print('new-cli-feature',len(changed),flush=True)
            assert changed == ['check:target-modules'], changed
    for label,path in [('cli-help',cli),('host-registry','platform/fpgatool/recipes.py'),('launcher','platform/fpgatool/fpgatool.sh'),('guard','platform/fpgatool/build_guard.py'),('broker-client','platform/fpgatool/applepie.py'),('broker','platform/lab_broker/lab_broker/broker.py'),('camera-client','apps/applepie/Sources/ApplePieCore/HeadlessBrokerClient.swift'),('reclamation','platform/fpgatool/storage_reclaim.py'),('logging','platform/fpgatool/bounded_podman.py'),('compression','platform/fpgatool/netlist_compression.py'),('documentation','platform/fpgatool/README.md')]:
        change = (lambda d: d+b'\n// cache-boundary probe\n') if path.endswith('.swift') else comment
        if label == 'cli-help':
            change = lambda d:d.replace(b'List available named build and simulation recipes.',b'List all available named build and simulation recipes.')
        probe(label,path,change,expected=[])
    changed = probe('native-verifier', 'platform/fpgatool/tests/test_peripheral_demos.py', comment)
    assert 'qualification:examples/blink' in changed
    assert all(k.startswith(('check:', 'qualification:')) for k in changed), changed
    if args.alternate_compiler:
        alternate = json.loads(args.alternate_compiler.read_text())
        old = json.loads((ROOT/'flake.lock').read_text())['nodes']['pipelinec']['locked']['rev']
        new = alternate['locked']['rev']
        assert new != old and alternate['locked']['repo'] == 'PipelineC' and alternate['locked']['owner'] == 'billiegoose'
        def lock(data):
            value = json.loads(data)
            row = value['nodes']['pipelinec']
            row['locked'].update(rev=new, lastModified=alternate['locked']['lastModified'], narHash=alternate['hash'])
            row['original']['rev'] = new
            return (json.dumps(value, indent=2)+'\n').encode()
        with mutation('flake.nix', lambda data: data.replace(old.encode(), new.encode())):
            with mutation('toolchains/fpgatool/toolchain.lock.toml', lambda data: data.replace(old.encode(), new.encode())):
                with mutation('flake.lock', lock):
                    # Historical compiler-oracle assertions deliberately bind the
                    # production pin. Test all actual package and private graphs.
                    after = graph(check_oracles=False)
        reference = {k:v for k,v in base.items() if not k.startswith('check:')}
        changed = delta(reference, after)
        assert 'examples--blink--elaborate' in changed and 'examples--blink--bitstream' in changed
        assert all('component--fixture-'+name not in changed for name in ('a','b','c'))
        assert 'machine--abc--linked' not in changed and 'development:simulation' in changed
        results['probes']['compiler-pin'] = {'from':old, 'to':new, 'narHash':alternate['hash'], 'changed':changed, 'identities':{k:after[k] for k in changed}}
        print('compiler-pin', len(changed), flush=True)
    changed = probe('blink-design','hardware/python/hardware/blink.py',comment)
    assert 'examples--blink--elaborate' in changed and 'examples--blink--bitstream' in changed
    assert 'component--uart' not in changed
    changed = probe('route-seed','nix/targets/examples/blink/default.nix',lambda d:d.replace(b'route.seed = 1;',b'route.seed = 2;'))
    assert 'examples--blink--route' in changed and 'examples--blink--bitstream' in changed
    assert 'examples--blink--elaborate' not in changed and 'examples--blink--map' not in changed
    changed = probe('component-b','hardware/components/additive-fixture/layer_b.v',lambda d:d+b'\n// component mutation\n', check_oracles=False)
    assert 'component--fixture-b' in changed and 'machine--abc--linked' in changed
    assert 'component--fixture-a' not in changed and 'component--fixture-c' not in changed
    changed = probe('constraints','hardware/boards/basys3/pins.xdc',comment)
    assert 'examples--blink--elaborate' in changed
    changed = probe('stage-script','toolchains/fpgatool/toolchain/openxc7/elaborate.sh',comment)
    assert 'examples--blink--elaborate' in changed
    changed = probe('raster-asset','projects/font/exports/Anana-Regular-v2.bin',lambda d:bytes([d[0]^1])+d[1:])
    assert 'raster-engine--runtime--prepare' in changed and 'raster-engine--runtime' in changed
    assert 'examples--blink--elaborate' not in changed
    changed = probe('behavior-verifier','platform/fpgatool/pypeline_parity.py',comment)
    assert any('verify-rtl' in k for k in changed)
    assert not any(k.endswith('--map') or k.endswith('--route') for k in changed if not k.startswith('check:'))
    args.output.write_text(json.dumps(results,indent=2,sort_keys=True)+'\n')


if __name__ == '__main__':
    main()
