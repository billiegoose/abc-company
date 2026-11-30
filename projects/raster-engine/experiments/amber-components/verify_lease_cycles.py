"""Verify every active VGA pixel during repeated real production lease cycles.

The driver supplies only the clock edges and a want bit. It checks physical
VGA pin values, observes the lease and loader, and never resets the DUT.
The 1080p60 raster is indexed from the falling (active-low) VSYNC edge rather
than depending on internal coordinate or video pipeline latency.
"""
from pathlib import Path
import re
import subprocess
import sys

build = Path(__file__).resolve().parent
tool = build.parents[2]
sys.path.insert(0, str(tool))
from simulation import compiled

DRIVER = r'''
#include "Vtop.h"
#include "verilated.h"
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <vector>

static constexpr unsigned W=1920, H=1080, HT=2200, VT=1125;
static constexpr unsigned PERIOD=HT*VT;
struct Phase { unsigned x,y; };
static constexpr Phase phases[]={{32,0},{1000,341},{1000,682},{1919,1079}};
static constexpr unsigned N=sizeof(phases)/sizeof(phases[0]);

int main(int argc,char** argv) {
 Verilated::commandArgs(argc,argv);
 if(argc!=2) return 2;
 std::ifstream file(argv[1],std::ios::binary);
 std::vector<unsigned> reference(W*H);
 for(auto &v:reference) {
  int lo=file.get(),hi=file.get();
  if(lo<0 || hi<0) return 2;
  v=unsigned(lo)|(unsigned(hi)<<8);
  if(v>4095) return 2;
 }
 if(file.get()!=EOF) return 2;
 Vtop dut;
 bool want=true, locked=false, previous_vs=false, boot_seen=false;
 bool previous_held=false, admitted=false, frame_open=false;
 unsigned writes_seen=0, releases=0, grants=0, exact=0, blank=0;
 unsigned phase=0, frame=0, trial=0, trial_frame=3, last_exact=0;
 unsigned blank_before=0;
 bool withdrawing=false;
 uint64_t checked_pixels=0;
 for(uint64_t cycle=0;cycle<uint64_t(PERIOD)*(4*N+12);++cycle) {
  dut.TEST_WANT=want;
  dut.clk_148p5=0; dut.TEST_PIXEL_CLOCK=0; dut.eval();
  dut.clk_74p25=(cycle&1)==0; dut.eval();
  dut.clk_148p5=1; dut.TEST_PIXEL_CLOCK=1; dut.eval();
  unsigned cpu=CPU_STATUS, pixel=PIXEL_STATUS;
  bool ready=cpu&1, held=cpu&2, permit=cpu&4;
  bool live=pixel&1, ack=pixel&2;
  unsigned writes=(cpu>>3)&31;
  auto fail=[&](const char* msg) {
   std::fprintf(stderr,"FAIL: %s at clock %llu frame %u raster %u,%u cpu=%03x pixel=%x trial=%u want=%d\n",msg,(unsigned long long)cycle,frame,phase%HT,(1084+phase/HT)%VT,cpu,pixel,trial,want);
   return 1;
  };
  if((cpu&0x300)||(pixel&12)) return fail("production fault");
  if(boot_seen && (!ready || writes)) return fail("asset mutation or loss of readiness after boot");
  writes_seen |= writes;
  if(ready && permit) {
   if(writes_seen!=31) return fail("boot did not exercise all five asset write strobes");
   boot_seen=true;
  }
  if(previous_held && !held) {
   if(live || ack || permit) return fail("lease released before pixel drain");
   if(boot_seen) ++releases;
  }
  if(!previous_held && held && boot_seen) ++grants;
  previous_held=held;
  if(live && !held) return fail("admitted frame without asset ownership");
  bool vs=dut.VGA_VS, hs=dut.VGA_HS;
  if(!locked && !vs && previous_vs && cycle>HT) {
   locked=true; phase=0;
  }
  previous_vs=vs;
  if(!locked) continue;
  unsigned x=phase%HT, y=(1084+phase/HT)%VT;
  if(hs!=!(x>=2008 && x<2052) || vs!=!(y>=1084 && y<1089)) return fail("unexpected VGA timing or sync alignment");
  if(x==0 && y==0) {
   ++frame; admitted=live; frame_open=true;
   if(admitted && !boot_seen) return fail("admitted frame before boot");
  }
  if(frame_open && x<W && y<H) {
   if(live!=admitted) return fail("frame admission changed during active raster");
   unsigned rgb=RGB_EXPRESSION;
   unsigned expected=admitted?reference[y*W+x]:0;
   if(rgb!=expected) {
    std::fprintf(stderr,"pixel %u,%u actual=%03x expected=%03x admitted=%d\n",x,y,rgb,expected,admitted);
    return fail("VGA pixel mismatch");
   }
   ++checked_pixels;
   if(x==W-1 && y==H-1) {
    if(admitted) { ++exact; last_exact=frame; } else ++blank;
    std::printf("Frame %u: %s; releases=%u grants=%u\n",frame,admitted?"all 2073600 pixels exact":"all pixels black (unadmitted)",releases,grants);
    std::fflush(stdout); frame_open=false;
   }
  }
  if(trial<N && frame==trial_frame && x==phases[trial].x && y==phases[trial].y) {
   if(!boot_seen || !live || !held || !permit || !ack || !want || withdrawing || last_exact+1<frame) return fail("withdrawal did not start in a healthy admitted frame");
   blank_before=blank;
   want=false; withdrawing=true;
   std::printf("Trial %u: withdraw at (%u,%u)\n",trial+1,x,y);
  }
  if(trial<N && withdrawing && frame==trial_frame+2 && x==phases[trial].x && y==phases[trial].y) {
   if(held || permit || live || ack || releases!=trial+1 || blank==blank_before || last_exact!=trial_frame) return fail("missing complete admitted frame, full blank frame, or acknowledged release");
   want=true; withdrawing=false;
   std::printf("Trial %u: reacquire at (%u,%u) after natural release\n",trial+1,x,y);
   ++trial; trial_frame+=4;
  }
  if(trial==N && frame>=trial_frame && x==W-1 && y==H-1) {
   if(!admitted || !held || !permit || !ack || releases!=N || grants<N || exact<2*N || blank<N) return fail("incomplete ownership-cycle coverage");
   std::printf("PASS: %u acknowledged releases, %u observed grants, %u exact admitted frames, %u black unadmitted frames, %llu verified active pixels; no post-boot asset writes or faults\n",releases,grants,exact,blank,(unsigned long long)checked_pixels);
   dut.final();return 0;
  }
  phase=(phase+1)%PERIOD;
 }
 std::fprintf(stderr,"FAIL: lease cycle simulation exhausted bounded clock budget\n");
 return 1;
}
'''


def driver_source(verilog):
    def port(direction, fragment):
        matches = re.findall(r'\b'+direction+r'\s+(?:\[[^\]]+\]\s+)?([A-Za-z_][A-Za-z_0-9]*);', verilog)
        matches = [name for name in matches if fragment in name]
        if len(matches)!=1:
            raise ValueError(f'Expected one {direction} containing {fragment}: {matches}')
        return matches[0]
    replacements = {
        'TEST_WANT': port('input','service_scene_test_want'),
        'TEST_PIXEL_CLOCK': port('input','scan_components_test_pixel_clock'),
        'CPU_STATUS': ' | '.join(f'(unsigned(dut.{port("output",name)}) << {bit})' for bit,name in enumerate(('test_ready', 'test_held', 'test_permit', 'test_palette_write', 'test_edge_write', 'test_text_write', 'test_codepoint_write', 'test_curve_write', 'test_loader_error', 'test_render_fault'))),
        'PIXEL_STATUS': ' | '.join(f'(unsigned(dut.{port("output",name)}) << {bit})' for bit,name in enumerate(('test_live', 'test_ack', 'test_deadline', 'test_underrun'))),
        'RGB_EXPRESSION': ' | '.join(f'(unsigned(dut.VGA_{c}{b}) << {shift+b})' for c,shift in [('R',8),('G',4),('B',0)] for b in range(4)),
    }
    result=DRIVER
    for old,new in replacements.items():
        result=result.replace(old,new)
    return result


if __name__=='__main__':
    compiled.driver_source=driver_source
    binary=compiled.build(Path(sys.argv[1]).resolve(),tool/'.fpgatool/cache/PipelineC')
    log=build/'lease-cycle.log'
    with log.open('w') as out:
        result=subprocess.run([str(binary),str(build/'expected-frame.rgb444')],stdout=out,stderr=subprocess.STDOUT,timeout=900)
    print(log.read_text(),flush=True)
    result.check_returncode()
