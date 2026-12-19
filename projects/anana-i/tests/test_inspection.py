"""Independent ABI oracle and protected-fabric inspection tests."""
import json
import unittest
from functools import lru_cache
import pypeline as p
from anana_i.authority import guard_t, catalog_t, transition
from anana_i.channels import request_t
from anana_i.crossbar import make_crossbar, attestation_t, dispatch_t, service_response_t, service_payload_t
from anana_i.inspection import advance, encoder_t
from anana_i.inspection_host import decode_inspection, InspectionError
from anana_i.topology import Topology, Port, Source, Route, address
from test_authority import bootstrap, frame, ref
from crossbar_vectors import cancel, hex_row

p.make_uint_t = lru_cache(None)(p.make_uint_t)
p.make_int_t = lru_cache(None)(p.make_int_t)
from inspection_config import TOPOLOGY

INPUTS = [('requests', request_t[2]), ('valid', p.uint1_t[2]), ('attest', attestation_t[2]),
    ('controls', request_t[2]), ('control_valid',p.uint1_t[2]), ('response_ready',p.uint1_t[2]),
    ('payload_ready',p.uint1_t[2]), ('admissible',p.uint1_t[3]), ('service_ready',p.uint1_t[3]),
    ('responses',service_response_t[3]), ('response_valid',p.uint1_t[3]), ('payloads',service_payload_t[3]),
    ('payload_valid',p.uint1_t[3]), ('new_domain',p.uint64_t), ('fenced_reset',p.uint1_t), ('guards',guard_t[3])]
_, RESULT = make_crossbar(TOPOLOGY, secured=True, lifecycle_sources=((4,),))
OUTPUTS = [('result', RESULT)]


def encoded(state, all_rows=True, app=10, domain=101):
    s=p.sim_zero(encoder_t); out=bytearray()
    for _ in range(100000):
        if s.length:
            out.extend(int(s.chunk).to_bytes(32,'little')[:int(s.length)])
        if s.phase == 255 and not s.length:
            return bytes(out)
        s=p.sim_call(advance,s,state,domain,app,1,all_rows,1,1)
    raise AssertionError('encoder watchdog')


class Harness:
    def __init__(self, folder=None, budget=4000000):
        p.sim_reset()
        self.router,_=make_crossbar(TOPOLOGY, secured=True, lifecycle_sources=((4,),), inspection_budget=budget)
        self.domain=101; self.folder=folder; self.cycles=0
        self.vectors=(folder/'vectors.txt').open('w') if folder else None
        self.trace=(folder/'native.txt').open('w') if folder else None
        self.responses=[[],[]]; self.data=[bytearray(),bytearray()]; self.old=None
        self.pending={}
        self.step(fenced_reset=1,new_domain=self.domain); self.step()

    def inputs(self):
        x={name:p.sim_zero(kind) for name,kind in INPUTS}
        x.update(response_ready=[1,1], payload_ready=[1,1], service_ready=[1]*3, admissible=[1]*3)
        x['attest']=[attestation_t(source=address((4,)),endpoint=1,domain=self.domain), attestation_t(source=address((3,)),endpoint=1,domain=self.domain)]
        return x

    def step(self, **kw):
        x=self.inputs(); x.update(kw)
        o=p.sim_call(self.router,*(x[n] for n,_ in INPUTS))
        if x['fenced_reset']:
            self.old=None
            self.pending.clear()
        else:
            if self.old:
                old,prev=self.old
                for i in range(2):
                    for val,rec,ready in [('payload_valid','payload','payload_ready'),('response_valid','response','response_ready')]:
                        if getattr(prev,val)[i] and not old[ready][i]:
                            assert getattr(o,val)[i] and getattr(o,rec)[i]==getattr(prev,rec)[i], ('stall stability',i,val)
            for i in range(2):
                if o.payload_valid[i] and x['payload_ready'][i]:
                    r,count,last=self.pending[i]
                    assert not last and o.payload[i].transaction==r.transaction
                    self.pending[i]=(r,count+1,int(o.payload[i].last))
                    self.data[i].append(int(o.payload[i].data))
                if o.response_valid[i] and x['response_ready'][i]:
                    r,count,last=self.pending.pop(i)
                    reply=o.response[i]
                    assert reply.transaction==r.transaction and reply.length==count
                    assert (reply.status==0 and (not count or last)) or (reply.status!=0 and not count)
                    self.responses[i].append(reply)
                if o.request_ready[i]:
                    assert i not in self.pending
                    self.pending[i]=(x['requests'][i],0,0)
            self.old=x,o
        if self.vectors:
            self.vectors.write(hex_row(x, INPUTS)+hex_row({'result':o},OUTPUTS)); self.trace.write(hex_row({'result':o},OUTPUTS))
        self.cycles+=1
        return o

    def submit(self,r,port=0,attest=None):
        x=self.inputs(); x['requests'][port]=r; x['valid'][port]=1
        if attest is not None: x['attest'][port]=attest
        for _ in range(32):
            if self.step(**x).request_ready[port]: return
        raise AssertionError('admission watchdog')

    def receive(self,port,status,limit=20000,**kw):
        before=len(self.responses[port])
        for _ in range(limit):
            o=self.step(**kw)
            assert not o.fault, hex(int(o.fault))
            if len(self.responses[port])>before:
                r=self.responses[port][-1]; assert int(r.status)==status,(r,status)
                return r
        raise AssertionError(('terminal watchdog',port,status))

    def admin(self,r,status=0,protected=False,port=0):
        self.submit(r,port); x=self.inputs(); x['guards'][1]=p.sim_zero(guard_t)._replace(inspection_admin=protected)
        x['response_ready']=[0,0]; self.step(**x)
        return self.receive(port,status)

    def inspect(self,r,port,status,expected=None):
        self.data[port].clear(); self.submit(r,port); result=self.receive(port,status)
        assert result.length==len(self.data[port])
        if expected is not None: assert bytes(self.data[port])==expected,(self.data[port],expected)
        return result

    def close(self):
        if self.vectors: self.vectors.close(); self.trace.close()


def directed(folder=None, short=False):
    h=Harness(folder); b=ref.Broker(101); q=(10,1)
    all_r=frame(17); self_r=frame(16)
    h.inspect(all_r,0,3,b'')  # root is not implicitly authorized
    h.admin(frame(48)); b.register(b.root,q)
    h.inspect(all_r,1,3,b'')
    if not short:
        # Ordinary file permission with the SAME name is not a broker permission.
        h.admin(frame(32,name=b'@inspection',rights=1)); b.install(b.root,ref.Grant(q,(2,b'@inspection',None),1))
        h.inspect(all_r,1,3,b'')
    h.admin(frame(32,name=b'@inspection',rights=1),protected=True); b.install(b.root,ref.Grant(q,(5,b'@inspection',None),1))
    h.admin(frame(34,name=b'@inspection',rights=1),status=3,protected=True)
    h.data[1].clear(); expected=b.inspect(q,True); h.submit(all_r,1)
    # A lifecycle transition during preflight does not change the captured dump.
    h.admin(frame(50,session=7)); b.begin(q,7)
    for _ in range(4000):
        o=h.step(payload_ready=[1,0])
        if o.payload_valid[1]: break
    else: raise AssertionError('inspection offer watchdog')
    for _ in range(8): h.step(payload_ready=[1,0])
    result=h.receive(1,0); assert bytes(h.data[1])==expected,(h.data[1],expected)
    decode_inspection(expected,domain=101,epoch=int(result.epoch))
    if not short:
        # Spoofed principal metadata/endpoint/domain cannot enter inspection.
        h.submit(all_r._replace(subject_application=1),1); h.receive(1,1)
        h.submit(all_r,1,attestation_t(source=address((4,)),endpoint=1,domain=101)); h.receive(1,3)
        h.inspect(all_r._replace(endpoint_incarnation=2),1,4,b'')
        h.inspect(all_r._replace(domain=99),1,4,b'')
        h.inspect(self_r,0,0,b.inspect(b.root))
        h.inspect(self_r,1,0,b.inspect(q))
        h.data[1].clear(); h.submit(all_r,1)
        h.admin(frame(33,name=b'@inspection',rights=1),protected=True); b.revoke(b.root,q,(5,b'@inspection',None),1)
        h.receive(1,3); assert not h.data[1]
        h.submit(self_r,1); x=h.inputs(); x['controls'][1]=cancel(p.sim_zero(dispatch_t)._replace(request=self_r)); x['control_valid'][1]=1; h.step(**x); h.receive(1,13)
        h.inspect(all_r,1,3,b'')
        h.domain=202; h.step(fenced_reset=1,new_domain=202); h.step()
        h.inspect(self_r,1,4,b'')
        h.admin(frame(48)._replace(domain=202)); h.inspect(all_r._replace(domain=202),1,3,b'')
    h.close(); return h.cycles


class InspectionTests(unittest.TestCase):
    def test_golden_and_decoder(self):
        p.sim_reset(); s=bootstrap(); b=ref.Broker(101); q=(10,1)
        def action(r, f, catalog=0, protected=False):
            nonlocal s
            c=catalog_t(valid=1,domain=101,name=r.name,current=catalog)
            result=p.sim_call(transition,s,r,1,1,1,c,protected); self.assertEqual(result.status,0); s=result.state; f()
        action(frame(48),lambda:b.register(b.root,q))
        action(frame(50,session=12),lambda:b.begin(q,12))
        raw='a\n\"\\\x7fé😀'.encode(); obj=bytes(range(1,17))
        b.bindings[(2,raw)]=obj
        action(frame(32,name=raw,selector=2,object=int.from_bytes(obj,'little'),rights=3,session=12,lifetime=1,conditions=1),lambda:b.install(b.root,ref.Grant(q,(2,raw,obj),3,1,12)),int.from_bytes(obj,'little'))
        action(frame(34,name=raw,rights=3),lambda:b.delegate(b.root,q,(2,raw),3))
        action(frame(32,name=b'@inspection',rights=1),lambda:b.install(b.root,ref.Grant(q,(5,b'@inspection',None),1)),protected=True)
        action(frame(52,control=1),lambda:b.environment(q,0,True))
        for all_rows,app in [(False,10),(False,1)]:
            want=b.inspect((app,1)); got=encoded(s,all_rows,app); self.assertEqual(got,want); decode_inspection(got,self_subject=(app,1))
        expected=encoded(s,True); decode_inspection(expected)
        for bad in [expected[:-1],expected+b' ',expected.replace(b'"version":2',b'"version":1'),expected.replace(b'"epoch":',b'"pointer":')]:
            with self.assertRaises(InspectionError): decode_inspection(bad)

    def test_fabric(self):
        directed()

    def test_range_deadline_and_protected_names(self):
        h=Harness(); h.admin(frame(48)); h.admin(frame(32,name=b'@inspection',rights=1),protected=True)
        # Worst-case ASCII escapes expand legally encoded names beyond 8191 bytes.
        for i in range(31):
            h.admin(frame(32,name=bytes([1+(i%7)])*32,rights=31),port=0)
        for i in range(32):
            h.admin(frame(34,name=bytes([1+(i%7)])*32,rights=31),port=0)
        h.inspect(frame(17),1,9,b'')
        self.assertTrue(h.step().idle)
        # A fresh run with an intentionally short budget fails closed and
        # retains reservation until the acknowledged isolated reset.
        h=Harness(budget=4); h.submit(frame(16),0)
        for _ in range(6): o=h.step()
        self.assertEqual(o.fault,0x405); self.assertFalse(o.idle)
        self.assertFalse(any(o.payload_valid)); self.assertFalse(any(o.request_ready))
        h.domain=202; h.step(fenced_reset=1,new_domain=202); self.assertTrue(h.step().idle)
        h=Harness(); h.admin(frame(48));
        for reserved in (b'@anana-authority-v2',b'@anana-capabilities-v1'):
            h.admin(frame(32,name=reserved,rights=31))
            h.inspect(frame(1,name=reserved,length=1),1,3,b'')
        # An allowed ordinary alias still cannot disclose until the trusted
        # verified mount certifies the complete result unprotected.
        h.admin(frame(32,name=b'alias',rights=1)); r=frame(1,name=b'alias',length=1)
        h.submit(r,1); o=h.step(); d=o.service[0]
        c=catalog_t(valid=1,domain=101,name=r.name,current=7)
        x=h.inputs(); x['guards'][0]=p.sim_zero(guard_t)._replace(catalog=c,commit=1,ticket=d.ticket,domain=101,transaction=r.transaction,selected=7)
        o=h.step(**x); self.assertTrue(o.commit_ready[0]); self.assertEqual(o.commit_status[0],3); h.receive(1,3)

    def test_hdl(self):
        import subprocess, sys
        from pathlib import Path
        result=subprocess.run([sys.executable,str(Path(__file__).with_name('inspection_regression.py'))],timeout=1600)
        self.assertEqual(result.returncode,0)

    def record(self):
        import subprocess, sys
        from pathlib import Path
        subprocess.run([sys.executable,str(Path(__file__).with_name('inspection_regression.py')),'--record'],timeout=1600,check=True)
