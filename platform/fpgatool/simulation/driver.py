"""Generate the native HDL simulation driver from the elaborated RTL."""
import re

def driver_source(verilog):
    ports = re.search(r'module top\((.*?)\);', verilog, re.S)
    if not ports:
        raise ValueError('generated HDL has no top module')
    clocks = re.findall(r'\binput (clk_\d+p\d+)\s*;', verilog)
    if len(clocks) != 1:
        raise ValueError('compiled VGA simulation currently requires one input clock; use --sim-backend python for multiple clock domains')
    clock = clocks[0]
    mhz = float(clock.removeprefix('clk_').replace('p', '.'))
    if mhz <= 0:
        raise ValueError('simulation clock frequency must be positive')
    pins = ['VGA_' + c + str(b) for c in 'RGB' for b in range(4)] + ['VGA_HS', 'VGA_VS']
    for pin in pins:
        if not re.search(r'\boutput ' + pin + r'\s*;', verilog):
            raise ValueError(f'design must expose the Basys 3 {pin} output')
    has_uart = bool(re.search(r'\binput RsRx\s*;', verilog))
    uart_setup = r'''const char* uart_path = std::getenv("FPGATOOL_SIM_UART_FILE");
 std::vector<unsigned char> uart_bytes;
 if(uart_path) {
  std::ifstream input(uart_path, std::ios::binary);
  if(!input) { std::fprintf(stderr,"Cannot open UART input file\n"); return 1; }
  uart_bytes.assign(std::istreambuf_iterator<char>(input),std::istreambuf_iterator<char>());
 }
 const char* baud_env = std::getenv("FPGATOOL_SIM_UART_BAUD");
 double baud = baud_env ? std::strtod(baud_env,nullptr) : 115200;
 if(!(baud > 0)) { std::fprintf(stderr,"Invalid UART baud\n"); return 1; }
''' if has_uart else r'''if(std::getenv("FPGATOOL_SIM_UART_FILE")) {
  std::fprintf(stderr,"UART stimulus requires a top-level RsRx input\n"); return 1;
 }
'''
    if has_uart:
        uart_setup += f' const uint64_t uart_div = std::llround({mhz * 1_000_000:.17g}/baud);\n'
        uart_setup += ' if(uart_div < 4) { std::fprintf(stderr,"UART bit period is too short\\n"); return 1; }\n'
    uart_tick = r'''dut.RsRx=1;
  if(cycle >= 16*uart_div) {
   uint64_t symbol=(cycle-16*uart_div)/uart_div;
   uint64_t index=symbol/11;
   unsigned bit=symbol%11;
   if(index<uart_bytes.size()) {
    if(bit==0) dut.RsRx=0;
    else if(bit<=8) dut.RsRx=(uart_bytes[index]>>(bit-1))&1;
   }
  }
''' if has_uart else ''
    packed = ' | '.join(f'(unsigned(dut.{pin}) << {bit})' for bit, pin in enumerate(pins))
    return f'''#include "Vtop.h"
#include "verilated.h"
#include <cstdint>
#include <cstdlib>
#include <cmath>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <vector>
extern "C" void* vga_monitor_open(const char*);
extern "C" void vga_monitor_event(void*,double,uint8_t,uint8_t,uint8_t,int,int);
extern "C" void vga_monitor_close(void*);
int main(int argc,char** argv) {{
 Verilated::commandArgs(argc,argv);
 Vtop dut;
 {uart_setup}
 void* monitor=vga_monitor_open("fpgatool VGA");
 const char* cap=std::getenv("FPGATOOL_SIM_CYCLES");
 uint64_t limit=cap ? std::strtoull(cap,nullptr,10) : UINT64_MAX;
 unsigned previous=~0u;
 for(uint64_t cycle=0;cycle<limit && !Verilated::gotFinish();++cycle) {{
  {uart_tick}
  dut.{clock}=0; dut.eval();
  dut.{clock}=1; dut.eval();
  unsigned value={packed};
  if(value!=previous) {{
   vga_monitor_event(monitor,(cycle+0.5)*{1000 / mhz:.17g},
    (value&15)*17,((value>>4)&15)*17,((value>>8)&15)*17,
    (value>>12)&1,(value>>13)&1);
   previous=value;
  }}
 }}
 vga_monitor_close(monitor); dut.final();
}}
'''
