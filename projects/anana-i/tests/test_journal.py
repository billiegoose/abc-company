"""Committed, bounded native and emitted HDL MFS1 conformance gate."""
import os
import hashlib
import json
from pathlib import Path
import signal
import subprocess
import sys
import unittest


class JournalTests(unittest.TestCase):
    def test_recorded_source_identities(self):
        here=Path(__file__).resolve().parent
        root=here.parents[2]
        evidence=json.loads((here/'journal-validation.json').read_text())
        for name, digest in evidence['sources'].items():
            with self.subTest(source=name):
                self.assertEqual(hashlib.sha256((root/name).read_bytes()).hexdigest(),digest)

    def test_schedule_ceiling(self):
        limits=json.loads((Path(__file__).resolve().parents[1]/'abi/v2/abi.json').read_text())['limits']
        slots=limits['journal_slots']
        # P protected rows mark at least P directly classified rows D.
        # Pair comparisons = (P + N - D)*N, never more than N**2.
        for protected in range(slots+1):
            self.assertLessEqual((protected+slots-protected)*slots,slots**2)
        mount=1024*1722+slots*60+slots**2+10*slots+32
        chunks=0x1b0000//64
        resolve=(slots-1)*chunks*(2*1720+8)+chunks*(1720+728)+30000
        self.assertLess(mount,limits['index_cycles'])
        self.assertLess(resolve,limits['resolve_cycles'])

    def test_native_and_hdl(self):
        self.worker()

    def record(self):
        self.worker(record=True)

    def worker(self, record=False):
        command=[sys.executable,str(Path(__file__).with_name('journal_regression.py'))]
        if record: command.append('--record')
        with subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,start_new_session=True) as process:
            try:
                transcript,_=process.communicate(timeout=6800)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL)
                process.communicate()
                self.fail('journal regression exceeded 6800s watchdog')
        # The successful evidence may exceed the diagnostic tail length.
        if record:
            for line in transcript.splitlines():
                if line.startswith('JOURNAL_EVIDENCE '): print(line,flush=True)
        print(transcript[-12000:],flush=True)
        self.assertEqual(process.returncode,0,transcript[-12000:])
        self.assertIn('JOURNAL HDL PASS',transcript)
