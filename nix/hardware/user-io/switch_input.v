// The original demo displays switch changes directly (no sampled latency).
module switch_input(input wire [15:0] raw, output wire [15:0] mask);
  assign mask = raw;
endmodule
