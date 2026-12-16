"""Compare generated fixture XDC and RTL to independent historical oracles."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile


def verify(root, result):
    historical = root / 'platform/fpgatool/experiments/additive'
    sys.path.insert(0, str(historical))
    from effective_constraints import projection

    with tempfile.TemporaryDirectory() as directory:
        scratch = Path(directory)
        wrappers = []
        sources = set()
        for prefix, artifact in sorted(result['generated'].items()):
            files = artifact['files']
            manifest = json.loads(files['integration.json'])
            assert manifest == artifact['manifest']
            assert manifest['status'] == 'logical-unbound'
            reviewed = ''.join((historical / f'{layer}.xdc').read_text() for layer in prefix.lower())
            assert projection(files['constraints.xdc']) == projection(reviewed), prefix
            wrapper = scratch / f'{prefix}.v'
            wrapper.write_text(files['integration.v'])
            wrappers.append(wrapper)
            assert not manifest['netlists']
            sources.update(root / ref['path'] for ref in manifest['sources'])
        assert len(sources) == 3
        sources = sorted(sources)
        original = (historical / 'layers.v').read_text().split('\nmodule a(', 1)[0].rstrip() + '\n'
        assert "\n".join(p.read_text() for p in sources) == original
        binary = scratch / 'simulation'
        subprocess.run(['iverilog', '-g2012', '-s', 'layers_tb', '-o', binary, *sources,
                        *wrappers, historical / 'layers_tb.v'], check=True)
        subprocess.run(['vvp', binary], check=True)
        # Compile a separate synthetic vector/reset projection against mock ABI.
        vector = result['vector']['files']
        wrapper = scratch / 'vector.v'
        wrapper.write_text(vector['integration.v'])
        components = scratch / 'mock.v'
        components.write_text('''module source #(parameter N=4, FLAG=1, MODE="test")
(input clock, rst_n, output reg [N-1:0] q);
always @(negedge clock) if (!rst_n) q <= 0; else q <= q + 1;
endmodule
module sink #(parameter N=4, FLAG=1, MODE="test")
(input clock, rst_n, input [N-1:0] d, output reg [N-1:0] q);
always @(negedge clock) if (!rst_n) q <= 0; else q <= d;
endmodule
''')
        subprocess.run(['iverilog', '-g2012', '-s', 'vector_top', '-o', binary,
                        components, wrapper], check=True)
        pins = projection(vector['constraints.xdc'])
        for i in range(4):
            assert pins['ports', f'{{data[{i}]}}', 'PACKAGE_PIN'] == f'P{i+3}'
        assert pins['clocks', 'main', 'clk'] == 20.0
    print(f"{len(result['checks'])} generation assertions; fixture constraints and RTL oracle passed")


if __name__ == '__main__':
    verify(Path(sys.argv[1]), json.loads(Path(sys.argv[2]).read_text()))
