"""Endpoint-correlation regressions: never improve a rank by guessing a pin."""
from collections import defaultdict
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from netlist_analysis import analyze, dependencies, load_netlist, AnalysisError
from netlist_corpus import match_endpoint, evaluate, aggregate, cases_under
from test_netlist_analysis import cell, design, ff, lut


def path(name, port, net):
    return {'from':'posedge clk','to':'posedge clk','path':[{'type':'routing','net':net,'delay':7.0,'to':{'cell':name,'port':port}},{'type':'setup','delay':0.1,'to':{'cell':name,'port':port}}]}


class CorpusTests(unittest.TestCase):
    def setUp(self):
        self.top = design({'start':ff(3,4),'logic':lut([4],5),'end':cell('FDRE',{'D':[5],'C':[2],'CE':[4],'R':[3]},{'Q':[6]}),'peer':ff(5,7)})
        self.top['netnames'] = {'clk':{'bits':[2]},'data':{'bits':[5]},'reset':{'bits':[3]},'other':{'bits':[4]}}
        self.result,_ = analyze(self.top)
        self.index=defaultdict(list)
        for r in self.result['endpoints']:
            self.index[r['cell']].append(r)

    def test_ties_and_unique_nets(self):
        a=next(r for r in self.index['end'] if r['port']=='D')
        b=next(r for r in self.index['peer'] if r['port']=='D')
        self.assertEqual((a['depth_rank'],a['depth_rank_end']),(1,2))
        self.assertEqual((a['depth_net_rank'],a['depth_net_rank_end']),(1,1))
        self.assertEqual(a['depth_net_rank'],b['depth_net_rank'])

    def test_direct_and_renamed(self):
        for p,n,method in [('D','data','direct-port-and-net'),('SR','reset','cell-and-exact-net-alias')]:
            r,m=match_endpoint(self.top,self.index,path('end',p,n))
            self.assertEqual(m,method)
            self.assertEqual(r['port'],'R' if p=='SR' else p)

    def test_conflict_and_missing(self):
        self.assertEqual(match_endpoint(self.top,self.index,path('end','D','reset')),(None,'direct-port-net-conflict'))
        self.assertEqual(match_endpoint(self.top,self.index,path('end','SR','unknown')),(None,'missing-net-alias'))

    def test_failed_clock_and_unmatched_count(self):
        report={'fmax':{'clk':{'achieved':80,'constraint':100}},'critical_paths':[path('end','D','data'),path('missing','D','data')]}
        rows=evaluate(self.top,self.result,report)
        self.assertTrue(rows[0]['setup_failed'])
        self.assertTrue(rows[0]['clock_alias_verified'])
        stats=aggregate([{'paths':rows}])
        self.assertEqual((stats['failing_clock_paths'],stats['matched'],stats['unmatched']),(2,1,1))

    def test_discovery_current_and_historical_layouts(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            pairs = [('out/validation/probe/top.json', 'out/validation/probe/top-timing.json', 'historical')]
            for layout in ('platform', 'tools'):
                prefix = f'{layout}/fpgatool/build/basys3'
                pairs += [(f'{prefix}/legacy/pipelinec/top/top.json', f'{prefix}/legacy/pipelinec/top/timing.json', 'recent'),
                          (f'{prefix}/named/nix/map/netlist.json', f'{prefix}/named/nix/route/reports/timing.json', 'nix')]
            for net, timing, group in pairs:
                for name in (net, timing):
                    file = root / name
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.touch()
            orphan = root / 'platform/fpgatool/build/basys3/orphan/nix/map/netlist.json'
            orphan.parent.mkdir(parents=True)
            orphan.touch()
            routed = root / 'platform/fpgatool/build/basys3/named/nix/route/routed.json'
            routed.touch()
            actual = {(str(n.relative_to(root)), str(t.relative_to(root)), g) for n, t, g in cases_under(root)}
            self.assertEqual(actual, set(pairs))

    def test_vector_address_dependencies(self):
        self.assertEqual(dependencies('SRLC32E','Q',0,{'A':[1,2,3,4,5],'D':[6]}),[1,2,3,4,5])
        self.assertEqual(dependencies('RAM64X1D','DPO',0,{'DPRA':[1,2],'A':[3,4]}),[1,2])


if __name__=='__main__':
    unittest.main()
