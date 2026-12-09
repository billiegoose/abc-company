// Reusable debounce of an already synchronized level. Registered handoff.
module button_debounce #(parameter CYCLES = 2000000)(
  input wire clk, sample, output reg level = 0
);
  reg [((CYCLES > 1) ? $clog2(CYCLES) : 1)-1:0] count = 0;
  always @(posedge clk) begin
    if (sample == level) count <= 0;
    else if (count >= CYCLES-1) begin
      count <= 0;
      level <= sample;
    end else count <= count + 1'b1;
  end
endmodule

// Board input wrapper. The synchronization registers cannot be bypassed.
module button_input(input wire clk, raw, output wire level);
  (* ASYNC_REG = "TRUE" *) reg meta = 0, sampled = 0;
  always @(posedge clk) begin
    meta <= raw;
    sampled <= meta;
  end
  button_debounce debounce(clk, sampled, level);
endmodule
