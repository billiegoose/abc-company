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
from recipes import discover_recipes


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

    def check(self, tool, recipe, name, directory):
        log = directory/(name+'.log')
        log.write_text('Ran 3 tests in 0.01s\nOK\n')
        return {'kind': 'native', 'tests': 3, 'log': file_identity(log, directory)}

    def test_independent_failures_no_physical(self):
        with patch.object(q.targets, 'build_target', side_effect=ValueError('failed build')), patch.object(q, 'run_check', side_effect=self.check) as runner:
            path, result = q.qualify_one(tool, self.bars)
        self.assertEqual(result['build']['status'], 'failed')
        self.assertEqual(result['behavioral']['status'], 'passed')
        self.assertEqual(result['physical']['status'], 'pending')
        self.assertFalse(q.software_passed(result))
        self.assertEqual(json.loads(path.read_text())['build']['error'], 'failed build')
        runner.assert_called_once()
        self.no_hardware.assert_not_called()
        self.no_uart.assert_not_called()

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
        with patch.object(q.targets, 'build_target', side_effect=ValueError('fail')):
            _, data = q.qualify_one(tool, self.blink)
        self.assertEqual(data['behavioral']['status'], 'not-applicable')
        self.assertEqual(data['physical']['tests']['blink-visible']['status'], 'pending')

    def test_matrix_continues_after_failure(self):
        rows = [self.root/'one', {'build':{'status':'failed'},'behavioral':{'status':'not-applicable'},'physical':{'status':'pending'},'finished_at':'now'}]
        with patch.object(q, 'capacity_guard'), patch.object(q, 'select', return_value=[self.blink,self.sim]), patch.object(q, 'qualify_one', side_effect=[ValueError('first'), tuple(rows)]) as runner:
            self.assertEqual(q.matrix(tool, Namespace(target=None, project='fpgatool', all_targets=False, build_manifest=None)), 1)
        self.assertEqual(runner.call_count, 2)
        matrix = next((self.root/'build'/'qualification-matrices').rglob('matrix.json'))
        self.assertEqual(len(json.loads(matrix.read_text())['targets']), 2)

    def test_unknown_checks_and_skips_fail(self):
        with self.assertRaisesRegex(q.QualificationError, 'unsupported behavioral'):
            checks.run_check(tool, self.sim, 'unknown', self.root)
        for output in ['Ran 0 tests in 0s\nOK', 'Ran 2 tests in 0s\nOK (skipped=1)', 'Ran 1 test in 0s\nFAILED', 'OK']:
            with self.subTest(output=output), self.assertRaises(q.QualificationError):
                checks.unittest_evidence(output)
        self.assertEqual(checks.unittest_evidence('Ran 1 test in 0s\nOK'), {'tests':1})

    def test_physical_authorization_is_explicit(self):
        with patch.object(q, 'load_plan') as load:
            with self.assertRaisesRegex(q.QualificationError, 'authorize'):
                q.physical_batch(tool, self.root/'nonexistent', authorized=False)
            load.assert_not_called()
        self.no_hardware.assert_not_called()

    def test_reject_destructive_unknown_and_missing_uart_port(self):
        p.validate_plan(tool, self.blink, self.blink.physical_tests, 'ABC123', None)
        p.validate_plan(tool, self.uart, self.uart.physical_tests, 'ABC123', '/dev/cu.mock')
        with self.assertRaisesRegex(q.QualificationError, 'flash'):
            p.validate_plan(tool, self.raster, self.raster.physical_tests, 'ABC123', None)
        with self.assertRaisesRegex(q.QualificationError, 'UART'):
            p.validate_plan(tool, self.uart, self.uart.physical_tests, 'ABC123', None)
        with self.assertRaisesRegex(q.QualificationError, 'reviewed'):
            p.validate_plan(tool, self.sim, [], 'ABC123', None)

    def test_lease_exclusion_and_release(self):
        root = self.root/'shared'
        with p.board_lease(ROOT, {'operator':'test'}, root=root):
            lock = root/'basys3.lock'
            self.assertTrue((lock/'owner.txt').exists())
            with self.assertRaisesRegex(q.QualificationError, 'reserved'):
                with p.board_lease(ROOT, {}, root=root):
                    self.fail('second lease acquired')
            self.assertTrue(lock.exists())
        self.assertFalse(lock.exists())
        with self.assertRaises(RuntimeError):
            with p.board_lease(ROOT, {}, root=root):
                raise RuntimeError('fault')
        self.assertFalse(lock.exists())

    def test_unattended_vga_is_pending_and_not_loaded(self):
        plan = self.root/'plan.json';plan.write_text('{}')
        bit = self.root/'mock.bit';bit.write_bytes(b'mock')
        record = self.root/'record.json';record.write_text('{}')
        item = {'qualification_sha256':sha256(record),'bitstream_sha256':sha256(bit),'tests':['blink-visible'],'uart_port':None}
        prepared = [(item,self.blink,record,{},bit,self.blink.physical_tests)]
        plan_data = {'operator':'test','serial':'ABC','seconds':30,'items':[item]}
        with patch.object(q,'load_plan',return_value=(plan_data,prepared)), patch.object(q,'verify_qualification',return_value=({},bit)), patch.object(p,'board_lease',return_value=nullcontext()), patch('implementation.acceptance.check_device'):
            self.assertEqual(q.physical_batch(tool,plan,authorized=True),2)
        self.no_hardware.assert_not_called()
        physical_record=next((self.root/'build'/'physical-qualification').rglob('physical.json'))
        data=json.loads(physical_record.read_text())
        self.assertEqual(data['targets'][0]['tests']['blink-visible']['status'],'pending')
        self.assertEqual(data['final_state'],'unchanged by runner')

    def test_human_attestation_explicit(self):
        import io,time
        with patch.object(q.io_select,'select',return_value=([True],[],[])), patch.object(q.sys,'stdin',io.StringIO('{"verdict":"passed","observation":"LD0 blinked 5 times in 5 seconds"}\n')):
            result=q.human_observation(self.blink.physical_tests[0],time.monotonic()+2,'operator')
        self.assertEqual(result['attestation']['operator'],'operator')
        self.assertEqual(result['status'],'passed')
        with patch.object(q.io_select,'select',return_value=([],[],[])):
            self.assertEqual(q.human_observation(self.blink.physical_tests[0],time.monotonic()+2,'operator')['status'],'pending')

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
        prepared = [(item,self.uart,record,{},bit,self.uart.physical_tests)]
        plan_data = {'operator':'test','serial':'ABC','seconds':30,'items':[item]}
        for ok in (True,False):
            with self.subTest(ok=ok), patch.object(q,'load_plan',return_value=(plan_data,prepared)), patch.object(q,'verify_qualification',return_value=({},bit)), patch.object(p,'board_lease',return_value=nullcontext()), patch('implementation.acceptance.check_device'), patch.object(p,'load',return_value={'idcode':'0x0362d093','mode':'volatile-sram'}) as load, patch.object(p,'uart_echo',return_value=(ok,{'sent_hex':'414e414e4121','received_hex':'414e414e4121' if ok else '00'})) as uart:
                self.assertEqual(q.physical_batch(tool,plan,authorized=True),0 if ok else 1)
                load.assert_called_once(); uart.assert_called_once()
                self.assertEqual(load.call_args.args[2].read_bytes(), b'mock')
        records = list((self.root/'build'/'physical-qualification').rglob('physical.json'))
        self.assertEqual({json.loads(f.read_text())['status'] for f in records},{'passed','failed'})

    def test_wrong_authorized_hash_rejected_before_lease(self):
        record = self.root/'record.json'; record.write_text(json.dumps({'target':self.blink.id}))
        plan = self.root/'plan.json'
        plan.write_text(json.dumps({'schema':1,'operator':'test','serial':'ABC','seconds':30,'leave_volatile_running':True,
            'items':[{'qualification':str(record),'qualification_sha256':'0'*64,'bitstream_sha256':'1'*64,'tests':['blink-visible'],'uart_port':None}]}))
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
        with patch.object(tool,'openfpgaloader_command',return_value=['openFPGALoader','--board','basys3','--bitstream',str(bit)]), patch.object(p,'transcript',side_effect=[(detect,{}),(done,{})]) as transcript:
            result = p.load(tool,self.blink,bit,self.root,'ABC123',deadline)
        self.assertEqual(result['idcode'],'0x0362d093')
        self.assertEqual(transcript.call_args_list[0].args[0],['openFPGALoader','--board','basys3','--ftdi-serial','ABC123','--detect'])
        self.assertNotIn('-f',transcript.call_args_list[1].args[0])
        for invalid in ('index 0:\n idcode 0x12345678\n', detect+'index 1:\n idcode 0x362d093\n'):
            with patch.object(tool,'openfpgaloader_command',return_value=['openFPGALoader','--board','basys3','--bitstream',str(bit)]), patch.object(p,'transcript',return_value=(invalid,{})) as transcript, self.assertRaisesRegex(q.QualificationError,'expected XC7A35T'):
                p.load(tool,self.blink,bit,self.root,'ABC123',deadline)
            transcript.assert_called_once()
        with patch.object(tool,'openfpgaloader_command',return_value=['openFPGALoader','--board','basys3','--bitstream',str(bit)]), patch.object(p,'transcript',side_effect=[(detect,{}),('Done\n',{})]), self.assertRaisesRegex(q.QualificationError,'DONE evidence'):
            p.load(tool,self.blink,bit,self.root,'ABC123',deadline)

    def test_software_record_cannot_claim_physical_pass(self):
        with patch.object(q.targets,'build_target',side_effect=ValueError('failed')):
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

    def test_legacy_cli_cannot_authorize_physical(self):
        result=subprocess.run([sys.executable,str(ROOT/'fpgatool.py'),'qualify-physical','--plan','missing.json'],capture_output=True,text=True)
        self.assertNotEqual(result.returncode,0)
        self.assertIn('--authorize-physical',result.stderr)


if __name__ == '__main__':
    unittest.main()
