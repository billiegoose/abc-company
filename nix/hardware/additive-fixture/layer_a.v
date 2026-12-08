module layer_a(input wire clk, (* DONT_TOUCH = "TRUE" *) output reg data_out = 0);
    reg [2:0] count = 0;
    always @(posedge clk) begin
        count <= count + 1'b1;
        data_out <= count[2];
    end
endmodule
