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


def transcript(argv, directory, name, deadline):
    log = directory/(name+'.log')
    remaining = deadline-time.monotonic()
    if remaining <= 0:
        raise QualificationError('physical authorization deadline expired')
    with log.open('x') as stream:
        subprocess.run(argv, stdout=stream, stderr=subprocess.STDOUT, check=True, timeout=remaining)
    text = re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', log.read_text(errors='replace'))
    if re.search(r'(?i)\b(error|failed|failure)\b', text):
        raise QualificationError(f'programmer reported failure; see {log}')
    return text, file_identity(log, directory)


def load(tool, recipe, bitstream, directory, serial, deadline):
    board = tool.board_config(recipe.board)
    command = tool.openfpgaloader_command(board, bitstream, persistent=False)
    prefix = command[:3]
    if serial:
        prefix += ['--ftdi-serial', serial]
    detected, detect_log = transcript(prefix+['--detect'], directory, 'detect', deadline)
    # Match a single device report, not arbitrary mentions of a supported part.
    ids = re.findall(r'(?im)^\s*(?:index\s+\d+\s*:\s*)?idcode\s*[:=]?\s*(?:0x)?([0-9a-f]+)\b', detected)
    if len(ids) != 1 or int(ids[0], 16) != 0x0362D093:
        raise QualificationError('JTAG did not identify exactly one expected XC7A35T device')
    loaded, load_log = transcript(prefix+command[3:], directory, 'volatile-load', deadline)
    if not re.search(r'(?im)\bisc_done\s+1\b[^\n]*\bdone\s+1\b', loaded):
        raise QualificationError('volatile configuration lacks FPGA DONE evidence')
    return {'idcode': '0x0362d093', 'part': board['fpga']['part'], 'mode': 'volatile-sram',
            'detect_log': detect_log, 'load_log': load_log}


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
