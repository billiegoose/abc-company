"""Bounded APPLEPIE Board camera evidence for the Basys 3 Blink diagnostic."""
from datetime import datetime, timezone
import hashlib
import io
import os
from pathlib import Path
import re
import stat
import time

import applepie
from build_manifest import file_identity
from qualification_checks import require


ASSERTION = 'blink-led-alternation'
TARGET = 'fpgatool/blink'
FRAME_DELAYS = (0, .13, .31, .49, .22, .37, .17, .43)
MIN_FRAMES = 6
MAX_JPEG = 16 * 1024 * 1024
BOARD_FILENAME = re.compile(r'board-[0-9a-fA-F-]{36}\.jpg')


def validate_scope(scope):
    require(isinstance(scope, dict) and set(scope) ==
            {'role', 'size', 'ld0_region', 'reference_region'} and scope['role'] == 'board',
            'Board camera requires an explicit role, image size and two calibrated regions')
    size = scope['size']
    require(isinstance(size, list) and len(size) == 2 and
            all(type(value) is int and 8 <= value <= 8192 for value in size),
            'invalid Board camera image size')
    width, height = size
    regions = [scope[name] for name in ('ld0_region', 'reference_region')]
    for rect in regions:
        require(isinstance(rect, list) and len(rect) == 4 and all(type(n) is int for n in rect),
                'invalid Board camera region')
        x0, y0, x1, y1 = rect
        require(0 <= x0 <= x1 - 8 and x1 <= width and 0 <= y0 <= y1 - 8 and y1 <= height,
                'Board camera regions must be at least 8×8 and inside the image')
    a, b = regions
    require(a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1],
            'Board camera regions must not overlap')


def wall_time():
    return datetime.now(timezone.utc)


def instant(value):
    require(isinstance(value, str), 'missing Board camera timestamp')
    result = datetime.fromisoformat(value)
    require(result.utcoffset() is not None, 'Board camera timestamp must include timezone')
    return result


def luminance(jpeg, scope):
    from PIL import Image, ImageStat

    with Image.open(io.BytesIO(jpeg)) as image:
        require(image.format == 'JPEG' and list(image.size) == scope['size'],
                'Board camera JPEG differs from the authorized image geometry')
        gray = image.convert('L')
        return tuple(ImageStat.Stat(gray.crop(scope[name])).mean[0]
                     for name in ('ld0_region', 'reference_region'))


def alternates(measurements):
    # Normalize to a steady lit board indicator to reject exposure shifts.
    reference = [ref for _, ref in measurements]
    if min(reference) < 150 or max(reference) - min(reference) > 20:
        return False
    states = []
    for led, ref in measurements:
        if led >= .82 * ref:
            states.append(True)
        elif led <= .65 * ref:
            states.append(False)
    return sum(a != b for a, b in zip(states, states[1:])) >= 3


def read_capture(reply, scope):
    require(reply.get('camera') == 'board' and
            [reply.get('width'), reply.get('height')] == scope['size'],
            'APPLEPIE returned a different camera or image size')
    filename = reply.get('filename')
    require(isinstance(filename, str), 'missing APPLEPIE frame filename')
    path = Path(filename)
    root = applepie.app_directory()/'captures'
    require(path.is_absolute() and path.parent == root and BOARD_FILENAME.fullmatch(path.name),
            'APPLEPIE frame is outside the Board capture directory')
    applepie.private(root, 0o700, stat.S_ISDIR)
    size = reply.get('byte_count')
    require(type(size) is int and 0 < size <= MAX_JPEG, 'invalid APPLEPIE frame size')
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as image:
        info = os.fstat(image.fileno())
        require(stat.S_ISREG(info.st_mode) and info.st_uid == os.getuid() and
                stat.S_IMODE(info.st_mode) == 0o600 and info.st_size == size,
                'unsafe APPLEPIE frame')
        jpeg = image.read(size + 1)
    require(len(jpeg) == size and hashlib.sha256(jpeg).hexdigest() == reply.get('sha256'),
            'APPLEPIE frame identity mismatch')
    return jpeg


def binding(row):
    return {key: row[key] for key in ('qualification_sha256', 'bitstream_sha256', 'loaded_at')} | {
        'load_log_sha256': row['device']['load_log']['sha256'],
    }


def capture(directory, scope, row, deadline):
    frames, measurements = [], []
    for number, delay in enumerate(FRAME_DELAYS, 1):
        if deadline - time.monotonic() < 23 + delay:
            break
        time.sleep(delay)
        started = wall_time()
        reply = applepie.capture_board(deadline)
        finished = wall_time()
        jpeg = read_capture(reply, scope)
        path = directory/f'ld0-{number:02d}.jpg'
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), 'wb') as stream:
            stream.write(jpeg)
        frames.append(dict(file=file_identity(path, directory), receipt=Path(reply['filename']).name,
                           captured_at=reply.get('captured_at'), requested_at=started.isoformat(),
                           received_at=finished.isoformat()))
        measurements.append(luminance(jpeg, scope))
        if len(frames) >= MIN_FRAMES and alternates(measurements):
            break
    require(len(frames) >= MIN_FRAMES, 'authorized window ended before enough Board frames arrived')
    return dict(assertion=ASSERTION, binding=binding(row), frames=frames)


def validate_evidence(evidence, scope, row, directory, finished, verify_file):
    validate_scope(scope)
    require(isinstance(evidence, dict) and set(evidence) == {'assertion','binding','frames'} and
            evidence['assertion'] == ASSERTION and evidence['binding'] == binding(row),
            'Board camera evidence does not bind the programmed artifact')
    frames = evidence['frames']
    require(isinstance(frames, list) and MIN_FRAMES <= len(frames) <= len(FRAME_DELAYS),
            'wrong number of Board camera frames')
    previous = instant(row['loaded_at'])
    receipts, digests, measurements = set(), set(), []
    for number, frame in enumerate(frames, 1):
        require(isinstance(frame, dict) and set(frame) ==
                {'file','receipt','captured_at','requested_at','received_at'} and
                isinstance(frame['receipt'], str) and BOARD_FILENAME.fullmatch(frame['receipt']) and
                frame['receipt'] not in receipts, 'invalid or duplicate Board frame receipt')
        started, captured, ended = map(instant, (frame['requested_at'], frame['captured_at'], frame['received_at']))
        require(previous <= started <= ended <= finished and
                started.replace(microsecond=0) <= captured <= ended,
                'Board camera frame falls outside its post-load request window')
        previous = ended
        identity = frame['file']
        path = verify_file(directory, identity)
        require(path == directory/f'ld0-{number:02d}.jpg' and identity['bytes'] <= MAX_JPEG and
                identity['sha256'] not in digests, 'invalid or duplicate retained Board frame')
        receipts.add(frame['receipt'])
        digests.add(identity['sha256'])
        measurements.append(luminance(path.read_bytes(), scope))
    return alternates(measurements)
