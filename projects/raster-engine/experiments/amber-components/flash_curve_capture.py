"""Stage the same curve loader against a physical file bus or a simulated file."""
from fpga.rounded_format import compile_rounded_scene, CURVES_OFFSET, CURVE_WORDS, RDC2_CURVE_WORDS
from dataclasses import replace
import json

IMPORTS = """from fpga.demand_curve_flash import load_flash_curves
from hardware.file_bus import file_command_t, file_port_t
"""

BOARD = """import fpgatool_board.basys3.qspi as board_flash
import fpgatool_board.basys3.leds as leds
import fpgatool_board.basys3.seven_segment_display as fault_display
from hardware.fault_reporter import fault_reporter
from hardware.file_bus import make_file_arbiter
from fpga.rounded_format import FILENAME
_bus = make_file_arbiter(scene_name=FILENAME)

@hw_func
def flash_curve_source() -> demand_load_t:
    file_port: Reg[file_port_t]
    result = load_flash_curves(file_port)
    bus = _bus(concat(board_flash.QspiDQ3_I, board_flash.QspiDQ2_I,
                     board_flash.QspiDQ1_I, board_flash.QspiDQ0_I),
        file_command_t(valid=0,destination=0,operation=0,offset=0,length=0,claim=0,release=0),
        result.command, uint1_t(0))
    file_port = bus.scene
    pins = bus.flash
    board_flash.QspiCSn = board_flash.drive_clock_and_cs(pins.cclk,pins.cs_n,~pins.busy)
    board_flash.QspiDQ0_O = pins.dq0
    board_flash.QspiDQ0_T = pins.dq0_t
    board_flash.QspiDQ1_O = pins.dq1
    board_flash.QspiDQ1_T = pins.dq1_t
    board_flash.QspiDQ2_O = pins.dq2
    board_flash.QspiDQ2_T = pins.dq2_t
    board_flash.QspiDQ3_O = pins.dq3
    board_flash.QspiDQ3_T = pins.dq3_t
    return result.assets
"""

SIM = """
@hw_func
def flash_curve_source() -> demand_load_t:
    file_port: Reg[file_port_t]
    result = load_flash_curves(file_port)
    file_port = file_source(result.command)
    return result.assets
"""

DIAGNOSTICS = """
    leds.LD0 = assets.ready
    leds.LD1 = ready
    leds.LD2 = assets.error
    leds.LD3 = curve_verify_error
    leds.LD4 = uint1_t(0)
    leds.LD5 = uint1_t(0)
    leds.LD6 = uint1_t(0)
    leds.LD7 = uint1_t(0)
    leds.LD8 = uint1_t(0)
    leds.LD9 = uint1_t(0)
    leds.LD10 = uint1_t(0)
    leds.LD11 = uint1_t(0)
    leds.LD12 = uint1_t(0)
    leds.LD13 = uint1_t(0)
    leds.LD14 = uint1_t(0)
    leds.LD15 = uint1_t(0)
    code: uint16_t = 0
    if assets.error:
        code = 0x1001
    elif curve_verify_error:
        code = 0x1002
    display = fault_reporter(code != 0,code)
    fault_display.drive_mask(~display.segments,uint1_t(0),~display.anodes)
"""


def stage_flash_capture(source, scene, font, curves, simulation, *, curve_version=1, descriptors=False, codepoints=False, palette=False, entrants=False, combined=False):
    image = compile_rounded_scene(scene,font,version=curve_version)
    words = tuple(curves.deltas)
    capacity = CURVE_WORDS
    if curve_version == 2:
        assert not any((descriptors,codepoints,palette,entrants,combined))
        capacity = RDC2_CURVE_WORDS
        words = tuple(json.loads((source/'fpga/corner-deltas.json').read_text())['words'])
        assert words[:len(curves.deltas)] == curves.deltas
        image = replace(image,deltas=words)
    binary = image.to_bytes()
    assert tuple(image.entrants) == tuple(curves.entrants), 'flash endpoints differ from baked reference'
    assert binary[CURVES_OFFSET:CURVES_OFFSET+capacity] == bytes(words).ljust(capacity,b'\0'), 'flash curves differ from baked reference'
    assert tuple(image.texts) == tuple(curves.image.texts), 'flash descriptors differ from baked reference'
    imports, board, sim, diagnostics = IMPORTS, BOARD, SIM, DIAGNOSTICS
    if curve_version == 2 or descriptors or codepoints or palette or entrants:
        imports = imports.replace('from fpga.demand_curve_flash import load_flash_curves',
            'from fpga.rounded_assets import load_rounded_scene')
        for transport in ('board', 'sim'):
            body = board if transport == 'board' else sim
            body = body.replace('load_flash_curves(file_port)',
                'load_rounded_scene(file_port, uint1_t(0), uint1_t(0), uint1_t(1), uint32_t(font_layout_signature_value))')
            if transport == 'board':
                board = body
            else:
                sim = body
        from fpga.demand_layout import font_layout_signature
        imports += f'font_layout_signature_value = {font_layout_signature(font)}\n'
        if curve_version == 2:
            board = board.replace('uint32_t(font_layout_signature_value))','uint32_t(font_layout_signature_value), uint1_t(1))')
            sim = sim.replace('uint32_t(font_layout_signature_value))','uint32_t(font_layout_signature_value), uint1_t(1))')
        else:
            diagnostics = diagnostics.replace('curve_verify_error', 'entrant_error' if entrants else 'palette_error' if palette else 'codepoint_error' if codepoints else 'descriptor_error').replace('0x1002', '0x1006' if entrants else '0x1005' if palette else '0x1004' if codepoints else '0x1003')
    if combined:
        assert descriptors and codepoints and palette and entrants
        diagnostics = DIAGNOSTICS.replace('    leds.LD4 = uint1_t(0)', '    leds.LD4 = descriptor_ready')
        diagnostics = diagnostics.replace('    leds.LD5 = uint1_t(0)', '    leds.LD5 = codepoint_ready')
        diagnostics = diagnostics.replace('    leds.LD6 = uint1_t(0)', '    leds.LD6 = checked')
        diagnostics = diagnostics.replace('    leds.LD7 = uint1_t(0)', '    leds.LD7 = entrant_ready')
        diagnostics = diagnostics.replace('    display = fault_reporter',
            '    elif descriptor_error:\n        code = 0x1003\n'
            '    elif codepoint_error:\n        code = 0x1004\n'
            '    elif palette_error:\n        code = 0x1005\n'
            '    elif entrant_error:\n        code = 0x1006\n'
            '    display = fault_reporter')
    if entrants:
        diagnostics = diagnostics.replace('code = 0x1006','code = entrant_fault_code')
    assert tuple(image.codepoints) == tuple(curves.image.codepoints), 'flash codepoints differ from baked reference'
    assert tuple(image.palette) == tuple(curves.image.palette), 'flash palette differs from baked reference'
    path = source/'fpga/demand_capture.py'
    text = path.read_text()
    marker = '@MAIN(74.25)\ndef initialize_curves():'
    assert text.count(marker) == 1
    (source/'fpga/rounded-scene.bin').write_bytes(binary)
    if simulation:
        from file_mock import MOCK
        text = text.replace(marker, imports+MOCK+sim+'\n'+marker)
    else:
        text = text.replace(marker, imports+board+'\n'+marker)
    idle = '    idle_ready: Reg[uint1_t] = 1\n    saved_idle_ready: uint1_t = idle_ready\n    idle_ready = 1\n    assets = demand_load_t(ready=saved_idle_ready,error=0,palette_write=0,\n        edge_write=0,text_write=0,codepoint_write=0,index=0,data=0,\n        edge_count=0,text_count=0,codepoint_count=0,font_layout=0,curve_write=0)'
    assert text.count(idle) == 1
    text = text.replace(idle, '    assets = flash_curve_source()')
    if not simulation:
        text = text.replace('    boot_permit = ready','    boot_permit = ready'+diagnostics)
    path.write_text(text)
