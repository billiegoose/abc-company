"""Pinned native/HDL exact trace and GHDL synthesis for inspection."""
import json
import shlex
import sys
import tempfile
from pathlib import Path
import AUTO_PIPELINE
import C_TO_LOGIC
import PY_TO_LOGIC
import SYN
from authority_regression import run, sha
from crossbar_vectors import leaves
from test_inspection import directed, INPUTS, OUTPUTS
import channel_regression as shared

ROOT=Path(__file__).resolve().parents[3]
HERE=Path(__file__).parent


def main():
    with tempfile.TemporaryDirectory(prefix='anana-inspection-') as tmp:
        folder=Path(tmp)
        cycles=directed(folder, short=True)
        print('NATIVE COMPLETE',cycles,flush=True)
        SYN.SYN_OUTPUT_DIRECTORY=str(folder/'vhdl'); SYN.TOP_LEVEL_MODULE='top'; SYN.SYN_TOOL=SYN.GET_TOOL_MODULE('pyrtl')
        state=PY_TO_LOGIC.PARSE_FILE(str(HERE/'fixtures/inspection_boundary.py'))
        C_TO_LOGIC.WRITE_0_ADDED_CLKS_INIT_FILES(state)
        SYN.WRITE_FINAL_FILES(AUTO_PIPELINE.BUILD_FIXED_AUTO_PIPELINE_TIMING_PARAMS(state),state)
        files=shlex.split((folder/'vhdl/vhdl_files.txt').read_text())
        shared.INPUTS,shared.OUTPUTS,shared.leaves=INPUTS,OUTPUTS,leaves
        (folder/'tb.vhd').write_text(shared.bench(folder,cycles).replace('mod 1000','mod 100'))
        relative=[str(Path(f).relative_to(folder)) for f in files]
        run(folder,['ghdl','-i','--std=08','-frelaxed',*relative,'tb.vhd'],seconds=180)
        run(folder,['ghdl','-m','--std=08','-frelaxed','tb'],seconds=180)
        run(folder,['ghdl','--synth','--std=08','-frelaxed','top'],seconds=300,output='synth.vhd')
        print('SYNTHESIS COMPLETE',flush=True)
        transcript=run(folder,['ghdl','-r','--std=08','-frelaxed','tb','--assert-level=error','--ieee-asserts=disable-at-0','--stop-delta=1000'],seconds=900,output='hdl.log')
        assert f'PASS: {cycles} cycles' in transcript
        assert (folder/'native.txt').read_bytes()==(folder/'hdl.txt').read_bytes()
        manifest=dict(cycles=cycles,native_sha256=sha(folder/'native.txt'),hdl_sha256=sha(folder/'hdl.txt'),stimulus_sha256=sha(folder/'vectors.txt'),synthesized_sha256=sha(folder/'synth.vhd'),rtl_sha256={str(Path(f).relative_to(folder/'vhdl')):sha(Path(f)) for f in files},
            sources={str(f.relative_to(ROOT)):sha(f) for f in [*sorted((ROOT/'projects/anana-i/anana_i').glob('*.py')), *sorted(HERE.glob('*inspection*.py')), HERE/'fixtures/inspection_boundary.py', HERE/'channel_regression.py', HERE/'crossbar_vectors.py', HERE/'test_authority.py', ROOT/'projects/anana-i/abi/v2/reference.py', ROOT/'projects/anana-i/abi/v2/abi.json',ROOT/'flake.lock', ROOT/'toolchains/fpgatool/toolchain.lock.toml',ROOT/'toolchains/fpgatool/toolchain/flake.lock']},
            compiler_sha256={name:sha(Path(sys.modules[name].__file__)) for name in ('pypeline','PY_TO_LOGIC','C_TO_LOGIC','AUTO_PIPELINE','SYN')},ghdl=run(folder,['ghdl','--version']).splitlines()[0])
        dest=HERE/'inspection-validation.json'
        if '--record' in sys.argv:
            print('INSPECTION_EVIDENCE '+json.dumps(manifest,sort_keys=True),file=sys.stderr,flush=True)
        else:
            assert manifest==json.loads(dest.read_text()), 'inspection evidence mismatch'
        print('INSPECTION HDL PASS',cycles,manifest['native_sha256'],flush=True)


if __name__=='__main__': main()
