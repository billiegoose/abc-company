"""Independent wire literals and byte-built MFS1 fixtures; no production imports."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys
import unittest
import zlib

HERE = Path(__file__).resolve().parents[1] / 'abi/v2'
spec = importlib.util.spec_from_file_location('anana_abi_v2', HERE / 'reference.py')
a = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = a
spec.loader.exec_module(a)


def request(op='READ', **fields):
    v = a.blank('request')
    v.update(version=2, transaction=3, opcode=a.O[op], destination=a.address((2,)),
             endpoint_incarnation=1, domain=1, selector=1, name_length=1, name=b'x'+bytes(31))
    v.update(fields)
    return v


def flash_fixture(rows):
    flash = bytearray(b'\xff'*0x400000)
    flash[0x240000:0x240100] = b'MFS1\x01\x40'+b'\xff'*250
    for slot, name, content, status, start, digest in rows:
        digest = digest or hashlib.blake2s(content, digest_size=16).digest()
        raw = bytearray(b'\xff'*64)
        raw[0] = 1
        raw[1:17] = digest
        raw[17:20] = start.to_bytes(3, 'little')
        raw[20:23] = len(content).to_bytes(3, 'little')
        raw[23:23+len(name)] = name
        raw[55] = len(name)
        raw[58:62] = zlib.crc32(raw[:58]).to_bytes(4, 'little')
        raw[62:64] = bytes([status, 0])
        flash[0x240100+slot*64:0x240140+slot*64] = raw
        flash[start:start+len(content)] = content
    return flash


class Cases(unittest.TestCase):
    def fault(self, expected, fn, *args, **kw):
        with self.assertRaises(a.Fault) as caught:
            fn(*args, **kw)
        self.assertEqual(caught.exception.name, expected)

    def broker(self):
        b = a.Broker()
        p,q = (3,1),(4,1)
        b.register(b.root,p); b.register(b.root,q)
        return b,p,q

    def test_schema_and_independent_golden_bytes(self):
        for frame, fields in a.ABI['frames'].items():
            self.assertEqual([(k,n) for k,n,_ in fields], a.LAYOUTS[frame])
            self.assertEqual(sum(n for _,n in a.LAYOUTS[frame]), a.ABI['frame_bytes'][frame])
        for vector in json.loads((HERE/'vectors.json').read_text()):
            with self.subTest(vector=vector['name']):
                raw = bytes.fromhex(vector['hex'])
                values = a.decode(vector['frame'], raw)
                self.assertEqual(a.encode(vector['frame'], values), raw)
                self.assertEqual(values['transaction'], vector['transaction'])
        self.assertEqual(a.encode('request',request(length=4)).hex(),
            '0203010101020000000000000100000001000000000000000178'+
            '00'*31+'00'*16+'000000000400'+'00'*49)

    def test_paths_and_malformed_fields(self):
        for p in [(1,),(255,1,2,3),(4,5)]:
            self.assertEqual(a.path_of(a.address(p)),p)
        for raw in [bytes(8),bytes.fromhex('0201000000000000'),bytes.fromhex('0101000000000001')]:
            self.fault('MALFORMED',a.path_of,raw)
        v = request()
        raw = bytearray(a.encode('request',v))
        for offset in [0,1,3,15,25+31,127]:
            bad=bytearray(raw); bad[offset]=255
            with self.assertRaises(a.Fault): a.decode('request',bad)
        for fields,err in [({'opcode':250},'UNSUPPORTED'),({'conditions':4},'MALFORMED'),
                           ({'length':8192},'RANGE'),({'selector':2},'UNSUPPORTED'),
                           ({'name':b'\xff'+bytes(31)},'MALFORMED')]:
            self.fault(err,a.encode,'request',request(**fields))
        self.fault('MALFORMED',a.decode,'response',bytes(31))
        self.fault('MALFORMED',a.decode,'payload',bytes([16,0,0]))

    def test_identity_routes_and_child_attestation(self):
        b,p,q=self.broker(); f=a.Fabric(b)
        f.routes.update({(4,1):1,(4,2):1}); f.high.update(f.routes)
        f.ingresses={(4,):(b.root,True,True),(4,1):(p,False,False),(4,2):(q,False,False)}
        self.assertEqual(f.authenticate((4,),(4,1),1,1),p)
        self.fault('DENIED',f.authenticate,(4,1),(4,2),1,1)
        self.fault('STALE',f.authenticate,(4,),(4,1),2,1)
        self.fault('STALE',f.authenticate,(4,),(4,1),1,2)
        self.fault('NO_ROUTE',f.route,(99,),1)
        self.fault('BUSY',f.rebind,(4,),[(4,)],False)
        f.rebind((4,),[(4,)],True)
        self.assertEqual(f.high[(4,1)],2)
        f.rebind((4,),[(4,),(4,1)],True)
        self.assertEqual(f.routes[(4,1)],3)
        f.high[(4,1)]=0xffffffff
        self.fault('EXHAUSTED',f.rebind,(4,),[(4,)],True)
        self.assertEqual(f.routes[(4,1)],3)

    def test_grants_not_handles_or_leases(self):
        b,p,q=self.broker(); sel=(2,b'x',None)
        self.assertFalse(b.authorized(b.root,sel,1))
        for who in (p,q): b.install(b.root,a.Grant(who,sel,1))
        self.assertEqual(b.leases,{})
        self.assertTrue(b.authorized(p,sel,1)); self.assertTrue(b.authorized(q,sel,1))
        b.revoke(b.root,p,sel,1)
        self.assertFalse(b.authorized(p,sel,1)); self.assertTrue(b.authorized(q,sel,1))
        b.retire(b.root,q)
        self.fault('STALE',b.register,b.root,q)
        b.register(b.root,(4,2)); self.assertFalse(b.authorized((4,2),sel,1))

    def test_admin_no_union_escalation_and_noncascading(self):
        b,p,q=self.broker(); n=(2,b'x'); sel=(*n,None)
        b.delegate(b.root,p,n,1); b.delegate(b.root,p,n,2)
        self.fault('DENIED',b.delegate,p,q,n,3)
        self.fault('DENIED',b.install,p,a.Grant(q,(2,b'y',None),1))
        b.delegate(p,q,n,1); b.install(p,a.Grant(q,sel,1))
        b.revoke_admin(b.root,p,n)
        self.assertTrue(b.authorized(q,sel,1)); self.assertTrue(b.can_admin(q,n,1))
        self.fault('DENIED',b.revoke_admin,q,p,n)

    def test_sessions_conditions_snapshot_issuance(self):
        b,p,q=self.broker(); n=(2,b'x'); old=b'a'*16; new=b'b'*16
        b.bind(n,old); b.begin(p,1)
        b.install(b.root,a.Grant(p,(*n,old),1,1,1))
        self.assertFalse(b.authorized(p,(*n,old),1))
        b.environment(p,1,False); self.assertTrue(b.authorized(p,(*n,old),1))
        b.bind(n,new); self.assertEqual(b.resolve(p,(*n,old),1),old)
        self.fault('DENIED',b.install,b.root,a.Grant(q,(*n,old),1))
        b.end(p,1); self.assertFalse(b.authorized(p,(*n,old),1))
        self.fault('STALE',b.begin,p,1)
        self.fault('UNSUPPORTED',b.install,b.root,a.Grant(p,(*n,None),32))

    def test_future_event_contract_not_wire_service(self):
        b,p,q=self.broker(); sel=(2,b'x',None)
        b.install(b.root,a.Grant(p,sel,1,1)); b.environment(p,1,False)
        for _ in range(8): b.enqueue(p,sel,1)
        self.fault('EXHAUSTED',b.enqueue,p,sel,1)
        self.fault('NOT_FOUND',b.deliver,q)
        b.deliver(p); self.assertEqual(len(b.queue),7)
        b.environment(p,0,False); self.assertEqual(b.queue,[])
        b.environment(p,1,False); self.fault('NOT_FOUND',b.deliver,p)
        b.enqueue(p,sel,1); b.revoke(b.root,p,sel,1); self.assertEqual(b.queue,[])

    def test_mfs_named_snapshot_alias_history_and_recreation(self):
        old=hashlib.blake2s(b'old',digest_size=16).digest()
        flash=flash_fixture([(0,b'x',b'old',253,0x250000,None),
            (2,b'x',b'new',255,0x250100,None),(3,b'alias',b'old',255,0x250000,None),
            (4,b'deleted',b'old',254,0x250000,None),(5,b'empty',b'',255,0x250200,None)])
        v=a.Volume(flash); b,p,q=self.broker(); v.mount_bindings(b)
        for sel in [(2,b'x',None),(2,b'alias',None),(2,b'empty',None)]: b.install(b.root,a.Grant(p,sel,31))
        self.assertEqual(v.read(b,p,(2,b'x',None),0,3),b'new')
        # Existing snapshot was issued while old was current, before mount replacement.
        b.bind((2,b'x'),old); b.install(b.root,a.Grant(p,(2,b'x',old),3)); v.mount_bindings(b)
        self.assertEqual(v.read(b,p,(2,b'x',old),0,3),b'old')
        self.fault('DENIED',v.read,b,q,(2,b'x',old),0,3)
        self.fault('DENIED',v.open_hash,b,p,(2,b'alias',old))
        self.assertEqual(v.open_hash(b,p,(2,b'x',old))[:16],old)
        self.assertEqual(len(v.rows(b,p,b'x',True,0,100)),128)
        self.assertEqual(len(v.rows(b,p,b'x',False,0,100)),64)
        self.assertEqual(v.read(b,p,(2,b'empty',None),0,0),b'')
        self.fault('RANGE',v.read,b,p,(2,b'x',None),0xffffffff,1)
        self.fault('RANGE',v.rows,b,p,b'x',False,2,1)
        b.bind((2,b'x'),None); self.fault('NOT_FOUND',b.resolve,p,(2,b'x',None),1)
        b.bind((2,b'x'),old); self.assertEqual(b.resolve(p,(2,b'x',None),1),old)

    def test_protected_alias_extent_and_metadata(self):
        digest=hashlib.blake2s(b'secret',digest_size=16).digest()
        v=a.Volume(flash_fixture([(0,b'@anana-authority-v2',b'secret',253,0x250000,None),
            (1,b'alias',b'secret',255,0x250100,digest),
            (2,b'overlap',b'cre',255,0x250002,None),
            (3,b'adjacent',b'ok',255,0x250006,None)]))
        b,p,q=self.broker()
        for n in (b'alias',b'overlap',b'adjacent'): b.install(b.root,a.Grant(p,(2,n,None),31))
        self.assertEqual(v.rows(b,p,b'alias',False,0,1),b'')
        self.assertEqual(v.rows(b,p,b'overlap',False,0,1),b'')
        self.assertEqual(len(v.rows(b,p,b'adjacent',False,0,1)),64)
        self.fault('DENIED',v.catalog,b'alias',digest)
        self.fault('DENIED',v.rows,b,q,b'adjacent',False,0,1)
        b.install(b.root,a.Grant(q,(2,b'adjacent',None),4))
        self.fault('DENIED',v.rows,b,q,b'adjacent',False,0,1)

    def test_mfs_corruption_collision_torn_and_header(self):
        flash=flash_fixture([(0,b'x',b'a',255,0x250000,None)])
        bad=bytearray(flash); bad[0x240100]=2
        self.fault('CORRUPT',a.Volume,bad)
        bad[0x24013f]=255; self.assertEqual(a.Volume(bad).records,[])
        bad[0x240000]=0; self.fault('INVALID_HEADER',a.Volume,bad)
        digest=hashlib.blake2s(b'a',digest_size=16).digest()
        conflict=a.Volume(flash_fixture([(0,b'x',b'a',255,0x250000,digest),(1,b'y',b'b',253,0x250100,digest)]))
        self.fault('HASH_CONFLICT',conflict.catalog,b'x',digest)
        corrupt=a.Volume(flash_fixture([(0,b'x',b'b',255,0x250000,digest)]))
        self.fault('CORRUPT',corrupt.catalog,b'x',digest)

    def test_round_robin_backpressure_cancellation_and_fences(self):
        s=a.Scheduler(); req={i:((i+3,1),(2,),i,100,True) for i in range(4)}
        for i in range(4):
            self.assertEqual(s.admit(req),i)
            p=(i+3,1); t=s.active[p][2]
            t.advance(1,commit=True); s.retire(p)
        req[0]=((3,1),(2,),0,100,False)
        self.assertEqual(s.admit(req),1)
        t=s.active[(4,1)][2]; s.cancel((9,1),(2,),1,1); self.assertIsNone(t.status)
        s.cancel((4,1),(2,),1,2); self.assertEqual(s.retire((4,1)),('CANCELLED',0))
        released=[]; t=a.Transaction(10,lambda:released.append(1))
        self.fault('BUSY',t.offer_byte,23)
        t.advance(0,commit=True); t.offer_byte(23)
        t.advance(1,cancel=True); self.assertEqual(t.offered.beat,23)
        self.fault('BUSY',t.retire); t.accept_byte(); self.assertEqual(t.retire(),('OK',1))
        self.assertEqual(released,[1]); self.fault('BUSY',t.retire)
        t=a.Transaction(10); t.advance(10,commit=True); self.assertEqual(t.status,'DEADLINE')
        self.fault('BUSY',t.retire); t.retire(fenced=True)
        t=a.Transaction(10); t.advance(1,commit=True); t.advance(2,cancel=True)
        self.assertEqual(t.retire()[0],'OK')
        t=a.Transaction(10); t.advance(10); t.advance(4000010)
        self.assertTrue(t.reset_required); self.fault('BUSY',t.reset,False); t.reset(True)
        c=a.Channel(); c.offer(44)
        for _ in range(64): self.assertIsNone(c.step(False)); self.assertEqual(c.beat,44)
        self.fault('DEADLINE',c.step,False)

    def test_wire_dispatch_and_inspection(self):
        b,p,q=self.broker(); f=a.Fabric(b)
        f.routes[(4,1)]=1; f.ingresses[(4,1)]=(p,False,False)
        b.install(b.root,a.Grant(p,(2,b'x',None),1))
        v=a.Volume(flash_fixture([(0,b'x',b'hello',255,0x250000,None)])); v.mount_bindings(b)
        reply,data=a.dispatch(f,(4,1),(4,1),1,a.encode('request',request(length=5)),v)
        self.assertEqual(data,b'hello'); self.assertEqual(a.decode('response',reply)['length'],5)
        self.fault('DENIED',b.inspect,p,True)
        b.install(b.root,a.Grant(p,(5,b'@inspection',None),1))
        self.assertIn(b'grants',b.inspect(p,True)); self.assertNotIn(b'hello',b.inspect(p))
        self.assertFalse(a.Broker(2).authorized(p,(2,b'x',None),1))

class AdditionalCases(unittest.TestCase):
    fault = Cases.fault
    broker = Cases.broker
    def test_full_journal_utf8_and_multichunk(self):
        name = ('é'*16).encode('utf-8')
        content = bytes(range(256))*40
        digest = hashlib.blake2s(content,digest_size=16).digest()
        rows = [(i,name,content,253 if i<1019 else 255,0x250000,digest) for i in range(1020)]
        v=a.Volume(flash_fixture(rows)); b,p,q=self.broker(); v.mount_bindings(b)
        b.install(b.root,a.Grant(p,(2,name,None),31))
        self.assertEqual(len(v.records),1020)
        self.assertEqual(v.latest[name]['slot'],1019)
        self.assertEqual(v.read(b,p,(2,name,None),0,8191)+v.read(b,p,(2,name,None),8191,len(content)-8191),content)
        self.assertEqual(len(v.rows(b,p,name,True,920,100)),6400)
        self.assertEqual(v.rows(b,p,name,True,1020,100),b'')

    def test_result_staging_and_wrong_owner(self):
        sink=a.ResultSink(3); sink.payload(3,65,0)
        self.fault('MALFORMED',sink.payload,4,66,1)
        self.assertIsNone(sink.terminal(3,13,1)); self.assertEqual(sink.data,b'')
        sink=a.ResultSink(3); sink.payload(3,65,1)
        self.assertEqual(sink.terminal(3,0,1),b'A')
        self.fault('MALFORMED',sink.terminal,3,0,1)
        sink=a.ResultSink(3); sink.payload(3,65,0)
        self.fault('MALFORMED',sink.terminal,3,0,1)

    def test_exhaustion_atomic_and_metadata_not_authority(self):
        b,p,q=self.broker(); sel=(2,b'x',None)
        for _ in range(32): b.install(b.root,a.Grant(p,sel,4))
        before=b.inspect(p)
        self.fault('EXHAUSTED',b.install,b.root,a.Grant(p,sel,1))
        self.assertEqual(before,b.inspect(p)); self.assertFalse(b.authorized(p,sel,1))
        b.epoch=0xffffffff
        self.fault('EXHAUSTED',b.revoke,b.root,p,sel,4)
        self.assertTrue(b.authorized(p,sel,4))

    def test_committed_overflow_and_invalid_names(self):
        base=flash_fixture([(0,b'x',b'a',255,0x250000,None)])
        for field,value in [(slice(17,20),(0x3fffff).to_bytes(3,'little')),
                            (slice(23,24),b'\x00'),(slice(56,57),b'\x00')]:
            raw=bytearray(base[0x240100:0x240140]); raw[field]=value
            if field.start == 17: raw[20:23]=(2).to_bytes(3,'little')
            raw[58:62]=zlib.crc32(raw[:58]).to_bytes(4,'little')
            bad=bytearray(base); bad[0x240100:0x240140]=raw
            self.fault('CORRUPT',a.Volume,bad)

    def test_private_lifecycle_and_unsupported_features(self):
        b,p,q=self.broker(); f=a.Fabric(b); f.routes[(4,1)]=1; f.ingresses[(4,1)]=(p,False,False)
        fields=request('REGISTER',destination=a.address((6,)),selector=0,name_length=0,name=bytes(32),
                       subject_application=7,subject_incarnation=1)
        self.fault('DENIED',a.dispatch,f,(4,1),(4,1),1,a.encode('request',fields))
        self.fault('DENIED',b.install,b.root,a.Grant(p,(5,b'anything',None),1))
        b.retire(b.root,b.root)
        self.fault('STALE',b.register,b.root,(1,2))

class ReviewRegressions(unittest.TestCase):
    fault = Cases.fault
    broker = Cases.broker

    def staged_read(self, lifetime=0, conditions=0):
        b,p,_ = self.broker()
        f = a.Fabric(b)
        f.routes[(4,1)] = 1
        f.ingresses[(4,1)] = (p,False,False)
        v = a.Volume(flash_fixture([(0,b'x',b'secret',255,0x250000,None)]))
        v.mount_bindings(b)
        if lifetime: b.begin(p,lifetime)
        b.environment(p,conditions,False)
        b.install(b.root,a.Grant(p,(2,b'x',None),1,conditions,lifetime))
        t = a.stage_read(f,(4,1),(4,1),1,a.encode('request',request(length=6)),v)
        return b,p,f,t

    def test_no_disclosure_when_authority_changes_before_commit(self):
        for change in ('revoke','retire','session_end','condition','suspension','binding','domain'):
            with self.subTest(change=change):
                b,p,f,t = self.staged_read(lifetime=1,conditions=1)
                self.fault('BUSY',t.offer_next)
                self.fault('BUSY',t.offer_byte,115)
                self.fault('BUSY',t.accept_byte)
                if change == 'revoke': b.revoke(b.root,p,(2,b'x',None),1)
                elif change == 'retire': b.retire(b.root,p)
                elif change == 'session_end': b.end(p,1)
                elif change == 'condition': b.environment(p,0,False)
                elif change == 'suspension': b.environment(p,1,True)
                elif change == 'binding': b.bind((2,b'x'),b'z'*16)
                else: f.broker = a.Broker(2)
                t.advance(1,commit=True)
                self.assertIn(t.status,('DENIED','STALE'))
                self.assertFalse(t.committed)
                self.assertIsNone(t.offered.beat)
                self.assertEqual(t.count,0)
                self.fault('BUSY',t.offer_byte,115)
                self.fault('BUSY',t.accept_byte)
                self.assertEqual(t.retire()[1],0)

    def test_committed_read_keeps_stalled_bytes_and_precommit_cancel_exposes_none(self):
        b,p,f,t = self.staged_read()
        t.advance(1,commit=True)
        self.fault('BUSY',t.retire)  # terminal cannot precede the saved payload
        t.offer_next()
        self.assertIsNone(t.accept_byte(False))
        b.revoke(b.root,p,(2,b'x',None),1)
        t.advance(2,cancel=True)
        self.assertEqual(t.offered.beat,ord('s'))
        output=bytearray([t.accept_byte()])
        for _ in range(5):
            t.offer_next(); output.append(t.accept_byte())
        self.assertEqual(output,b'secret')
        self.assertEqual(t.retire(),('OK',6))
        b,p,f,t = self.staged_read()
        t.advance(1,cancel=True)
        t.advance(2,commit=True)
        self.fault('BUSY',t.offer_next)
        self.assertEqual(t.retire(),('CANCELLED',0))

    def test_missing_ancestors_reject_atomically(self):
        b,p,_ = self.broker(); f=a.Fabric(b)
        routes,high,ingresses = dict(f.routes),dict(f.high),dict(f.ingresses)
        self.fault('MALFORMED',f.rebind,(4,),[(4,),(4,1,2)],True)
        self.assertEqual((f.routes,f.high,f.ingresses),(routes,high,ingresses))
        f.rebind((4,),[(4,),(4,1),(4,1,2)],True)
        f.ingresses={(4,):(b.root,True,False),(4,1,2):(p,False,False)}
        self.assertEqual(f.authenticate((4,),(4,1,2),1,1),p)
        del f.routes[(4,1)]  # even corrupted trusted provisioning cannot route an orphan
        self.fault('NO_ROUTE',f.route,(4,1,2),1)
        self.fault('NO_ROUTE',f.authenticate,(4,),(4,1,2),1,1)

    def test_wire_route_precedes_service_validation(self):
        b,p,_ = self.broker(); f=a.Fabric(b)
        f.routes[(4,1)]=1; f.ingresses[(4,1)]=(p,False,False)
        for dest in ((99,),(2,1),(5,)):
            raw=a.encode('request',request(destination=a.address(dest)))
            self.assertEqual(a.path_of(a.decode('request',raw)['destination']),dest)
            self.fault('UNSUPPORTED' if dest==(5,) else 'NO_ROUTE',
                       a.dispatch,f,(4,1),(4,1),1,raw)
        f.rebind((2,),[(2,),(2,1)],True)
        raw=a.encode('request',request(destination=a.address((2,1))))
        self.fault('UNSUPPORTED',a.dispatch,f,(4,1),(4,1),1,raw)


if __name__ == '__main__':
    unittest.main()
