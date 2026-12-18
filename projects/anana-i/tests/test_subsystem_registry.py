"""Independent allocation literals, hostile registries and sparse ABI routing."""
import copy
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / 'scripts/generate_error_codes.py'
g = runpy.run_path(str(GENERATOR))
VECTORS = json.loads(Path(__file__).with_name('subsystem_vectors.json').read_text())


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = json.loads((ROOT / 'anana_i/subsystems.json').read_text())
        self.abi = json.loads((ROOT / 'abi/v2/abi.json').read_text())

    def reject(self, mutate):
        mutate(self.registry)
        with self.assertRaises(ValueError):
            g['validate'](self.registry)

    def test_checked_in_generation_and_independent_constants(self):
        g['generate'](check=True)
        hardware = runpy.run_path(str(ROOT / 'anana_i/subsystem_ids.py'))
        errors = runpy.run_path(str(ROOT / 'anana_i/error_codes.py'))
        host = runpy.run_path(str(ROOT / 'anana_i/host_constants.py'))
        self.assertEqual({k.removeprefix('SUBSYSTEM_'):v for k,v in hardware.items()
                          if k.startswith('SUBSYSTEM_')}, VECTORS['subsystems'])
        self.assertEqual({k:v for k,v in errors.items() if k.isupper()}, VECTORS['diagnostics'])
        self.assertEqual(host['DIAGNOSTICS'], VECTORS['diagnostics'])
        self.assertEqual({k:v.hex() for k,v in host['ADDRESSES'].items()}, VECTORS['addresses'])
        self.assertEqual(host['SUBSYSTEMS'], {r['name']:int(r['id'],16) for r in self.registry['subsystems']})
        self.assertEqual({k:list(v[1:2]) for k,v in host['ADDRESSES'].items()}, self.abi['addresses'])
        self.assertEqual({f'{v:04X}':k for k,v in host['DIAGNOSTICS'].items() if v >> 8 in (4,5)}, self.abi['diagnostics'])
        for row in self.registry['codes']:
            if row['status'] == 'active':
                owner = next(r for r in self.registry['subsystems'] if r['name'] == row['subsystem'])
                self.assertEqual(int(row['code'],16) >> 8, int(owner['id'],16))

    def test_duplicate_subsystem_ids_and_names(self):
        for key in ('id','name','symbol','abi_name'):
            with self.subTest(key=key):
                original = copy.deepcopy(self.registry)
                self.reject(lambda r: r['subsystems'][4].update({key:r['subsystems'][3][key]}))
                self.registry = original

    def test_invalid_subsystem_ids(self):
        for number in ('00','100','-1','ff',True):
            with self.subTest(number=number):
                original = copy.deepcopy(self.registry)
                with self.assertRaises((ValueError, TypeError)):
                    self.registry['subsystems'][4]['id'] = number
                    g['validate'](self.registry)
                self.registry = original

    def test_active_code_and_symbol_collisions(self):
        for change in ({'symbol':'OTHER'}, {'code':'0102'}):
            original = copy.deepcopy(self.registry)
            self.reject(lambda r: r['codes'].append(dict(r['codes'][1], **change)))
            self.registry = original

    def test_invalid_ranges_and_owners(self):
        for change in ({'code':'0100'}, {'code':'0101-0201'}, {'code':'01FF-0101'},
                       {'code':'0101-0102'}, {'code':'10000'}, {'code':'abcd'},
                       {'code':'0205'}, {'subsystem':'Missing'}, {'status':'unknown'},
                       {'subsystem':'Lifecycle','code':'0601'}):
            with self.subTest(change=change):
                original = copy.deepcopy(self.registry)
                self.reject(lambda r: r['codes'][1].update(change))
                self.registry = original

    def test_zero_sentinel_is_exact_and_required(self):
        for change in ({'code':'0103'}, {'symbol':'HEALTHY'}, {'subsystem':'QSPI'}, {'status':'active'}):
            original = copy.deepcopy(self.registry)
            self.reject(lambda r: r['codes'][0].update(change))
            self.registry = original
        self.reject(lambda r: r['codes'].pop(0))

    def test_reserved_active_and_legacy_overlap(self):
        for row in [dict(code='0101-01FF',subsystem='QSPI',symbol='',status='reserved',meaning='collision'),
                    dict(code='0301',subsystem='JTAG',symbol='JTAG_FAULT',status='active',meaning='reserved'),
                    dict(code='03FF',subsystem='JTAG',symbol='',status='reserved',meaning='overlap'),
                    dict(code='0302',subsystem='Legacy probe',symbol='',status='legacy',meaning='legacy overlap'),
                    dict(code='0401',subsystem='Legacy probe',symbol='',status='legacy',meaning='legacy overlap')]:
            original = copy.deepcopy(self.registry)
            self.reject(lambda r: r['codes'].append(row))
            self.registry = original

    def test_legacy_high_bytes_cannot_be_assigned_even_without_new_errors(self):
        for number in ('10','60','7A','9F','B3','C3','D3','E6'):
            original = copy.deepcopy(self.registry)
            self.reject(lambda r: r['subsystems'][5].update(id=number))
            self.registry = original

    def test_legacy_context_and_jtag_reservation_are_preserved(self):
        host = runpy.run_path(str(ROOT / 'anana_i/host_constants.py'))
        self.assertEqual(host['LEGACY_RANGES'], [r for r in self.registry['codes'] if r['status']=='legacy'])
        self.assertEqual([r['code'] for r in host['LEGACY_RANGES']],
            ['1000','1001-1008','1000-1FFF','2000-2FFF','3000-3FFF','4000-4FFF',
             '5000-5FFF','6000-6FFF','7000-7FFF','7A00-7A1F','8000-8FFF','9000-9FFF',
             'B000-B3FF','C000-C3FF','D000-D3FF','E000-E6FF','600D'])
        self.assertIn('success marker', host['LEGACY_RANGES'][-1]['meaning'])
        jtag = [r for r in self.registry['codes'] if r['subsystem']=='JTAG']
        self.assertEqual([(r['code'],r['status'],r['symbol']) for r in jtag], [('0301-03FF','reserved','')])
        table = (ROOT/'anana_i/error_codes.tsv').read_text()
        with (ROOT/'anana_i/error_codes.tsv').open() as f:
            self.assertEqual(list(csv.DictReader(f,delimiter='\t')),self.registry['codes'])
        # Exact predecessor rows, including every meaning and contextual overlap.
        preserved = '\n'.join(line for line in table.splitlines()
                              if line.split('\t')[1] not in ('Fabric','Broker'))+'\n'
        self.assertEqual(hashlib.sha256(preserved.encode()).hexdigest(),
                         VECTORS['compatibility_tsv_sha256'])

    def test_schema_disagreement_rejected(self):
        for field in ('addresses','diagnostics'):
            changed = copy.deepcopy(self.abi)
            changed[field].pop(next(iter(changed[field])))
            with self.assertRaises(ValueError):
                g['render'](self.registry, changed)

    def test_check_rejects_stale_and_missing_views_without_writing(self):
        outputs = g['render'](self.registry, self.abi)
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name, content in outputs.items():
                for stale in (None, content+'# stale\n'):
                    for other, text in outputs.items(): (root/other).write_text(text)
                    path = root/name
                    if stale is None: path.unlink()
                    else: path.write_text(stale)
                    before = {p.name:p.read_bytes() for p in root.iterdir()}
                    with self.assertRaisesRegex(ValueError, name.replace('.',r'\.')):
                        g['generate'](output=root,check=True)
                    self.assertEqual({p.name:p.read_bytes() for p in root.iterdir()},before)

    def test_cli_check_has_nonzero_failure_exit(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for folder in ('scripts','anana_i','abi/v2'): (root/folder).mkdir(parents=True)
            script = root/'scripts/generate_error_codes.py'
            script.write_bytes(GENERATOR.read_bytes())
            (root/'abi/v2/abi.json').write_text(json.dumps(self.abi))
            registry = root/'anana_i/subsystems.json'
            registry.write_text(json.dumps(self.registry))
            g['generate'](registry=registry,output=root/'anana_i')
            def check(ok):
                result = subprocess.run([sys.executable,str(script),'--check'],capture_output=True,timeout=10)
                self.assertEqual(result.returncode == 0,ok,result.stderr.decode())
            check(True)
            (root/'anana_i/host_constants.py').write_text('stale')
            check(False)
            g['generate'](registry=registry,output=root/'anana_i')
            self.registry['subsystems'][4]['id']='04'
            registry.write_text(json.dumps(self.registry))
            check(False)

    def test_sparse_routing_uses_components_not_dense_port_indices(self):
        spec = importlib.util.spec_from_file_location('registry_abi_fixture',ROOT/'abi/v2/reference.py')
        a = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = a
        spec.loader.exec_module(a)
        f = a.Fabric(a.Broker())
        f.routes = {tuple(r['path']):r['incarnation'] for r in VECTORS['sparse_routes']}
        f.high = dict(f.routes)
        for row in VECTORS['sparse_routes']:
            path = tuple(row['path'])
            self.assertEqual(a.address(path).hex(),row['wire'])
            self.assertEqual(a.path_of(bytes.fromhex(row['wire'])),path)
            f.route(path,row['incarnation'])
            with self.assertRaises(a.Fault) as error: f.route(path,row['incarnation']+1)
            self.assertEqual(error.exception.name,'STALE')
        for path in VECTORS['absent_routes']:
            with self.assertRaises(a.Fault) as error: f.route(tuple(path),1)
            self.assertEqual(error.exception.name,'NO_ROUTE')


if __name__ == '__main__':
    unittest.main()
