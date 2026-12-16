"""Host-side tests for the optional post-map hold repair."""
import copy
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('buffer_bram_inputs', Path(__file__).resolve().parents[3] / 'toolchains/fpgatool/scripts/buffer_bram_inputs.py')
buffer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(buffer)


def cell(kind, inputs, outputs):
    return dict(type=kind, parameters={}, attributes={},
                port_directions={**dict.fromkeys(inputs, 'input'), **dict.fromkeys(outputs, 'output')},
                connections={**inputs, **outputs})


class BramHoldRepairTests(unittest.TestCase):
    def fixture(self):
        return {'modules': {'top': {'ports': {'unused': {'direction': 'input', 'bits': [1000]}}, 'netnames': {}, 'cells': {
            'ff': cell('FDRE', {'D': [2]}, {'Q': [3]}),
            'lut': cell('LUT1', {'I0': [3]}, {'O': [4]}),
            'memory': cell('RAMB18E1', {'DIADI': [3, 4, '0', 3], 'DIBDI': [3], 'ADDRARDADDR': [3]}, {'DOADO': [5]}),
            'other': cell('RAMB36E1', {'DIADI': [3], 'DIPADIP': [3]}, {'DOADO': [6]}),
        }}}}

    def test_direct_data_inputs_only(self):
        original = self.fixture()
        baseline = copy.deepcopy(original)
        result, audit = buffer.buffer_inputs(original)
        self.assertEqual(original, baseline)
        self.assertEqual(len(audit['changes']), 4)
        self.assertTrue(audit['logical_projection_verified'])
        cells = result['modules']['top']['cells']
        self.assertEqual(cells['memory']['connections']['DIADI'][1:3], [4, '0'])
        self.assertEqual(cells['memory']['connections']['ADDRARDADDR'], [3])
        self.assertEqual(cells['other']['connections']['DIPADIP'], [3])
        self.assertTrue(all(c['repaired_net'] > 1000 for c in audit['changes']))
        self.assertEqual(len({c['repaired_net'] for c in audit['changes']}), 4)
        buffer.verify_projection(original, result, audit['changes'])
        self.assertEqual(buffer.buffer_inputs(original), (result, audit))

    def test_opt_in_packed_data_lanes(self):
        original = self.fixture()
        result, audit = buffer.buffer_inputs(original, include_parity=True)
        self.assertEqual(len(audit['changes']), 5)
        parity = [c for c in audit['changes'] if c['port'] == 'DIPADIP']
        self.assertEqual(len(parity), 1)
        self.assertEqual(parity[0]['cell'], 'other')
        self.assertEqual(result['modules']['top']['cells']['other']['connections']['DIPADIP'], [parity[0]['repaired_net']])
        buffer.verify_projection(original, result, audit['changes'])

    def test_rejects_nonidentity_projection(self):
        original = self.fixture()
        result, audit = buffer.buffer_inputs(original)
        result['modules']['top']['cells'][audit['changes'][0]['lut']]['parameters']['INIT'] = '01'
        with self.assertRaises(AssertionError):
            buffer.verify_projection(original, result, audit['changes'])

    def test_no_duplicate_buffering(self):
        result, _ = buffer.buffer_inputs(self.fixture())
        second, audit = buffer.buffer_inputs(result)
        self.assertEqual(second, result)
        self.assertEqual(audit['changes'], [])

    def test_ambiguous_driver_not_rewritten(self):
        original = self.fixture()
        original['modules']['top']['cells']['another'] = cell('FDRE', {'D': [2]}, {'Q': [3]})
        result, audit = buffer.buffer_inputs(original)
        self.assertEqual(result, original)
        self.assertEqual(audit['changes'], [])
