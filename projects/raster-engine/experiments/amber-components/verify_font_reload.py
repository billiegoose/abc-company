"""Check every active font write and every pixel across hot font publication."""
from pathlib import Path
import re
import subprocess
import sys

build=Path(__file__).resolve().parent
tool=build.parents[2]
sys.path.insert(0,str(tool))
from simulation import compiled

DRIVER=r'''
#include "Vtop.h"
#include "verilated.h"
#include <array>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <vector>
static constexpr unsigned W=1920,H=1080,HT=2200,VT=1125,PERIOD=HT*VT;
static std::vector<unsigned char> read_file(const char* name) {
 std::ifstream in(name,std::ios::binary);
 return {std::istreambuf_iterator<char>(in),std::istreambuf_iterator<char>()};
}
struct Trial {unsigned x,y,variant;bool changed;};
static constexpr Trial trials[]={{500,100,0,false},{32,0,1,true},{1000,341,1,false},{1919,1079,0,true}};
int main(int argc,char** argv){
 Verilated::commandArgs(argc,argv);if(argc!=5)return 2;
 std::array<std::vector<unsigned char>,2> rgb={read_file(argv[1]),read_file(argv[2])};
 std::array<std::vector<unsigned char>,2> fonts={read_file(argv[3]),read_file(argv[4])};
 for(unsigned i=0;i<2;++i)if(rgb[i].size()!=W*H*2||fonts[i].size()!=8192)return 2;
 if(rgb[0]==rgb[1]||fonts[0]==fonts[1])return 2;
 Vtop dut;
 bool locked=false,previous_vs=false,previous_held=false,admitted=false,frame_open=false,ever_admitted=false,in_trial=false;
 unsigned phase=0,frame=0,trial=0,trial_frame=3,variant=0,active_variant=0,frame_variant=0;
 unsigned releases=0,grants=0,writes=0,publishes=0,stage_writes=0,exact=0,blank=0;
 unsigned release_base=0,grant_base=0,write_base=0,publish_base=0,stage_base=0;
 uint64_t reload_until=0,checked=0;
 for(uint64_t cycle=0;cycle<uint64_t(PERIOD)*24;++cycle){
  dut.TEST_RELOAD=cycle<reload_until;dut.TEST_VARIANT=variant;
  dut.clk_148p5=0;dut.TEST_PIXEL_CLOCK=0;dut.eval();
  dut.clk_74p25=(cycle&1)==0;dut.eval();
  dut.clk_148p5=1;dut.TEST_PIXEL_CLOCK=1;dut.eval();
  unsigned cpu=CPU_STATUS,pixel=PIXEL_STATUS,font=FONT_STATUS;
  bool held=cpu&2,permit=cpu&4,live=pixel&1,ack=pixel&2;
  unsigned x=phase%HT,y=(1084+phase/HT)%VT;
  auto fail=[&](const char* reason){std::fprintf(stderr,"FAIL: %s frame=%u raster=%u,%u cycle=%llu trial=%u cpu=%x pixel=%x font=%x writes=%u publishes=%u\n",reason,frame,x,y,(unsigned long long)cycle,trial,cpu,pixel,font,writes,publishes);return 1;};
  if((cpu&0x300)||(pixel&12)||(font&8))return fail("production fault");
  if(ever_admitted&&(cpu&0xf8))return fail("unchanged scene memory rewritten");
  if(live&&!held)return fail("admission without lease");
  if(previous_held&&!held){if(live||ack||permit)return fail("lease released before drain");if(ever_admitted)++releases;}
  if(!previous_held&&held&&ever_admitted){++grants;active_variant=variant;}
  previous_held=held;
  if((cycle&1)==0){
   if(font&32)++stage_writes;
   if(font&1){
    if(held||permit||live||ack)return fail("font write without exclusive ownership");
    if(ever_admitted&&(!in_trial||!trials[trial].changed||releases!=release_base+1||!locked||y<H))return fail("unexpected font write or write outside VBI");
    unsigned address=FONT_ADDRESS;
    if(address!=writes%1024)return fail("font address order");
    uint64_t expected=0;for(unsigned byte=0;byte<8;++byte)expected|=uint64_t(fonts[variant][address*8+byte])<<(byte*8);
    uint64_t data=FONT_DATA;
    if(data!=expected){std::fprintf(stderr,"word %u actual=%llx expected=%llx\n",address,(unsigned long long)data,(unsigned long long)expected);return fail("packed font word mismatch");}
    ++writes;
   }
   if(font&16){if(writes!=(publishes+1)*1024)return fail("premature publication");++publishes;}
  }
  if(permit&&(!(font&2)||writes!=publishes*1024))return fail("lease before complete font publication");
  bool vs=dut.VGA_VS,hs=dut.VGA_HS;
  if(!locked&&!vs&&previous_vs&&cycle>HT){locked=true;phase=0;}
  previous_vs=vs;if(!locked)continue;
  x=phase%HT;y=(1084+phase/HT)%VT;
  if(hs!=!(x>=2008&&x<2052)||vs!=!(y>=1084&&y<1089))return fail("VGA timing mismatch");
  if(x==0&&y==0){++frame;admitted=live;frame_variant=active_variant;frame_open=true;if(ever_admitted&&!admitted)return fail("visible frame interrupted");if(admitted)ever_admitted=true;}
  if(frame_open&&x<W&&y<H){
   if(live!=admitted)return fail("admission changed within visible frame");
   unsigned at=2*(y*W+x),actual=RGB_EXPRESSION,expected=admitted?(unsigned(rgb[frame_variant][at])|(unsigned(rgb[frame_variant][at+1])<<8)):0;
   if(actual!=expected){std::fprintf(stderr,"pixel %u,%u actual=%03x expected=%03x\n",x,y,actual,expected);return fail("VGA pixel mismatch");}
   ++checked;
   if(x==W-1&&y==H-1){if(admitted)++exact;else ++blank;frame_open=false;std::printf("Frame %u: %s (font %u)\n",frame,admitted?"exact":"black",frame_variant);std::fflush(stdout);}
  }
  if(trial<4&&!in_trial&&frame==trial_frame&&x==trials[trial].x&&y==trials[trial].y){
   if(!ever_admitted||!held||!permit||!live||!ack||(font&4)||dut.TEST_BUSY)return fail("reload started before healthy idle");
   release_base=releases;grant_base=grants;write_base=writes;publish_base=publishes;stage_base=stage_writes;
   variant=trials[trial].variant;reload_until=cycle+3;in_trial=true;
   std::printf("Trial %u: %s font %u\n",trial+1,trials[trial].changed?"replace":"no-op",variant);std::fflush(stdout);
  }
  if(in_trial&&frame==trial_frame+3&&x==W-1&&y==H-1){
   unsigned n=trials[trial].changed?1:0;
   if(releases!=release_base+n||grants!=grant_base+n||writes!=write_base+1024*n||publishes!=publish_base+n||(!n&&stage_writes!=stage_base)||(n&&stage_writes==stage_base)||!admitted||frame_variant!=variant||(font&4)||dut.TEST_BUSY)return fail("wrong reload completion or write counts");
   std::printf("Trial %u PASS: %u font writes, %u lease cycles\n",trial+1,writes-write_base,n);std::fflush(stdout);
   ++trial;trial_frame+=4;in_trial=false;
  }
  if(trial==4&&frame>=trial_frame&&x==W-1&&y==H-1){
   if(writes!=3072||publishes!=3||releases!=2||grants!=2||!admitted)return fail("incomplete coverage");
   std::printf("PASS: %u packed font writes, %u publications, %u exact admitted frames, %u startup black frames, %llu verified pixels; no interruption\n",writes,publishes,exact,blank,(unsigned long long)checked);dut.final();return 0;
  }
  phase=(phase+1)%PERIOD;
 }
 return 1;
}
'''

def driver_source(verilog):
    ports={direction:set(re.findall(r'\b'+direction+r'\s+([A-Za-z_][A-Za-z_0-9]*);',verilog)) for direction in ('input','output')}
    def port(direction,fragment):
        matches=[name for name in ports[direction] if name==fragment or name.endswith('_'+fragment)]
        assert len(matches)==1,(direction,fragment,matches)
        return matches[0]
    def pack(names,kind='unsigned'):
        return ' | '.join(f'({kind}(dut.{port("output",name)}) << {i})' for i,name in enumerate(names))
    replacements={
        'TEST_RELOAD':port('input','service_scene_test_reload'),
        'TEST_VARIANT':port('input','service_scene_test_variant'),
        'TEST_PIXEL_CLOCK':port('input','scan_components_test_pixel_clock'),
        'TEST_BUSY':port('output','test_busy'),
        'CPU_STATUS':pack(('test_ready','test_held','test_permit','test_palette_write','test_edge_write','test_text_write','test_codepoint_write','test_curve_write','test_loader_error','test_render_fault')),
        'PIXEL_STATUS':pack(('test_live','test_ack','test_deadline','test_underrun')),
        'FONT_STATUS':pack(('test_font_write','test_font_ready','test_font_busy','test_font_error','test_font_publish','test_stage_write')),
        'FONT_ADDRESS':pack(f'test_font_address_{i}' for i in range(10)),
        'FONT_DATA':pack((f'test_font_data_{i}' for i in range(36)),'uint64_t'),
        'RGB_EXPRESSION':pack(f'VGA_{c}{i}' for c in 'BGR' for i in range(4)),
    }
    result=DRIVER
    for old,new in replacements.items():result=result.replace(old,new)
    return result

if __name__=='__main__':
    compiled.driver_source=driver_source
    binary=compiled.build(Path(sys.argv[1]).resolve(),tool/'.fpgatool/cache/PipelineC')
    log=build/'font-reload.log'
    with log.open('w') as out:
        result=subprocess.run([str(binary),*(str(build/f) for f in ('expected-frame.rgb444','expected-frame-b.rgb444','font-a.packed','font-b.packed'))],stdout=out,stderr=subprocess.STDOUT,timeout=900)
    print(log.read_text(),flush=True)
    result.check_returncode()
