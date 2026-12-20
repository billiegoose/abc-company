"""CLI subprocess and admitted USER2 transport tests; no physical resources."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[3]
FIXTURE = Path(__file__).with_name('fixtures')/'anana_cli_sim.py'
CURRENT = bytes(range(256))*34+b'\x00\xff\r\n'
OLD = b'old\x00\xff\n'


def digest(data):
    return hashlib.blake2s(data, digest_size=16).hexdigest()


class AnanaCliTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.attempt = 0

    def invoke(self, *args, mode='normal', success=True, clean=True):
        self.attempt += 1
        root = self.directory/str(self.attempt)
        root.mkdir()
        trace = root/'trace.json'
        p = subprocess.run([sys.executable, '-B', str(FIXTURE), mode, str(trace), *map(str,args)],
                           capture_output=True, timeout=20)
        if success:
            self.assertEqual(p.returncode, 0, p.stderr.decode(errors='replace'))
            self.assertEqual(p.stderr, b'')
        else:
            self.assertNotEqual(p.returncode, 0, p.stdout)
            self.assertTrue(p.stderr)
            self.assertNotIn(b'Traceback', p.stderr)
            self.assertEqual(p.stdout, b'')
        self.report = json.loads(trace.read_text())
        self.trace = self.report['trace']
        if clean:
            self.assertFalse(self.report['lock'])
            if ['usb','open'] in self.trace:
                self.assertEqual(self.trace[0], ['broker','begin_operation'])
                self.assertEqual(self.trace[-2:], [['usb','close'], ['broker','finish_operation']])
                self.assertEqual([t for t in self.trace if t[0]=='tap'], [['tap','reset'],['tap','USER2']])
                self.assertEqual(self.report['state'], 0)
        return p

    def test_public_help_and_invalid_arguments_before_admission(self):
        for args in (('--help',), ('files','--help'), ('files','list','--help'), ('files','history','--help'),
                     ('files','read','--help'), ('capabilities','--help'), ('status','--help')):
            p = subprocess.run([str(ROOT/'fpga'),'anana',*args], capture_output=True, timeout=10)
            self.assertEqual(p.returncode,0,p.stderr)
            self.assertIn(b'usage:',p.stdout)
        for args in (('files','read','123'), ('files','read','0'*32), ('files','read','g'*32),
                     ('files','history','é'*17,'--json'), ('files','list','--name','a'*33,'--json'),
                     ('files','read',digest(CURRENT),'--name','a'*33), ('--timeout','0','status'),
                     ('files','list'), ('capabilities',), ('--ftdi-serial','x/2','status')):
            with self.subTest(args=args):
                self.invoke(*args, success=False)
                self.assertEqual(self.trace, [])

    def test_deterministic_current_history_and_paginated_rows(self):
        first = self.invoke('files','list','--json').stdout
        self.assertEqual(first, self.invoke('files','list','--json').stdout)
        rows = json.loads(first)
        self.assertEqual([r['name'] for r in rows], ['empty','f','pages','é'])
        self.assertEqual(rows[1],dict(name='f',hash=digest(CURRENT),size=len(CURRENT),address=0x251000,type=1,status='active'))
        rows = json.loads(self.invoke('files','history','f','--json').stdout)
        self.assertEqual([(r['hash'],r['status']) for r in rows], [(digest(OLD),'superseded'),(digest(CURRENT),'active')])
        rows = json.loads(self.invoke('files','history','pages','--json').stdout)
        self.assertEqual(len(rows),102)
        self.assertEqual([r['status'] for r in rows], ['superseded']*101+['active'])
        self.assertEqual([t[3:] for t in self.trace if t[:2]==['request',4]], [[0,100],[100,100]])
        self.assertEqual(json.loads(self.invoke('files','list','--name','f','--json').stdout), [json.loads(first)[1]])

    def test_read_current_superseded_empty_and_output(self):
        for data, name in ((CURRENT,'f'),(OLD,'f'),(b'','empty')):
            self.assertEqual(self.invoke('files','read',digest(data)).stdout,data)
            reads = [t[3:] for t in self.trace if t[:2]==['request',1]]
            self.assertEqual(reads, [[i,min(8191,len(data)-i)] for i in range(0,max(1,len(data)),8191)])
            output = self.directory/'result.bin'
            output.write_bytes(b'previous')
            self.assertEqual(self.invoke('files','read',digest(data),'--name',name,'--output',output).stdout,b'')
            self.assertEqual(output.read_bytes(),data)
        self.assertEqual(list(self.directory.glob('.anana-*')),[])

    def test_inspection_and_status(self):
        self.assertEqual(json.loads(self.invoke('status').stdout), dict(domain=1,sequence=0,state=0,mounted=True,framing_fault=False,first_fault=0))
        first = self.invoke('capabilities','--json').stdout
        self.assertEqual(first,self.invoke('capabilities','--json').stdout)
        self.assertTrue(json.loads(first)['grants'])
        self.assertIn(b'@inspection',self.invoke('capabilities','--json','--all',mode='all').stdout)
        self.assertIn(b'DENIED',self.invoke('capabilities','--json','--all',success=False).stderr)

    def test_denials_missing_and_ambiguous(self):
        for args, mode, error in (
            (('files','history','alias','--json'),'normal',b'DENIED'),
            (('files','list','--name','alias','--json'),'normal',b'DENIED'),
            (('files','read',digest(CURRENT),'--name','alias'),'normal',b'DENIED'),
            (('files','read',digest(CURRENT),'--name','f'),'missing',b'NOT_FOUND'),
            (('files','read',digest(b''),'--name','empty'),'no_read',b'DENIED'),
            (('files','read',digest(CURRENT)),'ambiguous',b'unambiguous'),
        ):
            self.assertIn(error,self.invoke(*args,mode=mode,success=False).stderr)
        self.assertEqual(self.invoke('files','read',digest(CURRENT),'--name','alias',mode='ambiguous').stdout,CURRENT)

    def test_failed_reads_never_publish_even_existing_output(self):
        for mode in ('digest_mismatch','wrong_terminal','short_page','wrong_page_offset','timeout','close_failure'):
            for output in (None,self.directory/'previous.bin'):
                args = ['--timeout','1','files','read',digest(CURRENT),'--name','f']
                if output:
                    output.write_bytes(b'previous')
                    args += ['--output',str(output)]
                with self.subTest(mode=mode,output=output):
                    self.invoke(*args, mode=mode, success=False, clean=mode!='close_failure')
                    if output:
                        self.assertEqual(output.read_bytes(),b'previous')
                    if mode == 'timeout':
                        self.assertTrue(any(t[:2] == ['command',7] for t in self.trace))
                    if mode == 'close_failure':
                        self.assertTrue(self.report['lock'])
                        self.assertNotIn(['broker','finish_operation'],self.trace)
        self.assertEqual(list(self.directory.glob('.anana-*')),[])

    def test_unconfirmed_disconnect_retains_broker_interlock(self):
        self.invoke('--timeout','1','files','read',digest(OLD),'--name','f',
                    mode='stuck_disconnect',success=False,clean=False)
        self.assertTrue(self.report['lock'])
        self.assertTrue(self.report['state'])
        self.assertIn(['usb','close'], self.trace)
        self.assertNotIn(['broker','finish_operation'],self.trace)
        self.assertTrue(any(t[:2] == ['command',7] for t in self.trace))

    def test_pinned_pyftdi_lsb_first_conversion(self):
        from pyftdi.bits import BitSequence
        raw = bytes(range(160))
        bits = BitSequence(int.from_bytes(raw,'little'),length=1280)
        self.assertEqual(len(bits),1280)
        self.assertEqual(list(bits[8:16]),[1,0,0,0,0,0,0,0])
        self.assertEqual(int(bits).to_bytes(160,'little'),raw)

    def test_retained_generation_lost_ack_and_exclusive_admission(self):
        for mode in ('retained','lost'):
            self.assertEqual(self.invoke('files','read',digest(OLD),'--name','f',mode=mode).stdout,OLD)
            self.assertEqual(len([t for t in self.trace if t[:2]==['request',2]]),1)
            if mode == 'retained':
                self.assertIn(['command',7,7,0],self.trace)
                self.assertIn(['command',2,8,0],self.trace)
        for mode in ('no_lease','lease_denied','contended'):
            self.invoke('status',mode=mode,success=False,clean=mode!='contended')
            self.assertFalse(any(t[0] in ('tap','usb','command') for t in self.trace))
        self.invoke('files','list','--json',mode='wrong_firmware',success=False)
        self.assertFalse(any(t[0]=='request' for t in self.trace))


if __name__ == '__main__':
    unittest.main()
