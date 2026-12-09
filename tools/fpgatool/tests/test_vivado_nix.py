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
import vivado_nix as v


class VivadoNixTests(unittest.TestCase):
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

    def test_missing_receipt_records_terminal_failure_before_realization(self):
        registry=recipes.discover_recipes()
        recipe=registry.resolve('fpgatool/blink-vivado')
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
        registry=recipes.discover_recipes()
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
