"""Canonical pinned elaboration, synthesis and exact per-cycle native/HDL trace."""
import json
import re
import shlex
import sys
import tempfile
from pathlib import Path
import AUTO_PIPELINE
import C_TO_LOGIC
import PY_TO_LOGIC
import SYN
from channel_regression import run, sha
import channel_regression as shared
from journal_vectors import directed, INPUTS, OUTPUTS, leaves

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def main():
    with tempfile.TemporaryDirectory(prefix='anana-journal-') as tmp:
        folder = Path(tmp)
        result = directed(folder)
        print('NATIVE COMPLETE',result,flush=True)
        SYN.SYN_OUTPUT_DIRECTORY = str(folder/'vhdl')
        SYN.TOP_LEVEL_MODULE = 'top'
        SYN.SYN_TOOL = SYN.GET_TOOL_MODULE('pyrtl')
        state = PY_TO_LOGIC.PARSE_FILE(str(HERE/'fixtures/journal_boundary.py'))
        C_TO_LOGIC.WRITE_0_ADDED_CLKS_INIT_FILES(state)
        SYN.WRITE_FINAL_FILES(AUTO_PIPELINE.BUILD_FIXED_AUTO_PIPELINE_TIMING_PARAMS(state),state)
        files=[Path(f) for f in shlex.split((folder/'vhdl/vhdl_files.txt').read_text())]
        # Verify the actual emitted RAM declarations, not an estimated capacity.
        arrays=[]
        ram_entities=[]
        for f in files:
            source=f.read_text()
            match=re.search(r'constant RAM_SIZE : integer := (\d+);\s*type ram_mem_t is array\(0 to RAM_SIZE-1\) of std_logic_vector\((\d+) downto 0\);',source)
            if match:
                arrays.append([int(match[1]),int(match[2])+1])
                ram_entities.append(re.search(r'entity (\w+) is',source,re.I)[1])
        assert sorted(arrays)==[[1024,1],[1024,482]], arrays
        # Identical one-bit RAM definitions are deduplicated; audit instances.
        source='\n'.join(f.read_text() for f in files)
        instances=[len(re.findall(r'entity\s+work\.'+re.escape(entity)+r'\b',source,re.I)) for entity in ram_entities]
        print('RAM ENTITY INSTANCES',list(zip(ram_entities,instances)),flush=True)
        assert sorted(instances)==[1,2], instances
        arrays=sorted([a for a,n in zip(arrays,instances) for _ in range(n)])
        assert arrays==[[1024,1],[1024,1],[1024,482]], arrays
        print('ELABORATED RAMS',arrays,flush=True)
        shared.INPUTS,shared.OUTPUTS,shared.leaves=INPUTS,OUTPUTS,leaves
        (folder/'tb.vhd').write_text(shared.bench(folder,result['trace']['cycles']))
        relative=[str(f.relative_to(folder)) for f in files]
        run(folder,['ghdl','-i','--std=08','-frelaxed',*relative,'tb.vhd'],seconds=180)
        run(folder,['ghdl','-m','--std=08','-frelaxed','tb'],seconds=180)
        run(folder,['ghdl','--synth','--std=08','-frelaxed','top'],seconds=300,output='synth.vhd')
        print('SYNTHESIS COMPLETE',flush=True)
        transcript=run(folder,['ghdl','-r','--std=08','-frelaxed','tb','--assert-level=error','--ieee-asserts=disable-at-0','--stop-delta=1000'],seconds=5000,output='hdl.log')
        assert f"PASS: {result['trace']['cycles']} cycles" in transcript
        assert sha(folder/'native.txt')==sha(folder/'hdl.txt'), 'trace mismatch'
        print('HDL COMPLETE',flush=True)
        sources=[*sorted((HERE.parent/'anana_i').glob('journal*.py')), HERE.parent/'anana_i/blake2s.py', HERE.parent/'anana_i/channels.py', ROOT/'hardware/python/hardware/mini_filesystem.py', *sorted(HERE.glob('*journal*.py')), HERE/'fixtures/journal_boundary.py', HERE/'test_interconnect_v2.py', HERE/'channel_regression.py', HERE/'crossbar_vectors.py', HERE.parent/'abi/v2/reference.py', HERE.parent/'abi/v2/abi.json', ROOT/'test',ROOT/'flake.lock',ROOT/'toolchains/fpgatool/toolchain.lock.toml',ROOT/'toolchains/fpgatool/toolchain/flake.lock']
        result.update(rams=sorted(arrays),native_sha256=sha(folder/'native.txt'),hdl_sha256=sha(folder/'hdl.txt'),stimulus_sha256=sha(folder/'vectors.txt'),synthesized_sha256=sha(folder/'synth.vhd'),rtl_sha256={str(f.relative_to(folder/'vhdl')):sha(f) for f in files},sources={str(f.relative_to(ROOT)):sha(f) for f in sources},compiler_sha256={n:sha(Path(sys.modules[n].__file__)) for n in ('pypeline','PY_TO_LOGIC','C_TO_LOGIC','AUTO_PIPELINE','SYN')},ghdl=run(folder,['ghdl','--version']).splitlines()[0])
        destination=HERE/'journal-validation.json'
        if '--record' in sys.argv:
            # The normal guarded worktree mount is read-only. Emit the exact
            # successful record for host capture; never update on a failure.
            print('JOURNAL_EVIDENCE '+json.dumps(result,sort_keys=True),flush=True)
        else:
            assert result==json.loads(destination.read_text()), 'journal evidence mismatch'
        print('JOURNAL HDL PASS',result['trace']['cycles'],result['native_sha256'],flush=True)


if __name__=='__main__': main()
