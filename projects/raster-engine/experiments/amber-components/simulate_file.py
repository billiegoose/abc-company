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


def inherited_guard_fds():
    # The qualification parent retains the shared flock while this synchronous
    # launcher passes its open descriptor to the actual HDL verifier.
    import json
    import os
    payload = os.environ.get('FPGATOOL_INHERITED_BUILD_GUARD')
    if payload is None:
        return {}
    fd = json.loads(payload)['fd']
    if type(fd) is not int or fd < 3:
        raise ValueError('invalid inherited guard descriptor')
    os.fstat(fd)
    return {'pass_fds': (fd,)}


def simulate_file(directory, entry, build, scene, font, *, version=1, lease_cycle=False, reload_cycle=False, distinct_cycle=False, staged_vbi=False, max_staged_scene=False, runtime_font=False, hot_font=False, scene_only=False):
    if version != 1 and lease_cycle:
        raise ValueError('RDC2 isolated lease verifier not yet qualified')
    runtime_font = runtime_font or hot_font
    if scene_only and not (hot_font and reload_cycle and distinct_cycle and staged_vbi and version == 2):
        raise ValueError("Scene-only runtime regression requires hot-font RDC2 distinct-cycle mode")
    font_cycle = hot_font and reload_cycle and not scene_only
    scene_cycle = reload_cycle and not font_cycle
    font_mock = ""
    image = compile_rounded_scene(scene, font, version=version)
    (directory/'fpga/rounded-scene.bin').write_bytes(image.to_bytes())
    mock = MOCK
    if runtime_font:
        if not staged_vbi or version != 2 or lease_cycle or (reload_cycle and not hot_font):
            raise ValueError('Runtime font cold simulation requires staged RDC2 without reload probes')
        (directory/'fpga/sim-font.bin').write_bytes(font.binary)
        # Both clients run their actual loader FSMs. The font owns the
        # synthetic transport until it releases its immutable file handle.
        font_mock = MOCK.replace("'rounded-scene.bin'", "'sim-font.bin'")
        for old,new in (('_binary','_font_binary'), ('FILE_SIZE','FONT_FILE_SIZE'),
                        ('_file_rom','_font_file_rom'), ('file_source','font_source'),
                        ('TYPE_SCENE','TYPE_FONT'), ('destination=SCENE','destination=FONT')):
            font_mock = font_mock.replace(old,new)
        font_mock = font_mock.replace('import SCENE, OPEN, idle_file','import FONT, OPEN, idle_file')
        if font_cycle:
            from tests.python.test_font_v2 import changed_font
            from fpga.demand_layout import font_layout_signature
            from fpga.demand_font36_image import pack_font
            alternative = changed_font(font, pattern=0x15555)
            assert font_layout_signature(alternative) == font_layout_signature(font)
            assert compile_rounded_scene(scene, alternative, version=2).to_bytes() == image.to_bytes()
            stride = 8192
            (directory/'fpga/sim-font-pair.bin').write_bytes(font.binary.ljust(stride,b'\0')+alternative.binary.ljust(stride,b'\0'))
            font_mock = font_mock.replace("'sim-font.bin'", "'sim-font-pair.bin'")
            font_mock = font_mock.replace('FONT_FILE_SIZE = len(_font_binary)', 'FONT_FILE_SIZE = 4256')
            font_mock = font_mock.replace('1 << (FONT_FILE_SIZE-1).bit_length()', str(2*stride))
            font_mock = font_mock.replace('def font_source(command: file_command_t)', 'def font_source(command: file_command_t, variant: uint1_t)')
            font_mock = font_mock.replace('    open_handle: Reg[uint1_t] = 0', '    open_handle: Reg[uint1_t] = 0\n    selected: Reg[uint1_t] = 0\n    previous: uint1_t = selected')
            font_mock = font_mock.replace('addr=addressed, valid=', f'addr=addressed | (uint16_t(previous)*{stride}), valid=')
            font_mock = font_mock.replace('            open_handle = 1', '            open_handle = 1\n            selected = variant')
            font_mock = font_mock.replace('digest=1)', 'digest=uint128_t(previous)+1)')
            font_mock = font_mock.replace('TYPE_FONT, file_read_t', 'TYPE_FONT, file_read_t, uint128_t')
            for label, fixture in (('a',font),('b',alternative)):
                h=fixture.header
                packed=pack_font(fixture)
                expected=list(fixture.payload)
                for dest,start,count in ((h[5],0,h[10]),(h[7],packed.rows_base,(h[12]+3)//4),(h[8],packed.kerning_base,128),(h[9],packed.patterns_base,256),((h[26]>>16)&1023,packed.direct_map_base,64)):
                    expected[dest:dest+count]=packed.words[start:start+count]
                assert len(expected)==1024
                (build/f'font-{label}.packed').write_bytes(struct.pack('<1024Q',*expected))
            reference_b=RoundedPixelReference(scene,alternative)
            with (build/'expected-frame-b.rgb444').open('wb') as out:
                for row in range(1080):
                    out.write(struct.pack('<1920H',*(image.palette[layer] for layer in reference_b.render(row))))
    if scene_cycle:
        if distinct_cycle:
            from distinct_fixture import alternate_scene
            if version == 2:
                from scripts.analyze_x_programs import compile_scene as read_scene
                other_scene = read_scene(Path(__file__).resolve().parents[2]/'scenes/amber-components.json')
            else:
                other_scene = alternate_scene()
            other_image = compile_rounded_scene(other_scene, font, version=version)
            compact_b = None
            if max_staged_scene:
                from dataclasses import replace
                from fpga.rounded_format import RDC2_MAX_LENGTH
                # Preserve every referenced Unicode scalar and rendered pixel.
                # Fill the unreferenced tail to exercise the full commit bound.
                compact_length = len(other_image.to_bytes())
                other_image = replace(other_image, codepoints=other_image.codepoints + (0x41,)*(4095-len(other_image.codepoints)))
                compact_b = other_image.to_bytes()[:compact_length]
                assert len(other_image.to_bytes()) == RDC2_MAX_LENGTH
            a, b = image.to_bytes(), other_image.to_bytes()
            reference_b = RoundedPixelReference(other_scene, font)
            with (build/'expected-frame-b.rgb444').open('wb') as out:
                for row in range(1080):
                    out.write(struct.pack('<1920H', *(other_image.palette[layer] for layer in reference_b.render(row))))
        else:
            from reload_fixture import equivalent_files
            a, b, index = equivalent_files(image, scene, font)
            print(f'Only palette index {index} differs; independent reference proves it invisible', flush=True)
        for name, data in [('a', a), ('b', b)]:
            (build/f'scene-{name}.rdc{version}').write_bytes(data)
            print(f'Scene {name}: {len(data)} bytes, SHA-256 {hashlib.sha256(data).hexdigest()}, BLAKE2s-128 {hashlib.blake2s(data,digest_size=16).hexdigest()}', flush=True)
        rom_b = compact_b if max_staged_scene else b
        stride = 1 << (max(len(a),len(rom_b))-1).bit_length()
        (directory/'fpga/rounded-scene-pair.bin').write_bytes(a.ljust(stride,b'\0')+rom_b.ljust(stride,b'\0'))
        digest_a, digest_b = (int.from_bytes(hashlib.blake2s(v,digest_size=16).digest(),'little') for v in (a,b))
        mock = mock.replace("_binary = Path(__file__).with_name('rounded-scene.bin').read_bytes()", "_binary = Path(__file__).with_name('rounded-scene-pair.bin').read_bytes()")
        mock = mock.replace('FILE_SIZE = len(_binary)', f'FILE_SIZE = {len(a)}')
        mock = mock.replace('1 << (FILE_SIZE-1).bit_length()', str(2*stride))
        mock = mock.replace('from hardware.mini_filesystem import TYPE_SCENE, file_read_t','from hardware.mini_filesystem import TYPE_SCENE, file_read_t, uint128_t')
        mock = mock.replace('def file_source(command: file_command_t)', 'def file_source(command: file_command_t, variant: uint1_t)')
        mock = mock.replace('    open_handle: Reg[uint1_t] = 0', '    open_handle: Reg[uint1_t] = 0\n    selected: Reg[uint1_t] = 0\n    previous: uint1_t = selected')
        mock = mock.replace('addr=addressed, valid=', f'addr=addressed | (uint16_t(previous)*{stride}), valid=')
        mock = mock.replace('            open_handle = 1','            open_handle = 1\n            selected = variant')
        mock = mock.replace('    file: file_read_t = file_read_t(', f'    size: uint24_t = {len(a)}\n    if previous:\n        size = {len(b)}\n    file: file_read_t = file_read_t(').replace('length=FILE_SIZE, busy=busy', 'length=size, busy=busy')
        mock = mock.replace('    return file_port_t(destination=SCENE,', f'    digest: uint128_t = {digest_a}\n    if previous:\n        digest = {digest_b}\n    return file_port_t(destination=SCENE,').replace('digest=1)', 'digest=digest)')

    if max_staged_scene:
        # Generate only the appended, unreferenced U+0041 scalars. Keep
        # the real header/checksum and all referenced bytes in the ROM.
        # The response tag and padding predicate follow the ROM latency.
        old = '    response = _file_rom(_file_rom.p0_in_t(addr=addressed | (uint16_t(previous)*'+str(stride)+'), valid=pending != 0))'
        assert mock.count(old)==1
        mock = mock.replace(old, '''    tail: Reg[uint1_t] = 0
    tail_byte: Reg[uint8_t] = 0
    saved_tail: uint1_t = tail
    saved_byte: uint8_t = tail_byte
    tail = previous & (addressed >= '''+str(len(compact_b))+''')
    tail_byte = uint8_t(0x41) if addressed[1:0] == 0 else uint8_t(0)
    rom_address: uint16_t = addressed | (uint16_t(previous)*'''+str(stride)+''')
    if tail:
        rom_address = 0
    response = _file_rom(_file_rom.p0_in_t(addr=rom_address, valid=pending != 0))
    payload: uint8_t = saved_byte if saved_tail else response.p0.rd_data''')
        mock = mock.replace('data=response.p0.rd_data,','data=payload,')

    mock = mock + "\n" + font_mock
    if staged_vbi:
        # The real arbiter relinquishes its grant after RELEASE. The old ROM
        # substitute held it permanently, which is not a valid staged source.
        mock = mock.replace('granted=1, ready=~delivering', 'granted=command.claim & (~command.release), ready=(~delivering) & command.claim & (~command.release)')

    source = directory/'fpga/rounded_top.py'
    text = source.read_text()
    if runtime_font:
        text = 'from pathlib import Path\n' + text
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
    service = service.replace('board_live_flash.reload_request','test_reload' if reload_cycle else 'uint1_t(0)').replace('board_live_flash.clear_error','uint1_t(0)')
    bus_start = service.index('    bus = ')
    bus_end = service.index('    assets = scene.assets',bus_start)
    if hot_font:
        service = service[:bus_start] + "    font_port = font_source(boot.command)\n    file_port = file_source(scene_command)\n" + service[bus_end:]
    elif runtime_font:
        service = service[:bus_start] + "    font_port = font_source(boot.command)\n    scene_command: file_command_t = scene.command\n    if boot.busy:\n        scene_command = file_command_t(valid=0,destination=0,operation=0,offset=0,length=0,claim=0,release=0)\n    file_port = file_source(scene_command)\n" + service[bus_end:]
    else:
        service = service[:bus_start]+'    file_port = file_source(scene.command)\n'+service[bus_end:]
    if lease_cycle or reload_cycle:
        # Only the request into the real lease is controllable. The real
        # loader still performs cold boot, and all asset strobes reach the
        # unchanged production memory interfaces.
        assert service.count('def service_scene():') == 1
        if lease_cycle:
            service = service.replace('def service_scene():', 'def service_scene(test_want: uint1_t):')
            assert service.count('scene_lease(assets.ready,') == 1
            service = service.replace('scene_lease(assets.ready,', 'scene_lease(assets.ready & test_want,')
        else:
            service = service.replace('def service_scene():', 'def service_scene(test_reload: uint1_t, test_variant: uint1_t):')
            if font_cycle:
                service = service.replace('font_source(boot.command)', 'font_source(boot.command, test_variant)')
            else:
                command = 'scene_command' if scene_only else 'scene.command'
                old = f'file_source({command})'
                assert service.count(old) == 1
                service = service.replace(old, f'file_source({command}, test_variant)')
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
    if reload_cycle:
        service += '    test_done = scene.done\n    test_busy = scene.busy' + (' | font_busy' if scene_only else '') + '\n'
        service += ''.join(f'    test_index_{i} = assets.index[{i}]\n' for i in range(12))
        service += ''.join(f'    test_data_{i} = assets.data[{i}]\n' for i in range(72))
    if hot_font and reload_cycle:
        service += "    test_font_write = active.write\n    test_font_ready = active.ready\n    test_font_busy = font_busy\n    test_font_error = boot.font.error | active.error\n    test_font_publish = active.published\n    test_stage_write = raw_write | boot.packing.write_enable\n"
        service += ''.join(f'    test_font_address_{i} = active.write_address[{i}]\n' for i in range(10))
        service += ''.join(f'    test_font_data_{i} = active.write_data[{i}]\n' for i in range(36))
    text = text[:start]+mock+'\n\n'+service+'\n\n'+text[end:]
    text = text.replace('def scan_components():',
        'def scan_components(test_pixel_clock: uint1_t):\n    video_memory_clock = test_pixel_clock')
    text = text.replace('locked: uint1_t = synchronize_clock_lock(pixel_locked)','locked: uint1_t = 1')
    if lease_cycle or reload_cycle:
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
    if reload_cycle:
        declarations = 'test_done: Output[uint1_t]\ntest_busy: Output[uint1_t]\n'
        declarations += ''.join(f'test_index_{i}: Output[uint1_t]\n' for i in range(12))
        declarations += ''.join(f'test_data_{i}: Output[uint1_t]\n' for i in range(72))
        if hot_font:
            declarations += ''.join(f'{name}: Output[uint1_t]\n' for name in ('test_font_write','test_font_ready','test_font_busy','test_font_error','test_font_publish','test_stage_write'))
            declarations += ''.join(f'test_font_address_{i}: Output[uint1_t]\n' for i in range(10))
            declarations += ''.join(f'test_font_data_{i}: Output[uint1_t]\n' for i in range(36))
        text = text.replace(marker, marker+declarations)
    compile(text, str(source), 'exec')
    source.write_text(text)
    entry.write_text(entry.read_text()+'\n# scene image: '+hashlib.sha256(image.to_bytes()).hexdigest()+'\n')
    reference = RoundedPixelReference(scene, font)
    with (build/'expected-frame.rgb444').open('wb') as out:
        for row in range(1080):
            out.write(struct.pack('<1920H', *(image.palette[layer] for layer in reference.render(row))))
    verifier = Path(__file__).with_name('verify_font_reload.py' if font_cycle else 'verify_reload_cycles.py' if reload_cycle else 'verify_lease_cycles.py' if lease_cycle else 'verify_frame.py')
    if lease_cycle or reload_cycle:
        entry.write_text(entry.read_text()+'\n# lease test source: '+hashlib.sha256(source.read_bytes()+verifier.read_bytes()).hexdigest()+'\n')
    verify = build/verifier.name
    shutil.copy2(verifier, verify)
    if staged_vbi and scene_cycle:
        # Require an uninterrupted display after the initial admitted frame.
        v = verify.read_text()
        v = v.replace('bool locked=false,','bool ever_admitted=false;\n bool locked=false,')
        marker = 'if(frame_open&&x<W&&y<H){'
        assert v.count(marker)==1
        v = v.replace(marker, marker+'\n   if(admitted) ever_admitted=true;\n   else if(ever_admitted) return fail(\"visible frame interrupted by reload\");')
        marker = 'if((cycle&1)==0) {'
        assert v.count(marker)==1
        v = v.replace(marker, 'if(writes && boot_seen && locked && (1084+phase/HT)%VT < H) return fail(\"replacement write outside VBI\");\n  '+marker)
        verify.write_text(v)
    subprocess.run(['/bin/bash','-c','ulimit -s 65532 && exec "$@"',
        'verify',sys.executable,str(verify),str(entry)],check=True, **inherited_guard_fds())
