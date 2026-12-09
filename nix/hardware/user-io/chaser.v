// Board-independent motion mechanism. Position is modulo 32; its low four
// bits track the modulo-16 LED position by construction.
module chaser_motion(input wire clk, forward, pause,
  input wire [24:0] period, output wire [4:0] visible_position);
  reg [4:0] position = 0;
  reg [24:0] count = 0;
  wire step = !pause && count >= period-1;
  assign visible_position = step ? (forward ? position+5'd1 : position-5'd1) : position;
  always @(posedge clk) begin
    position <= visible_position;
    if (pause || step) count <= 0;
    else count <= count + 1'b1;
  end
endmodule

// Demo policy: right/down win simultaneous commands; center clears elapsed
// time without changing position. Each switch inverts one LED and two segments.
module demo_chaser(input wire clk, input wire [15:0] mask,
  input wire left, right, up, down, center, output wire [15:0] leds,
  output wire [31:0] pattern);
  reg direction = 1;
  wire forward = right ? 1'b0 : left ? 1'b1 : direction;
  wire [24:0] period = down ? 25'd20000000 : up ? 25'd5000000 : 25'd10000000;
  wire [4:0] visible_position;
  always @(posedge clk) direction <= forward;
  chaser_motion motion(clk, forward, center, period, visible_position);
  assign leds = (16'b1 << visible_position[3:0]) ^ mask;
  wire [31:0] q;
  genvar i;
  generate for(i=0;i<32;i=i+1) begin : segments
    assign q[i] = (visible_position == i) ^ mask[i/2];
  end endgenerate
  // Physical digit order, each byte is {DP,G,F,E,D,C,B,A} active high.
  assign pattern = {q[31],q[7],q[20],q[19],q[8],q[18],q[21],q[0],
                    q[30],q[6],q[22],q[17],q[9],q[16],q[23],q[1],
                    q[29],q[5],q[24],q[15],q[10],q[14],q[25],q[2],
                    q[28],q[4],q[26],q[13],q[11],q[12],q[27],q[3]};
endmodule
