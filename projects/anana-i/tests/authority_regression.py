"""Bounded native/HDL parity worker, launched by test_crossbar in the pinned shell."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from authority_elaborate import elaborate
from authority_vectors import generate, INPUTS, OUTPUTS, leaves

ROOT = Path(__file__).resolve().parents[3]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def bench(folder, cycles):
    import channel_regression as shared
    shared.INPUTS, shared.OUTPUTS, shared.leaves = INPUTS, OUTPUTS, leaves
    return shared.bench(folder, cycles).replace('channel progress', 'authority progress')


def run(folder, args, seconds=90, output=None):
    try:
        result = subprocess.run(args, cwd=folder, text=True, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=seconds)
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f'{args[0]} watchdog: {(error.stdout or b"")[-4000:]!r}') from error
    if output:
        (folder / output).write_text(result.stdout)
    if result.returncode:
        raise RuntimeError(f'{args[0]} failed ({result.returncode}):\n{result.stdout[-16000:]}')
    return result.stdout


def main():
    with tempfile.TemporaryDirectory(prefix='anana-authority-') as temporary:
        folder = Path(temporary)
        result = generate(folder)
        files = elaborate(folder)
        (folder / 'tb.vhd').write_text(bench(folder, result['cycles']).replace('mod 1000', 'mod 50'))
        # GHDL embeds analyzed filenames in synthesis source comments. Relative
        # paths preserve the exact netlist text across unique temporary runs.
        ghdl_files = [str(Path(f).relative_to(folder)) for f in files]
        run(folder, ['ghdl', '-i', '--std=08', '-frelaxed', *ghdl_files, 'tb.vhd'])
        run(folder, ['ghdl', '-m', '--std=08', '-frelaxed', 'tb'])
        run(folder, ['ghdl', '--synth', '--std=08', '-frelaxed', 'top'], seconds=180, output='synth.vhd')
        print('SYNTHESIS COMPLETE', (folder / 'synth.vhd').stat().st_size, flush=True)
        transcript = run(folder, ['ghdl', '-r', '--std=08', '-frelaxed', 'tb', '--assert-level=error', '--ieee-asserts=disable-at-0', '--stop-delta=1000'], seconds=600, output='hdl.log')
        assert f"PASS: {result['cycles']} cycles" in transcript
        assert (folder / 'native.txt').read_bytes() == (folder / 'hdl.txt').read_bytes(), 'trace mismatch'

        result.update(native_sha256=sha(folder / 'native.txt'), hdl_sha256=sha(folder / 'hdl.txt'),
                      stimulus_sha256=sha(folder / 'vectors.txt'),
                      synthesized_sha256=sha(folder / 'synth.vhd'),
                      rtl_sha256={str(Path(f).relative_to(folder / 'vhdl')): sha(Path(f)) for f in files},
                      sources={str(f.relative_to(ROOT)): sha(f) for f in [
                          ROOT / 'projects/anana-i/anana_i/channels.py',
                            ROOT / 'projects/anana-i/anana_i/authority.py',
                            ROOT / 'projects/anana-i/anana_i/authority_fabric.py',
                            ROOT / 'projects/anana-i/abi/v2/reference.py',
                            Path(__file__).parent / 'crossbar_vectors.py',
                            Path(__file__).parent / 'crossbar_model.py',
                            Path(__file__).parent / 'crossbar_config.py',
                          ROOT / 'projects/anana-i/anana_i/crossbar.py',
                          ROOT / 'projects/anana-i/anana_i/topology.py',
                          ROOT / 'projects/anana-i/anana_i/error_codes.py',
                          Path(__file__).parent / 'channel_regression.py',
                          *sorted(Path(__file__).parent.glob('authority_*.py')),
                          Path(__file__).parent / 'fixtures/authority_boundary.py',
                          ROOT / 'projects/anana-i/abi/v2/abi.json',
                          ROOT / 'projects/anana-i/abi/v2/vectors.json',
                          ROOT / 'toolchains/fpgatool/toolchain/flake.lock',
                          ROOT / 'toolchains/fpgatool/toolchain.lock.toml',
                          *sorted((ROOT / 'toolchains/fpgatool/toolchain/patches').glob('*.patch')),
                          Path(__file__).parent / 'test_authority.py',
                            Path(__file__).parent / 'test_authority_invariants.py',
                          ROOT / 'test',
                          ROOT / 'flake.lock']},
                      ghdl=run(folder, ['ghdl', '--version']).splitlines()[0],
                      compiler_sha256={name: sha(Path(sys.modules[name].__file__)) for name in
                          ('pypeline', 'PY_TO_LOGIC', 'C_TO_LOGIC', 'AUTO_PIPELINE', 'SYN')})
        destination = Path(__file__).parent / 'authority-validation.json'
        # Normal tests verify behavior without modifying tracked evidence.
        if '--record' in sys.argv:
            destination.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
        print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
