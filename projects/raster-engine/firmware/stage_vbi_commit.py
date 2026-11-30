"""Select the independently qualified RAM ingestion/commit path.

Keep the legacy flash-copy build available for exact recovery and comparisons.
All replacements use the original renderer and asset ownership protocol.
"""
import re


def stage_vbi_commit(source):
    text = source.read_text()

    def replace(old,new):
        nonlocal text
        assert text.count(old)==1, old
        text = text.replace(old,new)

    replace('from fpga.rounded_assets import load_rounded_scene',
            'from fpga.staged_rounded_assets import load_staged_rounded_scene')
    replace('palette_reader=palette.read_palette)',
            'palette_reader=palette.read_palette, admission_end=1120)')
    replace('pixel_ack: AsyncWire[uint1_t]',
            'pixel_ack: AsyncWire[uint1_t]\nretire_window: AsyncWire[uint1_t]\ncopy_window: AsyncWire[uint1_t]')
    pattern = r'    scene = load_rounded_scene\(file_port, ([^,]+),\n        ([^,]+), ~lease\.held, uint32_t\(FONT_LAYOUT\), uint1_t\(RDC2_MODE\)\)'
    text, count = re.subn(pattern, r'    retire_safe: uint1_t = synchronize_bit(retire_window)\n    copy_safe: uint1_t = synchronize_bit(copy_window)\n    scene = load_staged_rounded_scene(file_port, \1,\n        \2, (~lease.held) & copy_safe, uint32_t(FONT_LAYOUT), retire_safe)', text)
    assert count==1, 'loader selection'
    replace('    scan = _scanout(_timing(), locked & render_permit, completed, success)',
            '''    beam = _timing()
    # Withdraw permission well before the final visible row's handoff.
    # A late candidate waits another frame. Actual writes still require
    # the acknowledged exclusive lease AND the early vertical blank window.
    retire_window = (beam.pos.y == 1079) & (beam.pos.x < 1024)
    copy_window = (beam.pos.y >= 1080) & (beam.pos.y < 1082)
    scan = _scanout(beam, locked & render_permit, completed, success)''')
    compile(text,str(source),'exec')
    source.write_text(text)
