"""Replay the production serial fixture against independently mapped XC7 logic."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

linker, cells_sim, fixture, linked, uart, echo, out = map(Path, sys.argv[1:])
fixture_spec = importlib.util.spec_from_file_location('uart_serial_fixture', fixture)
fixture_module = importlib.util.module_from_spec(fixture_spec)
sys.modules[fixture_spec.name] = fixture_module
fixture_spec.loader.exec_module(fixture_module)
from uart_serial_fixture import DIVISOR, PAYLOAD, stimulus, verify_echo, frame
spec = importlib.util.spec_from_file_location('linker', linker)
l = importlib.util.module_from_spec(spec)
spec.loader.exec_module(l)
load = l.load
m = load(linked/'integration.json')
receipt = load(linked/'link-receipt.json')
specs = load(Path(load(linked/'stage-manifest.json')['tools']['request']))['components']
top, replay = l.link(m, (linked/'integration.xdc').read_text(), (linked/'package_pins.csv').read_text(), specs)
assert top == load(linked/'netlist.json')['modules']['top'] and replay == receipt['components']
assert Path(replay['uart']['artifact']) == uart and Path(replay['echo']['artifact']) == echo
assert {p['port']: p['packagePin'] for p in m['pins']} == {'clk':'W5','RsRx':'B18','RsTx':'A18'}
assert m['clocks']['sys_clk']['rateHz'] == 100000000
assert sorted(m['qualification']) == ['uart-echo-native','uart.echo-bytes','uart.echo-policy.hdl','uart.uart-115200.hdl']

def reject(label, f):
    try:
        f()
    except (ValueError, KeyError):
        print('REJECT', label)
    else:
        raise AssertionError('admitted '+label)

request = load(Path(specs['uart'][0]))
original = load(uart/'netlist.json')['modules'][request['top']]
bindings = replay['uart']['registerBindings']
raw = original['ports']['rx']['bits'][0]
reg = load(uart/'receipt.json')['registerBindings']
for name in ('meta','sync'):
    broken = copy.deepcopy(original)
    ff = next(c for c in broken['cells'].values() if c['type'] in ('FDRE','FDSE') and c['connections']['Q'] == reg[name])
    ff['connections']['CE'] = ['0']
    reject('conditional '+name, lambda: l.component.validate_mapped(broken, request))
broken = copy.deepcopy(original)
ff = next(c for c in broken['cells'].values() if c['type'] in ('FDRE','FDSE') and c['connections']['Q'] == reg['sync'])
ff['connections']['D'] = [raw]
reject('synchronizer bypass', lambda: l.component.validate_mapped(broken, request))
broken = copy.deepcopy(m)
broken['pinBindings']['RsRx']['pads'] = ['RsTx']
reject('wrong RX pin', lambda: l.link(broken,(linked/'integration.xdc').read_text(),(linked/'package_pins.csv').read_text(),specs))

with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    def export(path, top, name):
        target = root/(name+'.v')
        subprocess.run(['yosys','-Q','-T','-p',f'read_json {path}/netlist.json; select {top}; write_verilog -selected -noattr {target}'], check=True, stdout=subprocess.DEVNULL)
        return target
    linked_v = export(linked,'top','linked')
    uart_v = export(uart,'uart_transport','uart')
    def simulate(name, source, body, segments, final_assertion=""):
        tb = root/(name+'_tb.v')
        tb.write_text('''module tb;
reg clk=0, rx=1;
reg [15:0] request=0;
wire tx;
''' + body + '''
task hold(input reg level, input integer cycles);
integer j;
begin
rx=level;
for(j=0;j<cycles;j=j+1) begin
#5; $display("%b",tx); clk=1; #5; clk=0;
end
end
endtask
initial begin
''' + '\n'.join(f'hold(1\'b{v},{n});' for v,n in segments) + '\n' + final_assertion + '\n$finish; end\nendmodule\n')
        sim = root/name
        subprocess.run(['iverilog','-g2012','-s','tb','-o',str(sim),str(cells_sim),str(source),str(tb)],check=True)
        lines=subprocess.check_output(['vvp',str(sim)],text=True).splitlines()
        samples=[int(x) for x in lines if x in ('0','1')]
        assert len(samples) == sum(n for _,n in segments), 'unknown serial output or missing cycles'
        return samples
    samples=simulate('echo',linked_v,'top dut(.clk(clk),.RsRx(rx),.RsTx(tx));',stimulus())
    starts=verify_echo(samples)
    # The UART remains a transmitter and receiver, not an echo peripheral.
    samples=simulate('standalone',uart_v,'wire [15:0] received; wire [7:0] accepted; uart_transport dut(.clk(clk),.rx(rx),.request(request),.tx(tx),.received(received),.accepted(accepted)); initial request=16\'h7f55;',[(1,12*DIVISOR)]+[(v,DIVISOR) for v in frame(0xa5)]+[(1,12*DIVISOR)], "if (received !== 16'h01a5 || accepted !== 8'h7f) $fatal(1, \"bad mailbox\");")
    verify_echo(samples,b'\x55')
    print('Mapped echo frames:',len(starts),'starts:',starts)
out.mkdir()
(out/'result.json').write_text(json.dumps({'status':'passed','baud':115200,'divisor':DIVISOR,'format':'8-N-1','payload':PAYLOAD.hex(),'starts':starts,'physicalQualification':False,'netlistSha256':receipt['netlistSha256']},sort_keys=True,indent=2)+'\n')
