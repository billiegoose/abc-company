"""Pure evidence validators; never communicate with a board or write flash."""
from hashlib import sha256
from qualification_checks import QualificationError
from programming.mini_filesystem import HEADER_MAGIC, INDEX_HEADER_BYTES, ENTRY_BYTES, decode_entry

FLASH_SIZE = 0x400000
INDEX_START = 0x240000
INDEX_END = 0x250000
SCRATCH_START = 0x3f0000
SCRATCH_SIZE = 0x10000
TEXT_START = 0x3e0000


def require(condition, message):
    if not condition:
        raise QualificationError(message)


def audit_scratch(first, second):
    """Require two identical full dumps and no committed or ambiguous extent."""
    require(len(first) == FLASH_SIZE and first == second, 'full independent flash dumps differ or are incomplete')
    journal = first[INDEX_START:INDEX_END]
    blank = b'\xff' * len(journal)
    entries = []
    if journal != blank:
        require(journal[:len(HEADER_MAGIC)] == HEADER_MAGIC and journal[len(HEADER_MAGIC):INDEX_HEADER_BYTES] == b'\xff'*(INDEX_HEADER_BYTES-len(HEADER_MAGIC)), 'unrecognized filesystem index header')
        for offset in range(INDEX_HEADER_BYTES,len(journal),ENTRY_BYTES):
            raw = journal[offset:offset+ENTRY_BYTES]
            if raw == b'\xff'*ENTRY_BYTES:
                continue
            slot = (offset-INDEX_HEADER_BYTES)//ENTRY_BYTES
            try:
                entry = decode_entry(raw,slot)
            except (ValueError,RuntimeError) as exc:
                raise QualificationError(f'invalid filesystem slot {slot}') from exc
            require(entry is not None, f'ambiguous uncommitted filesystem slot {slot}')
            start, end = entry.address, entry.address+entry.length
            require(0x220000 <= start < end <= INDEX_START or INDEX_END <= start < end <= FLASH_SIZE, f'invalid filesystem extent in slot {slot}')
            require(end <= SCRATCH_START, f'filesystem extent in slot {slot} overlaps scratch sector')
            entries.append({'slot':slot,'start':start,'length':entry.length})
    return {'full_sha256':sha256(first).hexdigest(), 'scratch_sha256':sha256(first[SCRATCH_START:]).hexdigest(), 'index_sha256':sha256(journal).hexdigest(), 'extents':entries}


def verify_write_cycle(before, written, restored, record):
    require(len(before)==FLASH_SIZE and len(written)==FLASH_SIZE and len(restored)==FLASH_SIZE, 'complete flash dumps required')
    require(len(record)==4 and record[0]==0xa5 and record[3]==(record[0]^record[1]^record[2]^0x5a) and all((n>>4)<=9 and (n&15)<=9 for n in record[1:3]), 'invalid BCD record')
    expected = before[:SCRATCH_START]+record+b'\xff'*(SCRATCH_SIZE-4)
    require(written==expected, 'write changed unexpected array bytes or record differs')
    require(restored==before, 'full flash restoration failed')
    return {'written_sha256':sha256(written).hexdigest(),'restored_sha256':sha256(restored).hexdigest()}


def expected_read_frame(recipe):
    flags = {'fpgatool/flash-spi-read':1,'fpgatool/flash-dspi-read':5,'fpgatool/flash-qspi-read':25}[recipe.id]
    require(len(recipe.qualification.fixtures)==1,'expected one known text fixture')
    data = recipe.qualification.fixtures[0].read_bytes()
    require(len(data)>=5 and b'\xff' not in data[:5],'invalid known text fixture')
    return b'F'+bytes([flags])+b'\x00\x00'+data[:5]+b'\n'


if __name__=='__main__':
    import argparse
    import json
    from pathlib import Path
    parser=argparse.ArgumentParser(description='Offline safety preflight of two independently acquired complete flash backups; never accesses hardware.')
    parser.add_argument('backup',type=Path)
    parser.add_argument('repeat',type=Path)
    args=parser.parse_args()
    if args.backup.resolve()==args.repeat.resolve():
        parser.error('two distinct backup files required')
    print(json.dumps(audit_scratch(args.backup.read_bytes(),args.repeat.read_bytes()),indent=2))


# The machine contract intentionally records aggregate firmware behavior, not
# purported observations of individual FPGA-internal SPI bus transactions.
MACHINE_SCHEMA = 'flash-write-machine-v1'
FIXED_STIMULUS = b'Q14SAVE!'
FIXED_RECORD = bytes.fromhex('a52468b3')


def machine_frame(record, flags):
    return b'F'+bytes([flags,record[2],record[1]])+record+b'\x00\n'


def verify_persistence(before, repeat, written, reloaded, restored, record,
                       saved_uart, boot_uart, registers_before, registers_after, *, quad=False):
    """Check actual flash bytes, persistence, diagnostics and restoration."""
    audit_scratch(before, repeat)
    require(reloaded == written, 'post-reload flash image differs')
    result = verify_write_cycle(before, written, restored, record)
    flags = 0x19 if quad else 1
    require(saved_uart == machine_frame(record, flags | 0x20 if quad else flags), 'save diagnostic differs')
    require(boot_uart == machine_frame(record, flags), 'reload diagnostic differs')
    require(len(registers_before) == len(registers_after) == 2, 'missing flash register readback')
    expected = bytes((registers_before[0], registers_before[1] | (2 if quad else 0)))
    require(not registers_before[0] & 3 and registers_after == expected, 'unexpected flash register effects')
    return result
