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
            root=Path(tmp)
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
