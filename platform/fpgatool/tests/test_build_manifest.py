"""Named build attempt evidence and isolation, with no hardware or synthesis."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import build_manifest as manifest
import fpgatool
import implementation
import targets
from nix_targets import discover


class ManifestTests(unittest.TestCase):
    def test_nix_artifact_inventory_covers_nested_build_and_cache_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            attempt = object.__new__(manifest.Attempt)
            attempt.directory = root
            attempt.path = root/'build-manifest.json'
            attempt.data = {'engine': 'nix'}
            paths = ['nix/prepare/platform/fpgatool/build/runtime/top.py',
                     'nix/prepare/cache/receipt.json', 'nix/elaborate/rtl/top.vhd',
                     'legacy/cache/memo.json', 'legacy/build/private.py']
            for name in paths:
                path = root/name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(name)
            attempt.collect_artifacts()
            self.assertEqual([row['path'] for row in attempt.data['artifacts']], sorted(paths[:3]))
            (root/'nix/prepare/link').symlink_to('/etc/passwd')
            with self.assertRaisesRegex(manifest.ManifestError, 'symlink in exported Nix'):
                attempt.collect_artifacts()

    def test_qualification_yaml_is_not_a_build_input(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory).resolve()
            target = root/'nix/targets/examples/blink'
            target.mkdir(parents=True)
            module = target/'default.nix'
            module.write_text('{}')
            def git(*args):
                subprocess.run(['git', '-C', str(root), *args], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            git('init'); git('add', '.'); git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-m', 'fixture')
            before = manifest.source_identity(root, [root/'nix'])
            (target/'qualification.yaml').write_text('evidence: yup\n')
            self.assertEqual(before, manifest.source_identity(root, [root/'nix']))
            git('add', '.')
            self.assertEqual(before, manifest.source_identity(root, [root/'nix']))
            module.write_text('{ changed = true; }')
            self.assertTrue(manifest.source_identity(root, [root/'nix'])['dirty'])

    def test_source_identity_clean_dirty_ignored_and_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            def git(*args):
                return subprocess.check_output(['git', '-C', str(root), *args], stderr=subprocess.STDOUT)
            git('init', '-q')
            (root/'source').mkdir()
            (root/'source/main.py').write_text('x = 1\n')
            (root/'source/link.py').symlink_to('main.py')
            (root/'.gitignore').write_text('ignored.py\n__pycache__/\n')
            git('add', '.')
            git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'baseline')
            before = manifest.source_identity(root, [root/'source'])
            self.assertFalse(before['dirty'])
            self.assertEqual(len(before['files']), 2)
            (root/'source/__pycache__').mkdir()
            (root/'source/__pycache__/main.pyc').write_bytes(b'cache')
            self.assertEqual(before, manifest.source_identity(root, [root/'source']))
            (root/'source/ignored.py').write_text('different\n')
            dirty = manifest.source_identity(root, [root/'source'])
            self.assertTrue(dirty['dirty'])
            self.assertEqual(dirty['untracked_inputs'], ['source/ignored.py'])
            self.assertNotEqual(dirty['input_sha256'], before['input_sha256'])
            (root/'source/main.py').write_text('x = 2\n')
            self.assertNotEqual(dirty['input_sha256'], manifest.source_identity(root, [root/'source'])['input_sha256'])
            (root/'source/escape').symlink_to('/etc/passwd')
            with self.assertRaisesRegex(manifest.ManifestError, 'unsafe source input'):
                manifest.source_files(root, [root/'source'])

    def test_ignored_untracked_symlink_to_tracked_file_is_dirty(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            def git(*args):
                return subprocess.check_output(['git', '-C', str(root), *args])
            git('init', '-q')
            (root/'source').mkdir()
            (root/'source/main.py').write_text('x = 1\n')
            (root/'alias').symlink_to('source', target_is_directory=True)
            (root/'.gitignore').write_text('ignored-link.py\n')
            git('add', '.')
            git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid', 'commit', '-qm', 'baseline')
            paths = [root/'source', root/'alias/main.py']
            clean = manifest.source_identity(root, paths)
            self.assertFalse(clean['dirty'])
            self.assertEqual(clean['untracked_inputs'], [])
            (root/'source/ignored-link.py').symlink_to('main.py')
            self.assertEqual(git('status', '--porcelain'), b'')
            dirty = manifest.source_identity(root, paths)
            self.assertTrue(dirty['dirty'])
            self.assertEqual(dirty['untracked_inputs'], ['source/ignored-link.py'])
            self.assertNotEqual(dirty['input_sha256'], clean['input_sha256'])
            link = next(row for row in dirty['files'] if row['path'] == 'source/ignored-link.py')
            self.assertEqual(link['resolved_path'], 'source/main.py')
            self.assertEqual(link['symlink'], 'main.py')

    def test_direct_entry_alias_outside_input_scope_is_inventoried(self):
        from dataclasses import replace
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            def git(*args):
                return subprocess.check_output(['git', '-C', str(root), *args])
            git('init', '-q')
            tool = root/'platform/fpgatool'
            for name in ('boards', 'scripts', 'examples', 'entrypoints'):
                (tool/name).mkdir(parents=True, exist_ok=True)
            for name in ('host_environment.py', 'podman_host.py', 'fpgatool.py', 'targets.py',
                         'recipes.py', 'implementation.py', 'nix_boards.py', 'build_manifest.py',
                         'netlist_compression.py', 'storage_policy.py', 'build_guard.py', 'storage-policy.json'):
                (tool/name).write_text('fixture\n')
            for name in ('nix/targets', 'nix/schemas', 'nix/lib', 'hardware/boards/basys3', 'hardware/python'):
                (root/name).mkdir(parents=True)
            for name in ('nix/schemas/target.nix', 'nix/lib/targets.nix', 'flake.lock', 'nix/boards.nix', 'nix/schemas/board.nix', 'nix/lib/boards.nix', 'hardware/boards/basys3/board.nix', 'platform/fpgatool/nix_targets.py'):
                (root/name).write_text('fixture\n')
            (tool/'programming').mkdir()
            (tool/'programming/commands.py').write_text('fixture\n')
            compiler = root/'toolchains/fpgatool'
            (compiler/'toolchain').mkdir(parents=True)
            (compiler/'scripts').mkdir()
            (compiler/'toolchain.lock.toml').write_text('fixture\n')
            contracts = root/'platform/fpga_contracts'
            contracts.mkdir(parents=True)
            (contracts/'nix_boards.py').write_text('fixture\n')
            source = tool/'examples/main.py'
            source.write_text('x = 1\n')
            recipe_path = tool/'target.nix'
            recipe_path.write_text('fixture\n')
            (root/'.gitignore').write_text('platform/fpgatool/entrypoints/\n')
            git('add', '.')
            git('-c', 'user.name=Test', '-c', 'user.email=test@example.invalid',
                'commit', '-qm', 'baseline')
            template = discover(targets.WORKSPACE)[0].resolve('examples/blink')
            recipe = replace(template, path=recipe_path, entry=source, inputs=(source,),
                             qualification=replace(template.qualification, fixtures=()))
            with mock.patch.object(targets, 'WORKSPACE', root):
                baseline = manifest.source_identity(root, targets.source_scope(recipe))
                self.assertFalse(baseline['dirty'])
                entry = tool/'entrypoints/start.py'
                entry.symlink_to('../examples/main.py')
                self.assertEqual(git('status', '--porcelain'), b'')
                aliased = replace(recipe, entry=entry)
                scope = targets.source_scope(aliased)
                self.assertIn(entry, scope)
                identity = manifest.source_identity(root, scope)
                self.assertTrue(identity['dirty'])
                self.assertEqual(identity['untracked_inputs'],
                                 ['platform/fpgatool/entrypoints/start.py'])
                self.assertNotEqual(identity['input_sha256'], baseline['input_sha256'])
                row = next(row for row in identity['files']
                           if row['path'] == 'platform/fpgatool/entrypoints/start.py')
                self.assertEqual(row['symlink'], '../examples/main.py')
                self.assertEqual(row['resolved_path'], 'platform/fpgatool/examples/main.py')
                chain = tool/'entrypoints/chain.py'
                chain.symlink_to('start.py')
                with self.assertRaisesRegex(manifest.ManifestError, 'chained source symlinks'):
                    manifest.source_identity(root, targets.source_scope(replace(recipe, entry=chain)))

    def test_chained_source_symlinks_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            source = root/'source'
            source.mkdir()
            (source/'main.py').write_text('x = 1\n')
            (source/'direct.py').symlink_to('main.py')
            (root/'alias').symlink_to('source', target_is_directory=True)
            # Preserve support for one file link and one directory alias.
            manifest.source_files(root, [source/'direct.py', root/'alias/main.py'])
            (source/'chain.py').symlink_to('direct.py')
            (root/'via-directory.py').symlink_to('alias/main.py')
            (root/'absolute-chain.py').symlink_to(source/'direct.py')
            (root/'cycle.py').symlink_to('cycle.py')
            for path in (source/'chain.py', root/'alias/direct.py',
                         root/'via-directory.py', root/'absolute-chain.py', root/'cycle.py'):
                with self.subTest(path=path.name):
                    with self.assertRaisesRegex(manifest.ManifestError, 'chained source symlinks'):
                        manifest.source_files(root, [path])

    def test_reservation_concurrent_and_collision_never_adopted(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            with ThreadPoolExecutor(max_workers=8) as pool:
                attempts = list(pool.map(lambda _: manifest.reserve_attempt(root, 'basys3', 'examples/blink'), range(32)))
            self.assertEqual(len(set(attempts)), 32)
            with mock.patch.object(manifest, 'uuid4', return_value=mock.Mock(hex='fixed')), mock.patch.object(manifest, 'datetime') as clock:
                clock.now.return_value.strftime.return_value = 'same_'
                first = manifest.reserve_attempt(root, 'basys3', 'examples/blink')
                (first/'old.bit').write_bytes(b'old')
                with self.assertRaises(FileExistsError):
                    manifest.reserve_attempt(root, 'basys3', 'examples/blink')
                self.assertEqual((first/'old.bit').read_bytes(), b'old')

    def test_failure_record_and_finalization(self):
        recipe = discover(targets.WORKSPACE)[0].resolve('examples/blink')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            attempt = manifest.Attempt(root, targets.WORKSPACE, recipe, recipe.id, {})
            log = root/'tool.log'
            log.write_text('failed\n')
            tool = mock.Mock()
            tool.run.return_value = subprocess.CompletedProcess(['tool'], 7)
            with self.assertRaises(subprocess.CalledProcessError) as raised:
                attempt.command(tool, 'compile', ['tool', str(targets.WORKSPACE/'input')], log_path=log)
            attempt.finish(raised.exception)
            saved = attempt.path.read_bytes()
            data = json.loads(saved)
            self.assertEqual(data['status'], 'failed')
            self.assertEqual(data['failure']['returncode'], 7)
            self.assertEqual(data['stages'][0]['argv'], ['tool', '${WORKSPACE}/input'])
            self.assertEqual(data['stages'][0]['status'], 'failed')
            self.assertEqual(data['artifacts'], [{'path': 'tool.log', 'bytes': 7, 'sha256': hashlib.sha256(b'failed\n').hexdigest()}])
            with self.assertRaises(manifest.ManifestError):
                attempt.finish()
            with self.assertRaises(manifest.ManifestError):
                manifest.Attempt(root, targets.WORKSPACE, recipe, recipe.id, {})
            self.assertEqual(saved, attempt.path.read_bytes())


    def test_list_and_describe_cli_are_data_only(self):
        cli = [sys.executable, str(ROOT/'fpgatool.py')]
        text = subprocess.check_output(cli + ['targets'], text=True)
        self.assertIn('examples/blink', text)
        self.assertIn('raster-engine/runtime', text)
        only = subprocess.check_output(cli + ['targets', '--project', 'raster-engine'], text=True)
        self.assertNotIn('examples/blink', only)
        desc = json.loads(subprocess.check_output(cli + ['describe', 'raster-engine'], text=True))
        self.assertEqual(desc['recipe']['id'], 'raster-engine/runtime')
        self.assertEqual(desc['options']['seed'], 4)
        self.assertEqual(desc['options']['timing_model'], 'rfv2-corrected')
        self.assertEqual(desc['options']['transforms'], ['pad-bram-data-lanes', 'normalize-xc7', 'buffer-bram-inputs'])


if __name__ == '__main__':
    unittest.main()
