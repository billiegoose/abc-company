"""Static dependency discovery fixtures; no imported design code is executed."""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from python_source_closure import ClosureError, discover


class PythonSourceClosure(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def put(self, name, text=''):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def scan(self, **kwargs):
        return discover(self.root, 'entry.py', **kwargs)

    def test_transitive_relative_cycle_and_initializer(self):
        self.put('entry.py', 'import pkg.sub.a as a\nfrom ns import leaf\nimport fractions\nraise RuntimeError("must not execute")\n')
        self.put('pkg/__init__.py', 'from . import init_dep\n')
        self.put('pkg/init_dep.py')
        self.put('pkg/sub/__init__.py')
        self.put('pkg/sub/a.py', 'from . import b\nfrom .. import init_dep\n')
        self.put('pkg/sub/b.py', 'from . import a\n')
        self.put('ns/leaf.py')
        self.put('pkg/unused.py')
        expected = ['entry.py', 'ns/leaf.py', 'pkg/__init__.py', 'pkg/init_dep.py',
                    'pkg/sub/__init__.py', 'pkg/sub/a.py', 'pkg/sub/b.py']
        self.assertEqual(self.scan(external=('fractions',)), expected)
        self.put('pkg/unused.py', 'this is not valid Python !!!')
        self.assertEqual(self.scan(external=('fractions',)), expected)
        self.put('ns/__init__.py')
        self.assertEqual(self.scan(external=('fractions',)), sorted(expected + ['ns/__init__.py']))

    def test_package_precedence_and_exported_attribute(self):
        self.put('entry.py', 'from pkg import value\nimport local\n')
        self.put('pkg.py', 'raise RuntimeError()')
        self.put('pkg/__init__.py', 'value = 2')
        self.put('local.py')
        self.put('local/unused.py')
        self.assertEqual(self.scan(), ['entry.py', 'local.py', 'pkg/__init__.py'])

    def test_unknown_import_and_external_shadow(self):
        self.put('entry.py', 'import missing.child')
        with self.assertRaisesRegex(ClosureError, 'unresolved import'):
            self.scan()
        self.assertEqual(self.scan(external=('missing',)), ['entry.py'])
        self.put('missing.py')
        with self.assertRaisesRegex(ClosureError, 'unresolved import'):
            self.scan(external=('missing',))

    def test_namespace_missing_child(self):
        self.put('entry.py', 'from ns import missing')
        self.put('ns/other.py')
        with self.assertRaisesRegex(ClosureError, 'unresolved namespace import'):
            self.scan()

    def test_bare_namespace_requires_selected_descendant(self):
        self.put('entry.py', 'import ns')
        self.put('ns/unused.py')
        with self.assertRaisesRegex(ClosureError, 'namespace has no selected source files'):
            self.scan()
        self.put('entry.py', 'import ns\nimport ns.unused')
        self.assertEqual(self.scan(), ['entry.py', 'ns/unused.py'])

    def test_symlinks_rejected(self):
        self.put('entry.py', 'import local')
        target = self.put('real.py')
        (self.root / 'local.py').symlink_to(target)
        with self.assertRaisesRegex(ClosureError, 'symlink'):
            self.scan()
        (self.root / 'local.py').unlink()
        (self.root / 'local').symlink_to(self.root, target_is_directory=True)
        with self.assertRaisesRegex(ClosureError, 'symlink'):
            self.scan()

    def test_dynamic_and_relative_imports_rejected(self):
        for text in ('__import__("local")', 'import importlib\nimportlib.import_module("local")', 'from . import local'):
            with self.subTest(text=text):
                self.put('entry.py', text)
                with self.assertRaises(ClosureError):
                    self.scan(external=('importlib',))


if __name__ == '__main__':
    unittest.main()
