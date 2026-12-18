#!/usr/bin/env python3
"""Bounded, offline proof, trace, audit-pin and paper-theorem checks."""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MODULES = ['Broker', 'Proofs', 'Lifecycle', 'Execution', 'ApplePie', 'Results', 'Traces']
PROOFS = ['Proofs', 'Lifecycle', 'Execution', 'ApplePie', 'Results']
NAMESPACES = dict(Proofs='Anana', Lifecycle='Anana', Execution='Anana.Execution',
                  ApplePie='Anana.ApplePie', Results='Anana.Results')


def run(args, *, env=None, timeout=60):
    result = subprocess.run(args, cwd=HERE, env=env, text=True, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, timeout=timeout)
    if result.returncode:
        raise RuntimeError(' '.join(map(str, args)) + '\n' + result.stdout)
    return result.stdout


def code_only(source):
    # Mask comments and strings so ordinary prose does not trigger the code ban.
    output, i, depth = [], 0, 0
    while i < len(source):
        if source.startswith('/-', i):
            depth += 1
            i += 2
        elif depth and source.startswith('-/', i):
            depth -= 1
            i += 2
        elif depth:
            i += 1
        elif source.startswith('--', i):
            end = source.find('\n', i)
            i = len(source) if end < 0 else end
        elif source[i] == '"':
            i += 1
            while i < len(source) and source[i] != '"':
                i += 2 if source[i] == '\\' else 1
            i += 1
            output.append(' ')
        else:
            output.append(source[i])
            i += 1
    return ''.join(output)


def main():
    os.chdir(HERE)
    pin = (HERE / 'lean-toolchain').read_text().strip().split(':v')[1]
    # Bypass elan's auto-installing shim. Missing pins fail without a download.
    installed = Path(os.environ.get('ELAN_HOME', Path.home() / '.elan')) / 'toolchains' / f'leanprover--lean4---v{pin}' / 'bin/lean'
    lean = str(installed) if installed.is_file() else shutil.which('lean')
    elan = shutil.which('elan')
    if not lean or (elan and os.path.samefile(lean, elan)):
        raise RuntimeError(f'Lean {pin} must already be installed; no downloads are performed')
    version = run([lean, '--version']).strip()
    if not version.startswith(f'Lean (version {pin},'):
        raise RuntimeError(f'Expected Lean {pin}; got {version}')
    print(version)
    for path in HERE.glob('*.lean'):
        if re.search(r'\b(sorry|admit|axiom|unsafe|native_decide)\b', code_only(path.read_text())):
            raise RuntimeError(f'Forbidden proof escape in {path.name}')
    audit = json.loads((HERE / 'audit-source.json').read_text())
    for path, expected in audit['sha256'].items():
        if hashlib.sha256((ROOT / path).read_bytes()).hexdigest() != expected:
            raise RuntimeError(f'Audited source changed: {path}; renew the audit explicitly')
    print(f"Audited source: {audit['revision']} ({len(audit['sha256'])} pinned files)")
    history = json.loads((HERE / 'history/manifest.json').read_text())
    if hashlib.sha256((HERE / 'history' / history['archive']).read_bytes()).hexdigest() != history['sha256']:
        raise RuntimeError('Historical #117 archive checksum mismatch')
    built = json.loads((HERE / 'paper-build.json').read_text())
    for name, expected in built['sha256'].items():
        if hashlib.sha256((HERE / name).read_bytes()).hexdigest() != expected:
            raise RuntimeError(f'Paper source/PDF changed: {name}; rebuild paper')

    theorems = []
    for module in PROOFS:
        theorems += [f'{NAMESPACES[module]}.{name}' for name in re.findall(
            r'^theorem (\w+)', (HERE / f'{module}.lean').read_text(), re.M)]
    paper = (HERE / 'PAPER.tex').read_text()
    cited = set(re.findall(r'\\lean\{([A-Za-z0-9_.]+)\}', paper))
    if not cited or cited - set(theorems):
        raise RuntimeError(f'Missing paper theorem(s): {cited - set(theorems)}')
    with tempfile.TemporaryDirectory(prefix='anana130-proof-') as temp:
        env = dict(os.environ, LEAN_PATH=temp)
        args = [lean, '-DwarningAsError=true', '-DmaxHeartbeats=800000', '-DmaxRecDepth=2048']
        for module in MODULES:
            run(args + ['-o', f'{temp}/{module}.olean', f'{module}.lean'], env=env)
        queries = 'import Results\n' + ''.join(f'#print axioms {name}\n' for name in theorems)
        path = Path(temp) / 'AxiomAudit.lean'
        path.write_text(queries)
        axioms = run(args + [str(path)], env=env)
        allowed = re.compile(r"^'[^']+' (does not depend on any axioms|depends on axioms: \[(propext|Classical\.choice|Quot\.sound)(, (propext|Classical\.choice|Quot\.sound))*\])$")
        lines = axioms.splitlines()
        if len(lines) != len(theorems) or any(not allowed.fullmatch(line) for line in lines):
            raise RuntimeError('Unexpected axiom dependency:\n' + axioms)
        print(f'Checked {len(theorems)} public theorems; {len(cited)} exact paper references')
        traces = run(args + ['--run', 'ApplePieTraces.lean'], env=env)
        print(traces, end='')
        print(f'Executable trace assertions: {traces.count("PASS: ")}')
    print(run([sys.executable, '-m', 'unittest', '-q', 'test_applepie_audit.py']), end='')
    print('All authority gates passed')


if __name__ == '__main__':
    try:
        main()
    except (RuntimeError, subprocess.TimeoutExpired, OSError) as error:
        print(error, file=sys.stderr)
        sys.exit(1)
