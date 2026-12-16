#!/usr/bin/env python3
"""Build isolated entrant RAM experiments through the typed Nix stages."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
WORKSPACE = PROJECT.parents[1]
TOOL = WORKSPACE/'platform/fpgatool'
sys.path[:0] = [str(PROJECT), str(TOOL)]
from build_guard import build_guard
from development_build import staged_build, staged_design_files
from compiler.tool import stage_sources


def implementation(variant, seed):
    return dict(synthesis='explicit-registers', fixed_elaboration=True,
                timing_model='rfv2-corrected', bitstream='entrant-bram-probe-basys3',
                route={'seed': seed}, transforms=['pad-bram-data-lanes', 'normalize-xc7'],
                padding={'names': [], 'marked_names': ['ram_mem'], 'count': 2 if variant == 'split' else 1})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed', type=int, default=1)
    parser.add_argument('--output', default='entrant_bram_probe_v1')
    parser.add_argument('--variant', choices=('wide', 'bytes', 'split'), default='wide')
    args = parser.parse_args()
    if not args.output.isidentifier() or not 1 <= args.seed < 2**31:
        parser.error('expected an identifier output and positive 32-bit seed')
    build = TOOL/'build/basys3'/args.output
    with build_guard(WORKSPACE) as guard:
        if build.exists():
            raise FileExistsError(build)
        build.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(prefix='entrant-source-', dir=build.parent) as tmp:
            source = Path(tmp)
            stage_sources(source)
            entry = source/'entrant_bram_probe.py'
            entry.write_bytes((HERE/({'wide': 'probe.py', 'bytes': 'probe_bytes.py', 'split': 'probe_split.py'}[args.variant])).read_bytes())
            outputs = staged_build(WORKSPACE, entry, staged_design_files(WORKSPACE, entry),
                implementation(args.variant, args.seed),
                dict(clocks={'board': 100}, checks=['entrant-split-memory' if args.variant == 'split' else 'entrant-wide-memory']),
                profile='default')
            pack = outputs['pack']
            acceptance = json.loads((pack/'acceptance.json').read_text())
            identity = json.loads((pack/'bitstream-identity.json').read_text())
            bit = pack/'entrant-bram-probe-basys3.bit'
            digest = hashlib.sha256(bit.read_bytes()).hexdigest()
            if acceptance['status'] != 'passed' or identity['bitstreamSha256'] != digest:
                raise ValueError('unaccepted or mismatched entrant bitstream')
            guard.check(sum(p.stat().st_size for p in pack.iterdir() if p.is_file()) + 1048576)
            # Only publish after Nix acceptance and verified export. Preserve
            # the complete packed stage, rather than manufacturing legacy logs.
            with TemporaryDirectory(prefix='.entrant-publish-', dir=build.parent) as publish:
                destination = Path(publish)/'result'
                shutil.copytree(pack, destination)
                (destination/'producer.json').write_text(json.dumps({'variant': args.variant, 'seed': args.seed,
                    'bitstream_sha256': digest, 'packed_export': str(pack)}, indent=2)+'\n')
                destination.rename(build)
    print('Accepted probe:', build/bit.name, digest)


if __name__ == '__main__':
    main()
