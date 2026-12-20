"""Replay the independent #119 scoreboard against the #135 storage factories.

The established stimulus, independent deque model and HDL comparison bench
are unchanged. Only the native DUT factory and emitted RTL entry are selected
here; the reference model is neither patched nor derived from the new RTL.
"""
import hashlib
import json
from pathlib import Path
import shlex
import sys
import tempfile
from unittest.mock import patch

import AUTO_PIPELINE
import C_TO_LOGIC
import PY_TO_LOGIC
import SYN
from anana_i.channel_storage import make_elastic_buffer, make_framed_stream
import channel_vectors
from channel_regression import bench, run

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
FIXTURE = HERE / 'fixtures/refined_channel_boundary.py'
RECORD = HERE / 'refined-channel-validation.json'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def elaborate(folder):
    SYN.SYN_OUTPUT_DIRECTORY = str(folder / 'vhdl')
    SYN.TOP_LEVEL_MODULE = 'top'
    SYN.SYN_TOOL = SYN.GET_TOOL_MODULE('pyrtl')
    state = PY_TO_LOGIC.PARSE_FILE(str(FIXTURE))
    C_TO_LOGIC.WRITE_0_ADDED_CLKS_INIT_FILES(state)
    SYN.WRITE_FINAL_FILES(AUTO_PIPELINE.BUILD_FIXED_AUTO_PIPELINE_TIMING_PARAMS(state), state)
    return shlex.split((folder / 'vhdl/vhdl_files.txt').read_text())


def main():
    baseline = json.loads((HERE / 'channel-validation.json').read_text())
    with tempfile.TemporaryDirectory(prefix='anana-refined-channels-') as temporary:
        folder = Path(temporary)
        with patch.object(channel_vectors, 'make_elastic_buffer', make_elastic_buffer), \
             patch.object(channel_vectors, 'make_framed_stream', make_framed_stream):
            result = channel_vectors.generate(folder)
        files = elaborate(folder)
        (folder / 'tb.vhd').write_text(bench(folder, result['cycles']))
        # GHDL embeds source paths in synthesized VHDL comments. Analyze
        # relative filenames, as in crossbar_regression, to preserve the raw
        # artifact byte-for-byte across unique temporary runs.
        ghdl_files = [str(Path(f).relative_to(folder)) for f in files]
        run(folder, ['ghdl', '-i', '--std=08', '-frelaxed', *ghdl_files, 'tb.vhd'])
        run(folder, ['ghdl', '-m', '--std=08', '-frelaxed', 'tb'])
        transcript = run(folder, ['ghdl', '-r', '--std=08', '-frelaxed', 'tb', '--assert-level=error', '--ieee-asserts=disable-at-0', '--stop-delta=1000'], seconds=360)
        assert f"PASS: {result['cycles']} cycles" in transcript
        assert (folder / 'native.txt').read_bytes() == (folder / 'hdl.txt').read_bytes()
        run(folder, ['ghdl', '--synth', '--std=08', '-frelaxed', 'top'], output='synth.vhd')
        sources = [ROOT / 'projects/anana-i/anana_i/channel_storage.py',
                   ROOT / 'projects/anana-i/anana_i/channels.py',
                   HERE / 'channel_vectors.py', HERE / 'channel_regression.py',
                   HERE / 'channel_elaborate.py', HERE / 'test_channels.py',
                   Path(__file__).resolve(), FIXTURE,
                   ROOT / 'projects/anana-i/abi/v2/abi.json', ROOT / 'test',
                   ROOT / 'flake.lock', ROOT / 'toolchains/fpgatool/toolchain/flake.lock',
                   ROOT / 'toolchains/fpgatool/toolchain.lock.toml',
                   *sorted((ROOT / 'toolchains/fpgatool/toolchain/patches').glob('*.patch'))]
        result.update(native_sha256=sha(folder / 'native.txt'), hdl_sha256=sha(folder / 'hdl.txt'),
                      stimulus_sha256=sha(folder / 'vectors.txt'), synthesized_sha256=sha(folder / 'synth.vhd'),
                      rtl_sha256={str(Path(f).relative_to(folder / 'vhdl')): sha(Path(f)) for f in files},
                      sources={str(f.relative_to(ROOT)): sha(f) for f in sources},
                      ghdl=run(folder, ['ghdl', '--version']).splitlines()[0],
                      compiler_sha256={name: sha(Path(sys.modules[name].__file__)) for name in
                                      ('pypeline', 'PY_TO_LOGIC', 'C_TO_LOGIC', 'AUTO_PIPELINE', 'SYN')})
        # Exact baseline behavioral identity, including every invalid bit.
        for key in ('seed', 'randomized_cycles', 'cycles', 'coverage', 'stimulus_sha256',
                    'native_sha256', 'hdl_sha256', 'compiler_sha256'):
            assert result[key] == baseline[key], key
        if '--record' in sys.argv:
            RECORD.write_text(json.dumps(result, indent=2, sort_keys=True) + '\n')
        else:
            saved = json.loads(RECORD.read_text())
            mismatches = [key for key in result if result[key] != saved.get(key)]
            if mismatches:
                for key in mismatches:
                    if isinstance(result[key], dict):
                        print(key, 'differing keys:', sorted(k for k in result[key].keys() | saved[key].keys() if result[key].get(k) != saved[key].get(k)), flush=True)
                    else:
                        print(key, 'expected:', saved.get(key), 'observed:', result[key], flush=True)
                raise AssertionError(f'refined artifact/source identity mismatch: {mismatches}')
        print(json.dumps(result, sort_keys=True))


if __name__ == '__main__':
    main()
