{ lib, ... }:
{
  imports = [ ./openxc7-candidate.nix ];
  id = "fpgatool/led-chaser";
  design = {
    machine = "user-io";
    inputs = [ "flake.nix" "flake.lock" "nix" "tools/fpgatool/examples/hardware" "tools/fpgatool/boards" "tools/fpgatool/toolchain" ];
  };
  implementation = { synthesis = lib.mkForce "explicit-registers"; bitstream = "led_chaser"; route.seed = 1; };
  qualification.checks = [ "led-chaser-native" ];
  physical.tests = [
    {
      id = "controls";
      kind = "manual";
      instructions = "With all switches off, observe the moving LED and segment pattern. Toggle switches SW0 through SW15 individually. Hold BTNL and BTNR to reverse direction, BTNU and BTND to change speed, and BTNC to pause; release BTNC to resume.";
      expected = "One moving LED and segment with switches off; each switch inverts its corresponding LED and two segment positions. Left/right select opposite directions, up/down select approximately double/half speed, center pauses and release resumes.";
      destructive = false;
    }
  ];
}
