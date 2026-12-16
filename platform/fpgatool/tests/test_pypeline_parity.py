"""Regression checks for parity artifact acceptance and supervised builds."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from bounded_podman import BoundedWorkspace, monitor_bounded_command, run_bounded
from build_manifest import file_identity
import fpgatool
from implementation import acceptance
from pypeline_parity import MIX, TAG, compiler_root
from qualification import QualificationError, parity_evidence
from nix_targets import discover
from targets import source_scope
from vivado_backend import monitor_command


class OpenXC7ParityTests(unittest.TestCase):
    def test_routed_pad_swap_is_rejected_even_with_correct_loc(self):
        board = (fpgatool.ROOT.parent.parent / 'hardware/boards/basys3/pins.xdc').read_text()
        pins = acceptance.indicator_pin_map(board)
        top = {'cells': {}, 'ports': {}}
        rows = ['pin,site']
        for index, (port, pin) in enumerate(pins.items()):
            site = f'IOB_X0Y{index}'
            rows.append(f'{pin},{site}')
            top['ports'][port] = {'direction': 'input' if port == 'clk_100p0' else 'output', 'bits': [index]}
            top['cells'][port] = {'type': 'PAD', 'connections': {'PAD': [index]},
                                  'attributes': {'LOC': pin, 'IOSTANDARD': 'LVCMOS33',
                                                 'NEXTPNR_BEL': site+'/IOB33S.PAD'}}
        package = '\n'.join(rows)
        self.assertEqual(acceptance.check_indicator_pads(top, board, package), pins)
        ld0 = top['cells']['LD0']['attributes']
        ld1 = top['cells']['LD1']['attributes']
        ld0['NEXTPNR_BEL'], ld1['NEXTPNR_BEL'] = ld1['NEXTPNR_BEL'], ld0['NEXTPNR_BEL']
        with self.assertRaisesRegex(acceptance.TimingError, 'LD[01].*routed'):
            acceptance.check_indicator_pads(top, board, package)

    def test_rtl_phase_checks_headroom_and_removes_container_on_lease_loss(self):
        reservation = Mock()
        scratch = BoundedWorkspace(Path('/build/attempt'), 'abc-openxc7-attempt-verify-rtl')
        log = scratch.host_dir/'verify-rtl.log'
        with (patch('bounded_podman.check_guest_space') as guest_space,
              patch('bounded_podman.machine', return_value=Mock(stdout='Avail\n40000000000\n')),
              patch.object(scratch, 'session'),
              patch.object(scratch, 'collect') as collect,
              patch('bounded_podman.monitor_bounded_command') as monitor,
              patch('bounded_podman.remove_container') as remove,
              patch('bounded_podman.check_storage') as storage):
            storage.side_effect = [ValueError('insufficient headroom')]
            with self.assertRaisesRegex(ValueError, 'headroom'):
                run_bounded(['podman'], log, scratch, 'abc-openxc7-attempt-verify-rtl',
                            reservation, ('backing-disk',), seconds=10)
            guest_space.assert_not_called()
            monitor.assert_not_called()
            remove.assert_not_called()

            guest_space.side_effect = ValueError('guest full')
            storage.side_effect = None
            with self.assertRaisesRegex(ValueError, 'guest full'):
                run_bounded(['podman'], log, scratch, 'abc-openxc7-attempt-verify-rtl',
                            reservation, ('backing-disk',), seconds=10)
            monitor.assert_not_called()
            guest_space.side_effect = None

            def supervise(argv, log, check, *, seconds):
                check()
                check()

            monitor.side_effect = supervise
            storage.side_effect = [None, None, ValueError('lease changed')]
            with self.assertRaisesRegex(ValueError, 'lease changed'):
                run_bounded(['podman'], log, scratch, 'abc-openxc7-attempt-verify-rtl',
                            reservation, ('backing-disk',), seconds=10)
            self.assertEqual([call.args[1] for call in storage.call_args_list], [0]*5)
            collect.assert_not_called()
            remove.assert_called_once_with('abc-openxc7-attempt-verify-rtl')

    def test_console_burst_cannot_exceed_byte_budget(self):
        with tempfile.TemporaryDirectory() as temp:
            log = Path(temp)/'console.log'
            writer = [sys.executable, '-c', "import os; os.write(1, b'x' * (40 * 1024**2))"]
            limit = 32*1024**2
            with self.assertRaisesRegex(ValueError, 'console exceeded'):
                monitor_bounded_command(writer, log, lambda: None, seconds=10, log_limit=limit)
            self.assertEqual(log.stat().st_size, limit)

    def test_monitor_checks_again_while_client_is_writing(self):
        with (tempfile.TemporaryDirectory() as temp,
              patch('vivado_backend.subprocess.Popen') as launch):
            process = launch.return_value.__enter__.return_value
            process.wait.side_effect = [subprocess.TimeoutExpired('podman', 1), -9]
            process.poll.return_value = None
            check = Mock(side_effect=[None, ValueError('space exhausted')])
            with self.assertRaisesRegex(ValueError, 'space exhausted'):
                monitor_command(['podman'], Path(temp)/'log', check, seconds=10)
            self.assertEqual(check.call_count, 2)
            process.kill.assert_called_once()

    def test_openxc7_source_scope_covers_shared_nix_adapter(self):
        recipe = discover(Path(__file__).resolve().parents[3])[0].resolve('tests/regression-suite/pypeline-parity-auto')
        self.assertIn(fpgatool.ROOT/'vivado_backend.py', source_scope(recipe))
        self.assertIn(fpgatool.ROOT/'bounded_podman.py', source_scope(recipe))


class ParityEvidenceTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.inventory = {}
        base = compiler_root(self.root)
        self.write('pipelinec/top/top.vhd', 'top fixture\n')
        self.write('pipelinec/vhdl_files.txt', str(base/'pipelinec/top/top.vhd')+'\n')
        self.write('verify-rtl.log', 'PASS: 512 cycles, discovered stages =1\n')
        rows = [
            dict(action=f'grow_auto_pipeline({MIX})', achieved_mhz=80.0, met=False, iter=1, run=1,
                 auto_pipeline_regions=self.regions(0)),
            dict(action='met', achieved_mhz=125.0, met=True, iter=2, run=1,
                 auto_pipeline_regions=self.regions(1)),
            dict(action='confirm', achieved_mhz=125.0, met=True, iter=1, run=2),
        ]
        for index, row in enumerate(rows):
            row.update(index=index, main='parity_auto', goal_mhz=100)
        final = dict(source='confirmation_run', met_basis='measured', met=True,
                     iteration_index=2, achieved_mhz=125.0, run=2, seeded_from={'run': 1, 'iter': 2})
        self.write('pipelinec/top/sweep_history.json',
                   json.dumps(dict(schema_version=2, build_complete=True,
                                   mains={'parity_auto': dict(goal_mhz=100, iterations=rows, final=final)})))
        self.base = base

    def regions(self, latency):
        return [{'key': MIX, 'realized_latency': latency}, {'key': TAG, 'realized_latency': 2}]

    def write(self, relative, text):
        path = self.root/relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        self.inventory[relative] = file_identity(path, self.root)

    def write_reports(self, backend):
        prefix = 'open_tools' if backend == 'openxc7' else 'vivado'
        names = [f'pipelinec/top/{prefix}_{index:08x}.log' for index in range(3)]
        for index, (name, mhz) in enumerate(zip(names, (80.0, 125.0, 125.0), strict=True)):
            verdict = 'PASS' if mhz >= 100 else 'FAIL'
            if backend == 'openxc7':
                script = f'pipelinec/top/top_{index:08x}_yosys.ys'
                report = f"-- Executing script file `{self.base/script}' --\n"
                report += f"Max frequency for clock 'parity_auto.clk': {mhz} MHz ({verdict} at 100.00 MHz)\n"
                report += 'Info: Program finished normally.\n'
            else:
                script = f'pipelinec/top/top_{index:08x}.tcl'
                slack = 10 - 1000/mhz
                status = 'MET' if slack >= 0 else 'VIOLATED'
                report = (f'# Command line : vivado -log {self.base/name} -source {self.base/script} -mode batch\n'
                          'Vivado v2024.2 (64-bit)\nDesign Timing Summary\n'
                          f'Slack ({status}) : {slack:.3f}ns (required time - arrival time)\n'
                          '  Path Group: clk_100p0\n  Requirement: 10.000ns (clk_100p0 rise)\nExiting Vivado\n')
            self.write(name, report)
            self.write(script, 'candidate script\n')
        self.write('elaborate.log',
                   'AUTO_FSM pypeline_design_tag_max_latency_12: 2 states, latency 3/12 max clks,\n'
                   f'Running: {self.base/names[0]}\n'
                   '[sweep] iter=1 main=parity_auto goal=100.00MHz got=80.00MHz (12.50ns)\n'
                   f'Running: {self.base/names[1]}\n'
                   '[sweep] iter=2 main=parity_auto goal=100.00MHz got=125.00MHz (8.00ns)\n'
                   'Re-elaborating with Discovered Latencies\n'
                   f'AUTO_PIPELINE {MIX}: 1 clks\n'
                   'Running one confirmation synthesis with pipelining pinned from the previous pass...\n'
                   f'Running: {self.base/names[2]}\n'
                   'PASS parity_auto: 125.00 MHz vs 100.00 MHz goal (confirmation run)\n')
        return names

    def test_replay_hashes_rtl_and_backend_reports_on_both_backends(self):
        for backend in ('openxc7', 'vivado'):
            with self.subTest(backend=backend):
                names = self.write_reports(backend)
                files, timing = parity_evidence(self.root, backend, 'parity-auto', self.inventory)
                self.assertTrue(set(names + ['pipelinec/top/top.vhd', 'pipelinec/vhdl_files.txt',
                                             'elaborate.log', 'pipelinec/top/sweep_history.json']) <= set(files))
                self.assertEqual(timing['mix_latency'], 1)
                for name in (names[0], names[-1], 'elaborate.log', 'pipelinec/top/sweep_history.json',
                             'pipelinec/vhdl_files.txt', 'pipelinec/top/top.vhd'):
                    with self.subTest(file=name):
                        path = self.root/name
                        original = path.read_text()
                        path.write_text(original+'corrupted\n')
                        with self.assertRaisesRegex(QualificationError, 'identity mismatch'):
                            parity_evidence(self.root, backend, 'parity-auto', self.inventory)
                        path.write_text(original)

    def test_replay_rejects_missing_and_disagreeing_reports(self):
        initial, _, confirmed = self.write_reports('openxc7')
        row = self.inventory.pop(initial)
        with self.assertRaisesRegex(QualificationError, 'missing parity evidence'):
            parity_evidence(self.root, 'openxc7', 'parity-auto', self.inventory)
        self.inventory[initial] = row
        self.write(confirmed, (self.root/confirmed).read_text().replace('125.0', '120.0'))
        with self.assertRaisesRegex(QualificationError, 'evidence disagree'):
            parity_evidence(self.root, 'openxc7', 'parity-auto', self.inventory)

    def test_confirmation_rejects_equal_frequency_report_substitution(self):
        for backend in ('openxc7', 'vivado'):
            with self.subTest(backend=backend):
                _, preceding, confirmed = self.write_reports(backend)
                transcript = (self.root/'elaborate.log').read_text()
                report = (self.root/confirmed).read_text()
                self.write('elaborate.log', transcript.replace(confirmed, preceding))
                (self.root/confirmed).unlink()
                with self.assertRaisesRegex(QualificationError, 'distinct backend invocation'):
                    parity_evidence(self.root, backend, 'parity-auto', self.inventory)
                self.write('elaborate.log', transcript)
                self.write(confirmed, (self.root/preceding).read_text())
                with self.assertRaisesRegex(QualificationError, 'candidate script'):
                    parity_evidence(self.root, backend, 'parity-auto', self.inventory)
                self.write(confirmed, report)
                parity_evidence(self.root, backend, 'parity-auto', self.inventory)

    def test_immutable_layout_binds_ordered_mapping_and_sweep_evidence(self):
        from pypeline_parity import immutable_inputs, fixture_result
        names = self.write_reports('openxc7')
        immutable = self.root/'immutable'
        (immutable/'rtl/top').mkdir(parents=True)
        (immutable/'reports/top').mkdir(parents=True)
        (immutable/'rtl/top/top.vhd').write_text('fixture RTL')
        (immutable/'rtl-files.json').write_text(json.dumps(['rtl/top/top.vhd']))
        script = immutable/'rtl/top/top_yosys.ys'
        script.write_text('ghdl --std=08 -frelaxed ../top/top.vhd -e top\nsynth_xilinx -flatten -abc9 -arch xc7 -top top\nwrite_json top.json\n')
        for name in [*names, *(n.replace('open_tools_', 'top_').replace('.log','_yosys.ys') for n in names), 'pipelinec/top/sweep_history.json', 'elaborate.log']:
            dest = immutable/'reports'/('elaboration.log' if name == 'elaborate.log' else name.removeprefix('pipelinec/'))
            dest.write_text((self.root/name).read_text().replace(str(self.base), '<stage-scratch>/build'))
        files, timing = immutable_inputs(immutable, 'parity-auto')
        self.assertEqual(files, [immutable/'rtl/top/top.vhd'])
        self.assertEqual(timing['mix_latency'], 1)
        self.assertEqual(fixture_result('PASS: 512 cycles, discovered stages =1\n', timing)['cycles'], 512)
        with self.assertRaisesRegex(ValueError, 'latency evidence disagree'):
            fixture_result('PASS: 512 cycles, discovered stages =0\n', timing)
        report = immutable/'reports'/names[-1].removeprefix('pipelinec/')
        original = report.read_text()
        report.write_text(original.replace('125.0', '120.0'))
        with self.assertRaisesRegex(ValueError, 'evidence disagree'):
            immutable_inputs(immutable, 'parity-auto')
        report.write_text(original)
        report.unlink()
        with self.assertRaisesRegex(ValueError, 'missing or unsafe'):
            immutable_inputs(immutable, 'parity-auto')
        script.write_text(script.read_text().replace('../top/top.vhd', '../top/other.vhd'))
        with self.assertRaisesRegex(ValueError, 'mapping handoff'):
            immutable_inputs(immutable, 'parity-registers')
