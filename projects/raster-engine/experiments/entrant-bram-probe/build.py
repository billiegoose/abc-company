#!/usr/bin/env python3
"""Isolate the wide entrant RAM using the same late mapping as Amber Components."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parents[1]
TOOL = PROJECT.parents[1]/'tools/fpgatool'
AMBER = HERE.parent/'amber-components'
sys.path[:0] = [str(PROJECT),str(TOOL)]
import fpgatool
from fpga.tool import stage


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--seed',type=int,default=1)
    parser.add_argument('--output',default='entrant_bram_probe_v1')
    parser.add_argument('--variant',choices=('wide','bytes','split'),default='wide')
    args=parser.parse_args()
    assert args.output.isidentifier()
    build=TOOL/'build/basys3'/args.output
    build.mkdir(parents=True,exist_ok=False)
    _,source=stage(args.output)
    entry=source/'entrant_bram_probe.py'
    entry.write_text('import sys\nfrom pathlib import Path\nsys.path.insert(0,str(Path(__file__).resolve().parents[3]/"examples"))\n'+(HERE/({'wide':'probe.py','bytes':'probe_bytes.py','split':'probe_split.py'}[args.variant])).read_text())
    for name in ('elaborate.sh','map.sh','route.sh','pack.sh'):
        shutil.copy2(AMBER/name,build/name)
    # Reuse the exact coarse and late padding scripts, but enforce the
    # standalone probe's one-memory, one-clock topology instead of VGA's.
    text=(AMBER/'prepare_mapping.py').read_text()
    start=text.index('    live = '); end=text.index('    for name,cell in doc',start)
    text=text[:start]+'''    selected=set()
    memory_attrs={}
    def matches(name):
        return doc['modules']['top']['cells'][name].get('attributes',{}).get('ram_style') == 'block'
'''+text[end:]
    start=text.index('    expected = '); end=text.index('    result,report=',start)
    text=text[:start]+'''    assert len(selected)==1, sorted(selected)
'''+text[end:]
    start=text.index("    assert counts['MMCME2_ADV']"); end=text.index('    failed=',start)
    text=text[:start]+'''    assert counts['MMCME2_ADV']==0
    assert 'clk_100p0' in top['ports']
    assert len(result)==1 and counts['RAMB36E1']==1, result
    m=next(c for c in cells.values() if c['type']=='RAMB36E1')
    p=m['parameters']; c=m['connections']
    assert p['RAM_MODE']=='SDP' and int(p['READ_WIDTH_A'],2)==72 and int(p['WRITE_WIDTH_B'],2)==72
    assert c['ADDRARDADDR']==c['ADDRBWRADDR'] and c['CLKARDCLK']==c['CLKBWRCLK']
    assert c['ENARDEN']==['1'] and c['ENBWREN']==['1']
    assert len(set(c['WEBWE'][:7]))==1 and isinstance(c['WEBWE'][0],int) and c['WEBWE'][7]=='0'
'''+text[end:]
    if args.variant=='split':
        text=text.replace('assert len(selected)==1, sorted(selected)','assert len(selected)==2, sorted(selected)')
        start=text.index("    assert len(result)==1 and counts['RAMB36E1']==1")
        end=text.index('    failed=',start)
        text=text[:start]+"""    assert len(result)==2, result
    memories=[c for c in cells.values() if c['type'] in ('RAMB36E1','RAMB18E1')]
    assert len(memories)==2
    for m in memories:
        p=m['parameters']; c=m['connections']
        assert all(int(p[k],2)<=36 for k in ('READ_WIDTH_A','READ_WIDTH_B','WRITE_WIDTH_A','WRITE_WIDTH_B'))
        assert any(int(p[k],2)>0 for k in ('WRITE_WIDTH_A','WRITE_WIDTH_B'))
"""+text[end:]
    (build/'prepare_mapping.py').write_text(text)
    p=build/'pack.sh'; text=p.read_text()
    start=text.index('expected='); end=text.index('for name,clock',start)
    text=text[:start]+'''d=json.loads(Path(f'fixed-{mode}-timing.json').read_text())
import re
assert len(d['fmax'])==1
clock_name,clock=next(iter(d['fmax'].items()))
assert re.fullmatch(r'probe_[0-9]+clk_[0-9a-f]+[.]clk|clk_100p0',clock_name)
assert abs(clock['constraint']-100)<0.002
'''+text[end:]; p.write_text(text)
    fpgatool.ensure_podman(); fpgatool.ensure_nix_volume()
    compiler=fpgatool.ensure_pipelinec(); prefix=fpgatool.podman_base(pipelinec_dir=compiler)
    prefix[-1:-1]=['--env','FPGA_TOOL_CHIPDB_DIR=/workspace/build/font-v2-timingdb']
    prefix+=['nix','--extra-experimental-features','nix-command flakes','develop','path:/workspace/toolchain','--command']
    container=fpgatool.container_design_path
    for script,*arguments in (('elaborate.sh','/opt/PipelineC',container(entry),container(build),'boards/basys3/pins.xdc','xc7a35tcpg236-1','xc7a35tcpg236.bin','--comb'),('map.sh',container(build),str(args.seed)),('pack.sh',container(build),'entrant-bram-probe-basys3')):
        log=build/(Path(script).stem+'.log')
        try: fpgatool.run(prefix+['bash',container(build/script),*arguments],log_path=log)
        finally: print(log.read_text()[-4000:],flush=True)
    bit=build/'entrant-bram-probe-basys3.bit'
    print('Qualified probe:',bit,hashlib.sha256(bit.read_bytes()).hexdigest())


if __name__=='__main__':
    main()
