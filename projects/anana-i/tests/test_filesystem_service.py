"""Independent byte scoreboard for full broker/immutable volume composition."""
import unittest
import random
from functools import lru_cache
import pypeline as p
from anana_i.channels import request_t
from anana_i.crossbar import attestation_t, dispatch_t
from anana_i.filesystem import make_filesystem_fabric, make_filesystem, block_return_t, block_request_t, verify_t
from anana_i.topology import address
from filesystem_config import TOPOLOGY
from journal_vectors import row, digest, flash_fixture, reference

p.make_uint_t = lru_cache(None)(p.make_uint_t)
p.make_int_t = lru_cache(None)(p.make_int_t)


def frame(op, name=b'', domain=101, object=b'', **kw):
    dest = (2,) if op in (1,2,3,4) else (5,) if op < 48 else (6,)
    fields = dict(version=2, opcode=op, destination=address(dest), domain=domain,
                  endpoint_incarnation=1, name=int.from_bytes(name,'little'), name_length=len(name),
                  object=int.from_bytes(object,'little'))
    fields.update(kw)
    return p.sim_zero(request_t)._replace(**fields)


def volume_fixture():
    old=b'before'; new=bytes(range(97)); large=bytes(range(256))*33
    return flash_fixture([row(0,b'file',old,253),row(1,b'file',new),row(2,b'alias',new),
                          row(3,b'gone',b'gone',254),row(4,b'empty',b''),
                          row(5,b'big',large,start=0x260000),row(6,b'@anana-authority-v2',b'secret'),
                          row(7,b'hidden',b'secret'),row(8,b'broken',b'bad',h=digest(b'other'))]), old,new,large


class PrivateEndpointTests(unittest.TestCase):
    def test_mount_stage_and_stream(self):
        flash,old,new,_=volume_fixture()
        p.sim_reset(); endpoint=make_filesystem(); prev=p.sim_zero(block_request_t); pending=None
        def step(**kw):
            nonlocal prev,pending
            f=block_return_t(ready=1,valid=int(pending is not None),data=pending or 0,boot_ready=1,error=0,boot_fault=0)
            x=dict(reset=0,domain=101,dispatched=0,dispatched_record=p.sim_zero(dispatch_t),cancel=0,
                   commit_ready=0,decision=0,payload_ready=0,response_ready=0,flash=f,verify=p.sim_zero(verify_t))
            x.update(kw)
            pending=None
            if prev.valid:
                a,n=int(prev.address),int(prev.length); self.assertTrue(1<=n<=64)
                pending=int.from_bytes(flash[a:a+n],'little')
            o=p.sim_call(endpoint,*x.values()); prev=o.block
            return o
        step(reset=1)
        for i in range(20000):
            o=step()
            if o.mounted: break
            self.assertFalse(o.fault)
        else: self.fail('mount watchdog')
        for op,name,expected,kw in [(1,b'file',new,dict(length=len(new))), (2,b'file',digest(new)+len(new).to_bytes(4,'little'),dict(object=digest(new))), (4,b'file',b''.join(r['raw'] for r in reference.Volume(flash).records if r['name']==b'file'),dict(length=100))]:
            r=frame(op,name,selector=2 if op==2 else 1,**kw)
            step(dispatched=1,dispatched_record=dispatch_t(request=r,ticket=3,application=10,incarnation=1,source=address((3,))))
            for j in range(20000):
                o=step()
                self.assertFalse(o.payload_valid)
                if o.guard.evidence.commit: break
            else: self.fail('commit watchdog')
            self.assertEqual(o.guard.status,0)
            o=step(commit_ready=1)
            result=bytearray()
            for j in range(20000):
                if o.payload_valid:
                    result.append(int(o.payload.payload.data))
                    self.assertEqual(bool(o.payload.payload.last), len(result)==len(expected))
                if o.response_valid:
                    self.assertEqual(int(o.response.response.length),len(expected)); step(response_ready=1); break
                o=step(payload_ready=1)
            else: self.fail('stream watchdog')
            self.assertEqual(result,expected)


class Harness:
    def __init__(self, flash, folder=None, topology=TOPOLOGY):
        from crossbar_vectors import hex_row
        p.sim_reset(); self.machine,self.kind=make_filesystem_fabric(topology, ((4,),))
        self.flash=flash; self.cycles=0; self.domain=101; self.pending=None; self.prev=p.sim_zero(block_request_t)
        self.replies=[[],[]]; self.data=[bytearray(),bytearray()]; self.outstanding={}; self.previous=None
        self.random=random.Random(124); self.folder=folder; self.hex_row=hex_row
        self.inputs=[('requests',request_t[2]),('valid',p.uint1_t[2]),('attest',attestation_t[2]),('controls',request_t[2]),('control_valid',p.uint1_t[2]),('response_ready',p.uint1_t[2]),('payload_ready',p.uint1_t[2]),('domain',p.uint64_t),('reset',p.uint1_t),('flash',block_return_t),('verify',verify_t),('inspection_admin',p.uint1_t)]
        self.outputs=[('result',self.kind)]
        self.vectors=(folder/'vectors.txt').open('w') if folder else None
        self.trace=(folder/'native.txt').open('w') if folder else None
        self.flash_reads=[]
        self.step(reset=1)

    def step(self, **kw):
        x={n:p.sim_zero(t) for n,t in self.inputs}
        x.update(domain=self.domain,response_ready=[1,1],payload_ready=[1,1],attest=[attestation_t(source=address((4,)),endpoint=1,domain=self.domain),attestation_t(source=address((3,)),endpoint=1,domain=self.domain)],
                 flash=block_return_t(ready=1,valid=int(self.pending is not None),data=self.pending or 0,error=0,boot_ready=1,boot_fault=0))
        x.update(kw)
        self.pending=None
        if self.prev.valid and x['flash'].ready and not x['reset']:
            a,n=int(self.prev.address),int(self.prev.length)
            assert 1<=n<=64 and any(lo<=a<a+n<=hi for lo,hi in ((0x240000,0x250000),(0x220000,0x240000),(0x250000,0x400000))), (a,n)
            self.flash_reads.append((a,n)); self.pending=int.from_bytes(self.flash[a:a+n],'little')
        o=p.sim_call(self.machine,*(x[n] for n,_ in self.inputs)); self.prev=o.block
        if x['reset']:
            self.previous=None; self.outstanding.clear()
        else:
            if self.previous:
                old,prev=self.previous
                for i in range(2):
                    for valid,value,ready in [('payload_valid','payload','payload_ready'),('response_valid','response','response_ready')]:
                        if getattr(prev,valid)[i] and not old[ready][i]:
                            assert getattr(o,valid)[i] and getattr(prev,value)[i]==getattr(o,value)[i], ('unstable',i,valid)
            for i in range(2):
                if o.payload_valid[i] and x['payload_ready'][i]:
                    r,count,last=self.outstanding[i]
                    beat=o.payload[i]; assert beat.transaction==r.transaction and not last
                    self.data[i].append(int(beat.data)); self.outstanding[i]=(r,count+1,bool(beat.last))
                if o.response_valid[i] and x['response_ready'][i]:
                    r,count,last=self.outstanding.pop(i); reply=o.response[i]
                    assert reply.transaction==r.transaction and reply.length==count
                    assert (reply.status==0 and (not count or last)) or (reply.status!=0 and count==0), (reply,count,last)
                    self.replies[i].append((int(reply.status),bytes(self.data[i]))); self.data[i].clear()
                if o.request_ready[i]:
                    assert i not in self.outstanding
                    self.outstanding[i]=(x['requests'][i],0,False)
            self.previous=x,o
        if self.vectors:
            out=self.hex_row({'result':o},self.outputs); self.vectors.write(self.hex_row(x,self.inputs)+out); self.trace.write(out)
        self.cycles+=1
        return o

    def boot(self, expected=0):
        for _ in range(20000):
            o=self.step()
            if o.fault or o.mounted:
                assert int(o.fault)==expected and bool(o.mounted)==(expected==0),o
                return
        raise AssertionError('boot watchdog')

    def submit(self,r,port=0,source=None):
        req=[p.sim_zero(request_t)]*2; req[port]=r; valid=[0,0]; valid[port]=1
        opts=dict(requests=req,valid=valid)
        if source:
            opts['attest']=[attestation_t(source=address(source),endpoint=1,domain=self.domain),attestation_t(source=address((3,)),endpoint=1,domain=self.domain)]
        for _ in range(500):
            o=self.step(**opts); assert not o.fault, o.fault
            if o.request_ready[port]: return
        raise AssertionError('admission watchdog')

    def finish(self,port,status,data=b'',stall=False):
        # The largest fixture is 132 hash blocks (8448 bytes). Keep the
        # prior service/stall allowance and charge the extra bounded hash clocks.
        for i in range(35000 + 132 * (728 - 84)):
            if self.replies[port]:
                got=self.replies[port].pop(0); assert got==(status,data), (got[0],len(got[1]),status,len(data),got[1][:100],data[:100]); return
            ready=[1,1]
            if stall: ready[port]=int(i%63==62 or self.random.random()>0.35)
            o=self.step(payload_ready=ready); assert not o.fault,hex(int(o.fault))
        raise AssertionError('terminal watchdog')

    def transact(self,r,status=0,data=b'',port=0,source=None,stall=False):
        self.submit(r,port,source); self.finish(port,status,data,stall)

    def verify(self,name,status=0):
        for _ in range(100):
            if self.step().verify_ready: break
        else: raise AssertionError('verify admission watchdog')
        self.step(verify=verify_t(valid=1,name=int.from_bytes(name,'little'),length=len(name)))
        for _ in range(20000):
            o=self.step(); assert not o.fault
            if o.verify_done:
                assert o.verify_status==status,(o,status);return
        raise AssertionError('verify watchdog')

    def grant(self,app,name,rights,object=b'',status=0):
        self.transact(frame(32,name,object=object,selector=2 if object else 1,subject_application=app,subject_incarnation=1,rights=rights),status)

    def cancel(self,r,port=1):
        c=p.sim_zero(request_t)._replace(version=2,opcode=64,destination=r.destination,domain=r.domain,endpoint_incarnation=1,transaction=r.transaction)
        self.step(controls=[p.sim_zero(request_t),c],control_valid=[0,1])

    def close(self):
        if self.vectors: self.vectors.close();self.trace.close()


def directed(folder=None, extended=True):
    flash,old,new,large=volume_fixture(); h=Harness(flash,folder); v=reference.Volume(flash)
    h.boot()
    assert len(h.flash_reads)==1024
    for app in (10,20): h.transact(frame(48,subject_application=app,subject_incarnation=1))
    def read(name,data,status=0,object=b'',port=1,source=None,offset=0,length=None,stall=False):
        h.transact(frame(1,name,object=object,selector=2 if object else 1,offset=offset,length=len(data) if length is None else length),status,data,port,source,stall)
    read(b'file',b'',3,length=1)
    h.grant(10,b'file',1)
    read(b'file',new,stall=True)
    # No arbitrary historical or alias snapshot issuance; only verified current Name.
    h.grant(10,b'file',3,digest(old),3)
    h.verify(b'file')
    h.grant(10,b'file',3,digest(old),3)
    h.grant(10,b'alias',3,digest(new),3)
    h.grant(10,b'file',3,digest(new))
    h.grant(20,b'file',1,digest(new))
    read(b'file',new,object=digest(new),stall=True)
    read(b'file',new,object=digest(new),port=0,source=(4,1))
    h.transact(frame(2,b'file',object=digest(new),selector=2),data=digest(new)+len(new).to_bytes(4,'little'),port=1)
    h.transact(frame(2,b'file',object=digest(new),selector=2),3,port=0,source=(4,1))
    read(b'alias',b'',3,object=digest(new),length=1)
    h.grant(10,b'file',12)
    h.transact(frame(4,b'file',selector=1,length=100),3,port=1)
    h.grant(10,b'file',16)
    rows=b''.join(r['raw'] for r in v.records if r['name']==b'file')
    h.transact(frame(4,b'file',selector=1,length=100),data=rows,port=1,stall=True)
    h.transact(frame(3,b'file',selector=1,length=100),data=rows[64:],port=1)
    h.transact(frame(4,b'file',selector=1,offset=3,length=1),9,port=1)
    if extended:
        for name in (b'gone',b'empty',b'big',b'hidden',b'broken',b'@anana-authority-v2'):
            h.grant(10,name,1)
        read(b'gone',b'',8,length=0); read(b'empty',b''); read(b'hidden',b'',3,length=1)
        read(b'broken',b'',10,length=1);read(b'@anana-authority-v2',b'',3,length=1)
        read(b'file',b'',9,offset=0xffffffff,length=2)
        read(b'big',large[:8191],stall=True); read(b'big',large[8191:],offset=8191,stall=True)
        h.grant(10,b'alias',2); h.verify(b'alias'); h.grant(10,b'alias',2,digest(new))
        h.transact(frame(2,b'alias',object=digest(new),selector=2),data=digest(new)+len(new).to_bytes(4,'little'),port=1)
        read(b'alias',b'',3,object=digest(new),length=1)
    r=frame(1,b'file',selector=2,object=digest(new),length=len(new),transaction=9)
    h.submit(r,1);h.cancel(r);h.finish(1,13)
    h.submit(r,1)
    for _ in range(20000):
        o=h.step(payload_ready=[1,0]); assert not o.fault
        if o.payload_valid[1]: break
    else: raise AssertionError('commit not reached')
    h.cancel(r);h.finish(1,0,new,stall=True)
    h.submit(r,1)
    h.transact(frame(33,b'file',object=digest(new),selector=2,subject_application=10,subject_incarnation=1,rights=1))
    h.finish(1,3)
    read(b'file',new,object=digest(new),port=0,source=(4,1))
    h.transact(frame(49,subject_application=10,subject_incarnation=1))
    read(b'file',b'',4,object=digest(new),length=1)
    h.close(); return h.cycles


class FilesystemServiceTests(unittest.TestCase):
    def test_actual_authority_and_volume(self):
        self.assertGreater(directed(),1024)


    def test_partial_stage_error_cancel_and_prolonged_stall(self):
        flash,_,data,_=volume_fixture();h=Harness(flash);h.boot()
        h.transact(frame(48,subject_application=10,subject_incarnation=1));h.grant(10,b'file',1)
        r=frame(1,b'file',selector=1,length=len(data),transaction=5)
        # Two equal retained references at distinct addresses: four compare
        # reads, two hash reads, then two staging reads. Interrupt the second
        # staging block after a full first block has entered the private RAM.
        for inject_error in (True,False):
            initial=len(h.flash_reads);h.submit(r,1)
            for _ in range(3000):
                o=h.step();self.assertFalse(any(o.payload_valid))
                if len(h.flash_reads)==initial+8: break
            else:self.fail('second stage block not reached')
            if inject_error:
                f=block_return_t(ready=1,valid=1,error=1,data=h.pending,boot_ready=1,boot_fault=0)
                h.step(flash=f);h.finish(1,10)
            else:
                h.cancel(r);h.finish(1,13)
        h.submit(r,1)
        for _ in range(3000):
            o=h.step(payload_ready=[1,0]);self.assertFalse(o.fault)
            if o.payload_valid[1]:break
        else:self.fail('payload watchdog')
        # 64 offered cycles in total incl. the first above. Mutations and
        # unrelated terminal traffic progress while the FS payload is stalled.
        before=h.cycles
        admin=frame(32,b'unrelated',selector=1,subject_application=10,subject_incarnation=1,rights=1)
        for i in range(63):
            opts=dict(payload_ready=[1,0])
            if i==0:opts.update(requests=[admin,p.sim_zero(request_t)],valid=[1,0])
            o=h.step(**opts);self.assertFalse(o.fault)
        self.assertEqual(h.cycles-before,63);self.assertEqual(h.replies[0].pop(0),(0,b''))
        h.finish(1,0,data)
        # Fenced reset destroys the pending result, stale frames and authority.
        h.submit(r,1)
        for _ in range(3000):
            o=h.step(payload_ready=[1,0]);self.assertFalse(o.fault)
            if o.payload_valid[1]:break
        else:self.fail('reset stimulus watchdog')
        h.domain=102;h.step(reset=1);h.boot()
        h.transact(r,4,port=1)
        h.transact(frame(48,domain=102,subject_application=10,subject_incarnation=1))
        h.transact(frame(1,b'file',domain=102,selector=1,length=1),3,port=1)
        h.close()


class QspiLaneTests(unittest.TestCase):
    def test_verify_only_and_block_bound(self):
        import inspect
        from unittest.mock import patch
        from hardware import QSPI
        from anana_i.filesystem_qspi import private_qspi
        body=inspect.getclosurevars(QSPI.flash_byte_io).nonlocals['_run_body']
        simulation=inspect.getclosurevars(body).nonlocals['sim_body_fn']
        timers=dict(_BYTE_POWERUP_CYCLES=4,_HALF_PERIOD_CYCLES=2,_STARTUP_PRIME_CYCLES=2,
                    _BYTE_NORMAL_CS_HIGH_CYCLES=2,_BYTE_RECOVERY_CS_HIGH_CYCLES=2,_BYTE_RES_CYCLES=2)
        memory=bytes((i*19+31)&255 for i in range(256))
        with patch.dict(simulation.__globals__,timers):
            for config in (0,2):
                p.sim_reset(); previous_clock,previous_cs,dq=0,1,0; bits=raw=command=0
                transactions=[]; pending=[(0x250000+3,1),(0x250000+11,17),(0x250000+68,64)]; active=None; accepted=0
                request=p.sim_zero(block_request_t)
                for cycle in range(15000):
                    out=p.sim_call(private_qspi,dq,request,0); bus=out.pins; f=out.result
                    if request.valid and f.ready:
                        active=(int(request.address),int(request.length)); accepted=cycle
                        request=p.sim_zero(block_request_t)
                    if previous_cs and not bus.cs_n:
                        bits=raw=command=0
                    if not previous_clock and bus.cclk and not bus.cs_n:
                        if bits<40 or command!=0x6b:
                            raw=(raw<<1)|int(bus.dq0)
                        bits+=1
                        if bits==8: command=raw
                        if command==0x6b and bits>40:
                            self.assertEqual(tuple(map(int,(bus.dq0_t,bus.dq1_t,bus.dq2_t,bus.dq3_t))),(1,1,1,1))
                    if previous_clock and not bus.cclk and not bus.cs_n and bits>=8:
                        if command==0x6b and bits>=40:
                            address=(raw>>8)&0xffffff; nibble=bits-40
                            # Last data falling edge may be outside the chunk.
                            val=memory[(address-0x250000+nibble//2)%len(memory)]
                            dq=(val>>(0 if nibble&1 else 4))&15
                        else:
                            reply=config if command==0x35 else 0
                            dq=((reply>>(7-((bits-8)&7)))&1)<<1
                    if not previous_cs and bus.cs_n:
                        transactions.append(command)
                    if f.boot_fault:
                        self.assertEqual(int(f.boot_fault),0x0101);self.assertEqual(config,0);break
                    if f.ready and active is None and pending and not request.valid:
                        a,n=pending.pop(0);request=block_request_t(valid=1,address=a,length=n)
                    if f.valid:
                        self.assertIsNotNone(active);a,n=active
                        self.assertLessEqual(cycle-accepted+1,1720)
                        self.assertFalse(f.error)
                        self.assertEqual(int(f.data).to_bytes(64,'little'),memory[a-0x250000:a-0x250000+n].ljust(64,b'\0'))
                        active=None
                        if not pending: break
                    previous_clock,previous_cs=int(bus.cclk),int(bus.cs_n)
                else: self.fail('QSPI lane watchdog')
                self.assertIn(0x35,transactions)
                self.assertFalse(set(transactions)&{0x01,0x06,0x02,0x32,0xd8,0xc7})
                self.assertEqual(transactions.count(0x6b),3 if config else 0)

    def test_boot_guard_and_deadline(self):
        from dataclasses import replace
        flash,_,_,_=volume_fixture()
        h=Harness(flash)
        f=block_return_t(ready=0,valid=0,data=0,error=0,boot_ready=0,boot_fault=0x0101)
        o=h.step(flash=f,valid=[1,1]); self.assertEqual(o.fault,0x0101); self.assertFalse(any(o.request_ready));self.assertFalse(o.block.valid)
        flash[0x240000]^=1; h=Harness(flash);h.boot(0x0201)
        o=h.step(valid=[1,1]);self.assertFalse(any(o.request_ready));self.assertFalse(o.block.valid)
        flash[0x240000]^=1
        h=Harness(flash,topology=replace(TOPOLOGY,budgets=(24,4096,4096)));h.boot()
        h.transact(frame(48,subject_application=10,subject_incarnation=1));h.grant(10,b'file',1)
        h.submit(frame(1,b'file',selector=1,length=97),1)
        for _ in range(50):
            o=h.step();self.assertFalse(any(o.payload_valid))
            if o.fault:break
        else:self.fail('deadline watchdog')
        self.assertEqual(o.fault,0x0405)
        for _ in range(10):
            o=h.step(valid=[1,1]);self.assertFalse(any(o.request_ready));self.assertFalse(any(o.payload_valid))
        h.domain=102;h.step(reset=1);h.boot()
        h.transact(frame(1,b'file',selector=1,length=1,domain=101),4,port=1)
        h.transact(frame(1,b'file',selector=1,length=1,domain=102),4,port=1)


class FilesystemHDLTests(unittest.TestCase):
    def worker(self,*args):
        import sys,subprocess,signal,os
        from pathlib import Path
        cmd=[sys.executable,str(Path(__file__).with_name('filesystem_regression.py')),*args]
        with subprocess.Popen(cmd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,start_new_session=True) as process:
            try: transcript,_=process.communicate(timeout=7100)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid,signal.SIGKILL);process.communicate();self.fail('filesystem regression watchdog')
        if '--record' in args:
            # Same stream as unittest bookkeeping, avoiding interleaved JSON.
            for line in transcript.splitlines():
                if line.startswith('FILESYSTEM_EVIDENCE '): print(line,file=sys.stderr,flush=True)
        print('\n'.join(line for line in transcript.splitlines()
                        if not line.startswith('FILESYSTEM_EVIDENCE '))[-16000:],flush=True)
        self.assertEqual(process.returncode,0,transcript[-16000:])

    def elaborate(self): self.worker('--elaborate')
    def elaborate_physical(self): self.worker('--physical','--elaborate')
    def elaborate_lane(self): self.worker('--lane','--elaborate')
    def test_hdl(self): self.worker()
    def test_physical_lane_synthesis(self): self.worker('--physical')
    def record(self): self.worker('--record')
    def record_physical(self): self.worker('--record','--physical')
