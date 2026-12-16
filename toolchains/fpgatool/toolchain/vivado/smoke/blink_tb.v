`timescale 1ns/1ps
module blink_tb;
    reg clk = 0;
    wire led;
    blink #(.WIDTH(4)) dut (.clk(clk), .led(led));
    always #5 clk = ~clk;
    integer i;
    initial begin
        #1;
        if (led !== 1'b0) $fatal(1, "incorrect initial LED");
        for (i = 1; i <= 32; i = i + 1) begin
            @(posedge clk);
            #1;
            if (led !== ((i >> 3) & 1))
                $fatal(1, "incorrect LED at cycle %0d", i);
        end
        $display("PASS: two complete counter periods");
        $finish;
    end
endmodule
