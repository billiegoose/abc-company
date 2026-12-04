module layer_a(input wire clk, (* DONT_TOUCH = "TRUE" *) output reg data_out = 0);
    reg [2:0] count = 0;
    always @(posedge clk) begin
        count <= count + 1'b1;
        data_out <= count[2];
    end
endmodule

module layer_b(input wire clk, input wire data_in, (* DONT_TOUCH = "TRUE" *) output reg data_out = 0);
    reg sampled = 0;
    always @(posedge clk) begin
        sampled <= data_in;
        data_out <= ~sampled;
    end
endmodule

module layer_c(input wire clk, input wire data_in, (* DONT_TOUCH = "TRUE" *) output reg data_out = 0);
    reg sampled = 0;
    always @(posedge clk) begin
        sampled <= data_in;
        data_out <= ~sampled;
    end
endmodule

module a(input wire clk, output wire a_out);
    layer_a u_a(clk, a_out);
endmodule

module ab(input wire clk, output wire a_out, output wire b_out);
    layer_a u_a(clk, a_out);
    layer_b u_b(clk, a_out, b_out);
endmodule

module abc(input wire clk, output wire a_out, output wire b_out, output wire c_out);
    layer_a u_a(clk, a_out);
    layer_b u_b(clk, a_out, b_out);
    layer_c u_c(clk, b_out, c_out);
endmodule
