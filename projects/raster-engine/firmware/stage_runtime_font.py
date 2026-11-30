"""Opt-in runtime RFV2 checkpoint on the qualified staged RDC2 renderer.

Cold loading uses the existing shared-file parser and in-place packed
converter. Once admitted, the font remains immutable in this checkpoint;
subsequent scene reloads do not rewrite it. The next checkpoint adds a
separate candidate RAM and frame-boundary publication.
"""


def stage_runtime_font(source):
    text = source.read_text()

    def replace(old, new):
        nonlocal text
        assert text.count(old) == 1, old
        text = text.replace(old, new)

    replace('from pathlib import Path\n', '')
    replace('from fpga.demand_font36_image import pack_font\n', '')
    replace('from fpga.demand_layout import font_layout_signature\n', '')
    replace('from fpga.font_v2 import FontImage\n', '')
    replace('from hardware.font_v2.types import packed_font_config_t', '''from hardware.font_v2.types import packed_font_config_t
from hardware.font_v2.repack import repack_result_t
from fpga.scene_assets import load_shared_font''')
    start = text.index('_font_source = FontImage(')
    end = text.index('\n_cp0,', start)
    text = text[:start] + '_font = make_font_v2_rom(packed=True)' + text[end:]
    replace('font_read_enable: Wire[uint1_t]', '''font_read_enable: Wire[uint1_t]
font_config: Wire[packed_font_config_t]
font_raw_write: Wire[uint1_t]
font_raw_address: Wire[uint10_t]
font_raw_data: Wire[uint32_t]
font_conversion: Wire[repack_result_t]
font_repack_response: Wire[uint36_t]''')
    replace('    file_port: Reg[file_port_t]', '''    file_port: Reg[file_port_t]
    font_port: Reg[file_port_t]
    font_online: Reg[uint1_t] = 0
    raw_write: Reg[uint1_t] = 0
    raw_address: Reg[uint10_t] = 0
    raw_data: Reg[uint32_t] = 0''')
    replace('    lease = scene_lease(assets.ready, uint32_t(0), pixel_ack)', '''    boot = load_shared_font(font_port, uint1_t(1), uint1_t(0),
        board_live_flash.reload_request & (~font_online), board_live_flash.clear_error,
        uint1_t(1), uint1_t(1), font_repack_response)
    font_online = boot.font.ready
    font_config = boot.packed_config
    font_conversion = boot.packing
    font_raw_write = raw_write
    font_raw_address = raw_address
    font_raw_data = raw_data
    raw_write = boot.font.write_enable
    raw_address = boot.font.write_address
    raw_data = boot.font.write_data
    compatible: uint1_t = (assets.text_count == 0) | (assets.font_layout == boot.font_layout)
    lease = scene_lease(assets.ready & boot.font.ready & compatible, uint32_t(0), pixel_ack)''')
    replace('uint32_t(FONT_LAYOUT), retire_safe)', 'boot.font_layout, retire_safe)')
    replace('file_command_t(valid=0, destination=0, operation=0, offset=0, length=0, claim=0, release=0),', 'boot.command,')
    replace('    file_port = bus.scene', '    file_port = bus.scene\n    font_port = bus.font')
    replace('error: uint1_t = scene.error | fault | render_fault', 'error: uint1_t = boot.font.error | scene.error | fault | render_fault')
    replace('scene.error & scene.done & reload_seen,', '(scene.error & scene.done & reload_seen) | (boot.font.error & boot.done & reload_seen),')
    replace('awaiting_frame: uint1_t = assets.ready & (~visible) & (~error)', 'awaiting_frame: uint1_t = assets.ready & boot.font.ready & compatible & (~visible) & (~error)')
    replace('busy: uint1_t = scene.busy | bus.busy | awaiting_frame', 'busy: uint1_t = boot.busy | scene.busy | bus.busy | awaiting_frame')
    start = text.index('    result = _font(_font.p0_in_t', text.index('def read_font():'))
    end = text.index('\n\n\n@MAIN', start)
    text = text[:start] + '''    convert = font_conversion
    a: uint10_t = font_request_a
    b: uint10_t = font_request_b
    data: uint36_t = 0
    writing: uint1_t = font_raw_write | convert.write_enable
    if font_raw_write:
        a = font_raw_address
        data = uint36_t(font_raw_data)
    elif convert.write_enable:
        a = convert.write_address
        data = convert.write_data
    if convert.read_enable:
        b = convert.read_address
    reading: uint1_t = font_read_enable & render_enable
    result = _font(_font.p0_in_t(addr=a, wr_data=data, wr_en=writing, valid=writing | reading),
                   _font.p1_in_t(addr=b, valid=reading | convert.read_enable))
    font_response_a = result.p0.rd_data
    font_response_b = result.p1.rd_data
    font_repack_response = result.p1.rd_data''' + text[end:]
    start = text.index('    config: packed_font_config_t = packed_font_config_t(')
    end = text.index('    row_sample:', start)
    text = text[:start] + '    config: packed_font_config_t = font_config\n' + text[end:]
    compile(text, str(source), 'exec')
    source.write_text(text)
