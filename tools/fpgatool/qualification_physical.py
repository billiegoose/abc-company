"""Bounded host-only physical qualification; no flash programming adapters."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import subprocess
import time
from uuid import uuid4

from build_manifest import file_identity, timestamp
from qualification_checks import QualificationError

# A recipe cannot authorize arbitrary firmware that might autonomously write
# flash. New targets require review of the actual boot behavior and stimuli.
QUAD_ENABLE_SCOPE = {'kind': 'conditional-flash-register-write', 'register': 'configuration',
                     'mask': '0x02', 'effect': 'set quad enable if clear; preserve other configuration/status bits',
                     'final_state': 'quad enable may remain set; no asset or configuration-image writes or erases'}

VOLATILE_TARGETS = {
    'fpgatool/blink': 'tools/fpgatool/examples/blink.py',
    'fpgatool/uart-echo': 'tools/fpgatool/examples/uart_echo.py',
    'fpgatool/vga-1080p-bars': 'tools/fpgatool/examples/vga_1920_1080_test_bars.py',
    'raster-engine/runtime': None,
}


REVIEW_EFFECTS = {
    'fpgatool/blink': 'volatile-only; no flash writes or erases',
    'fpgatool/uart-echo': 'volatile-only; bounded UART echo; no flash writes or erases',
    'fpgatool/vga-1080p-bars': 'volatile-only; no flash writes or erases',
    'raster-engine/runtime': 'volatile-only except separately authorized conditional quad-enable register write; no asset writes or erases',
}


def validate_firmware_review(recipe, data, qualification_sha256, review):
    """Require explicit approval of actual firmware, not just a source path."""
    from datetime import datetime, timezone
    expected = {'target': recipe.id, 'qualification_sha256': qualification_sha256,
                'build_manifest_sha256': data['build']['manifest']['sha256'],
                'build_input_sha256': data['build']['source']['input_sha256'],
                'recipe_sha256': data['recipe_sha256'],
                'bitstream_sha256': data['build']['artifact']['sha256'],
                'permitted_effects': REVIEW_EFFECTS.get(recipe.id)}
    if (not expected['permitted_effects'] or not isinstance(review,dict) or set(review) != set(expected)|{'reviewer','reviewed_at','observation'} or
            any(review[k] != v for k,v in expected.items()) or
            any(not isinstance(review[k],str) or not review[k].strip() for k in ('reviewer','observation'))):
        raise QualificationError('missing or stale explicit firmware safety review for exact source and artifact identity')
    try:
        when = datetime.fromisoformat(review['reviewed_at'].replace('Z','+00:00'))
        if when.utcoffset() is None or when > datetime.now(timezone.utc):
            raise ValueError('timezone required')
    except (TypeError,ValueError,AttributeError):
        raise QualificationError('invalid firmware safety review timestamp') from None
    return review


@contextmanager
def board_lease(workspace, scope, *, root=None):
    root = root if root is not None else Path.home()/'.yardmaster/resources/abc-company'
    root.mkdir(parents=True, exist_ok=True)
    lock = root/'basys3.lock'
    try:
        lock.mkdir()
    except FileExistsError:
        raise QualificationError(f'Basys 3 is reserved: {lock}') from None
    owner = lock/'owner.txt'
    identity = str(uuid4())
    try:
        owner.write_text(json.dumps({'lease': identity, 'pid': os.getpid(), 'workspace': str(workspace), 'task': 'physical target qualification',
                                     'acquired_at': timestamp(), 'scope': scope,
                                     'release': 'after all physical commands and observations finish'}, indent=2)+'\n')
        yield
    finally:
        # Never remove a replacement owner's lease. A killed process leaves a
        # directory requiring operator reconciliation, by shared policy.
        if owner.is_file() and json.loads(owner.read_text()).get('lease') == identity:
            owner.unlink()
            lock.rmdir()


def validate_plan(tool, recipe, tests, serial, uart_port, *, flash_register_authorization=None, authorize_flash_register=False):
    if recipe.board != 'basys3' or recipe.id not in VOLATILE_TARGETS:
        raise QualificationError('no reviewed volatile-load adapter for this target')
    entry = VOLATILE_TARGETS[recipe.id]
    if recipe.id == 'raster-engine/runtime' and (recipe.backend != 'raster-openxc7' or recipe.preparation is None or recipe.preparation.script != tool.ROOT.parent.parent/'projects/raster-engine/scripts/prepare_raster_engine.py'):
        raise QualificationError('raster preparation differs from reviewed target')
    if entry is not None and (recipe.backend != 'fpgatool-openxc7' or recipe.entry != tool.ROOT.parent.parent/entry):
        raise QualificationError('physical entry differs from reviewed target')
    if not tests or any(test.destructive or test.operations for test in tests):
        raise QualificationError('flash operations require a separate actual write plan; this runner cannot execute them')
    if recipe.id == 'raster-engine/runtime':
        if not authorize_flash_register or flash_register_authorization != QUAD_ENABLE_SCOPE:
            raise QualificationError('raster startup can set flash quad-enable; separate exact register authorization required')
    elif flash_register_authorization is not None:
        raise QualificationError('unexpected flash register authorization for this target')
    # Do not silently authorize an unknown automated assertion or arbitrary UART.
    for test in tests:
        if test.kind == 'automated':
            if (recipe.id, test.assertion) != ('fpgatool/uart-echo', 'uart-echo'):
                raise QualificationError(f'unsupported physical assertion: {test.assertion}')
            if not serial or not uart_port:
                raise QualificationError('UART echo requires explicit FTDI serial and UART port')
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


def transcript(argv, directory, name, deadline):
    log = directory/(name+'.log')
    remaining = deadline-time.monotonic()
    if remaining <= 0:
        raise QualificationError('physical authorization deadline expired')
    with log.open('x') as stream:
        subprocess.run(argv, stdout=stream, stderr=subprocess.STDOUT, check=True, timeout=remaining)
    return programmer_text(log.read_text(errors='replace')), file_identity(log, directory)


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


def device_identity(device):
    fields = ('idcode','part','mode','ftdi_serial')
    if not isinstance(device,dict) or not all(k in device for k in fields):
        raise QualificationError('missing verified device identity')
    return {k:device[k] for k in fields}


def verify_loaded_device(tool, recipe, directory, device, snapshot, serial, artifact, verify_file):
    from implementation import acceptance
    expected = {'idcode':'0x0362d093','part':tool.board_config(recipe.board)['fpga']['part'],
                'mode':'volatile-sram','ftdi_serial':serial}
    if (not isinstance(serial,str) or not re.fullmatch(r'[A-Za-z0-9_-]+',serial) or device_identity(device) != expected):
        raise QualificationError('missing verified device identity')
    if not isinstance(snapshot,dict) or not {'path','sha256','bytes'} <= snapshot.keys():
        raise QualificationError('missing retained programmed bitstream snapshot')
    bit = verify_file(directory,snapshot)
    if snapshot['sha256'] != artifact['sha256'] or bit.suffix != '.bit' or bit.parent != directory:
        raise QualificationError('programmed bitstream snapshot differs from authorized artifact')
    if 'bytes' in artifact and snapshot['bytes'] != artifact['bytes']:
        raise QualificationError('programmed bitstream snapshot size differs')
    acceptance.check_device(bit,expected['part'])
    for key,name,validator in (('detect_log','detect.log',validate_detection),('load_log','volatile-load.log',validate_configuration)):
        if not isinstance(device.get(key),dict):
            raise QualificationError('missing physical programmer transcript')
        log = verify_file(directory,device[key])
        if log != directory/name:
            raise QualificationError('wrong physical programmer transcript identity')
        validator(log.read_text(errors='replace'))
    return expected


def uart_echo(serial, port, deadline):
    # Associate the selected UART with the same FTDI serial as JTAG. No guessing
    # based on /dev glob order; do not open a different serial device.
    from serial import Serial
    from serial.tools.list_ports import comports
    matches = [p for p in comports() if p.device == port and p.serial_number == serial
               and p.vid == 0x0403 and p.pid == 0x6010]
    if len(matches) != 1:
        raise QualificationError('UART device does not match authorized FTDI adapter')
    payload = b'ANANA!'
    remaining = deadline-time.monotonic()
    if remaining < 2:
        raise QualificationError('insufficient authorized time for UART assertion')
    with Serial(port, 115200, timeout=min(1, remaining/2), write_timeout=min(1, remaining/2)) as connection:
        connection.reset_input_buffer()
        if connection.write(payload) != len(payload):
            raise QualificationError('incomplete UART stimulus')
        received = connection.read(len(payload)+1)
    evidence = {'assertion': 'uart-echo', 'sent_hex': payload.hex(), 'received_hex': received.hex(),
                'baud': 115200, 'format': '8-N-1'}
    if time.monotonic() > deadline:
        raise QualificationError('UART assertion exceeded authorization deadline')
    return received == payload, evidence
