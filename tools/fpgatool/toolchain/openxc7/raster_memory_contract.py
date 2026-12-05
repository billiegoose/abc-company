"""Reviewed production raster runtime memory/MMCM structural acceptance."""
from collections import Counter


def check(top):
    cells = top['cells']
    used={bit for c in cells.values() for p,d in c['port_directions'].items() if d=='input'
          for bit in c['connections'][p] if isinstance(bit,int)}
    result=[]
    for name,cell in cells.items():
        t=cell['type']
        c=cell['connections']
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
    expected_font_blocks = 2
    assert sum(m['font'] for m in result)==expected_font_blocks
    assert all(any(f'.{kind}_demand_fixed_banks' in m['name'] for m in result) for kind in ('a','b'))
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
    assert sum('font_stage_rounded_top' in m['name'] for m in result if m['font']) == 1
    for memory in result:
        if not memory['font']:
            continue
        assert memory['type'] == 'RAMB36E1'
        cell = cells[memory['name']]
        params, pins = cell['parameters'], cell['connections']
        assert params['RAM_MODE'] == 'TDP'
        staging = 'font_stage_rounded_top' in memory['name']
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
        assert memory['parity_outputs'] == (4 if staging else 7)
        assert not any('1' in value for key,value in params.items() if key.startswith(('INIT_','INITP_')))
        memory['writable_packed_font'] = True
    failed=[m for m in result if m['cascades'] or
            (m['parity_inputs'] and not m.get('writable_packed_font',False)) or
            (m['parity_outputs'] and not m['font'])]
    report=dict(memory=result,
        resources=dict(luts=sum(counts[f'LUT{i}'] for i in range(1,7))+counts['LUT6_2'],
                       flip_flops=sum(v for k,v in counts.items() if k.startswith('FD')),
                       ramb36=counts['RAMB36E1'],ramb18=counts['RAMB18E1'],dsp=counts['DSP48E1']),
        verified_data_lanes=not failed)
    if failed:
        raise ValueError('Unexpected BRAM parity or cascade pins: '+repr(failed))
    return report
