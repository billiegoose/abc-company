# UART font variants have different glyph, timing and flash-read contracts.
{ variant }:
let
  variants = {
    binary = { stem = "vga_uart_1920_1080_demo"; check = "legacy-binary"; seed = 1; rfv2 = false; glyphs = "Binary white glyphs; unsupported lowercase ignored."; };
    aa = { stem = "vga_uart_1920_1080_aa_demo"; check = "legacy-aa"; seed = 1; rfv2 = false; glyphs = "Four grayscale coverage levels (RGB444 channel values 0, 3, 12, 15) and smooth glyph edges; unsupported lowercase ignored."; };
    rfv2 = { stem = "vga_uart_1920_1080_font_v2_demo"; check = "rfv2"; seed = 1; rfv2 = true; glyphs = "Binary RFV2 glyphs; glyph coverage follows the loaded font asset; LD14 ready and LD15 clear."; };
    rfv2-packed = { stem = "vga_uart_1920_1080_font_v2_packed"; check = "rfv2-packed"; seed = 2; rfv2 = true; glyphs = "Binary packed RFV2 glyphs; glyph coverage follows the loaded font asset; LD14 ready and LD15 clear."; };
  };
  cfg = variants.${variant};
  examples = "tools/fpgatool/examples";
  entry = "${examples}/${cfg.stem}.py";
  font = "projects/font/exports/Anana-Regular-v2.bin";
  transmit = "send the checked-in UART specimen at 115200 baud, 8-N-1 on the authorized adapter; verify complete host transmission and idle receive line.";
  thirdLine = if cfg.rfv2 then
    "third line contains lowercase abc, a space, ▲▼, and a final .notdef glyph with the exact Anana-Regular-v2.bin fixture (SHA-256 5e3dc345ca95d66afc41e7dd3926359390842d6821d07fbedb11b7c09d7fd446)."
    else "third line contains a leading space followed by ▲▼ (lowercase and U+25A1 omitted).";
in {
  id = "fpgatool/uart-font-${variant}";
  kind = "board";

  board = "basys3";
  backend = "fpgatool-openxc7";
  design = {
    inherit entry;
    inputs = [ entry "${examples}/hardware" "${examples}/fpgatool_board" ];
  };
  implementation = {
    synthesis = "explicit-registers";
    bitstream = cfg.stem;
    timing_model = if cfg.rfv2 then "rfv2-corrected" else "pinned-default";
    route.seed = cfg.seed;
  };
  acceptance = {
    clocks = { pixel = 148.5; } // (if cfg.rfv2 then { jtag_drck = 12.0; jtag_update = 12.0; } else {});
  };
  qualification = {
    checks = [ "uart-font-${cfg.check}-native" ];
    fixtures = [ "tools/fpgatool/assets/uart-font-qualification.txt" ] ++ (if cfg.rfv2 then [ font ] else []);
    references = [
      (if cfg.rfv2 then "tools/fpgatool/docs/font-v2-renderer.md" else "tools/fpgatool/docs/non-aa-font-renderer.md")
      "docs/migrations/fpgatool-basys3-hardware-validation.md"
    ];
  };
  physical = {
    tests = [
      {
        id = "uart-stimulus";
        kind = "automated";
        assertion = "uart-font-stimulus";
        instructions = if cfg.rfv2 then "Verify exact indexed RFV2 font bytes under a temporary read-only flash grant, release ownership without reload, then ${transmit}" else
          "Send the checked-in UART specimen at 115200 baud, 8-N-1 on the authorized adapter; verify complete host transmission and idle receive line.";
        expected = if cfg.rfv2 then "Exact RFV2 fixture read back and READY restored; all specimen bytes transmitted; no unexpected UART response. This does not assert rendering or reception." else
          "All specimen bytes transmitted; no unexpected UART response. This does not assert rendering or reception.";
        destructive = false;
      }
      {
        id = "monitor-text";
        kind = "vga";
        instructions = "Inspect the physical 1080p monitor, seven-segment byte counter and last-byte display after the specimen. Confirm lines, edits, glyph style, stability and no underflow (decimal point off).";
        expected = "Stable 1920x1080 text. First line ANANA ABC 0123456789; second line EDIT OK; ${thirdLine} ${cfg.glyphs} Seven-segment value 2D0A; decimal point off.";
        destructive = false;
      }
    ];
  };
}
