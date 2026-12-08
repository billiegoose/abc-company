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


def validate_external_write(recipe, report, operations, payloads, paths, root, verify_file, seen):
    """Replay raw evidence and every authorized array change; no hardware access."""
    import json
    from qualification_physical import validate_configuration
    extra=[]
    def retain(row):
        path=verify_file(root,row)
        require(path not in seen,'flash evidence roles require distinct retained files')
        seen.add(path); extra.append(row)
        return path
    initial=json.loads(paths['initial-readback'].read_text())
    final=json.loads(paths['final-readback'].read_text())
    require(set(initial)=={'backup','repeat','audit','registers'} and set(final)=={'written','reloaded','restored','reload_log','reload_uart','write_uart','registers'},'missing complete flash readback evidence')
    before=retain(initial['backup']).read_bytes()
    repeat=retain(initial['repeat']).read_bytes()
    require(initial['audit']==audit_scratch(before,repeat),'scratch preflight audit differs')
    written=retain(final['written']).read_bytes()
    reloaded=retain(final['reloaded']).read_bytes()
    restored=retain(final['restored']).read_bytes()
    validate_configuration(retain(final['reload_log']).read_text(errors='replace'))
    saved=retain(final['write_uart']).read_bytes()
    boot=retain(final['reload_uart']).read_bytes()
    reg_before=retain(initial['registers']).read_bytes()
    reg_after=retain(final['registers']).read_bytes()
    require(len(reg_before)==2 and len(reg_after)==2,'missing status/configuration register bytes')
    expected_cr=reg_before[1]|2 if recipe.id.endswith('qspi-write') else reg_before[1]
    require(reg_after[1]==expected_cr and (reg_before[0]&0xfc)==(reg_after[0]&0xfc) and not (reg_after[0]&3),'unexpected flash register effects')
    if report['verdict']!='passed':
        return extra
    require(len(written)==FLASH_SIZE and reloaded==written,'post-reload flash image differs')
    record=written[SCRATCH_START:SCRATCH_START+4]
    verify_write_cycle(before,written,restored,record)
    # The first erase and four individual programming operations must match the
    # actual demo; the second erase and restoration writes must reconstruct all
    # original bytes. No arbitrary partial sequence can count as persistence.
    require(len(operations)>=6,'incomplete save and restoration operation sequence')
    def erase(op): return (op['kind'],op['start'],op['length'])==('flash-erase',SCRATCH_START,SCRATCH_SIZE)
    require(erase(operations[0]) and erase(operations[5]),'expected save and restoration erases')
    for i in range(4):
        op=operations[i+1]
        require((op['kind'],op['start'],op['length'])==('flash-write',SCRATCH_START+i,1) and payloads[i+1].read_bytes()==record[i:i+1],'demo program byte differs')
    reconstructed=bytearray(b'\xff'*SCRATCH_SIZE)
    for op,payload in zip(operations[6:],payloads[6:]):
        offset=op['start']-SCRATCH_START
        require(op['kind']=='flash-write' and 0<=offset<offset+op['length']<=SCRATCH_SIZE,'unexpected restoration operation')
        for i,b in enumerate(payload.read_bytes(),offset):
            require(reconstructed[i]&b==b,'restoration requires another erase')
            reconstructed[i]=b
    require(bytes(reconstructed)==before[SCRATCH_START:],'authorized restoration payloads do not reconstruct backup')
    flags=0x19 if recipe.id.endswith('qspi-write') else 1
    save_flags=flags|0x20 if recipe.id.endswith('qspi-write') else flags
    # Diagnostic reports the validated stored value, not the editable display.
    require(saved==b'F'+bytes([save_flags])+bytes([record[2],record[1]])+record+b'\x00\n','save diagnostic differs from record or transport flags')
    require(boot==b'F'+bytes([flags])+bytes([record[2],record[1]])+record+b'\x00\n','cold volatile reload did not recover exact stored record')
    return extra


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
