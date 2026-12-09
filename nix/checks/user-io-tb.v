`timescale 1ns/1ps
module user_io_tb;
  reg clk=0;
  reg [15:0] sw=0;
  reg [4:0] raw=0;
  wire [15:0] led;
  wire [3:0] an;
  wire [7:0] seg;
  user_io dut(.clk(clk), .sw(sw), .led(led), .an(an), .seg(seg),
    .btn_left(raw[0]), .btn_right(raw[1]), .btn_up(raw[2]),
    .btn_down(raw[3]), .btn_center(raw[4]));
  integer f, n, vectors=0;
  integer pos, count, direction, digit, scan, mask, controls;
  integer el, ea, es, ep, ec, ed, e_digit, e_scan;
  task edge_tick;
    begin #5; clk=1; #5; clk=0; #1; end
  endtask
  initial begin
    #1;
    if (led !== 16'h0001 || an !== 4'he || seg !== 8'hff) $fatal(1,"power-up");
    f=$fopen("vectors.txt","r");
    if (!f) $fatal(1,"missing native vectors");
    while (!$feof(f)) begin
      n=$fscanf(f,"%d %d %d %d %d %d %d %d %d %d %d %d %d %d %d\n",
        pos,count,direction,digit,scan,mask,controls,el,ea,es,ep,ec,ed,e_digit,e_scan);
      if (n != 15) $fatal(1,"invalid native vector");
      dut.chaser.motion.position=pos;
      dut.chaser.motion.count=count;
      dut.chaser.direction=direction;
      dut.display.digit=digit;
      dut.display.count=scan;
      dut.left.debounce.level=controls[0];
      dut.right.debounce.level=controls[1];
      dut.up.debounce.level=controls[2];
      dut.down.debounce.level=controls[3];
      dut.center.debounce.level=controls[4];
      sw=mask;
      #1;
      if (led !== el[15:0] || an !== ea[3:0] || seg !== es[7:0])
        $fatal(1,"output mismatch vector %d",vectors);
      edge_tick;
      if (dut.chaser.motion.position !== ep[4:0] || dut.chaser.motion.count !== ec[24:0] ||
          dut.chaser.direction !== ed[0] || dut.display.digit !== e_digit[1:0] || dut.display.count !== e_scan[14:0])
        $fatal(1,"state mismatch vector %d",vectors);
      vectors=vectors+1;
    end
    $fclose(f);
    if (vectors != 1536) $fatal(1,"vector coverage %d",vectors);
    // Explicit production debounce threshold, bounce cancellation, and two-stage CDC.
    dut.left.debounce.level=0; dut.left.debounce.count=0;
    dut.left.meta=0; dut.left.sampled=0;
    raw=1; edge_tick;
    if (dut.left.sampled || dut.left.debounce.count != 0) $fatal(1,"first CDC edge");
    edge_tick;
    if (!dut.left.sampled || dut.left.debounce.count != 0) $fatal(1,"second CDC edge");
    edge_tick;
    if (dut.left.debounce.count != 1) $fatal(1,"first stable sample");
    dut.left.debounce.count=1999998; edge_tick;
    if (dut.left.level || dut.left.debounce.count != 1999999) $fatal(1,"early press");
    edge_tick;
    if (!dut.left.level || dut.left.debounce.count != 0) $fatal(1,"accepted press");
    raw=0; edge_tick; edge_tick;
    dut.left.debounce.count=1999999; edge_tick;
    if (dut.left.level) $fatal(1,"accepted release");
    $display("PASS: %0d exact reference vectors and production debounce boundaries",vectors);
    $finish;
  end
endmodule
