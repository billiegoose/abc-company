import argparse
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fpgatool
import targets
from vivado_backend import (
    COVERAGE, PHASES, Guest, acceptance, phase_records, stage_rtl, timing_evidence,
)


class VivadoBackendTests(unittest.TestCase):
    def setUp(self):
        self.timing = 'routed\t1\nmax\t2.0\nmin\t0.01\n'
        self.coverage = ''.join(f'{i}. checking {name} (0)\n'
                                for i, name in enumerate(COVERAGE, 1))

    def test_setup_and_hold_are_independent_and_fail_closed(self):
        evidence = timing_evidence(self.timing, self.coverage)
        self.assertEqual(evidence['slack_ns'], {'setup': 2.0, 'hold': 0.01})
        for report, reason in (
            (self.timing.replace('2.0', '-0.01'), 'setup failure'),
            (self.timing.replace('0.01', '-0.01'), 'hold failure'),
            (self.timing.replace('0.01', 'nan'), 'hold failure'),
            (self.timing.replace('routed\t1', 'routed\t0'), 'routing incomplete'),
            (self.timing.split('min')[0], 'incomplete'),
            (self.timing + 'min\t0.01\n', 'incomplete'),
        ):
            with self.subTest(report=report), self.assertRaisesRegex(ValueError, reason):
                timing_evidence(report, self.coverage)

    def test_missing_or_nonzero_internal_coverage_fails(self):
        for coverage in (
            self.coverage.replace('checking no_clock', 'checking unknown'),
            self.coverage.replace('unconstrained_internal_endpoints (0)', 'unconstrained_internal_endpoints (1)'),
        ):
            with self.subTest(coverage=coverage), self.assertRaisesRegex(ValueError, 'coverage'):
                timing_evidence(self.timing, coverage)
        timing_evidence(self.timing, self.coverage.replace('no_output_delay (0)', 'no_output_delay (28)'))

    def test_phase_failure_is_visible(self):
        rows = phase_records('synthesize\t0\t50\nconstraints\t1\t10\n')
        self.assertEqual([(row['name'], row['status']) for row in rows],
                         [(PHASES[0], 'passed'), (PHASES[1], 'failed')])
        with self.assertRaisesRegex(ValueError, 'invalid'):
            phase_records('route\t0\t50\n')

    def test_blink_backend_selection_requires_admission(self):
        args = argparse.Namespace(target='fpgatool/blink', board='basys3', backend='vivado')
        with patch('storage_policy.build_reservation', side_effect=ValueError('missing lease')) as admission:
            with self.assertRaisesRegex(fpgatool.FPGAToolError, 'missing lease'):
                targets.build_target(fpgatool, args)
            admission.assert_called_once()
        with patch('targets.reserve_attempt', side_effect=ValueError('existing dispatch')):
            args.backend = None
            with self.assertRaisesRegex(fpgatool.FPGAToolError, 'existing dispatch'):
                targets.build_target(fpgatool, args)

    def test_only_pinned_vhdl_inputs_are_staged(self):
        with tempfile.TemporaryDirectory() as directory:
            build = Path(directory)
            root = build/'pipelinec'
            (root/'top').mkdir(parents=True)
            for name in ('pack.pkg.vhd', 'top/top.vhd', 'child.vhd', 'unlisted.vhd'):
                (root/name).write_text(name)
            (root/'clocks.py').write_text('ctx.addClock("clk_100p0", 100.0)')
            (root/'top/top_yosys.ys').write_text(
                'ghdl --std=08 -frelaxed /workspace/pipelinec/pack.pkg.vhd '
                '/workspace/pipelinec/top/top.vhd /workspace/pipelinec/child.vhd -e top\n'
                'synth_xilinx -top top\nwrite_json top.json\n')
            staged = stage_rtl(build, '/workspace/pipelinec')
            self.assertEqual([path.read_text() for path in sorted(staged.glob('hdl-*.vhd'))],
                             ['pack.pkg.vhd', 'child.vhd', 'top/top.vhd'])

    def test_guest_command_uses_fixed_local_endpoint_and_bounded_batch(self):
        guest = Guest(None, Path('/host workspace/attempt'))
        with patch.object(guest, 'run') as run:
            guest.batch('implement')
        argv, log = run.call_args.args
        self.assertIn('-oStrictHostKeyChecking=yes', argv)
        self.assertEqual(argv[-2], 'vivado@127.0.0.1')
        self.assertIn('cd /dev/shm/abc-attempt', argv[-1])
        self.assertIn('timeout -k 10 600', argv[-1])
        self.assertNotIn('/host workspace', argv[-1])
        self.assertEqual(log.name, 'implement-ssh.log')

    def test_native_bitstream_requires_part_field_and_device_id(self):
        header = b'b\x00\x0c7a35tcpg236\x00'
        payload = bytes.fromhex('aa995566 30018001 0362d093')
        with tempfile.TemporaryDirectory() as directory:
            bit = Path(directory)/'blink.bit'
            bit.write_bytes(header + payload)
            acceptance.check_device(bit, 'xc7a35tcpg236-1', vivado=True)
            for invalid in (header + payload[:-1], b'wrong-part' + payload):
                bit.write_bytes(invalid)
                with self.assertRaisesRegex(ValueError, 'device identity mismatch'):
                    acceptance.check_device(bit, 'xc7a35tcpg236-1', vivado=True)
