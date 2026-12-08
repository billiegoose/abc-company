import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import applepie
import recovery


class RecoveryTests(unittest.TestCase):
    def test_child_keeps_controller_fence_after_parent_exit(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            child = subprocess.Popen([sys.executable, '-c', '''
import sys, subprocess, os
from pathlib import Path
import applepie
with applepie.controller_fence(Path(sys.argv[1])) as fd:
    p = subprocess.Popen([sys.executable, '-c', 'import sys; sys.stdin.read()'], stdin=sys.stdin, stdout=subprocess.DEVNULL, pass_fds=(fd,))
    print(p.pid, flush=True)
    os._exit(0)
''', tmp], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
            try:
                child.stdout.readline()
                self.assertEqual(child.wait(timeout=5), 0)
                with self.assertRaises(applepie.LeaseError):
                    with applepie.controller_fence(root):
                        self.fail('live child fence was bypassed')
            finally:
                child.stdin.close()
                child.stdout.close()
            import time
            for _ in range(100):
                try:
                    with applepie.controller_fence(root):
                        return
                except applepie.LeaseError:
                    time.sleep(.02)
            self.fail('child fence did not drain')

    def test_full_array_and_register_state_required(self):
        before = bytes(recovery.TOTAL)
        recovery.validate_current(before, before, b'\x00\x02')
        recovery.validate_current(before, before[:recovery.BASE]+bytes([255])*recovery.SIZE, b'\x00\x02')
        for current, regs in [(before[:-1], b'\x00\x02'), (b'\xff'+before[1:], b'\x00\x02'), (before, b'\x01\x02'), (before, b'\x00\x00')]:
            with self.subTest(regs=regs, length=len(current)), self.assertRaises(applepie.LeaseError):
                recovery.validate_current(before, current, regs)

    def test_unrelated_authorization_rejected_before_transport(self):
        with tempfile.TemporaryDirectory() as tmp:
            directory=Path(tmp)
            (directory/'authorization.json').write_text('{}')
            (directory/'backup.bin').write_bytes(b'')
            (directory/'repeat.bin').write_bytes(b'')
            with self.assertRaisesRegex(applepie.LeaseError, 'unrecognized prior authorization'):
                recovery.read_plan(directory)

    def test_wrong_mutation_rejected_before_exchange(self):
        j=object.__new__(recovery.Bridge)
        with patch.object(j,'exchange') as exchange:
            for opcode,payload in [(0x60,b''),(0xd8,b'\x00\x00\x00'),(2,b'\x3f\x00\x00bad!')]:
                with self.assertRaises(applepie.LeaseError):
                    j.mutate(opcode,payload,b'good')
            exchange.assert_not_called()


if __name__=='__main__': unittest.main()
