from datetime import datetime, timedelta, timezone
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import storage_reclaim as r
import storage_policy as sp


class Lifecycle(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(); self.addCleanup(tmp.cleanup)
        self.home=Path(tmp.name).resolve(); self.workspace=self.home/'workspace';self.workspace.mkdir()
        self.now=datetime(2026,12,9,tzinfo=timezone.utc)
        self.free=40_000_000_000
        for target,value in [('storage_policy.Path.home',self.home),('storage_reclaim.free',self.free)]:
            p=patch(target,return_value=value);p.start();self.addCleanup(p.stop)
        self.owner=sp.capacity_lease_path()/'owner.txt';self.owner.parent.mkdir(parents=True)
        self.owner.write_text(json.dumps({'workspace':str(self.workspace),'decision':'admitted'}))
        self.digest=r.sha(self.owner)

    def make(self,name,days=0,**changes):
        directory=self.workspace/r.BUILD/'basys3'/name;directory.mkdir(parents=True)
        rows=[]
        for path in ['nix/map/netlist.json','nix/map/reports/mapping/fixed-coarse.il','nix/route/reports/timing.json','build.log','design.bit']:
            p=directory/path;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(path)
            rows.append({'path':path,'bytes':p.stat().st_size,'sha256':r.sha(p)})
        record=dict(attempt_id=name,status='succeeded',target='demo',engine='nix',recipe_sha256='abc',source={'dirty':False,'input_sha256':'abc'},qualification={'physical':'not-run'},finished_at=(self.now-timedelta(days=days)).isoformat(),artifacts=rows,bitstream=rows[-1])
        record.update(changes);(directory/'build-manifest.json').write_text(json.dumps(record));return directory

    def test_latest_per_recipe_across_revisions_and_expiry(self):
        old=self.make('old',1);new=self.make('new',0,source={'dirty':False,'input_sha256':'other'})
        stale=self.make('stale',8,target='different')
        self.assertEqual(set(r.plan(self.workspace,now=self.now,current=new)),{old,stale})
        self.assertEqual(set(r.plan(self.workspace,now=self.now,pressure=True)),{old,new,stale})

    def test_failure_dirty_physical_and_qualified_holds(self):
        failed=self.make('failed',8,status='failed',bitstream=None)
        self.make('recent-failure',1,status='failed')
        self.make('dirty',10,source={'dirty':True,'input_sha256':'abc'})
        self.make('physical',10,qualification={'physical':'passed'})
        qualified=self.make('qualified',10)
        q=self.workspace/r.BUILD/'qualification/basys3/q/qualification.json';q.parent.mkdir(parents=True);q.write_text(json.dumps({'build':{'manifest_location':str(qualified/'build-manifest.json')}}))
        self.assertEqual(r.plan(self.workspace,now=self.now,pressure=True),[failed])
        r.compact(failed)
        self.assertTrue((failed/'build.log').is_file())
        self.assertTrue((failed/'design.bit').is_file())
        self.assertTrue((failed/'nix/route/reports/timing.json').is_file())

    def test_interruption_recovers_without_crediting_logical_bytes(self):
        a=self.make('a');count=0
        def interrupted():
            nonlocal count
            count+=1
            if count==3: raise KeyboardInterrupt
        with self.assertRaises(KeyboardInterrupt):r.compact(a,check=interrupted)
        self.assertEqual(r.read(a/'reclamation.json')['status'],'pending')
        receipt=r.compact(a)
        self.assertEqual(receipt['status'],'complete');self.assertEqual(receipt['actual_host_free_delta'],0)
        self.assertFalse((a/'nix/map/netlist.json').exists())
        self.assertEqual(r.compact(a),receipt)

    def test_corrupt_output_refused(self):
        a=self.make('a');(a/'nix/map/netlist.json').write_text('tampered')
        with self.assertRaisesRegex(ValueError,'identity mismatch'):r.compact(a)
        self.assertFalse((a/'reclamation.json').exists())

    def test_ownership_and_unresolved_operation(self):
        with self.assertRaisesRegex(ValueError,'missing or changed'):r.reclaim_attempts(self.workspace,'a'*64)
        with self.assertRaisesRegex(ValueError,'matching capacity'):r.reclaim_attempts(self.home,self.digest)
        with r.ownership(self.workspace,self.digest):
            with self.assertRaises(BlockingIOError):r.reclaim_attempts(self.workspace,self.digest)
        sp.nix_execution_marker().touch()
        with self.assertRaisesRegex(ValueError,'unresolved'):r.reclaim_attempts(self.workspace,self.digest)

    def test_duplicate_retirement_preserves_canonical_and_receipt(self):
        a=self.make('a');b=self.make('b')
        def inventory(p):
            return {'build/nix/'+row['path'][4:]:dict(row,path='build/nix/'+row['path'][4:]) for row in r.read(p/'build-manifest.json')['artifacts'] if r.bulk(row['path'])}
        aa=self.home/'a';bb=self.home/'b';aa.mkdir();bb.mkdir()
        ia=inventory(a);ib=inventory(b)
        for p,rows,original in [(aa,ia,a),(bb,ib,b)]:
            for name in rows:
                dest=p/name;dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes((original/name.removeprefix('build/')).read_bytes())
        receipt=aa/'retirement.json'
        self.assertEqual(len(r.retire_duplicates(aa,bb,ia,ib,receipt)['moves']),2)
        for name,row in ib.items():r.verified_row(bb,row)
        self.assertEqual(r.retire_duplicates(aa,bb,ia,ib,receipt)['status'],'complete')

    def test_preflight_uses_measured_free(self):
        a=self.make('a')
        with self.assertRaisesRegex(ValueError,'actual free space remains insufficient'):r.preflight(self.workspace,self.digest,21_000_000_000)
        self.assertTrue((a/'reclamation.json').is_file())

    def test_native_gc_selection_never_expands_release(self):
        self.assertEqual(r.store_candidates(['released','live','held'],['released','held','unknown'],['held']),['released'])

    def test_completed_simulation_cache_expiry_and_recreation(self):
        base=self.workspace/'tools/fpgatool/.fpgatool/cache/hdl-sim'/('a'*24)
        (base/'obj').mkdir(parents=True);(base/'obj/Vtop').write_text('binary');(base/'ready').touch();(base/'build.log').write_text('diagnostics')
        self.assertEqual(r.simulation_cache_plan(self.workspace,pressure=True),[base])
        r.compact_simulation(base)
        self.assertFalse((base/'ready').exists());self.assertFalse((base/'obj').exists());self.assertTrue((base/'build.log').is_file())
        (base/'obj').mkdir();(base/'obj/Vtop').write_text('new binary');(base/'ready').touch()
        self.assertEqual(r.simulation_cache_plan(self.workspace,pressure=True),[base])
        r.compact_simulation(base);self.assertFalse((base/'obj').exists())

    def test_retired_owner_gate(self):
        from unittest.mock import Mock
        other=self.home/'other';other.mkdir()
        self.owner.write_text(json.dumps({'workspace':str(self.workspace),'decision':'maintenance-only'}))
        with patch.object(r,'worktrees',return_value=[other]),patch.object(r,'retired_worktree',side_effect=ValueError('active owner')),patch.object(r,'plan') as plan:
            result=r.clean_retired(self.workspace,r.sha(self.owner),pressure=True)
        plan.assert_not_called();self.assertEqual(result['reclaimed'],[]);self.assertIn('active owner',result['held'][0]['reason'])


if __name__=='__main__':unittest.main()
