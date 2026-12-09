"""Conventional composition of reviewed mapped subsystem boundaries.

Preserve all logic primitives; share the oscillator input and use the video
adapter's existing generated clock and open-drain implementation.
"""
from collections import Counter
from copy import deepcopy
import csv
import json
from pathlib import Path
import re
import subprocess
import sys

import importlib.util


def load_module(name, file):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(file))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


linker = load_module('linker', 'link-machine.py')
bundle = linker.bundle
require = linker.require


def compose(plan, user, uart, video):
    require(plan['profile'] == 'kitchen-sink-v1' and plan['strategy'] == 'linked' and plan['physicalPreservation'] is False, 'unsupported composition')
    require(plan['part'] == linker.PART and plan['clocks'] == {'clk':100.0,'pixel':148.5}, 'wrong device/clock contract')
    u = bundle.load(user/'integration.json')
    a = bundle.load(uart/'integration.json')
    v = bundle.load(video/'integration.json')
    require(plan['subsystems'] == {'userIo':u,'uart':a,'video':v}, 'subsystem contract mismatch')
    ur = bundle.load(user/'receipt.json')
    require(ur['integrationSha256'] == bundle.sha(user/'integration.json') and ur['netlistSha256'] == bundle.sha(user/'mapped.json') and ur['part'] == plan['part'], 'user IO receipt mismatch')
    um = bundle.load(user/'mapped.json')['modules']['user_io']
    require(Counter(c['type'] for c in um['cells'].values()) == ur['resources'], 'user IO resource mismatch')
    linker.graph(um, linker.PRIMITIVES)
    am = bundle.load(uart/'netlist.json')['modules']['top']
    vm = bundle.load(video/'netlist.json')['modules']['top']
    for artifact in (uart,video):
        bundle.verify(artifact,'map',plan['part'])
    ar = bundle.load(uart/'link-receipt.json')
    require(ar['strategy'] == 'linked' and ar['integrationSha256'] == bundle.sha(uart/'integration.json') and ar['netlistSha256'] == bundle.sha(uart/'netlist.json'), 'UART link identity mismatch')
    specs = bundle.load(Path(bundle.load(uart/'stage-manifest.json')['tools']['request']))['components']
    replay, evidence = linker.link(a,(uart/'integration.xdc').read_text(),(uart/'package_pins.csv').read_text(),specs)
    require(replay == am and evidence == ar['components'], 'UART link replay mismatch')
    ve = bundle.load(video/'input-receipt.json')['inputs']['components']
    require(set(ve) == {'generator','mouse'}, 'video component inventory')
    for name,e in ve.items():
        artifact = Path(e['artifact'])
        require(bundle.sha(artifact/'receipt.json') == e['receiptSha256'] and bundle.sha(artifact/'mapped.json') == e['netlistSha256'], 'video component digest mismatch')
    top = deepcopy(vm)
    # The original video platform already owns the single physical IBUF.
    oscillator = vm['ports']['clk']['bits']
    ibufs = [c for c in vm['cells'].values() if c['type']=='IBUF' and c['connections']['I']==oscillator]
    require(len(ibufs)==1, 'ambiguous oscillator ownership')
    raw_clock = ibufs[0]['connections']['O']
    next_bit = max(b for n in vm['netnames'].values() for b in n['bits'] if type(b) is int)+1
    def allocate():
        nonlocal next_bit
        b=next_bit; next_bit+=1; return b
    def insert(name,cell):
        require(name not in top['cells'] and name not in top['netnames'], 'cell collision: '+name)
        top['cells'][name]=cell
    def net(name,record):
        require(name not in top['cells'] and name not in top['netnames'], 'net collision: '+name)
        top['netnames'][name]=record
    def named(name,bits):
        net(name,{'hide_name':0,'bits':bits,'attributes':{}})
    def buffer(name,typ,i,o):
        insert(name,{'hide_name':0,'type':typ,'parameters':{},'attributes':{},'port_directions':{'I':'input','O':'output'},'connections':{'I':i,'O':o}})
    counts={}
    def bind(prefix,module,initial,skip=(),pads=False):
        bits=dict(initial)
        def translate(values):
            result=[]
            for b in values:
                if type(b) is int:
                    if b not in bits: bits[b]=allocate()
                    result.append(bits[b])
                else: result.append(b)
            return result
        for name,p in module['ports'].items():
            if name=='clk': continue
            require(name not in top['ports'], 'duplicate top port')
            fabric=translate(p['bits'])
            physical=[allocate() for _ in fabric] if pads else fabric
            top['ports'][name]={'direction':p['direction'],'bits':physical}
            named(name,physical)
            if pads:
                for i,(f,b) in enumerate(zip(fabric,physical)):
                    buffer(f'platform.{name}.{i}', 'IBUF' if p['direction']=='input' else 'OBUF', [b] if p['direction']=='input' else [f], [f] if p['direction']=='input' else [b])
        for name,n in module['netnames'].items():
            net(prefix+name,dict(n,bits=translate(n['bits'])))
        for name,c in module['cells'].items():
            if name in skip: continue
            insert(prefix+name,dict(c,connections={p:translate(bs) for p,bs in c['connections'].items()}))
        counts[prefix]=len(module['cells'])-len(skip)
        return bits
    require(am['cells']['machine.ibuf']['connections']['I']==am['ports']['clk']['bits'], 'UART oscillator mismatch')
    require(am['cells']['machine.bufg']['connections']['I']==am['cells']['machine.ibuf']['connections']['O'], 'UART clock buffer mismatch')
    # Reuse UART's single system BUFG; both subsystems consume its output.
    mapping=bind('serial.',am,{am['ports']['clk']['bits'][0]:oscillator[0],am['cells']['machine.ibuf']['connections']['O'][0]:raw_clock[0]},skip=('machine.ibuf',))
    sys_clock=mapping[am['cells']['machine.bufg']['connections']['O'][0]]
    named('sys_clk',[sys_clock])
    named('clk_100p0',oscillator)
    named('clk_148p5',top['netnames']['pixel']['bits'])
    bind('user_io.',um,{um['ports']['clk']['bits'][0]:sys_clock},pads=True)
    expected={p['port']:p for p in plan['pins']}
    physical={n if len(p['bits'])==1 else f'{n}[{i}]':p['direction'] for n,p in top['ports'].items() for i in range(len(p['bits']))}
    require(len(expected)==68 and set(expected)==set(physical) and all(p['direction']==physical[n] for n,p in expected.items()), 'composed top port mismatch')
    require(len({p['packagePin'] for p in expected.values()})==68, 'pin collision')
    for n,p in expected.items():
        require({k:p[k] for k in ('packagePin','ioStandard','direction')}=={k:plan['platform']['pins'][p['pad']][k] for k in ('packagePin','ioStandard','direction')}, 'platform pin mismatch')
    # Audit complete domain ownership, not just reported clock frequencies.
    pixel=top['netnames']['pixel']['bits']
    for name,c in top['cells'].items():
        if c['type'] in ('FDRE','FDSE','FDCE','FDPE'):
            expected_clock=[sys_clock] if name.startswith(('serial.','user_io.')) else pixel
            require(c['connections']['C']==expected_clock, 'unexpected sequential domain: '+name)
    require(sum(c['type']=='MMCME2_ADV' for c in top['cells'].values())==2 and sum(c['type']=='BUFG' for c in top['cells'].values())==5, 'clock infrastructure mismatch')
    components={'userIo':{'artifact':str(user),'receiptSha256':bundle.sha(user/'receipt.json'),'netlistSha256':ur['netlistSha256'],'resources':ur['resources']},**ar['components'],**ve}
    require(set(components)==set(plan['instances']), 'component inventory mismatch')
    return top, components, counts


def main(plan_file,user,uart,video,receipt_file,package_pins,cells,out):
    plan=bundle.load(plan_file)
    top,components,counts=compose(plan,user,uart,video)
    bundle.write(Path('top.json'),{'creator':'ANANA kitchen-sink conventional composition v1','modules':{'top':top}})
    with open('map.log','w') as log:
        subprocess.run(['yosys','-Q','-T','-p',f'read_verilog -lib {cells} {cells.parent / "cells_xtra.v"}; read_json top.json; hierarchy -check -top top; check -assert; select top; write_verilog -selected integration.v'],stdout=log,stderr=subprocess.STDOUT,check=True)
    out.mkdir()
    for src,name in [(Path('top.json'),'netlist.json'),(plan_file,'integration.json'),(package_pins,'package_pins.csv'),(Path('map.log'),'reports/map.log'),(Path('integration.v'),'integration.v')]: bundle.copy(src,out/name)
    valid={p['pin'] for p in csv.DictReader(package_pins.read_text().splitlines()) if re.fullmatch(r'IOB_X\d+Y\d+',p['site'])}
    xdc=[]
    for p in plan['pins']:
        require(p['packagePin'] in valid and p['ioStandard']=='LVCMOS33','invalid physical pin')
        n=p['port']; selector='{'+n+'}' if '[' in n else n
        xdc.extend([f'set_property LOC {p["packagePin"]} [get_ports {selector}]',f'set_property IOSTANDARD {p["ioStandard"]} [get_ports {selector}]'])
        if p['direction']=='inout': xdc.append(f'set_property PULLUP true [get_ports {selector}]')
    (out/'pins.xdc').write_text('\n'.join(xdc)+'\n')
    (out/'clocks.py').write_text(''.join(f'ctx.addClock({n!r}, {r})\n' for n,r in plan['clocks'].items()))
    bundle.write(out/'clocks.json',{'unit':'MHz','clocks':plan['clocks']})
    # Retain each actual generated integration projection, not a substitute RTL.
    for artifact,name in [(user,'user-io'),(uart,'uart'),(video,'video')]:
        bundle.copy(artifact/'integration.v',out/'integration'/f'{name}.v')
        bundle.copy(artifact/'integration.json',out/'integration'/f'{name}.json')
    bundle.write(out/'link-receipt.json',{'schema':1,'strategy':'linked','physicalPreservation':False,'components':components,'integrationSha256':bundle.sha(plan_file),'netlistSha256':bundle.sha(out/'netlist.json'),'preservedCellCounts':counts})
    manifest=bundle.load(receipt_file)
    manifest['inputs']={'components':components,'integration':{'manifestSha256':bundle.sha(plan_file)},'constraints':{'pinsSha256':bundle.sha(out/'pins.xdc'),'clocksSha256':bundle.sha(out/'clocks.py')},'strategy':'linked'}
    bundle.write(out/'input-receipt.json',manifest)
    manifest.update(status='succeeded',artifacts=list(bundle.inventory(out).values()))
    bundle.write(out/'stage-manifest.json',manifest)


if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
