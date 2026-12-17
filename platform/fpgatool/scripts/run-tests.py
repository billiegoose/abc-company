#!/usr/bin/env python3
"""Run unittest in the pinned simulation environment, without optional skips."""
import os
from pathlib import Path
import runpy
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fpgatool


def main():
    args = sys.argv[1:]
    if args[:1] == ['--in-container']:
        # Resolve Bash from the exact locked library already in the Nix store.
        # Its executable output is sufficient; do not realize auxiliary outputs.
        import json
        lock = json.loads((ROOT.parent.parent / 'flake.lock').read_text())
        nar = lock['nodes']['nixpkgs']['locked']['narHash']
        pinned = subprocess.check_output(['nix-store', '--print-fixed-path', '--recursive', 'sha256', nar, 'source'], text=True).strip()
        bash = subprocess.check_output(['nix', '--extra-experimental-features', 'nix-command flakes', '--offline', 'eval', '--impure', '--raw', '--expr', '(import (builtins.toPath ' + json.dumps(pinned) + ') { system = "x86_64-linux"; }).bash.outPath'], text=True).strip()
        if not (Path(bash) / 'bin/bash').is_file():
            raise fpgatool.FPGAToolError('pinned Bash unavailable; provision its executable output')
        os.environ['PATH'] = str(Path(bash) / 'bin') + os.pathsep + os.environ['PATH']
        pipelinec = Path('/opt/PipelineC')
        runtime = fpgatool.prepare_native_runtime(pipelinec)
        paths = [runtime, pipelinec / 'src', pipelinec / 'include' / 'pypeline',
                 ROOT / 'examples', ROOT.parent.parent / 'hardware/python', ROOT.parent.parent / 'hardware/boards/basys3/python', ROOT.parent.parent / 'projects/anana-i',
                 ROOT.parent.parent / 'projects/anana-i/tests', ROOT.parent.parent / 'platform', ROOT.parent.parent / 'toolchains/fpgatool', ROOT, ROOT / 'tests']
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(map(str, paths)))
        # Match simulation/run.py: preserve typed arithmetic while avoiding
        # per-bit operator implementation tests in application regressions.
        env.setdefault('PYPELINE_SIM_SOFT_OPS', 'none')
        # Fail early when the environment is broken instead of passing with skips.
        subprocess.run([sys.executable, '-c',
                        'import pypeline, PY_TO_LOGIC, AUTO_PIPELINE, pyftdi, PIL'],
                       env=env, check=True)
        if not shutil.which('ghdl'):
            raise fpgatool.FPGAToolError('GHDL is missing from the simulation shell')
        command = args[1:]
        # The native simulator also caches scalar types: bit extraction would
        # otherwise allocate a new Python class on every simulated cycle.
        bootstrap = '''from functools import lru_cache
import pypeline as p
p.make_uint_t = lru_cache(maxsize=None)(p.make_uint_t)
p.make_int_t = lru_cache(maxsize=None)(p.make_int_t)
import unittest
'''
        if command:
            bootstrap += 'result = unittest.main(module=None, exit=False).result\nraise SystemExit(not result.wasSuccessful() or not result.testsRun)\n'
        else:
            # The qualification suites also import cases discovered from their
            # original modules. Run those cases once in the general suite.
            bootstrap += '''
import sys

def cases(suite):
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            yield from cases(item)
        else:
            yield item

discovered = unittest.defaultTestLoader.discover('tests')
project = unittest.TestLoader().discover('/repository/projects/anana-i/tests')
if not discovered.countTestCases() or not project.countTestCases():
    sys.exit('Required fpgatool or ANANA I discovery is empty')
unique = {}
for test in cases(unittest.TestSuite([discovered, project])):
    unique.setdefault(test.id(), test)
result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(unique.values()))
allowed = {
    'test_netlist_compression.NetlistCompressionTests.test_failed_compressor_keeps_original_and_removes_stage',
    'test_netlist_compression.NetlistCompressionTests.test_selects_generated_netlists_only',
    'test_netlist_compression.NetlistCompressionTests.test_interrupt_removes_stage_and_keeps_original',
    'test_netlist_compression.NetlistCompressionTests.test_transparent_compression_preserves_bytes_and_metadata',
}
unexpected = [(test, reason) for test, reason in result.skipped
              if not (sys.platform != 'darwin' and test.id() in allowed and reason.startswith('Darwin'))]
for test, reason in unexpected:
    print(f'Unexpected skip: {test.id()}: {reason}', file=sys.stderr)
sys.exit(not result.wasSuccessful() or not result.testsRun or bool(unexpected))
'''
        return subprocess.call([sys.executable, '-c', bootstrap, *command],
                               cwd=ROOT, env=env)

    setup = runpy.run_path(str(ROOT / 'scripts' / 'setup-dev.py'))
    pipelinec = setup['setup']()
    fpgatool.ensure_podman()
    fpgatool.ensure_nix_volume()
    cmd = fpgatool.podman_base(pipelinec_dir=pipelinec)
    # Project-owned recipes and their checked-in inputs must be visible in
    # the test container. Keep the normal /workspace tool mount unchanged.
    workspace = ROOT.parent.parent
    cmd[-1:-1] = ['-v', f'{workspace}:/repository']
    # A linked worktree's .git file points outside the workspace mount.
    if (workspace / '.git').is_file():
        common = fpgatool.output(['git', 'rev-parse', '--path-format=absolute',
                                  '--git-common-dir'], cwd=workspace)
        cmd[-1:-1] = ['-v', f'{common}:{common}:ro', '-v', f'{workspace}:{workspace}:ro']
    for name in ('PYPELINE_SIM_SOFT_OPS', 'FPGATOOL_CAPTURE_JTAG_VCD'):
        if name in os.environ:
            cmd[-1:-1] = ['--env', name + '=' + os.environ[name]]
    cmd += [
        'nix', '--extra-experimental-features', 'nix-command flakes',
        '--offline', 'develop', 'path:/opt/fpgatool-toolchain#simulation', '--command',
        'python3', '/repository/platform/fpgatool/scripts/run-tests.py', '--in-container', *args,
    ]
    from regression_process import run_simulation
    return run_simulation(cmd, ROOT.parent.parent)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (fpgatool.FPGAToolError, subprocess.CalledProcessError, ValueError, OSError) as exc:
        sys.exit(f'tests: {exc}')
