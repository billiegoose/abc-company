"""Bounded host-only physical qualification; no flash programming adapters."""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

from applepie import (LeaseError, close_hardware, confirm_cleanup, guarded, operation,
                      remaining as broker_remaining, run_hardware)
from build_manifest import file_identity
from qualification_checks import QualificationError

# A recipe cannot authorize arbitrary firmware that might autonomously write
# flash. New targets require review of the actual boot behavior and stimuli.
QUAD_ENABLE_SCOPE = {'kind': 'conditional-flash-register-write', 'register': 'configuration',
                     'mask': '0x02', 'effect': 'set quad enable if clear; preserve other configuration/status bits',
                     'final_state': 'quad enable may remain set; no asset or configuration-image writes or erases'}

FONT_TARGETS = {
    'fpgatool/uart-font-binary': 'vga_uart_1920_1080_demo',
    'fpgatool/uart-font-aa': 'vga_uart_1920_1080_aa_demo',
    'fpgatool/uart-font-rfv2': 'vga_uart_1920_1080_font_v2_demo',
    'fpgatool/uart-font-rfv2-packed': 'vga_uart_1920_1080_font_v2_packed',
}
QUAD_ENABLE_TARGETS = {'raster-engine/runtime', 'fpgatool/uart-font-rfv2', 'fpgatool/uart-font-rfv2-packed'}
ECHO_TARGETS = frozenset({'fpgatool/uart-echo', 'fpgatool/kitchen-sink-composed'})


VOLATILE_TARGETS = {
    'examples/vga-480p-bars': 'tools/fpgatool/examples/vga_test_bars.py',
    'examples/vga-600p-bars': 'tools/fpgatool/examples/vga_800_600_test_bars.py',
    'examples/vga-720p-bars': 'tools/fpgatool/examples/vga_1280_720_test_bars.py',
    'fpgatool/led-chaser': None,
    'fpgatool/mouse-demo': 'tools/fpgatool/examples/mouse_demo.py',
    'fpgatool/kitchen-sink-composed': None,
    'fpgatool/fault-reporter-demo': 'tools/fpgatool/examples/fault_reporter_demo.py',
    'examples/blink': 'tools/fpgatool/examples/blink.py',
    'examples/blink-vivado': 'tools/fpgatool/examples/blink.py',
    'fpgatool/uart-echo': 'tools/fpgatool/examples/uart_echo.py',
    'examples/vga-1080p-bars': 'tools/fpgatool/examples/vga_1920_1080_test_bars.py',
    'raster-engine/runtime': None,
}


VOLATILE_TARGETS.update({target: 'tools/fpgatool/examples/'+entry+'.py' for target,entry in FONT_TARGETS.items()})


FLASH_READ_TARGETS = frozenset('examples/flash-'+mode+'-read' for mode in ('spi','dspi','qspi'))
QUAD_ENABLE_TARGETS.add('examples/flash-qspi-read')
VOLATILE_TARGETS.update({target:'tools/fpgatool/examples/'+target.split('/')[-1].replace('-','_')+'.py' for target in FLASH_READ_TARGETS})


PARITY_TARGETS = {f'tests/regression-suite/pypeline-parity-{mode}{suffix}':
                  f'tools/fpgatool/examples/pypeline_parity_{mode}.py'
                  for mode in ('auto', 'registers') for suffix in ('', '-vivado')}
VOLATILE_TARGETS.update(PARITY_TARGETS)


FLASH_WRITE_TARGETS = frozenset({'examples/flash-spi-write','examples/flash-qspi-write'})
def require(condition, message):
    if not condition:
        raise QualificationError(message)


@contextmanager
def board_lease(workspace, scope, *, root=None):
    owner = {'workspace': str(workspace), 'task': 'physical target qualification', 'scope': scope}
    try:
        with operation(scope.get('seconds', 180) + 20, root=root, owner=owner):
            yield
    except LeaseError as exc:
        raise QualificationError(str(exc)) from None


def validate_plan(tool, recipe, tests, serial, uart_port, *, flash_register_authorization=None,
                  authorize_flash_register=False):
    if recipe.board != 'basys3' or recipe.id not in VOLATILE_TARGETS:
        raise QualificationError('no reviewed volatile-load adapter for this target')
    entry = VOLATILE_TARGETS[recipe.id]
    if recipe.id == 'fpgatool/led-chaser':
        require(recipe.machine == 'user-io' and recipe.backend == 'fpgatool-openxc7' and recipe.entry is None and recipe.preparation is None and recipe.implementation.bitstream == 'led_chaser' and dict(recipe.acceptance.clocks) == {'board': 100.0}, 'user IO physical profile differs from reviewed machine')
        require(all(t.id == 'controls' and t in recipe.physical_tests for t in tests), 'unreviewed user IO physical stimulus')
    if recipe.id == 'fpgatool/kitchen-sink-composed':
        require(recipe.machine == 'kitchen-sink-bars' and recipe.backend == 'fpgatool-openxc7' and recipe.entry is None and recipe.preparation is None and recipe.implementation.bitstream == 'kitchen_sink_composed_bars' and dict(recipe.acceptance.clocks) == {'board': 100.0, 'pixel': 148.5}, 'composed physical profile differs from reviewed machine')
        require(all(t.id in ('echo-bytes', 'controls', 'video-and-mouse') and t in recipe.physical_tests for t in tests), 'unreviewed composed physical stimulus')
    if recipe.id == 'raster-engine/runtime' and (recipe.backend != 'fpgatool-openxc7' or recipe.preparation is None or recipe.preparation.script != tool.ROOT.parent.parent/'projects/raster-engine/scripts/prepare_raster_engine.py'):
        raise QualificationError('raster preparation differs from reviewed target')
    if recipe.id in PARITY_TARGETS:
        name = recipe.id.rsplit('/', 1)[1]
        mode = 'auto' if '-auto' in name else 'registers'
        require(recipe.machine is None and recipe.preparation is None and
                recipe.implementation.bitstream == name and recipe.implementation.verify == f'parity-{mode}' and
                recipe.implementation.synthesis == ('auto-pipelined' if mode == 'auto' else 'explicit-registers') and
                dict(recipe.acceptance.clocks) == {'board': 100.0} and
                tuple(recipe.qualification.checks) == ('parity-exact-rtl',),
                'parity physical profile differs from reviewed regression target')
        require(len(tests) == 1 and tests[0] in recipe.physical_tests and
                tests[0].id == 'parity-output' and tests[0].kind == 'manual' and
                tests[0].instructions == 'After authorized volatile configuration, observe the Basys 3 indicators.' and
                tests[0].expected == 'The seven-segment display stays dark. Verify cycle-level output with the recipe\'s GHDL fixture.',
                'unreviewed parity observation')
    backend = 'fpgatool-vivado' if recipe.id == 'examples/blink-vivado' or (recipe.id in PARITY_TARGETS and recipe.id.endswith('-vivado')) else 'fpgatool-openxc7'
    if entry is not None and (recipe.backend != backend or recipe.entry != tool.ROOT.parent.parent/entry):
        raise QualificationError('physical entry differs from reviewed target')
    if not tests or any(test.destructive or test.operations for test in tests):
        raise QualificationError('flash operations require a separate actual write plan; this runner cannot execute them')
    if recipe.id in QUAD_ENABLE_TARGETS:
        if not authorize_flash_register or flash_register_authorization != QUAD_ENABLE_SCOPE:
            raise QualificationError('firmware startup can set flash quad-enable; separate exact register authorization required')
    elif flash_register_authorization is not None:
        raise QualificationError('unexpected flash register authorization for this target')
    # Do not silently authorize an unknown automated assertion or arbitrary UART.
    for test in tests:
        if test.kind == 'automated':
            echo = recipe.id in ECHO_TARGETS and test.assertion == 'uart-echo'
            font = recipe.id in FONT_TARGETS and test.assertion == 'uart-font-stimulus'
            flash = recipe.id in FLASH_READ_TARGETS and test.assertion == 'flash-known-text'
            if not (echo or font or flash):
                raise QualificationError(f'unsupported physical assertion: {test.assertion}')
            if not serial or not uart_port:
                raise QualificationError('UART test requires explicit FTDI serial and UART port')
    if recipe.id in FONT_TARGETS:
        if {t.id for t in tests} != {'uart-stimulus','monitor-text'} or [t.id for t in tests] != ['uart-stimulus','monitor-text']:
            raise QualificationError('font qualification requires stimulus followed by human monitor inspection')
        font_specimen(recipe)
        if recipe.id in QUAD_ENABLE_TARGETS:
            font_asset(recipe)
    if not serial or not re.fullmatch(r'[A-Za-z0-9_-]+', serial):
        raise QualificationError('invalid FTDI serial')


def programmer_text(text):
    text = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', text)
    if re.search(r'(?i)\b(error|failed|failure)\b', text):
        raise QualificationError('programmer reported failure')
    return text


def validate_detection(text):
    text = programmer_text(text)
    ids = re.findall(r'(?im)^\s*(?:index\s+\d+\s*:\s*)?idcode\s*[:=]?\s*(?:0x)?([0-9a-f]+)\b', text)
    if len(ids) != 1 or int(ids[0], 16) != 0x0362D093:
        raise QualificationError('JTAG did not identify exactly one expected XC7A35T device')
    return '0x0362d093'


def validate_configuration(text):
    text = programmer_text(text)
    # Require one unambiguous configuration status report. A successful line
    # cannot conceal a later contradictory report or an unset DONE flag.
    status = [line for line in text.splitlines() if re.search(r'(?i)\bisc_done\b',line)]
    if (len(status) != 1 or re.findall(r'(?i)\bisc_done\s+([01])\b',status[0]) != ['1'] or
            re.findall(r'(?i)\bdone\s+([01])\b',status[0]) != ['1'] or
            re.search(r'(?im)\bdone\s+0\b',text)):
        raise QualificationError('volatile configuration lacks unambiguous FPGA DONE evidence')


@guarded()
def transcript(argv, directory, name, deadline):
    log = directory/(name+'.log')
    remaining = deadline-time.monotonic()
    if remaining <= 0:
        raise QualificationError('physical authorization deadline expired')
    with log.open('x') as stream:
        run_hardware(argv, stdout=stream, stderr=subprocess.STDOUT, deadline=deadline)
    return programmer_text(log.read_text(errors='replace')), file_identity(log, directory)


@guarded()
def load(tool, recipe, bitstream, directory, serial, deadline):
    board = tool.board_config(recipe.board)
    command = tool.openfpgaloader_command(board, bitstream, persistent=False)
    prefix = command[:3]
    if serial:
        prefix += ['--ftdi-serial', serial]
    detected, detect_log = transcript(prefix+['--detect'], directory, 'detect', deadline)
    idcode = validate_detection(detected)
    loaded, load_log = transcript(prefix+command[3:], directory, 'volatile-load', deadline)
    validate_configuration(loaded)
    return {'idcode': idcode, 'part': board['fpga']['part'], 'mode': 'volatile-sram',
            'detect_log': detect_log, 'load_log': load_log}


UART_PAYLOAD = b'ANANA!'
UART_BAUD = 115200
UART_FORMAT = '8-N-1'


def validate_uart_assertion(evidence):
    """Validate complete UART evidence and return the exact echo verdict."""
    require(isinstance(evidence,dict) and set(evidence) == {'assertion','sent_hex','received_hex','baud','format'} and
            evidence['assertion'] == 'uart-echo' and type(evidence['baud']) is int and evidence['baud'] == UART_BAUD and
            evidence['format'] == UART_FORMAT and evidence['sent_hex'] == UART_PAYLOAD.hex() and
            isinstance(evidence['received_hex'],str) and re.fullmatch(r'(?:[0-9a-f]{2}){0,7}',evidence['received_hex']) is not None,
            'invalid UART assertion evidence: expected 115200 baud, 8-N-1 and exact stimulus')
    return evidence['received_hex'] == UART_PAYLOAD.hex()


@contextmanager
def _qualification_uart(port, **timeouts):
    from serial import Serial

    # Construct a closed handle and register cleanup before pySerial opens it.
    with close_hardware(Serial(port=None, baudrate=UART_BAUD, bytesize=8,
                               parity='N', stopbits=1, **timeouts)) as connection:
        connection.port = port
        with confirm_cleanup():
            connection.open()
        yield connection


@guarded()
def uart_echo(serial, port, deadline):
    deadline = min(deadline, time.monotonic() + broker_remaining())
    # Associate the selected UART with the same FTDI serial as JTAG. No guessing
    # based on /dev glob order; do not open a different serial device.
    from serial.tools.list_ports import comports
    matches = [p for p in comports() if p.device == port and p.serial_number == serial
               and p.vid == 0x0403 and p.pid == 0x6010]
    if len(matches) != 1:
        raise QualificationError('UART device does not match authorized FTDI adapter')
    payload = UART_PAYLOAD
    remaining = deadline-time.monotonic()
    if remaining < 2:
        raise QualificationError('insufficient authorized time for UART assertion')
    with _qualification_uart(port, timeout=min(1, remaining/2),
                             write_timeout=min(1, remaining/2)) as connection:
        connection.reset_input_buffer()
        if connection.write(payload) != len(payload):
            raise QualificationError('incomplete UART stimulus')
        received = connection.read(len(payload)+1)
    evidence = {'assertion': 'uart-echo', 'sent_hex': payload.hex(), 'received_hex': received.hex(),
                'baud': UART_BAUD, 'format': UART_FORMAT}
    if time.monotonic() > deadline:
        raise QualificationError('UART assertion exceeded authorization deadline')
    return validate_uart_assertion(evidence), evidence


FONT_NAME = 'Anana-Regular-v2.bin'
FONT_PAYLOAD = b'ANANA ABC 0123456789\nEDIT X\x08OK\nabc \xe2\x96\xb2\xe2\x96\xbc\xe2\x96\xa1\n'


def font_specimen(recipe):
    fixtures = [p for p in recipe.qualification.fixtures if p.name == 'uart-font-qualification.txt']
    if len(fixtures) != 1 or fixtures[0].read_bytes() != FONT_PAYLOAD:
        raise QualificationError('missing or changed font specimen')
    return FONT_PAYLOAD


def font_asset(recipe):
    fixtures = [p for p in recipe.qualification.fixtures if p.name == FONT_NAME]
    require(len(fixtures) == 1, 'missing or ambiguous RFV2 font fixture')
    data = fixtures[0].read_bytes()
    require(len(data) == 4256, 'unexpected RFV2 font fixture length')
    return data


def validate_font_asset(recipe, evidence):
    from fpgatool import board_config
    from programming.mini_filesystem import content_id
    data = font_asset(recipe)
    layout = board_config(recipe.board)['flash']
    start = layout['filesystem_index_offset']
    end = layout['size_bytes']
    sector = layout['erase_block_bytes']
    fields = {'name','object_type','slot','address','length','sha256','content_id','mailbox_before','mailbox_granted','mailbox_after'}
    require(isinstance(evidence,dict) and set(evidence)==fields, 'missing or malformed RFV2 asset evidence')
    require(evidence['name']==FONT_NAME and type(evidence['object_type']) is int and evidence['object_type']==2 and
            type(evidence['length']) is int and evidence['length']==len(data) and
            evidence['sha256']==hashlib.sha256(data).hexdigest() and evidence['content_id']==content_id(data).hex(),
            'RFV2 readback differs from qualified fixture')
    slot, address = evidence['slot'], evidence['address']
    require(type(slot) is int and 0 <= slot < (sector-256)//64 and type(address) is int and
            ((layout['user_data_offset'] <= address and address+len(data) <= start) or
             (start+sector <= address and address+len(data) <= end)), 'RFV2 asset outside valid journal or data bounds')
    before, granted, after = (evidence[k] for k in ('mailbox_before','mailbox_granted','mailbox_after'))
    require(all(type(v) is int and 0 <= v <= 0xffffffff for v in (before,granted,after)) and
            before & 15 == 1 and granted & 15 in (6,7) and after & 15 == 1 and
            before >> 16 == granted >> 16 == after >> 16, 'RFV2 ownership or generation evidence invalid')
    return True


@guarded()
def read_font_asset(recipe, serial, deadline, *, mailbox_factory=None, flash_factory=None):
    from fpgatool import board_config
    from programming.live_flash import Mailbox
    from programming.mini_filesystem import MiniFileSystem, JtagSpiFlash, content_id
    from examples.hardware.live_flash_protocol import BEGIN, RELEASE, GRANTED, BUSY
    data = font_asset(recipe)
    layout = board_config(recipe.board)['flash']
    mailbox_factory = mailbox_factory or Mailbox
    flash_factory = flash_factory or JtagSpiFlash
    require(deadline-time.monotonic() >= 20, 'insufficient authorized time for RFV2 asset readback')
    with mailbox_factory(serial) as mailbox:
        before = mailbox.wait(lambda s: s & 15 == 1, 'font loader not ready', fail_on_error=True, timeout=3)
        # BEGIN and RELEASE change only volatile ownership. Never send RELOAD,
        # write-enable, program, erase, or any flash configuration command.
        try:
            mailbox.send(BEGIN)
            granted = mailbox.wait(lambda s: bool(s & GRANTED), 'font readback grant failed', fail_on_error=True, timeout=3)
            raw_flash = flash_factory(mailbox.engine)
            class BoundedReadOnlyFlash:
                def read(self, address, length):
                    result = bytearray()
                    while length:
                        require(deadline-time.monotonic() >= 6, 'RFV2 readback exceeded work budget')
                        count = min(length,251)
                        chunk = raw_flash.read(address,count)
                        require(len(chunk)==count, 'short flash read')
                        result.extend(chunk)
                        address += count
                        length -= count
                    return bytes(result)
            flash = BoundedReadOnlyFlash()
            fs = MiniFileSystem(flash,start=layout['filesystem_index_offset'],end=layout['size_bytes'],sector_size=layout['erase_block_bytes'],legacy_start=layout['user_data_offset'])
            entries,_ = fs.read_index()
            matches = [e for e in entries if e.name == FONT_NAME.encode()]
            require(bool(matches), 'required RFV2 font absent from journal')
            entry = max(matches,key=lambda e:e.slot)
            require(entry.active and entry.object_type==2 and entry.length==len(data) and entry.content_id==content_id(data), 'latest RFV2 font journal entry differs from fixture')
            actual = flash.read(entry.address,entry.length)
            require(actual==data, 'RFV2 font bytes differ from fixture')
        finally:
            mailbox.send(RELEASE)
            after = mailbox.wait(lambda s: not s & (GRANTED|BUSY), 'font readback ownership release failed', timeout=3)
        evidence = dict(name=FONT_NAME,object_type=entry.object_type,slot=entry.slot,address=entry.address,length=len(actual),sha256=hashlib.sha256(actual).hexdigest(),content_id=content_id(actual).hex(),mailbox_before=before,mailbox_granted=granted,mailbox_after=after)
        validate_font_asset(recipe,evidence)
        return evidence


def validate_font_stimulus(recipe, evidence):
    payload = font_specimen(recipe)
    fields = {'assertion','sent_hex','received_hex','baud','format','bytes_written','expected_diagnostics'}
    rfv2 = recipe.id in QUAD_ENABLE_TARGETS
    if rfv2:
        fields.update(('font_mailbox','font_asset'))
    if not (isinstance(evidence,dict) and set(evidence) == fields and
            evidence['assertion'] == 'uart-font-stimulus' and type(evidence['baud']) is int and evidence['baud'] == UART_BAUD and evidence['format'] == UART_FORMAT and
            evidence['sent_hex'] == payload.hex() and type(evidence['bytes_written']) is int and evidence['bytes_written'] == len(payload) and
            evidence['expected_diagnostics'] == f'{len(payload)%256:02X}{payload[-1]:02X}' and
            isinstance(evidence['received_hex'],str) and re.fullmatch(r'(?:[0-9a-f]{2}){0,64}',evidence['received_hex']) is not None):
        raise QualificationError('invalid font stimulus evidence')
    if rfv2:
        status = evidence['font_mailbox']
        if type(status) is not int or not 0 <= status <= 0xffffffff:
            raise QualificationError('invalid RFV2 mailbox status')
        if status & 15 != 1:
            return False
        validate_font_asset(recipe,evidence['font_asset'])
        require(status==evidence['font_asset']['mailbox_after'], 'RFV2 ready status contradicts readback')
    return evidence['received_hex'] == ''


@guarded()
def uart_font_stimulus(recipe, serial, port, deadline):
    deadline = min(deadline, time.monotonic() + broker_remaining())
    from serial.tools.list_ports import comports
    matches = [p for p in comports() if p.device == port and p.serial_number == serial and p.vid == 0x0403 and p.pid == 0x6010]
    if len(matches) != 1:
        raise QualificationError('UART device does not match authorized FTDI adapter')
    payload = font_specimen(recipe)
    if deadline-time.monotonic() < 8:
        raise QualificationError('insufficient authorized time for font stimulus')
    status = None
    if recipe.id in QUAD_ENABLE_TARGETS:
        asset = read_font_asset(recipe,serial,deadline)
        status = asset['mailbox_after']
    else:
        time.sleep(1)
    if deadline-time.monotonic() < 3:
        raise QualificationError('insufficient authorized time after readiness check')
    with _qualification_uart(port, timeout=1, write_timeout=1) as connection:
        connection.reset_input_buffer()
        written = connection.write(payload)
        if written != len(payload):
            raise QualificationError('incomplete font stimulus')
        received = connection.read(64)
    if time.monotonic() >= deadline:
        raise QualificationError('font stimulus exceeded authorization deadline')
    evidence = dict(assertion='uart-font-stimulus', sent_hex=payload.hex(), received_hex=received.hex(), baud=UART_BAUD, format=UART_FORMAT, bytes_written=written, expected_diagnostics=f'{len(payload)%256:02X}{payload[-1]:02X}')
    if status is not None:
        evidence['font_mailbox'] = status
        evidence['font_asset'] = asset
    return validate_font_stimulus(recipe,evidence), evidence


def validate_flash_snapshot(recipe, evidence):
    from flash_qualification import expected_read_frame
    require(isinstance(evidence,dict) and set(evidence)=={'assertion','sent_hex','received_hex','baud','format'} and evidence['assertion']=='flash-known-text' and evidence['sent_hex']=='52' and evidence['baud']==UART_BAUD and evidence['format']==UART_FORMAT and isinstance(evidence['received_hex'],str) and re.fullmatch(r'(?:[0-9a-f]{2}){0,11}',evidence['received_hex']) is not None,'invalid flash UART evidence')
    return evidence['received_hex']==expected_read_frame(recipe).hex()


@guarded()
def uart_flash_snapshot(recipe, serial, port, deadline):
    from serial.tools.list_ports import comports
    require(len([p for p in comports() if p.device==port and p.serial_number==serial and p.vid==0x0403 and p.pid==0x6010])==1,'UART does not match authorized FTDI serial')
    deadline=min(deadline,time.monotonic()+broker_remaining())
    require(deadline-time.monotonic()>1,'insufficient UART snapshot budget')
    # Allow the startup sequence and first five byte reads to finish.
    time.sleep(.25)
    with _qualification_uart(port,timeout=.15,write_timeout=.15) as connection:
        connection.reset_input_buffer()
        require(connection.write(b'R')==1,'incomplete UART request')
        received=connection.read(11)
    evidence={'assertion':'flash-known-text','sent_hex':'52','received_hex':received.hex(),'baud':UART_BAUD,'format':UART_FORMAT}
    return validate_flash_snapshot(recipe,evidence),evidence


def validate_test_assertion(recipe, test, evidence):
    if test.assertion == 'flash-known-text' and recipe.id in FLASH_READ_TARGETS:
        return validate_flash_snapshot(recipe,evidence)
    if test.assertion == 'uart-echo' and recipe.id in ECHO_TARGETS:
        return validate_uart_assertion(evidence)
    if test.assertion == 'uart-font-stimulus' and recipe.id in FONT_TARGETS:
        return validate_font_stimulus(recipe,evidence)
    raise QualificationError('unsupported physical assertion')


def run_test_assertion(recipe, test, serial, port, deadline):
    if test.assertion == 'flash-known-text' and recipe.id in FLASH_READ_TARGETS:
        return uart_flash_snapshot(recipe,serial,port,deadline)
    if test.assertion == 'uart-echo' and recipe.id in ECHO_TARGETS:
        return uart_echo(serial,port,deadline)
    if test.assertion == 'uart-font-stimulus' and recipe.id in FONT_TARGETS:
        return uart_font_stimulus(recipe,serial,port,deadline)
    raise QualificationError('unsupported physical assertion')
