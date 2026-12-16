"""Exercise the write demos against a software-only flash byte interface."""
import unittest
from unittest.mock import patch

import pypeline as p
import flash_spi_write
import flash_qspi_write
from hardware import SPI, QSPI


BASE = 0x3f0000


class FlashWriteDemoTests(unittest.TestCase):
    def exercise(self, demo, transport, record, failure=None):
        p.sim_reset()
        memory = dict(enumerate(record, BASE))
        memory[BASE - 1] = 0x42
        memory[BASE + 0xffff] = 0x12
        pending = None
        operations = []
        quad = transport is QSPI

        def fake_flash(dq, op, address, write_data, *args):
            nonlocal pending
            ready, done, error, data = 1, 0, 0, 0
            if pending is not None:
                self.assertEqual(int(op), transport.FLASH_OP_NONE)
                operation, target, value = pending
                pending = None
                done = 1
                if operation == transport.FLASH_OP_READ:
                    data = memory.get(target, 255)
                elif operation == transport.FLASH_OP_ERASE_BLOCK:
                    error = int(failure == 'erase')
                    if not error:
                        for key in list(memory):
                            if BASE <= key < BASE + 0x10000:
                                del memory[key]
                elif operation == transport.FLASH_OP_PROGRAM:
                    # Model the generic byte interface's verified completion:
                    # a program/readback mismatch is returned as an error.
                    error = int(failure == 'verify' and target == BASE + 1)
                    memory[target] = memory.get(target, 255) & value
                else:
                    self.fail('unexpected flash operation')
            elif int(op) != transport.FLASH_OP_NONE:
                pending = (int(op), int(address), int(write_data))
                operations.append(pending)
                ready = 0
            values = dict(cclk=0, cs_n=1, dq0=0, dq2=1, dq3=1,
                          read_data=data, ready=ready, busy=not ready,
                          done=done, error=error)
            if quad:
                values.update(dq0_t=1, dq1=1, dq1_t=1, dq2_t=1, dq3_t=1,
                              quad_enabled=1, quad_activity=0, quad_write_activity=0)
            return transport.qspi_flash_byte_io_t(**values)

        def tick(save=0, value=0):
            dq = p.uint4_t(0) if quad else p.uint1_t(0)
            return p.sim_call(demo.persistent_bcd_store, dq,
                              p.uint1_t(save), p.uint16_t(value))

        def wait_for_idle():
            for _ in range(100):
                result = tick()
                if not result.busy:
                    return result
            self.fail('store did not become idle')

        reads = [(transport.FLASH_OP_READ, BASE + i, 0) for i in range(4)]
        with patch.object(transport, 'flash_byte_io', side_effect=fake_flash):
            boot = wait_for_idle()
            valid = record == bytes([0xa5, 0x12, 0x34, 0xd9])
            self.assertEqual(int(boot.valid), int(valid))
            self.assertEqual(int(boot.value_bcd), 0x1234 if valid else 0)
            self.assertEqual(operations, reads)
            for _ in range(10):
                self.assertFalse(tick().busy)
            self.assertEqual(operations, reads, 'idle must not erase or program')

            self.assertTrue(tick(save=1, value=0x5678).busy)
            # Changing the input during a transaction must not change the record.
            self.assertTrue(tick(value=0x9999).busy)
            saved = wait_for_idle()
            self.assertTrue(saved.save_done)
            self.assertEqual(int(saved.save_error), int(failure is not None))
            expected = bytes([0xa5, 0x56, 0x78, 0xd1])
            writes = [(transport.FLASH_OP_ERASE_BLOCK, BASE, 0)]
            if failure != 'erase':
                count = 2 if failure == 'verify' else 4
                writes += [(transport.FLASH_OP_PROGRAM, BASE + i, expected[i])
                           for i in range(count)]
            self.assertEqual(operations, reads + writes)
            self.assertEqual(memory[BASE - 1], 0x42)
            if failure is None:
                self.assertEqual(bytes(memory[BASE + i] for i in range(4)), expected)
                self.assertNotIn(BASE + 0xffff, memory)
                self.assertTrue(saved.valid)
                self.assertEqual(int(saved.value_bcd), 0x5678)
            else:
                self.assertEqual(int(saved.value_bcd), int(boot.value_bcd))
                self.assertEqual(int(saved.valid), int(boot.valid))
            idle = tick()
            self.assertFalse(idle.save_done)
            self.assertEqual(int(idle.save_error), int(failure is not None))
            self.assertEqual(operations, reads + writes, 'no automatic retry')

            if failure is None:
                # Reconfiguration resets the controller, not the flash contents.
                p.sim_reset()
                operations.clear()
                rebooted = wait_for_idle()
                self.assertTrue(rebooted.valid)
                self.assertEqual(int(rebooted.value_bcd), 0x5678)
                self.assertEqual(operations, reads, 'reboot must not rewrite the record')

    def test_qualification_stimulus_is_exact_idle_and_one_shot(self):
        import flash_write_qualification_stimulus as stimulus
        def send(data, ready=1):
            return [int(p.sim_call(stimulus.accept_byte, p.uint8_t(b),
                                   p.uint1_t(1), p.uint1_t(ready))) for b in data]
        p.sim_reset()
        self.assertFalse(any(send(b"RQU14SAVE!Q14SAVEX")))
        self.assertFalse(any(send(b"Q14SAVE!", ready=0)))
        self.assertFalse(any(send(b"Q14")))
        self.assertFalse(any(send(b"S", ready=0)))
        self.assertFalse(any(send(b"AVE!")))
        self.assertEqual(send(b"Q14SAVE!"), [0]*7+[1])
        self.assertFalse(any(send(b"Q14SAVE!")))
        p.sim_reset()
        self.assertEqual(send(b"Q14SAVE!"), [0]*7+[1])

    def test_boot_save_and_error_paths(self):
        valid = bytes([0xa5, 0x12, 0x34, 0xd9])
        for demo, transport in ((flash_spi_write, SPI), (flash_qspi_write, QSPI)):
            for record, failure in ((valid, None), (b'\xff' * 4, None),
                                    (bytes([0xa5, 0x12, 0x34, 0]), None),
                                    (bytes([0xa5, 0x1a, 0x34, 0xd1]), None),
                                    (valid, 'erase'), (valid, 'verify')):
                with self.subTest(demo=demo.__name__, record=record.hex(), failure=failure):
                    self.exercise(demo, transport, record, failure)
