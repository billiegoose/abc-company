"""Host-only qualification contracts. No subprocess touches the board or builds HDL."""
from argparse import Namespace
from contextlib import nullcontext
from dataclasses import replace
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import fpgatool as tool
import qualification as q
import qualification_checks as checks
import qualification_physical as p
from build_manifest import file_identity, sha256
from recipes import recipe_digest
from nix_targets import discover

class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.registry = discover(ROOT.parent.parent)[0]
        self.blink = self.registry.resolve('examples/blink')
        self.uart = self.registry.resolve('fpgatool/uart-echo')
        self.bars = self.registry.resolve('examples/vga-1080p-bars')
        self.sim = self.registry.resolve('tests/uart-text-capture')
        self.raster = self.registry.resolve('raster-engine/runtime')
        self.addCleanup(patch.stopall)
        patch.object(tool, 'BUILD_ROOT', self.root/'build').start()
        self.summary_writer = patch.object(q, 'publish_physical_summary').start()
        self.no_hardware = patch.object(p, 'load', side_effect=AssertionError('unexpected physical load')).start()
        self.no_uart = patch.object(p, 'uart_echo', side_effect=AssertionError('unexpected UART')).start()

    def check(self, tool, recipe, name, directory, **context):
        log = directory/(name+'.log')
        log.write_text('Ran 1 test in 0.01s\nOK\n')
        return {'kind': 'native', 'tests': 1, 'log': file_identity(log, directory)}

    def test_pending_physical_summary_does_not_replace_qualification(self):
        data = {'physical': {'tests': {'visible': {'status': 'pending'}}}}
        with patch.object(q, 'write_physical_summary') as writer:
            q.publish_physical_summary(data, self.root)
        writer.assert_not_called()

    def test_compact_summary_contains_literal_conversation_and_partial_checklist(self):
        from nix_targets import registration_path
        writer = self.summary_writer
        record, bit = self.ready_record(self.blink)
        data = q.read_json(record)
        note = 'Assistant: Does LD0 blink correctly?\nBillie: Yup.'
        q.update_observation(data, 'blink-visible', 'passed', note)
        data['physical']['tests']['untested'] = {'status': 'pending'}
        data['physical']['tests']['failed-example'] = {'status': 'failed', 'observation': 'Observed mismatch'}
        summary = q.physical_summary(data, '2026-12-12T00:00:00Z')
        self.assertEqual(summary['physical'], {'blink-visible': True, 'untested': None, 'failed-example': False})
        self.assertEqual(summary['nix_input_hash'], 'a'*32)
        self.assertEqual(summary['bitstream_sha256'], data['build']['artifact']['sha256'])
        self.assertIn(note, summary['evidence'])
        self.assertEqual(summary['date'], '2026-12-12')

    def test_independent_failures_no_physical(self):
        with patch.object(q.targets, 'build_target', side_effect=ValueError('failed build')), patch.object(q, 'run_check', side_effect=self.check) as runner:
            path, result = q.qualify_one(tool, self.bars)
        self.assertEqual(result['build']['status'], 'failed')
        self.assertEqual(result['behavioral']['status'], 'passed')
        self.assertEqual(result['physical']['status'], 'pending')
        self.assertFalse(q.software_passed(result))
        self.assertEqual(json.loads(path.read_text())['build']['error'], 'failed build')
        self.assertEqual([call.args[2] for call in runner.call_args_list], list(self.bars.qualification.checks))
        self.no_hardware.assert_not_called()
        self.no_uart.assert_not_called()

    def test_kitchen_sink_qualification_retains_requested_identity(self):
        alias = 'fpgatool/kitchen-sink-demo'
        recipe = self.registry.resolve(alias)
        with patch.object(q.targets, 'build_target', side_effect=ValueError('mock build failure')) as build, patch.object(q, 'run_check', side_effect=ValueError('mock behavioral failure')):
            path, result = q.qualify_one(tool, recipe, requested=alias)
        self.assertEqual(result['target'], 'fpgatool/kitchen-sink-composed')
        self.assertEqual(result['requested_target'], alias)
        self.assertEqual(json.loads(path.read_text())['requested_target'], alias)
        self.assertEqual(build.call_args.args[1].target, alias)
        self.assertEqual(result['physical']['status'], 'pending')
        self.no_hardware.assert_not_called()

    def test_kitchen_sink_uses_the_existing_uart_echo_adapter(self):
        recipe = self.registry.resolve('fpgatool/kitchen-sink-demo')
        test = next(test for test in recipe.physical_tests if test.assertion == 'uart-echo')
        evidence = {'assertion': 'uart-echo', 'sent_hex': p.UART_PAYLOAD.hex(),
                    'received_hex': p.UART_PAYLOAD.hex(), 'baud': p.UART_BAUD,
                    'format': p.UART_FORMAT}
        self.no_uart.side_effect = None
        self.no_uart.return_value = (True, evidence)
        self.assertEqual(p.run_test_assertion(recipe, test, 'ABC123', '/dev/cu.mock', 123),
                         (True, evidence))
        self.no_uart.assert_called_once_with('ABC123', '/dev/cu.mock', 123)
        self.assertTrue(p.validate_test_assertion(recipe, test, evidence))
        self.assertFalse(p.validate_test_assertion(recipe, test, dict(evidence, received_hex='00')))
        with self.assertRaisesRegex(q.QualificationError, 'unsupported physical assertion'):
            p.validate_test_assertion(self.blink, test, evidence)

    def test_failed_behavior_does_not_stop_remaining_checks(self):
        attempts = []
        def run(t, r, name, directory, **context):
            attempts.append(name)
            if len(attempts) == 1:
                raise ValueError('first failed')
            return self.check(t,r,name,directory)
        with patch.object(q.targets, 'build_target', side_effect=ValueError('build failed')), patch.object(q, 'run_check', side_effect=run):
            _, data = q.qualify_one(tool, self.raster)
        self.assertEqual(attempts, list(self.raster.qualification.checks))
        self.assertEqual(data['behavioral']['status'], 'failed')
        self.assertEqual([r['status'] for r in data['behavioral']['checks'].values()], ['failed', 'passed', 'passed'])

    def test_raster_exact_hdl_receives_the_selected_capacity_lease(self):
        owner = 'a'*64
        with patch.object(q.targets, 'build_target', side_effect=ValueError('mock build')):
            with patch.object(q, 'run_check', side_effect=self.check) as runner:
                _, result = q.qualify_one(tool, self.raster, capacity_owner_sha256=owner)
        self.assertEqual(result['behavioral']['status'], 'passed')
        exact = next(call for call in runner.call_args_list if call.args[2] == 'raster-runtime-exact-hdl')
        self.assertEqual(exact.kwargs['capacity_owner_sha256'], owner)

    def test_empty_board_check_is_not_applicable(self):
        owner = 'a'*64
        recipe = replace(self.blink, qualification=replace(self.blink.qualification, checks=()))
        with patch.object(q.targets, 'build_target', side_effect=ValueError('fail')) as builder:
            _, data = q.qualify_one(tool, recipe, capacity_owner_sha256=owner)
        self.assertEqual(builder.call_args.args[1].capacity_owner_sha256, owner)
        self.assertEqual(data['behavioral']['status'], 'not-applicable')
        self.assertEqual(data['physical']['tests']['blink-visible']['status'], 'pending')

    def test_matrix_continues_after_failure(self):
        rows = [self.root/'one', {'build':{'status':'failed'},'behavioral':{'status':'not-applicable'},'physical':{'status':'pending'},'finished_at':'now'}]
        with patch('build_guard.build_guard'), patch.object(q, 'capacity_guard'), patch.object(q, 'select', return_value=[self.blink,self.sim]), patch.object(q, 'qualify_one', side_effect=[ValueError('first'), tuple(rows)]) as runner:
            self.assertEqual(q.matrix(tool, Namespace(target=None, project='fpgatool', all_targets=False,
                                                      build_manifest=None, capacity_owner_sha256='a'*64)), 1)
        self.assertEqual(runner.call_count, 2)
        self.assertEqual([call.kwargs['capacity_owner_sha256'] for call in runner.call_args_list], ['a'*64]*2)

    def test_matrix_preserves_owner_through_behavior_and_publication(self):
        owner = 'a'*64
        owners = []
        def consumer(tool, recipe, check, directory, **context):
            self.assertEqual(owners[-1], owner)
            return self.check(tool, recipe, check, directory)
        with patch('build_guard.build_guard') as guard, patch.object(q,'capacity_guard',side_effect=owners.append), patch.object(q,'select',return_value=[self.sim,self.sim]), patch('storage_reclaim.prepare_admission') as prepare, patch.object(q,'run_check',side_effect=consumer):
            self.assertEqual(q.matrix(tool,Namespace(target=None,project='fpgatool',all_targets=False,build_manifest=None,capacity_owner_sha256=owner)),0)
        guard.assert_called_once_with(tool.ROOT.parent.parent, owner)
        prepare.assert_not_called()
        self.assertTrue(owners)
        self.assertTrue(all(x == owner for x in owners))

    def test_unknown_checks_and_skips_fail(self):
        with self.assertRaisesRegex(q.QualificationError, 'unsupported behavioral'):
            checks.run_check(tool, self.sim, 'unknown', self.root)
        for output in ['Ran 0 tests in 0s\nOK', 'Ran 2 tests in 0s\nOK (skipped=1)', 'Ran 1 test in 0s\nFAILED', 'OK']:
            with self.subTest(output=output), self.assertRaises(q.QualificationError):
                checks.unittest_evidence(output)
        self.assertEqual(checks.unittest_evidence('test_one (sample.Example.test_one) ... ok\nRan 1 test in 0s\nOK'), {'tests':1})

    def test_reject_destructive_unknown_and_missing_uart_port(self):
        p.validate_plan(tool, self.blink, self.blink.physical_tests, 'ABC123', None)
        p.validate_plan(tool, self.uart, self.uart.physical_tests, 'ABC123', '/dev/cu.mock')
        with self.assertRaisesRegex(q.QualificationError, 'flash'):
            p.validate_plan(tool, self.raster, self.raster.physical_tests, 'ABC123', None)
        with self.assertRaisesRegex(q.QualificationError, 'UART'):
            p.validate_plan(tool, self.uart, self.uart.physical_tests, 'ABC123', None)
        with self.assertRaisesRegex(q.QualificationError, 'reviewed'):
            p.validate_plan(tool, self.sim, [], 'ABC123', None)

    def test_raster_quad_register_requires_separate_exact_permission(self):
        tests = [t for t in self.raster.physical_tests if not t.destructive]
        with self.assertRaisesRegex(q.QualificationError, 'quad-enable'):
            p.validate_plan(tool, self.raster, tests, 'ABC123', None)
        with self.assertRaisesRegex(q.QualificationError, 'quad-enable'):
            p.validate_plan(tool, self.raster, tests, 'ABC123', None,
                            flash_register_authorization=p.QUAD_ENABLE_SCOPE)
        p.validate_plan(tool, self.raster, tests, 'ABC123', None,
                        flash_register_authorization=p.QUAD_ENABLE_SCOPE, authorize_flash_register=True)
        with self.assertRaisesRegex(q.QualificationError, 'flash'):
            p.validate_plan(tool, self.raster, self.raster.physical_tests, 'ABC123', None,
                            flash_register_authorization=p.QUAD_ENABLE_SCOPE, authorize_flash_register=True)


    def test_legacy_manifest_is_not_new_qualification_evidence(self):
        recipe = self.blink
        path = self.root/'build-manifest.json'
        data = dict(schema=1, status='succeeded', failure=None, finished_at='historical',
                    attempt_id=self.root.name, target=recipe.id,
                    recipe_sha256=recipe_digest(recipe),
                    recipe=q.resolved_recipe(recipe, tool.ROOT.parent.parent),
                    options=q.targets.effective_options(recipe, tool))
        for provenance in ({}, {'engine': 'legacy'}, {'engine': 'unknown'}):
            path.write_text(json.dumps(dict(data, **provenance)))
            with self.subTest(provenance=provenance), patch('nix_targets.qualification_evidence') as replay:
                with self.assertRaisesRegex(q.QualificationError, 'requires a Nix build manifest'):
                    q.build_evidence(tool, recipe, path)
                replay.assert_not_called()

    def test_nix_label_without_stage_evidence_is_rejected(self):
        recipe = self.blink
        path = self.root/'build-manifest.json'
        data = dict(schema=1, status='succeeded', failure=None, finished_at='fixture',
                    attempt_id=self.root.name, target=recipe.id, engine='nix',
                    recipe_sha256=recipe_digest(recipe),
                    recipe=q.resolved_recipe(recipe, tool.ROOT.parent.parent),
                    options=q.targets.effective_options(recipe, tool))
        path.write_text(json.dumps(data))
        with self.assertRaisesRegex(q.QualificationError, 'requires a Nix build manifest'):
            q.build_evidence(tool, recipe, path)

    def test_openxc7_qualification_requires_complete_current_stage_evidence(self):
        from build_manifest import digest
        import nix_targets as nx
        recipe = self.blink
        path = self.root/'build-manifest.json'
        bit = self.root/'blink.bit'
        bit.write_bytes(b'fixture')
        exported = self.root/'exported'/'blink.bit'
        exported.parent.mkdir()
        exported.write_bytes(bit.read_bytes())
        compiler = {'rev': 'fixture'}
        stage = self.root/'nix/elaborate/stage-manifest.json'
        stage.parent.mkdir(parents=True)
        stage.write_text(json.dumps({'tools': {'compilerIdentity': compiler}}))
        source = dict(commit='fixture', dirty=False, files=[])
        source['input_sha256'] = digest(source['files'])
        projection = {'fixture': True}
        graph = {'pack': {'drv': 'fixture'}}
        metrics = {'setup': 'passed'}
        data = dict(schema=1, status='succeeded', failure=None, finished_at='fixture',
                    target=recipe.id, attempt_id=self.root.name, engine='nix',
                    recipe_sha256=recipe_digest(recipe),
                    recipe=q.resolved_recipe(recipe, tool.ROOT.parent.parent),
                    options=q.targets.effective_options(recipe, tool), source=source,
                    nix=dict(projection=projection, projection_sha256=digest(projection),
                             system='x86_64-linux', graph=graph),
                    toolchain=dict(pins=tool.lock_config(), nix_compiler_identity=compiler,
                                   pipelinec_revision=compiler['rev']),
                    stages=[dict(name=name, status='passed') for name in
                            ('source-identity', 'nix-evaluate', 'nix-realize', 'nix-export', 'acceptance', 'verify-result')],
                    artifacts=[file_identity(bit,self.root), file_identity(stage,self.root)],
                    bitstream=file_identity(bit,self.root), implementation_acceptance=metrics)
        def replay(value):
            q.atomic_json(path, value)
            return q.build_evidence(tool, recipe, path)
        with patch.object(nx, 'source_identity', return_value=source), \
             patch.object(nx, 'discover', return_value=(self.registry, {recipe.id: projection})), \
             patch.object(nx, 'graph', return_value=('x86_64-linux', graph)), \
             patch.object(nx, 'verify', return_value=(metrics, exported)) as verify:
            self.assertEqual(replay(data)[0], bit)
            with patch.object(nx, 'source_identity', side_effect=AssertionError('historical host scope must not be a cache key')):
                self.assertEqual(replay(data)[0], bit)
            for changed, message in (
                    (dict(data, source=dict(source, input_sha256='changed')), 'inputs or evaluated graph differ'),
                    (dict(data, stages=data['stages'][:-1]), 'incomplete Nix build stages'),
                    (dict(data, artifacts=[data['artifacts'][0]]), 'retained artifact inventory differs'),
                    (dict(data, implementation_acceptance={'forged': True}), 'published implementation evidence differs')):
                with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                    replay(changed)
            verify.side_effect = ValueError('native acceptance rejected device or timing')
            with self.assertRaisesRegex(ValueError, 'native acceptance rejected'):
                replay(data)
            verify.side_effect = None
            exported.write_bytes(b'substituted')
            with self.assertRaisesRegex(ValueError, 'published implementation evidence differs'):
                replay(data)

    def test_loader_device_and_done_evidence(self):
        import time
        # Recover the unmocked adapter; programmer subprocesses remain mocked.
        patch.stopall()
        deadline = time.monotonic()+30
        bit = self.root/'blink.bit'; bit.write_bytes(b'mock')
        detect = 'empty\nindex 0:\n\tidcode 0x362d093\n'
        done = 'Load SRAM: 100.00%\nDone\nir: 1 isc_done 1 isc_ena 0 init 1 done 1\n'
        with patch('applepie.operation', return_value=nullcontext()), patch('programming.activity.activity', side_effect=lambda *a, **kw: nullcontext(lambda *a, **kw: None)), patch.object(tool,'openfpgaloader_command',return_value=['openFPGALoader','--board','basys3','--bitstream',str(bit)]), patch.object(p,'transcript',side_effect=[(detect,{}),(done,{})]) as transcript:
            result = p.load(tool,self.blink,bit,self.root,'ABC123',deadline)
        self.assertEqual(result['idcode'],'0x0362d093')
        self.assertEqual(transcript.call_args_list[0].args[0],['openFPGALoader','--board','basys3','--ftdi-serial','ABC123','--detect'])
        self.assertNotIn('-f',transcript.call_args_list[1].args[0])
        for invalid in ('index 0:\n idcode 0x12345678\n', detect+'index 1:\n idcode 0x362d093\n'):
            with patch('applepie.operation', return_value=nullcontext()), patch('programming.activity.activity', side_effect=lambda *a, **kw: nullcontext(lambda *a, **kw: None)), patch.object(tool,'openfpgaloader_command',return_value=['openFPGALoader','--board','basys3','--bitstream',str(bit)]), patch.object(p,'transcript',return_value=(invalid,{})) as transcript, self.assertRaisesRegex(q.QualificationError,'expected XC7A35T'):
                p.load(tool,self.blink,bit,self.root,'ABC123',deadline)
            transcript.assert_called_once()
        with patch('applepie.operation', return_value=nullcontext()), patch('programming.activity.activity', side_effect=lambda *a, **kw: nullcontext(lambda *a, **kw: None)), patch.object(tool,'openfpgaloader_command',return_value=['openFPGALoader','--board','basys3','--bitstream',str(bit)]), patch.object(p,'transcript',side_effect=[(detect,{}),('Done\n',{})]), self.assertRaisesRegex(q.QualificationError,'DONE evidence'):
            p.load(tool,self.blink,bit,self.root,'ABC123',deadline)

    def test_blink_variants_share_qualification_contract(self):
        vivado = self.registry.resolve('examples/blink-vivado')
        self.assertEqual(vivado.qualification, self.blink.qualification)
        self.assertEqual(vivado.physical_tests, self.blink.physical_tests)
        self.assertIn('blink-native', vivado.qualification.checks)
        self.assertEqual(checks.native_invocation(tool, vivado, 'blink-native'),
                         checks.native_invocation(tool, self.blink, 'blink-native'))
        with self.assertRaises(checks.QualificationError):
            checks.native_invocation(tool, self.registry.resolve('fpgatool/led-chaser'), 'blink-native')
        p.validate_plan(tool, vivado, vivado.physical_tests, 'TEST', None)

    def test_vga_adapters_are_scoped_to_four_exact_targets(self):
        for name in checks.VGA_TARGETS:
            recipe = self.registry.resolve(name)
            for check in recipe.qualification.checks:
                self.assertTrue(checks.native_target_matches(recipe, check))
                checks.native_invocation(tool, recipe, check)
                self.assertFalse(checks.native_target_matches(self.blink, check))
                with self.assertRaises(checks.QualificationError):
                    checks.native_invocation(tool, self.blink, check)
            p.validate_plan(tool, recipe, recipe.physical_tests, 'TEST', None)
            self.assertEqual(p.VOLATILE_TARGETS[name], recipe.entry.relative_to(ROOT.parent.parent).as_posix())
            self.assertNotIn(name, p.QUAD_ENABLE_TARGETS)
            self.assertNotIn(name, p.FLASH_WRITE_TARGETS)



    def ready_record(self, recipe, *, valid_device=True):
        directory = self.root/'implementation'
        directory.mkdir()
        bit = directory/'test.bit'
        bit.write_bytes(b'xc7a35tcpg236-1' + bytes.fromhex('aa995566300180010362d093') if valid_device else b'wrong device')
        manifest = directory/'build-manifest.json'
        artifact = file_identity(bit,directory)
        source = dict(commit='fixture', dirty=False, input_sha256='a'*64, files=[])
        nix = {'graph': {'pack': {'drv': '/nix/store/'+'a'*32+'-fixture.drv', 'output': '/nix/store/'+'b'*32+'-fixture'}}}
        metrics = {'routing': 'passed'}
        manifest.write_text(json.dumps(dict(schema=1,status='succeeded',failure=None,finished_at='fixture',target=recipe.id,attempt_id=directory.name,bitstream=artifact,artifacts=[artifact],engine='nix',nix=nix,source=source,implementation_acceptance=metrics,recipe_sha256=recipe_digest(recipe),recipe=q.resolved_recipe(recipe,tool.ROOT.parent.parent),options=q.targets.effective_options(recipe,tool))))
        evidence = dict(source=q.compact_source(source), artifact=artifact, manifest=file_identity(manifest,directory), nix=nix, metrics=metrics)
        patch.object(q,'identity',return_value=source).start()
        patch.object(q, 'current_qualification_graph', return_value={'graph': nix['graph']}).start()
        with patch.object(q,'build_evidence',return_value=(bit,evidence)), patch.object(q,'run_check',side_effect=self.check):
            record, data = q.qualify_one(tool,recipe,existing=manifest)
        self.assertTrue(q.software_passed(data))
        return record,bit

    def test_semantic_qualification_replays_across_host_provenance_changes(self):
        record, bit = self.ready_record(self.blink)
        original = record.read_bytes()
        with patch.object(q, 'identity', return_value={'input_sha256': 'b'*64, 'dirty': False, 'commit': 'new-host-commit'}):
            _, verified = q.verify_qualification(tool, self.blink, record)
            self.assertEqual(verified, bit)
            q.observation_context(tool, record)
        self.assertEqual(record.read_bytes(), original)
        with patch.object(q, 'identity', return_value={'input_sha256': 'b'*64, 'dirty': True}):
            with self.assertRaisesRegex(q.QualificationError, 'clean recorded and current inputs'):
                q.observation_context(tool, record)
        with patch.object(q, 'semantic_qualification', return_value={'schema': 1, 'files': [], 'sha256': 'b'*64}):
            with self.assertRaisesRegex(q.QualificationError, 'semantic inputs differ'):
                q.verify_qualification(tool, self.blink, record)
        with patch.object(q, 'current_qualification_graph', return_value={'graph': {'pack': {'drv': 'changed'}}}):
            with self.assertRaisesRegex(q.QualificationError, 'graph differs'):
                q.verify_qualification(tool, self.blink, record)
        data = q.read_json(record)
        log = record.parent/data['behavioral']['checks']['blink-native']['log']['path']
        log.write_text('forged transcript')
        with self.assertRaisesRegex(q.QualificationError, 'evidence identity mismatch'):
            q.verify_qualification(tool, self.blink, record)

    def test_legacy_qualification_without_semantic_inventory_fails_closed(self):
        record, _ = self.ready_record(self.blink)
        data = q.read_json(record)
        del data['semantic_qualification']
        q.atomic_json(record, data)
        with patch.object(q, 'identity', return_value={'input_sha256': 'b'*64, 'dirty': False}):
            with self.assertRaisesRegex(q.QualificationError, 'qualification inputs differ'):
                q.verify_qualification(tool, self.blink, record)

    def test_write_preflight_and_execution_update_exact_record(self):
        from test_flash_write_runner import FakeTransport
        from flash_write_runner import canonical, digest, plan
        recipe = self.registry.resolve('examples/flash-spi-write')
        record, bit = self.ready_record(recipe)
        data = q.read_json(record)
        data['engine'] = 'nix'
        t = FakeTransport()
        t.validate_uart = Mock()
        args = (recipe.id, data['build']['artifact']['sha256'], 'serial', '/dev/fake')
        authorization = digest(canonical(plan(*args, t.before, t.before, t.registers, quad=False)))
        original = record.read_bytes()
        with patch.object(q, 'observation_context', return_value=(recipe, data, bit)), patch.object(p, 'board_lease', return_value=nullcontext()) as lease, patch('flash_write_transport.Transport', return_value=t), patch('flash_write_runner.set_flash_write_pending') as pending, patch('programming.activity.activity', side_effect=lambda *a, **kw: nullcontext(lambda *a, **kw: None)):
            self.assertEqual(q.load_and_check(tool, record, 'serial', '/dev/fake', flash_preflight=True), 0)
            self.assertEqual(record.read_bytes(), original)
            self.assertEqual(t.events, ['backup','repeat'])
            pending.assert_not_called()
            self.assertEqual(q.load_and_check(tool, record, 'serial', '/dev/fake', authorize_flash_write=authorization), 0)
            self.assertEqual(q.read_json(record)['physical']['tests']['scratch-persistence']['status'], 'passed')
            self.assertEqual([call.args[0] for call in pending.call_args_list], [True,False])
            self.assertEqual(lease.call_count, 2)
        self.no_hardware.assert_not_called()

    def test_write_options_reject_nonwrite_and_missing_quad_permission(self):
        with patch.object(q, 'observation_context', return_value=(self.blink, {}, None)), patch.object(p, 'board_lease') as lease, patch.object(q, 'edit_record', return_value=nullcontext()):
            with self.assertRaisesRegex(ValueError, 'reviewed flash write target'):
                q.load_and_check(tool, self.root/'unused.json', 'serial', '/dev/fake', flash_preflight=True)
            lease.assert_not_called()
        recipe = self.registry.resolve('examples/flash-qspi-write')
        with patch.object(p, 'board_lease') as lease:
            with self.assertRaisesRegex(ValueError, 'separate CR'):
                q.qualify_flash_write(tool, self.root/'unused.json', recipe, {'engine':'nix'}, None, 'serial', '/dev/fake', preflight=False, authorization='a'*64, authorize_flash_register=False)
            lease.assert_not_called()

    def test_human_observation_is_enough_and_never_loads(self):
        record, bit = self.ready_record(self.blink)
        self.assertEqual(q.record_observation(tool,record,bit,'blink-visible','passed','LD0 blinks at 1 Hz; other LEDs dark'),0)
        data = q.read_json(record)
        self.assertEqual(data['physical']['status'],'passed')
        self.assertEqual(data['physical']['tests']['blink-visible']['status'],'passed')
        self.no_hardware.assert_not_called()

    def test_wrong_artifact_unknown_item_and_blank_observation_rejected(self):
        record, bit = self.ready_record(self.blink)
        wrong = self.root/'wrong.bit'; wrong.write_bytes(b'wrong')
        for artifact,test,note in [(wrong,'blink-visible','ok'),(bit,'unknown','ok'),(bit,'blink-visible','   ')]:
            with self.assertRaises(q.QualificationError):
                q.record_observation(tool,record,artifact,test,'passed',note)
        self.assertEqual(q.read_json(record)['physical']['status'],'pending')

    def test_guarded_load_leaves_visual_test_pending(self):
        record, bit = self.ready_record(self.blink)
        self.no_hardware.side_effect = None
        self.no_hardware.return_value = {'idcode':'0x0362d093'}
        with patch.object(p,'board_lease',return_value=nullcontext()) as lease:
            self.assertEqual(q.load_and_check(tool,record,'ABC123'),0)
        lease.assert_called_once()
        self.assertEqual(self.no_hardware.call_args.args[2].read_bytes(),bit.read_bytes())
        data = q.read_json(record)
        self.assertEqual(data['physical']['load']['status'],'passed')
        self.assertEqual(data['physical']['status'],'pending')

    def test_failed_load_not_a_physical_pass(self):
        record, bit = self.ready_record(self.blink)
        self.no_hardware.side_effect = ValueError('DONE not asserted')
        with patch.object(p,'board_lease',return_value=nullcontext()), self.assertRaisesRegex(ValueError,'DONE'):
            q.load_and_check(tool,record,'ABC123')
        self.assertEqual(q.read_json(record)['physical']['status'],'failed')

    def test_automated_uart_mismatch_is_failure(self):
        record, bit = self.ready_record(self.uart)
        self.no_hardware.side_effect = None
        self.no_hardware.return_value = {'idcode':'0x0362d093'}
        self.no_uart.side_effect = None
        self.no_uart.return_value = (False, {'received_hex':'00'})
        with patch.object(p,'board_lease',return_value=nullcontext()):
            self.assertEqual(q.load_and_check(tool,record,'ABC123','/dev/cu.mock'),1)
        self.assertEqual(q.read_json(record)['physical']['status'],'failed')

    def test_substituted_checklist_artifact_rejected_before_hardware(self):
        record, bit = self.ready_record(self.blink)
        wrong = bit.parent/'other.bit'
        wrong.write_bytes(bit.read_bytes()+b'unrelated design')
        data = q.read_json(record)
        data['build']['artifact'] = file_identity(wrong,bit.parent)
        q.atomic_json(record,data)
        with patch.object(p,'board_lease') as lease:
            with self.assertRaisesRegex(q.QualificationError,'differs from published'):
                q.load_and_check(tool,record,'ABC123')
            with self.assertRaisesRegex(q.QualificationError,'differs from published'):
                q.record_observation(tool,record,wrong,'blink-visible','passed','observed')
        lease.assert_not_called()
        self.no_hardware.assert_not_called()

    def test_historical_or_inconsistent_checklist_cannot_authorize_board_access(self):
        record, bit = self.ready_record(self.blink)
        original = q.read_json(record)
        manifest = bit.parent/'build-manifest.json'
        published = q.read_json(manifest)
        with patch.object(p, 'board_lease') as lease:
            for engine in ('legacy', None):
                data = dict(original, engine=engine)
                q.atomic_json(record, data)
                with self.assertRaisesRegex(q.QualificationError, 'requires Nix evidence'):
                    q.load_and_check(tool, record, 'ABC123')
            for engine in ('legacy', None):
                q.atomic_json(manifest, dict(published, engine=engine))
                data = dict(original, build=dict(original['build'], manifest=file_identity(manifest, manifest.parent)))
                q.atomic_json(record, data)
                with self.assertRaisesRegex(q.QualificationError, 'requires a Nix build manifest'):
                    q.load_and_check(tool, record, 'ABC123')
            q.atomic_json(manifest, published)
            data = dict(original, build=dict(original['build'], manifest=file_identity(manifest, manifest.parent), metrics={'forged': True}))
            q.atomic_json(record, data)
            with self.assertRaisesRegex(q.QualificationError, 'checklist Nix evidence differs'):
                q.load_and_check(tool, record, 'ABC123')
            lease.assert_not_called()
        self.no_hardware.assert_not_called()

    def test_wrong_device_snapshot_rejected_before_hardware(self):
        from implementation import acceptance
        record, bit = self.ready_record(self.blink,valid_device=False)
        original = record.read_bytes()
        with patch.object(p,'board_lease') as lease, self.assertRaisesRegex(acceptance.TimingError,'device identity mismatch'):
            q.load_and_check(tool,record,'ABC123')
        self.assertEqual(record.read_bytes(),original)
        lease.assert_not_called()
        self.no_hardware.assert_not_called()

    def test_denied_board_admission_preserves_previous_observations(self):
        from contextlib import contextmanager
        record, bit = self.ready_record(self.raster)
        for test in self.raster.physical_tests:
            q.record_observation(tool,record,bit,test.id,'passed','prior supervised result')
        original = record.read_bytes()
        @contextmanager
        def denied(*args, **kwargs):
            raise q.QualificationError('board occupied')
            yield
        with patch.object(p,'board_lease',denied), self.assertRaisesRegex(q.QualificationError,'board occupied'):
            q.load_and_check(tool,record,'ABC123',authorize_flash_register=True)
        self.assertEqual(record.read_bytes(),original)
        self.no_hardware.assert_not_called()
