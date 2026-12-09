"""Independent cycle oracle, link replay, mutation tests and artifact reuse."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def run(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)


def reject(label, function):
    try:
        function()
    except (ValueError, KeyError) as error:
        print(f'REJECT {label}: {error}')
    else:
        raise AssertionError(f'admitted invalid input: {label}')


def main(linker, cells_sim, matrix_path, oracle, out):
    spec = importlib.util.spec_from_file_location('linker', linker)
    link = importlib.util.module_from_spec(spec); spec.loader.exec_module(link)
    load, sha = link.load, link.bundle.sha
    variants = load(matrix_path)
    results = {}; baseline = {}; artifacts = {}
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for v in variants:
            prefix, mode = v['prefix'], v['mode']; key = (prefix, mode)
            mapped, routed, accepted, packed = (Path(v[k]) for k in ('mapped','routed','accepted','packed'))
            for stage, path in [('map',mapped),('route',routed),('accept',accepted),('pack',packed)]:
                link.bundle.verify(path, stage, link.PART)
            receipt = load(mapped/'link-receipt.json')
            integration = load(mapped/'integration.json')
            evidence = load(accepted/'acceptance.json')
            bit = load(packed/'bitstream-identity.json')
            assert evidence['status'] == 'passed' and evidence['evidence']['machine']['physicalPreservation'] is False
            assert bit['deviceIdentity'] == 'passed' and bit['physicalQualification'] == 'not-performed'
            assert bit['bitstreamSha256'] == sha(packed/(prefix+'.bit'))
            assert receipt['strategy'] == mode and receipt['netlistSha256'] == sha(mapped/'netlist.json')
            assert all(c['achieved'] >= c['constraint'] == 100 for c in evidence['clocks'].values())
            if mode == 'linked':
                manifest = load(mapped/'stage-manifest.json')
                specs = load(Path(manifest['tools']['request']))['components']
                top, replay = link.link(integration, (mapped/'integration.xdc').read_text(), (mapped/'package_pins.csv').read_text(), specs)
                assert top == load(mapped/'netlist.json')['modules']['top'] and replay == receipt['components']
                baseline[prefix] = receipt['components']
                if prefix == 'abc':
                    m, xdc, pins = integration, (mapped/'integration.xdc').read_text(), (mapped/'package_pins.csv').read_text()
                    def test(label, mutate):
                        x = deepcopy(m); mutate(x); reject(label, lambda: link.link(x,xdc,pins,specs))
                    test('wrong device', lambda x: x.update(part='xc7a100tcsg324-1'))
                    test('extra port', lambda x: x['topPorts'].update(extra={'direction':'output','width':1}))
                    test('unresolved input', lambda x: x['links'].pop('AB'))
                    test('double driver', lambda x: x['links'].update(extra=deepcopy(x['links']['AB'])))
                    test('pin collision', lambda x: x['pins'][1].update(packagePin=x['pins'][0]['packagePin']))
                    test('illegal pin', lambda x: x['pins'][1].update(packagePin='ZZ99'))
                    test('binding mismatch', lambda x: x['bindings']['u_b'].update(data_in='c_out'))
                    test('physical ownership claim', lambda x: x['placementIntent']['machine']['groups'].update(fake={}))
                    test('identity mismatch', lambda x: x['instances']['u_a']['identity'].update(version='wrong'))
                    reject('constraint mismatch',lambda: link.link(m,xdc.replace('U16','E19'),pins,specs))
                    reject('missing artifact',lambda: link.link(m,xdc,pins,{k:v for k,v in specs.items() if k!='u_b'}))
                    reject('incompatible component receipt',lambda: link.link(m,xdc,pins,specs|{'u_b':[specs['u_b'][0],specs['u_c'][1]]}))
                    artifact = Path(specs['u_b'][1]); request = load(Path(specs['u_b'][0]))
                    corrupt = root/'corrupt'; corrupt.mkdir()
                    r = load(artifact/'receipt.json'); r['resources']['FDRE']=100000
                    (corrupt/'netlist.json').write_bytes((artifact/'netlist.json').read_bytes()); link.write(corrupt/'receipt.json',r)
                    reject('forged resource claim',lambda: link.link(m,xdc,pins,specs|{'u_b':[specs['u_b'][0],str(corrupt)]}))
                    original = load(artifact/'netlist.json'); t = original['modules'][request['top']]
                    extra = deepcopy(next(c for c in t['cells'].values() if c['type']=='INV'))
                    t['cells']['collision'] = extra; link.write(corrupt/'netlist.json',original)
                    r = load(artifact/'receipt.json'); r['netlistSha256']=sha(corrupt/'netlist.json'); r['resources']['INV']+=1; link.write(corrupt/'receipt.json',r)
                    reject('mapped driver collision',lambda: link.link(m,xdc,pins,specs|{'u_b':[specs['u_b'][0],str(corrupt)]}))
            else:
                assert receipt['components'] == {}
            # Use each actual mapped artifact, not the generated wrapper, as the DUT.
            hdl = root/f'{prefix}-{mode}.v'; top_name = 'abc' if prefix=='abcreplacement' else prefix
            run('yosys','-Q','-T','-p',f'read_json {mapped}/netlist.json; rename top {top_name}; select {top_name}; write_verilog -selected -noattr {hdl}')
            artifacts[key] = hdl
            results[f'{prefix}/{mode}'] = {'mapped':str(mapped),'routed':str(routed),'packed':str(packed),'accepted':str(accepted),'clocks':evidence['clocks'],'evidence':evidence['evidence'],'bitstream':bit,'components':receipt['components']}
        # Retain the historical cycle oracle; only adapt positional DUT connections.
        named_oracle = root/'layers_tb.v'
        named_oracle.write_text(oracle.read_text().replace('first(clk, a_only)', 'first(.clk(clk), .a_out(a_only))').replace('second(clk, a_ab, b_ab)', 'second(.clk(clk), .a_out(a_ab), .b_out(b_ab))').replace('third(clk, a_abc, b_abc, c_abc)', 'third(.clk(clk), .a_out(a_abc), .b_out(b_abc), .c_out(c_abc))'))
        for mode in ('linked','monolithic-control'):
            sim = root/'sim'
            run('iverilog','-g2012','-s','layers_tb','-o',str(sim),str(cells_sim),*[str(artifacts[p,mode]) for p in ('a','ab','abc')],str(named_oracle))
            subprocess.run(['vvp',str(sim)],check=True)
            replacement_tb = root/'replacement_tb.v'
            replacement_tb.write_text('''module replacement_tb;
reg clk=0; wire a,b,c; abc dut(.clk(clk), .a_out(a), .b_out(b), .c_out(c));
reg [2:0] count=0; reg ea=0,eb=0,ec=0,sa=0,sb=0;
integer i;
initial begin
#1; if ({a,b,c} !== 3'b0) $fatal(1,"initialization");
for(i=0;i<64;i=i+1) begin
#5 clk=1; ec=~sb; sb=eb; eb=sa; sa=ea; ea=count[2]; count=count+1'b1;
#1; if ({a,b,c} !== {ea,eb,ec}) $fatal(1,"replacement mismatch %0d",i);
#4 clk=0;
end
$display("64 replacement mapped cycles passed"); $finish;
end
endmodule
''')
            run('iverilog','-g2012','-s','replacement_tb','-o',str(sim),str(cells_sim),str(artifacts['abcreplacement',mode]),str(replacement_tb))
            subprocess.run(['vvp',str(sim)],check=True)
        for p in ('a','ab','abc'):
            for k,v in baseline[p].items():
                assert v['artifact'] == baseline['abc'][k]['artifact'] and v['netlistSha256'] == baseline['abc'][k]['netlistSha256']
        for k in ('u_a','u_c'):
            for field in ('artifact','netlistSha256','receiptSha256','requestSha256','cells'):
                assert baseline['abc'][k][field] == baseline['abcreplacement'][k][field], (k,field)
        assert baseline['abc']['u_b']['artifact'] != baseline['abcreplacement']['u_b']['artifact']
        assert baseline['abc']['u_b']['netlistSha256'] != baseline['abcreplacement']['u_b']['netlistSha256']
        print('Component reuse and implementation-only qualification verified')
    out.mkdir(); link.write(out/'matrix.json',results)
    (out/'result.txt').write_text('8 implementation bundles; 4 mapped gate oracle executions; linker replay and 14 negative cases; A/C artifact reuse passed\n')


if __name__ == '__main__':
    main(*map(Path,sys.argv[1:]))
