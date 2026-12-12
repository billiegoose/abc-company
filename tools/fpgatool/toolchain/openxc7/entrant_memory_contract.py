"""Physical mapping contract for the isolated entrant BRAM experiments."""


def check(top, *, split):
    cells = top['cells']
    if 'clk_100p0' not in top['ports'] or any(c['type'] == 'MMCME2_ADV' for c in cells.values()):
        raise ValueError('entrant probe must use the board clock directly')
    memories = {name: c for name, c in cells.items() if c['type'] in ('RAMB18E1', 'RAMB36E1')}
    if len(memories) != (2 if split else 1):
        raise ValueError('unexpected entrant BRAM count')
    used = {bit for c in cells.values() for port, direction in c['port_directions'].items()
            if direction == 'input' for bit in c['connections'][port] if type(bit) is int}
    for name, cell in memories.items():
        p, c = cell['parameters'], cell['connections']
        widths = {key: int(p[key], 2) for key in ('READ_WIDTH_A', 'READ_WIDTH_B', 'WRITE_WIDTH_A', 'WRITE_WIDTH_B')}
        if split:
            if max(widths.values()) > 36 or not (widths['WRITE_WIDTH_A'] or widths['WRITE_WIDTH_B']):
                raise ValueError('unexpected split entrant RAM widths: '+name)
        elif (cell['type'] != 'RAMB36E1' or p['RAM_MODE'] != 'SDP'
                or widths['READ_WIDTH_A'] != 72 or widths['WRITE_WIDTH_B'] != 72
                or c['ADDRARDADDR'] != c['ADDRBWRADDR'] or c['CLKARDCLK'] != c['CLKBWRCLK']
                or c['ENARDEN'] != ['1'] or c['ENBWREN'] != ['1']
                or len(set(c['WEBWE'][:7])) != 1 or type(c['WEBWE'][0]) is not int or c['WEBWE'][7] != '0'):
            raise ValueError('unexpected wide entrant RAM pins: '+name)
        if any(type(bit) is int for port in ('DIPADIP', 'DIPBDIP', 'CASCADEINA', 'CASCADEINB') for bit in c.get(port, ())):
            raise ValueError('entrant BRAM uses parity or cascade inputs: '+name)
        if any(type(bit) is int and bit in used for port in ('DOPADOP', 'DOPBDOP') for bit in c.get(port, ())):
            raise ValueError('entrant BRAM uses parity outputs: '+name)
    return {'variant': 'split' if split else 'wide', 'memories': sorted(memories), 'verified_data_lanes': True}
