`timescale 1ns/1ps
module test;
  reg clk=0, enable=0;
  always #5 clk=~clk;
  wire [11:0] x,y,bx,by;
  wire active,hs,vs,ba,bh,bv;
  wire [3:0] r,g,b,br,bg,bb;
  video_bars bars(clk,enable,x,y,active,r,g,b,hs,vs);
  video_black black(clk,enable,bx,by,ba,br,bg,bb,bh,bv);
  wire [3:0] rr,gg,bl;
  wire hh,vv,cr,dr;
  mouse_video mouse(clk,enable,1'b1,1'b1,x,y,active,r,g,b,hs,vs,rr,gg,bl,hh,vv,cr,dr);
  integer i, px,py, dx,dy,k;
  reg a,h,v,prev_h,prev_v;
  reg [11:0] color;
  reg [13:0] expected[0:2];
  function [11:0] bars_color(input integer xx,yy);
    integer n;
    begin
      bars_color=0;
      if(xx<1920 && yy<1080) begin
        n=0;
        while(n<6 && xx >= (1920*(n+1)+3)/7) n=n+1;
        case(n)
          0:bars_color=12'hfff; 1:bars_color=12'hff0; 2:bars_color=12'h0ff;
          3:bars_color=12'h0f0; 4:bars_color=12'hf0f; 5:bars_color=12'hf00;
          6:bars_color=12'h00f;
        endcase
        if (((yy<5 || yy>=1075)&&(xx<30||xx>=1890)) ||
            ((xx<5 || xx>=1915)&&(yy<30||yy>=1050)) ||
            ((xx>=958&&xx<962)&&(yy<20||yy>=1060)) ||
            ((yy>=538&&yy<542)&&(xx<20||xx>=1900)) ||
            ((xx>=950&&xx<=970)&&(xx+540==yy+960||xx+yy==1500))) bars_color=0;
      end
    end
  endfunction
  initial begin
    expected[0]=0; expected[1]=0; expected[2]=0;
    repeat(3) @(negedge clk);
    enable=1;
    for(i=0;i<(`ifdef FULL_FRAME 2475001 `else 4401 `endif);i=i+1) begin
      // Capture the exact sample consumed on the next rising edge.
      prev_h=hs; prev_v=vs; color={r,g,b}; dx=x>960?x-960:960-x; dy=y>540?y-540:540-y;
      if(active && ((dx<=1&&dy<=7)||(dy<=1&&dx<=7))) color=0;
      if(active && ((dx==0&&dy<=6)||(dy==0&&dx<=6))) color=12'hfff;
      @(negedge clk);
      px=(i%2475000)%2200; py=(i%2475000)/2200;
      a=px<1920&&py<1080; h=!(px>=2008&&px<2052); v=!(py>=1084&&py<1089);
      if({x,y,active,hs,vs} !== {px[11:0],py[11:0],a,h,v}) $fatal(1,"timing at %d: %d,%d",i,x,y);
      if({bx,by,ba,bh,bv} !== {x,y,active,hs,vs} || {br,bg,bb} !== 12'b0) $fatal(1,"replacement generator at %d",i);
      if({r,g,b} !== bars_color(px,py)) $fatal(1,"geometry at %d,%d",px,py);
      // Compare complete RGB/sync bundles, including blanking and both sync pulses.
      if({rr,gg,bl,hh,vv} !== expected[1]) $fatal(1,"overlay alignment at %d expected %h actual %h",i,expected[1],{rr,gg,bl,hh,vv});
      expected[2]=expected[1]; expected[1]=expected[0];
      expected[0]={color,prev_h,prev_v};
      if(!cr||!dr) $fatal(1,"unexpected PS/2 host drive before power delay");
    end
    enable=0;
    repeat(5) begin @(negedge clk); if(x!==0||y!==(`ifdef FULL_FRAME 0 `else 2 `endif)||!cr||!dr) $fatal(1,"lock-loss hold/release"); end
    $display("timing, geometry, replacement and RGB/sync alignment PASS"); $finish;
  end
endmodule
