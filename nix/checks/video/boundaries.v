`timescale 1ns/1ps
// The fixture generators start at chosen *register* states and run their own
// counter logic. No output or internal signal is forced by this testbench.
module video_case(input clk, input enable, input [11:0] x,y,bx,by,
    input active,hs,vs,ba,bh,bv, input [3:0] r,g,b,br,bg,bb,
    output reg done=0);
  parameter X=0, Y=0, COUNT=1;
  wire [3:0] rr,gg,bl;
  wire hh,vv,cr,dr;
  mouse_video mouse(clk,enable&&!done,1'b1,1'b1,x,y,active,r,g,b,hs,vs,rr,gg,bl,hh,vv,cr,dr);
  integer i, px, py, dx, dy;
  reg a,h,v;
  reg prev_h=0,prev_v=0;
  reg [11:0] color;
  reg [13:0] queue0=0,queue1=0;
  `include "geometry.vh"
  initial begin
    wait(enable===1'b1);
    for(i=0;i<COUNT;i=i+1) begin
      color={r,g,b}; dx=x>960?x-960:960-x; dy=y>540?y-540:540-y;
      if(active && ((dx<=1&&dy<=7)||(dy<=1&&dx<=7))) color=0;
      if(active && ((dx==0&&dy<=6)||(dy==0&&dx<=6))) color=12'hfff;
      @(negedge clk);
      px=((X+2200*Y+i)%2475000)%2200;
      py=((X+2200*Y+i)%2475000)/2200;
      a=px<1920&&py<1080; h=!(px>=2008&&px<2052); v=!(py>=1084&&py<1089);
      if({x,y,active,hs,vs} !== {px[11:0],py[11:0],a,h,v}) $fatal(1,"%m timing expected %d,%d got %d,%d",px,py,x,y);
      if({bx,by,ba,bh,bv} !== {x,y,active,hs,vs} || {br,bg,bb} !== 12'b0) $fatal(1,"%m replacement at %d,%d",px,py);
      if({r,g,b} !== bars_color(px,py)) $fatal(1,"%m geometry at %d,%d expected %h got %h",px,py,bars_color(px,py),{r,g,b});
      if({rr,gg,bl,hh,vv} !== queue1) $fatal(1,"%m RGB/sync alignment at %d,%d expected %h got %h",px,py,queue1,{rr,gg,bl,hh,vv});
      // Previous input sample is needed, not the post-edge sync value.
      queue1=queue0; queue0={color,prev_h,prev_v};
      if({cr,dr} !== 2'b11) $fatal(1,"%m unexpected PS/2 drive");
      prev_h=hs; prev_v=vs;
    end
    done=1;
  end
endmodule

module boundaries;
  reg clk=0,enable=0;
  always #5 clk=~clk;
  `define VIDEO_CASE(name,SX,SY,N,IDX) \
    wire [11:0] x_``name,y_``name,bx_``name,by_``name; \
    wire a_``name,h_``name,v_``name,ba_``name,bh_``name,bv_``name; \
    wire [3:0] r_``name,g_``name,b_``name,br_``name,bg_``name,bb_``name; \
    video_bars_``name bars_``name(clk,enable&&!case_done[IDX],x_``name,y_``name,a_``name,r_``name,g_``name,b_``name,h_``name,v_``name); \
    video_black_``name black_``name(clk,enable&&!case_done[IDX],bx_``name,by_``name,ba_``name,br_``name,bg_``name,bb_``name,bh_``name,bv_``name); \
    video_case #(.X(SX),.Y(SY),.COUNT(N)) check_``name(clk,enable,x_``name,y_``name,bx_``name,by_``name,a_``name,h_``name,v_``name,ba_``name,bh_``name,bv_``name,r_``name,g_``name,b_``name,br_``name,bg_``name,bb_``name,case_done[IDX]);
  `include "cases.vh"
  `undef VIDEO_CASE
  initial begin
    repeat(3) @(negedge clk);
    enable=1;
    wait(&case_done);
    $display("%d accelerated geometry/timing cases PASS (including frame wrap and cursor/sync)", CASE_COUNT);
    $finish;
  end
  initial begin #10000; $fatal(1,"boundary fixture timeout"); end
endmodule
