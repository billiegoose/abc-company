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


def simulate_file(directory, entry, build, scene, font):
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
    text = text[:start]+MOCK+'\n\n'+service+'\n\n'+text[end:]
    text = text.replace('def scan_components():',
        'def scan_components(test_pixel_clock: uint1_t):\n    video_memory_clock = test_pixel_clock')
    text = text.replace('locked: uint1_t = synchronize_clock_lock(pixel_locked)','locked: uint1_t = 1')
    source.write_text(text)
    entry.write_text(entry.read_text()+'\n# scene image: '+hashlib.sha256(image.to_bytes()).hexdigest()+'\n')
    reference = RoundedPixelReference(scene, font)
    with (build/'expected-frame.rgb444').open('wb') as out:
        for row in range(1080):
            out.write(struct.pack('<1920H', *(image.palette[layer] for layer in reference.render(row))))
    verify = build/'verify_frame.py'
    shutil.copy2(Path(__file__).with_name('verify_frame.py'), verify)
    subprocess.run(['/bin/bash','-c','ulimit -s 65532 && exec "$@"',
        'verify',sys.executable,str(verify),str(entry)],check=True)
