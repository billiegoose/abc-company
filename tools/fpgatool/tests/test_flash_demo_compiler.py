"""Compile real consumers whose native simulation masked elaboration failures."""
from pathlib import Path
import tempfile
import unittest

import PY_TO_LOGIC
import SYN


class FlashDemoCompilerTests(unittest.TestCase):
    def test_flash_demos_and_filename_reader_consumers_elaborate(self):
        examples = Path(__file__).resolve().parents[1] / 'examples'
        for name in ('flash_spi_read', 'flash_dspi_read', 'flash_qspi_read',
                     'fault_reporter_demo', 'flash_spi_write', 'flash_qspi_write',
                     'font_v2_file_reader_probe'):
            with self.subTest(example=name), tempfile.TemporaryDirectory() as tmp:
                SYN.SYN_OUTPUT_DIRECTORY = tmp
                SYN.TOP_LEVEL_MODULE = 'top'
                state = PY_TO_LOGIC.PARSE_FILE(str(examples / (name + '.py')))
                self.assertIn(name, state.main_mhz)


if __name__ == '__main__':
    unittest.main()
