"""Software-only checks of coordinated font/scene flash publication."""
from contextlib import contextmanager, nullcontext
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from uuid import uuid4

from compiler.program_assets import (publish, validate_pair, latest, planned_pair,
    MiniFileSystem, FPGAToolError, FONT_FILENAME, FILENAME, TYPE_NAMES,
    RELEASE, RELOAD, READY, GRANTED, BUSY, ERROR)
from hardware.live_flash_protocol import BEGIN
import applepie
from fpga.font_v2 import load_scene_font, DEFAULT_FONT
from fpga.rounded_format import compile_rounded_scene


class MemoryFlash:
    def __init__(self):
        self.data = bytearray(b'\xff' * 0x400000)
        self.writes = []
        self.ready_checks = []
        self.ready_error = None

    def _wait_ready(self, timeout):
        self.ready_checks.append(timeout)
        if self.ready_error is not None:
            raise self.ready_error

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
    def __init__(self, *, boot=None, absent=False):
        self.commands = []
        self.status = (1 << 16) | READY if boot is None else BUSY
        self.engine = None
        self.boot = boot
        self.absent = absent
        self.observed = []

    def __enter__(self):
        if self.absent:
            raise FPGAToolError('no compatible live-flash bridge')
        return self
    def __exit__(self,*args): pass
    def read(self):
        self.observed.append(self.status)
        return self.status
    def send(self, command):
        self.commands.append(command)
        if command == BEGIN: self.status = (self.status & ~ERROR) | GRANTED | BUSY
        elif command == RELEASE: self.status &= ~(GRANTED | BUSY)
        elif command == RELOAD: self.status = (((self.status >> 16)+1) << 16) | READY
        else: raise AssertionError(command)
    def wait(self, predicate, message, **kwargs):
        for _ in range(3):
            status = self.read()
            if kwargs.get('fail_on_error') and status & ERROR:
                raise FPGAToolError('device rejected the data or failed to reload')
            if predicate(status): return status
            if self.boot is not None:
                self.status, self.boot = self.boot, None
        raise FPGAToolError(message)


def pair(name=DEFAULT_FONT.name, text='Hello!'):
    scene = dict(width=1920,height=1080,font=name,palette=['#000000']+['#ffffff']*63,
                 shapes=[],texts=[dict(id=1,x=0,y=0,w=300,h=32,layer=1,buffer_ptr=0)] if text else [],
                 textBuffers={'0':text},paletteEvents=[])
    return compile_rounded_scene(scene,version=2).to_bytes(),load_scene_font(scene).binary


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.fake_admission = patch('applepie.operation', return_value=nullcontext())
        self.fake_admission.start()
        self.fake_activity = patch('programming.activity.activity', side_effect=lambda *a, **kw: nullcontext(lambda *a, **kw: None))
        self.fake_activity.start()
        self.addCleanup(self.fake_activity.stop)
        self.fake_raster_activity = patch('compiler.program_assets.activity', side_effect=lambda *a, **kw: nullcontext(lambda *a, **kw: None))
        self.fake_raster_activity.start()
        self.addCleanup(self.fake_raster_activity.stop)
        self.addCleanup(self.fake_admission.stop)
        self.flash = MemoryFlash()
        self.fs = MiniFileSystem(self.flash,start=0x240000,end=0x400000,sector_size=0x10000,legacy_start=0x220000)
        self.old = pair()
        self.new = pair('ChiKareGo2-RFV2-v2.bin')
        for name,kind,data in ((FONT_FILENAME,'font',self.old[1]),(FILENAME,'scene',self.old[0])):
            self.fs.add(data,name,TYPE_NAMES[kind])
        self.flash.writes.clear()
        self.mailbox = FakeMailbox()
        self.loads = []
        self.restarts = []
        self.boot_results = []
        self.directory = TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.marker = Path(self.directory.name)/'recovery.json'
        self.bitstream = self.marker.with_name('qualified.bit')
        self.bitstream.write_bytes(b'fixture')

    def loader(self, command, **kwargs):
        self.loads.append(command)
        if command == ['volatile-load']:
            assert self.marker.exists(), 'recovery marker must survive every volatile load'
            self.mailbox = FakeMailbox(boot=self.boot_results.pop(0) if self.boot_results else (1 << 16) | READY)
            self.restarts.append(self.mailbox)
        return SimpleNamespace(stdout='ir: 1 isc_done 1 isc_ena 0 init 1 done 1' if command == ['volatile-load'] else 'IDCODE 0x362d093', stderr='')

    def publish(self, pair, *, mailbox_factory=None, **kwargs):
        with patch('compiler.program_assets.verified_bitstream',return_value=self.bitstream), patch('compiler.program_assets.openfpgaloader_command',return_value=['volatile-load']):
            return publish(*pair,mailbox_factory=mailbox_factory or (lambda: self.mailbox), loader=self.loader,
                           flash_factory=lambda _:self.flash,recovery=self.marker,**kwargs)

    def test_cross_layout_requires_confirmation_without_any_write(self):
        result=self.publish(self.new)
        self.assertTrue(result['requiresColdRestart'])
        self.assertEqual(self.flash.writes,[])
        self.assertEqual(self.mailbox.commands,[BEGIN,RELEASE])
        self.assertFalse(self.marker.exists())

    def test_cold_switch_and_restore_publish_both_assets_without_hot_reload(self):
        for target in (self.new,self.old):
            previous = self.mailbox
            previous.commands.clear()
            result=self.publish(target,allow_cold=True)
            self.assertEqual(result,dict(ok=True,coldRestart=True))
            self.assertEqual(previous.commands,[BEGIN,RELEASE])
            self.assertIsNot(self.mailbox, previous)
            self.assertEqual(self.mailbox.observed, [BUSY, (1 << 16) | READY])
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

    def test_failed_restart_retains_recovery_marker_and_recovers_absent_bridge(self):
        original_loader = self.loader
        def fail(command,**kwargs):
            if command==['volatile-load']:
                self.mailbox = FakeMailbox(absent=True)
                raise OSError('load failed')
            return original_loader(command, **kwargs)
        self.loader=fail
        with self.assertRaisesRegex(OSError,'load failed'):
            self.publish(self.new,allow_cold=True)
        self.assertTrue(self.marker.exists())
        self.assertTrue(self.mailbox.absent)
        self.flash.writes.clear()
        loads = list(self.loads)
        self.assertTrue(self.publish(self.new)['requiresColdRestart'])
        self.assertEqual(self.loads, loads)
        self.assertEqual(self.flash.writes, [])
        self.loader = original_loader
        self.assertEqual(self.publish(self.new,allow_cold=True),dict(ok=True,coldRestart=True))
        self.assertEqual(self.loads.count(['volatile-load']),2)
        self.assertEqual(len(self.restarts),2)
        self.assertEqual(self.restarts[0].commands,[BEGIN,RELEASE])
        self.assertEqual(self.restarts[1].observed,[BUSY,(1 << 16) | READY])
        self.assertFalse(self.marker.exists())
        self.assertEqual(latest(self.fs,FILENAME,'scene'),self.new[0])
        self.assertEqual(latest(self.fs,FONT_FILENAME,'font'),self.new[1])
        self.assertEqual(self.flash.writes,[])

    def test_absent_bridge_recovery_finishes_real_admission(self):
        self.fake_admission.stop()
        self.fake_activity.stop()
        self.fake_raster_activity.stop()
        self.marker.write_text('{}')
        self.mailbox = FakeMailbox(absent=True)
        events = []

        @contextmanager
        def connection():
            with applepie.operation(), self.mailbox as mailbox:
                yield mailbox
            events.append('closed')

        def broker(session, command, **fields):
            events.append(command)
            return {'operation_token': str(uuid4())}

        with (patch('applepie.agent_session', return_value='raster-test'),
              patch('applepie.checkout_for_operation', return_value=nullcontext('raster-test')),
              patch('applepie.session_id', return_value='raster-test'),
              patch('applepie.Path.home', return_value=Path(self.directory.name)),
              patch('applepie.credentials', return_value=nullcontext(
                  ({'lease_token': str(uuid4()), 'sequence': 0}, lambda: None))),
              patch('applepie.request', side_effect=broker)):
            self.assertEqual(self.publish(self.new, allow_cold=True, mailbox_factory=connection),
                             dict(ok=True, coldRestart=True))
        self.assertEqual([e for e in events if e not in ('begin_activity', 'end_activity')], ['begin_operation', 'closed', 'closed', 'finish_operation'])
        self.assertEqual(events.count('begin_activity'), 5)
        self.assertEqual(events.count('end_activity'), 5)
        self.assertFalse(self.marker.exists())
        self.assertFalse(list(Path(self.directory.name).rglob('basys3.lock')))

    def test_recovery_can_repair_incompatible_staged_pair_after_error_boot(self):
        self.marker.write_text('{}')
        self.fs.add(self.new[1],FONT_FILENAME,TYPE_NAMES['font'])
        self.mailbox=FakeMailbox(absent=True)
        self.boot_results=[ERROR,(1 << 16) | READY]
        self.assertTrue(self.publish(self.new,allow_cold=True)['ok'])
        self.assertIn(ERROR,self.restarts[0].observed)
        self.assertEqual(self.restarts[0].commands,[BEGIN,RELEASE])
        self.assertEqual(latest(self.fs,FILENAME,'scene'),self.new[0])
        self.assertFalse(self.marker.exists())

    def test_boot_error_or_stale_generation_retains_marker(self):
        for boot in (ERROR,(2 << 16) | READY):
            self.boot_results=[boot]
            with self.assertRaises(FPGAToolError):
                self.publish(self.new,allow_cold=True)
            self.assertTrue(self.marker.exists())
            self.assertTrue(self.publish(self.new)['requiresColdRestart'])

    def test_absent_bridge_without_pending_recovery_never_loads(self):
        self.mailbox=FakeMailbox(absent=True)
        with self.assertRaisesRegex(FPGAToolError,'no compatible'):
            self.publish(self.new,allow_cold=True)
        self.assertNotIn(['volatile-load'],self.loads)
        self.assertEqual(self.flash.writes,[])
        self.assertFalse(self.marker.exists())

    def test_pending_recovery_requires_verified_bitstream_before_loading(self):
        self.marker.write_text('{}')
        self.mailbox=FakeMailbox(absent=True)
        with patch('compiler.program_assets.verified_bitstream',side_effect=FPGAToolError('bad hash')):
            with self.assertRaisesRegex(FPGAToolError,'bad hash'):
                publish(*self.new,allow_cold=True,mailbox_factory=lambda:self.mailbox,
                        loader=self.loader,flash_factory=lambda _:self.flash,recovery=self.marker)
        self.assertNotIn(['volatile-load'],self.loads)
        self.assertEqual(self.flash.writes,[])
        self.assertTrue(self.marker.exists())

    def interrupt_after_font_publication(self):
        # Reproduce process death after BEGIN and the first named-file update,
        # with a durable marker but no opportunity to run the finally block.
        self.marker.write_text('{}')
        self.mailbox.send(BEGIN)
        self.fs.add(self.new[1], FONT_FILENAME, TYPE_NAMES['font'])
        self.flash.writes.clear()
        self.assertEqual(self.mailbox.status, 0x10007)
        self.assertEqual(latest(self.fs, FILENAME, 'scene'), self.old[0])
        self.assertEqual(latest(self.fs, FONT_FILENAME, 'font'), self.new[1])
        return self.mailbox

    def test_interrupted_publication_recovers_stranded_grant(self):
        stranded = self.interrupt_after_font_publication()
        self.assertTrue(self.publish(self.new)['requiresColdRestart'])
        self.assertEqual(stranded.commands, [BEGIN])
        self.assertEqual(self.flash.writes, [])
        self.assertEqual(self.loads, [])
        self.assertTrue(self.marker.exists())
        self.assertTrue(self.publish(self.new, allow_cold=True)['ok'])
        self.assertEqual(self.flash.ready_checks, [3])
        self.assertEqual(stranded.commands, [BEGIN, RELEASE, BEGIN, RELEASE])
        self.assertEqual(self.loads.count(['volatile-load']), 1)
        self.assertEqual(latest(self.fs, FILENAME, 'scene'), self.new[0])
        self.assertEqual(latest(self.fs, FONT_FILENAME, 'font'), self.new[1])
        self.assertFalse(self.marker.exists())

    def test_grant_arriving_while_waiting_is_recovered(self):
        stranded = self.interrupt_after_font_publication()
        stranded.boot, stranded.status = stranded.status, BUSY | READY
        self.assertTrue(self.publish(self.new, allow_cold=True)['ok'])
        self.assertEqual(stranded.commands, [BEGIN, RELEASE, BEGIN, RELEASE])
        self.assertFalse(self.marker.exists())

    def test_granted_mailbox_without_recovery_marker_is_never_reclaimed(self):
        for authorized in (False, True):
            self.mailbox = FakeMailbox()
            self.mailbox.send(BEGIN)
            with self.assertRaisesRegex(FPGAToolError, 'already granted'):
                self.publish(self.new, allow_cold=authorized)
            self.assertEqual(self.mailbox.commands, [BEGIN])
        self.assertEqual(self.flash.ready_checks, [])
        self.assertEqual(self.flash.writes, [])
        self.assertNotIn(['volatile-load'], self.loads)

    def test_stranded_grant_waits_for_physical_flash_or_fails_closed(self):
        stranded = self.interrupt_after_font_publication()
        self.flash.ready_error = FPGAToolError('QSPI flash did not become ready')
        with self.assertRaisesRegex(FPGAToolError, 'QSPI flash did not become ready'):
            self.publish(self.new, allow_cold=True)
        self.assertEqual(stranded.commands, [BEGIN])
        self.assertEqual(self.flash.writes, [])
        self.assertNotIn(['volatile-load'], self.loads)
        self.assertTrue(self.marker.exists())

    def test_stranded_grant_requires_verified_bitstream_before_release(self):
        stranded = self.interrupt_after_font_publication()
        with patch('compiler.program_assets.verified_bitstream', side_effect=FPGAToolError('bad hash')):
            with self.assertRaisesRegex(FPGAToolError, 'bad hash'):
                publish(*self.new, allow_cold=True, mailbox_factory=lambda: self.mailbox,
                        loader=self.loader, flash_factory=lambda _: self.flash, recovery=self.marker)
        self.assertEqual(stranded.commands, [BEGIN])
        self.assertEqual(self.flash.ready_checks, [])
        self.assertEqual(self.flash.writes, [])
        self.assertTrue(self.marker.exists())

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
