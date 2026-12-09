"""Bind immutable independently mapped video modules to the platform wrapper."""
import collections
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(path, value):
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + '\n')


def require(value, why):
    if not value:
        raise ValueError(why)


def main(plan_file, wrapper, generator, mouse, receipt_file, cells, out):
    plan = json.loads(plan_file.read_text())
    require(plan['profile'] == 'video-1080p-v1' and plan['backend'] == 'openxc7', 'invalid video integration profile')
    evidence = {}
    modules = {}
    for instance, artifact in [('generator', generator), ('mouse', mouse)]:
        receipt = json.loads((artifact/'receipt.json').read_text())
        contract = receipt['request']
        component = plan['components'][instance]
        view = component['views']['pypeline']
        require(all(contract[k] == component[k] for k in ('identity','ports','clocks','latency')) and contract['top'] == view['top'] and contract['sources'] == view['sources'], 'video component contract mismatch')
        require(all(sha(artifact/n) == h for n,h in receipt['sha256'].items()), 'video component digest mismatch')
        mod = json.loads((artifact/'mapped.json').read_text())['modules'][view['top']]
        require(collections.Counter(c['type'] for c in mod['cells'].values()) == receipt['resources'], 'video resource receipt mismatch')
        # Private Yosys identifiers are not stable through flatten. Assign
        # deterministic public names before linking, retaining every primitive.
        mod['cells'] = {f'component_cell_{i:05d}': dict(cell, hide_name=0)
                        for i, (_, cell) in enumerate(sorted(mod['cells'].items()))}
        modules[view['top']] = mod
        evidence[instance] = {'artifact': str(artifact), 'receiptSha256': sha(artifact/'receipt.json'), 'netlistSha256': receipt['sha256']['mapped.json'], 'resources': receipt['resources']}
    # Synthesize only the physical adapter. Give Yosys black-box port stubs,
    # not component internals, during the wrapper's technology mapping.
    write(Path('components.json'), {'modules': modules})
    declarations = []
    for name, mod in modules.items():
        ports = []
        for port, spec in mod['ports'].items():
            width = len(spec['bits'])
            ports.append(f"{spec['direction']} wire " + (f'[{width-1}:0] ' if width > 1 else '') + port)
        declarations.append(f'(* blackbox *) module {name}('+', '.join(ports)+'); endmodule')
    Path('stubs.v').write_text('\n'.join(declarations)+'\n')
    top = plan['components']['generator']['views']['pypeline']['top']
    commands = f'read_verilog -lib {cells} {cells.parent / "cells_xtra.v"}; read_verilog -lib stubs.v; read_verilog -DVIDEO_GENERATOR={top} {wrapper}; hierarchy -check -top video_platform; synth_xilinx -abc9 -family xc7 -top video_platform; write_json adapter.json'
    with open('map.log','w') as log:
        subprocess.run(['yosys','-Q','-T','-p',commands],stdout=log,stderr=subprocess.STDOUT,check=True)
    adapter = json.loads(Path('adapter.json').read_text())
    adapter['modules'] = {'video_platform': adapter['modules']['video_platform'], **modules}
    write(Path('bound.json'), adapter)
    with open('map.log','a') as log:
        subprocess.run(['yosys','-Q','-T','-p',f'read_verilog -lib {cells} {cells.parent / "cells_xtra.v"}; read_json bound.json; hierarchy -check -top video_platform; flatten; delete t:$scopeinfo; rename video_platform top; check -assert; select -module top; write_json -selected top.json'],stdout=log,stderr=subprocess.STDOUT,check=True)
    linked = json.loads(Path('top.json').read_text())['modules']['top']
    # Every original component primitive must remain with the same type and parameters.
    for instance, artifact in [('generator', generator), ('mouse', mouse)]:
        name = plan['components'][instance]['views']['pypeline']['top']
        original = modules[name]['cells']
        bit_map = {'0': '0', '1': '1'}
        for key, cell in original.items():
            actual = linked['cells'].get(instance+'.'+key)
            require(actual is not None and all(actual[k] == cell[k] for k in ('type','parameters','port_directions')), f'component primitive changed: {instance}.{key}')
            require(set(actual['connections']) == set(cell['connections']), 'component pin inventory changed')
            for port, bits in cell['connections'].items():
                mapped_bits = actual['connections'][port]
                require(len(bits) == len(mapped_bits), 'component connection width changed')
                for old, new in zip(bits, mapped_bits):
                    require(bit_map.setdefault(old, new) == new, 'component connectivity changed')
        require(sum(n.startswith(instance+'.component_cell_') for n in linked['cells']) == len(original), 'unexpected component primitive inventory')
        # Preserve initialized register outputs, including bits packed in aliases.
        def initial_bits(module):
            result = {}
            for net in module['netnames'].values():
                init = net.get('attributes', {}).get('init')
                if init is not None:
                    for bit, value in zip(net['bits'], reversed(init)):
                        if value in ('0', '1'):
                            require(result.setdefault(bit, value) == value, 'conflicting initialized bit')
            return result
        after = initial_bits(linked)
        for bit, value in initial_bits(modules[name]).items():
            if bit in bit_map:
                require(after.get(bit_map[bit], bit_map[bit]) == value, 'component initialization changed')
    out.mkdir()
    (out/'netlist.json').write_bytes(Path('top.json').read_bytes())
    (out/'integration.v').write_bytes(wrapper.read_bytes())
    (out/'integration.json').write_bytes(plan_file.read_bytes())
    (out/'reports').mkdir(); (out/'reports/map.log').write_bytes(Path('map.log').read_bytes())
    pins = [('clk', 'oscillator')]
    pins += [(v['pad'],v['pad']) for v in plan['external'].values()]
    for name,v in plan['vga'].items():
        port = 'VGA_'+name.upper()
        pins += [(port+(f'[{i}]' if len(v['pads'])>1 else ''),p) for i,p in enumerate(v['pads'])]
    require(len(pins)==17 and len(set(p for _,p in pins))==17, 'pin ownership collision')
    xdc=[]
    for port,pad in pins:
        pin=plan['platform']['pins'][pad]
        selector='{'+port+'}' if '[' in port else port
        xdc += [f'set_property LOC {pin["packagePin"]} [get_ports {selector}]', f'set_property IOSTANDARD {pin["ioStandard"]} [get_ports {selector}]']
        if pad.startswith('PS2'): xdc.append(f'set_property PULLUP true [get_ports {selector}]')
    (out/'pins.xdc').write_text('\n'.join(xdc)+'\n')
    clocks={'clk':100.0,'pixel':148.5}
    (out/'clocks.py').write_text(''.join(f'ctx.addClock({name!r}, {rate})\n' for name,rate in clocks.items()))
    write(out/'clocks.json', {'unit':'MHz','clocks':clocks})
    manifest=json.loads(receipt_file.read_text())
    manifest['inputs']={'components':evidence,'integration':{'manifestSha256':sha(plan_file),'wrapperSha256':sha(wrapper)},'constraints':{'pinsSha256':sha(out/'pins.xdc'),'clocksSha256':sha(out/'clocks.py')}}
    write(out/'input-receipt.json',manifest)
    manifest['artifacts']=[{'path':p.relative_to(out).as_posix(),'format':p.suffix.lstrip('.'),'bytes':p.stat().st_size,'sha256':sha(p)} for p in sorted(out.rglob('*')) if p.is_file()]
    manifest['status']='succeeded'
    write(out/'stage-manifest.json',manifest)

if __name__=='__main__':
    main(*map(Path,sys.argv[1:]))
