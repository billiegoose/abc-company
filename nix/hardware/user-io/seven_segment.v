// Reusable four-digit active-low display scanner. No demo-specific mapping.
module seven_segment(input wire clk, input wire [31:0] pattern,
  output wire [3:0] anodes, output reg [7:0] segments);
  reg [14:0] count = 0;
  reg [1:0] digit = 0;
  wire advance = count >= 24999;
  wire [1:0] visible_digit = advance ? digit + 2'd1 : digit;
  always @(posedge clk) begin
    if (advance) begin count <= 0; digit <= visible_digit; end
    else count <= count + 1'b1;
  end
  assign anodes = ~(4'b1 << visible_digit);
  always @* begin
    case (visible_digit)
      0: segments = ~pattern[7:0];
      1: segments = ~pattern[15:8];
      2: segments = ~pattern[23:16];
      3: segments = ~pattern[31:24];
    endcase
  end
endmodule
