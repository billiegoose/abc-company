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


def reject_structure(validator, module, request, message):
    try:
        validator(module, request)
    except ValueError as exc:
        assert message in str(exc), (message, str(exc))
        return
    raise AssertionError(f'accepted invalid structure: {message}')


def structural_regressions(a, ar, b, br, mapped_b, mapped_a):
    # Mutations preserve aggregate width wherever possible: each must fail
    # for individual identity, initialization or boundary correspondence.
    reject = reject_structure
    coarse = netlist.validate_structure
    mapped = netlist.validate_mapped
    for val in (None, '001'):
        x = copy.deepcopy(a)
        attrs = x['netnames']['count']['attributes']
        if val is None:
            del attrs['init']
        else:
            attrs['init'] = val
        reject(coarse, x, ar, 'initialization mismatch')
    r = copy.deepcopy(ar)
    r['registers'][0]['name'] = 'nonexistent'
    reject(coarse, a, r, 'missing or ambiguous declared register net')
    r = copy.deepcopy(ar)
    r['registers'][0]['width'] = 2
    reject(coarse, a, r, 'invalid register width')
    x = copy.deepcopy(a)
    for c in x['cells'].values():
        if c['type'] == '$dff' and len(c['connections']['Q']) == 3:
            c['connections']['CLK'] = [999]
    reject(coarse, x, ar, 'clock mismatch')
    # Two distinct declared registers share one Q, with the other actual
    # register still present. Total physical and declared widths agree.
    for validator, original in [(coarse, b), (mapped, mapped_b)]:
        x = copy.deepcopy(original)
        r = copy.deepcopy(br)
        r['ports']['data_in']['direction'] = 'output'
        x['ports']['data_in'] = copy.deepcopy(x['ports']['data_out'])
        x['netnames']['sampled']['bits'] = x['netnames']['data_out']['bits'][:]
        reject(validator, x, r, 'aliased declared registers')
        # Even without aliasing the declared nets, two outputs cannot share Q.
        x = copy.deepcopy(original)
        x['ports']['data_in'] = copy.deepcopy(x['ports']['data_out'])
        reject(validator, x, r, 'aliased or constant primary ports')
    # Model the technology mapper merging the launch and capture FFs.
    x = copy.deepcopy(mapped_b)
    q = x['netnames']['data_out']['bits']
    capture = x['netnames']['sampled']['bits']
    x['cells'] = {k: c for k,c in x['cells'].items()
                  if not (c['type'] == 'FDRE' and c['connections']['Q'] == q)}
    x['netnames']['data_out']['bits'] = capture[:]
    x['ports']['data_out']['bits'] = capture[:]
    reject(mapped, x, br, 'aliased declared registers')
    # A registered-looking output disconnected from its named launch FF.
    x = copy.deepcopy(mapped_b)
    x['ports']['data_out']['bits'] = [999]
    reject(mapped, x, br, 'not driven by declared launch register')
    # Internal mapped state must also retain its initialized FFs.
    for val in (None, '1'):
        x = copy.deepcopy(mapped_a)
        q = x['netnames']['count']['bits'][0]
        c = next(c for c in x['cells'].values() if c['type'] == 'FDRE' and c['connections']['Q'] == [q])
        if val is None:
            del c['parameters']['INIT']
        else:
            c['parameters']['INIT'] = val
        reject(mapped, x, ar, 'initialization mismatch')
    x = copy.deepcopy(mapped_b)
    c = next(c for c in x['cells'].values() if c['type'] == 'FDRE' and c['connections']['Q'] == x['netnames']['sampled']['bits'])
    c['connections']['D'] = ['0']
    reject(mapped, x, br, 'no direct capture')
    print('Individual register and boundary structural negative regressions passed')


def real_mapper_collapse(root, br):
    # Actual synthesis merges two otherwise valid, identically driven launch
    # registers. Reject the mapped result rather than silently changing ABI.
    r = copy.deepcopy(br)
    r['top'] = 'collapse'
    r['registers'].append(r['registers'][-1] | {'name': 'other_out'})
    r['ports']['other_out'] = r['ports']['data_out'] | {'register': 'other_out'}
    rtl = root / 'collapse.v'
    rtl.write_text("module collapse(input clk, input data_in, output reg data_out=0, output reg other_out=0); reg sampled=0; always @(posedge clk) begin sampled<=data_in; data_out<=~sampled; other_out<=~sampled; end endmodule\n")
    coarse = root / 'collapse-coarse.json'
    mapped = root / 'collapse-mapped.json'
    subprocess.run(['yosys', '-Q', '-T', '-p', f'read_verilog {rtl}; hierarchy -check -top collapse; proc; opt_clean; check -assert; write_json {coarse}; synth_xilinx -flatten -abc9 -family xc7 -top collapse -noiopad -noclkbuf; write_json {mapped}'], check=True, stdout=subprocess.DEVNULL)
    netlist.validate_structure(netlist.load(coarse)['modules']['collapse'], r)
    reject_structure(netlist.validate_mapped, netlist.load(mapped)['modules']['collapse'], r, 'aliased declared registers')
    print('Actual Yosys boundary collapse rejected')


def main():
    pairs = sys.argv[3:]
    assert len(pairs) == 12
    requests = [netlist.load(Path(p)) for p in pairs[::3]]
    artifacts = [Path(p) for p in pairs[1::3]]
    elaborations = [Path(p) for p in pairs[2::3]]
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        coarse = [netlist.load(p / 'coarse.json')['modules'][r['top']] for p, r in zip(elaborations, requests)]
        mapped = [netlist.load(p / 'netlist.json')['modules'][r['top']] for p, r in zip(artifacts, requests)]
        for m, e, r in zip(coarse, elaborations, requests):
            assert netlist.validate_structure(m, r) == netlist.load(e / 'receipt.json')['registerBindings']
        structural_regressions(coarse[0], requests[0], coarse[1], requests[1], mapped[1], mapped[0])
        real_mapper_collapse(root, requests[1])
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
