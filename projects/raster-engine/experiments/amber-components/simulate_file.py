"""Replace physical flash and MMCMs with a file ROM and explicit test clocks."""
import hashlib
from pathlib import Path
import shutil
import struct
import subprocess
import sys

from fpga.rounded_format import compile_rounded_scene
from scripts.rounded_pixel_reference import RoundedPixelReference

MOCK = '''
from hardware.file_bus import SCENE, OPEN, idle_file
from hardware.mini_filesystem import TYPE_SCENE, file_read_t

_binary = Path(__file__).with_name('rounded-scene.bin').read_bytes()
FILE_SIZE = len(_binary)
_file_rom, _ = make_ram(uint8_t, 1 << (FILE_SIZE-1).bit_length(),
    ports=('r',), read_latency=1, init=tuple(_binary))


@hw_func
def file_source(command: file_command_t) -> file_port_t:
    open_handle: Reg[uint1_t] = 0
    offset: Reg[uint16_t] = 0
    remaining: Reg[uint13_t] = 0
    addressed: uint16_t = offset
    pending: uint13_t = remaining
    idle: file_read_t = idle_file()
    response = _file_rom(_file_rom.p0_in_t(addr=addressed, valid=pending != 0))
    if pending != 0:
        remaining = pending - 1
        offset = addressed + 1
    elif command.valid:
        if command.operation == OPEN:
            open_handle = 1
        else:
            offset = command.offset
            remaining = command.length
    delivering: uint1_t = (pending != 0) | response.p0.valid
    busy: uint1_t = delivering | command.valid
    file: file_read_t = file_read_t(flash=idle.flash, opened=open_handle, object_type=TYPE_SCENE,
        length=FILE_SIZE, busy=busy, error=0, data=response.p0.rd_data,
        valid=response.p0.valid, done=0)
    # The real arbiter can report READY and BUSY on the acceptance edge.
    return file_port_t(destination=SCENE, granted=1, ready=~delivering, file=file, digest=1)
'''


def simulate_file(directory, entry, build, scene, font, *, lease_cycle=False):
    image = compile_rounded_scene(scene, font)
    (directory/'fpga/rounded-scene.bin').write_bytes(image.to_bytes())
    source = directory/'fpga/rounded_top.py'
    text = source.read_text()
    for line in ('import fpgatool_board.basys3.qspi as board_flash',
                 'import fpgatool_board.basys3.live_flash as board_live_flash',
                   'import fpgatool_board.basys3.seven_segment_display as fault_display',
                   'from hardware.fault_reporter import fault_reporter',
                 '_bus = make_file_arbiter(scene_name=FILENAME)'):
        text = text.replace(line+'\n','')
    start = text.index('renderer_clock:')
    end = text.index('request:',start)
    text = text[:start]+'video_memory_clock: AsyncWire[uint1_t]\n'+text[end:]
    start = text.index('@MAIN(100.0)')
    end = text.index('@MAIN(74.25)\ndef read_font()',start)
    service = text[text.index('@MAIN(74.25)\ndef service_scene()',start):
                   text.index('    visible:',start)]
    service = service.replace('    retire: Reg[uint1_t] = 0\n','')
    service = service.replace('board_live_flash.reload_request','uint1_t(0)').replace('board_live_flash.clear_error','uint1_t(0)')
    bus_start = service.index('    bus = ')
    bus_end = service.index('    assets = scene.assets',bus_start)
    service = service[:bus_start]+'    file_port = file_source(scene.command)\n'+service[bus_end:]
    if lease_cycle:
        # Only the request into the real lease is controllable. The real
        # loader still performs cold boot, and all asset strobes reach the
        # unchanged production memory interfaces.
        assert service.count('def service_scene():') == 1
        service = service.replace('def service_scene():', 'def service_scene(test_want: uint1_t):')
        assert service.count('scene_lease(assets.ready,') == 1
        service = service.replace('scene_lease(assets.ready,', 'scene_lease(assets.ready & test_want,')
        service += '''    test_ready = assets.ready
    test_held = lease.held
    test_permit = lease.permit
    test_palette_write = assets.palette_write
    test_edge_write = assets.edge_write
    test_text_write = assets.text_write
    test_codepoint_write = assets.codepoint_write
    test_curve_write = assets.curve_write
    test_loader_error = scene.error
    test_render_fault = render_fault
'''
    text = text[:start]+MOCK+'\n\n'+service+'\n\n'+text[end:]
    text = text.replace('def scan_components():',
        'def scan_components(test_pixel_clock: uint1_t):\n    video_memory_clock = test_pixel_clock')
    text = text.replace('locked: uint1_t = synchronize_clock_lock(pixel_locked)','locked: uint1_t = 1')
    if lease_cycle:
        old = 'def scan_components(test_pixel_clock: uint1_t):'
        assert text.count(old) == 1
        # Explicit scalar output pins avoid flattened bus identifiers.
        old = '    video = scan.output.video'
        assert text.count(old) == 1
        text = text.replace(old, old+'''
    test_live = scan.enabled
    test_ack = scan.lease_ack
    test_deadline = scan.deadline
    test_underrun = scan.output.underrun''')
        marker = 'video_memory_clock: AsyncWire[uint1_t]\n'
        assert text.count(marker) == 1
        text = text.replace(marker, marker+'''test_ready: Output[uint1_t]
test_held: Output[uint1_t]
test_permit: Output[uint1_t]
test_palette_write: Output[uint1_t]
test_edge_write: Output[uint1_t]
test_text_write: Output[uint1_t]
test_codepoint_write: Output[uint1_t]
test_curve_write: Output[uint1_t]
test_loader_error: Output[uint1_t]
test_render_fault: Output[uint1_t]
test_live: Output[uint1_t]
test_ack: Output[uint1_t]
test_deadline: Output[uint1_t]
test_underrun: Output[uint1_t]
''')
    compile(text, str(source), 'exec')
    source.write_text(text)
    entry.write_text(entry.read_text()+'\n# scene image: '+hashlib.sha256(image.to_bytes()).hexdigest()+'\n')
    reference = RoundedPixelReference(scene, font)
    with (build/'expected-frame.rgb444').open('wb') as out:
        for row in range(1080):
            out.write(struct.pack('<1920H', *(image.palette[layer] for layer in reference.render(row))))
    verifier = Path(__file__).with_name('verify_lease_cycles.py' if lease_cycle else 'verify_frame.py')
    if lease_cycle:
        entry.write_text(entry.read_text()+'\n# lease test source: '+hashlib.sha256(source.read_bytes()+verifier.read_bytes()).hexdigest()+'\n')
    verify = build/verifier.name
    shutil.copy2(verifier, verify)
    subprocess.run(['/bin/bash','-c','ulimit -s 65532 && exec "$@"',
        'verify',sys.executable,str(verify),str(entry)],check=True)
