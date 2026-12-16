module layer_b(input wire clk, input wire data_in, (* DONT_TOUCH = "TRUE" *) output reg data_out = 0);
    reg sampled = 0;
    always @(posedge clk) begin
        sampled <= data_in;
        data_out <= ~sampled;
    end
endmodule
