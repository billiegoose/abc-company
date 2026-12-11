"""Host-only contracts; never access the actual FPGA or serial adapter."""
import hashlib
import sys
import time
from pathlib import Path
from contextlib import nullcontext
import unittest
from unittest.mock import patch
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import qualification_physical as physical
from qualification_checks import QualificationError
from types import SimpleNamespace
from programming.mini_filesystem import content_id, encode_entry, HEADER_MAGIC, STATUS_DELETED
from examples.hardware.live_flash_protocol import BEGIN, RELEASE


def font_fixture(target):
    fixtures = [ROOT/'assets/uart-font-qualification.txt']
    if target in physical.QUAD_ENABLE_TARGETS:
        fixtures.append(ROOT.parent.parent/'projects/font/exports/Anana-Regular-v2.bin')
    return SimpleNamespace(id=target, board='basys3', qualification=SimpleNamespace(fixtures=fixtures))


class FontQualificationTests(unittest.TestCase):
    def setUp(self):
        fake = patch('applepie.operation', return_value=nullcontext())
        fake.start()
        self.addCleanup(fake.stop)

    def test_exact_stimulus_and_ready_evidence(self):
        for target in physical.FONT_TARGETS:
            with self.subTest(target=target):
                recipe = font_fixture(target)
                payload = physical.font_specimen(recipe)
                evidence = dict(assertion='uart-font-stimulus',sent_hex=payload.hex(),received_hex='',baud=115200,format='8-N-1',bytes_written=len(payload),expected_diagnostics='2D0A')
                if target in physical.QUAD_ENABLE_TARGETS:
                    evidence['font_mailbox'] = 1
                    evidence['font_asset'] = self.asset_evidence(recipe)
                    for key, value in [('sha256','0'*64),('content_id','0'*32),('slot',1020),('address',0),('object_type',1),('mailbox_after',3),('mailbox_granted',0x10007),('mailbox_granted',2)]:
                        with self.assertRaises(QualificationError):
                            physical.validate_font_stimulus(recipe,dict(evidence,font_asset=dict(evidence['font_asset'],**{key:value})))
                    for status in (0,3,5,9):
                        self.assertFalse(physical.validate_font_stimulus(recipe,dict(evidence,font_mailbox=status)))
                    with self.assertRaises(QualificationError):
                        physical.validate_font_stimulus(recipe,{k:v for k,v in evidence.items() if k!='font_mailbox'})
                self.assertTrue(physical.validate_font_stimulus(recipe,evidence))
                self.assertFalse(physical.validate_font_stimulus(recipe,dict(evidence,received_hex='00')))
                for bad in (dict(evidence,baud=9600),dict(evidence,bytes_written=44),dict(evidence,sent_hex='00'),dict(evidence,expected_diagnostics='FFFF')):
                    with self.assertRaises(QualificationError):
                        physical.validate_font_stimulus(recipe,bad)

    def asset_evidence(self, recipe):
        data = physical.font_asset(recipe)
        return dict(name=physical.FONT_NAME,object_type=2,slot=0,address=0x250000,length=len(data),sha256=hashlib.sha256(data).hexdigest(),content_id=content_id(data).hex(),mailbox_before=1,mailbox_granted=7,mailbox_after=1)

    def test_readback_and_release_on_every_path(self):
        recipe = font_fixture('fpgatool/uart-font-rfv2')
        data = physical.font_asset(recipe)
        name = physical.FONT_NAME.encode()
        record = encode_entry(2,content_id(data),0x250000,len(data),name)
        for mode in ('exact','bad-bytes','deleted','wrong-type','read-failure','grant-failure'):
            with self.subTest(mode=mode):
                commands = []
                reads = []
                journal = bytearray(b'\xff'*65536)
                journal[:len(HEADER_MAGIC)] = HEADER_MAGIC
                journal[256:320] = record
                if mode == 'deleted':
                    deleted = bytearray(record); deleted[62] = STATUS_DELETED
                    journal[320:384] = deleted
                if mode == 'wrong-type':
                    journal[320:384] = encode_entry(1,content_id(data),0x250000,len(data),name)
                class FakeMailbox:
                    engine = object()
                    def __init__(self, serial): pass
                    def __enter__(self): return self
                    def __exit__(self,*args): pass
                    def send(self, command): commands.append(command)
                    def wait(self, predicate, message, **kwargs):
                        if commands == [BEGIN] and mode == 'grant-failure':
                            raise QualificationError(message)
                        status = 7 if commands == [BEGIN] else 1
                        assert predicate(status)
                        return status
                class FakeFlash:
                    def __init__(self, engine): pass
                    def read(self,address,length):
                        reads.append((address,length))
                        assert 0 < length <= 251
                        if mode == 'read-failure': raise OSError('mock read failure')
                        if 0x240000 <= address < 0x250000:
                            return bytes(journal[address-0x240000:address-0x240000+length])
                        assert 0x250000 <= address < 0x250000+len(data)
                        chunk = data[address-0x250000:address-0x250000+length]
                        return bytes([chunk[0]^1])+chunk[1:] if mode == 'bad-bytes' else chunk
                call = lambda: physical.read_font_asset(recipe,'mock',time.monotonic()+60,mailbox_factory=FakeMailbox,flash_factory=FakeFlash)
                if mode == 'exact':
                    self.assertEqual(call(),self.asset_evidence(recipe))
                else:
                    with self.assertRaises((QualificationError,OSError)):
                        call()
                self.assertEqual(commands,[BEGIN,RELEASE])
                if mode in ('deleted','wrong-type'):
                    self.assertTrue(all(a < 0x250000 for a,n in reads))
