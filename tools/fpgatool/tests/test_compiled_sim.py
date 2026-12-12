import queue
import socket
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from simulation.compiled import cache_key, driver_source, read_stream


class CompiledSimTests(unittest.TestCase):
    def test_native_monitor_stops_on_reserve_exhaustion(self):
        import sys,time
        from bounded_podman import monitor_bounded_command
        with tempfile.TemporaryDirectory() as tmp:
            checks=[]
            def check():
                checks.append(1)
                if len(checks)>1:raise ValueError('reserve exhausted')
            start=time.monotonic()
            with self.assertRaisesRegex(ValueError,'reserve exhausted'):
                monitor_bounded_command([sys.executable,'-c','import time; time.sleep(60)'],Path(tmp)/'log',check,seconds=20,process_group=True)
            self.assertLess(time.monotonic()-start,5)

    def test_native_monitor_interrupts_process_group(self):
        import sys
        from bounded_podman import monitor_bounded_command
        with tempfile.TemporaryDirectory() as tmp:
            def check():raise KeyboardInterrupt
            with self.assertRaises(KeyboardInterrupt):
                monitor_bounded_command([sys.executable,'-c','import time; time.sleep(60)'],Path(tmp)/'log',check,seconds=20,process_group=True)

    def test_direct_compilation_and_capture_require_admission(self):
        from simulation import compiled
        with self.assertRaises(TypeError):compiled.build(None)
        with self.assertRaises(TypeError):compiled.launch(None,None,None)

    def test_ppm_reader_handles_fragmented_frames_and_eof(self):
        reader, writer = socket.socketpair()
        frames = queue.Queue()
        worker = threading.Thread(target=read_stream, args=(reader, frames))
        worker.start()
        ppm = b'P6\n2 1\n255\n\x00\x00\x00\xff\x80\x40'
        for byte in ppm * 2:
            writer.sendall(bytes([byte]))
        writer.close()
        for _ in range(2):
            frame, received = frames.get(timeout=2)
            self.assertEqual((frame.width, frame.height), (2, 1))
            self.assertEqual(frame.pixel(1, 0), (255, 128, 64))
            self.assertEqual(received, ppm)
        self.assertIsInstance(frames.get(timeout=2), EOFError)
        worker.join(2)
        reader.close()
        self.assertFalse(worker.is_alive())

    def test_cache_binds_native_inputs_not_export_location(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            a, b = root/'first', root/'second'
            for path in (a,b):
                path.mkdir()
                (path/'top.v').write_text('same HDL')
                (path/'inputs.json').write_text('same immutable inputs')
            monitor = root/'monitor.cpp'
            monitor.write_text('monitor')
            key = cache_key(a, 'driver', 'v1', monitor)
            self.assertEqual(key, cache_key(b, 'driver', 'v1', monitor))
            self.assertNotEqual(key, cache_key(a, 'different driver', 'v1', monitor))
            self.assertNotEqual(key, cache_key(a, 'driver', 'v2', monitor))
            (a/'top.v').write_text('changed HDL')
            self.assertNotEqual(key, cache_key(a, 'driver', 'v1', monitor))
            monitor.write_text('changed monitor')
            self.assertNotEqual(key, cache_key(b, 'driver', 'v1', monitor))

    def test_non_vga_and_multiple_clock_designs_are_rejected(self):
        with self.assertRaisesRegex(ValueError, 'VGA_R0'):
            driver_source('module top(clk_100p0); input clk_100p0; endmodule')
        with self.assertRaisesRegex(ValueError, 'one input clock'):
            driver_source('module top(clk_100p0, clk_25p0); input clk_100p0; input clk_25p0; endmodule')
