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


# The machine contract intentionally records aggregate firmware behavior, not
# purported observations of individual FPGA-internal SPI bus transactions.
MACHINE_SCHEMA = 'flash-write-machine-v1'
FIXED_STIMULUS = b'Q14SAVE!'
FIXED_RECORD = bytes.fromhex('a52468b3')


def machine_frame(record, flags):
    return b'F'+bytes([flags,record[2],record[1]])+record+b'\x00\n'


def validate_machine_write(tool, recipe, qualification, record, authorization, report, root, verify_file):
    import json
    import re
    from qualification_external import instant, nonempty
    from qualification_physical import validate_configuration, validate_detection, validate_firmware_review, QUAD_ENABLE_SCOPE, FLASH_WRITE_TARGETS
    from build_manifest import sha256 as file_sha256, timestamp
    require(recipe.id in FLASH_WRITE_TARGETS and recipe.kind=='board', 'machine evidence restricted to flash write targets')
    require(not qualification['source']['dirty'] and not qualification['build']['source']['dirty'], 'machine evidence requires clean exact software artifacts')
    auth_keys={'schema','target','test','qualification_sha256','bitstream_sha256','device','operator','authorized_at','expires_at','lease_id','operations','initial_state','expected_final_state','firmware_review','stimulus_hex','backup_sha256'}
    quad=recipe.id.endswith('qspi-write')
    if quad: auth_keys.add('flash_register_authorization')
    require(set(authorization)==auth_keys and authorization['schema']==MACHINE_SCHEMA, 'invalid machine authorization schema')
    qhash=file_sha256(record); bhash=qualification['build']['artifact']['sha256']
    require(authorization['target']==recipe.id and authorization['test']=='scratch-persistence' and authorization['qualification_sha256']==qhash and authorization['bitstream_sha256']==bhash and authorization['stimulus_hex']==FIXED_STIMULUS.hex(), 'machine authorization target, artifact or stimulus differs')
    tests=[t for t in recipe.physical_tests if t.id=='scratch-persistence' and t.destructive and t.operations]
    require(len(tests)==1, 'missing destructive recipe scope')
    validate_firmware_review(recipe,qualification,qhash,authorization['firmware_review'])
    if quad: require(authorization['flash_register_authorization']==QUAD_ENABLE_SCOPE,'missing conditional QE authorization')
    device=authorization['device']
    require(set(device)=={'idcode','part','ftdi_serial','mode'} and device['idcode']=='0x0362d093' and device['part']==tool.board_config(recipe.board)['fpga']['part'] and device['mode']=='volatile-sram' and isinstance(device['ftdi_serial'],str) and re.fullmatch(r'[A-Za-z0-9_-]+',device['ftdi_serial']), 'invalid machine device')
    require(all(nonempty(authorization[k]) for k in ('operator','lease_id','initial_state','expected_final_state')), 'missing machine authorization identity or state')
    authorized, expires=instant(authorization['authorized_at']),instant(authorization['expires_at'])
    require(instant(authorization['firmware_review']['reviewed_at'])<=authorized<expires and (expires-authorized).total_seconds()<=3600, 'invalid machine authorization window')
    keys={'schema','authorization_sha256','qualification_sha256','bitstream_sha256','device','operator','lease_id','started_at','finished_at','verdict','restored','failure','evidence'}
    require(set(report)==keys and report['schema']==MACHINE_SCHEMA,'invalid machine execution schema')
    for key in ('qualification_sha256','bitstream_sha256','device','operator','lease_id'):
        require(report[key]==authorization[key],f'machine execution differs from authorization: {key}')
    started,finished=instant(report['started_at']),instant(report['finished_at'])
    require(authorized<=started<finished<=expires and finished<=instant(timestamp()),'machine execution outside authorization')
    verdict=report['verdict']; require(verdict in ('passed','failed','incomplete') and type(report['restored']) is bool,'invalid machine verdict')
    require((verdict=='passed' and report['failure'] is None and report['restored']) or (verdict!='passed' and nonempty(report['failure'])),'missing failure or restoration disposition')
    evidence=report['evidence']; required={'authorization','lease','detect','backup','repeat','registers_before','initial_uart','load','stimulus','bitstream'}
    optional={'save_uart','written','reload','reload_uart','reloaded','restore_erase','restore_program','restored','registers_after'}
    require(required<=set(evidence)<=required|optional,'missing or unknown machine evidence roles')
    paths={k:verify_file(root,v) for k,v in evidence.items()}
    require(len(set(paths.values()))==len(paths) and all(v['bytes']>0 and v['path']!='external.json' for v in evidence.values()),'empty or reused machine evidence')
    require(file_sha256(paths['authorization'])==report['authorization_sha256'] and json.loads(paths['authorization'].read_text())==authorization,'machine authorization evidence differs')
    lease=json.loads(paths['lease'].read_text()); require(set(lease)=={'lease_id','device','operator','acquired_at','released_at'} and all(lease[k]==report[k] for k in ('lease_id','device','operator')) and instant(lease['acquired_at'])<=started,'machine lease identity differs')
    if lease['released_at'] is None: require(verdict!='passed' and not report['restored'],'unresolved lease cannot qualify')
    else: require(finished<=instant(lease['released_at']),'lease does not cover execution')
    validate_detection(paths['detect'].read_text()); validate_configuration(paths['load'].read_text())
    require(file_sha256(paths['bitstream'])==bhash,'retained configured bitstream differs from exact qualified artifact')
    before=paths['backup'].read_bytes(); repeat=paths['repeat'].read_bytes(); audit=audit_scratch(before,repeat)
    require(audit['full_sha256']==authorization['backup_sha256'],'authorized backup differs')
    old=before[SCRATCH_START:SCRATCH_START+4]
    require(old[0]==0xa5 and old[3]==(old[0]^old[1]^old[2]^0x5a) and all(n>>4<=9 and n&15<=9 for n in old[1:3]),'invalid initial BCD record')
    # This version only supports the deliberately bounded four-byte recovery
    # plan; reject arbitrary occupied scratch sectors before execution.
    require(before[SCRATCH_START+4:]==b'\xff'*(SCRATCH_SIZE-4),'machine recovery requires erased remainder of scratch')
    reg=paths['registers_before'].read_bytes(); require(len(reg)==2 and not reg[0]&3,'initial flash not idle')
    flags=0x19 if quad else 1
    require(paths['initial_uart'].read_bytes()==machine_frame(old,flags),'initial machine boot diagnostic differs')
    require(paths['stimulus'].read_bytes()==FIXED_STIMULUS,'retained UART stimulus differs')
    expected=[('flash-erase',SCRATCH_START,SCRATCH_SIZE,None)]+[('flash-write',SCRATCH_START+i,1,sha256(bytes([v])).hexdigest()) for i,v in enumerate(FIXED_RECORD)]+[('flash-erase',SCRATCH_START,SCRATCH_SIZE,None),('flash-write',SCRATCH_START,4,sha256(old).hexdigest())]
    operations=authorization['operations']; require(isinstance(operations,list) and len(operations)==len(expected),'unexpected authorized machine operation count')
    for i,(op,want) in enumerate(zip(operations,expected),1):
        require(set(op)=={'sequence','kind','start','length','payload_sha256','effect'} and op['sequence']==i and (op['kind'],op['start'],op['length'],op['payload_sha256'])==want and nonempty(op['effect']),'machine operation outside fixed save/recovery plan')
        require(any(op['kind']==s.kind and s.start<=op['start'] and op['start']+op['length']<=s.start+s.length for s in tests[0].operations),'machine operation outside recipe scope')
    def raw(key): return paths[key].read_bytes()
    for key in ('written','reloaded','restored'):
        if key in paths: require(len(raw(key))==FLASH_SIZE,'incomplete flash array evidence')
    if 'save_uart' in paths:
        frame=raw('save_uart'); require(len(frame)==10 and frame[0]==70 and frame[-1]==10,'malformed idle UART observation')
    if 'reload' in paths: validate_configuration(paths['reload'].read_text())
    if 'written' in paths and raw('written')[:SCRATCH_START]!=before[:SCRATCH_START]:
        require(verdict!='passed' and not report['restored'],'outside-scratch change prevents successful restoration claim')
    if report['restored']:
        require({'restored','registers_after','restore_erase','restore_program'}<=set(paths),'restoration evidence incomplete')
        require(raw('restored')==before,'full restoration differs')
        after=raw('registers_after'); require(len(after)==2 and after[0]==reg[0] and after[1]==(reg[1]|2 if quad else reg[1]),'unexpected register effects')
        # Parse the independent bridge transcript; allow only the authorized
        # restoration mutation, WREN and read-only operations, in order.
        for key,cmd,payload in [('restore_erase','d8',SCRATCH_START.to_bytes(3,'big')),('restore_program','02',SCRATCH_START.to_bytes(3,'big')+old)]:
            rows=[]
            for line in paths[key].read_text().splitlines():
                m=re.fullmatch(r'(\S+) opcode=([0-9a-f]{2}) tx=([0-9a-f]*) rx=([0-9a-f]*)',line)
                require(m is not None,'invalid recovery transcript row'); when,opcode,tx,rx=m.groups(); require(started<=instant(when)<=finished,'recovery transcript outside execution'); rows.append((opcode,bytes.fromhex(tx),bytes.fromhex(rx)))
            require(rows and rows[0]==('9f',bytes(3),bytes.fromhex('010215')),'missing recovery JEDEC observation')
            mutations=[(i,o,t) for i,(o,t,r) in enumerate(rows) if o not in ('9f','03','05','35')]
            require([(o,t) for _,o,t in mutations]==[('06',b''),(cmd,payload)],'unexpected recovery mutation sequence')
            w,m=mutations[0][0],mutations[1][0]
            require(any(o=='05' and r==b'\x02' for o,t,r in rows[w+1:m]) and any(o=='05' and r==b'\x00' for o,t,r in rows[m+1:]),'recovery WEL or idle evidence missing')
    if verdict=='passed':
        require(set(paths)==required|optional,'passing machine record lacks complete evidence')
        require(raw('save_uart')==machine_frame(FIXED_RECORD,flags|0x20 if quad else flags),'save diagnostic differs')
        require(raw('reload_uart')==machine_frame(FIXED_RECORD,flags),'reload diagnostic differs')
        require(raw('reloaded')==raw('written'),'reload array differs')
        verify_write_cycle(before,raw('written'),raw('restored'),FIXED_RECORD)
    return tests[0],[]
