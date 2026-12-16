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
    checks = [ "standard-pins" ];
    clocks.board = 100.0;
  };
  design = {
    entry = "platform/fpgatool/examples/mouse_demo.py";
    inputs = import ./_inputs.nix;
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
