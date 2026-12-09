`timescale 1ns/1ps
module mouse_test;
  reg clk=0,enable=0,ps2_clk=1,ps2_data=1;
  always #5 clk=~clk;
  reg [11:0] x=0,y=0;
  reg active=1,hs=0,vs=1;
  reg [11:0] bg=12'h345;
  wire [3:0] r,g,b;
  wire h,v,cr,dr;
  mouse_video_stream dut(clk,enable,ps2_clk,ps2_data,x,y,active,bg[11:8],bg[7:4],bg[3:0],hs,vs,r,g,b,h,v,cr,dr);
  reg inhibit_enable=0;
  wire icr,idr;
  mouse_video_inhibit inhibit(clk,inhibit_enable,1'b1,1'b1,12'd0,12'd0,1'b0,4'd0,4'd0,4'd0,1'b0,1'b0,,,,,,icr,idr);
  task ticks(input integer n); begin repeat(n) @(negedge clk); end endtask
  task send_bit(input bit value);
    begin
      ps2_clk=1; ps2_data=value; ticks(5);
      ps2_clk=0; ticks(5);
    end
  endtask
  task send_byte(input [7:0] value, input bit good_parity);
    integer i;
    begin
      send_bit(0);
      for(i=0;i<8;i=i+1) send_bit(value[i]);
      send_bit((~^value) ^ !good_parity);
      send_bit(1);
      ps2_clk=1; ps2_data=1; ticks(5);
      if({cr,dr} !== 2'b11) $fatal(1,"stream unexpectedly drove bus");
    end
  endtask
  task packet(input [7:0] status,dx,dy);
    begin send_byte(status,1); send_byte(dx,1); send_byte(dy,1); ticks(5); end
  endtask
  task probe(input [11:0] px,py, input bit a, input [11:0] expected);
    begin
      x=px; y=py; active=a; ticks(4);
      if({r,g,b,h,v} !== {expected,hs,vs}) $fatal(1,"cursor at %d,%d active=%b expected=%h actual=%h",px,py,a,{expected,hs,vs},{r,g,b,h,v});
    end
  endtask
  reg [13:0] q0,q1,q2,frozen;
  integer i;
  initial begin
    ticks(3); enable=1;
    probe(960,540,1,12'hfff);
    probe(961,541,1,12'h000);
    probe(968,540,1,12'h345);
    // Reject a malformed parity byte, then receive a valid classic packet.
    send_byte(8'h09,0);
    probe(960,540,1,12'hfff);
    packet(8'h09,8'd23,8'd19);
    probe(960,540,1,12'h345); probe(983,521,1,12'hf00);
    packet(8'h0c,0,0); probe(983,521,1,12'h0f0);
    packet(8'h0a,0,0); probe(983,521,1,12'h00f);
    packet(8'h0f,0,0); probe(983,521,1,12'hfff);
    packet(8'h38,8'hf4,8'hf7); // dx=-12, dy=-9 => (971,530)
    probe(983,521,1,12'h345); probe(971,530,1,12'hfff);
    probe(977,530,1,12'hfff); probe(978,530,1,12'h000);
    probe(979,530,1,12'h345); probe(971,530,0,12'h345);
    // Establish a known pipeline, then vary *every* RGB/sync bit across a
    // disable/resume with pending samples. Queue advances only on enabled edges.
    x=0; y=0; active=0; bg=12'h345; hs=0; vs=1; ticks(4);
    q0={bg,hs,vs}; q1=q0; q2=q0;
    for(i=0;i<18;i=i+1) begin
      bg=12'h123 ^ (i*12'h137); hs=i[0]; vs=i[1];
      enable=!(i>=4 && i<=9);
      frozen={r,g,b,h,v}; ticks(1);
      if(enable) begin
        if({r,g,b,h,v} !== q1) $fatal(1,"resume pipeline alignment i=%d expected=%h actual=%h",i,q1,{r,g,b,h,v});
        q2=q1; q1=q0; q0={bg,hs,vs};
      end else if({r,g,b,h,v} !== frozen) $fatal(1,"disabled pixel bundle changed");
      if({cr,dr} !== 2'b11) $fatal(1,"disabled stream did not release bus");
    end
    // A real mapped/coarse inhibit state actively drives clock low, releases it
    // while disabled, then resumes the same state when enabled again.
    inhibit_enable=1; #1;
    if({icr,idr} !== 2'b01) $fatal(1,"inhibit drive");
    ticks(2); inhibit_enable=0; #1;
    if({icr,idr} !== 2'b11) $fatal(1,"disabled inhibit release");
    ticks(4); inhibit_enable=1; #1;
    if({icr,idr} !== 2'b01) $fatal(1,"inhibit resume");
    $display("PS/2 pin packets, parity, signed movement, button colors, cursor geometry, pipeline retention and resume PASS"); $finish;
  end
  initial begin #1000000; $fatal(1,"mouse fixture timeout"); end
endmodule
