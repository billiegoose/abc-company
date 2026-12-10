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
    if (led !== 16'h0001 || an !== 4'he || seg !== 8'hff) $fatal(1,"power-up: led=%h an=%h seg=%h levels=%b%b%b%b%b meta=%b sampled=%b",led,an,seg,dut.left.level,dut.right.level,dut.up.level,dut.down.level,dut.center.level,dut.left.meta,dut.left.sampled);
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
      force dut.chaser.left=controls[0];
      force dut.chaser.right=controls[1];
      force dut.chaser.up=controls[2];
      force dut.chaser.down=controls[3];
      force dut.chaser.center=controls[4];
      sw=mask;
      #1;
      if (led !== el[15:0] || an !== ea[3:0] || seg !== es[7:0])
        $fatal(1,"output mismatch vector %d",vectors);
      edge_tick;
      if (dut.chaser.motion.position !== ep[4:0] || dut.chaser.motion.count !== ec[24:0] ||
          dut.chaser.direction !== ed[0] || dut.display.digit !== e_digit[1:0] || dut.display.count !== e_scan[14:0])
        $fatal(1,"state mismatch vector %d",vectors);
      release dut.chaser.left;
      release dut.chaser.right;
      release dut.chaser.up;
      release dut.chaser.down;
      release dut.chaser.center;
      vectors=vectors+1;
    end
    $fclose(f);
    if (vectors != 1536) $fatal(1,"vector coverage %d",vectors);
    $display("PASS: %0d exact reference vectors and four-state power-up",vectors);
    $finish;
  end
endmodule
