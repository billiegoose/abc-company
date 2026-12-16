"""Mapped BRAM lane acceptance for experimental raster producers."""

def verify_data_lanes(design, *, all_memories=False, packet_mode=False):
    """Audit run banks, or every BRAM for the new scene target.

    The already verified RX01 target retains its original run-bank audit.
    Scene banks must avoid parity, including the Y row-pointer table.
    Audit the font block separately from scene banks because it uses parity as data.
    """
    bank_names = ('packet_low', 'packet_mid', 'packet_high') if packet_mode else ('run_low', 'run_mid', 'run_high')
    found = set()
    blocks = 0
    bram18 = 0
    bram36 = 0
    font_blocks = 0
    font_parity_bits = 0
    for module in design['modules'].values():
        parity_outputs = set()
        for name, cell in module.get('cells', {}).items():
            bank = next((bank for bank in bank_names if bank+'_' in name), None)
            if cell['type'] not in ('RAMB36E1', 'RAMB18E1'):
                continue
            if bank is not None:
                found.add(bank)
                blocks += 1
            if cell['type'] == 'RAMB18E1':
                bram18 += 1
            else:
                bram36 += 1
            if bank is None and not all_memories:
                continue
            font = all_memories and ('ram_scene_font_py_' in name or 'font_demand_top_py_' in name or 'font_demand_memory_py_' in name)
            if font:
                font_blocks += 1
                connections = cell['connections']
                widths = cell['parameters']
                data_bits, parity_bits = (32, 4) if packet_mode else (29, 3)
                if (cell['type'] != 'RAMB36E1' or
                        any(int(widths[key], 2) != 36 for key in ('READ_WIDTH_A', 'READ_WIDTH_B', 'WRITE_WIDTH_A')) or
                        int(widths['WRITE_WIDTH_B'], 2) != 0 or
                        sum(isinstance(bit, int) for bit in connections['DIADI']) != data_bits or
                        sum(isinstance(bit, int) for bit in connections['DIPADIP']) != parity_bits or
                        any(bit != '0' for bit in connections['DIBDI'] + connections['DIPBDIP'])):
                    raise ValueError('Unexpected font BRAM mapping: '+name)
                font_parity_bits += parity_bits
            else:
                for port in ('DIPADIP', 'DIPBDIP'):
                    if any(isinstance(bit, int) for bit in cell['connections'].get(port, ())):
                        raise ValueError('Memory uses a BRAM parity input: '+name)
            for port in ('CASCADEINA', 'CASCADEINB'):
                if any(isinstance(bit, int) for bit in cell['connections'].get(port, ())):
                    raise ValueError('Memory uses an unsupported native BRAM cascade: '+name)
            if not font:
                for port in ('DOPADOP', 'DOPBDOP'):
                    parity_outputs.update(bit for bit in cell['connections'].get(port, ()) if isinstance(bit, int))
        for name, cell in module.get('cells', {}).items():
            for port, direction in cell.get('port_directions', {}).items():
                if direction == 'input' and parity_outputs.intersection(cell['connections'][port]):
                    raise ValueError('Memory uses a BRAM parity output: '+name)
    if found != set(bank_names):
        raise ValueError('Mapped design does not contain all three data-only run banks')
    if all_memories and font_blocks != 1:
        raise ValueError('Expected exactly one font BRAM')
    return {'audit_scope': 'all_memories' if all_memories else 'run_banks',
            'run_bram_blocks': 0 if packet_mode else blocks, 'packet_bram_blocks': blocks if packet_mode else 0, 'bram18_blocks': bram18, 'bram36_blocks': bram36,
            'parity_payload_bits': font_parity_bits, 'font_bram36_blocks': font_blocks,
            'font_parity_payload_bits': font_parity_bits, 'scene_parity_payload_bits': 0,
            'native_cascades': 0}
