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
from recipes import discover_recipes, recipe_digest

BOARD_CAMERA = {'role': 'board', 'size': [32, 16],
                'ld0_region': [0, 0, 8, 8], 'reference_region': [16, 0, 24, 8]}


class QualificationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name).resolve()
        self.registry = discover_recipes()
        self.blink = self.registry.resolve('fpgatool/blink')
        self.uart = self.registry.resolve('fpgatool/uart-echo')
        self.bars = self.registry.resolve('fpgatool/vga-1080p-bars')
        self.sim = self.registry.resolve('fpgatool/uart-text-capture')
        self.raster = self.registry.resolve('raster-engine/runtime')
        self.addCleanup(patch.stopall)
        patch.object(tool, 'BUILD_ROOT', self.root/'build').start()
        self.no_hardware = patch.object(p, 'load', side_effect=AssertionError('unexpected physical load')).start()
        self.no_uart = patch.object(p, 'uart_echo', side_effect=AssertionError('unexpected UART')).start()
        patch.object(checks,'capture_metrics',return_value=dict(size=[1920,1080],colors=2,blank_colors=1,changed_pixels=10)).start()

    def check(self, tool, recipe, name, directory):
        log = directory/(name+'.log')
        if name == 'uart-text-hdl-capture':
            log.write_text('Captured 4 frame(s): frame.png\nCaptured 4 frame(s): control/frame.png\n')
            (directory/'control').mkdir()
            capture = dict(backend='hdl',frames=4,width=1920,height=1080,elapsed_seconds=1.0)
            for relative in ('capture.json','control/capture.json'):
                (directory/relative).write_text(json.dumps(capture))
            for relative in ('frame.png','control/frame.png'):
                (directory/relative).write_bytes(b'mock png')
            pixels = dict(size=[1920,1080],colors=2,blank_colors=1,changed_pixels=10)
            (directory/'pixel-check.json').write_text(json.dumps(pixels))
            return dict(kind='hdl',argv=['mock'],log=file_identity(log,directory),assertion='four complete frames, final frame differs from no-UART control; not exact text comparison',capture=capture,evidence=[file_identity(directory/name,directory) for name in ('capture.json','frame.png','pixel-check.json','control/frame.png','control/capture.json')])
        if name == 'raster-runtime-exact-hdl':
            text = ('PASS: unchanged font: 1024 cold writes, one publication, zero post-boot active/staging writes\n'
                    'PASS: unchanged digest control, four actual replacements, 24414 verified ordered asset writes including boot, 21 exact admitted frames, 2 black frames, 47692800 verified active pixels, no faults\n')
            log.write_text(text)
            root=tool.BUILD_ROOT/'basys3'/(directory.name+'_hdl'); root.mkdir(parents=True)
            verifier=root/'reload-cycle.log'; verifier.write_text(text)
            return dict(kind='hdl',argv=['mock'],log=file_identity(log,directory),**checks.scene_metrics(text),evidence_root=root.relative_to(tool.BUILD_ROOT).as_posix(),verifier_log=file_identity(verifier,root))
        identities=sorted(checks.native_ids(name))
        log.write_text(''.join(f'{identity.rsplit(".",1)[-1]} ({identity}) ... ok\n' for identity in identities)+f'Ran {len(identities)} tests in 0.01s\nOK\n')
        argv,_=checks.native_invocation(tool,recipe,name)
        return {'kind': 'native', 'tests': len(identities), 'argv':checks.normalized_argv(tool,argv), 'log': file_identity(log, directory)}

    def review(self, recipe, record, bit):
        data={'source':{'dirty':False},'recipe_sha256':recipe_digest(recipe),'build':{'source':{'dirty':False,'input_sha256':'a'*64},'manifest':{'sha256':'b'*64},'artifact':{'sha256':sha256(bit)}}}
        review=dict(target=recipe.id,qualification_sha256=sha256(record),build_manifest_sha256='b'*64,build_input_sha256='a'*64,recipe_sha256=data['recipe_sha256'],bitstream_sha256=sha256(bit),permitted_effects=p.REVIEW_EFFECTS[recipe.id],reviewer='fixture reviewer',reviewed_at='2026-12-01T00:00:00Z',observation='mock review only')
        return data,review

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
        def run(t, r, name, directory):
            attempts.append(name)
            if len(attempts) == 1:
                raise ValueError('first failed')
            return self.check(t,r,name,directory)
        with patch.object(q.targets, 'build_target', side_effect=ValueError('build failed')), patch.object(q, 'run_check', side_effect=run):
            _, data = q.qualify_one(tool, self.raster)
        self.assertEqual(attempts, list(self.raster.qualification.checks))
        self.assertEqual(data['behavioral']['status'], 'failed')
        self.assertEqual([r['status'] for r in data['behavioral']['checks'].values()], ['failed', 'passed', 'passed'])

    def test_simulation_has_no_build_or_physical_and_fresh_record(self):
        with patch.object(q.targets, 'build_target') as builder, patch.object(q, 'run_check', side_effect=self.check):
            one, result = q.qualify_one(tool, self.sim)
            two, result2 = q.qualify_one(tool, self.sim)
        self.assertNotEqual(one, two)
        self.assertTrue(q.software_passed(result))
        self.assertTrue(q.software_passed(result2))
        self.assertEqual(result['build']['status'], 'not-applicable')
        self.assertEqual(result['physical']['status'], 'not-applicable')
        builder.assert_not_called()
        q.verify_qualification(tool, self.sim, one)
        log = one.parent/(self.sim.qualification.checks[0]+'.log')
        log.write_text('tampered')
        with self.assertRaisesRegex(q.QualificationError, 'identity mismatch'):
            q.verify_qualification(tool, self.sim, one)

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
        with patch.object(q, 'capacity_guard'), patch.object(q, 'select', return_value=[self.blink,self.sim]), patch.object(q, 'qualify_one', side_effect=[ValueError('first'), tuple(rows)]) as runner:
            self.assertEqual(q.matrix(tool, Namespace(target=None, project='fpgatool', all_targets=False,
                                                      build_manifest=None, capacity_owner_sha256='a'*64)), 1)
        self.assertEqual(runner.call_count, 2)
        self.assertEqual([call.kwargs['capacity_owner_sha256'] for call in runner.call_args_list], ['a'*64]*2)
        matrix = next((self.root/'build'/'qualification-matrices').rglob('matrix.json'))
        self.assertEqual(len(json.loads(matrix.read_text())['targets']), 2)

    def test_matrix_maintenance_transition_propagates_to_behavior_and_publication(self):
        old,new='a'*64,'b'*64
        owners=[]
        def guard(owner):owners.append(owner)
        def consumer(tool,recipe,check,directory,**context):
            self.assertEqual(owners[-1],new)
            return self.check(tool,recipe,check,directory)
        with patch.object(q,'capacity_guard',side_effect=guard),patch.object(q,'select',return_value=[self.sim,self.sim]),patch('storage_policy.read_capacity_owner',side_effect=[(json.dumps({'decision':'maintenance-only','peak_bytes':4_000_000_000}),old),(json.dumps({'decision':'admitted'}),new)]),patch('storage_reclaim.prepare_admission',return_value=new) as prepare,patch.object(q,'run_check',side_effect=consumer):
            self.assertEqual(q.matrix(tool,Namespace(target=None,project='fpgatool',all_targets=False,build_manifest=None,capacity_owner_sha256=old)),0)
        self.assertEqual(prepare.call_count,1)
        self.assertEqual(owners[0],old);self.assertTrue(all(x==new for x in owners[1:]))

    def test_unknown_checks_and_skips_fail(self):
        with self.assertRaisesRegex(q.QualificationError, 'unsupported behavioral'):
            checks.run_check(tool, self.sim, 'unknown', self.root)
        for output in ['Ran 0 tests in 0s\nOK', 'Ran 2 tests in 0s\nOK (skipped=1)', 'Ran 1 test in 0s\nFAILED', 'OK']:
            with self.subTest(output=output), self.assertRaises(q.QualificationError):
                checks.unittest_evidence(output,{'sample.Example.test_one'})
        self.assertEqual(checks.unittest_evidence('test_one (sample.Example.test_one) ... ok\nRan 1 test in 0s\nOK',{'sample.Example.test_one'}), {'tests':1})

    def test_physical_authorization_is_explicit(self):
        with patch.object(q, 'load_plan') as load:
            with self.assertRaisesRegex(q.QualificationError, 'authorize'):
                q.physical_batch(tool, self.root/'nonexistent', authorized=False)
            load.assert_not_called()
        self.no_hardware.assert_not_called()

    def test_reject_destructive_unknown_and_missing_uart_port(self):
        p.validate_plan(tool, self.blink, self.blink.physical_tests, 'ABC123', None, board_camera=BOARD_CAMERA)
        p.validate_plan(tool, self.uart, self.uart.physical_tests, 'ABC123', '/dev/cu.mock')
        with self.assertRaisesRegex(q.QualificationError, 'flash'):
            p.validate_plan(tool, self.raster, self.raster.physical_tests, 'ABC123', None)
        with self.assertRaisesRegex(q.QualificationError, 'UART'):
            p.validate_plan(tool, self.uart, self.uart.physical_tests, 'ABC123', None)
        with self.assertRaisesRegex(q.QualificationError, 'reviewed'):
            p.validate_plan(tool, self.sim, [], 'ABC123', None)

    def test_six_peripheral_targets_have_reviewed_bounded_adapters(self):
        names = ('blink', 'led-chaser', 'uart-echo', 'mouse-demo', 'kitchen-sink-monolithic', 'fault-reporter-demo')
        for name in names:
            with self.subTest(target=name):
                recipe = self.registry.resolve('fpgatool/'+name)
                uart = name in ('uart-echo', 'kitchen-sink-monolithic')
                port = '/dev/cu.mock' if uart else None
                board_camera = BOARD_CAMERA if name == 'blink' else None
                self.assertTrue(recipe.qualification.checks)
                for check in recipe.qualification.checks:
                    if name == 'led-chaser':
                        self.assertEqual(check, 'user-io-linked')
                        self.assertEqual(recipe.machine, 'user-io')
                        self.assertNotIn(check, checks.NATIVE)
                    else:
                        self.assertEqual(checks.NATIVE[check][0], recipe.id)
                        self.assertTrue(checks.native_ids(check))
                self.assertEqual(dict(recipe.acceptance.clocks), dict(board=100.0, pixel=148.5) if name == 'kitchen-sink-monolithic' else dict(board=100.0))
                self.assertEqual(recipe.implementation.seed, 1)
                self.assertEqual(recipe.implementation.timing_model, 'pinned-default')
                self.assertEqual(sum(t.kind == 'automated' for t in recipe.physical_tests),
                                 int(uart or board_camera is not None))
                self.assertTrue(all(not t.destructive and not t.operations for t in recipe.physical_tests))
                p.validate_plan(tool, recipe, recipe.physical_tests, 'ABC123', port, board_camera=board_camera)
                with self.assertRaisesRegex(q.QualificationError, 'physical entry|user IO physical profile'):
                    p.validate_plan(tool, replace(recipe, entry=ROOT/'examples/flash_spi_write.py'), recipe.physical_tests, 'ABC123', port)
                with self.assertRaisesRegex(q.QualificationError, 'flash register'):
                    p.validate_plan(tool, recipe, recipe.physical_tests, 'ABC123', port, flash_register_authorization=p.QUAD_ENABLE_SCOPE, authorize_flash_register=True)
                if uart:
                    with self.assertRaisesRegex(q.QualificationError, 'UART'):
                        p.validate_plan(tool, recipe, recipe.physical_tests, 'ABC123', None)
                wrong = replace(recipe.physical_tests[0], kind='automated', assertion='unknown')
                with self.assertRaisesRegex(q.QualificationError, 'unsupported physical assertion|unreviewed user IO physical stimulus'):
                    p.validate_plan(tool, recipe, [wrong], 'ABC123', port)
        self.no_hardware.assert_not_called()
        self.no_uart.assert_not_called()

    def test_unattended_vga_is_pending_and_not_loaded(self):
        plan = self.root/'plan.json';plan.write_text('{}')
        bit = self.root/'mock.bit';bit.write_bytes(b'mock')
        record = self.root/'record.json';record.write_text('{}')
        item = {'qualification_sha256':sha256(record),'bitstream_sha256':sha256(bit),'tests':['blink-visible'],'uart_port':None}
        data, review = self.review(self.blink,record,bit)
        item['firmware_review']=review
        selected = [test for test in self.blink.physical_tests if test.id in item['tests']]
        prepared = [(item,self.blink,record,data,bit,selected)]
        item['qualification']=str(record)
        plan_data = {'schema':1,'operator':'test','serial':'ABC','seconds':30,'leave_volatile_running':True,'items':[item]}
        plan.write_text(json.dumps(plan_data))
        with patch.object(q,'load_plan',return_value=(plan_data,prepared)), patch.object(q,'verify_qualification',return_value=(data,bit)), patch.object(p,'board_lease',return_value=nullcontext()), patch('implementation.acceptance.check_device'):
            self.assertEqual(q.physical_batch(tool,plan,authorized=True,confirm_firmware_review=True),2)
        self.no_hardware.assert_not_called()
        physical_record=next((self.root/'build'/'physical-qualification').rglob('physical.json'))
        data=json.loads(physical_record.read_text())
        self.assertEqual(data['targets'][0]['tests']['blink-visible']['status'],'pending')
        self.assertEqual(data['final_state'],'unchanged by runner')
        retained,started,finished=p.validate_session(data,physical_record,q.verify_file,q.read_json)
        self.assertEqual(retained,plan_data)
        self.assertLessEqual(started,finished)
        self.assertEqual(data['authorization_sha256'],sha256(plan))

    def test_unattended_blink_camera_retains_replayable_evidence(self):
        from copy import deepcopy
        from uuid import uuid4
        from PIL import Image, ImageDraw

        recipe = self.blink
        record = self.root/'qualification.json'
        record.write_text(json.dumps({'target': recipe.id}))
        bit = self.root/'blink.bit'
        bit.write_bytes(b'mock')
        data, review = self.review(recipe, record, bit)
        source = dict(commit='a'*40, dirty=False, input_sha256='b'*64)
        data.update(source=source, attempt_id='mock-camera-qualification',
                    behavioral={'status': 'passed', 'checks': {}})
        data['build']['source']['commit'] = source['commit']
        item = dict(qualification=str(record), qualification_sha256=sha256(record),
                    bitstream_sha256=sha256(bit), tests=[q.camera.ASSERTION],
                    uart_port=None, firmware_review=review)
        plan = dict(schema=1, operator='test', serial='ABC', seconds=60,
                    leave_volatile_running=True, items=[item])
        path = self.root/'plan.json'
        path.write_text(json.dumps(plan))
        with (patch.object(q, 'verify_qualification', return_value=(data, bit)),
              patch.object(p, 'board_lease') as lease):
            with self.assertRaisesRegex(q.QualificationError, 'explicit role'):
                q.physical_batch(tool, path, authorized=True, confirm_firmware_review=True)
            lease.assert_not_called()
        item['board_camera'] = BOARD_CAMERA
        path.write_text(json.dumps(plan))
        capture_dir = self.root/'captures'
        capture_dir.mkdir(mode=0o700)
        device = dict(load_log={'sha256': '1'*64})
        frames = []

        def take_frame(_deadline):
            self.no_hardware.assert_called_once()
            number = len(frames)
            photo = Image.new('L', BOARD_CAMERA['size'], color=20 + number * 2)
            draw = ImageDraw.Draw(photo)
            draw.rectangle((0, 0, 7, 7), fill=248 if number % 2 == 0 else 95)
            draw.rectangle((16, 0, 23, 7), fill=253)
            original = capture_dir/f'board-{uuid4()}.jpg'
            photo.save(original, quality=95)
            original.chmod(0o600)
            frames.append(original)
            return dict(camera='board', filename=str(original), width=32, height=16,
                        byte_count=original.stat().st_size, sha256=sha256(original),
                        captured_at=q.camera.wall_time().replace(microsecond=0).isoformat())

        self.no_hardware.side_effect = None
        self.no_hardware.return_value = device
        with (patch.object(q, 'verify_qualification', return_value=(data, bit)),
              patch.object(p, 'board_lease', return_value=nullcontext()) as lease,
              patch('implementation.acceptance.check_device'),
              patch.object(q.camera.applepie, 'app_directory', return_value=self.root),
              patch.object(q.camera.applepie, 'capture_board', side_effect=take_frame),
              patch.object(q.camera.time, 'sleep')):
            self.assertEqual(q.physical_batch(tool, path, authorized=True, confirm_firmware_review=True), 2)
            self.assertEqual(lease.call_args.args[1]['targets'][0]['board_camera'], BOARD_CAMERA)
        result = next(tool.BUILD_ROOT.rglob('physical.json'))
        session = q.read_json(result)
        row, = session['targets']
        evidence = row['tests'][q.camera.ASSERTION]['assertion']
        self.assertEqual(row['tests'][q.camera.ASSERTION]['status'], 'passed')
        self.assertEqual(row['tests']['blink-visible']['status'], 'pending')
        self.assertEqual(len(frames), 6)
        directory = result.parent/'fpgatool__blink'
        finished = p.instant(session['finished_at'])
        self.assertTrue(q.camera.validate_evidence(evidence, BOARD_CAMERA, row, directory, finished, q.verify_file))
        bad = deepcopy(evidence)
        bad['binding']['bitstream_sha256'] = 'f'*64
        with self.assertRaisesRegex(q.QualificationError, 'bind'):
            q.camera.validate_evidence(bad, BOARD_CAMERA, row, directory, finished, q.verify_file)
        bad = deepcopy(evidence)
        bad['frames'][0]['captured_at'] = '2026-01-01T00:00:00+00:00'
        with self.assertRaisesRegex(q.QualificationError, 'post-load request window'):
            q.camera.validate_evidence(bad, BOARD_CAMERA, row, directory, finished, q.verify_file)
        with tempfile.TemporaryDirectory(dir=tool.ROOT.parent.parent) as tmp:
            fixture = Path(tmp)/'target.toml'
            fixture.write_bytes(recipe.path.read_bytes())
            registry = Mock()
            registry.resolve.return_value = replace(recipe, path=fixture)
            with (patch.object(q, 'discover_recipes', return_value=registry),
                  patch.object(q, 'verify_qualification', return_value=(data, bit)),
                  patch.object(q, 'identity', return_value=source),
                  patch('build_manifest.git_bytes', return_value=b'commit'),
                  patch.object(p, 'verify_loaded_device')):
                self.assertEqual(q.promote(tool, record, result), 0)
                baseline = fixture.parent/'baselines'/'mock-camera-qualification.json'
                promoted = q.read_json(baseline)['physical']
                self.assertEqual(promoted['status'], 'pending')
                self.assertEqual(promoted['tests'][q.camera.ASSERTION]['status'], 'passed')
                first = directory/evidence['frames'][0]['file']['path']
                first.write_bytes(b'changed')
                with self.assertRaisesRegex(q.QualificationError, 'identity mismatch'):
                    q.promote(tool, record, result)

    def test_human_attestation_explicit(self):
        import time
        from datetime import timedelta
        started=p.now(); until=started+timedelta(seconds=2)
        with patch.object(q, 'read_observation', return_value='{"verdict":"passed","observation":"LD0 blinked 5 times in 5 seconds"}'):
            result=q.human_observation(self.blink.physical_tests[-1],time.monotonic()+2,'operator',started,until)
        self.assertEqual(result['attestation']['operator'],'operator')
        self.assertEqual(result['status'],'passed')
        for operator,observation in (('operator',' \t'),(' ','actual observation')):
            with patch.object(q, 'read_observation', return_value=json.dumps({'verdict':'passed','observation':observation})), self.assertRaisesRegex(q.QualificationError,'invalid human attestation'):
                q.human_observation(self.blink.physical_tests[-1],time.monotonic()+2,operator,started,until)
        with patch.object(q.io_select,'select',return_value=([],[],[])):
            self.assertEqual(q.human_observation(self.blink.physical_tests[-1],time.monotonic()+2,'operator',started,until)['status'],'pending')

    def test_partial_operator_line_respects_deadline(self):
        import os
        import time

        reader, writer = os.pipe()
        try:
            os.write(writer, b'{"verdict":')
            with os.fdopen(reader) as stream, patch.object(q.sys, 'stdin', stream):
                self.assertIsNone(q.read_observation(time.monotonic() + 0.05))
        finally:
            os.close(writer)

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

    def test_automated_physical_pass_and_failure_are_independent(self):
        plan = self.root/'plan.json'; plan.write_text('{}')
        bit = self.root/'mock.bit'; bit.write_bytes(b'mock')
        record = self.root/'record.json'; record.write_text('{}')
        item = {'qualification_sha256':sha256(record), 'bitstream_sha256':sha256(bit),
                'tests':['echo-bytes'], 'uart_port':'/dev/cu.mock'}
        data, review = self.review(self.uart,record,bit)
        item['firmware_review']=review
        prepared = [(item,self.uart,record,data,bit,self.uart.physical_tests)]
        item['qualification']=str(record)
        plan_data = {'schema':1,'operator':'test','serial':'ABC','seconds':30,'leave_volatile_running':True,'items':[item]}
        plan.write_text(json.dumps(plan_data))
        for ok in (True,False):
            with self.subTest(ok=ok), patch.object(q,'load_plan',return_value=(plan_data,prepared)), patch.object(q,'verify_qualification',return_value=(data,bit)), patch.object(p,'board_lease',return_value=nullcontext()), patch('implementation.acceptance.check_device'), patch.object(p,'load',return_value={'idcode':'0x0362d093','mode':'volatile-sram'}) as load, patch.object(p,'uart_echo',return_value=(ok,{'assertion':'uart-echo','sent_hex':'414e414e4121','received_hex':'414e414e4121' if ok else '00','baud':115200,'format':'8-N-1'})) as uart:
                self.assertEqual(q.physical_batch(tool,plan,authorized=True,confirm_firmware_review=True),0 if ok else 1)
                load.assert_called_once(); uart.assert_called_once()
                self.assertEqual(load.call_args.args[2].read_bytes(), b'mock')
        records = list((self.root/'build'/'physical-qualification').rglob('physical.json'))
        self.assertEqual({json.loads(f.read_text())['status'] for f in records},{'passed','failed'})
        for path in records:
            p.validate_session(json.loads(path.read_text()),path,q.verify_file,q.read_json)

    def test_elapsed_human_timeout_preserves_pending_batch(self):
        import time
        from datetime import timedelta
        plan_path=self.root/'plan.json'
        prepared=[]; items=[]
        for recipe in (self.blink,self.uart):
            record=self.root/(recipe.id.split('/')[-1]+'.json'); record.write_text(json.dumps({'target':recipe.id}))
            bit=record.with_suffix('.bit');bit.write_bytes(b'mock')
            data,review=self.review(recipe,record,bit)
            selected = [test for test in recipe.physical_tests if test.assertion != q.camera.ASSERTION]
            item=dict(qualification=str(record),qualification_sha256=sha256(record),bitstream_sha256=sha256(bit),tests=[t.id for t in selected],uart_port='/dev/cu.mock' if recipe==self.uart else None,firmware_review=review)
            items.append(item);prepared.append((item,recipe,record,data,bit,selected))
        plan=dict(schema=1,operator='operator',serial='ABC',seconds=2,leave_volatile_running=True,items=items)
        plan_path.write_text(json.dumps(plan))
        verified={entry[2]:(entry[3],entry[4]) for entry in prepared}
        # Advance a deterministic clock through the actual select timeout.
        # Both wall and monotonic time advance; finalization takes additional
        # time, and the next target must not start a hardware operation.
        clock=[100.0]; epoch=p.now()
        def monotonic(): return clock[0]
        def wall(): return epoch+timedelta(seconds=clock[0]-100)
        def wait(read,write,errors,timeout):
            self.assertGreater(timeout,0)
            clock[0]+=timeout+0.05
            return [],[],[]
        with patch.object(q,'load_plan',return_value=(plan,prepared)),patch.object(q,'verify_qualification',side_effect=lambda t,r,path:verified[path]),patch.object(p,'board_lease',return_value=nullcontext()),patch('implementation.acceptance.check_device'),patch.object(p,'load',return_value={'idcode':'0x0362d093','mode':'volatile-sram'}) as load,patch.object(q.time,'monotonic',side_effect=monotonic),patch.object(p,'now',side_effect=wall),patch.object(q.io_select,'select',side_effect=wait) as select:
            self.assertEqual(q.physical_batch(tool,plan_path,authorized=True,interactive=True,confirm_firmware_review=True),2)
            select.assert_called_once();load.assert_called_once()
            self.assertEqual(load.call_args.args[-1],101.5)
            path=next((tool.BUILD_ROOT/'physical-qualification').rglob('physical.json'))
            session=json.loads(path.read_text());p.validate_session(session,path,q.verify_file,q.read_json)
        self.assertEqual(session['status'],'pending')
        self.assertEqual(session['targets'][0]['tests']['blink-visible']['status'],'pending')
        self.assertIn('deadline',session['targets'][0]['tests']['blink-visible']['reason'])
        self.assertEqual(session['targets'][1]['status'],'pending')
        self.assertNotIn('device',session['targets'][1])
        self.assertGreater(clock[0],101.5);self.assertLess(clock[0],102)
        self.no_uart.assert_not_called()

    def test_uart_evidence_strict_execution_and_promotion(self):
        from copy import deepcopy
        recipe=self.uart
        record=self.root/'qualification.json';record.write_text(json.dumps({'target':recipe.id}))
        bit=self.root/'echo.bit';bit.write_bytes(b'xc7a35tcpg236-1'+bytes.fromhex('aa995566300180010362d093'))
        data,review=self.review(recipe,record,bit)
        source=dict(commit='a'*40,dirty=False,input_sha256='b'*64)
        data.update(source=source,attempt_id='mock-uart-qualification',behavioral={'status':'not-applicable','checks':{}},physical=q.physical_tests(recipe))
        data['build']['source']['commit']='a'*40
        item=dict(qualification=str(record),qualification_sha256=sha256(record),bitstream_sha256=sha256(bit),tests=['echo-bytes'],uart_port='/dev/cu.mock',firmware_review=review)
        plan=dict(schema=1,operator='operator',serial='ABC',seconds=30,leave_volatile_running=True,items=[item]);plan_path=self.root/'plan.json';plan_path.write_text(json.dumps(plan))
        prepared=[(item,recipe,record,data,bit,recipe.physical_tests)]
        valid=dict(assertion='uart-echo',sent_hex='414e414e4121',received_hex='414e414e4121',baud=115200,format='8-N-1')
        invalid=[{k:v for k,v in valid.items() if k!=field} for field in valid]
        invalid.extend(dict(valid,**change) for change in ({'baud':9600,'format':'7-E-2'},{'baud':115200.0},{'format':'8-E-1'},{'assertion':'other'},{'sent_hex':'00'},{'received_hex':'xyz'},{'received_hex':'00'*8},{'extra':True}))
        for evidence in invalid:
            with self.subTest(evidence=evidence),self.assertRaises(q.QualificationError):p.validate_uart_assertion(evidence)
        self.assertFalse(p.validate_uart_assertion(dict(valid,received_hex='')))
        self.assertFalse(p.validate_uart_assertion(dict(valid,received_hex=valid['sent_hex']+'00')))
        self.assertTrue(p.validate_uart_assertion(valid))
        def load(t,r,snapshot,directory,serial,deadline):
            (directory/'detect.log').write_text('index 0:\n idcode 0x362d093\n')
            (directory/'volatile-load.log').write_text('ir: 1 isc_done 1 isc_ena 0 init 1 done 1\n')
            return dict(idcode='0x0362d093',part='xc7a35tcpg236-1',mode='volatile-sram',detect_log=file_identity(directory/'detect.log',directory),load_log=file_identity(directory/'volatile-load.log',directory))
        with patch.object(q,'load_plan',return_value=(plan,prepared)),patch.object(q,'verify_qualification',return_value=(data,bit)),patch.object(p,'board_lease',return_value=nullcontext()),patch.object(p,'load',side_effect=load):
            for evidence in (dict(valid,baud=9600,format='7-E-2'),dict(valid,received_hex='00'),{k:v for k,v in valid.items() if k!='format'}):
                with patch.object(p,'uart_echo',return_value=(True,evidence)):
                    self.assertEqual(q.physical_batch(tool,plan_path,authorized=True,confirm_firmware_review=True),1)
            with patch.object(p,'uart_echo',return_value=(True,valid)):
                self.assertEqual(q.physical_batch(tool,plan_path,authorized=True,confirm_firmware_review=True),0)
        path=next(path for path in (tool.BUILD_ROOT/'physical-qualification').rglob('physical.json') if json.loads(path.read_text())['status']=='passed')
        session=json.loads(path.read_text())
        with tempfile.TemporaryDirectory(dir=tool.ROOT.parent.parent) as tmp:
            fixture=Path(tmp)/'target.toml';fixture.write_bytes(recipe.path.read_bytes());registered=replace(recipe,path=fixture)
            registry=Mock();registry.resolve.return_value=registered
            with patch.object(q,'verify_qualification',return_value=(data,bit)),patch.object(q,'identity',return_value=source),patch.object(q,'discover_recipes',return_value=registry),patch('build_manifest.git_bytes',return_value=b'commit'):
                for evidence in [*invalid,dict(valid,received_hex='00'),dict(valid,received_hex=valid['sent_hex']+'00')]:
                    bad=deepcopy(session);bad['targets'][0]['tests']['echo-bytes']['assertion']=evidence;path.write_text(json.dumps(bad))
                    with self.subTest(promotion=evidence),self.assertRaises(q.QualificationError):q.promote(tool,record,path)
                    self.assertFalse((fixture.parent/'baselines').exists())
                path.write_text(json.dumps(session))
                self.assertEqual(q.promote(tool,record,path),0)
                baseline=json.loads(next((fixture.parent/'baselines').glob('*.json')).read_text())
                self.assertEqual(baseline['physical']['status'],'passed')
                self.assertEqual(baseline['physical']['tests']['echo-bytes']['assertion'],valid)

    def test_podman_vivado_build_qualifies_without_legacy_transfer(self):
        from vivado_backend import PHASES, REPORTS, phase_records

        recipe = self.registry.resolve('fpgatool/blink-vivado')
        workspace = tool.ROOT.parent.parent
        phases = ''.join(f'{name}\t0\t1\n' for name in PHASES)
        logs = ('implement-podman.log', 'bitstream-podman.log')
        for name in (*REPORTS, 'bitstream.log', 'bitstream.jou', *logs):
            (self.root/name).write_text('Vivado v2024.2 (64-bit)\n')
        (self.root/'phases.tsv').write_text(phases)
        bit = self.root/'blink.bit'
        bit.write_bytes(b'b\x00\x0c7a35tcpg236\x00' + bytes.fromhex('aa995566300180010362d093'))
        source = dict(commit='test', dirty=False, files=[], input_sha256=q.digest([]))
        manifest = self.root/'build-manifest.json'
        names = ('source-identity', 'podman', 'elaborate', 'nix-closure', 'stage-rtl',
                 'vivado-batch', 'collect-implementation', 'acceptance', 'pack',
                 'device-identity-and-publish', 'verify-result')
        pins = tool.lock_config()
        manifest.write_text(json.dumps(dict(
            schema=1, status='succeeded', failure=None, finished_at='test', attempt_id=self.root.name,
            target=recipe.id, recipe_sha256=recipe_digest(recipe), recipe=q.resolved_recipe(recipe, workspace),
            options=q.targets.effective_options(recipe, tool), source=source,
            stages=[dict(name=name, status='passed') for name in names] + phase_records(phases),
            implementation_acceptance={}, bitstream=file_identity(bit, self.root),
            artifacts=[file_identity(path, self.root) for path in self.root.iterdir()],
            toolchain=dict(pins=pins, pipelinec_revision=pins['pipelinec']['rev'],
                           pipelinec_inputs=['test'], vivado='Vivado v2024.2 (64-bit)',
                           vivado_podman_image='a'*64))))
        with (patch.object(q, 'source_identity', return_value=source),
              patch('vivado_backend.implementation_evidence', return_value={})):
            self.assertEqual(q.build_evidence(tool, recipe, manifest)[0], bit)
            (self.root/logs[0]).write_text('tampered')
            with self.assertRaisesRegex(q.QualificationError, 'identity mismatch'):
                q.build_evidence(tool, recipe, manifest)

    def test_vivado_physical_snapshot_and_replay_use_native_header(self):
        recipe = self.registry.resolve('fpgatool/blink-vivado')
        p.validate_plan(tool, recipe, recipe.physical_tests, 'ABC', None)
        record = self.root/'qualification.json'
        record.write_text(json.dumps({'target': recipe.id}))
        bit = self.root/'blink.bit'
        bit.write_bytes(b'b\x00\x0c7a35tcpg236\x00' + bytes.fromhex('aa995566300180010362d093'))
        data, review = self.review(recipe, record, bit)
        item = dict(qualification=str(record), qualification_sha256=sha256(record),
                    bitstream_sha256=sha256(bit), tests=['blink-visible'], uart_port=None,
                    firmware_review=review)
        plan = dict(schema=1, operator='operator', serial='ABC', seconds=30,
                    leave_volatile_running=True, items=[item])
        plan_path = self.root/'plan.json'
        plan_path.write_text(json.dumps(plan))
        prepared = [(item, recipe, record, data, bit, recipe.physical_tests)]

        def load(_tool, _recipe, snapshot, directory, _serial, _deadline):
            self.assertEqual(snapshot.read_bytes(), bit.read_bytes())
            detect = directory/'detect.log'
            detect.write_text('index 0:\n idcode 0x362d093\n')
            config = directory/'volatile-load.log'
            config.write_text('ir: 1 isc_done 1 isc_ena 0 init 1 done 1\n')
            return dict(idcode='0x0362d093', part='xc7a35tcpg236-1', mode='volatile-sram',
                        detect_log=file_identity(detect, directory), load_log=file_identity(config, directory))

        with (patch.object(q, 'load_plan', return_value=(plan, prepared)),
              patch.object(q, 'verify_qualification', return_value=(data, bit)),
              patch.object(p, 'board_lease', return_value=nullcontext()),
              patch.object(p, 'load', side_effect=load) as programmer,
              patch.object(q, 'human_observation', return_value={'status': 'passed'})):
            self.assertEqual(q.physical_batch(tool, plan_path, authorized=True, interactive=True,
                                              confirm_firmware_review=True), 0)
            programmer.assert_called_once()
        path = next((tool.BUILD_ROOT/'physical-qualification').rglob('physical.json'))
        target = json.loads(path.read_text())['targets'][0]
        directory = programmer.call_args.args[3]
        replayed = p.verify_loaded_device(tool, recipe, directory, target['device'],
                                          target['programmed_bitstream'], 'ABC',
                                          data['build']['artifact'], q.verify_file)
        self.assertEqual(replayed['part'], 'xc7a35tcpg236-1')

    def test_wrong_authorized_hash_rejected_before_lease(self):
        record = self.root/'record.json'; record.write_text(json.dumps({'target':self.blink.id}))
        plan = self.root/'plan.json'
        plan.write_text(json.dumps({'schema':1,'operator':'test','serial':'ABC','seconds':30,'leave_volatile_running':True,
            'items':[{'qualification':str(record),'qualification_sha256':'0'*64,'bitstream_sha256':'1'*64,'tests':['blink-visible'],'uart_port':None,'firmware_review':{}}]}))
        with patch.object(p,'board_lease') as lease, self.assertRaisesRegex(q.QualificationError, 'qualification digest mismatch'):
            q.physical_batch(tool,plan,authorized=True)
        lease.assert_not_called()

    def test_loader_device_and_done_evidence(self):
        import time
        # Recover the unmocked adapter; programmer subprocesses remain mocked.
        patch.stopall()
        deadline = time.monotonic()+30
        bit = self.root/'blink.bit'; bit.write_bytes(b'mock')
        detect = 'empty\nindex 0:\n\tidcode 0x362d093\n'
        done = 'Load SRAM: 100.00%\nDone\nir: 1 isc_done 1 isc_ena 0 init 1 done 1\n'
        with patch('applepie.operation', return_value=nullcontext()), patch.object(tool,'openfpgaloader_command',return_value=['openFPGALoader','--board','basys3','--bitstream',str(bit)]), patch.object(p,'transcript',side_effect=[(detect,{}),(done,{})]) as transcript:
            result = p.load(tool,self.blink,bit,self.root,'ABC123',deadline)
        self.assertEqual(result['idcode'],'0x0362d093')
        self.assertEqual(transcript.call_args_list[0].args[0],['openFPGALoader','--board','basys3','--ftdi-serial','ABC123','--detect'])
        self.assertNotIn('-f',transcript.call_args_list[1].args[0])
        for invalid in ('index 0:\n idcode 0x12345678\n', detect+'index 1:\n idcode 0x362d093\n'):
            with patch('applepie.operation', return_value=nullcontext()), patch.object(tool,'openfpgaloader_command',return_value=['openFPGALoader','--board','basys3','--bitstream',str(bit)]), patch.object(p,'transcript',return_value=(invalid,{})) as transcript, self.assertRaisesRegex(q.QualificationError,'expected XC7A35T'):
                p.load(tool,self.blink,bit,self.root,'ABC123',deadline)
            transcript.assert_called_once()
        with patch('applepie.operation', return_value=nullcontext()), patch.object(tool,'openfpgaloader_command',return_value=['openFPGALoader','--board','basys3','--bitstream',str(bit)]), patch.object(p,'transcript',side_effect=[(detect,{}),('Done\n',{})]), self.assertRaisesRegex(q.QualificationError,'DONE evidence'):
            p.load(tool,self.blink,bit,self.root,'ABC123',deadline)

    def test_software_record_cannot_claim_physical_pass(self):
        with patch.object(q.targets,'build_target',side_effect=ValueError('failed')), patch.object(q,'run_check',side_effect=self.check):
            path,data=q.qualify_one(tool,self.blink)
        data['build']['status']='passed'
        data['physical']['status']='passed'
        data['physical']['tests']['blink-visible']['status']='passed'
        q.atomic_json(path,data)
        with self.assertRaisesRegex(q.QualificationError,'cannot contain physical passes'):
            q.verify_qualification(tool,self.blink,path)

    def test_clean_simulation_baseline_promotion_is_explicit_and_nonoverwriting(self):
        source={'commit':'a'*40,'dirty':False,'input_sha256':q.digest([]),'files':[]}
        with patch.object(q,'identity',return_value=source), patch.object(q,'run_check',side_effect=self.check):
            path,data=q.qualify_one(tool,self.sim)
            # Use a private fixture recipe directory inside the mocked workspace.
            workspace=tool.ROOT.parent.parent
            from tempfile import TemporaryDirectory
            with TemporaryDirectory(dir=workspace) as temp:
                fixture=Path(temp)/'target.toml'; fixture.write_bytes(self.sim.path.read_bytes())
                recipe=replace(self.sim,path=fixture)
                registry=Mock(); registry.resolve.return_value=recipe
                data['recipe']=q.resolved_recipe(recipe,workspace)
                q.atomic_json(path,data)
                with patch.object(q,'discover_recipes',return_value=registry):
                    self.assertEqual(q.promote(tool,path),0)
                    baseline=next((fixture.parent/'baselines').glob('*.json'))
                    result=json.loads(baseline.read_text())
                    self.assertEqual(result['record_kind'],'qualification')
                    self.assertEqual(result['source']['commit'],'a'*40)
                    self.assertEqual(result['physical']['status'],'not-applicable')
                    self.assertEqual(result['qualification_record']['sha256'],sha256(path))
                    with self.assertRaises(FileExistsError):
                        q.promote(tool,path)
                    with patch.object(q,'identity',return_value=dict(source,dirty=True)), self.assertRaisesRegex(q.QualificationError,'clean'):
                        q.promote(tool,path)

    def test_incomplete_hdl_rejected_at_execution_and_reuse(self):
        def incomplete(t,r,name,directory):
            log=directory/(name+'.log'); log.write_text('FAILED: no HDL execution\n')
            return {'kind':'hdl','log':file_identity(log,directory),'argv':['mock']}
        with patch.object(q,'run_check',side_effect=incomplete):
            path,data=q.qualify_one(tool,self.sim)
        self.assertFalse(q.software_passed(data))
        name=self.sim.qualification.checks[0]
        data['behavioral']['status']='passed'
        data['behavioral']['checks'][name]={'status':'passed',**incomplete(tool,self.sim,name,path.parent)}
        q.atomic_json(path,data)
        with self.assertRaisesRegex(q.QualificationError,'failure transcript'):
            q.verify_qualification(tool,self.sim,path)

    def test_capture_missing_kind_metrics_and_artifacts(self):
        with patch.object(q,'run_check',side_effect=self.check):
            path,data=q.qualify_one(tool,self.sim)
        self.assertTrue(q.software_passed(data))
        name=self.sim.qualification.checks[0]
        row=data['behavioral']['checks'][name]
        for changes in ({'kind':'native'},{'capture':{}},{'evidence':row['evidence'][:-1]},{'evidence':[row['evidence'][0]]*5}):
            with self.subTest(changes=changes),self.assertRaises(q.QualificationError):
                checks.validate_evidence(tool,self.sim,name,path.parent,dict(row,**changes),q.verify_file)
        for missing in ('capture','evidence','argv'):
            broken=dict(row); broken.pop(missing)
            with self.subTest(missing=missing),self.assertRaises(q.QualificationError):
                checks.validate_evidence(tool,self.sim,name,path.parent,broken,q.verify_file)
        with patch.object(checks,'capture_metrics',return_value=dict(size=[1920,1080],colors=2,blank_colors=1,changed_pixels=11)), self.assertRaisesRegex(q.QualificationError,'pixel evidence'):
            q.verify_qualification(tool,self.sim,path)

    def test_native_registry_matches_source_and_real_unittest_output(self):
        import ast, io
        for check, classes in checks.NATIVE_METHODS.items():
            for identity, methods in classes.items():
                module, name = identity.rsplit('.', 1)
                target = checks.NATIVE[check][0]
                targets = (target,) if isinstance(target, str) else target
                owners = {target_id.split('/', 1)[0] for target_id in targets}
                self.assertEqual(len(owners), 1)
                root = ROOT/'tests' if owners == {'fpgatool'} else ROOT.parent.parent/'projects/raster-engine'
                source = root/(module.replace('.', '/')+'.py')
                tree = ast.parse(source.read_text())
                cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == name)
                def declared_methods(node):
                    result = {m.name for m in node.body if isinstance(m, ast.FunctionDef) and m.name.startswith('test_')}
                    for base in node.bases:
                        if isinstance(base, ast.Name):
                            parent = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == base.id), None)
                            if parent is not None:
                                result.update(declared_methods(parent))
                    return result
                declared = declared_methods(cls)
                self.assertEqual(declared, set(methods), identity)
        class Example(unittest.TestCase):
            def test_one(self):
                self.assertTrue(True)
            def test_two(self):
                self.assertTrue(True)
        # Registered suites use module-level classes, not local <locals> IDs.
        Example.__qualname__ = "Example"
        suite=unittest.TestLoader().loadTestsFromTestCase(Example)
        expected={test.id() for test in suite}
        stream=io.StringIO()
        result=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite)
        self.assertTrue(result.wasSuccessful())
        self.assertEqual(checks.unittest_evidence(stream.getvalue(),expected),{'tests':2})

    def test_unrelated_native_transcript_fails_initial_qualification(self):
        def unrelated(t,r,name,directory):
            log=directory/(name+'.log')
            log.write_text('test_unrelated (other.Test.test_unrelated) ... ok\nRan 1 test in 0s\nOK\n')
            argv,_=checks.native_invocation(t,r,name)
            return dict(kind='native',tests=1,argv=checks.normalized_argv(t,argv),log=file_identity(log,directory))
        with patch.object(q.targets,'build_target',side_effect=ValueError('not built')),patch.object(q,'run_check',side_effect=unrelated):
            _,data=q.qualify_one(tool,self.bars)
        self.assertEqual(data['behavioral']['status'],'failed')
        self.assertFalse(q.software_passed(data))

    def test_native_identity_and_invocation_are_mandatory(self):
        for name,(target,_) in checks.NATIVE.items():
            recipe=self.registry.resolve(target if isinstance(target, str) else sorted(target)[0])
            row=self.check(tool,recipe,name,self.root)
            log=self.root/(name+'.log'); original=log.read_text()
            lines=original.splitlines(); expected=checks.native_ids(name)
            checks.validate_evidence(tool,recipe,name,self.root,row,q.verify_file)
            for argv in (['unrelated','test'],row['argv'][:-1],row['argv']+['--unexpected']):
                with self.subTest(check=name,argv=argv),self.assertRaisesRegex(q.QualificationError,'native invocation'):
                    checks.validate_evidence(tool,recipe,name,self.root,dict(row,argv=argv),q.verify_file)
            for output in ('test_unrelated (other.Test.test_unrelated) ... ok\nRan 1 test in 0s\nOK\n', '\n'.join(lines[1:]), '\n'.join([lines[0],*lines]), original.replace(' ... ok',' ...',1), original.replace(' ... ok',' ... skipped',1), original.replace(' ... ok',' ... FAIL',1), original.replace(f'Ran {len(expected)} tests', f'Ran {len(expected)-1} tests'), original.replace(f'Ran {len(expected)} test', f'Ran {len(expected)+1} test'), original+'OK\n'):
                log.write_text(output)
                with self.subTest(check=name,output=output),self.assertRaises(q.QualificationError):
                    checks.validate_evidence(tool,recipe,name,self.root,dict(row,log=file_identity(log,self.root)),q.verify_file)
            diagnostic=original.replace(' ... ok',' ... diagnostic output\nok',1)
            log.write_text(diagnostic)
            checks.validate_evidence(tool,recipe,name,self.root,dict(row,log=file_identity(log,self.root)),q.verify_file)
            log.write_text(original)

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
            self.assertEqual(p.REVIEW_EFFECTS[name], 'volatile-only; no flash writes or erases')

    def test_native_and_exact_hdl_require_consistent_metrics(self):
        native='vga-test-bars-native'; row=self.check(tool,self.bars,native,self.root)
        for broken in (dict(row,tests=4),dict(row,kind='hdl'),{k:v for k,v in row.items() if k!='tests'}):
            with self.assertRaises(q.QualificationError):
                checks.validate_evidence(tool,self.bars,native,self.root,broken,q.verify_file)
        scene='raster-runtime-exact-hdl'; row=self.check(tool,self.raster,scene,self.root)
        checks.validate_evidence(tool,self.raster,scene,self.root,row,q.verify_file)
        for broken in (dict(row,pixels=1),dict(row,frames=22),{k:v for k,v in row.items() if k!='verifier_log'}):
            with self.assertRaises(q.QualificationError):
                checks.validate_evidence(tool,self.raster,scene,self.root,broken,q.verify_file)
        root=tool.BUILD_ROOT/row['evidence_root']; log=root/'reload-cycle.log'; log.write_text('FAILED: no execution\n')
        with self.assertRaisesRegex(q.QualificationError,'failure transcript'):
            checks.validate_evidence(tool,self.raster,scene,self.root,dict(row,verifier_log=file_identity(log,root)),q.verify_file)

    def test_exact_firmware_review_required_before_board_lease(self):
        record=self.root/'record.json'; record.write_text(json.dumps({'target':self.blink.id}))
        bit=self.root/'mock.bit'; bit.write_bytes(b'mock')
        data,review=self.review(self.blink,record,bit)
        item=dict(qualification=str(record),qualification_sha256=sha256(record),bitstream_sha256=sha256(bit),tests=['blink-visible'],uart_port=None,firmware_review=review)
        plan=self.root/'plan.json'; plan_data=dict(schema=1,operator='test',serial='ABC',seconds=30,leave_volatile_running=True,items=[item])
        def write(): plan.write_text(json.dumps(plan_data))
        write()
        with patch.object(q,'verify_qualification',return_value=(data,bit)), patch.object(p,'board_lease') as lease:
            with self.assertRaisesRegex(q.QualificationError,'confirmation'):
                q.physical_batch(tool,plan,authorized=True)
            for field in ('build_input_sha256','build_manifest_sha256','bitstream_sha256','recipe_sha256','qualification_sha256'):
                item['firmware_review']=dict(review,**{field:'f'*64}); write()
                with self.subTest(field=field),self.assertRaisesRegex(q.QualificationError,'stale'):
                    q.physical_batch(tool,plan,authorized=True,confirm_firmware_review=True)
            lease.assert_not_called()
        item['firmware_review']=review; write()
        with patch.object(q,'verify_qualification',return_value=(data,bit)):
            _,prepared=q.load_plan(tool,plan,interactive=False,confirm_firmware_review=True)
        self.assertEqual(prepared[0][0]['firmware_review'],review)
        self.no_hardware.assert_not_called()

    def external_fixture(self):
        from copy import deepcopy
        root=self.root/'supervised';root.mkdir()
        record=self.root/'qualification.json';record.write_text(json.dumps({'target':self.raster.id}))
        bit=self.root/'mock.bit';bit.write_bytes(b'xc7a35tcpg236-1'+bytes.fromhex('aa995566300180010362d093'))
        data,review=self.review(self.raster,record,bit)
        device=dict(idcode='0x0362d093',part='xc7a35tcpg236-1',ftdi_serial='ABC',mode='volatile-sram')
        payload=root/'payload.bin';payload.write_bytes(b'0123456789abcdef')
        operations=[dict(sequence=i+1,kind='flash-write',start=0x240000+i*16,length=16,payload_sha256=sha256(payload),effect=phase) for i,phase in enumerate(('scene-replaced','scene-restored','font-replaced','font-restored'))]
        authorization=dict(schema=1,target=self.raster.id,test='live-asset-replacement',qualification_sha256=sha256(record),bitstream_sha256=sha256(bit),device=device,operator='test operator',authorized_at='2026-12-01T00:01:00Z',expires_at='2026-12-01T00:11:00Z',lease_id='mock lease',operations=operations,initial_state='original assets',expected_final_state='original assets restored; authorized journal appended',firmware_review=review)
        def write(name,value):
            path=root/(name+'.json');path.write_text(json.dumps(value));return file_identity(path,root)
        evidence={'authorization':write('authorization',authorization)}
        executed=[]
        for op in operations:
            log=root/('operation-'+str(op['sequence'])+'.log');log.write_text('mock operation completed')
            result=dict(operation=op,status='passed',log=file_identity(log,root),payload=file_identity(payload,root))
            executed.append(dict(op,status='passed',evidence=write('operation-'+str(op['sequence']),result)))
        attestations=[dict(phase=op['effect'],operator=authorization['operator'],observed_at=f'2026-12-01T00:0{i+3}:00Z',observation='mock observed transition',verdict='passed') for i,op in enumerate(operations)]
        report=dict(schema=1,authorization_sha256=evidence['authorization']['sha256'],qualification_sha256=sha256(record),bitstream_sha256=sha256(bit),device=device,operator=authorization['operator'],lease_id=authorization['lease_id'],started_at='2026-12-01T00:02:00Z',finished_at='2026-12-01T00:07:00Z',operations=executed,initial_state=authorization['initial_state'],final_state=authorization['expected_final_state'],restored=True,attestations=attestations,evidence=evidence,verdict='passed')
        evidence['lease']=write('lease',dict(lease_id=report['lease_id'],operator=report['operator'],device=device,acquired_at='2026-12-01T00:01:30Z',released_at='2026-12-01T00:07:30Z'))
        evidence['device']=write('device',dict(device=device,bitstream_sha256=sha256(bit),configuration_done=True))
        evidence['execution']=write('execution',{k:report[k] for k in ('operations','verdict','initial_state','final_state','restored')})
        evidence['operator-observations']=write('observations',attestations)
        for phase,index in (('initial',b'\xff'*65536),('final',payload.read_bytes()*4+b'\xff'*(65536-64))):
            def raw(name,content):
                path=root/(phase+'-'+name+'.bin');path.write_bytes(content);return file_identity(path,root)
            assets=dict(scene=raw('scene',b'scene data'),font=raw('font',b'font data'))
            evidence[phase+'-readback']=write(phase,dict(assets=assets,index=raw('index',index),expected_index=raw('expected-index',index)))
        report_path=root/'report.json';report_path.write_text(json.dumps(report))
        return root,record,bit,data,authorization,report,report_path,write

    def test_supervised_destructive_record_and_complete_promotion(self):
        import qualification_external as ext
        root,record,bit,data,authorization,report,report_path,_=self.external_fixture()
        with patch.object(q,'verify_qualification',return_value=(data,bit)),patch.object(p,'board_lease') as lease:
            with self.assertRaisesRegex(q.QualificationError,'explicit confirmation'):
                ext.record_external(tool,record,report_path,confirmed=False)
            self.assertEqual(ext.record_external(tool,record,report_path,confirmed=True),0)
            lease.assert_not_called()
        external=next((tool.BUILD_ROOT/'external-physical-qualification').rglob('external.json'))
        test,evidence=ext.verify_external(tool,self.raster,data,record,external)
        self.assertEqual(test.id,'live-asset-replacement');self.assertEqual(evidence['status'],'passed')
        # Construct an independent nondestructive session with the same artifact.
        physical_root=self.root/'physical';physical_root.mkdir();target_dir=physical_root/self.raster.id.replace('/','__');target_dir.mkdir()
        (target_dir/'detect.log').write_text('index 0:\n idcode 0x362d093\n')
        (target_dir/'volatile-load.log').write_text('Load SRAM: 100.00%\nDone\nir: 1 isc_done 1 isc_ena 0 init 1 done 1\n')
        snapshot=target_dir/bit.name;snapshot.write_bytes(bit.read_bytes())
        tests=json.loads(json.dumps(q.physical_tests(self.raster)))
        tests['cold-boot-display'].update(status='passed',attestation=dict(operator='test operator',observed_at='2026-12-01T00:00:30Z',observation='mock cold boot',verdict='passed'))
        item=dict(qualification=str(record),qualification_sha256=sha256(record),bitstream_sha256=sha256(bit),tests=['cold-boot-display'],uart_port=None,firmware_review=authorization['firmware_review'],flash_register_authorization=p.QUAD_ENABLE_SCOPE)
        device=dict(authorization['device'],detect_log=file_identity(target_dir/'detect.log',target_dir),load_log=file_identity(target_dir/'volatile-load.log',target_dir))
        plan=dict(schema=1,operator='test operator',serial='ABC',seconds=60,leave_volatile_running=True,items=[item])
        plan_path=physical_root/'authorization.json';plan_path.write_text(json.dumps(plan))
        session=dict(schema=1,attempt_id=physical_root.name,started_at='2026-12-01T00:00:00Z',finished_at='2026-12-01T00:01:00Z',status='pending',operator='test operator',seconds=60,authorization=plan,authorization_sha256=sha256(plan_path),authorization_file=file_identity(plan_path,physical_root),initial_state='unknown',final_state='volatile-sram; left running',firmware_review_confirmed=True,flash_register_authorized=True,targets=[dict(target=self.raster.id,qualification_sha256=sha256(record),bitstream_sha256=sha256(bit),status='pending',tests=tests,device=device,programmed_bitstream=file_identity(snapshot,target_dir))])
        physical_record=physical_root/'physical.json';physical_record.write_text(json.dumps(session))
        source=dict(commit='a'*40,dirty=False,input_sha256='b'*64)
        data.update(source=source,attempt_id='mock-qualification',behavioral={'status':'passed','checks':{}},physical=q.physical_tests(self.raster))
        data['build']['source']['commit']='a'*40
        workspace=tool.ROOT.parent.parent
        with tempfile.TemporaryDirectory(dir=workspace) as tmp:
            fixture=Path(tmp)/'target.toml';fixture.write_bytes(self.raster.path.read_bytes());recipe=replace(self.raster,path=fixture)
            registry=Mock();registry.resolve.return_value=recipe
            with patch.object(q,'verify_qualification',return_value=(data,bit)),patch.object(q,'identity',return_value=source),patch.object(q,'discover_recipes',return_value=registry),patch('build_manifest.git_bytes',return_value=b'commit'):
                from copy import deepcopy
                for name,contents in (('detect.log','mock evidence'),('detect.log','index 0:\n idcode 0x12345678\n'),('detect.log','index 0:\n idcode 0x362d093\nindex 1:\n idcode 0x362d093\n'),('volatile-load.log','mock evidence'),('volatile-load.log','isc_done 1 done 1\nisc_done 0 done 0\n'),('volatile-load.log','isc_done 1 done 1\nERROR: failed\n')):
                    path=target_dir/name; original=path.read_bytes();path.write_text(contents)
                    bad=deepcopy(session);bad['targets'][0]['device']['detect_log' if name=='detect.log' else 'load_log']=file_identity(path,target_dir)
                    physical_record.write_text(json.dumps(bad))
                    with self.subTest(contents=contents),self.assertRaises(q.QualificationError):
                        q.promote(tool,record,physical_record,[external])
                    path.write_bytes(original)
                for change in ('missing-snapshot','wrong-snapshot','wrong-part','different-device','missing-transcript'):
                    bad=deepcopy(session);row=bad['targets'][0]
                    if change=='missing-snapshot':row.pop('programmed_bitstream')
                    elif change=='wrong-snapshot':
                        snapshot.write_bytes(b'different bitstream');row['programmed_bitstream']=file_identity(snapshot,target_dir)
                    elif change=='wrong-part':row['device']['part']='wrong'
                    elif change=='missing-transcript':row['device'].pop('load_log')
                    elif change=='different-device':
                        row['device']['ftdi_serial']='OTHER';bad['authorization']['serial']='OTHER'
                        plan_path.write_text(json.dumps(bad['authorization']));bad['authorization_file']=file_identity(plan_path,physical_root);bad['authorization_sha256']=sha256(plan_path)
                    physical_record.write_text(json.dumps(bad))
                    with self.subTest(change=change),self.assertRaises(q.QualificationError):
                        q.promote(tool,record,physical_record,[external])
                    snapshot.write_bytes(bit.read_bytes())
                    plan_path.write_text(json.dumps(plan))
                physical_record.write_text(json.dumps(session))
                # Rehash edited authorization files where appropriate so a
                # semantic failure, rather than stale bytes, is exercised.
                for change in ('blank-observation','invalid-observed-at','naive-observed-at','early-observation','late-observation','blank-attestation-operator','wrong-attestation-operator','extra-attestation-field','missing-start','invalid-start','naive-start','missing-finish','reversed-session','future-session','overlong-session','missing-duration','zero-duration','excess-duration','bool-duration','blank-plan-operator','blank-session-operator','different-session-operator','different-session-duration','missing-leave-permission','missing-item-field','duplicate-plan-item','unknown-test','destructive-test','wrong-attempt','duplicate-target','wrong-aggregate','missing-authorization-file','wrong-authorization-digest','altered-plan'):
                    bad=deepcopy(session);a=bad['targets'][0]['tests']['cold-boot-display']['attestation'];auth=bad['authorization']
                    if change=='blank-observation':a['observation']=' \t\n'
                    elif change=='invalid-observed-at':a['observed_at']='not a timestamp'
                    elif change=='naive-observed-at':a['observed_at']='2026-12-01T00:00:30'
                    elif change=='early-observation':a['observed_at']='2026-11-30T23:59:59Z'
                    elif change=='late-observation':a['observed_at']='2026-12-01T00:01:01Z'
                    elif change=='blank-attestation-operator':a['operator']=' '
                    elif change=='wrong-attestation-operator':a['operator']='other'
                    elif change=='extra-attestation-field':a['extra']=True
                    elif change=='missing-start':bad.pop('started_at')
                    elif change=='invalid-start':bad['started_at']='invalid'
                    elif change=='naive-start':bad['started_at']='2026-12-01T00:00:00'
                    elif change=='missing-finish':bad.pop('finished_at')
                    elif change=='reversed-session':bad['finished_at']='2026-11-30T23:59:59Z'
                    elif change=='future-session':bad.update(started_at='2099-01-01T00:00:00Z',finished_at='2099-01-01T00:01:00Z')
                    elif change=='overlong-session':bad['finished_at']='2026-12-01T00:01:01Z'
                    elif change=='missing-duration':auth.pop('seconds')
                    elif change=='zero-duration':auth['seconds']=bad['seconds']=0
                    elif change=='excess-duration':auth['seconds']=bad['seconds']=601
                    elif change=='bool-duration':auth['seconds']=bad['seconds']=True
                    elif change=='blank-plan-operator':auth['operator']=bad['operator']=a['operator']=' '
                    elif change=='blank-session-operator':bad['operator']=' '
                    elif change=='different-session-operator':bad['operator']='other'
                    elif change=='different-session-duration':bad['seconds']=30
                    elif change=='missing-leave-permission':auth.pop('leave_volatile_running')
                    elif change=='missing-item-field':auth['items'][0].pop('uart_port')
                    elif change=='duplicate-plan-item':auth['items'].append(deepcopy(auth['items'][0]))
                    elif change=='unknown-test':auth['items'][0]['tests']=['unknown']
                    elif change=='destructive-test':auth['items'][0]['tests'].append('live-asset-replacement')
                    elif change=='wrong-attempt':bad['attempt_id']='other'
                    elif change=='duplicate-target':bad['targets'].append(deepcopy(bad['targets'][0]))
                    elif change=='wrong-aggregate':bad['status']='passed'
                    elif change=='missing-authorization-file':bad.pop('authorization_file')
                    elif change=='wrong-authorization-digest':bad['authorization_sha256']='0'*64
                    elif change=='altered-plan':auth['seconds']=bad['seconds']=120
                    if auth != plan and change!='altered-plan':
                        plan_path.write_text(json.dumps(auth));bad['authorization_file']=file_identity(plan_path,physical_root);bad['authorization_sha256']=sha256(plan_path)
                    physical_record.write_text(json.dumps(bad))
                    with self.subTest(change=change),self.assertRaises(q.QualificationError):
                        q.promote(tool,record,physical_record,[external])
                    self.assertFalse((fixture.parent/'baselines').exists())
                    plan_path.write_text(json.dumps(plan))
                physical_record.write_text(json.dumps(session))
                self.assertEqual(q.promote(tool,record,physical_record,[external]),0)
                baseline=json.loads(next((fixture.parent/'baselines').glob('*.json')).read_text())
                self.assertEqual(baseline['physical']['status'],'passed')
                self.assertEqual(baseline['physical']['tests']['live-asset-replacement']['status'],'passed')
                self.assertEqual(baseline['physical']['device']['ftdi_serial'],'ABC')
                self.assertEqual(baseline['physical']['programmed_bitstream']['sha256'],sha256(bit))
        self.no_hardware.assert_not_called();self.no_uart.assert_not_called()
        # Reuse revalidates the copied evidence, not the original report alone.
        (external.parent/'final.json').write_text('{}')
        with self.assertRaisesRegex(q.QualificationError,'identity mismatch'):
            ext.verify_external(tool,self.raster,data,record,external)

    def test_supervised_destructive_rejects_incomplete_or_unauthorized_evidence(self):
        from copy import deepcopy
        import qualification_external as ext
        root,record,bit,data,authorization,report,_,write=self.external_fixture()
        def verify(a,r):return ext.validate(tool,self.raster,data,record,a,r,root,q.verify_file)
        verify(authorization,report)
        for change in ('out-of-scope','different-operation','missing-attestation','wrong-device','not-restored','failed-transition','wrong-lease','missing-readback','outside-window'):
            a,r=deepcopy(authorization),deepcopy(report)
            if change=='out-of-scope':a['operations'][0]['start']=0
            elif change=='different-operation':r['operations'][0]['payload_sha256']='f'*64
            elif change=='missing-attestation':r['attestations'].pop()
            elif change=='wrong-device':r['device']['ftdi_serial']='DIFFERENT'
            elif change=='not-restored':r['restored']=False
            elif change=='failed-transition':r['attestations'][0]['verdict']='failed'
            elif change=='wrong-lease':r['lease_id']='wrong'
            elif change=='missing-readback':r['evidence'].pop('final-readback')
            elif change=='outside-window':r['finished_at']='2026-12-01T00:12:00Z'
            with self.subTest(change=change),self.assertRaises(q.QualificationError):verify(a,r)
        r=deepcopy(report)
        final=json.loads((root/'final.json').read_text());bad=root/'bad-scene.bin';bad.write_bytes(b'wrong scene')
        final['assets']['scene']=file_identity(bad,root)
        r['evidence']['final-readback']=write('bad-final',final)
        with self.assertRaisesRegex(q.QualificationError,'original assets'):verify(authorization,r)
        r=deepcopy(report)
        final=json.loads((root/'final.json').read_text());wrong=root/'wrong-index.bin';wrong.write_bytes(b'X'*65536);expected=root/'wrong-expected.bin';expected.write_bytes(wrong.read_bytes())
        final.update(index=file_identity(wrong,root),expected_index=file_identity(expected,root))
        r['evidence']['final-readback']=write('bad-journal',final)
        with self.assertRaisesRegex(q.QualificationError,'journal differs'):verify(authorization,r)
        (root/'payload.bin').write_bytes(b'corrupt payload')
        with self.assertRaisesRegex(q.QualificationError,'identity mismatch'):verify(authorization,report)


    def test_legacy_cli_cannot_authorize_physical(self):
        result=subprocess.run([sys.executable,str(ROOT/'fpgatool.py'),'qualify-physical','--plan','missing.json'],capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('--authorize-physical',result.stderr)


if __name__ == '__main__':
    unittest.main()
