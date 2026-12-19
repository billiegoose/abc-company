"""Independent host codec for ANJ1 fixed-size LSB-first USER2 scans.

A scan is an exchange, not an RPC: poll with all-zero scans until the reply
with the exact cookie arrives. A lost reply can be retried with a new cookie;
transaction sequence numbers must never be recycled in the same domain.
"""
import struct
from dataclasses import dataclass

HEADER = struct.Struct('<4sBBHQQHHI')
SIZE = HEADER.size + 128
MAGIC = b'ANJ1'
STATUS, SUBMIT, CANCEL, TERMINAL, PAGE, RELEASE, DISCONNECT = range(1, 8)
OK, BUSY, STALE, MALFORMED, DENIED, NOT_READY, INTERNAL, NO_RESULT = range(8)
POLL = bytes(SIZE)


def command(kind, cookie, sequence=0, domain=0, offset=0, request=b''):
    if kind not in range(1, 8) or not 0 < cookie < 2**32:
        raise ValueError('invalid command or cookie')
    if kind == STATUS:
        if sequence or domain or offset or request:
            raise ValueError('STATUS has no arguments')
    elif not sequence or not domain:
        raise ValueError('nonzero sequence and domain required')
    if kind == SUBMIT:
        if len(request) != 128 or offset:
            raise ValueError('SUBMIT requires a complete ABI request')
    elif request or (offset and kind != PAGE):
        raise ValueError('unexpected arguments')
    return HEADER.pack(MAGIC, kind, 0, 0, sequence, domain, offset, 0, cookie) + request.ljust(128, b'\0')


@dataclass(frozen=True)
class Reply:
    kind: int
    status: int
    sequence: int
    domain: int
    offset: int
    cookie: int
    data: bytes


def decode(raw):
    if len(raw) != SIZE:
        raise ValueError('wrong scan length')
    if raw == POLL:
        return None
    magic, kind, status, reserved, sequence, domain, offset, count, cookie = HEADER.unpack_from(raw)
    if (magic != MAGIC or kind not in range(1, 8) or status not in range(8) or reserved or
            not cookie or count > 128 or any(raw[32+count:]) or (status and count) or
            (kind != PAGE and offset)):
        raise ValueError('invalid reply framing')
    if not status and ((kind == STATUS and count != 12) or (kind == TERMINAL and count != 32) or
                       (kind not in (STATUS, TERMINAL, PAGE) and count) or (kind == PAGE and not count)):
        raise ValueError('unexpected reply size')
    data = bytes(raw[32:32+count])
    if not status and kind == STATUS and (data[8] > 3 or data[9] & ~3):
        raise ValueError('invalid boot/link status')
    return Reply(kind, status, sequence, domain, offset, cookie, data)
