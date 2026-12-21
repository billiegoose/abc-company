"""Canonical unmocked RTL elaboration, GHDL synthesis and exact trace."""
import json
import re
import shlex
import sys
import subprocess
import tempfile
from pathlib import Path
import AUTO_PIPELINE
import C_TO_LOGIC
import PY_TO_LOGIC
import SYN
from channel_regression import sha
import channel_regression as shared
from crossbar_vectors import leaves
from test_filesystem_service import Harness, frame, row, digest, flash_fixture

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[2]


def run(folder,args,seconds=90,output=None):
    # GHDL can emit thousands of Warnings after the useful first diagnostic.
    # Keep artifact bytes exact on success; preserve errors on a failed gate.
    try:
        completed=subprocess.run(args,cwd=folder,text=True,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=seconds)
    except subprocess.TimeoutExpired as e:
        raise RuntimeError(f'{args[0]} {args[1]} watchdog ({seconds}s): {(e.stdout or b"")[-4000:]!r}') from e
    if output: (folder/output).write_text(completed.stdout)
    if completed.returncode:
        errors=[line for line in completed.stdout.splitlines() if re.search(r'error:|fatal:|cannot |internal error|exception|bug occurred|assertion failure|failed',line,re.I) and 'warning:' not in line]
        context=[]
        for message in errors[:8]:
            match=re.match(r'([^:]+):(\d+):\d+:error:',message)
            if match and (folder/match[1]).is_file():
                lines=(folder/match[1]).read_text().splitlines(); pos=int(match[2]); context.extend(lines[max(0,pos-7):pos+6])
        raise RuntimeError(f'{args[0]} {args[1]} exited {completed.returncode}:\n'+('\n'.join(errors[:35]+context) or completed.stdout[-10000:]))
    return completed.stdout


def elaborate(folder,name):
    SYN.SYN_OUTPUT_DIRECTORY=str(folder/'vhdl'); SYN.TOP_LEVEL_MODULE='top'; SYN.SYN_TOOL=SYN.GET_TOOL_MODULE('pyrtl')
    state=PY_TO_LOGIC.PARSE_FILE(str(HERE/'fixtures'/name))
    C_TO_LOGIC.WRITE_0_ADDED_CLKS_INIT_FILES(state)
    SYN.WRITE_FINAL_FILES(AUTO_PIPELINE.BUILD_FIXED_AUTO_PIPELINE_TIMING_PARAMS(state),state)
    return [Path(f) for f in shlex.split((folder/'vhdl/vhdl_files.txt').read_text())]


def short_trace(folder):
    data=b'ABC'; flash=flash_fixture([row(0,b'f',b'old',253),row(1,b'f',data),row(1020-1,b'alias',data)])
    h=Harness(flash,folder);h.boot()
    h.transact(frame(48,subject_application=10,subject_incarnation=1))
    h.transact(frame(1,b'f',selector=1,length=3),3,port=1)
    h.grant(10,b'f',29);h.verify(b'f');h.grant(10,b'f',3,digest(data))
    h.transact(frame(1,b'f',selector=1,length=len(data)),data=data,port=1,stall=True)
    h.transact(frame(1,b'f',selector=2,object=digest(data),length=len(data)),data=data,port=1,stall=True)
    h.transact(frame(2,b'f',selector=2,object=digest(data)),data=digest(data)+len(data).to_bytes(4,'little'),port=1)
    h.transact(frame(3,b'f',selector=1,length=1),data=bytes(flash[0x240000+320:0x240000+384]),port=1,stall=True)
    r=frame(1,b'f',selector=1,length=3,transaction=6);h.submit(r,1);h.cancel(r);h.finish(1,13)
    h.close();return h


def main():
    with tempfile.TemporaryDirectory(prefix='anana-fs-service-') as tmp:
        folder=Path(tmp)
        physical='--physical' in sys.argv
        lane='--lane' in sys.argv
        files=elaborate(folder,'filesystem_lane_boundary.py' if lane else 'filesystem_qspi_boundary.py' if physical else 'filesystem_boundary.py')
        print('ELABORATION COMPLETE',len(files),flush=True)
        relative=[str(f.relative_to(folder)) for f in files]
        result=dict(rtl_sha256={str(f.relative_to(folder/'vhdl')):sha(f) for f in files})
        source='\n'.join(f.read_text() for f in files)
        rams=[]
        for f in files:
            text=f.read_text(); m=re.search(r'constant RAM_SIZE : integer := (\d+);\s*type ram_mem_t is array\(0 to RAM_SIZE-1\) of std_logic_vector\((\d+) downto 0\);',text)
            if m:
                entity=re.search(r'entity (\w+) is',text,re.I)[1]
                rams.extend([[int(m[1]),int(m[2])+1]]*len(re.findall(r'entity\s+work\.'+re.escape(entity)+r'\b',source,re.I)))
        assert sorted(rams)==([] if lane else [[128,512],[1024,1],[1024,1],[1024,482]]),rams
        result['rams']=sorted(rams)
        if not physical and '--elaborate' not in sys.argv:
            h=short_trace(folder);cycles=h.cycles
            print('NATIVE COMPLETE',cycles,flush=True)
            shared.INPUTS,shared.OUTPUTS,shared.leaves=h.inputs,h.outputs,leaves
            (folder/'tb.vhd').write_text(shared.bench(folder,cycles).replace('mod 1000','mod 100'))
            relative.append('tb.vhd')
        run(folder,['ghdl','-i','--std=08','-frelaxed',*relative],seconds=300)
        run(folder,['ghdl','-m','--std=08','-frelaxed','top' if physical or '--elaborate' in sys.argv else 'tb'],seconds=300)
        if '--elaborate' in sys.argv:
            print('ANALYSIS PASS',flush=True);return
        run(folder,['ghdl','--synth','--std=08','-frelaxed','top'],seconds=900,output='synth.vhd')
        print('SYNTHESIS COMPLETE',flush=True);result['synthesized_sha256']=sha(folder/'synth.vhd')
        if not physical:
            transcript=run(folder,['ghdl','-r','--std=08','-frelaxed','tb','--assert-level=error','--ieee-asserts=disable-at-0','--stop-delta=1000'],seconds=6000,output='hdl.log')
            assert f'PASS: {cycles} cycles' in transcript
            assert sha(folder/'native.txt')==sha(folder/'hdl.txt')
            result.update(cycles=cycles,native_sha256=sha(folder/'native.txt'),hdl_sha256=sha(folder/'hdl.txt'),stimulus_sha256=sha(folder/'vectors.txt'))
        sources=[*sorted((HERE.parent/'anana_i').glob('*.py')), *sorted(HERE.glob('*filesystem*.py')), *sorted((HERE/'fixtures').glob('filesystem*.py')), HERE/'journal_vectors.py', HERE/'channel_regression.py', HERE/'crossbar_vectors.py', HERE/'test_interconnect_v2.py', HERE.parent/'abi/v2/reference.py',HERE.parent/'abi/v2/abi.json',ROOT/'hardware/python/hardware/QSPI.py',ROOT/'hardware/python/hardware/qspi_burst.py',ROOT/'hardware/python/hardware/flash.py',ROOT/'test',ROOT/'flake.lock',ROOT/'toolchains/fpgatool/toolchain.lock.toml',ROOT/'toolchains/fpgatool/toolchain/flake.lock']
        result.update(sources={str(f.relative_to(ROOT)):sha(f) for f in sources},compiler_sha256={n:sha(Path(sys.modules[n].__file__)) for n in ('pypeline','PY_TO_LOGIC','C_TO_LOGIC','AUTO_PIPELINE','SYN')},ghdl=run(folder,['ghdl','--version']).splitlines()[0])
        destination=HERE/('filesystem-qspi-validation.json' if physical else 'filesystem-validation.json')
        if '--record' in sys.argv:
            print('FILESYSTEM_EVIDENCE '+json.dumps(result,sort_keys=True),flush=True)
        else: assert result==json.loads(destination.read_text()),'filesystem evidence mismatch'
        print('FILESYSTEM PHYSICAL-LANE SYNTHESIS PASS' if physical else 'FILESYSTEM HDL PASS',flush=True)

if __name__=='__main__':main()
