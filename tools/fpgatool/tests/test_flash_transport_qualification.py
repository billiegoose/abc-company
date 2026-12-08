"""Independent serial wire model for the actual byte engines and diagnostic UART."""
import inspect
import unittest
from unittest.mock import patch
from functools import lru_cache
import pypeline as p
from hardware import SPI, DSPI, QSPI
from hardware.flash_read_diagnostics import report
from hardware.uart_rx import make_uart_rx


class FlashTransportTests(unittest.TestCase):
    def exercise(self, module, width, write=False, reject_wren=False):
        p.sim_reset()
        body = inspect.getclosurevars(module.flash_byte_io).nonlocals['_run_body']
        simulation = inspect.getclosurevars(body).nonlocals['sim_body_fn']
        timers = dict(_BYTE_POWERUP_CYCLES=4, _HALF_PERIOD_CYCLES=2,
                      _STARTUP_PRIME_CYCLES=8, _BYTE_NORMAL_CS_HIGH_CYCLES=2,
                      _BYTE_RECOVERY_CS_HIGH_CYCLES=2, _BYTE_RES_CYCLES=2)
        address = 0x3f0001
        payload = 0xa6
        read_command = {1: 0x03, 2: 0x3b, 4: 0x6b}[width]
        program_command = 0x32 if width == 4 else 0x02
        transactions = []
        quad_program = []
        previous_clock, previous_cs = 0, 1
        bits = []
        dq = 0
        launched = False
        priming = 0
        wel = False
        memory = 0xff if write else payload
        with patch.dict(simulation.__globals__, timers):
            for cycle in range(20000):
                op = 0
                if cycle and out.ready and not launched:
                    op = 2 if write else 1
                    launched = True
                out = p.sim_call(module.flash_byte_io, (dq >> 1) & 1 if width == 1 else dq, op, address, payload)
                clk, cs = int(out.cclk), int(out.cs_n)
                if previous_cs and not cs:
                    bits = []
                if not previous_clock and clk:
                    if cs:
                        priming += 1
                    else:
                        if width == 4 and len(bits) >= 32 and int(''.join(map(str,bits[:8])),2) == 0x32:
                            self.assertFalse(any(getattr(out,f'dq{i}_t') for i in range(4)))
                            quad_program.append(sum(int(getattr(out,f'dq{i}')) << i for i in range(4)))
                        bits.append(int(out.dq0))
                if previous_clock and not clk and not cs:
                    count = len(bits)
                    cmd = int(''.join(map(str,bits[:8])),2) if count >= 8 else -1
                    header = 32 if width == 1 else 40
                    if cmd == read_command and count >= header:
                        n = count - header
                        if n < 8//width:
                            datum = (memory >> (8-width*(n+1))) & ((1<<width)-1)
                            dq = datum << 1 if width == 1 else datum
                            if width == 2:
                                self.assertTrue(out.dq0_t)
                            if width == 4:
                                self.assertTrue(all(getattr(out,f'dq{i}_t') for i in range(4)))
                    elif cmd in (0x05,0x35) and 8 <= count < 16:
                        value = 2 if cmd == 0x35 or wel else 0
                        dq = ((value >> (15-count)) & 1) << 1
                    else:
                        dq = 0
                if not previous_cs and cs:
                    transactions.append(bits[:])
                    if len(bits) >= 8:
                        opcode = int(''.join(map(str,bits[:8])),2)
                        if opcode == 0x06:
                            wel = not reject_wren
                        elif opcode == program_command:
                            self.assertTrue(wel, 'program without accepted WREN')
                            self.assertEqual(len(bits),32+8//width)
                            data = (quad_program[-2] << 4) | quad_program[-1] if width == 4 else int(''.join(map(str,bits[32:])),2)
                            memory &= data
                            wel = False
                if launched and out.done:
                    if reject_wren:
                        self.assertTrue(out.error)
                        self.assertFalse(any(len(b)>=8 and int(''.join(map(str,b[:8])),2)==program_command for b in transactions))
                        self.assertEqual(memory,0xff)
                        return
                    self.assertFalse(out.error)
                    self.assertEqual(out.read_data,payload)
                    self.assertGreaterEqual(priming,8)
                    def decode(bits): return int(''.join(map(str,bits[:8])),2)
                    reads = [b for b in transactions if len(b)>=8 and decode(b)==read_command]
                    self.assertEqual(len(reads),1)
                    self.assertEqual(len(reads[0]),(32 if width==1 else 40)+8//width)
                    self.assertEqual(int(''.join(map(str,reads[0][8:32])),2),address)
                    if width == 2: self.assertTrue(out.dspi_activity)
                    if width == 4:
                        self.assertTrue(out.quad_activity)
                        self.assertTrue(out.quad_enabled)
                    if write:
                        programs = [b for b in transactions if len(b)>=8 and decode(b)==program_command]
                        self.assertEqual(len(programs),1)
                        self.assertEqual(len(programs[0]),32+8//width)
                        self.assertEqual(int(''.join(map(str,programs[0][8:32])),2),address)
                        if width==1: self.assertEqual(int(''.join(map(str,programs[0][32:])),2),payload)
                        if width==4:
                            self.assertTrue(out.quad_write_activity)
                            self.assertEqual(quad_program,[payload >> 4, payload & 15])
                    else:
                        self.assertFalse(any(len(b)>=8 and decode(b) in (0x02,0x32,0xd8,0x01) for b in transactions))
                    return
                previous_clock, previous_cs = clk, cs
        self.fail('byte engine did not complete')

    def test_spi_read(self): self.exercise(SPI,1)
    def test_dspi_read(self): self.exercise(DSPI,2)
    def test_qspi_read(self): self.exercise(QSPI,4)
    def test_spi_write(self): self.exercise(SPI,1,True)
    def test_qspi_write(self): self.exercise(QSPI,4,True)
    def test_qspi_rejected_wren(self): self.exercise(QSPI,4,True,True)


class FlashDiagnosticTests(unittest.TestCase):
    def test_snapshot_serial_frame(self):
        p.sim_reset()
        p.make_uint_t = lru_cache(maxsize=None)(p.make_uint_t)
        receiver = make_uart_rx(100.0)
        result = []
        request = [1]*868 + [0]*868 + [((82>>i)&1) for i in range(8) for _ in range(868)] + [1]*100000
        for i, rx in enumerate(request):
            tx = p.sim_call(report,rx,0,0x19,0x1234,84,72,69,32,84)
            decoded = p.sim_call(receiver,tx)
            if decoded.valid: result.append(int(decoded.data))
            if len(result)==10: break
        self.assertEqual(bytes(result),b'F\x19\x34\x12THE T\n')
