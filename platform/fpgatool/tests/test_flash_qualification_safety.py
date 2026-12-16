from pathlib import Path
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
        from nix_targets import discover
        from qualification_physical import validate_flash_snapshot,validate_plan,FLASH_READ_TARGETS,FLASH_WRITE_TARGETS,VOLATILE_TARGETS,QUAD_ENABLE_SCOPE
        from flash_qualification import expected_read_frame
        import fpgatool
        registry=discover(Path(__file__).resolve().parents[3])[0]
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

        # A single flash owner exposes its registered SCK without a mux; an
        # inversion of busy becomes an INV before nextpnr packs it as a LUT1.
        mapped['cells']['clock']={'type':'FDRE','connections':{'Q':[100]},'port_directions':{'Q':'output'}}
        mapped['cells']['tristate']['type']='INV'
        routed['cells']['clock']={'type':'SLICE_FFX','connections':{'Q':[200]},'port_directions':{'Q':'output'},'attributes':{'X_ORIG_TYPE':'FDRE','NEXTPNR_BEL':'SLICE_X1Y2/A5FF'}}
        self.assertTrue(check_flash_pads(mapped,routed,csv)['startup_fabric_clock'])
        for mutation in ('wrong-type','wrong-origin','wrong-bel','wrong-port','duplicate-driver','constant'):
            with self.subTest(mutation=mutation):
                m,bad=deepcopy(mapped),deepcopy(routed)
                clock=bad['cells']['clock']
                if mutation=='wrong-type': clock['type']='SLICE_LUTX'
                elif mutation=='wrong-origin': clock['attributes']['X_ORIG_TYPE']='FDCE'
                elif mutation=='wrong-bel': clock['attributes']['NEXTPNR_BEL']='SLICE_X1Y2/A6LUT'
                elif mutation=='wrong-port':
                    clock['connections']={'D':[200]}; clock['port_directions']={'D':'input'}
                elif mutation=='duplicate-driver': bad['cells']['second-clock']=deepcopy(clock)
                else: m['cells']['startup']['connections']['USRCCLKO']=['0']
                with self.assertRaises(TimingError): check_flash_pads(m,bad,csv)


class PersistenceTests(unittest.TestCase):
    def test_automated_write_recipe_preserves_destructive_scope(self):
        from nix_targets import discover
        from qualification_physical import FLASH_WRITE_TARGETS, validate_plan
        import fpgatool
        registry = discover(Path(__file__).resolve().parents[3])[0]
        for target in sorted(FLASH_WRITE_TARGETS):
            with self.subTest(target=target):
                recipe = registry.resolve(target)
                self.assertEqual(len(recipe.physical_tests), 1)
                test = recipe.physical_tests[0]
                self.assertEqual((test.id, test.kind, test.assertion),
                                 ('scratch-persistence', 'automated', 'flash-scratch-persistence'))
                self.assertTrue(test.destructive)
                self.assertEqual(test.required_evidence, 'physical-automated')
                self.assertEqual([(op.kind, op.start, op.length) for op in test.operations],
                                 [('flash-erase', SCRATCH_START, FLASH_SIZE-SCRATCH_START),
                                  ('flash-write', SCRATCH_START, FLASH_SIZE-SCRATCH_START)])
                with self.assertRaises(QualificationError):
                    validate_plan(fpgatool, recipe, recipe.physical_tests, 'test-serial', '/dev/test')

    def test_persistence_and_restoration(self):
        from flash_qualification import verify_persistence, machine_frame, FIXED_RECORD
        before=b'\xff'*FLASH_SIZE
        written=before[:SCRATCH_START]+FIXED_RECORD+b'\xff'*(FLASH_SIZE-SCRATCH_START-4)
        for quad in (False,True):
            flags=0x19 if quad else 1
            args=[before,before,written,written,before,FIXED_RECORD,
                  machine_frame(FIXED_RECORD,flags|0x20 if quad else flags),
                  machine_frame(FIXED_RECORD,flags),b'\x00\x00',b'\x00\x02' if quad else b'\x00\x00']
            self.assertTrue(verify_persistence(*args,quad=quad))
            for index,value in [(1,b''),(2,b''),(3,before),(4,written),(6,b''),(7,b''),(9,b'\x00\x06')]:
                bad=args.copy();bad[index]=value
                with self.subTest(index=index,quad=quad),self.assertRaises(QualificationError):
                    verify_persistence(*bad,quad=quad)
