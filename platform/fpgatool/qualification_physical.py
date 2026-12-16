"""Bounded host-only physical qualification; no flash programming adapters."""
from contextlib import contextmanager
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

QUAD_ENABLE_TARGETS = {'raster-engine/runtime'}
ECHO_TARGETS = frozenset({'fpgatool/uart-echo', 'fpgatool/kitchen-sink-composed'})


VOLATILE_TARGETS = {
    'examples/vga-480p-bars': 'platform/fpgatool/examples/vga_test_bars.py',
    'examples/vga-600p-bars': 'platform/fpgatool/examples/vga_800_600_test_bars.py',
    'examples/vga-720p-bars': 'platform/fpgatool/examples/vga_1280_720_test_bars.py',
    'fpgatool/led-chaser': None,
    'fpgatool/mouse-demo': 'platform/fpgatool/examples/mouse_demo.py',
    'fpgatool/kitchen-sink-composed': None,
    'examples/blink': 'platform/fpgatool/examples/blink.py',
    'examples/blink-vivado': 'platform/fpgatool/examples/blink.py',
    'fpgatool/uart-echo': 'platform/fpgatool/examples/uart_echo.py',
    'examples/vga-1080p-bars': 'platform/fpgatool/examples/vga_1920_1080_test_bars.py',
    'raster-engine/runtime': None,
}


FLASH_READ_TARGETS = frozenset('examples/flash-'+mode+'-read' for mode in ('spi','dspi','qspi'))
QUAD_ENABLE_TARGETS.add('examples/flash-qspi-read')
VOLATILE_TARGETS.update({target:'platform/fpgatool/examples/'+target.split('/')[-1].replace('-','_')+'.py' for target in FLASH_READ_TARGETS})


PARITY_TARGETS = {f'tests/regression-suite/pypeline-parity-{mode}{suffix}':
                  f'platform/fpgatool/examples/pypeline_parity_{mode}.py'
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
    if recipe.id == 'raster-engine/runtime' and (recipe.backend != 'fpgatool-openxc7' or recipe.preparation is None or recipe.preparation.script != tool.ROOT.parent.parent/'projects/raster-engine/fpga/staging.py'):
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
            flash = recipe.id in FLASH_READ_TARGETS and test.assertion == 'flash-known-text'
            if not (echo or flash):
                raise QualificationError(f'unsupported physical assertion: {test.assertion}')
            if not serial or not uart_port:
                raise QualificationError('UART test requires explicit FTDI serial and UART port')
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
    from programming.activity import activity, artifact
    with activity('configuration_sram', **artifact(bitstream)) as complete:
        loaded, load_log = transcript(prefix+command[3:], directory, 'volatile-load', deadline)
        validate_configuration(loaded)
        complete('fpga_done')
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
    raise QualificationError('unsupported physical assertion')


def run_test_assertion(recipe, test, serial, port, deadline):
    if test.assertion == 'flash-known-text' and recipe.id in FLASH_READ_TARGETS:
        return uart_flash_snapshot(recipe,serial,port,deadline)
    if test.assertion == 'uart-echo' and recipe.id in ECHO_TARGETS:
        return uart_echo(serial,port,deadline)
    raise QualificationError('unsupported physical assertion')
