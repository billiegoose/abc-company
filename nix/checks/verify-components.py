"""Exercise the actual mapped component views, independently of machine wiring."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile

spec = importlib.util.spec_from_file_location('component_netlist', sys.argv[1])
netlist = importlib.util.module_from_spec(spec)
spec.loader.exec_module(netlist)


def reject(request, artifact):
    try:
        netlist.verify(request, artifact)
    except ValueError:
        return
    raise AssertionError('incompatible artifact admitted')


def main():
    pairs = sys.argv[3:]
    assert len(pairs) == 8
    requests = [netlist.load(Path(p)) for p in pairs[::2]]
    artifacts = [Path(p) for p in pairs[1::2]]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        outputs = []
        for artifact, request in zip(artifacts, requests):
            netlist.verify(request, artifact)
            for key, value in [('backend', 'vivado'), ('part', 'xc7a100tcsg324-1'), ('parameters', {'CHANGED': 1}), ('sourceHashes', []), ('compiler', {})]:
                reject(request | {key: value}, artifact)
            reject(request | {"identity": request["identity"] | {"version": "incompatible"}}, artifact)
            corrupt = root / "corrupt"
            corrupt.mkdir(exist_ok=True)
            (corrupt / "receipt.json").write_bytes((artifact / "receipt.json").read_bytes())
            (corrupt / "netlist.json").write_bytes((artifact / "netlist.json").read_bytes() + b" ")
            reject(request, corrupt)
            changed = copy.deepcopy(request)
            changed['ports']['data_out']['width'] = 2
            reject(changed, artifact)
            output = root / (request['top'] + '.v')
            subprocess.run(['yosys', '-Q', '-T', '-p', f'read_json {artifact}/netlist.json; select {request["top"]}; write_verilog -selected -noattr {output}'], check=True, stdout=subprocess.DEVNULL)
            outputs.append(output)
        tb = root / 'tb.v'
        tb.write_text('''module tb;
reg clk=0, d=0;
wire a,b,c,p;
layer_a ua(clk,a);
layer_b ub(clk,d,b);
layer_c uc(clk,d,c);
registered_inverter up(clk,d,p);
integer i;
reg prev=0, expected=0;
initial begin
  #1; if ({a,b,c,p} !== 4'b0000) $fatal(1,"initialization");
  for(i=0;i<64;i=i+1) begin
    d=((i*i+i/3)%7)<3; #2;
    if ({b,c,p} !== {3{expected}}) $fatal(1,"combinational bypass");
    clk=1; expected=~prev; #2;
    if(a !== ((i%8)>=4) || {b,c,p} !== {3{expected}}) $fatal(1,"cycle %0d",i);
    prev=d; clk=0; #2;
  end
  $display("64 mapped cycles and initialization passed for all four components");
end
endmodule
''')
        subprocess.run(['iverilog', '-g2012', '-s', 'tb', '-o', str(root/'sim'), sys.argv[2], *map(str, outputs), str(tb)], check=True)
        subprocess.run(['vvp', str(root/'sim')], check=True)


if __name__ == '__main__':
    main()
