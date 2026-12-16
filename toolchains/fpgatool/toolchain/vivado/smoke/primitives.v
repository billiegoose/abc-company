`timescale 1ns/1ps
// Software-only Artix-7 implementation qualification: MMCM, BRAM, DSP.
module primitives(input wire clk, output wire led);
    wire feedback, feedback_buf, generated, gclk, locked;
    MMCME2_BASE #(
        .CLKIN1_PERIOD(10.0), .CLKFBOUT_MULT_F(10.0),
        .DIVCLK_DIVIDE(1), .CLKOUT0_DIVIDE_F(10.0)
    ) mmcm (
        .CLKIN1(clk), .CLKFBIN(feedback_buf), .CLKFBOUT(feedback),
        .CLKOUT0(generated), .LOCKED(locked), .PWRDWN(1'b0), .RST(1'b0),
        .CLKFBOUTB(), .CLKOUT0B(), .CLKOUT1(), .CLKOUT1B(),
        .CLKOUT2(), .CLKOUT2B(), .CLKOUT3(), .CLKOUT3B(),
        .CLKOUT4(), .CLKOUT5(), .CLKOUT6()
    );
    BUFG fb_buf(.I(feedback), .O(feedback_buf));
    BUFG clk_buf(.I(generated), .O(gclk));
    reg [9:0] addr = 0;
    reg signed [17:0] a = 0, b = 0;
    (* use_dsp = "yes" *) reg signed [35:0] product = 0;
    (* ram_style = "block" *) reg [17:0] memory [0:1023];
    reg [17:0] q;
    always @(posedge gclk) begin
        if (locked) begin
            addr <= addr + 1'b1;
            a <= {addr, q[7:0]};
            b <= {q[7:0], addr};
            product <= a * b;
        end
    end
    // Independent synchronous write and registered read ports. Distinct
    // addresses avoid relying on same-address read-during-write behavior.
    always @(posedge gclk) begin
        memory[addr] <= product[17:0];
    end
    always @(posedge gclk) begin
        q <= memory[addr ^ 10'h100];
    end
    assign led = ^q ^ ^product;
endmodule
