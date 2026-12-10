{
  id = "fpgatool/mouse-demo";
  kind = "board";
  board = "basys3";
  backend = "fpgatool-openxc7";
  implementation = {
    synthesis = "auto-pipelined";
    timing_model = "pinned-default";
    route.seed = 1;
    bitstream = "mouse_demo";
  };
  acceptance = {
    clocks.board = 100.0;
  };
  design = {
    entry = "tools/fpgatool/examples/mouse_demo.py";
    inputs = [
      "tools/fpgatool/examples/mouse_demo.py"
      "tools/fpgatool/examples/hardware/__init__.py"
      "tools/fpgatool/examples/fpgatool_board"
      "tools/fpgatool/examples/hardware/ps2_mouse.py"
      "tools/fpgatool/examples/hardware/mouse_cursor.py"
    ];
  };
  qualification = {
    references = [ "docs/migrations/fpgatool-basys3-hardware-validation.md" ];
    checks = [ "mouse-demo-native" ];
  };
  physical = {
    tests = [
      {
        id = "mouse-video";
        kind = "vga";
        instructions = "Observe the monitor, move the attached USB mouse in both axes to the screen edges, and press and release the left, middle and right buttons independently.";
        expected = "Stable black 640x480 image with a movable cursor, bounded coordinates, and corresponding button-color changes.";
        destructive = false;
      }
    ];
  };
}
