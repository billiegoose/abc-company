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
    def test_dead_listing_ignores_only_known_non_object(self):
        from storage_reclaim import dead_store_paths
        path = '/nix/store/' + 'a'*32 + '-fpga-map-openxc7'
        self.assertEqual(dead_store_paths('/nix/store/__pycache__\n'+path+'\n'), {path})
        with self.assertRaises(ValueError):
            dead_store_paths('/nix/store/unknown')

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
        p=patch.object(r,'worktrees',return_value=[self.workspace]);p.start();self.addCleanup(p.stop)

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

    def test_pre_migration_worktree_holds_are_visible(self):
        other = self.home/'previous-worktree'
        previous = other/'tools/fpgatool/build'
        qualified = self.make('qualified', 10)
        q = previous/'qualification/basys3/q/qualification.json'
        q.parent.mkdir(parents=True)
        q.write_text(json.dumps({'build': {'manifest_location': str(qualified/'build-manifest.json')}}))
        with patch.object(r, 'worktrees', return_value=[self.workspace, other]):
            self.assertIn(qualified, r.qualification_holds(self.workspace))
            self.assertEqual(r.plan(self.workspace, now=self.now, pressure=True), [])

    def test_both_generations_in_one_checkout_preserve_holds(self):
        qualified = self.make('qualified', 10)
        previous = self.workspace/r.LEGACY_BUILD
        q = previous/'qualification/basys3/q/qualification.json'
        q.parent.mkdir(parents=True)
        q.write_text(json.dumps({'build': {'manifest_location': str(qualified/'build-manifest.json')}}))
        self.assertIn(qualified, r.qualification_holds(self.workspace))
        self.assertEqual(r.plan(self.workspace, now=self.now, pressure=True), [])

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

    def test_completed_checklist_releases_only_bulk_not_exact_artifact(self):
        from build_manifest import file_identity
        a=self.make('old',9,schema=1,failure=None)
        manifest=a/'build-manifest.json'
        published=r.read(manifest)
        q=self.workspace/r.BUILD/'qualification/basys3/q/qualification.json'
        q.parent.mkdir(parents=True)
        record={'schema':2,'target':'demo','finished_at':self.now.isoformat(),
                'build':{'status':'passed','manifest_location':str(manifest),'manifest':file_identity(manifest,a),'artifact':published['bitstream']},
                'behavioral':{'status':'passed'},'physical':{'status':'passed','tests':{'visible':{'status':'passed','observation':'actual result'}}}}
        for change in ({'schema':1},{'finished_at':None},{'target':'wrong'}):
            q.write_text(json.dumps(dict(record,**change)))
            self.assertEqual(r.plan(self.workspace,now=self.now),[])
        mismatched=dict(record,build=dict(record['build'],artifact=published['artifacts'][0]))
        q.write_text(json.dumps(mismatched));self.assertEqual(r.plan(self.workspace,now=self.now),[])
        for status in ('pending','passed'):
            record['physical']['status']=status
            q.write_text(json.dumps(record));self.assertEqual(r.plan(self.workspace,now=self.now),[a])
        original=q.read_bytes();original_manifest=manifest.read_bytes();original_bit=(a/'design.bit').read_bytes()
        r.reclaim_attempts(self.workspace,self.digest,pressure=True)
        self.assertEqual(q.read_bytes(),original)
        self.assertEqual(manifest.read_bytes(),original_manifest)
        self.assertEqual((a/'design.bit').read_bytes(),original_bit)
        self.assertTrue((a/'nix/route/reports/timing.json').is_file())
        self.assertTrue((a/'build.log').is_file())
        self.assertFalse((a/'nix/map/netlist.json').exists())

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
        with patch.object(r,'clean_retired'),patch.object(r,'guest_maintenance'),patch.object(r,'native_store_reclaim'):
            with self.assertRaisesRegex(ValueError,'actual free space remains insufficient'):r.preflight(self.workspace,self.digest,21_000_000_000)
        self.assertTrue((a/'reclamation.json').is_file())

    def test_native_gc_selection_never_expands_release(self):
        self.assertEqual(r.store_candidates(['released','live','held'],['released','held','unknown'],['held']),['released'])

    def test_completed_simulation_cache_expiry_and_recreation(self):
        base=self.workspace/'platform/fpgatool/.fpgatool/cache/hdl-sim'/('a'*24)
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



    def test_admitted_preflight_reclaims_project_before_denial(self):
        from unittest.mock import Mock
        self.make('a');measured=[40_000_000_000]
        def recover(*args,**kwargs):measured[0]=43_000_000_000;return {'recovered':True}
        with patch.object(r,'free',side_effect=lambda:measured[0]),patch.object(r,'clean_retired',return_value={}) as retired,patch.object(r,'guest_maintenance',side_effect=recover) as guest,patch.object(r,'native_store_reclaim') as native:
            r.preflight(self.workspace,self.digest,21_000_000_000)
        retired.assert_called_once();guest.assert_called_once();native.assert_not_called()

    def test_complete_container_log_export_and_oversize(self):
        import subprocess,sys
        original=subprocess.Popen
        path=self.home/'complete.log'
        def process(args,**kwargs):
            self.assertEqual(args,['podman','logs','abc'])
            return original([sys.executable,'-c','import sys; sys.stdout.buffer.write(b"early\\n"+b"x\\n"*2000)'],**kwargs)
        with patch.object(r.subprocess,'Popen',side_effect=process):
            r.export_container_log('abc',path,limit=10000)
            self.assertTrue(path.read_bytes().startswith(b'early\n'));self.assertGreater(len(path.read_bytes().splitlines()),1000)
            with self.assertRaisesRegex(ValueError,'exceeds'):r.export_container_log('abc',self.home/'large.log',limit=100)
        def stalled(args,**kwargs):return original([sys.executable,'-c','import time; time.sleep(30)'],**kwargs)
        with patch.object(r.subprocess,'Popen',side_effect=stalled):
            with self.assertRaisesRegex(ValueError,'timed out'):r.export_container_log('abc',self.home/'stalled.log',seconds=.05)

    def test_vivado_generated_checkpoints_and_openxc7_frames(self):
        a=self.make('a',options={'backend':'fpgatool-vivado'})
        manifest=a/'build-manifest.json';record=r.read(manifest)
        for name in ('synth.dcp','placed.dcp','pipelinec/top/top_abcdef.dcp','nix/pack/top.frames','timing.rpt','external.dcp','vivado-inputs/hdl-0001.vhd'):
            p=a/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(name)
            record['artifacts'].append({'path':name,'bytes':p.stat().st_size,'sha256':r.sha(p)})
        manifest.write_text(json.dumps(record));receipt=r.compact(a)
        self.assertEqual(receipt['schema'],3)
        for name in ('synth.dcp','placed.dcp','pipelinec/top/top_abcdef.dcp','nix/pack/top.frames'):self.assertFalse((a/name).exists())
        for name in ('timing.rpt','external.dcp','vivado-inputs/hdl-0001.vhd','design.bit'):self.assertTrue((a/name).is_file())

    def test_zero_bulk_does_not_claim_reclamation(self):
        a=self.make('a');m=a/'build-manifest.json';record=r.read(m);record['artifacts']=[row for row in record['artifacts'] if not r.bulk(row['path'])];m.write_text(json.dumps(record))
        self.assertEqual(r.plan(self.workspace,pressure=True),[])
        with self.assertRaisesRegex(ValueError,'no classified'):r.compact(a)
        self.assertFalse((a/'reclamation.json').exists())




    def test_failed_qualification_no_longer_holds_generated_tree(self):
        a=self.make('old',9);q=self.workspace/r.BUILD/'qualification/basys3/q/qualification.json';q.parent.mkdir(parents=True)
        record={'finished_at':self.now.isoformat(),'build':{'manifest_location':str(a/'build-manifest.json')},'behavioral':{'status':'failed'},'physical':{'status':'pending','tests':{}}}
        q.write_text(json.dumps(record));self.assertEqual(r.plan(self.workspace,now=self.now),[a])
        r.compact(a);self.assertTrue(q.is_file());self.assertTrue((a/'design.bit').is_file())


    def test_maintenance_transition_remeasures_and_updates_owner_identity(self):
        backing=self.home/'guest.raw';backing.write_bytes(b'x'*4096)
        old={'workspace':str(self.workspace),'decision':'maintenance-only','peak_bytes':21_000_000_000,'additional_retained_bytes':1_000_000,'protected_bytes':0,'retained_and_cache_bytes':1_000_000,'accounting_complete':True,'podman_includes_guest_nix':True,'podman_backing_path':str(backing)}
        self.owner.write_text(json.dumps(old));digest=r.sha(self.owner);available=[40_000_000_000]
        def recover(*args,**kwargs):available[0]=44_000_000_000;return []
        with patch.object(r,'free',side_effect=lambda:available[0]),patch.object(r,'preflight',side_effect=recover),patch('podman_host.podman_storage',return_value=(None,backing)):
            new=r.admit(self.workspace,digest,21_000_000_000)
        self.assertNotEqual(new,digest);self.assertEqual(r.sha(self.owner),new);record=r.read(self.owner);self.assertEqual(record['host_available_bytes'],44_000_000_000);self.assertEqual(record['decision'],'admitted')
        self.assertEqual(sp.build_reservation(self.workspace,new).peak_bytes,21_000_000_000)



    def test_legacy_raster_generated_classification(self):
        record={'options':{'backend':'raster-openxc7'}}
        for name in ('pipelinec/top/fixed-coarse.il','pipelinec/top/fixed-route-input-unbuffered.json','pipelinec/top/fixed-60-routed.json','pipelinec/top/fixed-60.frames','pipelinec/foo/foo_12345678.json'):
            self.assertTrue(r.producer_bulk_v3(record,name),name)
        for name in ('pipelinec/top/fixed-60-timing.json','pipelinec/top/fixed-coarse.log','pipelinec/top/top.bit','pipelinec/foo/foo_12345678.vhd'):
            self.assertFalse(r.producer_bulk_v3(record,name),name)


    def test_healthy_preflight_runs_expired_retired_and_native_releases(self):
        output='/nix/store/'+'a'*32+'-expired'
        with patch.object(r,'reclaim_attempts',return_value=[]),patch.object(r,'clean_retired',return_value={}) as retired,patch.object(r,'reproducible_stage_outputs',return_value={output}),patch.object(r,'native_store_reclaim',return_value={}) as native:
            r.preflight(self.workspace,self.digest,1000000)
        retired.assert_called_once_with(self.workspace,self.digest,pressure=False)
        native.assert_called_once_with(self.workspace,self.digest,pressure=False)


    def test_healthy_preflight_denies_native_deletion_for_unknown_inventory(self):
        with patch.object(r,'reclaim_attempts',return_value=[]),patch.object(r,'clean_retired',return_value={}),patch.object(r,'reproducible_stage_outputs',side_effect=ValueError('inventory unavailable')),patch.object(r,'native_store_reclaim') as native:
            result=r.preflight(self.workspace,self.digest,1000000)
        self.assertEqual(result[-1],{'status':'held','reason':'inventory unavailable'});native.assert_not_called()


class ReproducibleCacheTests(unittest.TestCase):
    def test_committed_stage_outputs_are_cache_without_retirement_receipts(self):
        with tempfile.TemporaryDirectory() as tmp:
            workspace=Path(tmp).resolve()
            build=workspace/r.BUILD/'basys3'
            output='/nix/store/'+'a'*32+'-generated-route'
            source='/nix/store/'+'b'*32+'-source'
            for name,dirty,status in [('clean',False,'succeeded'),('dirty',True,'succeeded'),('active',False,'running')]:
                directory=build/name;directory.mkdir(parents=True)
                row={'source':{'commit':'a'*40,'dirty':dirty},'status':status,'nix':{'graph':{'source':{'output':source},'route':{'output':output if name=='clean' else '/nix/store/'+'c'*32+'-'+name}}}}
                (directory/'build-manifest.json').write_text(json.dumps(row))
            with patch.object(r,'worktrees',return_value=[workspace]), patch.object(r.subprocess,'run'):
                self.assertEqual(r.reproducible_stage_outputs(workspace),{output})
            self.assertEqual(r.store_candidates({output},{output,source},set()),[output])
            self.assertEqual(r.store_candidates({output},set(),set()),[])


if __name__=='__main__':unittest.main()
