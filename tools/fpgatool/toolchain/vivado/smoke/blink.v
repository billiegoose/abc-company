`timescale 1ns/1ps
// Basys 3 clock-to-register-to-LED implementation smoke fixture.
module blink #(parameter WIDTH = 24) (
    input wire clk,
    output wire led
);
    reg [WIDTH-1:0] count = 0;
    always @(posedge clk)
        count <= count + 1'b1;
    assign led = count[WIDTH-1];
endmodule
