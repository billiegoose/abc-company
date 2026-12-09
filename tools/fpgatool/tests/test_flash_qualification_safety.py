import unittest
from flash_qualification import audit_scratch, verify_write_cycle, FLASH_SIZE, SCRATCH_START, INDEX_START
from programming.mini_filesystem import HEADER_MAGIC, INDEX_HEADER_BYTES, encode_entry
from qualification_checks import QualificationError


class ScratchSafetyTests(unittest.TestCase):
    def test_requires_two_complete_identical_dumps(self):
        original=b'\xff'*FLASH_SIZE
        self.assertEqual(audit_scratch(original,original)['extents'],[])
        for changed in (original[:-1],b'\x00'+original[1:]):
            with self.assertRaises(QualificationError): audit_scratch(original,changed)

    def test_rejects_ambiguous_index(self):
        original=bytearray(b'\xff'*FLASH_SIZE)
        original[INDEX_START:INDEX_START+len(HEADER_MAGIC)]=HEADER_MAGIC
        original[INDEX_START+INDEX_HEADER_BYTES]=0
        with self.assertRaises(QualificationError): audit_scratch(bytes(original),bytes(original))

    def test_full_restoration_and_exact_write(self):
        original=b'\x00'*FLASH_SIZE
        record=bytes.fromhex('a51234d9')
        written=original[:SCRATCH_START]+record+b'\xff'*(FLASH_SIZE-SCRATCH_START-4)
        verify_write_cycle(original,written,original,record)
        with self.assertRaises(QualificationError): verify_write_cycle(original,b'\xff'+written[1:],original,record)
        with self.assertRaises(QualificationError): verify_write_cycle(original,written,written,record)

    def test_committed_scratch_overlap_rejected(self):
        from programming.mini_filesystem import content_id
        original=bytearray(b'\xff'*FLASH_SIZE)
        original[INDEX_START:INDEX_START+len(HEADER_MAGIC)]=HEADER_MAGIC
        row=bytearray(encode_entry(1,content_id(b'x'),SCRATCH_START,1,b'x'))
        row[-1]=0
        original[INDEX_START+INDEX_HEADER_BYTES:INDEX_START+INDEX_HEADER_BYTES+len(row)]=row
        with self.assertRaisesRegex(QualificationError,'overlaps scratch'): audit_scratch(bytes(original),bytes(original))


class ReadEvidenceTests(unittest.TestCase):
    def test_exact_uart_evidence_and_register_authorization(self):
        from recipes import discover_recipes
        from qualification_physical import validate_flash_snapshot,validate_plan,FLASH_READ_TARGETS,FLASH_WRITE_TARGETS,VOLATILE_TARGETS,QUAD_ENABLE_SCOPE
        from flash_qualification import expected_read_frame
        import fpgatool
        registry=discover_recipes()
        for target in FLASH_READ_TARGETS:
            recipe=registry.resolve(target)
            evidence={'assertion':'flash-known-text','sent_hex':'52','received_hex':expected_read_frame(recipe).hex(),'baud':115200,'format':'8-N-1'}
            self.assertTrue(validate_flash_snapshot(recipe,evidence))
            for received in ('',evidence['received_hex'][:-2],'4600000054484520540a'):
                self.assertFalse(validate_flash_snapshot(recipe,{**evidence,'received_hex':received}))
            qspi=target.endswith('qspi-read')
            kwargs={'flash_register_authorization':QUAD_ENABLE_SCOPE,'authorize_flash_register':True} if qspi else {}
            validate_plan(fpgatool,recipe,recipe.physical_tests,'test-serial','/dev/test',**kwargs)
            if qspi:
                with self.assertRaises(QualificationError): validate_plan(fpgatool,recipe,recipe.physical_tests,'test-serial','/dev/test')
        self.assertFalse(FLASH_WRITE_TARGETS.intersection(VOLATILE_TARGETS))


class ElectricalEvidenceTests(unittest.TestCase):
    def test_packed_features_fail_closed(self):
        from toolchain.openxc7.acceptance import check_flash_packed_features,TimingError
        features=['LIOB33_X0Y47.IOB_Y1.PULLTYPE.PULLUP','CFG_CENTER_MID_X46Y32.STARTUP.USRCCLKO_CONNECTED','CFG_CENTER_MID_X46Y32.CFG_CENTER_STARTUP_USRCCLKO.CFG_CENTER_CLK1_7','CFG_CENTER_MID_X46Y32.CFG_CENTER_STARTUP_USRCCLKTS.CFG_CENTER_IMUX38_8']
        self.assertTrue(check_flash_packed_features('\n'.join(features))['dq1_pullup'])
        for i in range(len(features)):
            with self.assertRaises(TimingError): check_flash_packed_features('\n'.join(features[:i]+features[i+1:]))
        with self.assertRaises(TimingError): check_flash_packed_features('\n'.join(features+['LIOB33_X0Y47.IOB_Y1.PULLTYPE.NONE']))

    def test_wrong_pad_and_startup_driver_rejected(self):
        from copy import deepcopy
        from toolchain.openxc7.acceptance import FLASH_PINS, check_flash_pads, TimingError
        mapped={'cells':{'startup':{'type':'STARTUPE2','connections':{'USRCCLKO':[100],'USRCCLKTS':[101]}},'clock':{'type':'LUT3','connections':{'O':[100]},'port_directions':{'O':'output'}},'tristate':{'type':'LUT2','connections':{'O':[101]},'port_directions':{'O':'output'}}}}
        routed={'cells':{'startup':{'type':'STARTUP_STARTUP','connections':{'USRCCLKO':[200],'USRCCLKTS':[201]},'attributes':{'X_ORIG_TYPE':'STARTUPE2','NEXTPNR_BEL':'STARTUP_X0Y0/STARTUP'}},'clock':{'type':'SLICE_LUTX','connections':{'O6':[200]},'port_directions':{'O6':'output'},'attributes':{'NEXTPNR_BEL':'SLICE_X1Y2/A6LUT'}},'tristate':{'type':'SLICE_LUTX','connections':{'O5':[201]},'port_directions':{'O5':'output'},'attributes':{'NEXTPNR_BEL':'SLICE_X2Y3/A5LUT'}}},'ports':{}}
        csv='site,pin\n'
        for i,(name,pin) in enumerate(FLASH_PINS.items()):
            site=f'IOB_X0Y{i}'
            csv+=f'{site},{pin}\n'
            routed['ports'][name]={'bits':[i],'direction':'output' if name=='QspiCSn' else 'inout'}
            routed['cells'][name]={'type':'PAD','connections':{'PAD':[i]},'attributes':{'LOC':pin,'IOSTANDARD':'LVCMOS33','NEXTPNR_BEL':site+'/IOB33.PAD'}}
        self.assertTrue(check_flash_pads(mapped,routed,csv)['startup_fabric_clock'])
        for cell,field,value in [('QspiDQ1','attributes',{'LOC':'D18'}),('startup','connections',{'USRCCLKO':[201],'USRCCLKTS':[200]}),('startup','connections',{'USRCCLKO':[200],'USRCCLKTS':[999]}),('tristate','type','VCC')]:
            bad=deepcopy(routed); bad['cells'][cell][field]=value
            with self.assertRaises(TimingError): check_flash_pads(mapped,bad,csv)


class ExternalWriteEvidenceTests(unittest.TestCase):
    def test_complete_cycle_and_negative_readback_evidence(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from types import SimpleNamespace
        from hashlib import sha256
        import json
        from flash_qualification import validate_external_write
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            def save(name,data):
                path=root/name; path.write_bytes(data)
                return {'path':name,'bytes':len(data),'sha256':sha256(data).hexdigest()}
            def verify(root,row):
                path=root/row['path']; raw=path.read_bytes()
                if len(raw)!=row['bytes'] or sha256(raw).hexdigest()!=row['sha256']:
                    raise QualificationError('file identity differs')
                return path
            before=b'\xff'*FLASH_SIZE
            record=bytes.fromhex('a51234d9')
            written=before[:SCRATCH_START]+record+b'\xff'*(FLASH_SIZE-SCRATCH_START-4)
            initial={'backup':save('backup.bin',before),'repeat':save('repeat.bin',before),'audit':audit_scratch(before,before),'registers':save('reg-before.bin',b'\x00\x00')}
            final={'written':save('written.bin',written),'reloaded':save('reloaded.bin',written),'restored':save('restored.bin',before),'reload_log':save('reload.log',b'ISC_DONE 1 DONE 1\n'),'reload_uart':save('boot.bin',b'F\x19\x34\x12'+record+b'\x00\n'),'write_uart':save('save.bin',b'F\x39\x34\x12'+record+b'\x00\n'),'registers':save('reg-after.bin',b'\x00\x02')}
            operations=[{'kind':'flash-erase','start':SCRATCH_START,'length':0x10000}]+[{'kind':'flash-write','start':SCRATCH_START+i,'length':1} for i in range(4)]+[{'kind':'flash-erase','start':SCRATCH_START,'length':0x10000}]
            payloads=[None]+[verify(root,save(f'byte{i}.bin',bytes([v]))) for i,v in enumerate(record)]+[None]
            recipe=SimpleNamespace(id='fpgatool/flash-qspi-write'); report={'verdict':'passed'}
            def validate(a,b):
                paths={'initial-readback':verify(root,save('initial.json',json.dumps(a).encode())),'final-readback':verify(root,save('final.json',json.dumps(b).encode()))}
                return validate_external_write(recipe,report,operations,payloads,paths,root,verify,set(paths.values()))
            self.assertTrue(validate(initial,final))
            for key,data in [('written',before),('reloaded',before),('restored',written),('reload_uart',b''),('write_uart',b'F\x19\x34\x12'+record+b'\x00\n'),('registers',b'\x00\x06')]:
                with self.subTest(key=key),self.assertRaises(QualificationError):
                    validate(initial,{**final,key:save('bad-'+key,data)})
            with self.assertRaises(QualificationError): validate({**initial,'repeat':save('truncated.bin',before[:-1])},final)
            incomplete=dict(final); del incomplete['reload_uart']
            with self.assertRaises(QualificationError): validate(initial,incomplete)


class WriteReviewTests(unittest.TestCase):
    def test_button_only_scope_is_stale(self):
        from datetime import datetime, timezone
        from recipes import discover_recipes
        from qualification_physical import FLASH_WRITE_TARGETS, REVIEW_EFFECTS, validate_firmware_review
        for target in FLASH_WRITE_TARGETS:
            recipe=discover_recipes().resolve(target)
            data={'recipe_sha256':'a'*64,'build':{'manifest':{'sha256':'b'*64},'source':{'input_sha256':'c'*64},'artifact':{'sha256':'d'*64}}}
            scope=REVIEW_EFFECTS[target]
            self.assertIn('Q14SAVE!',scope)
            review=dict(target=target,qualification_sha256='e'*64,build_manifest_sha256='b'*64,build_input_sha256='c'*64,recipe_sha256='a'*64,bitstream_sha256='d'*64,permitted_effects=scope,reviewer='fixture',reviewed_at=datetime.now(timezone.utc).isoformat(),observation='fixture')
            validate_firmware_review(recipe,data,'e'*64,review)
            stale=scope.replace('button-triggered save or one-shot UART Q14SAVE! fixed BCD 2468 save when boot-loaded and idle; final-sector erase','button-triggered final-sector erase')
            with self.assertRaises(QualificationError):
                validate_firmware_review(recipe,data,'e'*64,dict(review,permitted_effects=stale))


class MachineEvidenceTests(unittest.TestCase):
    def test_pass_failure_partial_and_tampering(self):
        from tempfile import TemporaryDirectory
        from pathlib import Path
        from types import SimpleNamespace
        from datetime import datetime,timezone,timedelta
        from copy import deepcopy
        import json
        import fpgatool as tool
        from recipes import discover_recipes
        from build_manifest import file_identity,sha256
        from qualification import verify_file
        from qualification_external import validate,verify_external
        from qualification_physical import REVIEW_EFFECTS,QUAD_ENABLE_SCOPE
        from flash_qualification import MACHINE_SCHEMA,FIXED_RECORD,FIXED_STIMULUS,machine_frame,SCRATCH_SIZE
        with TemporaryDirectory() as tmp:
            root=Path(tmp).resolve()
            def save(name,raw):
                p=root/name; p.write_bytes(raw if isinstance(raw,bytes) else json.dumps(raw).encode()); return file_identity(p,root)
            record=root/'qualification.json'; record.write_text('{}')
            bitstream=b'exact fixture bitstream'; bit_hash=__import__('hashlib').sha256(bitstream).hexdigest()
            data={'source':{'dirty':False},'recipe_sha256':'a'*64,'build':{'manifest':{'sha256':'b'*64},'source':{'dirty':False,'input_sha256':'c'*64},'artifact':{'sha256':bit_hash}}}
            recipe=discover_recipes().resolve('fpgatool/flash-qspi-write')
            t=datetime.now(timezone.utc)-timedelta(minutes=1)
            at=lambda n:(t+timedelta(seconds=n)).isoformat()
            old=bytes.fromhex('a5006798'); before=b'\xff'*SCRATCH_START+old+b'\xff'*(SCRATCH_SIZE-4); written=before[:SCRATCH_START]+FIXED_RECORD+b'\xff'*(SCRATCH_SIZE-4)
            device=dict(idcode='0x0362d093',part=tool.board_config(recipe.board)['fpga']['part'],ftdi_serial='test123',mode='volatile-sram')
            review=dict(target=recipe.id,qualification_sha256=sha256(record),build_manifest_sha256='b'*64,build_input_sha256='c'*64,recipe_sha256='a'*64,bitstream_sha256=bit_hash,permitted_effects=REVIEW_EFFECTS[recipe.id],reviewer='fixture',reviewed_at=at(0),observation='fixture')
            from hashlib import sha256 as digest
            plan=[('flash-erase',SCRATCH_START,SCRATCH_SIZE,None)]+[('flash-write',SCRATCH_START+i,1,bytes([v])) for i,v in enumerate(FIXED_RECORD)]+[('flash-erase',SCRATCH_START,SCRATCH_SIZE,None),('flash-write',SCRATCH_START,4,old)]
            ops=[dict(sequence=i+1,kind=k,start=s,length=l,payload_sha256=digest(p).hexdigest() if p is not None else None,effect='fixture') for i,(k,s,l,p) in enumerate(plan)]
            auth=dict(schema=MACHINE_SCHEMA,target=recipe.id,test='scratch-persistence',qualification_sha256=sha256(record),bitstream_sha256=bit_hash,device=device,operator='fixture',authorized_at=at(1),expires_at=at(50),lease_id='test lease',operations=ops,initial_state='original',expected_final_state='original',firmware_review=review,stimulus_hex=FIXED_STIMULUS.hex(),backup_sha256=digest(before).hexdigest(),flash_register_authorization=QUAD_ENABLE_SCOPE)
            lease=dict(lease_id='test lease',device=device,operator='fixture',acquired_at=at(0),released_at=at(30))
            def transcript(cmd,tx):
                return ''.join(f'{at(12+i)} opcode={op} tx={a} rx={b}\n' for i,(op,a,b) in enumerate([('9f','000000','010215'),('06','',''),('05','00','02'),(cmd,tx,'00'*(len(tx)//2)),('05','00','00')])).encode()
            evidence={k:save(k,v) for k,v in dict(authorization=auth,lease=lease,detect=b'IDCODE: 0362d093\n',backup=before,repeat=before,registers_before=b'\x00\x02',initial_uart=machine_frame(old,0x19),load=b'ISC_DONE 1 DONE 1\n',stimulus=FIXED_STIMULUS,bitstream=bitstream,save_uart=machine_frame(FIXED_RECORD,0x39),written=written,reload=b'ISC_DONE 1 DONE 1\n',reload_uart=machine_frame(FIXED_RECORD,0x19),reloaded=written,restore_erase=transcript('d8','3f0000'),restore_program=transcript('02','3f0000'+old.hex()),restored=before,registers_after=b'\x00\x02').items()}
            report=dict(schema=MACHINE_SCHEMA,authorization_sha256=evidence['authorization']['sha256'],qualification_sha256=sha256(record),bitstream_sha256=bit_hash,device=device,operator='fixture',lease_id='test lease',started_at=at(2),finished_at=at(25),verdict='passed',restored=True,failure=None,evidence=evidence)
            def check(r=report,a=auth): return validate(tool,recipe,data,record,a,r,root,verify_file)
            self.assertEqual(check()[0].id,'scratch-persistence')
            for key,raw in [('bitstream',b'wrong bitstream'),('stimulus',b'Q14SAVE?'),('save_uart',machine_frame(old,0x3b)),('written',before),('reloaded',before),('restored',written),('registers_after',b'\x00\x06'),('restore_program',transcript('02','3e0000'+old.hex())),('detect',b'IDCODE: 00000000\n')]:
                bad=dict(report,evidence=dict(evidence,**{key:save('bad-'+key,raw)}))
                with self.subTest(key=key),self.assertRaises(QualificationError): check(bad)
            for key in evidence:
                with self.subTest(missing=key),self.assertRaises(QualificationError): check(dict(report,evidence={k:v for k,v in evidence.items() if k!=key}))
            partial={k:v for k,v in evidence.items() if k in ('authorization','lease','detect','backup','repeat','registers_before','initial_uart','load','stimulus','bitstream','save_uart')}
            partial['lease']=save('unresolved-lease',dict(lease,released_at=None)); partial['save_uart']=save('failed-uart',machine_frame(old,0x3b))
            failed=dict(report,verdict='incomplete',restored=False,failure='save error; recovery unresolved',evidence=partial)
            self.assertEqual(check(failed)[0].id,'scratch-persistence')
            self.assertEqual(check(dict(failed,verdict='failed'))[0].id,'scratch-persistence')
            with self.assertRaises(QualificationError): check(dict(failed,verdict='passed',failure=None,restored=True))
            session=dict(schema=1,record_kind='supervised-destructive',attempt_id=root.name,confirmed=True,target=recipe.id,test='scratch-persistence',authorization=auth,report=failed)
            external=root/'external.json'; external.write_text(json.dumps(session))
            with self.assertRaisesRegex(QualificationError,'cannot promote failed'): verify_external(tool,recipe,data,record,external)
