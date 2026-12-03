"""Mock the Raster diagnostic port while exercising its real broker admission."""

from contextlib import nullcontext
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fpga import debug
from fpga.workspace import resolve_tool_root

sys.path.insert(0, str(resolve_tool_root()))
import applepie


class DiagnosticUartTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        state = {'sequence': 0, 'lease_token': str(uuid4())}
        for fixture in (
            patch.dict('os.environ', PGC_SESSION_ID='raster-uart-test'),
            patch.object(applepie.Path, 'home', return_value=self.home),
            patch.object(applepie, 'credentials',
                         side_effect=lambda _: nullcontext((state, lambda: None))),
            patch.object(applepie, 'request', side_effect=self.reply),
            patch.object(debug, 'os'),
        ):
            fixture.start()
            self.addCleanup(fixture.stop)

    def reply(self, session, command, **fields):
        if command == 'finish_operation':
            debug.os.close.assert_called_once_with(42)
        return {'operation_token': str(uuid4())}

    def test_denied_capture_never_opens_uart(self):
        applepie.request.side_effect = applepie.Denied('lease_yielding')
        with self.assertRaisesRegex(applepie.Denied, 'lease_yielding'):
            debug.read_serial('/dev/mock', 3)
        debug.os.open.assert_not_called()

    def test_uart_closes_before_finish_even_when_terminal_setup_fails(self):
        debug.os.open.return_value = 42
        with patch.object(debug.termios, 'tcgetattr', side_effect=OSError('serial setup failed')):
            with self.assertRaisesRegex(OSError, 'serial setup failed'):
                debug.read_serial('/dev/mock', 3)
        self.assertEqual(applepie.request.call_args.args[1], 'finish_operation')
        self.assertFalse(list(self.home.rglob('basys3.lock')))
