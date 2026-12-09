"""Integrated mapped-netlist regression; digital clock model, not physical signoff."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

bars, black, fixture, cells, platform_test, out = map(Path, sys.argv[1:])

def load(path): return json.loads(path.read_text())
def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()

spec = importlib.util.spec_from_file_location('uart_serial_fixture', fixture)
f = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = f
spec.loader.exec_module(f)
receipts = [load(p/'link-receipt.json') for p in (bars, black)]
for p,r in zip((bars,black),receipts):
    assert r['netlistSha256'] == sha(p/'netlist.json')
    assert r['integrationSha256'] == sha(p/'integration.json')
    assert set(r['components']) == {'userIo','uart','echo','generator','mouse'}
    assert r['physicalPreservation'] is False
for k in ('userIo','uart','echo','mouse'):
    for key in ('artifact','netlistSha256','receiptSha256'):
        assert receipts[0]['components'][k][key] == receipts[1]['components'][k][key], (k,key)
assert receipts[0]['components']['generator']['netlistSha256'] != receipts[1]['components']['generator']['netlistSha256']
# The verified digital MMCM model propagates the oscillator and exposes a
# controlled lock; add unused parameters/ports actually present in the map.
model = platform_test.read_text().split('// Controlled logic-boundary doubles')[0]
modules = [load(p/'netlist.json')['modules']['top'] for p in (bars,black)]
mmcms = [c for m in modules for c in m['cells'].values() if c['type']=='MMCME2_ADV']
for parameter in sorted({p for c in mmcms for p in c['parameters']}):
    if not re.search(r'\b'+parameter+r'\b',model):
        model = model.replace('parameter CLKIN1_PERIOD',f'parameter {parameter}=0, CLKIN1_PERIOD',1)
for port in sorted({p for c in mmcms for p in c['connections']}):
    if not re.search(r'\b'+port+r'\b',model):
        d = next(c['port_directions'][port] for c in mmcms if port in c['connections'])
        width = next(len(c['connections'][port]) for c in mmcms if port in c['connections'])
        model = model.replace('output CLKFBOUT',f'{d} '+(f'[{width-1}:0] ' if width>1 else '')+port+', output CLKFBOUT',1)
Path('mmcm.v').write_text(model)
results={}
for variant,artifact,m in zip(('bars','black'),(bars,black),modules):
    subprocess.run(['yosys','-Q','-T','-p',f'read_json {artifact}/netlist.json; select top; write_verilog -selected -noattr {variant}.v'],check=True,stdout=subprocess.DEVNULL)
    print("Starting integrated simulation:",variant,flush=True)
    instances=[n for n,c in m['cells'].items() if c['type']=='MMCME2_ADV']
    assert len(instances)==2
    lock=' '.join('dut.\\'+n+' .acquired=1;' for n in instances)
    # Exercise the actual pin-level machine with every subsystem instantiated.
    # A single UART byte in a short digital clock-model window exercises integrated wiring; this is not a complete VGA frame.
    # The dedicated UART regression retains the complete malformed/back-to-back fixture.
    tb='''`timescale 1ns/1ps
module tb;
reg clk=0, rx=1;
reg [15:0] sw=0;
wire tx, hs, vs;
wire [15:0] led;
wire [3:0] an, r,g,b;
wire [7:0] seg;
tri1 ps2clk,ps2data;
top dut(.clk(clk),.RsRx(rx),.RsTx(tx),.sw(sw),.led(led),.an(an),.seg(seg),.btn_center(1'b0),.btn_down(1'b0),.btn_left(1'b0),.btn_right(1'b0),.btn_up(1'b0),.PS2Clk(ps2clk),.PS2Data(ps2data),.VGA_R(r),.VGA_G(g),.VGA_B(b),.VGA_HS(hs),.VGA_VS(vs));
integer tick=0, h_edges=0, lit=0;
reg prev_h;
task hold(input reg level,input integer cycles);
integer j;
begin
rx=level;
for(j=0;j<cycles;j=j+1) begin
  #5;
  if(led !== (16'h0001 ^ sw)) $fatal(1,"switch/LED policy mismatch");
  if(an !== 4'b1110 && an !== 4'b1101 && an !== 4'b1011 && an !== 4'b0111) $fatal(1,"display anodes invalid");
  if (^seg === 1'bx || ^{r,g,b,hs,vs} === 1'bx) $fatal(1,"unknown video/display output");
  if(tick>10 && hs !== prev_h) h_edges=h_edges+1;
  if({r,g,b} != 0) lit=lit+1;
  prev_h=hs;
  $display("%b",tx);
  clk=1; #5; clk=0;
  tick=tick+1;
  if(tick==100) sw=16'ha55a;
  if(tick==5000) sw=0;
end
end
endtask
initial begin
#1; LOCKS
''' .replace('LOCKS',lock)
    payload = b"A"
    segments = [(1, f.DIVISOR)] + [(v, f.DIVISOR) for v in f.frame(payload[0])] + [(1, 12*f.DIVISOR)]
    tb+='\n'.join(f"hold(1'b{v},{n});" for v,n in segments)
    tb+='\nif(h_edges<4 || '+('lit==0' if variant=='bars' else 'lit!=0')+') $fatal(1,"video not scanning");\n$display("VIDEO %0d %0d",h_edges,lit); $finish; end\nendmodule\n'
    Path('tb.v').write_text(tb)
    subprocess.run(['iverilog','-g2012','-s','tb','-o','sim','tb.v',variant+'.v','mmcm.v',str(cells)],check=True)
    lines=subprocess.check_output(['vvp','sim'],text=True,timeout=240).splitlines()
    samples=[int(x) for x in lines if x in ('0','1')]
    assert len(samples)==sum(n for _,n in segments),'unknown UART or incomplete simulation'
    starts=f.verify_echo(samples,payload)
    video=next(x for x in lines if x.startswith('VIDEO '))
    results[variant]={'uartStarts':starts,'video':video,'netlistSha256':sha(artifact/'netlist.json'),'cycles':len(samples)}
    print(variant,results[variant])
out.mkdir()
(out/'result.json').write_text(json.dumps({'status':'passed','physicalQualification':False,'mappedSimulation':results,'reused':['userIo','uart','echo','mouse']},indent=2)+'\n')
