"""Read-only MacBook CLI for the principal-bound ANANA-I ABI v2."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import zlib

from anana_transport import (connection, require, ProtocolError, CHUNK, READ, OPEN_HASH,
                             LIST, HISTORY, INSPECT_SELF, INSPECT_ALL)
from anana_i.inspection_host import decode_inspection
from applepie import LeaseError

MAX_SIZE = 0x1b0000  # Largest immutable content extent of RO-MFS1-1.


def inspect(link, all_records=False):
    raw, epoch = link.request(INSPECT_ALL if all_records else INSPECT_SELF)
    result = decode_inspection(raw, domain=link.domain, epoch=epoch)
    if not all_records:
        subjects = {tuple(row['subject']) for key in ('grants', 'admins') for row in result[key]}
        subjects.update(tuple(row[0]) for row in result['sessions'])
        subjects.update(tuple(row) for row in result['suspended'])
        require(len(subjects) <= 1, 'INSPECT_SELF returned multiple principals')
    return result


def scopes(link, digest=None):
    """Discover candidate exact Names from SELF, not catalog/index enumeration."""
    rights = {}
    for grant in inspect(link)['grants']:
        service, name, obj = grant['selector']
        if service == 2 and obj == (digest.hex() if digest is not None else None):
            rights[name] = rights.get(name, 0) | grant['rights']
    required = 3 if digest is not None else 20
    return sorted(name.encode('utf-8') for name, mask in rights.items()
                  if mask & required == required and (digest is not None or name))


def record(raw, name):
    # Decode ONLY the original 64-byte record disclosed by an authorized ABI
    # LIST/HISTORY result. No access to flash/index addresses occurs here.
    n = raw[55]
    address = int.from_bytes(raw[17:20], 'little')
    size = int.from_bytes(raw[20:23], 'little')
    require(n == len(name) and raw[23:23+n] == name and raw[23+n:55] == b'\xff'*(32-n) and
            raw[0] != 255 and raw[56:58] == b'\xff\xff' and raw[63] == 0 and raw[62] in (255, 253, 254) and
            int.from_bytes(raw[58:62], 'little') == zlib.crc32(raw[:58]) and
            any(lo <= address < hi and address + size <= hi for lo, hi in ((0x220000, 0x240000), (0x250000, 0x400000))),
            'invalid disclosed MFS1 record')
    return dict(name=name.decode('utf-8'), hash=raw[1:17].hex(), size=size, address=address,
                type=raw[0], status={255:'active', 253:'superseded', 254:'deleted'}[raw[62]])


def rows(link, name, history=False):
    result = []
    while True:
        count = min(100, 1020-len(result)) if history else 1
        raw, _ = link.request(HISTORY if history else LIST, name=name, offset=len(result), length=count)
        require(len(raw) % 64 == 0 and len(raw) <= count*64, 'invalid metadata response length')
        result.extend(record(raw[i:i+64], name) for i in range(0, len(raw), 64))
        if not history:
            require(not result or (name and result[0]['status'] == 'active'), 'invalid current record')
            return result
        if len(raw) < count*64 or len(result) == 1020:
            return result


def content(link, digest, name):
    if name is None:
        names = scopes(link, digest)
        require(len(names) == 1, 'hash needs an unambiguous originating --name with RESOLVE and READ grants')
        name = names[0]
    raw, _ = link.request(OPEN_HASH, name=name, digest=digest)
    require(len(raw) == 20 and raw[:16] == digest, 'incorrect OPEN_HASH reference')
    size = int.from_bytes(raw[16:], 'little')
    require(size <= MAX_SIZE, 'content size exceeds MFS1 extent bound')
    data = bytearray()
    check = hashlib.blake2s(digest_size=16)
    # Even an empty object requires an independent READ authorization.
    for offset in range(0, max(1, size), CHUNK):
        count = min(CHUNK, size-offset)
        chunk, _ = link.request(READ, name=name, digest=digest, offset=offset, length=count)
        require(len(chunk) == count, 'incorrect READ response length')
        check.update(chunk)
        data.extend(chunk)
    require(check.digest() == digest, 'BLAKE2s-128 digest mismatch')
    return data


def publish(data, path):
    if path is None:
        require(sys.stdout.buffer.write(data) == len(data), 'short stdout write')
        sys.stdout.buffer.flush()
        return
    temp = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.anana-', delete=False) as stream:
            temp = Path(stream.name)
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, path)
    finally:
        if temp is not None:
            temp.unlink(missing_ok=True)


def run_cli(args):
    try:
        binary = args.anana_action == 'files' and args.files_action == 'read'
        with connection(args.ftdi_serial, args.timeout) as (link, status):
            if args.anana_action == 'status':
                result = status
            else:
                link.prepare(status)
                if args.anana_action == 'capabilities':
                    result = inspect(link, args.all)
                elif binary:
                    result = content(link, args.hash, args.name)
                elif args.files_action == 'history':
                    result = rows(link, args.name, history=True)
                else:
                    names = [args.name] if args.name is not None else scopes(link)
                    result = [row for name in names for row in rows(link, name)]
        # Nothing is published before full validation AND clean lease/USB exit.
        if binary:
            publish(result, args.output)
        else:
            print(json.dumps(result, sort_keys=True, ensure_ascii=True, separators=(',', ':')), flush=True)
        if args.anana_action == 'status':
            link.healthy(status)
        return 0
    except (ProtocolError, LeaseError, ValueError, OSError) as exc:
        print(f'fpga anana: {exc}', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
