"""Check genuine rounded-scene replacement, unchanged-digest control and every VGA pixel."""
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
#include <array>
#include <cstdint>
#include <cstdio>
#include <fstream>
#include <iterator>
#include <vector>

static constexpr unsigned W=1920,H=1080,HT=2200,VT=1125,PERIOD=HT*VT;
struct Trial { unsigned x,y,variant; bool replacement; };
static constexpr Trial trials[]={{500,100,0,false},{32,0,1,true},{1000,341,0,true},{1000,682,1,true},{1919,1079,0,true}};
static constexpr unsigned N=sizeof(trials)/sizeof(trials[0]);
static std::vector<unsigned char> read_file(const char* name) {
 std::ifstream in(name,std::ios::binary);
 return {std::istreambuf_iterator<char>(in),std::istreambuf_iterator<char>()};
}
static unsigned le32(const std::vector<unsigned char>& a,unsigned at) {
 return unsigned(a.at(at))|(unsigned(a.at(at+1))<<8)|(unsigned(a.at(at+2))<<16)|(unsigned(a.at(at+3))<<24);
}
int main(int argc,char** argv) {
 Verilated::commandArgs(argc,argv);
 if(argc!=4 && argc!=5) return 2;
 std::array<std::vector<unsigned char>,2> rgb={read_file(argv[1]),read_file(argc==5?argv[4]:argv[1])};
 std::array<std::vector<unsigned char>,2> scenes={read_file(argv[2]),read_file(argv[3])};
 if(rgb[0].size()!=W*H*2 || rgb[1].size()!=W*H*2 || scenes[0].size()<36 || scenes[1].size()<36 || scenes[0]==scenes[1]) return 2;
 unsigned magic=le32(scenes[0],0);
 if(magic!=0x31434452 && magic!=0x32434452) return 2;
 if(le32(scenes[1],0)!=magic) return 2;
 unsigned cp_offset=magic==0x32434452?0x2500:0x1900;
 unsigned curve_words=cp_offset-0x1500;
 if(argc==5 && rgb[0]==rgb[1]) return 2;
 std::array<unsigned,2> cp={le32(scenes[0],20),le32(scenes[1],20)};
 for(unsigned i=0;i<2;++i) if(scenes[i].size()!=cp_offset+4*cp[i]) return 2;
 const std::array<unsigned,5> offsets={0x100,0x200,0x1200,cp_offset,0x1500}, widths={2,8,9,4,1};
 std::array<unsigned,5> limits={64,512,64,cp[0],curve_words};
 std::array<unsigned,5> counts={};
 Vtop dut;
 bool locked=false,previous_vs=false,previous_held=false,boot_seen=false,admitted=false,frame_open=false,in_trial=false;
 unsigned phase=0,frame=0,trial=0,trial_frame=3,variant=0,releases=0,grants=0,done_count=0,exact=0,blank=0,last_exact=0;
 unsigned release_base=0,grant_base=0,done_base=0,exact_base=0,active_variant=0,frame_variant=0;
 uint64_t reload_until=0,checked_pixels=0,total_writes=0;
 for(uint64_t cycle=0;cycle<uint64_t(PERIOD)*(4*N+12);++cycle) {
  dut.TEST_RELOAD=cycle<reload_until;dut.TEST_VARIANT=variant;
  dut.clk_148p5=0;dut.TEST_PIXEL_CLOCK=0;dut.eval();
  dut.clk_74p25=(cycle&1)==0;dut.eval();
  dut.clk_148p5=1;dut.TEST_PIXEL_CLOCK=1;dut.eval();
  unsigned cpu=CPU_STATUS,pixel=PIXEL_STATUS;
  bool ready=cpu&1,held=cpu&2,permit=cpu&4,live=pixel&1,ack=pixel&2;
  unsigned writes=(cpu>>3)&31;
  auto fail=[&](const char* msg) {
   std::fprintf(stderr,"FAIL: %s clock=%llu frame=%u raster=%u,%u cpu=%03x pixel=%x trial=%u variant=%u counts=%u,%u,%u,%u,%u\n",msg,(unsigned long long)cycle,frame,phase%HT,(1084+phase/HT)%VT,cpu,pixel,trial,variant,counts[0],counts[1],counts[2],counts[3],counts[4]);return 1;
  };
  if((cpu&0x300)||(pixel&12)) return fail("production fault");
  if(writes && (ready || held || permit || live || ack)) return fail("asset write before exclusive ownership");
  if(live && !held) return fail("admitted frame without ownership");
  if(previous_held && !held) { if(live||ack||permit) return fail("release before drain"); if(boot_seen) ++releases; }
  if(!previous_held && held && boot_seen) { ++grants; active_variant=variant; }
  previous_held=held;
  if((cycle&1)==0) {
   if(dut.TEST_DONE) ++done_count;
   if(writes) {
    if(boot_seen && (!in_trial || !trials[trial].replacement || releases!=release_base+1)) return fail("unexpected or premature replacement write");
    if(writes&(writes-1)) return fail("multiple asset strobes on one renderer edge");
    unsigned bank=0;while(!(writes&(1u<<bank))) ++bank;
    unsigned index=INDEX_EXPRESSION;
    if(index!=counts[bank] || index>=limits[bank]) return fail("wrong asset write address/order/count");
    std::array<unsigned,9> data={DATA_EXPRESSIONS};
    for(unsigned byte=0;byte<9;++byte) {
     unsigned expected=byte<widths[bank]?scenes[variant].at(offsets[bank]+index*widths[bank]+byte):0;
     if(data[byte]!=expected) {std::fprintf(stderr,"bank=%u index=%u byte=%u actual=%02x expected=%02x\n",bank,index,byte,data[byte],expected);return fail("asset write data mismatch");}
    }
    ++counts[bank];++total_writes;
   }
  }
  if(ready && permit && !boot_seen) {if(counts!=limits) return fail("incomplete cold boot population");boot_seen=true;}
  if(in_trial && trials[trial].replacement && ready && permit && releases>release_base && counts!=limits) return fail("replacement published before full copy");
  if(boot_seen && !in_trial && (!ready || writes)) return fail("unexpected loss of readiness or write between trials");
  bool vs=dut.VGA_VS,hs=dut.VGA_HS;
  if(!locked&&!vs&&previous_vs&&cycle>HT) {locked=true;phase=0;}
  previous_vs=vs;if(!locked)continue;
  unsigned x=phase%HT,y=(1084+phase/HT)%VT;
  if(hs!=!(x>=2008&&x<2052)||vs!=!(y>=1084&&y<1089))return fail("VGA timing mismatch");
  if(x==0&&y==0){++frame;admitted=live;frame_variant=active_variant;frame_open=true;if(admitted&&!boot_seen)return fail("early admission");}
  if(frame_open&&x<W&&y<H){
   if(live!=admitted)return fail("admission changed within active frame");
   unsigned actual=RGB_EXPRESSION,at=2*(y*W+x),expected=admitted?(unsigned(rgb[frame_variant][at])|(unsigned(rgb[frame_variant][at+1])<<8)):0;
   if(actual!=expected){std::fprintf(stderr,"pixel %u,%u actual=%03x expected=%03x\n",x,y,actual,expected);return fail("VGA pixel mismatch");}
   ++checked_pixels;
   if(x==W-1&&y==H-1){if(admitted){++exact;last_exact=frame;}else ++blank;frame_open=false;std::printf("Frame %u: %s (scene %u)\n",frame,admitted?"exact":"black",frame_variant);std::fflush(stdout);}
  }
  if(trial<N&&!in_trial&&frame==trial_frame&&x==trials[trial].x&&y==trials[trial].y){
   if(!boot_seen||!ready||!held||!permit||!live||!ack||dut.TEST_BUSY||done_count!=trial+1)return fail("reload did not start from healthy retired scene");
   release_base=releases;grant_base=grants;done_base=done_count;exact_base=exact;counts.fill(0);
   variant=trials[trial].variant;limits[3]=cp[variant];reload_until=cycle+3;in_trial=true;
   std::printf("Trial %u: %s at (%u,%u), variant %u\n",trial+1,trials[trial].replacement?"replace":"unchanged digest control",x,y,variant);std::fflush(stdout);
  }
  if(in_trial&&frame==trial_frame+3&&x==W-1&&y==H-1){
   unsigned expected_cycles=trials[trial].replacement?1:0;
   if(done_count!=done_base+1||releases!=release_base+expected_cycles||grants!=grant_base+expected_cycles||!ready||!held||!permit||!ack||!admitted||dut.TEST_BUSY||exact<=exact_base||last_exact!=frame)return fail("missing completed reload/restart or unexpected no-op release");
   if(trials[trial].replacement?counts!=limits:counts!=std::array<unsigned,5>{})return fail("wrong final asset write counts");
   std::printf("Trial %u PASS: %u writes, %u acknowledged ownership cycles\n",trial+1,counts[0]+counts[1]+counts[2]+counts[3]+counts[4],expected_cycles);std::fflush(stdout);
   ++trial;trial_frame+=4;in_trial=false;
  }
  if(trial==N&&frame>=trial_frame&&x==W-1&&y==H-1){
   if(!admitted||releases!=4||grants!=4||done_count!=N+1||total_writes!=uint64_t(5)*(64+512+64+curve_words)+3*cp[0]+2*cp[1])return fail("incomplete coverage");
   std::printf("PASS: unchanged digest control, four actual replacements, %llu verified ordered asset writes including boot, %u exact admitted frames, %u black frames, %llu verified active pixels, no faults\n",(unsigned long long)total_writes,exact,blank,(unsigned long long)checked_pixels);dut.final();return 0;
  }
  phase=(phase+1)%PERIOD;
 }
 std::fprintf(stderr,"FAIL: bounded simulation expired\n");return 1;
}
'''


def driver_source(verilog):
    ports = {direction: set(re.findall(r'\b'+direction+r'\s+([A-Za-z_][A-Za-z_0-9]*);', verilog)) for direction in ('input','output')}
    def port(direction, fragment):
        matches = [name for name in ports[direction] if name==fragment or name.endswith('_'+fragment)]
        if len(matches)!=1:
            raise ValueError(f'Expected one {direction} {fragment}: {matches}')
        return matches[0]
    def pack(names):
        return ' | '.join(f'(unsigned(dut.{port("output",name)}) << {i})' for i,name in enumerate(names))
    replacements = {
        'TEST_RELOAD':port('input','service_scene_test_reload'),
        'TEST_VARIANT':port('input','service_scene_test_variant'),
        'TEST_PIXEL_CLOCK':port('input','scan_components_test_pixel_clock'),
        'TEST_DONE':port('output','test_done'),
        'TEST_BUSY':port('output','test_busy'),
        'CPU_STATUS':pack(('test_ready','test_held','test_permit','test_palette_write','test_edge_write','test_text_write','test_codepoint_write','test_curve_write','test_loader_error','test_render_fault')),
        'PIXEL_STATUS':pack(('test_live','test_ack','test_deadline','test_underrun')),
        'INDEX_EXPRESSION':pack(f'test_index_{i}' for i in range(12)),
        'DATA_EXPRESSIONS':', '.join(pack(f'test_data_{8*b+i}' for i in range(8)) for b in range(9)),
        'RGB_EXPRESSION':pack(f'VGA_{c}{i}' for c in 'BGR' for i in range(4)),
    }
    result=DRIVER
    # The canonical scene-only regression exposes the hot-font controller.
    # Historical embedded-font fixtures intentionally omit these outputs.
    if any(name.endswith('test_font_ready') for name in ports['output']):
        replacements['FONT_STATUS'] = pack(('test_font_write','test_font_ready','test_font_busy','test_font_error','test_font_publish','test_stage_write'))
        def instrument(old, new):
            nonlocal result
            assert result.count(old) == 1, old
            result = result.replace(old, new)
        instrument('uint64_t reload_until=0,checked_pixels=0,total_writes=0;',
                   'uint64_t reload_until=0,checked_pixels=0,total_writes=0;\n unsigned font_writes=0,font_publications=0,font_stage_writes=0;')
        instrument('if((cpu&0x300)||(pixel&12)) return fail("production fault");', '''unsigned font=FONT_STATUS;
   if((cpu&0x300)||(pixel&12)||(font&8)) return fail("production fault");
   if(boot_seen && (font&49)) return fail("scene-only reload modified font storage or publication");
   if((cycle & 1) == 0) {
    if(font&32) ++font_stage_writes;
    if(font&1) {
     if(held||permit||live||ack) return fail("font write without exclusive ownership");
     ++font_writes;
    }
    if(font&16) ++font_publications;
   }
   if(permit && (!(font&2)||font_writes!=1024||font_publications!=1||!font_stage_writes)) return fail("lease before complete cold font publication");''')
        instrument('std::printf("PASS: unchanged digest control,',
                   'if(font_writes!=1024||font_publications!=1) return fail("unexpected final font counts");\n     std::printf("PASS: unchanged font: 1024 cold writes, one publication, zero post-boot active/staging writes\\n");\n     std::printf("PASS: unchanged digest control,')
    for old,new in replacements.items():result=result.replace(old,new)
    return result


if __name__=='__main__':
    compiled.driver_source=driver_source
    binary=compiled.build(Path(sys.argv[1]).resolve(),tool/'.fpgatool/cache/PipelineC')
    log=build/'reload-cycle.log'
    with log.open('w') as out:
        versions = [v for v in (1,2) if (build/f'scene-a.rdc{v}').is_file() and (build/f'scene-b.rdc{v}').is_file()]
        assert len(versions)==1, versions
        v = versions[0]
        args=[str(binary),str(build/'expected-frame.rgb444'),str(build/f'scene-a.rdc{v}'),str(build/f'scene-b.rdc{v}')]
        if (build/'expected-frame-b.rgb444').is_file():
            args.append(str(build/'expected-frame-b.rgb444'))
        # Large combined runtime-font/scene HDL may require substantially longer
        # host execution than the historical embedded-font test. The C++
        # verifier retains its independent bounded hardware-cycle deadline.
        result=subprocess.run(args,stdout=out,stderr=subprocess.STDOUT,timeout=3600)
    print(log.read_text(),flush=True)
    result.check_returncode()
