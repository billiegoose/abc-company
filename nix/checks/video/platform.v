`timescale 1ns/1ps
// Digital MMCM model: intentionally no analog frequency, jitter or acquisition
// model. The test controls each LOCKED independently and observes reset wiring.
module MMCME2_ADV #(
  parameter CLKIN1_PERIOD="", CLKFBOUT_MULT_F="", DIVCLK_DIVIDE=1,
  CLKOUT0_DIVIDE_F="", COMPENSATION=""
)(input CLKIN1,CLKIN2,CLKINSEL,CLKFBIN,RST,PWRDWN,
  input [6:0] DADDR,input [15:0] DI,
  input DCLK,DEN,DWE,PSCLK,PSEN,PSINCDEC,
  output CLKFBOUT,CLKOUT0,LOCKED);
  reg acquired=0;
  assign LOCKED=acquired&&!RST&&!PWRDWN;
  assign CLKOUT0=CLKIN1;
  assign CLKFBOUT=CLKIN1;
endmodule
// Controlled logic-boundary doubles isolate the actual physical adapter.
// Component functionality is checked independently on the synthesized HDL.
module video_bars(input clk,enable, output [11:0] x,y, output active,
                  output [3:0] r,g,b, output hs,vs);
  reg [11:0] count=0;
  always @(posedge clk) if(enable) count<=count+1;
  assign x=count; assign y=12'd123; assign active=1;
  assign {r,g,b}=count; assign hs=count[0]; assign vs=count[1];
endmodule
module mouse_video(input clk,enable,ps2_clk,ps2_data,
                   input [11:0] x,y,input active,input [3:0] r,g,b,input hs,vs,
                   output [3:0] out_r,out_g,out_b,output out_hs,out_vs,
                   output clk_release,data_release);
  reg drive_clock=1,drive_data=1;
  // Deliberately keep drive intents asserted even during disable. The adapter
  // must independently gate them on lock loss, without relying on the core.
  assign clk_release=!drive_clock; assign data_release=!drive_data;
  assign {out_r,out_g,out_b,out_hs,out_vs}={r,g,b,hs,vs};
endmodule
module platform_test;
  reg clk=0; always #5 clk=~clk;
  tri1 ps2_clk,ps2_data;
  reg device_clock=0,device_data=0;
  assign ps2_clk=device_clock?1'b0:1'bz;
  assign ps2_data=device_data?1'b0:1'bz;
  wire [3:0] r,g,b; wire hs,vs;
  video_platform dut(clk,ps2_clk,ps2_data,r,g,b,hs,vs);
  task check_bus(input bit c,d);
    begin #1;
      if({ps2_clk,ps2_data} !== {c,d} || {dut.ps2_clk,dut.ps2_data} !== {c,d})
        $fatal(1,"pad/sense expected %b%b got %b%b",c,d,ps2_clk,ps2_data);
    end
  endtask
  task check_ready(input bit expected);
    begin #1; if(dut.ready !== expected || dut.generator.enable !== expected || dut.mouse.enable !== expected) $fatal(1,"ready expected %b got %b",expected,dut.ready); end
  endtask
  reg [13:0] frozen;
  initial begin
    #1; check_ready(0); check_bus(1,1);
    if(dut.mmcm1.RST !== 1'b1) $fatal(1,"downstream reset not asserted");
    dut.mmcm1.acquired=1; check_ready(0); // upstream is still unlocked
    if(dut.locked !== 1'b0) $fatal(1,"cascaded lock not gated");
    @(negedge clk); dut.mmcm0.acquired=1;
    check_ready(0); check_bus(1,1);
    if(dut.mmcm1.RST !== 1'b0) $fatal(1,"downstream reset not released");
    @(posedge clk); check_ready(0); check_bus(1,1);
    @(posedge clk); check_ready(1); check_bus(0,0);
    @(negedge clk); dut.mouse.drive_clock=0; dut.mouse.drive_data=0;
    check_bus(1,1);
    device_clock=1; check_bus(0,1); device_data=1; check_bus(0,0);
    device_clock=0; check_bus(1,0); device_data=0; check_bus(1,1);
    dut.mouse.drive_clock=1; check_bus(0,1);
    dut.mouse.drive_clock=0; dut.mouse.drive_data=1; check_bus(1,0);
    dut.mouse.drive_clock=1; check_bus(0,0);
    @(negedge clk); #1; frozen={r,g,b,hs,vs}; dut.mmcm1.acquired=0;
    check_ready(0); check_bus(1,1); // async, before the next pixel edge
    repeat(3) begin @(negedge clk); if({r,g,b,hs,vs} !== frozen) $fatal(1,"adapter failed to disable cores"); end
    dut.mmcm1.acquired=1;
    @(posedge clk); check_ready(0); check_bus(1,1);
    @(posedge clk); check_ready(1); check_bus(0,0);
    @(negedge clk); #1; dut.mmcm0.acquired=0;
    check_ready(0); check_bus(1,1);
    if(dut.mmcm1.RST !== 1'b1) $fatal(1,"upstream loss failed to reset downstream");
    $display("platform cascaded lock, asynchronous release, two-edge recovery, open-drain and pad sensing PASS"); $finish;
  end
  initial begin #10000; $fatal(1,"platform timeout"); end
endmodule
