"""Lease-bound project storage reclamation. Never credits predicted savings.

Full attempts are working caches, not the durable qualification record. Keep
manifests, original bitstreams, inputs, reports and diagnostics; remove only
recognized reproducible bulk outputs from released, clean-source attempts.
"""
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import uuid

from storage_policy import (capacity_lease_path, load_policy, read_capacity_owner,
                            require_no_unresolved_nix)

ROOT = Path(__file__).resolve().parents[2]
BUILD = Path('tools/fpgatool/build')
MARGIN = 16 * 1024**2


def sha(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def read(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'unsafe or missing record: {path}')
    return json.loads(path.read_text())


def safe(root, relative):
    relative = Path(relative)
    path = root / relative
    if relative.is_absolute() or '..' in relative.parts or path.resolve() != path:
        raise ValueError(f'unsafe reclamation path: {path}')
    return path


def free():
    return shutil.disk_usage(Path.home()).free


def guard():
    if free() < load_policy()['minimum_host_free_bytes'] + MARGIN:
        raise ValueError('insufficient actual host free space for reclamation metadata')


@contextmanager
def ownership(workspace, owner, *, maintenance=False):
    path = capacity_lease_path().with_suffix('.scratch.lock')
    with path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require_no_unresolved_nix()
        raw, digest = read_capacity_owner(owner)
        record = json.loads(raw)
        if (record.get('workspace') != str(workspace.resolve()) or
                record.get('decision') not in (('maintenance-only',) if maintenance else ('admitted', 'maintenance-only'))):
            raise ValueError('reclamation requires matching capacity ownership')
        guard()
        yield digest


def atomic(path, value):
    if path.resolve() != path.absolute():
        raise ValueError('unsafe receipt path')
    temp = path.with_name('.reclaim-'+uuid.uuid4().hex)
    try:
        with temp.open('x') as stream:
            json.dump(value, stream, indent=2, sort_keys=True)
            stream.write('\n'); stream.flush(); os.fsync(stream.fileno())
        os.replace(temp, path)
        fd = os.open(path.parent, os.O_RDONLY)
        try: os.fsync(fd)
        finally: os.close(fd)
    finally:
        temp.unlink(missing_ok=True)


def attempt_key(record):
    source = record.get('source') or {}
    if source.get('dirty') is not False or not source.get('input_sha256'):
        return None
    # The retention limit is per recipe, not per source revision or seed.
    # Source identity is still required before treating outputs as reproducible.
    if not isinstance(record.get('target'),str) or not record['target']:
        return None
    values = [record['target'],record.get('engine','legacy')]
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


def protected(workspace, directory):
    registry = load_policy()['protected_registry']
    rel = directory.relative_to(workspace)
    # Apply legacy primary-checkout names in every worktree: historical
    # qualified copies can exist at the original relative path elsewhere.
    for name in registry['protected_roots'] + registry['review_hold_roots']:
        p = Path(name)
        if rel.is_relative_to(p) or p.is_relative_to(rel):
            return True
    return False


def bulk(relative):
    # Narrow generated-stage allowlist. Never infer disposability from a file
    # extension alone. Keep stage manifests, reports, constraints, timing
    # database, generated/staged inputs, bitstreams, simulation observations.
    return bool(re.fullmatch(r'pipelinec/top/(?:top(?:_[0-9a-f]+)?\.json|routed\.json|top\.frames|top\.fasm)',relative)) or relative in ('nix/map/netlist.json','nix/route/routed.json',
                        'nix/route/top.fasm','nix/pack/packed.fasm') or bool(re.fullmatch(
        r'nix/map/reports/mapping/(?:fixed-coarse\.(?:il|json)|fixed-padded\.json|fixed-mapped\.json|unbuffered\.json)', relative))




def producer_bulk(record,relative):
    """Version 2 generated implementation classification, not extension-based GC."""
    if bulk(relative):return True
    backend=record.get('options',{}).get('backend')
    if relative=='nix/pack/top.frames':return True
    if backend=='fpgatool-vivado':
        return relative in ('synth.dcp','opt.dcp','placed.dcp','routed.dcp') or bool(re.fullmatch(r'pipelinec/top/top_[0-9a-f]+\.dcp',relative))
    if backend=='fpgatool-openxc7':
        return bool(re.fullmatch(r'pipelinec/top/(?:top(?:_[0-9a-f]+)?\.(?:il|json)|(?:fixed-coarse|fixed-padded|fixed-mapped|unbuffered)\.(?:il|json))',relative))
    return False


def compact_rows(record,version=3):
    return [row for row in record['artifacts'] if (bulk(row['path']) if version==1 else producer_bulk(record,row['path']) if version==2 else producer_bulk_v3(record,row['path']))]


def producer_bulk_v3(record,relative):
    if producer_bulk(record,relative):return True
    backend=record.get('options',{}).get('backend')
    if backend in ('raster-openxc7','fpgatool-openxc7'):
        if re.fullmatch(r'pipelinec/top/(?:fixed-(?:coarse|padded|mapped|route-input|route-input-unbuffered)\.(?:json|il)|fixed-[0-9]+(?:-routed\.json|\.(?:fasm|frames)))',relative):return True
        # PipelineC per-module synthesis output, not HDL, inputs or reports.
        if re.fullmatch(r'pipelinec/(?:[A-Za-z0-9_.-]+/)+[A-Za-z0-9_]+_[0-9a-f]{8}\.(?:json|il)',relative):return True
    return False

def completed_checklist(record, manifest):
    """A completed schema-2 software result needs the published artifact, not bulk replay."""
    if (type(record.get('schema')) is not int or record['schema'] != 2 or
            not record.get('finished_at') or record.get('build', {}).get('status') != 'passed' or
            record.get('behavioral', {}).get('status') not in ('passed', 'not-applicable')):
        return False
    try:
        build = record['build']
        published = read(manifest)
        identity = build['manifest']
        return (manifest.name == 'build-manifest.json' and manifest.resolve() == manifest.absolute() and
                identity == {'path': manifest.name, 'bytes': manifest.stat().st_size, 'sha256': sha(manifest)} and
                published.get('schema') == 1 and published.get('status') == 'succeeded' and
                published.get('failure') is None and published.get('finished_at') and
                published.get('attempt_id') == manifest.parent.name and published.get('target') == record['target'] and
                published.get('bitstream') == build['artifact'] and build['artifact'] in published['artifacts'])
    except (OSError, ValueError, KeyError, TypeError):
        # Unrecognized or inconsistent evidence remains held.
        return False


def local_qualification_holds(workspace):
    """Hold live consumers and historical replay records, not completed checklists.

    Ordinary compaction retains the manifest, bitstream and reports. Explicit
    protected registrations and all existing producer safeguards still apply.
    """
    held=set()
    for path in (workspace/BUILD/'qualification').glob('*/**/qualification.json'):
        record=read(path);build=record.get('build',{});behavior=record.get('behavioral',{})
        location=build.get('manifest_location')
        if location:
            p=Path(location)
            if not p.is_absolute():p=workspace/p
            terminal_failure=(record.get('finished_at') and behavior.get('status')=='failed' and record.get('physical',{}).get('status') in ('pending','not-applicable') and not any(row.get('status')=='passed' for row in record.get('physical',{}).get('tests',{}).values()))
            if not terminal_failure and not completed_checklist(record,p):held.add(p.resolve().parent)
    return held


def qualification_holds(workspace):
    """All registered worktrees share qualification consumers.

    A reference may point to another checkout. Never infer that an absent
    local consumer makes a build disposable. Git inventory failure is fatal.
    """
    held=set()
    for other in worktrees(workspace):
        if not other.is_dir() or other.resolve()!=other:raise ValueError('unavailable registered qualification workspace')
        held.update(local_qualification_holds(other))
    return held

def plan(workspace, *, current=None, now=None, pressure=False):
    now = now or datetime.now(timezone.utc)
    policy = load_policy()
    groups = {}; selected = []
    held = qualification_holds(workspace)
    base = workspace / BUILD
    if base.resolve() != base:
        raise ValueError('unsafe build tree')
    for manifest in sorted(base.glob('basys3/*/build-manifest.json')):
        directory = manifest.parent
        if directory == current or directory in held or protected(workspace, directory): continue
        if directory.resolve() != directory: continue
        record = read(manifest)
        if record.get('attempt_id') != directory.name or record.get('status') not in ('succeeded','failed'): continue
        if record.get('qualification', {}).get('physical') != 'not-run': continue
        if record.get('engine','legacy') not in ('nix','legacy'): continue
        key = attempt_key(record)
        if not key or not compact_rows(record): continue
        finished = datetime.fromisoformat(record['finished_at'])
        if finished.tzinfo is None: raise ValueError('attempt timestamp lacks timezone')
        if (directory/'reclamation.json').exists() or (directory/'reclamation.json').is_symlink():
            # Interrupted compaction resumes the exact recorded plan.
            receipt = read(directory/'reclamation.json')
            if receipt['status'] == 'pending': selected.append(directory)
            continue
        if record['status'] == 'failed':
            if now-finished >= timedelta(days=policy['failed_attempt_max_full_age_days']):
                selected.append(directory)
            continue
        groups.setdefault(key, []).append((finished, directory))
    # Current is excluded from deletion but must participate in grouping.
    if current is not None and (current/'build-manifest.json').is_file():
        record = read(current/'build-manifest.json'); key = attempt_key(record)
        if key and record.get('status') == 'succeeded':
            groups.setdefault(key, []).append((datetime.fromisoformat(record['finished_at']), current))
    for rows in groups.values():
        for i, (finished, directory) in enumerate(sorted(rows, key=lambda row:(row[1]==current,row[0],row[1]),reverse=True)):
            if directory == current: continue
            if pressure or i >= policy['ordinary_success_max_full_attempts_per_recipe'] or now-finished >= timedelta(days=policy['ordinary_success_max_age_days']):
                selected.append(directory)
    return sorted(set(selected))


def verified_row(directory, row):
    path = safe(directory, row['path'])
    if not path.is_file() or path.stat().st_size != row['bytes'] or sha(path) != row['sha256']:
        raise ValueError(f'artifact identity mismatch: {path}')
    return path


def compact(directory, *, check=lambda: None):
    manifest = directory/'build-manifest.json'; record = read(manifest)
    if record.get('status') not in ('succeeded','failed') or not attempt_key(record):
        raise ValueError('not a reproducible terminal attempt')
    if record.get('qualification', {}).get('physical') != 'not-run':
        raise ValueError('physical evidence is not ordinary cache')
    if record.get('artifact_inventory_error'):
        raise ValueError('incomplete artifact inventory')
    receipt = directory/'reclamation.json'
    version=read(receipt).get('schema') if receipt.exists() else 3
    if version not in (1,2,3):raise ValueError('unknown reclamation receipt version')
    rows=compact_rows(record,version)
    if not rows:raise ValueError('no classified generated artifacts; attempt remains held')
    identity = sha(manifest)
    if receipt.exists() or receipt.is_symlink():
        prior = read(receipt)
        if prior['manifest_sha256'] != identity or prior['removed'] != rows:
            raise ValueError('reclamation receipt differs from original manifest')
        for row in record['artifacts']:
            if row not in rows:verified_row(directory,row)
        if record.get('bitstream'):verified_row(directory,record['bitstream'])
        if prior['status'] == 'complete': return prior
        if prior['status'] != 'pending': raise ValueError('invalid reclamation state')
    else:
        for row in record['artifacts']: verified_row(directory, row)
        if record.get('bitstream'): verified_row(directory, record['bitstream'])
        prior = {'schema':version,'status':'pending','manifest_sha256':identity,'removed':rows,
                 'host_available_before':free(),'reason':'released reproducible implementation cache'}
        check(); guard(); atomic(receipt, prior)
    for row in rows:
        check(); guard()
        path = safe(directory, row['path'])
        if path.exists(): verified_row(directory,row).unlink()
    prior.update(status='complete',host_available_after=free())
    prior['actual_host_free_delta'] = prior['host_available_after']-prior['host_available_before']
    check(); atomic(receipt,prior)
    return prior


def reclaim_attempts(workspace, owner, *, current=None, pressure=False):
    with ownership(workspace, owner) as digest:
        check=lambda:read_capacity_owner(digest)
        def check_build(p):
            check()
            if p in qualification_holds(workspace):raise ValueError('qualification consumer holds implementation')
        result=[compact(p,check=lambda:check_build(p)) for p in plan(workspace,current=current,pressure=pressure)]
        result.extend(compact_simulation(p,check=check) for p in simulation_cache_plan(workspace,pressure=pressure))
        return result


def completion(workspace, owner, directory):
    if owner is not None:
        reclaim_attempts(workspace.resolve(), owner, current=directory)



def verified_inventory(root, digest):
    inventory = root/'inventory.json'
    if root.resolve() != root or sha(inventory) != digest:
        raise ValueError(f'protected inventory identity differs: {root}')
    rows = read(inventory)['files']
    index = {row['path']: row for row in rows}
    if len(index) != len(rows):
        raise ValueError('duplicate inventory entries')
    return index



def verify_raster61():
    """Verify both historical inventories, resolving retired bytes in place."""
    shared=Path.home()/'.local/share/abc-company/fpga/evidence/nix'
    old=shared/'raster-runtime-61-0995556';new=shared/'raster-runtime-61-e9393b9'
    old_rows=verified_inventory(old,'7f393535893f2b37a5384b080d5af3fd06741047198634fbd4e28e18fb1c15c2')
    new_rows=verified_inventory(new,'de1350a06df12835f5e256a83ab911926c7024bbebf0490298082948c0b102f1')
    for row in new_rows.values():verified_row(new,row)
    receipt=read(old/'retired-bulk.json')
    if (receipt.get('status')!='complete' or receipt.get('schema')!=1 or receipt.get('source')!=str(old) or receipt.get('canonical')!=str(new)):
        raise ValueError('invalid historical relocation receipt')
    moved={}
    for move in receipt['moves']:
        row=move['source'];name=row['path'];dest=new_rows[move['canonical_path']]
        if name in moved or old_rows.get(name)!=row or (row['bytes'],row['sha256'])!=(dest['bytes'],dest['sha256']):
            raise ValueError('historical relocation identity differs')
        if safe(old,name).exists():raise ValueError('retired historical path reappeared')
        moved[name]=dest
    for name,row in old_rows.items():
        if name in moved:verified_row(new,moved[name])
        else:verified_row(old,row)
    return {'status':'verified','canonical_files':len(new_rows),'historical_files':len(old_rows),'relocated_files':len(moved),'canonical':str(new),'historical':str(old)}

def retire_duplicates(source, canonical, source_rows, canonical_rows, receipt, *, check=lambda: None):
    """Retire exact redundant files, keeping original inventory and provenance.

    A durable per-file relocation map precedes any removal. Replaying after
    interruption revalidates the canonical bytes and exact plan. No source
    outside the verified inventory is touched, and no new bulk copy is made.
    """
    if source == canonical or source.is_relative_to(canonical) or canonical.is_relative_to(source):
        raise ValueError('overlapping retirement roots')
    if source.resolve() != source or canonical.resolve() != canonical:
        raise ValueError('unsafe retirement root')
    by_identity = {}
    for name, row in sorted(canonical_rows.items()):
        by_identity.setdefault((row['bytes'], row['sha256']), name)
    moves = []
    for name, row in sorted(source_rows.items()):
        # Only bulky, known implementation outputs; leave bitstreams,
        # manifests, stage inputs, logs and physical observations in place.
        relative = name.split('/nix/', 1)
        if len(relative) != 2 or not bulk('nix/'+relative[1]):
            continue
        dest = by_identity.get((row['bytes'], row['sha256']))
        if dest is None: continue
        moves.append({'source':row, 'canonical_path':dest})
    identity = {'schema':1, 'source':str(source), 'canonical':str(canonical), 'moves':moves}
    if receipt.exists() or receipt.is_symlink():
        state = read(receipt)
        if any(state.get(k) != v for k,v in identity.items()) or state.get('status') not in ('pending','complete'):
            raise ValueError('retirement receipt differs from verified plan')
    else:
        for move in moves:
            verified_row(source, move['source'])
            verified_row(canonical, canonical_rows[move['canonical_path']])
        state = dict(identity, status='pending', host_available_before=free())
        check(); guard(); atomic(receipt,state)
    if state['status'] == 'complete':
        for move in moves:
            # A previous canonical archive may itself have been retired to
            # another verified copy. Never resume a completed deletion.
            if safe(source,move['source']['path']).exists():
                raise ValueError('retired source reappeared')
        return state
    for move in moves:
        check(); guard()
        verified_row(canonical, canonical_rows[move['canonical_path']])
        path = safe(source, move['source']['path'])
        if path.exists():
            verified_row(source,move['source']).unlink()
    state.update(status='complete',host_available_after=free())
    state['actual_host_free_delta'] = state['host_available_after']-state['host_available_before']
    check(); atomic(receipt,state)
    return state


def retired_worktree(workspace):
    """Require committed source, merged HEAD and a terminal Yardmaster owner."""
    import sqlite3
    database = Path.home()/'.yardmaster/yardmaster.sqlite'
    with sqlite3.connect(database.as_uri()+'?mode=ro', uri=True) as db:
        rows = db.execute("select t.stage,t.last_thread_status,t.id from tasks t join boards b on t.board_id=b.id where b.slug='abc-company' and t.worktree_path=?",(str(workspace),)).fetchall()
        if len(rows)!=1 or rows[0][:2]!=('done','completed'):
            raise ValueError(f'worktree not released by completed task: {workspace}')
        if db.execute("select 1 from runs where task_id=? and finished_at is null",(rows[0][2],)).fetchone():
            raise ValueError('worktree has unfinished Yardmaster run')
    def git(*args):
        return subprocess.check_output(['git','-C',str(workspace),*args],text=True,timeout=20)
    if git('status','--porcelain','--untracked-files=all').strip():
        raise ValueError('retired worktree has uncommitted source')
    git('merge-base','--is-ancestor','HEAD','main')



def worktrees(workspace):
    listed = subprocess.check_output(['git','-C',str(workspace),'worktree','list','--porcelain'],text=True,timeout=30)
    return [Path(line[9:]) for line in listed.splitlines() if line.startswith('worktree ')]



def simulation_cache_plan(workspace, *, now=None, pressure=False):
    """Only completed, content-addressed HDL compiler caches are disposable.

    Simulation outputs and observations under build/ are not compiler caches.
    Keep their logs, frames, inputs and qualification records untouched.
    """
    now=now or datetime.now(timezone.utc)
    base=workspace/'tools/fpgatool/.fpgatool/cache/hdl-sim'
    if base.resolve()!=base: raise ValueError('unsafe simulation cache root')
    result=[]
    for directory in sorted(base.glob('*')):
        if directory.resolve()!=directory or not directory.is_dir() or not re.fullmatch(r'[0-9a-f]{24}',directory.name):continue
        ready=directory/'ready'; obj=directory/'obj'; receipt=directory/'reclamation.json'
        if receipt.is_file() and not receipt.is_symlink() and read(receipt).get('status')=='pending':
            result.append(directory);continue
        if not ready.is_file() or ready.is_symlink() or not obj.is_dir() or obj.is_symlink():continue
        if not (obj/'Vtop').is_file() or (obj/'Vtop').is_symlink():continue
        if protected(workspace,directory):continue
        age=now-datetime.fromtimestamp(ready.stat().st_mtime,timezone.utc)
        if pressure or age>=timedelta(days=load_policy()['ordinary_success_max_age_days']):result.append(directory)
    return result


def compact_simulation(directory, *, check=lambda:None):
    """Invalidate ready before deleting generated compiler objects; retain logs."""
    receipt=directory/'reclamation.json'; obj=safe(directory,'obj'); ready=safe(directory,'ready')
    if receipt.exists() or receipt.is_symlink():
        record=read(receipt)
        if record.get('schema')!=1 or record.get('kind')!='hdl-compiler-cache' or record.get('cache')!=directory.name or record.get('status') not in ('pending','complete'):
            raise ValueError('invalid simulation retirement receipt')
        if record['status']=='complete':
            if not ready.exists():return record
            # A later cache realization can reuse the same content key.
            # Replace the old receipt only once the new cache is complete.
            if not (obj/'Vtop').is_file():raise ValueError('incomplete regenerated cache')
            record={'schema':1,'kind':'hdl-compiler-cache','cache':directory.name,'status':'pending','host_available_before':free()}
            check();guard();atomic(receipt,record)
    else:
        if not ready.is_file() or not (obj/'Vtop').is_file():raise ValueError('simulation cache is not complete')
        record={'schema':1,'kind':'hdl-compiler-cache','cache':directory.name,'status':'pending','host_available_before':free()}
        check();guard();atomic(receipt,record)
    if obj.exists():
        # Compiler output may contain symlinks; never traverse or delete them
        # as part of a broad directory removal.
        if any(p.is_symlink() for p in obj.rglob('*')):raise ValueError('unrecognized symlink in simulation cache')
    check();guard();ready.unlink(missing_ok=True)
    if obj.exists():shutil.rmtree(obj)
    record.update(status='complete',host_available_after=free())
    record['actual_host_free_delta']=record['host_available_after']-record['host_available_before']
    check();atomic(receipt,record);return record

def clean_retired(workspace, owner, *, pressure=False):
    results=[]; skipped=[]
    with ownership(workspace,owner):
        for other in worktrees(workspace):
            if other==workspace: continue
            try: retired_worktree(other)
            except (ValueError,OSError,subprocess.SubprocessError) as exc:
                skipped.append({'workspace':str(other),'reason':str(exc)});continue
            for directory in plan(other,pressure=pressure):
                # A historical evidence retirement is not an ordinary cache.
                if any(p.is_file() for p in (directory/'reclamation.json',)):
                    state=read(directory/'reclamation.json')
                    if state.get('status')=='complete':continue
                def check():
                    read_capacity_owner(owner);retired_worktree(other)
                    if directory in qualification_holds(workspace):raise ValueError('qualification consumer holds implementation')
                try:
                    result=compact(directory,check=check)
                except ValueError as exc:
                    skipped.append({'path':str(directory),'reason':str(exc)});continue
                results.append({'path':str(directory),'receipt':result})
            for directory in simulation_cache_plan(other,pressure=pressure):
                def check():
                    read_capacity_owner(owner);retired_worktree(other)
                try: result=compact_simulation(directory,check=check)
                except ValueError as exc:
                    skipped.append({'path':str(directory),'reason':str(exc)});continue
                results.append({'path':str(directory),'receipt':result})
    return {'reclaimed':results,'held':skipped}

def retire_raster61(workspace, owner):
    """One-time retirement of verified #61 redundant bulk implementation data."""
    shared = Path.home()/'.local/share/abc-company/fpga/evidence/nix'
    old = shared/'raster-runtime-61-0995556'
    new = shared/'raster-runtime-61-e9393b9'
    retired = Path(read(old/'inventory.json')['source_workspace'])
    with ownership(workspace, owner, maintenance=True):
        retired_worktree(retired)
        old_rows = verified_inventory(old,'7f393535893f2b37a5384b080d5af3fd06741047198634fbd4e28e18fb1c15c2')
        new_rows = verified_inventory(new,'de1350a06df12835f5e256a83ab911926c7024bbebf0490298082948c0b102f1')
        # Verify all canonical evidence, not only the selected bulk files.
        for row in new_rows.values(): verified_row(new,row)
        check = lambda: (read_capacity_owner(owner),retired_worktree(retired))
        local = retired/'tools/fpgatool'
        # Remove original worktree duplicates first; older protected copy is
        # still intact. Then retire duplicate bulk data in the older archive.
        first = retire_duplicates(local,new,new_rows,new_rows,new/'retired-worktree.json',check=check)
        second = retire_duplicates(local,old,old_rows,old_rows,old/'retired-worktree.json',check=check)
        third = retire_duplicates(old,new,old_rows,new_rows,old/'retired-bulk.json',check=check)
        extra = local/'build/basys3/raster_engine_runtime_20261209_062237_b24c6470119149298b0a4e3483273f47'
        extra_record = read(extra/'build-manifest.json')
        if extra_record['status'] != 'succeeded' or not attempt_key(extra_record):
            raise ValueError('extra raster attempt is not a reproducible success')
        verified_row(extra,extra_record['bitstream'])
        extra_rows = {str(extra.relative_to(local)/row['path']): dict(row,path=str(extra.relative_to(local)/row['path'])) for row in extra_record['artifacts']}
        fourth = retire_duplicates(local,new,extra_rows,new_rows,new/'retired-extra-worktree.json',check=check)
        return [first,second,third,fourth]


def export_container_log(cid,log,*,limit=MARGIN//2,seconds=15):
    """Capture complete logs with byte/time limits; no receipt on failure."""
    with log.open('xb') as out:
        import selectors,time
        proc = subprocess.Popen(['podman','logs',cid],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        try:
            deadline=time.monotonic()+seconds; total=0
            with selectors.DefaultSelector() as selector:
                selector.register(proc.stdout,selectors.EVENT_READ)
                while True:
                    remaining=deadline-time.monotonic()
                    if remaining<=0 or not selector.select(remaining):raise ValueError('container log collection timed out')
                    data=os.read(proc.stdout.fileno(),65536)
                    if not data:break
                    total+=len(data)
                    if total>limit:raise ValueError('container log exceeds compact diagnostic bound')
                    out.write(data)
            if proc.wait(timeout=max(0.1,deadline-time.monotonic())):raise ValueError('container log collection failed')
            out.flush();os.fsync(out.fileno())
        finally:
            if proc.poll() is None:proc.kill();proc.wait()
            proc.stdout.close()


def guest_maintenance(workspace, owner):
    """Reclaim exited project containers, then propagate guest free blocks.

    Never prune images, volumes, unknown containers, or arbitrary store paths.
    Exit diagnostics are preserved before removing the writable layer.
    """
    from nix_execution import verify_machine_connection, podman_json, machine
    from vivado_backend import podman_storage
    with ownership(workspace,owner):
        verify_machine_connection()
        if podman_json('ps','--format','json'):
            raise ValueError('running containers prevent storage maintenance')
        _,backing = podman_storage()
        if backing.stat().st_dev != Path.home().stat().st_dev:
            raise ValueError('backing is not on the measured host volume')
        before = free(); allocated_before = backing.stat().st_blocks*512
        audit = capacity_lease_path().parent/'reclamation'
        audit.mkdir(exist_ok=True)
        receipt = audit/('guest-'+uuid.uuid4().hex+'.json')
        result = {'schema':1,'status':'pending','host_available_before':before,'backing_before':allocated_before,'removed_containers':[]}
        atomic(receipt,result)
        rows = podman_json('ps','-a','--format','json')
        for row in rows:
            names = row.get('Names') or []
            if len(names)!=1 or not re.fullmatch(r'fpgatool-[a-zA-Z0-9_.-]+',names[0]) or row.get('State')!='exited': continue
            cid = row.get('Id') or row.get('ID')
            if not isinstance(cid,str) or not re.fullmatch(r'[0-9a-f]{12,64}',cid): continue
            info = podman_json('inspect',cid)
            if len(info)!=1 or info[0]['State']['Status']!='exited': continue
            # The old standalone fpgatool checkout also used this prefix.
            # Only containers explicitly mounted from this project qualify.
            mounts = info[0].get('Mounts',[])
            paths = [Path(m['Source']) for m in mounts if m.get('Type')=='bind']
            if not any(p==workspace or p.is_relative_to(workspace) for p in paths): continue
            guard(); read_capacity_owner(owner)
            log = audit/(cid+'-'+uuid.uuid4().hex+'.log')
            try:export_container_log(cid,log)
            except (ValueError,OSError,subprocess.SubprocessError) as exc:
                result.setdefault('held_containers',[]).append({'id':cid,'reason':str(exc),'partial_log':str(log)})
                atomic(receipt,result);continue
            result['removed_containers'].append({'id':cid,'inspect':info[0],'log_path':str(log),'log_sha256':sha(log),'status':'pending'})
            atomic(receipt,result)
            subprocess.run(['podman','rm',cid],check=True,timeout=30)
            result['removed_containers'][-1]['status']='removed';atomic(receipt,result)
        if podman_json('ps','--format','json'):
            raise ValueError('guest writer appeared during maintenance')
        guard();read_capacity_owner(owner)
        machine('sync',timeout=60)
        result['trim_output']=machine('sudo','-n','fstrim','-v','/var',capture_output=True,timeout=120).stdout
        machine('sync',timeout=60)
        result.update(status='complete',host_available_after=free(),backing_after=backing.stat().st_blocks*512)
        result['actual_host_free_delta']=result['host_available_after']-before
        atomic(receipt,result)
        return result



def historical_release(root):
    """Verify the canonical archive independently of its original checkout."""
    from nix_execution import store_path
    archive=root/'raster-runtime-61-e9393b9'
    if not archive.exists():return {},set()
    rows=verified_inventory(archive,'de1350a06df12835f5e256a83ab911926c7024bbebf0490298082948c0b102f1')
    for row in rows.values():verified_row(archive,row)
    inv=read(archive/'inventory.json')
    original=Path(inv['original_build_manifest']);relative=original.relative_to(Path(inv['source_workspace'])/'tools/fpgatool')
    graph=read(safe(archive,relative))['nix']['graph']
    outputs={store_path(graph[stage]['output']) for stage in ('elaborate','map','route','accept','pack')}
    # Only individually attested manifest paths may release these outputs.
    released={str(original):outputs}
    for name in ('retired-worktree.json','retired-extra-worktree.json'):
        receipt=read(archive/name)
        if receipt['status']!='complete' or receipt['canonical']!=str(archive) or receipt['source']!=str(Path(inv['source_workspace'])/'tools/fpgatool'):
            raise ValueError('invalid historical worktree retirement')
        for move in receipt['moves']:
            src=move['source'];dest=rows[move['canonical_path']]
            if (src['sha256'],src['bytes'])!=(dest['sha256'],dest['bytes']):raise ValueError('historical release mismatch')
    return released,outputs


def closure_holds(directory,record):
    """Validate a complete Nix registration; no missing fields imply release."""
    from nix_execution import store_path
    if record.get('schema')!=1 or record.get('retention')!='protected' or record.get('cleanup')!='verified-absent':
        raise ValueError('incomplete protected registration')
    if record.get('attempt_id')!=directory.name:raise ValueError('protected attempt identity differs')
    drv=store_path(record['derivation']);outputs={store_path(p) for p in record['outputs']}
    if not drv.endswith('.drv') or not outputs or any(p.endswith('.drv') for p in outputs):raise ValueError('invalid protected outputs')
    closure=directory/'closure.log'
    if record['status']=='failed' and record.get('phase')=='build' and record.get('protected_root') is None and not record.get('root_paths') and not closure.exists():
        # A known terminal pre-registration failure cannot claim a realized
        # closure. Hold its declared outputs and derivation; the complete
        # failure log and output probe must survive. Native reachability alone
        # is not accepted for a partially registered successful result.
        if not record.get('error') or not (directory/'build.log').is_file() or (directory/'build.log').is_symlink():raise ValueError('missing failed build diagnostics')
        if set((directory/'outputs.log').read_text().splitlines())!=outputs:raise ValueError('failed output probe differs')
        return outputs|{drv}
    if record['status'] not in ('passed','failed') or record.get('protected_root')!='/nix/var/nix/gcroots/abc-company/'+directory.name or closure.is_symlink() or sha(closure)!=record['closure_sha256']:
        raise ValueError('incomplete protected registration')
    data=read(closure);paths={store_path(p) for p in data}
    if paths!=set(record['closure_paths']) or set(record['root_paths'])!=outputs|{drv} or not outputs|{drv}<=paths:raise ValueError('inconsistent protected closure')
    for info in data.values():
        if not isinstance(info,dict) or not info.get('narHash') or type(info.get('narSize')) is not int or info['narSize']<=0 or not set(info['references'])<=paths:raise ValueError('incomplete protected closure references')
    return paths


def store_references(value):
    """Conservatively retain every explicit store identity in an evidence record."""
    from nix_execution import store_path
    if isinstance(value,dict):
        return set().union(*(store_references(k)|store_references(v) for k,v in value.items()))
    if isinstance(value,list):return set().union(*(store_references(v) for v in value))
    if isinstance(value,str):
        return {store_path(p) for p in re.findall(r'/nix/store/[0-9a-z]{32}-[A-Za-z0-9+._?=-]+',value)}
    return set()


def legacy_archive_holds(directory):
    """Explicit reviewed historical formats; validate bytes before extracting holds."""
    anchors={
      'strict-additive-68-29b26a86f07a408bb40243dac3ac0d25':{'execution.json':'48cf8002f2582a0c8422a3c952b2099a0a7a9da2989ec2ee426dc8b9c6c98449','fresh-audit.json':'aafc38a80bbf357adc1020224947cd9159cc9d5287ccdc65ba005f0e7a6cc779'},
      'strict-additive-68-f5f381192a814aaa93af05e82c252479':{'execution.json':'9eb86e9a8a412a2ad59922fe673ccfbef2bd9a612a85807faaefab5824d37b5e','fresh-audit.json':'aafc38a80bbf357adc1020224947cd9159cc9d5287ccdc65ba005f0e7a6cc779'},
      'strict-additive-68-50c2b3e458274c7ebc1d8126ffcdec4a':{'inventory.json':'991c875bec281520e7df33a473aac97c6ebd188fc60fc24786dada402bfb11b0'},
      'task66-input-1defb6b43c7d4a6e906a417b841030fa':{'import.log':'80db10c3085174b562f40d85ea83284c8a6a2d33db4d03e8cea44ac6c318e530','inputs.nar':'4531edae593af66bbf227eae1add9df9d53b145b5b31f1a9e7363fc31ebee5a4'},
      'task66-r1-input-5a0e84f1df034036b6f29c9fe669a947':{'import.log':'b3047de48090f671bde8113c716a6c9c129013aca83b35c4da5b7d25c2191f95','inputs.nar':'f14fe436c219c89e65593b8a43fe0524ea7d215ff04959d2a7802c4f6db352a9'},
      'vivado-nix-63-4b83177':{'retention.json':'6985a5d15e3cc570d06616fc5c9717bc55fb70f8240a21e0b2582f889b0006d6'},
    }
    if directory.name not in anchors:raise ValueError('unmigrated protected evidence format')
    files=anchors[directory.name];held=set()
    for name,digest in files.items():
        path=safe(directory,name)
        if sha(path)!=digest:raise ValueError('legacy evidence identity differs')
    if 'inventory.json' in files:
        rows=read(directory/'inventory.json')
        for name,row in rows.items():verified_row(directory,dict(row,path=name))
        expected=set(rows)|set(files)
    elif 'retention.json' in files:
        rows=read(directory/'retention.json')['files']
        for row in rows:verified_row(directory,row)
        expected={r['path'] for r in rows}|set(files)
    else:expected=set(files)
    actual={str(p.relative_to(directory)) for p in directory.rglob('*') if p.is_file() or p.is_symlink()}
    if actual!=expected:raise ValueError('legacy evidence inventory differs')
    for name in expected:
        path=safe(directory,name)
        if path.suffix=='.json':held.update(store_references(read(path)))
        elif path.name=='import.log':held.update(store_references(path.read_text()))
    return held


def protected_inventory(root):
    """Fail closed on unknown evidence, including directories without manifests."""
    if root.resolve()!=root:raise ValueError('unsafe protected evidence namespace')
    held=set();releases={};historical=set()
    if not root.exists():return held,releases,historical
    # Known legacy archives have explicit identity verification, not a name
    # prefix exception. Unknown formats require review, not implicit release.
    for directory in sorted(root.iterdir()):
        try:
            if directory.resolve()!=directory or not directory.is_dir():raise ValueError('unsafe evidence entry')
            if re.fullmatch(r'[0-9a-f]{32}',directory.name):
                held.update(closure_holds(directory,read(directory/'attempt.json')))
            elif directory.name=='raster-runtime-61-e9393b9':
                releases,historical=historical_release(root)
                inv=read(directory/'inventory.json')
                for row in inv['files']:
                    if row['path'].endswith(('build-manifest.json','qualification.json','attempt.json','closure.log')):
                        held.update(store_references(read(safe(directory,row['path'])))-historical)
            elif directory.name=='raster-runtime-61-0995556':
                verify_raster61()
                inv=read(directory/'inventory.json')
                canonical=root/'raster-runtime-61-e9393b9'
                _,released_paths=historical_release(root)
                for row in inv['files']:
                    if row['path'].endswith(('build-manifest.json','qualification.json','attempt.json','closure.log')):
                        held.update(store_references(read(safe(directory,row['path'])))-released_paths)
            else:
                # Other historical formats must be explicitly migrated. Do
                # not treat absent closure/root records as an empty hold set.
                held.update(legacy_archive_holds(directory))
        except (OSError,KeyError,TypeError,ValueError) as exc:
            raise ValueError(f'protected evidence unresolved: {directory}: {exc}') from exc
    return held,releases,historical

def ordinary_released_graph(directory):
    """Derive release from a completed, identity-bound compaction receipt.

    Keep exact output and diagnostic identities even when Nix objects expire.
    This does not release the source, prepare or timing database inputs.
    """
    from nix_execution import store_path
    manifest=directory/'build-manifest.json'; receipt=directory/'reclamation.json'
    if not receipt.is_file() or receipt.is_symlink():return set()
    record=read(manifest); state=read(receipt)
    if (state.get('schema') not in (1,2,3) or state.get('status')!='complete' or state.get('manifest_sha256')!=sha(manifest) or not attempt_key(record) or record.get('status')!='succeeded' or record.get('qualification',{}).get('physical')!='not-run'):
        return set()
    rows=compact_rows(record,state['schema'])
    if state.get('removed')!=rows or not rows:return set()
    for row in rows:
        if safe(directory,row['path']).exists():raise ValueError('compacted output reappeared')
    for row in record['artifacts']:
        if row not in rows:verified_row(directory,row)
    verified_row(directory,record['bitstream'])
    graph=record.get('nix',{}).get('graph',{})
    return {store_path(graph[stage]['output']) for stage in ('elaborate','map','route','accept','pack') if stage in graph}


def direct_execution_inventory(workspace,eligible,*,pressure=False,now=None):
    from nix_execution import store_path
    now=now or datetime.now(timezone.utc);held=set();released=set()
    base=workspace/BUILD/'nix-attempts'
    if base.resolve()!=base:raise ValueError('unsafe direct Nix attempt namespace')
    for directory in sorted(base.iterdir()) if base.exists() else ():
        if not directory.is_dir() or directory.resolve()!=directory:raise ValueError('unsafe direct Nix attempt')
        record=read(directory/'attempt.json')
        if record.get('workspace')!=str(workspace) or record.get('retention')!='ordinary' or record.get('attempt_id')!=directory.name:raise ValueError('direct Nix execution identity differs')
        refs=store_references(record);closure=directory/'closure.log'
        if record.get('status')=='passed':
            if record.get('cleanup')!='verified-absent' or closure.is_symlink() or sha(closure)!=record['closure_sha256']:raise ValueError('incomplete ordinary closure')
            data=read(closure);paths={store_path(p) for p in data};outputs={store_path(p) for p in record['outputs']}
            if paths!=set(record['closure_paths']) or not outputs|{record['derivation']}<=paths:raise ValueError('incomplete ordinary execution receipt')
            for info in data.values():
                if not isinstance(info,dict) or not info.get('narHash') or type(info.get('narSize')) is not int or info['narSize']<=0 or not set(info['references'])<=paths:raise ValueError('incomplete direct execution closure references')
            refs|=paths
            expired=now-datetime.fromtimestamp((directory/'attempt.json').stat().st_mtime,timezone.utc)>=timedelta(days=load_policy()['ordinary_success_max_age_days'])
            if eligible and (pressure or expired):
                # Only the explicit realized output(s), never dependencies or
                # derivations. Native liveness and other consumers still win.
                released.update(outputs);refs-=outputs
        held.update(refs)
    return held,released

def store_candidates(released, dead, held):
    # Nix itself enforces reachability again during deletion. Never expand a
    # release to dependencies, referrers or other otherwise dead paths.
    return sorted(set(released)&set(dead)-set(held))


def worktree_store_inventory(workspace,historical_refs,*,pressure=False):
    from nix_execution import store_path
    held=set();released=set()
    holds=qualification_holds(workspace)
    for other in worktrees(workspace):
        eligible=(other==workspace)
        if not eligible:
            try: retired_worktree(other);eligible=True
            except (ValueError,OSError,subprocess.SubprocessError):pass
        direct_held,direct_released=direct_execution_inventory(other,eligible,pressure=pressure)
        held.update(direct_held);released.update(direct_released)
        for manifest in (other/BUILD/'basys3').glob('*/build-manifest.json'):
            graph=read(manifest).get('nix',{}).get('graph',{})
            released_here=historical_refs.get(str(manifest),set()) if eligible and manifest.parent not in holds else set()
            if released_here:
                archive=Path.home()/'.local/share/abc-company/fpga/evidence/nix/raster-runtime-61-e9393b9'
                inv=read(archive/'inventory.json')
                original=Path(inv['original_build_manifest'])
                if manifest!=original or sha(manifest)!=sha(safe(archive,original.relative_to(Path(inv['source_workspace'])/'tools/fpgatool'))):
                    raise ValueError('historical release manifest identity changed')
            if eligible and manifest.parent not in holds and not protected(other,manifest.parent):
                released_here=released_here|ordinary_released_graph(manifest.parent)
                released.update(released_here)
            held.update(store_references(graph)-released_here)
            for row in graph.values():
                if isinstance(row,dict) and 'output' in row:
                    output=store_path(row['output'])
                    if output not in released_here:held.add(output)
    return held,released


def native_store_reclaim(workspace,owner,*,pressure=False):
    from nix_execution import (provisioned_store,execute_container,podman_json,
                               machine,store_path)
    from vivado_backend import podman_storage
    with ownership(workspace,owner):
        if podman_json('ps','--format','json'):
            raise ValueError('running containers prevent native reclamation')
        image,_ = provisioned_store()
        root=Path.home()/'.local/share/abc-company/fpga/evidence/nix'
        held, historical_refs, released=protected_inventory(root)
        graph_holds,graph_releases=worktree_store_inventory(workspace,historical_refs,pressure=pressure)
        held.update(graph_holds);released.update(graph_releases)
        audit=capacity_lease_path().parent/'reclamation';audit.mkdir(exist_ok=True)
        attempt=audit/('store-'+uuid.uuid4().hex);attempt.mkdir()
        _,backing=podman_storage()
        if backing.stat().st_dev!=Path.home().stat().st_dev:
            raise ValueError('backing not on measured host volume')
        before=free();allocated=backing.stat().st_blocks*512
        def check():
            read_capacity_owner(owner);guard()
        def run(phase,*args):
            execute_container('abc-'+attempt.name+'-'+phase,image,attempt,phase,check,120,*args)
        run('dead','nix-store','--gc','--print-dead')
        dead=set()
        for line in (attempt/'dead.log').read_text().splitlines():
            if line.startswith('/nix/store/'):
                dead.add(store_path(line))
        candidates=store_candidates(released,dead,held)
        result={'schema':1,'status':'pending','released':sorted(released),'selected':candidates,'held':sorted(set(released)&held),'host_available_before':before,'backing_before':allocated}
        atomic(attempt/'reclamation.json',result)
        if candidates:
            # No ignore-liveness, no broad GC. An unselected referrer causes
            # Nix to refuse deletion; retain the audit for recovery.
            run('delete','nix-store','--delete',*candidates)
        run('remaining','nix-store','--gc','--print-dead')
        remaining=set((attempt/'remaining.log').read_text().splitlines())
        if set(candidates)&remaining: raise ValueError('selected paths remain after Nix deletion')
        check();machine('sync',timeout=60)
        result['trim_output']=machine('sudo','-n','fstrim','-v','/var',capture_output=True,timeout=120).stdout
        machine('sync',timeout=60)
        result.update(status='complete',host_available_after=free(),backing_after=backing.stat().st_blocks*512)
        result['actual_host_free_delta']=result['host_available_after']-before
        atomic(attempt/'reclamation.json',result)
        return result


def retire_duplicate_roots(workspace,owner):
    """Remove redundant root links, not objects or original evidence records."""
    from nix_execution import provisioned_store,execute_container,podman_json,store_path
    root=Path.home()/'.local/share/abc-company/fpga/evidence/nix'
    prefix='/nix/var/nix/gcroots/abc-company/'
    with ownership(workspace,owner):
        if podman_json('ps','--format','json'):raise ValueError('running containers prevent root retirement')
        image,_=provisioned_store();groups={}
        for directory in sorted(root.iterdir()):
            if not re.fullmatch(r'[0-9a-f]{32}',directory.name) or directory.resolve()!=directory:continue
            record=read(directory/'attempt.json')
            if record.get('status')!='passed' or record.get('retention')!='protected' or record.get('protected_root')!=prefix+directory.name:continue
            closure=directory/'closure.log';digest=record.get('closure_sha256')
            if sha(closure)!=digest:raise ValueError('protected closure digest differs')
            paths=tuple(sorted(store_path(p) for p in record['root_paths']))
            if set(read(closure))!=set(record['closure_paths']) or not set(paths)<=set(record['closure_paths']):raise ValueError('protected closure differs')
            groups.setdefault((digest,paths),[]).append(directory)
        audit=capacity_lease_path().parent/'reclamation';audit.mkdir(exist_ok=True)
        retired=[]
        script='set -eu\ncanonical="$1"; duplicate="$2"; shift 2\ntest -d "$canonical"; test ! -L "$canonical"\nfor path do\n test "$(readlink "$canonical/${path##*/}")" = "$path"\n test -e "$path"\ndone\nif test -d "$duplicate"; then\n test ! -L "$duplicate"\n for entry in "$duplicate"/*; do\n  test -e "$entry" || test -L "$entry" || continue\n  found=false\n  for path do\n   if test "$entry" = "$duplicate/${path##*/}" && test "$(readlink "$entry")" = "$path"; then found=true; fi\n  done\n  test "$found" = true\n done\n for path do\n  entry="$duplicate/${path##*/}"\n  if test -L "$entry"; then rm -- "$entry"; fi\n done\n rmdir "$duplicate"\nfi\n'
        for (digest,paths),directories in groups.items():
            canonical=next((d for d in directories if not (d/'root-retirement.json').exists()),None)
            if canonical is None:raise ValueError('duplicate root group has no surviving canonical root')
            for duplicate in directories:
                if duplicate==canonical:continue
                receipt=duplicate/'root-retirement.json'
                identity={'schema':1,'canonical':canonical.name,'retired':duplicate.name,'closure_sha256':digest,'root_paths':list(paths)}
                if receipt.exists():
                    state=read(receipt)
                    if any(state.get(k)!=v for k,v in identity.items()) or state.get('status') not in ('pending','complete'):raise ValueError('root retirement receipt differs')
                    if state['status']=='complete':continue
                else:
                    state=dict(identity,status='pending');atomic(receipt,state)
                attempt=audit/('roots-'+uuid.uuid4().hex);attempt.mkdir()
                def check():read_capacity_owner(owner);guard()
                execute_container('abc-'+attempt.name,image,attempt,'retire',check,90,'sh','-ec',script,'retire',prefix+canonical.name,prefix+duplicate.name,*paths)
                check();state['status']='complete';atomic(receipt,state);retired.append(state)
        return {'retired_roots':retired,'host_available_after':free()}

def preflight(workspace,owner,peak):
    if type(peak) is not int or peak<0: raise ValueError('invalid reclamation peak')
    floor = load_policy()['minimum_host_free_bytes']
    raw,digest=read_capacity_owner(owner)
    result = reclaim_attempts(workspace,digest,pressure=free()-peak<floor)
    # Expiry is independent of pressure. Only probe native deletion if the
    # ordinary graph inventory contains a release not held by another consumer.
    if free()-peak>=floor:
        try:
            result.append(clean_retired(workspace,digest,pressure=False))
            held,released=worktree_store_inventory(workspace,{},pressure=False)
            if released-held:
                result.append(native_store_reclaim(workspace,digest,pressure=False))
        except (ValueError,OSError,subprocess.SubprocessError) as exc:
            require_no_unresolved_nix()
            # Unknown evidence blocks deletion, not unrelated safe builds.
            result.append({'status':'held','reason':str(exc)})
            print('Routine reclamation held: '+str(exc),file=sys.stderr)
    if free()-peak<floor:
        blockers=[]
        for action in (lambda:clean_retired(workspace,digest,pressure=True),lambda:guest_maintenance(workspace,digest),lambda:native_store_reclaim(workspace,digest,pressure=True)):
            if free()-peak>=floor:break
            try:result.append(action())
            except (ValueError,OSError,subprocess.SubprocessError) as exc:
                require_no_unresolved_nix();blockers.append(str(exc))
        if free()-peak<floor and blockers:
            raise ValueError('actual free space remains insufficient after project reclamation: '+'; '.join(blockers))
    if free()-peak<floor:
        raise ValueError('actual free space remains insufficient; run project storage maintenance before admission')
    return result


def admit(workspace,owner,peak):
    """Transition an exclusively owned maintenance lease into a fresh admission.

    The caller supplies the complete conservative inventory and requested
    bounds in its owner record. Never release/reacquire between cleanup and
    admission, or credit predicted savings. Return the new owner digest.
    """
    from storage_policy import Capacity,admission_failure
    from vivado_backend import podman_storage
    raw,digest=read_capacity_owner(owner);record=json.loads(raw)
    if record.get('decision')!='maintenance-only' or record.get('workspace')!=str(workspace.resolve()):raise ValueError('admission transition requires matching maintenance owner')
    if type(peak) is not int or peak<=0 or type(record.get('peak_bytes')) is not int or peak>record['peak_bytes']:raise ValueError('invalid requested admission peak')
    durable=record.get('additional_retained_bytes');protected_bytes=record.get('protected_bytes');retained=record.get('retained_and_cache_bytes')
    if any(type(v) is not int or v<0 for v in (durable,protected_bytes,retained)) or durable>peak or protected_bytes>retained or record.get('accounting_complete') is not True or record.get('podman_includes_guest_nix') is not True:raise ValueError('incomplete admission inventory')
    preflight(workspace,digest,peak)
    with ownership(workspace,digest,maintenance=True):
        _,backing=podman_storage()
        if str(backing)!=record.get('podman_backing_path'):raise ValueError('admission backing identity differs')
        if backing.stat().st_dev!=Path.home().stat().st_dev:
            external_free=shutil.disk_usage(backing).free
            if type(record.get('external_available_bytes')) is not int or external_free-peak<load_policy()['minimum_host_free_bytes']:
                raise ValueError('external backing free-space reserve would be breached')
            record['external_available_bytes']=external_free
        allocated=backing.stat().st_blocks*512
        if allocated>retained:raise ValueError('inventory omits current backing allocation')
        available=free()
        failure=admission_failure(Capacity(protected_bytes,retained,available,peak,durable,True,True))
        if failure:raise ValueError(failure)
        record.update(decision='admitted',host_available_bytes=available,peak_bytes=peak,podman_backing_bytes=allocated,maintenance_owner_sha256=digest)
        atomic(capacity_lease_path()/'owner.txt',record)
        return sha(capacity_lease_path()/'owner.txt')


def prepare_admission(workspace,owner,peak):
    raw,digest=read_capacity_owner(owner)
    if json.loads(raw).get('decision')=='maintenance-only':return admit(workspace,digest,peak)
    preflight(workspace,digest,peak)
    return digest

def configure_parser(parser):
    parser.epilog = 'Use fpga storage ACTION --help for action-specific options. All actions require the shared capacity lease.'
    actions = parser.add_subparsers(dest='action', required=True, title='actions', metavar='ACTION')
    for action, summary in (
        ('plan', 'List reclaimable ordinary build outputs without deleting them.'),
        ('reclaim', 'Compact released ordinary build outputs, preserving evidence.'),
        ('preflight', 'Reclaim as needed and verify the host free-space reserve.'),
        ('admit', 'Transition a maintenance lease to a bounded capacity admission.'),
        ('retired', 'Reclaim released outputs from clean, merged Yardmaster worktrees.'),
        ('guest', 'Clean verified exited project containers and discard guest free space.'),
        ('roots', 'Retire verified duplicate Nix GC root sets.'),
        ('store', 'Delete explicitly released, dead Nix store paths.'),
        ('verify-raster61', 'Verify protected evidence for the historical raster task 61.'),
        ('retire-raster61', 'Retire released historical raster task 61 outputs.'),
    ):
        child = actions.add_parser(action, help=summary, description=summary, allow_abbrev=False)
        child.add_argument('--capacity-owner-sha256', required=True, metavar='SHA256', help='shared capacity lease owner digest')
        if action in ('plan', 'reclaim', 'retired', 'store'):
            child.add_argument('--pressure', action='store_true', help='evict released ordinary cache even before expiry')
        if action in ('preflight', 'admit'):
            child.add_argument('--peak-bytes', type=int, metavar='BYTES', required=action == 'admit', default=0,
                               help='conservative additional allocation bound' + (' (default: 0)' if action == 'preflight' else ''))


def run_cli(args, parser):
    try:
        if args.action == 'admit':
            result={'capacity_owner_sha256':admit(ROOT,args.capacity_owner_sha256,args.peak_bytes)}
        elif args.action == 'verify-raster61':
            with ownership(ROOT,args.capacity_owner_sha256):result=verify_raster61()
        elif args.action == 'roots':
            result=retire_duplicate_roots(ROOT,args.capacity_owner_sha256)
        elif args.action == 'retired':
            result = clean_retired(ROOT,args.capacity_owner_sha256,pressure=args.pressure)
        elif args.action == 'store':
            result = native_store_reclaim(ROOT,args.capacity_owner_sha256,pressure=args.pressure)
        elif args.action == 'preflight':
            result = preflight(ROOT,args.capacity_owner_sha256,args.peak_bytes)
        elif args.action == 'guest':
            result = guest_maintenance(ROOT,args.capacity_owner_sha256)
        elif args.action == 'retire-raster61':
            result = retire_raster61(ROOT,args.capacity_owner_sha256)
        elif args.action == 'plan':
            with ownership(ROOT,args.capacity_owner_sha256):
                result = [str(p) for p in plan(ROOT,pressure=args.pressure)]
        else:
            result = reclaim_attempts(ROOT,args.capacity_owner_sha256,pressure=args.pressure)
        print(json.dumps(result,indent=2))
        return 0
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as exc:
        parser.exit(1,f'storage reclamation failed: {exc}\n')


def main(argv=None):
    parser = argparse.ArgumentParser(prog='fpga storage', description='Inspect, admit, or reclaim FPGA build storage.', allow_abbrev=False)
    configure_parser(parser)
    return run_cli(parser.parse_args(argv), parser)


if __name__ == '__main__':
    raise SystemExit(main())
