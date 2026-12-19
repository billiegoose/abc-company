"""Pinned independent-clock resident transport checks."""
import sys
import unittest
from pathlib import Path
from anana_i.jtag import framing as wire


class FramingTests(unittest.TestCase):
    def test_source_inventory(self):
        from jtag_sources import verify
        self.assertGreater(verify(),40)

    def test_golden(self):
        self.assertEqual(wire.command(wire.STATUS, 0x12345678).hex(),
                         '414e4a3101000000'+'00'*16+'0000000078563412'+'00'*128)
        self.assertIsNone(wire.decode(wire.POLL))
        body=bytes(range(128))
        self.assertEqual(wire.command(wire.SUBMIT,0x01020304,9,101,request=body),
                         bytes.fromhex('414e4a3102000000090000000000000065000000000000000000000004030201')+body)
        self.assertEqual(wire.command(wire.PAGE,8,9,101,offset=128),
                         bytes.fromhex('414e4a3105000000090000000000000065000000000000008000000008000000')+bytes(128))
        reply=bytes.fromhex('414e4a3105000000090000000000000065000000000000008000030008000000')+b'ABC'+bytes(125)
        self.assertEqual(wire.decode(reply),wire.Reply(wire.PAGE,wire.OK,9,101,128,8,b'ABC'))

    def test_port_and_minimal_source_closure(self):
        from dataclasses import replace
        from anana_i.jtag import validate_jtag_port
        from filesystem_config import TOPOLOGY
        self.assertEqual(validate_jtag_port(TOPOLOGY,((4,),)),1)
        invalid=[replace(TOPOLOGY,ports=(TOPOLOGY.ports[0],replace(TOPOLOGY.ports[1],trusted=True))),
                 replace(TOPOLOGY,sources=(TOPOLOGY.sources[0],replace(TOPOLOGY.sources[1],application=2),TOPOLOGY.sources[2])),
                 replace(TOPOLOGY,sources=(TOPOLOGY.sources[0],replace(TOPOLOGY.sources[1],application=20),TOPOLOGY.sources[2]))]
        for topology in invalid:
            with self.assertRaises(ValueError): validate_jtag_port(topology)
        with self.assertRaises(ValueError): validate_jtag_port(TOPOLOGY,((3,),))
        import re
        root=Path(__file__).resolve().parents[3]
        closure=(root/'nix/machines/anana-core/_inputs.nix').read_text()
        sources=re.findall(r'"([^"]+\.py)"',closure)
        self.assertIn('projects/anana-i/anana_core.py',sources)
        self.assertGreater(len(sources),10)
        for path in sources:
            content=(root/path).read_text()
            self.assertNotIn('BSCANE2',content,path)
            self.assertNotIn('anana_i.jtag',content,path)

    def test_decoder_rejects_noncanonical_cells(self):
        raw=bytearray(wire.HEADER.pack(wire.MAGIC,wire.STATUS,0,0,0,101,0,12,5)+bytes(128))
        self.assertEqual(wire.decode(raw).domain,101)
        for offset,value in ((6,1),(159,1),(26,129),(40,4),(41,4)):
            bad=raw.copy(); bad[offset]=value
            with self.assertRaises(ValueError): wire.decode(bad)
        with self.assertRaises(ValueError): wire.decode(raw[:-1])


class JtagHDLTests(unittest.TestCase):
    def worker(self, *args, timeout=600, seed=None):
        import os, signal, subprocess
        command=[sys.executable,str(Path(__file__).with_name('jtag_regression.py')),*args]
        env = dict(os.environ)
        if seed is not None:
            env['PYTHONHASHSEED'] = str(seed)
        with subprocess.Popen(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,start_new_session=True,env=env) as process:
            try:
                transcript,_=process.communicate(timeout=timeout)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL); process.communicate()
                self.fail('resident JTAG qualification watchdog')
        print(transcript[-12000:],flush=True)
        self.assertEqual(process.returncode,0,transcript[-12000:])

    def test_independent_clocks(self): self.worker()
    # Two fresh processes/output directories, deliberately different hash seeds.
    def test_actual_fabric(self): self.worker('--integrated',timeout=7100,seed=1)
    def test_integrated_reproducibility(self): self.worker('--integrated','--elaborate-only',timeout=900,seed=0)
    def test_minimal_elaboration(self): self.worker('--minimal')
    def record_minimal(self): self.worker('--minimal','--record')
    def record(self): self.worker('--record')
    def record_integrated(self): self.worker('--integrated','--record',timeout=7100)
