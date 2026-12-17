import contextlib
import io
import json
import sys
import tempfile
from pathlib import Path
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from netlist_analysis import analyze, AnalysisError, dependencies, load_netlist, main, digest


def cell(kind, inputs, outputs):
    return {'type':kind,'connections':{**inputs,**outputs},'port_directions':{**{p:'input' for p in inputs},**{p:'output' for p in outputs}}}


def ff(d,q,ce='1'):
    return cell('FDRE',{'D':[d],'C':[2],'CE':[ce],'R':['0']},{'Q':[q]})


def lut(ins,out):
    return cell('LUT'+str(len(ins)),{f'I{i}':[b] for i,b in enumerate(ins)},{'O':[out]})


def design(cells):
    return {'cells':cells,'ports':{'clk':{'bits':[2],'direction':'input'},'in':{'bits':[3],'direction':'input'}},'netnames':{}}


class AnalysisTests(unittest.TestCase):
    def test_reconvergence_and_register_cut(self):
        t=design({'start':ff(3,4),'a':lut([4],5),'b':lut([5],6),'c':lut([5],7),'merge':lut([6,7],8),'end':ff(8,9),'next':ff(9,10)})
        result,witness=analyze(t)
        rows={(r['cell'],r['port']):r for r in result['endpoints']}
        self.assertEqual(rows['end','D']['depth'],3)
        self.assertEqual(rows['end','D']['cone_cells'],4)
        self.assertEqual(rows['end','D']['max_fanout'],2)
        self.assertEqual(rows['next','D']['depth'],0)
        self.assertEqual(rows['end','D']['depth_rank'],1)
        self.assertEqual(len(witness(8)),4)

    def test_control_endpoint_and_fanout(self):
        t=design({'start':ff(3,4),'a':lut([4],5),'end':ff(4,6,5),'other':ff(5,7)})
        rows={(r['cell'],r['port']):r for r in analyze(t)[0]['endpoints']}
        self.assertEqual(rows['end','CE']['depth'],1)
        self.assertEqual(rows['end','CE']['max_fanout'],2)

    def test_async_ram_read_not_write_through(self):
        t=design({'start':ff(3,4),'a':lut([4],5),'ram':cell('RAM64M',{'ADDRA':[5],'ADDRD':[4],'DIA':[4],'WCLK':[2],'WE':['1']},{'DOA':[6]}),'end':ff(6,7)})
        rows={(r['cell'],r['port']):r for r in analyze(t)[0]['endpoints']}
        self.assertEqual(rows['end','D']['depth'],2)
        self.assertEqual(rows['ram','DIA']['depth'],0)
        self.assertNotIn(('ram','ADDRA'),rows)

    def test_bram_port_clock_and_state_cut(self):
        t=design({'ram':cell('RAMB18E1',{'CLKARDCLK':[2],'CLKBWRCLK':[20],'ADDRARDADDR':[3],'ADDRBWRADDR':[3]},{'DOADO':[4]}),'end':ff(4,5)})
        rows={(r['cell'],r['port']):r for r in analyze(t)[0]['endpoints']}
        self.assertEqual(rows['ram','ADDRBWRADDR']['clock_bit'],20)
        self.assertEqual(rows['end','D']['depth'],0)

    def test_carry_dependency(self):
        ins={'CI':[1],'CYINIT':[2],'S':[3,4,5,6],'DI':[7,8,9,10]}
        self.assertEqual(dependencies('CARRY4','O',1,ins),[1,2,3,4,7])
        self.assertEqual(dependencies('CARRY4','CO',1,ins),[1,2,3,4,7,8])

    def test_unknown_and_cycle(self):
        with self.assertRaisesRegex(AnalysisError,'unsupported'):
            analyze(design({'bad':cell('UNKNOWN',{'I':[3]},{'O':[4]})}))
        with self.assertRaisesRegex(AnalysisError,'cycle'):
            analyze(design({'a':lut([4],5),'b':lut([5],4)}))

    def test_cli_json_text_and_invalid_inputs(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'netlist.json'
            top = design({'start': ff(3, 4), 'logic': lut([4], 5), 'end': ff(5, 6)})
            for creator in ('Yosys fixture', 'ANANA conventional component linker v1'):
                with self.subTest(creator=creator):
                    path.write_text(json.dumps({'creator': creator, 'modules': {'component': top}}))
                    self.assertEqual(load_netlist(path, 'component'), top)
                    with contextlib.redirect_stdout(io.StringIO()) as output:
                        self.assertEqual(main([str(path), '--module', 'component', '--all-endpoints']), 0)
                    result = json.loads(output.getvalue())
                    self.assertEqual(result['input_sha256'], digest(path))
                    self.assertEqual(result['endpoint_count'], len(result['endpoints']))
                    self.assertEqual(result['rankings']['depth'][0]['top'][0]['depth'], 1)
                    with contextlib.redirect_stdout(io.StringIO()) as output:
                        self.assertEqual(main([str(path), '--module', 'component', '--text']), 0)
                    self.assertIn('not timing signoff', output.getvalue())
            for creator in ('nextpnr', 'ANANA unknown linker'):
                path.write_text(json.dumps({'creator': creator, 'modules': {'top': top}}))
                with contextlib.redirect_stderr(io.StringIO()) as error:
                    self.assertEqual(main([str(path)]), 1)
                self.assertIn('pre-placement', error.getvalue())
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main([str(path.with_name('missing.json'))]), 1)

    def test_multiple_drivers(self):
        with self.assertRaisesRegex(AnalysisError,'multiple drivers'):
            analyze(design({'a':lut([3],4),'b':lut([3],4)}))


if __name__=='__main__':
    unittest.main()
