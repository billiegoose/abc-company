{
  id = "fpgatool/kitchen-sink-demo";
  kind = "board";
  board = "basys3";
  backend = "fpgatool-openxc7";
  implementation = {
    synthesis = "auto-pipelined";
    timing_model = "pinned-default";
    route.seed = 1;
    bitstream = "kitchen_sink_demo";
  };
  acceptance = {
    clocks.board = 100.0;
    clocks.pixel = 148.5;
  };
  # Original monolithic implementation; alias cutover is a later task.
  design = {
    entry = "tools/fpgatool/examples/kitchen_sink_demo.py";
    inputs = [
      "tools/fpgatool/examples/kitchen_sink_demo.py"
      "tools/fpgatool/examples/hardware/__init__.py"
      "tools/fpgatool/examples/fpgatool_board"
      "tools/fpgatool/examples/hardware/led_chaser.py"
      "tools/fpgatool/examples/hardware/buttons.py"
      "tools/fpgatool/examples/hardware/uart_mailbox.py"
      "tools/fpgatool/examples/hardware/uart_rx.py"
      "tools/fpgatool/examples/hardware/uart_tx.py"
      "tools/fpgatool/examples/hardware/vga_test_bars.py"
      "tools/fpgatool/examples/hardware/mouse_cursor.py"
      "tools/fpgatool/examples/hardware/ps2_mouse.py"
      "tools/fpgatool/examples/hardware/xilinx7_clock.py"
    ];
  };
  qualification = {
    references = [ "docs/migrations/fpgatool-basys3-hardware-validation.md" ];
    checks = [ "kitchen-sink-native" ];
  };
  physical = {
    tests = [
      {
        id = "echo-bytes";
        kind = "automated";
        assertion = "uart-echo";
        instructions = "Send ANANA! over the selected board USB-UART bridge at 115200 baud, 8-N-1.";
        expected = "Exactly the six transmitted bytes in order without extras.";
        destructive = false;
      }
      {
        id = "controls";
        kind = "manual";
        instructions = "With all switches off, observe the moving LED and segment pattern. Toggle switches SW0 through SW15 individually. Hold BTNL and BTNR to reverse direction, BTNU and BTND to change speed, and BTNC to pause; release BTNC to resume.";
        expected = "One moving LED and segment with switches off; each switch inverts its corresponding LED and two segment positions. Left/right select opposite directions, up/down select approximately double/half speed, center pauses and release resumes.";
        destructive = false;
      }
      {
        id = "video-and-mouse";
        kind = "vga";
        instructions = "Observe the 1080p test pattern while moving the mouse across both axes to the edges. Press and release left, middle and right buttons; exercise the board controls while the image is displayed.";
        expected = "Stable 1920x1080 test bars and geometry markers, coherent cursor movement and click-color changes; board controls do not disrupt video.";
        destructive = false;
      }
    ];
  };
}
