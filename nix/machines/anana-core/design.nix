# Static Python closure; verified by the target-modules check.
{
  entry = "tools/fpgatool/examples/anana_core.py";
  inputs = [
    "tools/fpgatool/examples/anana_core.py"
    "tools/fpgatool/examples/fpgatool_board/__init__.py"
    "tools/fpgatool/examples/fpgatool_board/basys3/__init__.py"
    "tools/fpgatool/examples/fpgatool_board/basys3/part35t.py"
    "tools/fpgatool/examples/fpgatool_board/basys3/qspi.py"
    "tools/fpgatool/examples/fpgatool_board/basys3/seven_segment.py"
    "tools/fpgatool/examples/fpgatool_board/basys3/seven_segment_display.py"
    "tools/fpgatool/examples/hardware/QSPI.py"
    "tools/fpgatool/examples/hardware/__init__.py"
    "tools/fpgatool/examples/hardware/anana_core.py"
    "tools/fpgatool/examples/hardware/error_codes.py"
    "tools/fpgatool/examples/hardware/fault_reporter.py"
    "tools/fpgatool/examples/hardware/flash.py"
    "tools/fpgatool/examples/hardware/mini_filesystem.py"
    "tools/fpgatool/examples/hardware/qspi_burst.py"
    "tools/fpgatool/examples/hardware/seven_segment_glyphs.py"
  ];
}
