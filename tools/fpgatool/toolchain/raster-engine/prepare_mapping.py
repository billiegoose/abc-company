import hashlib
import json
from pathlib import Path
import sys
from collections import Counter

out=Path(__file__).parent/'pipelinec/top'
root=Path(__file__).resolve().parents[3]
phase=sys.argv[1]

if phase=='coarse':
    lines=(out/'top_yosys.ys').read_text().splitlines()
    imports=[line for line in lines if line.startswith('ghdl ')]
    assert len(imports)==1
    (out/'fixed-coarse.ys').write_text(imports[0]+'\n'
        'synth_xilinx -flatten -abc9 -nosrl -arch xc7 -top top -run begin:map_memory\n'
        'write_rtlil fixed-coarse.il\n')
    (out/'fixed-map.ys').write_text('read_verilog -lib -specify +/xilinx/cells_sim.v\n'
        'read_verilog -lib +/xilinx/cells_xtra.v\n'
        'read_json fixed-padded.json\nhierarchy -check -top top\n'
        'setattr -set keep 1 w:* a:ASYNC_REG=TRUE %i\n'
        'synth_xilinx -flatten -abc9 -nosrl -arch xc7 -top top -run map_memory:\n'
        'check -assert\nwrite_json fixed-mapped.json\n')
elif phase=='pad':
    doc=json.loads((out/'fixed-coarse.json').read_text())
    # Reuse the project's late BRAM padding and exact projection check. The
    # fixed scene's read-only entrant bank has no write connection to pad.
    source=(root/'scripts/pad_bram_data_lanes.py').read_text()
    original_guard='or nw != 1:'
    assert source.count(original_guard)==1
    source=source.replace(original_guard,'or nw not in (0, 1):')
    enable_guard='if len(enable) != width or any(b != enable[0] for b in enable):'
    assert source.count(enable_guard)==1
    source=source.replace(enable_guard,'if nw and (len(enable) != width or any(b != enable[0] for b in enable)):')
    original_assert="assert all(c['WR_DATA'][k] == '0' for k in padding_positions)"
    assert source.count(original_assert)==1
    source=source.replace(original_assert,"assert not nw or all(c['WR_DATA'][k] == '0' for k in padding_positions)")
    namespace={'__name__':'fixed_radius_late_padder'}
    exec(compile(source,'<pad_bram_data_lanes with read-only support>','exec'),namespace)
    live = (out.parents[1]/'live-rounded.json').is_file()
    entrant_boot = (out.parents[1]/'entrant-boot.json').is_file()
    selected=set()
    memory_attrs={}
    def matches(name):
        return (any(f'.{kind}_demand_fixed_banks' in name for kind in ('a','b','entry','curve_rom'))
                or (entrant_boot or live) and 'demand_entrant_boot' in name
                or live and any(f'.v_cp{i}_rounded_top' in name for i in range(3))
                or 'moving_packet_memory' in name and doc['modules']['top']['cells'][name].get('attributes',{}).get('ram_style')=='block')
    for name,cell in doc['modules']['top']['cells'].items():
        if cell['type']!='$mem_v2':
            continue
        attrs=cell.setdefault('attributes',{})
        if matches(name):
            selected.add(name)
            attrs['ram_style']='block'
        else:
            memory_attrs[name]=attrs.pop('ram_style',None)
    expected = 9 if entrant_boot else 11 if live else 7 if (out.parents[1]/'scene-radii.json').is_file() else 6
    assert len(selected)==expected, sorted(selected)
    result,report=namespace['pad_memories'](doc)
    assert {mem['name'] for mem in report}==selected
    for name,style in memory_attrs.items():
        if style is not None:
            result['modules']['top']['cells'][name]['attributes']['ram_style']=style
    (out/'fixed-padded.json').write_text(json.dumps(result,separators=(',',':'))+'\n')
    (out/'fixed-padding-audit.json').write_text(json.dumps(report,indent=2)+'\n')
    print('Checked logical projection after padding endpoint and packet memories',flush=True)
elif phase=='audit':
    path=out/'fixed-mapped.json'
    doc=json.loads(path.read_text())
    top=doc['modules']['top']
    cells=top['cells']
    used={bit for c in cells.values() for p,d in c['port_directions'].items() if d=='input'
          for bit in c['connections'][p] if isinstance(bit,int)}
    result=[]
    repaired=[]
    for name,cell in cells.items():
        t=cell['type']
        c=cell['connections']
        if t.startswith('FD') and c.get('D')==['x']:
            if t!='FDSE' or c['CE']!=c['S'] or int(cell['parameters'].get('IS_S_INVERTED','0'),2):
                raise ValueError('Undefined register input is not proved irrelevant: '+name)
            c['D']=['0']
            repaired.append(name)
        if t not in ('RAMB18E1','RAMB36E1'):
            continue
        active_input=sum(isinstance(x,int) for p in ('DIPADIP','DIPBDIP') for x in c.get(p,[]))
        active_output=sum(isinstance(x,int) and x in used for p in ('DOPADOP','DOPBDOP') for x in c.get(p,[]))
        cascades=sum(isinstance(x,int) for p in ('CASCADEINA','CASCADEINB') for x in c.get(p,[]))
        font=any(prefix in name for prefix in ('font_demand_capture','font_rounded_top','font_stage_rounded_top'))
        result.append(dict(name=name,type=t,font=font,parity_inputs=active_input,
                           parity_outputs=active_output,cascades=cascades))
    counts=Counter(c['type'] for c in cells.values())
    assert counts['MMCME2_ADV']==2
    assert 'clk_100p0' in top['ports'] and not {'clk_74p25','clk_148p5'} & top['ports'].keys()
    # A configuration-initialized text-free RDC2 scene has no font
    # requests; synthesis may eliminate its entire font ROM. Runtime
    # firmware must retain the font, regardless of the initial scene.
    static_scene = out.parents[1]/'rdc2-static-scene.json'
    runtime_marker = out.parents[1]/'runtime-font.json'
    runtime_mode = json.loads(runtime_marker.read_text())['mode'] if runtime_marker.is_file() else None
    assert runtime_mode in (None, 'cold', 'hot')
    expected_font_blocks = 2 if runtime_mode == 'hot' else 1
    if static_scene.is_file():
        assert not (out.parents[1]/'live-rounded.json').is_file()
        metadata = json.loads(static_scene.read_text())
        assert metadata['version'] == 2
        assert type(metadata['text_count']) is int and metadata['text_count'] >= 0
        expected_font_blocks = int(metadata['text_count'] != 0)
    assert sum(m['font'] for m in result)==expected_font_blocks
    assert all(any(f'.{kind}_demand_fixed_banks' in m['name'] for m in result) for kind in ('a','b'))
    if (out.parents[1]/'entrant-boot.json').is_file():
        for bank in ('entry_low', 'entry_high'):
            matches = [m for m in result if f'.{bank}_demand_entrant_boot' in m['name']]
            assert len(matches) == 1 and matches[0]['type'] == 'RAMB18E1', (bank, matches)
        assert not any('.entry_demand_entrant_boot' in m['name'] for m in result)
    elif (out.parents[1]/'live-rounded.json').is_file():
        for bank in ('entry_low', 'entry_high'):
            matches = [m for m in result if f'.{bank}_demand_entrant_boot' in m['name']]
            assert len(matches) == 1 and matches[0]['type'] == 'RAMB18E1', (bank, matches)
        # The runtime adapter's parent hierarchy retains the logical entry name.
        # Its only physical BRAMs must be the two independently audited banks.
        entries = [m for m in result if '.entry_demand_fixed_banks' in m['name']]
        assert len(entries) == 2, entries
        assert all(m['type'] == 'RAMB18E1' and any(
            f'.{bank}_demand_entrant_boot' in m['name']
            for bank in ('entry_low', 'entry_high')) for m in entries), entries
    else:
        assert any('.entry_demand_fixed_banks' in m['name'] for m in result)
    runtime_font = (out.parents[1]/'runtime-font.json').is_file()
    if runtime_font:
        assert json.loads(runtime_marker.read_text()) == {'mode':runtime_mode}
        assert expected_font_blocks == (2 if runtime_mode == 'hot' else 1)
        for memory in result:
            if not memory['font']:
                continue
            assert memory['type'] == 'RAMB36E1'
            cell = cells[memory['name']]
            params, pins = cell['parameters'], cell['connections']
            assert params['RAM_MODE'] == 'TDP'
            staging = runtime_mode == 'hot' and 'font_stage_rounded_top' in memory['name']
            for key, width in (('READ_WIDTH_A',0 if staging else 36),('READ_WIDTH_B',36),
                               ('WRITE_WIDTH_A',36),('WRITE_WIDTH_B',0),
                               ('DOA_REG',0),('DOB_REG',0)):
                assert int(params[key],2) == width, (key,params[key])
            assert params['RAM_EXTENSION_A'] == params['RAM_EXTENSION_B'] == 'NONE'
            assert pins['CLKARDCLK'] == pins['CLKBWRCLK']
            assert len(pins['DIADI']) == 32 and all(isinstance(b,int) for b in pins['DIADI'])
            assert len(pins['DIPADIP']) == 4 and all(isinstance(b,int) for b in pins['DIPADIP'])
            assert all(b == '0' for key in ('DIBDI','DIPBDIP','WEBWE') for b in pins[key])
            assert len(pins['WEA']) == 4 and len(set(pins['WEA'])) == 1 and isinstance(pins['WEA'][0],int)
            assert memory['parity_inputs'] == 4
            if runtime_mode == 'cold':
                assert memory['parity_outputs'] == 7
            else:
                assert memory['parity_outputs'] == (4 if staging else 7)
            assert not any('1' in value for key,value in params.items() if key.startswith(('INIT_','INITP_')))
            memory['writable_packed_font'] = True
    failed=[m for m in result if m['cascades'] or
            (m['parity_inputs'] and not m.get('writable_packed_font',False)) or
            (m['parity_outputs'] and not m['font'])]
    report=dict(memory=result,irrelevant_fdse_inputs=repaired,
        resources=dict(luts=sum(counts[f'LUT{i}'] for i in range(1,7))+counts['LUT6_2'],
                       flip_flops=sum(v for k,v in counts.items() if k.startswith('FD')),
                       ramb36=counts['RAMB36E1'],ramb18=counts['RAMB18E1'],dsp=counts['DSP48E1']),
        verified_data_lanes=not failed)
    (out/'fixed-pin-audit.json').write_text(json.dumps(report,indent=2)+'\n')
    if failed:
        raise ValueError('Unexpected BRAM parity or cascade pins: '+repr(failed))
    # nextpnr has no interpretation for synthesis-only hierarchy records.
    top['cells']={name:c for name,c in cells.items() if c['type']!='$scopeinfo'}
    (out/'fixed-route-input.json').write_text(json.dumps(doc,separators=(',',':'))+'\n')
    print('Audited all block-memory pins and verified both MMCMs',report['resources'],flush=True)
else:
    raise ValueError(phase)
