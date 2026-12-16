#!/usr/bin/env python3
"""Admit only the exact retained strict-additive fixture selected by Nix.

No compilation, hardware access, artifact publication or fallback occurs here.
The checked-in index and reviewed auditor output are the trust anchors.
"""
import argparse
import datetime
import hashlib
import json
import os
import platform
import re
import shutil
from pathlib import Path
import subprocess
import sys

from audit_locked_vivado import audit as native_audit
from check_prebound import check as prebound_check
from admit_sequence import constraint_checks, reopened_issues, timing_and_resources

FIXTURE = Path(__file__).resolve().parent
REPO = FIXTURE.parents[3]
PREFIXES = ('A', 'AB', 'ABC')
DIRS = dict(zip(PREFIXES, ('prepared-a', 'chain-ab', 'chain-abc')))
ATTEMPT = 'task22/standalone.ESEwwPd0'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def canonical_hash(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def records(value):
    if isinstance(value, dict):
        if set(value) == {'file', 'bytes', 'sha256'}:
            yield value
        else:
            for item in value.values():
                yield from records(item)
    elif isinstance(value, list):
        for item in value:
            yield from records(item)


def verify_file(root, record):
    relative = Path(record['file'])
    require(not relative.is_absolute() and '..' not in relative.parts, 'Unsafe evidence path')
    path = root / relative
    require(path.resolve() == path and path.is_file(), f'Missing or aliased evidence: {relative}')
    require(path.stat().st_size == record['bytes'] and digest(path) == record['sha256'], f'Changed evidence: {relative}')
    return path


GRAPH_ATTRIBUTE = 'fpgaMachineStrategies.additiveFixture'
DECODER_ATTRIBUTE = 'fpgaStrictAdditiveDecoder.x86_64-linux'
HISTORICAL_DECODER_LOCK = 'daa9d4e8f602c760ba509015f7122fc2af1d6643775109c1ce2e22ba79c0eeeb'


def require_historical_decoder():
    require(digest(REPO/'toolchains/fpgatool/toolchain/flake.lock') == HISTORICAL_DECODER_LOCK,
            'Historical replay requires its original decoder lock; use the original source revision')


def pinned_source(node):
    # Computing the fixed-output path does not fetch or instantiate anything.
    nar = node['locked']['narHash']
    require(re.fullmatch(r'sha256-[A-Za-z0-9+/]{43}=', nar), 'Invalid locked source hash')
    path = Path(subprocess.check_output(['nix-store', '--print-fixed-path', '--recursive',
                                         'sha256', nar, 'source'], text=True, timeout=15).strip())
    require(path.parent == Path('/nix/store') and path.is_dir(),
            'Pinned source unavailable locally; provision separately')
    return path


def evaluation_expression(workspace, attribute):
    require(attribute in (GRAPH_ATTRIBUTE, DECODER_ATTRIBUTE), 'Unsupported strict replay projection')
    lock = json.loads((workspace/'flake.lock').read_text())
    nodes = lock['nodes']
    # Validate the exact follows topology used by the ordinary-module projection.
    require(nodes[lock['root']]['inputs']['nixpkgs'] == ['toolchain', 'nixpkgs']
            and nodes[lock['root']]['inputs']['toolchain'] == 'toolchain'
            and nodes['toolchain']['locked'] == {'path': './toolchains/fpgatool/toolchain', 'type': 'path'}
            and nodes['toolchain']['inputs'] == {'nixpkgs': ['toolchain', 'openxc7', 'nixpkgs'], 'openxc7': 'openxc7'}
            and nodes['openxc7']['inputs'] == {'flake-utils': 'flake-utils', 'nixpkgs': 'nixpkgs'},
            'Unsupported locked toolchain topology')
    quote = lambda path: json.dumps(str(path))
    nixpkgs = pinned_source(nodes['nixpkgs'])
    expr = ('let nixpkgsPath = builtins.toPath '+quote(nixpkgs)+'; '
            'nixpkgs = { outPath = nixpkgsPath; lib = import (nixpkgsPath + "/lib"); }; ')
    if attribute == GRAPH_ATTRIBUTE:
        expr += 'toolchain = null; '
    else:
        nested = json.loads((workspace/'toolchains/fpgatool/toolchain/flake.lock').read_text())
        nested_nodes = nested['nodes']
        require(nested_nodes[nested['root']]['inputs'] == {'nixpkgs': ['openxc7', 'nixpkgs'], 'openxc7': 'openxc7'}
                and all(nodes[name] == nested_nodes[name] for name in ('nixpkgs', 'openxc7', 'flake-utils', 'systems'))
                and nodes['flake-utils']['inputs'] == {'systems': 'systems'}, 'Root and toolchain locks disagree')
        openxc7 = pinned_source(nodes['openxc7'])
        utils = pinned_source(nodes['flake-utils'])
        systems = pinned_source(nodes['systems'])
        date = datetime.datetime.fromtimestamp(nodes['openxc7']['locked']['lastModified'], datetime.timezone.utc).strftime('%Y%m%d%H%M%S')
        expr += ('flake-utils = (import (builtins.toPath '+quote(utils/'flake.nix')+')).outputs '
                 '{ self = flake-utils; systems = builtins.toPath '+quote(systems)+'; }; '
                 'openxc7 = (import (builtins.toPath '+quote(openxc7/'flake.nix')+')).outputs '
                 '{ self = openxc7 // { lastModifiedDate = '+quote(date)+'; }; inherit flake-utils nixpkgs; }; '
                 'toolchain = (import (builtins.toPath '+quote(workspace/'toolchains/fpgatool/toolchain/flake.nix')+')).outputs '
                 '{ self = toolchain; inherit openxc7 nixpkgs; }; ')
    return (expr+'f = import (builtins.toPath '+quote(workspace/'nix')+') '
            '{ inherit toolchain nixpkgs; pipelinec = null; }; in f.'+attribute)


def evaluate(attribute):
    # Direct ordinary-module imports; never fetch a flake or copy the checkout.
    # Read-only mode also forbids derivation instantiation, including decoder
    # path calculation. A missing pinned source is a terminal failure.
    expression = evaluation_expression(REPO, attribute)
    command = ['nix', '--extra-experimental-features', 'nix-command', '--offline',
               '--option', 'eval-cache', 'false', 'eval', '--read-only', '--impure',
               '--json', '--expr', expression]
    return json.loads(subprocess.check_output(command, cwd=REPO, timeout=90))


def expected_graph():
    return evaluate(GRAPH_ATTRIBUTE)


def pinned_decoder(database, expected=None):
    require_historical_decoder()
    require(platform.system() == 'Linux' and platform.machine() == 'x86_64', 'Full replay requires the pinned x86_64-linux decoder environment')
    if expected is None:
        expected = evaluate(DECODER_ATTRIBUTE)
    require(str(database) == expected['database'], 'Unexpected X-Ray database path')
    require(sys.executable == expected['python'], 'Unexpected decoder Python interpreter')
    require(shutil.which('bitread') == expected['bitread'], 'Unexpected bitread executable')
    require(os.environ.get('PYTHONPATH') == expected['pythonPath'], 'Unexpected decoder module path')
    require(all(Path(expected[key]).exists() for key in ('bitread', 'database', 'python')), 'Pinned decoder closure unavailable')
    return expected


def validate_graph(graph, expected, backend):
    require(backend in ('vivado', 'openxc7'), 'Unknown backend')
    require(graph == expected[backend], 'Graph differs from evaluated strict strategy (manifest, predecessor or ownership changed)')
    if backend == 'openxc7':
        require(graph['status'] == 'rejected' and not graph['stages'] and graph['fallback'] is None, 'OpenXC7 strict strategy must remain rejected')
        return
    require(graph['execution'] == 'replay-only' and graph['fallback'] is None, 'Unsupported strict execution')
    parent = None
    for prefix in PREFIXES:
        stage = graph['stages'][prefix]
        m = stage['manifest']
        require(m['prefix'] == prefix and canonical_hash(m) == stage['manifestSha256'], 'Manifest digest mismatch')
        require(m['parentManifestSha256'] == (None if parent is None else parent['manifestSha256']), 'Parent manifest mismatch')
        require(m['parentImplementationSha256'] == (None if parent is None else parent['manifest']['implementation']['sha256']), 'Parent implementation mismatch')
        require(stage['dependencies'] == ([] if parent is None else [parent['manifest']['prefix']]), 'Unexpected predecessor')
        parent = stage


def replay(root, graph, expected, backend, database=None, *, full_audit=None):
    root = root.resolve(strict=True)
    validate_graph(graph, expected, backend)
    index_path = FIXTURE / 'sequential-evidence.json'
    index = json.loads(index_path.read_text())
    policy = json.loads((FIXTURE.parents[1] / 'storage-policy.json').read_text())
    protected = [Path(p) for p in policy['research_inputs']['shared_paths']]
    def checked(record):
        relative = Path(record['file'])
        require(any(relative == p or p in relative.parents for p in protected), f'Unprotected evidence: {relative}')
        return verify_file(root, record)
    if backend == 'openxc7':
        failure = json.loads(checked(graph['evidence']).read_text())
        require(failure['modeled_frame_preservation'] is False and failure['transitions']['add-abc']['changed_occupied_tile_window_bits'], 'Missing historical frame rejection')
        return {'status': 'rejected', 'reason': graph['reason'], 'frameAudit': failure, 'fallback': None}
    chain = index['vivado']['standalone_chain']
    reviewed = chain['round_two_admission']
    # Validate the complete indexed standalone chain including physical and planning evidence.
    for record in records(chain):
        checked(record)
    attempt = root / ATTEMPT
    archived = json.loads(checked(reviewed['admission']).read_text())
    require(archived['strict_software_admission'] == 'passed' and not archived['issues'], 'Historical strict audit did not pass')
    for name, value in (chain['inputs'] | reviewed['inputs']).items():
        require(digest(FIXTURE / name) == value, f'Changed historical input: {name}')
    # Ensure the current reusable RTL is the actual historical module, not merely a matching port list.
    historical = (FIXTURE / 'layers.v').read_text()
    for layer in 'abc':
        matches = re.findall(rf'^module layer_{layer}\b.*?^endmodule$', historical, re.M | re.S)
        require(len(matches) == 1 and matches[0] == (REPO / f'hardware/components/additive-fixture/layer_{layer}.v').read_text().strip(), f'Changed component RTL: {layer}')
    verified, = prebound_check(attempt, standalone=True)
    require(verified[1] == graph['stages']['A']['manifest']['implementation']['sha256'], 'Wrong standalone predecessor')
    previous = None
    for prefix in PREFIXES:
        stage = graph['stages'][prefix]
        m = stage['manifest']
        for record in records(m):
            checked(record)
        require(m['evidenceIndexSha256'] == digest(index_path), 'Evidence index changed')
        facts = archived['configuration']['stages'][prefix]
        require(m['implementation']['sha256'] == facts['checkpoint_sha256'] and m['bitstream']['sha256'] == facts['bitstream_sha256'] and m['configuration']['sha256'] == facts['frames_sha256'], 'Manifest configuration identity mismatch')
        directory = attempt / DIRS[prefix]
        timing = timing_and_resources(directory, prefix)
        require(timing['passed'] and timing == (archived['initial'] if previous is None else archived['transitions'][prefix]['timing_and_resources']), 'Changed or failed timing/resource evidence')
        if previous is not None:
            parent_dir = attempt / DIRS[previous['prefix']]
            parent_inventory = parent_dir / ('physical.tsv' if previous['prefix'] == 'A' else 'combined/physical.tsv')
            require((directory / 'result.tsv').read_text().split('\t')[0] == f'{DIRS[previous["prefix"]]}/routed.dcp', 'Wrong native immediate predecessor path')
            require(not reopened_issues(parent_inventory, directory / 'physical.tsv'), 'Reopened predecessor inventory changed')
            if previous['prefix'] != 'A':
                require(not constraint_checks(parent_dir / 'combined', directory), 'Reopened constraints changed')
            require(not constraint_checks(directory, directory / 'combined'), 'Effective constraints changed')
            native = native_audit(attempt, 'chain', prefix.lower())
            require(json.loads(json.dumps(native)) == archived['transitions'][prefix]['native'], 'Native audit differs from reviewed evidence')
            require(not any(native[k] for k in ('native_status', 'placement_issues', 'routing_issues', 'changed_cell_configuration')), 'Native preservation failed')
            attachments = native['attachments']
            require(not attachments['unbound_taps'] and not attachments['unverified_branches'] and len(attachments['verified_attachments']) == 2, 'Attachment grants failed')
        previous = m
    # The host owns graph admission; the directly invoked, pinned guest owns frame decoding.
    if database is None and full_audit is None:
        return {'status': 'pending-full-replay', 'historicalAdmission': 'passed', 'nativeReplay': 'passed', 'fallback': None, 'reason': 'Pinned X-Ray decoder/database not supplied'}
    if full_audit is None:
        decoder = pinned_decoder(database)
        fresh = decode(attempt, database)
    else:
        require(database is None, 'Ambiguous decoder selection')
        decoder, fresh = full_audit(attempt)
    validate_full_admission(fresh, archived)
    return {'status': 'accepted-retained', 'physicalPreservation': True, 'decoder': decoder, 'physicalQualification': chain['physical']['volatile_test'], 'restoration': chain['physical']['restoration'], 'stages': {p: graph['stages'][p]['manifestSha256'] for p in PREFIXES}, 'fallback': None}


def validate_full_admission(fresh, archived):
    require(json.loads(json.dumps(fresh)) == archived and fresh['strict_software_admission'] == 'passed', 'Full admission or decoder/database identity differs from reviewed evidence')


def decode(attempt, database):
    from prjxray.util import get_fabric_for_part
    from audit_sequence_frames import PART, XrayFields
    from admit_sequence import admit
    db = XrayFields(database, get_fabric_for_part(str(database), PART))
    for name in ('mapping/parts.yaml', 'mapping/devices.yaml', f'{PART}/part.yaml'):
        db.read(name)
    return admit(attempt, db)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('graph', type=Path, nargs='?', help='JSON output of fpgaMachineStrategies.additiveFixture')
    parser.add_argument('--print-graph', action='store_true', help='Print the source-copy-free evaluated graph')
    parser.add_argument('--backend', choices=['vivado', 'openxc7'], default='vivado')
    parser.add_argument('--root', type=Path, default=Path.home() / '.local/share/abc-company/fpga')
    parser.add_argument('--database', type=Path)
    parser.add_argument('--capacity-owner-sha256')
    parser.add_argument('--peak-bytes', type=int)
    args = parser.parse_args()
    try:
        if args.print_graph:
            require(args.graph is None and args.database is None and args.capacity_owner_sha256 is None
                    and args.peak_bytes is None, 'Graph projection cannot be combined with replay')
            print(json.dumps(expected_graph(), indent=2, sort_keys=True))
            return 0
        require(args.graph is not None, 'Supply a graph or --print-graph')
        graph = json.loads(args.graph.read_text())[args.backend]
        require((args.capacity_owner_sha256 is None) == (args.peak_bytes is None), 'Supply both capacity owner and peak bytes')
        full_audit = None
        if args.capacity_owner_sha256 is not None:
            require(args.backend == 'vivado' and args.database is None, 'Warm replay is exclusive to Vivado and selects its own decoder')
            from replay_warm import warm_audit
            full_audit = lambda attempt: warm_audit(attempt, args.capacity_owner_sha256, args.peak_bytes)
        result = replay(args.root, graph, expected_graph(), args.backend, args.database, full_audit=full_audit)
    except (OSError, ValueError, KeyError, TypeError, ImportError, subprocess.SubprocessError) as error:
        result = {'status': 'rejected', 'reason': str(error), 'fallback': None}
    print(json.dumps(result, indent=2, sort_keys=True))
    return 0 if result['status'] == 'accepted-retained' else 1


if __name__ == '__main__':
    sys.exit(main())
