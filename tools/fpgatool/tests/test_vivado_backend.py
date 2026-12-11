import argparse
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import Mock, patch

import fpgatool
import targets
from implementation import acceptance
from vivado_backend import (
    BLINK_PORTS, COVERAGE, GUEST_BATCH_BYTES, GUEST_STATE_BYTES, PHASES, VivadoContainer,
    phase_records, pin_evidence, resource_evidence, run_vivado, stage_rtl, timing_evidence,
)


class VivadoBackendTests(unittest.TestCase):
    def setUp(self):
        self.timing = 'routed\t1\nmax\t2.0\nmin\t0.01\n'
        self.coverage = ''.join(f'{i}. checking {name} (0)\n'
                                for i, name in enumerate(COVERAGE, 1))
        self.podman_store = json.dumps({'graphRoot': '/var/lib/containers', 'runRoot': '/run/containers'})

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
        args = argparse.Namespace(target='examples/blink', board='basys3', backend='vivado')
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
            staged = stage_rtl(build, '/workspace/pipelinec', Mock())
            self.assertEqual([path.read_text() for path in sorted(staged.glob('hdl-*.vhd'))],
                             ['pack.pkg.vhd', 'child.vhd', 'top/top.vhd'])

    def test_native_vhdl_handoff_rejects_unreviewed_constraints(self):
        with tempfile.TemporaryDirectory() as directory:
            build = Path(directory)
            root = build/'pipelinec'
            (root/'top').mkdir(parents=True)
            (root/'top/top.vhd').write_text('final top')
            (root/'vhdl_files.txt').write_text('/workspace/pipelinec/top/top.vhd')
            clock = 'create_clock -add -name clk_100p0 -period 10.0 -waveform {0 5.0} [get_ports {clk_100p0}]\n'
            for extra, reason in (('set_multicycle_path 2 -setup\n', 'AUTO_MULTI_CYCLE'),
                                  ('create_clock -name other\n', 'only the 100 MHz')):
                (root/'clocks.xdc').write_text(clock + extra)
                with self.assertRaisesRegex(ValueError, reason):
                    stage_rtl(build, '/workspace/pipelinec', Mock(), native=True)
            self.assertFalse((build/'vivado-inputs').exists())
            (root/'clocks.xdc').write_text(clock)
            staged = stage_rtl(build, '/workspace/pipelinec', Mock(), native=True)
            self.assertEqual((staged/'hdl-0000.vhd').read_text(), 'final top')

    def test_vivado_resource_gate(self):
        counts = {'Slice LUTs': 40, 'LUT as Memory': 0, 'Slice Registers': 20, 'Block RAM Tile': 0.5,
                  'DSPs': 0, 'Bonded IOB': 29, 'BUFGCTRL': 1, 'MMCME2_ADV': 0, 'PLLE2_ADV': 0}
        report = ''.join(f'| {name} | {used} |\n' for name, used in counts.items())
        self.assertEqual(resource_evidence(report)['Block RAM Tile']['used'], 0.5)
        for invalid, reason in ((report.replace('40 |', '21000 |'), 'resource acceptance'),
                                (report.replace('Bonded IOB', 'Other'), 'resource count'),
                                (report + '| Slice LUTs | 49 |\n', 'resource count')):
            with self.assertRaisesRegex(ValueError, reason):
                resource_evidence(invalid)

    def test_parity_dispatch_matches_reviewed_source_and_rejects_raster_vivado(self):
        name = 'tests/regression-suite/pypeline-parity-auto'
        source = fpgatool.ROOT/'examples/pypeline_parity_auto.py'
        with patch('targets.build_target', return_value=Path('candidate.bit')) as build:
            for backend, target in (('openxc7', name), ('vivado', name + '-vivado')):
                args = argparse.Namespace(target=None, source=source, board='basys3', backend=backend, comb=False)
                fpgatool.cmd_build(args)
                self.assertEqual(build.call_args.args[1].target, target)
            args.comb = True
            with self.assertRaisesRegex(fpgatool.FPGAToolError, 'omit --comb'):
                fpgatool.cmd_build(args)
        with patch('storage_policy.build_reservation', side_effect=ValueError('admission required')):
            args = argparse.Namespace(target=name, board='basys3', backend='vivado')
            with self.assertRaisesRegex(fpgatool.FPGAToolError, 'admission required'):
                targets.build_target(fpgatool, args)
            for target in ('raster-engine', 'fpgatool/uart-echo'):
                args.target = target
                with self.assertRaisesRegex(fpgatool.FPGAToolError, 'no vivado recipe'):
                    targets.build_target(fpgatool, args)

    def test_batch_is_offline_and_mounts_installation_and_checkpoint_read_only(self):
        backend = VivadoContainer(Mock(), Path('/host workspace/attempt'), ())
        backend.image = 'sha256:test-image'
        with (patch('vivado_backend.subprocess.check_output', return_value=self.podman_store),
              patch.object(backend, 'check_guest_storage'),
              patch.object(backend, 'run') as run):
            backend.batch('bitstream')
        argv, log = run.call_args.args
        self.assertEqual(argv[:2], ['podman', 'run'])
        self.assertIn('--init', argv)
        self.assertIn('--network=none', argv)
        self.assertIn('--pull=never', argv)
        self.assertIn('--log-driver=k8s-file', argv)
        self.assertIn('--log-opt=max-size=32mb', argv)
        self.assertIn(f'{backend.mount}:/opt/Xilinx:ro', argv)
        self.assertIn('/host workspace/attempt/routed.dcp:/accepted.dcp:ro', argv)
        self.assertIn('/host workspace/attempt/vivado-inputs:/work:rw', argv)
        self.assertTrue(any('timeout -k 10 600' in arg for arg in argv))
        self.assertTrue(any('LD_PRELOAD=' in arg for arg in argv))
        self.assertEqual(argv[-2:], ['-tclargs', '/accepted.dcp'])
        self.assertEqual(log.name, 'bitstream-podman.log')

    def test_expanded_raster_bounds_preserve_the_guest_log_cap(self):
        backend = VivadoContainer(Mock(), Path('/host workspace/attempt'), (),
                                  batch_seconds=1800, memory_gib=9, file_size_mib=512)
        backend.image = 'sha256:test-image'
        with (patch('vivado_backend.subprocess.check_output', return_value=self.podman_store),
              patch.object(backend, 'check_guest_storage'),
              patch.object(backend, 'run') as run):
            backend.batch('implement')
        argv, _ = run.call_args.args
        self.assertIn('--memory=9g', argv)
        self.assertIn('--log-opt=max-size=32mb', argv)
        self.assertTrue(any('timeout -k 10 1800' in arg and 'ulimit -f 1048576' in arg
                            for arg in argv))

    def test_interrupted_batch_removes_the_container_before_unmount(self):
        backend = VivadoContainer(Mock(), Path('/tmp/attempt'), ())
        backend.image = 'sha256:test-image'
        with (patch('vivado_backend.subprocess.check_output', return_value=self.podman_store),
              patch.object(backend, 'check_guest_storage'),
              patch.object(backend, 'run', side_effect=KeyboardInterrupt),
              patch('vivado_backend.subprocess.run') as run):
            with self.assertRaises(KeyboardInterrupt):
                backend.batch('implement')
        run.assert_called_once_with(
            ['podman', 'rm', '--force', '--ignore', '--time=0', 'abc-vivado-attempt-implement'],
            check=True, timeout=20)

    def test_batch_refuses_full_guest_storage_after_host_admission(self):
        for path, required in (('/var/lib/containers', GUEST_BATCH_BYTES),
                               ('/run/containers', GUEST_STATE_BYTES)):
            backend = VivadoContainer(Mock(), Path('/tmp/attempt'), ())

            def available(*argv, **kwargs):
                free = required - 1 if argv[-1] == path else GUEST_BATCH_BYTES
                return subprocess.CompletedProcess(argv, 0, stdout=f'Avail\n{free}\n')

            with (self.subTest(path=path),
                  patch('vivado_backend.subprocess.check_output', return_value=self.podman_store),
                  patch.object(backend, 'machine', side_effect=available) as machine,
                  patch.object(backend, 'run') as run):
                with self.assertRaisesRegex(ValueError, f'Podman guest {path} needs {required} free bytes'):
                    backend.batch('implement')
            backend.reservation.check_scratch.assert_called_once_with(
                Path('/tmp').resolve(), GUEST_BATCH_BYTES)
            machine.assert_called_with('df', '-B1', '--output=avail', '--', path,
                                       capture_output=True, text=True)
            run.assert_not_called()

    def test_session_checks_guest_mount_space_before_creating_directory(self):
        backend = VivadoContainer(Mock(), Path('/tmp/attempt'), ())
        low_space = subprocess.CompletedProcess([], 0, stdout='Avail\n0\n')
        with patch.object(backend, 'machine', return_value=low_space) as machine:
            with self.assertRaisesRegex(ValueError, 'Podman guest /var/tmp needs'):
                with backend.session():
                    self.fail('low guest space admitted a mount')
        machine.assert_called_once_with('df', '-B1', '--output=avail', '--', '/var/tmp',
                                        capture_output=True, text=True)

    def test_session_unmounts_after_batch_failure(self):
        backend = VivadoContainer(Mock(), Path('/tmp/attempt'), ())
        with (patch('vivado_backend.subprocess.check_output', return_value='sha256:test-image'),
              patch.object(backend, 'check_guest_storage'),
              patch.object(backend, 'machine') as machine):
            with self.assertRaisesRegex(ValueError, 'batch failed'):
                with backend.session():
                    raise ValueError('batch failed')
        mount, cleanup = [call.args for call in machine.call_args_list[-2:]]
        self.assertEqual(mount[:5], ('sudo', '-n', 'mount', '-t', 'squashfs'))
        self.assertIn('loop,ro,nodev,nosuid', mount)
        self.assertIn('umount', cleanup[2])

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

    def test_pin_gate_rejects_swapped_valid_assignments(self):
        board = (fpgatool.ROOT/'boards/basys3/pins.xdc').read_text()
        pins = {line.split()[2]: line.split()[4].rstrip(']') for line in board.splitlines()
                if line.startswith('set_property LOC ') and line.split()[4].rstrip(']') in BLINK_PORTS}
        report = '\n'.join(
            f'| {pin} | {port}[0] | range | site | {"INPUT" if port == "clk_100p0" else "OUTPUT"} | LVCMOS33 |'
            for pin, port in pins.items())
        self.assertEqual(len(pin_evidence(report, board)), 29)
        swapped = report.replace('| U16 |', '| temporary |').replace('| E19 |', '| U16 |')
        swapped = swapped.replace('| temporary |', '| E19 |')
        with self.assertRaisesRegex(ValueError, 'LD0, LD1'):
            pin_evidence(swapped, board)

    def test_collection_moves_only_known_regular_files(self):
        with tempfile.TemporaryDirectory() as directory:
            backend = VivadoContainer(Mock(), Path(directory), ())
            backend.staged.mkdir()
            (backend.staged/'routed.dcp').write_bytes(b'checkpoint')
            (backend.staged/'timing.rpt').symlink_to('routed.dcp')
            (backend.staged/'unlisted').touch()
            backend.collect(('routed.dcp', 'timing.rpt'))
            self.assertEqual((backend.build/'routed.dcp').read_bytes(), b'checkpoint')
            self.assertFalse((backend.build/'timing.rpt').exists())
            self.assertTrue((backend.staged/'unlisted').exists())

    def test_setup_and_elaboration_are_preflighted(self):
        recipe = targets.discover_recipes().resolve('examples/blink-vivado')
        for stage in ('ensure_podman', 'ensure_pipelinec', 'elaborate'):
            with self.subTest(stage=stage):
                tool = Mock(CACHE_DIR=Path('/tmp'), container_design_path=str, NIX_VOLUME='nix',
                            podman_base=Mock(return_value=['podman', 'run', '-v', 'nix:/nix']))
                attempt = Mock()
                attempt.data = {'options': targets.effective_options(recipe, fpgatool), 'toolchain': {}}
                attempt.stage.side_effect = lambda name, action, **kwargs: action()
                with (patch('vivado_backend.podman_storage', return_value=(Path('/tmp'),)),
                      patch('vivado_backend.record_compiler'), patch('vivado_backend.nix_profile'),
                      patch('vivado_backend.require_nix_closure', return_value='/nix/store/shell-env'),
                      patch('vivado_backend.check_storage') as check,
                      patch.object(VivadoContainer, 'run') as run):
                    index = ('ensure_podman', 'ensure_pipelinec', 'elaborate').index(stage)
                    check.side_effect = [None] * index + [ValueError('capacity exhausted')]
                    with self.assertRaisesRegex(ValueError, 'capacity exhausted'):
                        run_vivado(tool, Path('/tmp'), recipe, attempt, Mock())
                    self.assertGreater(check.call_args.args[1], 0)
                    if stage != 'elaborate':
                        getattr(tool, stage).assert_not_called()
                    run.assert_not_called()

    def test_missing_nix_volume_or_profile_cannot_enter_elaboration(self):
        recipe = targets.discover_recipes().resolve('examples/blink-vivado')
        for exists in (False, True):
            with self.subTest(volume_exists=exists):
                attempt = Mock()
                attempt.data = {'options': targets.effective_options(recipe, fpgatool), 'toolchain': {}}
                attempt.stage.side_effect = lambda name, action, **kwargs: action()
                with (patch('vivado_backend.podman_storage', return_value=(Path('/tmp'),)),
                      patch.object(fpgatool, 'ensure_podman'),
                      patch.object(fpgatool, 'ensure_pipelinec') as compiler,
                      patch('vivado_backend.subprocess.run') as run,
                      patch.object(VivadoContainer, 'run') as elaborate):
                    run.side_effect = [subprocess.CompletedProcess([], int(not exists)),
                                       subprocess.CompletedProcess([], 1, stdout='', stderr='')]
                    with self.assertRaisesRegex(ValueError, 'provision|Provision'):
                        run_vivado(fpgatool, Path('/tmp'), recipe, attempt, Mock())
                    compiler.assert_not_called()
                    elaborate.assert_not_called()
                    if exists:
                        probe = run.call_args.args[0]
                        self.assertIn('--network=none', probe)
                        self.assertIn(f'{fpgatool.NIX_VOLUME}:/nix:ro', probe)
                    else:
                        run.assert_called_once()
