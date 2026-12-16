"""Private stage graph and artifact handoff checks without vendor execution."""
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import fpgatool as tool
import nix_targets
import recipes
from nix_targets import discover
import vivado_nix as v


class VivadoNixTests(unittest.TestCase):
    def test_environment_receipt_binds_live_context_but_allows_historical_replay(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root/'nix').mkdir()
            drv = '/nix/store/'+'0'*32+'-environment.drv'
            out = '/nix/store/'+'1'*32+'-environment'
            plan = {'environment': {'drv': drv, 'output': out}}
            closure = {drv: {'narHash': 'fixture-drv', 'narSize': 10, 'references': []},
                       out: {'narHash': 'fixture-output', 'narSize': 20, 'references': [], 'deriver': drv}}
            closure_path = root/'nix/environment-closure.json'
            receipt_path = root/'nix/environment-attempt.json'
            v.write(closure_path, closure)
            context = {'workspace': '/original/worktree', 'lease_sha256': 'a'*64,
                       'guest_mount': '/original/guest/nix'}
            receipt = dict(context, status='passed', cleanup='verified-absent', derivation=drv,
                           outputs=[out], closure_sha256=v.sha256(closure_path), closure_paths=list(closure))
            v.write(receipt_path, receipt)
            self.assertEqual(v.environment_receipt(root, plan, context=context), v.digest(closure))
            self.assertEqual(v.environment_receipt(root, plan), v.digest(closure))
            for key, wrong in [('workspace', '/other/worktree'), ('lease_sha256', 'b'*64),
                               ('guest_mount', '/other/guest/nix')]:
                with self.subTest(key=key):
                    v.write(receipt_path, dict(receipt, **{key: wrong}))
                    with self.assertRaisesRegex(ValueError, 'execution context differs'):
                        v.environment_receipt(root, plan, context=context)
                    # Replay checks the archived closure, not today's execution context.
                    self.assertEqual(v.environment_receipt(root, plan), v.digest(closure))
                    v.write(receipt_path, {k: value for k, value in receipt.items() if k != key})
                    with self.assertRaisesRegex(ValueError, 'execution context differs'):
                        v.environment_receipt(root, plan, context=context)
            v.write(receipt_path, receipt)
            self.assertEqual(v.environment_receipt(root, plan, context=context), v.digest(closure))

    def test_stage_handoff_rejects_changed_artifacts_and_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root/'synth.dcp').write_bytes(b'checkpoint')
            plan = {'system':'x86_64-linux','privateInputSha256':'a'*64}
            inputs = {'elaborate':'b'*64}
            key = v.stage_record(root,plan,'map',inputs,['synth.dcp'])
            self.assertEqual(v.replay_stage(root,plan,'map',inputs,['synth.dcp']),key)
            with self.assertRaisesRegex(ValueError,'identity differs'):
                v.replay_stage(root,plan,'map',{'elaborate':'c'*64},['synth.dcp'])
            with self.assertRaisesRegex(ValueError,'identity differs'):
                v.replay_stage(root,dict(plan,privateInputSha256='d'*64),'map',inputs,['synth.dcp'])
            (root/'synth.dcp').write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'identity differs'):
                v.replay_stage(root,plan,'map',inputs,['synth.dcp'])
            record = v.read(root/'nix/map/stage-manifest.json')
            record['artifacts'] = v.identity(root, ['synth.dcp'])
            v.write(root/'nix/map/stage-manifest.json', record)
            with self.assertRaisesRegex(ValueError, 'predecessor identity differs'):
                v.replay_stage(root, plan, 'map', inputs, ['synth.dcp'], expected=key)

    def execution_fixture(self, root, stage):
        upstream = root/'vivado-inputs'
        upstream.mkdir()
        for name in ('hdl-0000.vhd', 'hdl-0001.vhd', 'blink.xdc', 'implement.tcl', 'bitstream.tcl'):
            (upstream/name).write_text(name)
        v.write(root/'rtl-files.json', {'vivadoOrder': v.identity(root, [
            'vivado-inputs/hdl-0000.vhd', 'vivado-inputs/hdl-0001.vhd'])})
        work = v.prepare_execution_inputs(root, stage)
        for name in {'map': v.MAP_FILES, 'route': v.ROUTE_FILES, 'pack': v.PACK_FILES}[stage]:
            path = root/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(name)
        plan = {'system': 'x86_64-linux', 'privateInputSha256': 'a'*64}
        inputs = v.stage_inputs(root, stage, upstream='b'*64)
        names = v.stage_files(root, stage)
        key = v.stage_record(root, plan, stage, inputs, names)
        self.assertEqual(v.replay_stage(root, plan, stage, inputs, names), key)
        return work, plan, inputs, names

    def test_stage_local_inputs_reject_changed_and_omitted_files(self):
        for stage in ('map', 'route', 'pack'):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                work, plan, inputs, names = self.execution_fixture(root, stage)
                for name in v.execution_names(root, stage):
                    with self.subTest(name=name):
                        path = work/name
                        original = path.read_bytes()
                        path.write_bytes(original+b'changed')
                        # Recomputed outer artifact hashes cannot authorize different input bytes.
                        v.identity(root, names)
                        with self.assertRaisesRegex(ValueError, 'execution input differs'):
                            v.stage_inputs(root, stage, upstream='b'*64)
                        with self.assertRaisesRegex(ValueError, 'execution input differs'):
                            v.check_execution_inputs(root, stage, inputs)
                        path.unlink()
                        with self.assertRaisesRegex(ValueError, 'unsafe or missing'):
                            v.stage_inputs(root, stage, upstream='b'*64)
                        path.write_bytes(original)
                        self.assertEqual(v.stage_inputs(root, stage, upstream='b'*64), inputs)
                        self.assertIn(f'{stage}/{name}', names)
                # Even identical local and upstream edits cannot match the captured receipt.
                name = v.execution_names(root, stage)[0]
                (work/name).write_text('coordinated change')
                (root/'vivado-inputs'/name).write_text('coordinated change')
                changed = v.stage_inputs(root, stage, upstream='b'*64)
                with self.assertRaisesRegex(ValueError, 'identity differs'):
                    v.replay_stage(root, plan, stage, changed, names)
                with self.assertRaisesRegex(ValueError, 'changed during execution'):
                    v.check_execution_inputs(root, stage, inputs)

    def test_stage_local_unexpected_rtl_rejected(self):
        for stage in ('map', 'route', 'pack'):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as temp:
                root = Path(temp).resolve()
                work, _, _, _ = self.execution_fixture(root, stage)
                extra = work/'hdl-9999.vhd'
                for kind in ('file', 'directory', 'symlink'):
                    with self.subTest(kind=kind):
                        if kind == 'file': extra.write_text('extra RTL')
                        elif kind == 'directory': extra.mkdir()
                        else: extra.symlink_to(root/'vivado-inputs/hdl-0000.vhd')
                        with self.assertRaisesRegex(ValueError, 'unexpected Vivado .* RTL'):
                            v.execution_inputs(root, stage)
                        if kind == 'directory': extra.rmdir()
                        else: extra.unlink()
                self.assertNotIn('bitstream.tcl', v.execution_names(root, 'map'))

    def test_full_qualification_rejects_rehashed_or_omitted_execution_inputs(self):
        from contextlib import ExitStack
        from qualification import verify_file
        from vivado_identity import SCRIPTS, script_identity
        recipe = discover(recipes.WORKSPACE)[0].resolve('examples/blink-vivado')
        with tempfile.TemporaryDirectory() as temp, ExitStack() as mocks:
            root = Path(temp).resolve()
            (root/'pipelinec/top').mkdir(parents=True)
            (root/'vivado-inputs').mkdir()
            (root/'nix').mkdir()
            (root/'pipelinec/top/top.vhd').write_text('fixture RTL')
            (root/'pipelinec/vhdl_files.txt').write_text(f'/workspace/build/basys3/{root.name}/pipelinec/top/top.vhd\n')
            (root/'pipelinec/clocks.xdc').write_text('create_clock -add -name clk_100p0 -period 10.0 -waveform {0 5.0} [get_ports {clk_100p0}]\n')
            (root/'vivado-inputs/hdl-0000.vhd').write_text('fixture RTL')
            for name in ('blink.xdc', 'implement.tcl', 'bitstream.tcl'):
                (root/'vivado-inputs'/name).write_bytes((v.PROFILE/name).read_bytes())
            v.write(root/'rtl-files.json', v.rtl_names(tool, root))
            compiler = {'rev': 'fixture'}
            v.write(root/'compiler-identity.json', compiler)
            (root/'elaborate.log').write_text('fixture')
            private = {'scripts': [script_identity(name) for name in SCRIPTS], 'execution': {}, 'runtime': {'id': 'fixture'}}
            receipt = {'identity': private, 'sha256': v.digest(private)}
            v.write(root/'nix/private-input.json', receipt)
            for name in ('environment-attempt.json', 'environment-closure.json'):
                v.write(root/'nix'/name, {})
            source = {'commit': 'fixture', 'dirty': False, 'files': {}, 'input_sha256': v.digest({})}
            plan = {'system': 'x86_64-linux', 'privateInputSha256': receipt['sha256'], 'elaboration': {}}
            raw = {'fixture': True}
            metrics = {'setup': 'passed'}
            for target, value in [('verify_compiler', compiler), ('environment_receipt', 'a'*64),
                                  ('acceptance', metrics), ('graph', plan)]:
                mocks.enter_context(patch.object(v, target, return_value=value))
            mocks.enter_context(patch('build_manifest.source_identity', return_value=source))
            mocks.enter_context(patch.object(nix_targets, 'discover', return_value=(None, {recipe.id: raw})))
            mocks.enter_context(patch('implementation.check_recipe_device'))
            elab = v.stage_record(root, plan, 'elaborate', v.elaborate_inputs(root, plan, source), v.elaboration_files(root, recipe))
            def stage(stage, **deps):
                v.prepare_execution_inputs(root, stage)
                for name in {'map': v.MAP_FILES, 'route': v.ROUTE_FILES, 'pack': v.PACK_FILES}[stage]:
                    path = root/name
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(name)
                return v.stage_record(root, plan, stage, v.stage_inputs(root, stage, **deps), v.stage_files(root, stage))
            mapped = stage('map', elaborate=elab)
            routed = stage('route', map=mapped, checkpointSha256=v.sha256(root/'synth.dcp'))
            v.write(root/'acceptance.json', metrics)
            accepted = v.stage_record(root, plan, 'accept', {'elaborate': elab, 'map': mapped, 'route': routed}, ['acceptance.json'])
            stage('pack', route=routed, accept=accepted, checkpointSha256=v.sha256(root/'routed.dcp'))
            published = root/(recipe.implementation.bitstream+'.bit')
            published.write_bytes((root/'output.bit').read_bytes())
            tc = {'pins': tool.lock_config(), 'nix_compiler_identity': compiler, 'pipelinec_revision': compiler['rev'],
                  'vivado_private_input': receipt['sha256'], 'vivado_podman_image': 'fixture',
                  'vivado_build_identity': v.digest({'private_input': receipt['sha256'], 'execution': private['execution'], 'scripts': private['scripts']})}
            manifest = {'source': source, 'nix': {'graph': plan, 'system': plan['system'], 'projection': raw,
                        'projection_sha256': v.digest(raw), 'execution_boundary': 'private-external'},
                        'toolchain': tc, 'stages': [{'name': n, 'status': 'passed'} for n in
                        ('source-identity', 'nix-evaluate', 'nix-realize', 'elaborate', 'stage-rtl', 'map', 'route', 'acceptance', 'pack', 'verify-result')],
                        'options': {}, 'implementation_acceptance': metrics, 'bitstream': v.file_identity(published, root)}
            manifest_path = root/'build-manifest.json'
            def replay(omit=None):
                manifest['artifacts'] = v.identity(root, sorted(str(p.relative_to(root)) for p in root.rglob('*')
                    if p.is_file() and p != manifest_path and str(p.relative_to(root)) != omit))
                v.write(manifest_path, manifest)
                return v.qualification_evidence(tool, recipe, manifest_path, manifest, verify_file)
            self.assertEqual(replay()[0], published)
            for stage_name in ('map', 'route', 'pack'):
                for name in v.execution_names(root, stage_name):
                    with self.subTest(stage=stage_name, name=name):
                        rel = f'{stage_name}/{name}'
                        path = root/rel
                        original = path.read_bytes()
                        path.write_bytes(original+b'tampered')
                        with self.assertRaisesRegex(ValueError, 'execution input differs'):
                            replay()
                        path.write_bytes(original)
                        with self.assertRaisesRegex(ValueError, 'incomplete private artifact inventory'):
                            replay(omit=rel)
                        path.unlink()
                        with self.assertRaisesRegex(ValueError, 'incomplete private artifact inventory'):
                            replay()
                        path.write_bytes(original)
            extra = root/'map/hdl-9999.vhd'
            extra.write_text('extra RTL')
            with self.assertRaisesRegex(ValueError, 'unexpected Vivado map RTL'):
                replay()
            extra.unlink()
            self.assertEqual(replay()[0], published)

    def test_missing_receipt_records_terminal_failure_before_realization(self):
        registry=discover(recipes.WORKSPACE)[0]
        recipe=registry.resolve('examples/blink-vivado')
        with tempfile.TemporaryDirectory() as temp, patch.object(tool,'BUILD_ROOT',Path(temp).resolve()), \
             patch.object(v,'receipt_path',return_value=Path(temp).resolve()/'missing'), \
             patch('build_manifest.source_identity',return_value={'dirty':False}), \
             patch('nix_execution.Admission') as admit, patch.object(v,'execute') as execute:
            with self.assertRaisesRegex(tool.FPGAToolError,'missing or non-private'):
                v.build(tool,argparse.Namespace(target=recipe.id),recipe,{})
            attempt=json.loads(next(Path(temp).resolve().rglob('build-manifest.json')).read_text())
            self.assertEqual(attempt['status'],'failed')
            self.assertEqual(attempt['engine'],'nix')
            self.assertNotIn('bitstream',attempt)
            admit.assert_not_called()
            execute.assert_not_called()

    def test_registry_dispatches_all_private_targets(self):
        registry=discover(recipes.WORKSPACE)[0]
        for name in v.TARGETS:
            recipe=registry.resolve(name)
            with patch.object(nix_targets,'discover',return_value=(registry,{name:{}})), \
                 patch.object(v,'build',return_value=Path('mock.bit')) as build:
                args=argparse.Namespace(target=name,board='basys3',backend=None)
                self.assertEqual(nix_targets.build(tool,args),Path('mock.bit'))
                build.assert_called_once_with(tool,args,recipe,{})

    def test_ordered_rtl_rejects_modified_staged_bytes(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve()
            (root/'pipelinec/top').mkdir(parents=True)
            (root/'vivado-inputs').mkdir()
            (root/'pipelinec/clocks.xdc').write_text('create_clock -add -name clk_100p0 -period 10.0 -waveform {0 5.0} [get_ports {clk_100p0}]\n')
            for name in ('blink.xdc','implement.tcl','bitstream.tcl'):
                (root/'vivado-inputs'/name).write_bytes((v.PROFILE/name).read_bytes())
            names=['package.vhd','top/top.vhd','child.vhd']
            for name in names: (root/'pipelinec'/name).write_text(name)
            prefix=Path('/workspace/build/basys3')/root.name/'pipelinec'
            (root/'pipelinec/vhdl_files.txt').write_text('\n'.join(str(prefix/n) for n in names))
            for i,name in enumerate([names[0],names[2],names[1]]):
                (root/'vivado-inputs'/f'hdl-{i:04d}.vhd').write_text(name)
            self.assertEqual(len(v.rtl_names(tool,root)['vivadoOrder']),3)
            (root/'vivado-inputs/hdl-0001.vhd').write_text('changed')
            with self.assertRaisesRegex(ValueError,'staged RTL differs'):
                v.rtl_names(tool,root)
