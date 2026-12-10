# Static Python closure; verified by the target-modules check.
{
  entry = "tools/fpgatool/examples/blink.py";
  inputs = [
    "tools/fpgatool/examples/blink.py"
    "tools/fpgatool/examples/fpgatool_board/__init__.py"
    "tools/fpgatool/examples/fpgatool_board/basys3/__init__.py"
    "tools/fpgatool/examples/fpgatool_board/basys3/leds.py"
    "tools/fpgatool/examples/fpgatool_board/basys3/part35t.py"
    "tools/fpgatool/examples/fpgatool_board/basys3/seven_segment.py"
    "tools/fpgatool/examples/hardware/__init__.py"
    "tools/fpgatool/examples/hardware/blink.py"
  ];
}
