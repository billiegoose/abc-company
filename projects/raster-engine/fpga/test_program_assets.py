"""Software-only checks of coordinated font/scene flash publication."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fpga.program_assets import (publish, validate_pair, latest, planned_pair,
    MiniFileSystem, FPGAToolError, FONT_FILENAME, FILENAME, TYPE_NAMES,
    BEGIN, RELEASE, RELOAD, READY, GRANTED, BUSY)
from fpga.font_v2 import load_scene_font, DEFAULT_FONT
from fpga.rounded_format import compile_rounded_scene


class MemoryFlash:
    def __init__(self):
        self.data = bytearray(b'\xff' * 0x400000)
        self.writes = []

    def read(self, address, length):
        return bytes(self.data[address:address+length])

    def program(self, address, data):
        assert address >= 0x240000 and address+len(data) <= len(self.data)
        assert address % 256 + len(data) <= 256
        assert self.read(address, len(data)) == b'\xff'*len(data)
        self.data[address:address+len(data)] = data
        self.writes.append(address)

    def clear_bits(self, address, data):
        assert all(a & b == b for a,b in zip(self.read(address,len(data)),data))
        self.data[address:address+len(data)] = data
        self.writes.append(address)


class FakeMailbox:
    def __init__(self):
        self.commands = []
        self.status = (1 << 16) | READY
        self.engine = None

    def __enter__(self): return self
    def __exit__(self,*args): pass
    def read(self): return self.status
    def send(self, command):
        self.commands.append(command)
        if command == BEGIN: self.status |= GRANTED | BUSY
        elif command == RELEASE: self.status &= ~(GRANTED | BUSY)
        elif command == RELOAD: self.status = (((self.status >> 16)+1) << 16) | READY
        else: raise AssertionError(command)
    def wait(self, predicate, message, **kwargs):
        if not predicate(self.status): raise FPGAToolError(message)
        return self.status


def pair(name=DEFAULT_FONT.name, text='Hello!'):
    scene = dict(width=1920,height=1080,font=name,palette=['#000000']+['#ffffff']*63,
                 shapes=[],texts=[dict(id=1,x=0,y=0,w=300,h=32,layer=1,buffer_ptr=0)] if text else [],
                 textBuffers={'0':text},paletteEvents=[])
    return compile_rounded_scene(scene,version=2).to_bytes(),load_scene_font(scene).binary


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.flash = MemoryFlash()
        self.fs = MiniFileSystem(self.flash,start=0x240000,end=0x400000,sector_size=0x10000,legacy_start=0x220000)
        self.old = pair()
        self.new = pair('ChiKareGo2-RFV2-v2.bin')
        for name,kind,data in ((FONT_FILENAME,'font',self.old[1]),(FILENAME,'scene',self.old[0])):
            self.fs.add(data,name,TYPE_NAMES[kind])
        self.flash.writes.clear()
        self.mailbox = FakeMailbox()
        self.loads = []
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.marker = Path(self.directory.name)/'recovery.json'

    def loader(self, command, **kwargs):
        self.loads.append(command)
        return SimpleNamespace(stdout='IDCODE 0x0362D093', stderr='')

    def publish(self, pair, **kwargs):
        with patch('fpga.program_assets.verified_bitstream',return_value=Path('/qualified.bit')), patch('fpga.program_assets.openfpgaloader_command',return_value=['volatile-load']):
            return publish(*pair,mailbox_factory=lambda:self.mailbox,loader=self.loader,
                           flash_factory=lambda _:self.flash,recovery=self.marker,**kwargs)

    def test_cross_layout_requires_confirmation_without_any_write(self):
        result=self.publish(self.new)
        self.assertTrue(result['requiresColdRestart'])
        self.assertEqual(self.flash.writes,[])
        self.assertEqual(self.mailbox.commands,[BEGIN,RELEASE])
        self.assertFalse(self.marker.exists())

    def test_cold_switch_and_restore_publish_both_assets_without_hot_reload(self):
        for target in (self.new,self.old):
            self.mailbox.commands.clear()
            result=self.publish(target,allow_cold=True)
            self.assertEqual(result,dict(ok=True,coldRestart=True))
            self.assertEqual(self.mailbox.commands,[BEGIN,RELEASE])
            self.assertEqual(latest(self.fs,FILENAME,'scene'),target[0])
            self.assertEqual(latest(self.fs,FONT_FILENAME,'font'),target[1])
            self.assertFalse(self.marker.exists())
        self.assertEqual(self.loads.count(['volatile-load']),2)

    def test_same_font_scene_reload_and_noop(self):
        target=pair(text='Another scene')
        self.assertEqual(self.publish(target),dict(ok=True,coldRestart=False))
        self.assertEqual(self.mailbox.commands,[BEGIN,RELOAD])
        self.flash.writes.clear()
        self.assertTrue(self.publish(target)['ok'])
        self.assertEqual(self.flash.writes,[])
        self.assertNotIn(['volatile-load'],self.loads)

    def test_no_text_scene_is_valid(self):
        validate_pair(*pair(text=''))

    def test_mismatch_rejected_before_device_access(self):
        with self.assertRaisesRegex(ValueError,'does not match'):
            self.publish((self.new[0],self.old[1]))
        self.assertEqual(self.loads,[])
        self.assertEqual(self.flash.writes,[])

    def test_failed_restart_retains_recovery_marker(self):
        def fail(command,**kwargs):
            if command==['volatile-load']: raise OSError('load failed')
            return SimpleNamespace(stdout='0x0362d093',stderr='')
        self.loader=fail
        with self.assertRaisesRegex(OSError,'load failed'):
            self.publish(self.new,allow_cold=True)
        self.assertTrue(self.marker.exists())
        self.assertTrue(self.publish(self.new)['requiresColdRestart'])

    def test_insufficient_journal_capacity_fails_without_writes(self):
        # Occupy all but one journal slot using valid, deduplicated records.
        from programming.mini_filesystem import encode_entry, content_id, INDEX_HEADER_BYTES, ENTRY_BYTES
        entries,_=self.fs.read_index()
        for slot in range(2,self.fs.index_entries-1):
            e=entries[0]
            address=self.fs.start+INDEX_HEADER_BYTES+slot*ENTRY_BYTES
            self.flash.data[address:address+ENTRY_BYTES]=encode_entry(e.object_type,e.content_id,e.address,e.length,f'other-{slot}'.encode())
        self.flash.writes.clear()
        with self.assertRaisesRegex(FPGAToolError,'index full'):
            self.publish(self.new,allow_cold=True)
        self.assertEqual(self.flash.writes,[])
        self.assertFalse(self.marker.exists())
        self.assertEqual(self.mailbox.commands,[BEGIN,RELEASE])
