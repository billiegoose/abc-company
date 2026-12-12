# Qualified runtime implementation intent; preparation is data, not evaluation.
{
  id = "raster-engine/runtime";
  aliases = [ "raster-engine" ];
  kind = "board";

  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    inputs = [
      "projects/raster-engine/firmware"
      "projects/raster-engine/scene-font-metrics.json"
      "projects/raster-engine/fpga"
      "projects/raster-engine/scripts/prepare_raster_engine.py"
      "projects/font/exports/Anana-Regular-v2.bin"
      "projects/raster-engine/anana_font_data.py"
      "projects/raster-engine/anana_unicode_data.py"
      "projects/raster-engine/binary_text.py"
      "projects/raster-engine/engine.py"
      "projects/raster-engine/python_backend.py"
      "tools/fpgatool/examples"
    ];
    prepare = {
      script = "projects/raster-engine/scripts/prepare_raster_engine.py";
      generated_entry = "raster-engine-source/raster_rounded.py";
    };
  };
  implementation = {
    timing_model = "rfv2-corrected";
    synthesis = "explicit-registers";
    fixed_elaboration = true;
    bitstream = "raster-rounded-1080p60-basys3";
    transforms = [ "pad-bram-data-lanes" "normalize-xc7" "buffer-bram-inputs" ];
    buffer_parity = true;
    padding = {
      names = [
        ".a_demand_fixed_banks" ".b_demand_fixed_banks" ".entry_demand_fixed_banks"
        ".curve_rom_demand_fixed_banks" "demand_entrant_boot"
        ".v_cp0_rounded_top" ".v_cp1_rounded_top" ".v_cp2_rounded_top"
      ];
      marked_names = [ "moving_packet_memory" ];
      count = 11;
    };
    route.seed = 4;
  };
  acceptance = {
    checks = [ "memory-pins" "bram-transform-projection" "bram-transform-retention" ];
    clocks = { clk_148p5 = 148.5; clk_74p25 = 74.25; jtag_drck = 12.0; jtag_update = 12.0; };
  };
  qualification = {
    checks = [ "raster-runtime-font-native" "raster-runtime-scene-native" "raster-runtime-exact-hdl" ];
    fixtures = [
      "projects/raster-engine/scenes/amber-components.json"
      "projects/raster-engine/scenes/breakout.json"
      "projects/font/exports/Anana-Regular-v2.bin"
    ];
    references = [
      "docs/engineering/raster-hot-font-qualification-2026-11-30.md"
      "docs/engineering/raster-runtime-font-qualification-2026-11-30.md"
      "docs/engineering/raster-staged-vbi-qualification-2026-11-30.md"
    ];
  };
  physical = {
    tests = [
      {
        id = "cold-boot-display";
        kind = "vga";
        instructions = "With authorized volatile configuration and a preloaded compatible RFV2 font and RDC2 scene, observe the physical 1080p60 monitor after cold boot. Do not write flash for this test.";
        expected = "The intended scene and all text are visible without a fault indication. Human visual confirmation is required.";
        destructive = false;
      }
      {
        id = "live-asset-replacement";
        kind = "vga";
        instructions = "After separate authorization of the actual filesystem write plan, replace the scene and layout-compatible font independently and restore the original assets. Observe the monitor after each replacement.";
        expected = "Both replacements are acknowledged without FPGA reset; the intended scene and font changes and restorations are visible.";
        destructive = true;
        operations = [ {
          kind = "flash-write";
          start = 2359296; # 0x240000
          length = 1835008; # 0x1c0000
          effect = "Maximum possible MFS1 journal and asset allocation extent; actual write addresses, content and restoration must be separately authorized.";
        } ];
      }
    ];
  };
}
