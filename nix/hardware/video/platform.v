// Basys 3 platform-owned clock chain and physical open-drain/VGA interface.
// Same integer MMCM ratios and cascading lock behavior as xilinx7_clock.py.
module video_platform(input clk, inout PS2Clk, inout PS2Data,
    output [3:0] VGA_R, VGA_G, VGA_B, output VGA_HS, VGA_VS);
    wire clk135, raw135, fb0, feedback0, lock0;
    wire pixel, raw_pixel, fb1, feedback1, locked;
    MMCME2_ADV #(.CLKIN1_PERIOD("10.0"), .CLKFBOUT_MULT_F("27.0"),
        .DIVCLK_DIVIDE(4), .CLKOUT0_DIVIDE_F("5.0"), .COMPENSATION("ZHOLD")) mmcm0 (
        .CLKIN1(clk), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(feedback0),
        .CLKFBOUT(fb0), .CLKOUT0(raw135), .LOCKED(lock0), .RST(1'b0),
        .PWRDWN(1'b0), .DADDR(7'b0), .DI(16'b0), .DCLK(1'b0), .DEN(1'b0),
        .DWE(1'b0), .PSCLK(1'b0), .PSEN(1'b0), .PSINCDEC(1'b0));
    BUFG feedback_buffer0(.I(fb0), .O(feedback0));
    BUFG clock_buffer0(.I(raw135), .O(clk135));
    MMCME2_ADV #(.CLKIN1_PERIOD("7.407407407407"), .CLKFBOUT_MULT_F("11.0"),
        .DIVCLK_DIVIDE(2), .CLKOUT0_DIVIDE_F("5.0"), .COMPENSATION("ZHOLD")) mmcm1 (
        .CLKIN1(clk135), .CLKIN2(1'b0), .CLKINSEL(1'b1), .CLKFBIN(feedback1),
        .CLKFBOUT(fb1), .CLKOUT0(raw_pixel), .LOCKED(locked), .RST(!lock0),
        .PWRDWN(1'b0), .DADDR(7'b0), .DI(16'b0), .DCLK(1'b0), .DEN(1'b0),
        .DWE(1'b0), .PSCLK(1'b0), .PSEN(1'b0), .PSINCDEC(1'b0));
    BUFG feedback_buffer1(.I(fb1), .O(feedback1));
    BUFG pixel_buffer(.I(raw_pixel), .O(pixel));
    (* ASYNC_REG = "TRUE" *) reg ready_meta = 0, ready = 0;
    always @(posedge pixel or negedge locked) begin
        if (!locked) begin ready_meta <= 0; ready <= 0; end
        else begin ready_meta <= 1; ready <= ready_meta; end
    end
    wire ps2_clk, ps2_data, clk_release, data_release;
    IOBUF mouse_clock(.I(1'b0), .T(clk_release | !ready), .O(ps2_clk), .IO(PS2Clk));
    IOBUF mouse_data(.I(1'b0), .T(data_release | !ready), .O(ps2_data), .IO(PS2Data));
    wire [11:0] x,y;
    wire active,hs,vs;
    wire [3:0] r,g,b;
    wire [3:0] out_r,out_g,out_b;
    wire out_hs,out_vs;
    `VIDEO_GENERATOR generator(.clk(pixel), .enable(ready), .x(x), .y(y), .active(active),
        .r(r), .g(g), .b(b), .hs(hs), .vs(vs));
    mouse_video mouse(.clk(pixel), .enable(ready), .ps2_clk(ps2_clk), .ps2_data(ps2_data),
        .x(x), .y(y), .active(active), .r(r), .g(g), .b(b), .hs(hs), .vs(vs),
        .out_r(out_r), .out_g(out_g), .out_b(out_b), .out_hs(out_hs), .out_vs(out_vs),
        .clk_release(clk_release), .data_release(data_release));
    assign VGA_R = out_r;
    assign VGA_G = out_g;
    assign VGA_B = out_b;
    assign VGA_HS = out_hs;
    assign VGA_VS = out_vs;
endmodule
