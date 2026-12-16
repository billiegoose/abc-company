"""Independent pass selection, exact replay, and rejection of altered evidence."""
from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import implementation
import recipes
from transforms import post_map, check_buffering, check_normalization, check_padding, config_for, pad
from test_buffer_bram_inputs import BramHoldRepairTests, cell


class TransformTests(unittest.TestCase):
    def test_non_raster_target_can_select_post_map_passes(self):
        impl = recipes.parse_implementation(dict(synthesis='explicit-registers', bitstream='generic', transforms=['normalize-xc7', 'buffer-bram-inputs'], buffer_parity=True), 'fpgatool-openxc7')
        self.assertTrue(impl.buffer_parity)
        original = BramHoldRepairTests().fixture()
        original['modules']['top']['cells']['scope'] = cell('$scopeinfo', {}, {})
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out/'top.json').write_text(json.dumps(original))
            post_map(out, config_for(impl))
            self.assertEqual(check_normalization(out, impl), [])
            mapped = json.loads((out/'top.json').read_text())
            routed = json.loads(json.dumps(mapped))
            for name, obj in routed['modules']['top']['cells'].items():
                if name.startswith('hold_repair_identity_'):
                    obj['attributes']['X_ORIG_TYPE'] = 'LUT1'
            audit = check_buffering(out, routed, impl)
            self.assertEqual(len(audit['changes']), 5)
            del routed['modules']['top']['cells'][audit['changes'][0]['lut']]
            with self.assertRaisesRegex(ValueError, 'missing from routed'):
                check_buffering(out, routed, impl)
            (out/'hold-repair-audit.json').write_text('{}')
            with self.assertRaisesRegex(ValueError, 'projection evidence differs'):
                check_buffering(out, routed, impl)

    def test_bad_configuration_fails_closed(self):
        for options in (dict(transforms=['buffer-bram-inputs']), dict(transforms=['normalize-xc7','pad-bram-data-lanes']), dict(buffer_parity=True), dict(transforms=['pad-bram-data-lanes']), dict(fixed_elaboration=True,synthesis='auto-pipelined')):
            with self.subTest(options=options), self.assertRaises(recipes.RecipeError):
                recipes.parse_implementation(dict({'synthesis':'explicit-registers','bitstream':'generic'}, **options), 'fpgatool-openxc7')

    def padding_fixture(self):
        params = {key: format(value, '032b') for key,value in dict(WIDTH=8,SIZE=2,RD_PORTS=1,WR_PORTS=0,RD_WIDE_CONTINUATION=0,WR_WIDE_CONTINUATION=0).items()}
        params.update(INIT='10101010'*2,RD_INIT_VALUE='0'*8,RD_ARST_VALUE='0'*8,RD_SRST_VALUE='0'*8)
        memory = dict(type='$mem_v2',parameters=params,attributes={},connections=dict(WR_DATA=[],WR_EN=[],RD_DATA=list(range(2,10))))
        original = dict(modules=dict(top=dict(ports={},netnames={},cells={'arbitrary_rom':memory})))
        return original

    def test_padding_only_mapped_handoff(self):
        impl = recipes.parse_implementation(dict(
            synthesis='explicit-registers', bitstream='generic',
            transforms=['pad-bram-data-lanes'],
            padding=dict(names=['arbitrary_rom'], count=1)), 'fpgatool-openxc7')
        config = config_for(impl)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            (out/'fixed-coarse.json').write_text(json.dumps(self.padding_fixture()))
            pad(out, config)
            # Model Yosys's successful mapping output, with noncanonical JSON
            # whitespace. The replay tests the publication boundary, not Yosys.
            mapped = BramHoldRepairTests().fixture()
            (out/'fixed-mapped.json').write_text(json.dumps(mapped, indent=2))
            post_map(out, config)
            self.assertEqual(len(check_padding(out, impl)), 1)
            # Preserve the valid coarse projection and audit; alter only the
            # final route input. This previously passed check_padding.
            top = json.loads((out/'top.json').read_text())
            top['modules']['top']['cells']['ff']['connections']['D'] = ['0']
            from buffer_bram_inputs import encode
            (out/'top.json').write_bytes(encode(top))
            with self.assertRaisesRegex(ValueError, 'mapped handoff evidence differs'):
                check_padding(out, impl)
            post_map(out, config)
            # Also reject an inconsistent retained mapped intermediate.
            (out/'fixed-mapped.json').write_text(json.dumps(top))
            with self.assertRaisesRegex(ValueError, 'mapped handoff evidence differs'):
                check_padding(out, impl)

    def test_padding_selection_is_data_driven(self):
        from transforms import pad_document
        original = self.padding_fixture()
        config = dict(padding_names=['arbitrary_rom'],padding_marked_names=[],padding_count=1)
        result, report = pad_document(original, config)
        self.assertEqual(report[0]['padded_width'], 9)
        self.assertEqual(result['modules']['top']['cells']['arbitrary_rom']['connections']['RD_DATA'][:8], list(range(2,10)))
        with self.assertRaisesRegex(ValueError, 'padding candidates'):
            pad_document(original, dict(config,padding_count=2))
