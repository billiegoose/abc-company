"""Independent host-built flash stimuli and strict ABI v2 reference scoreboard."""
from hashlib import blake2s
from functools import lru_cache
import zlib
import pypeline as p
from test_interconnect_v2 import a as reference, flash_fixture
from anana_i.journal import make_journal, journal_t, query_t, uint512_t
from crossbar_vectors import hex_row, leaves

p.make_uint_t = lru_cache(None)(p.make_uint_t)
p.make_int_t = lru_cache(None)(p.make_int_t)
INPUTS = [(n, p.uint1_t) for n in ('reset', 'mount', 'query_valid')] + [('query', query_t)] + [(n, p.uint1_t) for n in ('cancel','flash_ready', 'block_valid', 'block_error')] + [('block_data', uint512_t)] + [(n, p.uint1_t) for n in ('row_ready', 'done_ready')]
OUTPUTS = [('result', journal_t)]
BASE = 0x240000


def digest(data):
    return blake2s(data, digest_size=16).digest()


def row(slot, name, data, status=255, start=None, h=None):
    return (slot, name, data, status, 0x250000 + slot*256 if start is None else start, h)


def mutate(flash, slot, index, value, crc=True):
    start = BASE+256+slot*64
    flash[start+index] = value
    if crc:
        flash[start+58:start+62] = zlib.crc32(flash[start:start+58]).to_bytes(4, 'little')
    return flash


class Harness:
    def __init__(self, folder=None):
        p.sim_reset()
        self.engine = make_journal()
        self.cycles = 0
        self.counts = dict(mounts=0, queries=0, index_blocks=0, blob_blocks=0)
        self.vectors = (folder/'vectors.txt').open('w') if folder else None
        self.trace = (folder/'native.txt').open('w') if folder else None
        self.pending = None
        self.prev = None
        self.flash = None
        self.index_reads = []
        self.mounted = False
        self.rows = []
        self.q = p.sim_zero(query_t)

    def step(self, **updates):
        x = dict(reset=0, mount=0, query_valid=0, query=self.q, cancel=0,
                 flash_ready=int(self.cycles % 7 != 0), block_valid=int(self.pending is not None),
                 block_error=0, block_data=self.pending or 0,
                 row_ready=int(self.cycles % 5 == 0), done_ready=int(self.cycles % 7 == 0))
        x.update(updates)
        o = p.sim_call(self.engine, *(x[n] for n,_ in INPUTS))
        if not x['reset']:
            if self.prev and not self.prev[0]['reset']:
                old, prev = self.prev
                for valid, ready, fields in [('flash_valid','flash_ready',('flash_address','flash_length')), ('row_valid','row_ready',('row',)), ('done','done_ready',('status','rows','digest','address','size'))]:
                    if getattr(prev,valid) and not old[ready]:
                        assert getattr(o,valid) and all(getattr(o,f)==getattr(prev,f) for f in fields), ('stall',valid)
            self.pending = None
            if o.flash_valid and x['flash_ready']:
                assert not x['block_valid'], 'overlapping flash reads'
                address, length = int(o.flash_address), int(o.flash_length)
                assert 1 <= length <= 64
                if not self.mounted:
                    assert length == 64 and address == BASE+64*len(self.index_reads) and address < 0x250000
                    self.index_reads.append(address)
                    self.counts['index_blocks'] += 1
                else:
                    assert any(lo <= address < hi and address+length <= hi for lo,hi in ((0x220000,0x240000),(0x250000,0x400000))), (hex(address),length)
                    self.counts['blob_blocks'] += 1
                self.pending = int.from_bytes(self.flash[address:address+length], 'little')
            if o.row_valid and x['row_ready']:
                self.rows.append(int(o.row).to_bytes(64,'little'))
            if o.done:
                assert int(o.rows) == len(self.rows)
                if o.status:
                    assert (not self.rows or o.status == 13) and not o.digest and not o.address and not o.size
        if self.vectors:
            out = hex_row({'result':o}, OUTPUTS)
            self.vectors.write(hex_row(x,INPUTS)+out)
            self.trace.write(out)
        self.prev = x,o
        self.cycles += 1
        return o

    def mount(self, flash):
        try:
            self.volume = reference.Volume(flash)
            expected = 0
        except reference.Fault as e:
            expected = reference.ABI['status'][e.name]
            self.volume = None
        self.pending = None
        self.mounted = False
        self.rows = []
        self.flash = flash
        self.index_reads = []
        self.step(reset=1)
        self.step(mount=1)
        for _ in range(4_000_000):
            o = self.step()
            assert not o.row_valid and not o.done
            if o.mounted or o.mount_status:
                assert o.mount_status == expected, (o.mount_status, expected, len(self.index_reads))
                assert bool(o.mounted) == (expected == 0)
                if o.mounted:
                    assert len(self.index_reads) == 1024
                else:
                    assert not o.query_ready
                self.mounted = bool(o.mounted)
                self.counts['mounts'] += 1
                return
        raise AssertionError('mount watchdog')

    def query(self, op, name, h=bytes(16), offset=0, count=100):
        assert self.mounted
        self.rows = []
        expected, rows, extent = 0, b'', (0,0,0)
        v = self.volume
        try:
            if op in (3,4):
                broker = reference.Broker(); principal = (3,1)
                broker.register(broker.root,principal)
                selector = (2,name,None)
                broker.install(broker.root,reference.Grant(principal,selector,reference.R['LIST']|reference.R['HISTORY']|reference.R['RECORD']))
                rows = v.rows(broker,principal,name,op==4,offset,count)
            else:
                if op == 1:
                    v.allowed(name)
                    latest = v.latest.get(name)
                    if not latest or latest['status'] != 255: raise reference.Fault('NOT_FOUND')
                    h = latest['digest']
                data = v.catalog(name,h)
                first = next(r for r in v.records if r['digest']==h and r['status'] in (255,253))
                extent = int.from_bytes(h,'little'),first['start'],len(data)
        except reference.Fault as e:
            expected = reference.ABI['status'][e.name]
        request = query_t(operation=op,name=int.from_bytes(name,'little'),name_length=len(name),digest=int.from_bytes(h,'little') if op==2 else 0,offset=offset if op>=3 else 0,count=count if op>=3 else 0)
        blob_before = self.counts['blob_blocks']
        assert self.step(query_valid=1,query=request).query_ready
        for _ in range(200000):
            o = self.step()
            if o.done:
                assert int(o.status) == expected, (op,name,h.hex(),o.status,expected)
                assert b''.join(self.rows) == rows, (op,name,len(self.rows),len(rows)//64)
                assert (int(o.digest),int(o.address),int(o.size)) == extent
                if op >= 3 or expected in (2,3,8,9):
                    assert self.counts['blob_blocks'] == blob_before, 'metadata or rejected selector accessed blob'
                # Ensure terminal hold and actual retirement before reuse.
                if self.cycles % 7 != 1:
                    self.step(done_ready=1)
                self.counts['queries'] += 1
                return
        raise AssertionError(('query watchdog',op,name))

    def interrupt(self, op, name, h=bytes(16), error=False):
        self.rows = []
        q = query_t(operation=op,name=int.from_bytes(name,'little'),name_length=len(name),digest=int.from_bytes(h,'little'),offset=0,count=10 if op==4 else 0)
        assert self.step(query_valid=1,query=q).query_ready
        for _ in range(10000):
            o = self.step(flash_ready=0,row_ready=0,done_ready=0)
            if (op == 4 and o.row_valid) or (op == 2 and o.flash_valid): break
        else: raise AssertionError('interrupt watchdog')
        if error:
            assert op == 2
            self.step(flash_ready=1,done_ready=0)
            self.step(block_error=1,done_ready=0)
        else:
            # A cancellation cannot withdraw an offered row or flash command.
            for _ in range(3): self.step(cancel=1,flash_ready=0,row_ready=0,done_ready=0)
            self.step(flash_ready=1,row_ready=1,done_ready=0)
        for _ in range(10000):
            o=self.step(done_ready=0)
            if o.done: break
        else: raise AssertionError('cancel/error retirement watchdog')
        assert o.status == (10 if error else 13), o
        assert len(self.rows) == (1 if op==4 else 0)
        self.step(done_ready=1)
        self.counts['queries'] += 1

    def hash_interruption(self, name, content, delayed=False):
        # One distinct-address retained object: the first blob read is the
        # hash message. Exercise in-flight cancellation or a boundary-latency
        # block without introspecting the implementation's internal phase.
        h = digest(content)
        q = query_t(operation=2,name=int.from_bytes(name,'little'),name_length=len(name),
                    digest=int.from_bytes(h,'little'),offset=0,count=0)
        self.rows = []
        assert self.step(query_valid=1,query=q).query_ready
        for _ in range(10000):
            o = self.step(flash_ready=0,done_ready=0)
            if o.flash_valid:
                break
        else:
            raise AssertionError('hash command watchdog')
        first = self.cycles-1
        assert o.flash_length == len(content)
        if delayed:
            for _ in range(63): self.step(flash_ready=0,done_ready=0)
        self.step(flash_ready=1,done_ready=0)
        block = self.pending
        assert block == int.from_bytes(content,'little')
        if delayed:
            while self.cycles < first+1719:
                o = self.step(block_valid=0,block_data=0,done_ready=0)
                assert not o.flash_valid and not o.done
            self.step(block_valid=1,block_data=block,done_ready=0)
            assert self.cycles-first == 1720
        else:
            self.step(done_ready=0)
            for _ in range(40):
                o = self.step(done_ready=0)
                assert not o.flash_valid and not o.done
            self.step(cancel=1,done_ready=0)
        for elapsed in range(730):
            o = self.step(done_ready=0)
            assert not o.flash_valid and not o.row_valid
            if o.done:
                break
        else:
            raise AssertionError('staged hash terminal watchdog')
        if delayed:
            assert o.status == 0 and int(o.digest) == int.from_bytes(h,'little')
            assert o.size == len(content)
        else:
            assert o.status == 13 and elapsed <= 1
        self.step(done_ready=1)
        self.counts['queries'] += 1
        # A fresh operation must not observe any stale compression result.
        self.query(2,name,h)

    def close(self):
        if self.vectors:
            self.vectors.close(); self.trace.close()
            self.vectors = self.trace = None


def directed(folder=None, full=True):
    t = Harness(folder)
    long = bytes(range(130)); old = b'old'; new = b'new'; name32 = '漢'.encode()*10+b'ab'; secret=b'private'
    h = digest(long)
    flash = flash_fixture([row(0,b'file',old,253),row(5,b'file',new),row(7,b'file',old,253),row(8,b'alias',old),
        row(9,b'deleted',b'dead',254),row(10,b'',b''),row(11,name32,long),row(12,b'other',long,253),
        row(13,b'empty',b'',start=0x23ffff),row(14,b'replaced',old),row(15,b'replaced',new,254),
        row(20,b'@anana-authority-v2',secret,253),row(21,b'private-alias',secret),
        row(22,b'overlap',secret[1:4],start=0x250000+20*256+1),row(23,b'overlap-alias',secret[1:4]),
        row(24,b'latest-hidden',old),row(25,b'latest-hidden',secret),row(26,b'exact64',bytes(range(64))),
        row(27,b'exact65',bytes(range(65))),row(28,b'bad-hash',b'wrong',h=b'x'*16),
        row(29,b'clash',b'A',h=b'y'*16),row(30,b'clash-alias',b'B',253,h=b'y'*16),
        row(31,b'length-clash',b'A',h=b'z'*16),row(32,b'length-clash-alias',b'BB',h=b'z'*16),
        row(33,b'zero',b'',h=bytes(16)),row(34,b'near-digest',long,h=h[:-1]+bytes([h[-1]^1])),row(1019,b'last',b'last')])
    # flash_fixture's optional digest parameter treats all-zero bytes as truthy (16 bytes).
    mutate(flash,100,0,1,False)  # torn slot, meaningless CRC
    t.mount(flash)
    for op,n in [(3,b'file'),(4,b'file'),(3,b'replaced'),(4,b'replaced'),(3,b''),(4,b''),(3,b'last'),(3,name32),(3,b'latest-hidden'),(4,b'latest-hidden'),(4,b'private-alias'),(4,b'overlap-alias'),(4,b'@anana-authority-v2')]:
        t.query(op,n)
    t.query(4,b'file',offset=1,count=1); t.query(4,b'file',offset=3); t.query(4,b'file',offset=4)
    t.query(3,b'file',count=101); t.query(3,b'file',offset=1); t.query(3,b'file',offset=2)
    for n,d in [(b'file',digest(old)),(b'alias',digest(old)),(b'absent',digest(old)),(name32,h),(b'other',h),(b'empty',digest(b'')),(b'',digest(b'')),(b'deleted',digest(b'dead')),(b'private-alias',digest(secret)),(b'overlap-alias',digest(secret[1:4])),(b'bad-hash',b'x'*16),(b'clash',b'y'*16),(b'length-clash',b'z'*16),(b'zero',bytes(16)),(b'near-digest',h[:-1]+bytes([h[-1]^1]))]:
        t.query(2,n,d)
    for n in [b'file',b'replaced',b'latest-hidden',b'exact64',b'exact65',b'empty',b'last']:
        t.query(1,n)
    t.interrupt(4,b'file'); t.interrupt(2,name32,h); t.interrupt(2,name32,h,error=True); t.query(2,name32,h)
    t.hash_interruption(b'exact64',bytes(range(64)))
    # Malformed committed entries; every mount is strict and fail-closed.
    for idx,val,crc in [(0,255,True),(55,33,True),(24,0,True),(25,0,True),(56,0,True),(57,0,True),(62,252,True),(58,0,False),(19,0x24,True),(22,0xff,True),(17,0xff,True)]:
        bad=flash_fixture([row(0,b'x',b'abc',start=0x23fffd if idx==17 else 0x250000)]) if idx==17 else flash_fixture([row(0,b'x',b'abc')])
        t.mount(mutate(bad,0,idx,val,crc))
    for name in [b'\xc0\x80',b'\xed\xa0\x80',b'\xf4\x90\x80\x80',b'\xe2\x82',b'\x80',b'\x00']:
        t.mount(flash_fixture([row(0,name,b'bad')]))
    bad=flash_fixture([]); bad[BASE+255]=0; t.mount(bad)
    # The canonical HDL trace covers every physical slot, all query classes,
    # strict parsing, conflicts, cancellation and the flash lane. The larger
    # all-committed stress suite continues natively without enormous HDL logs.
    trace_counts = dict(cycles=t.cycles,**t.counts)
    t.close()
    t.mount(flash_fixture([row(1019,b'delayed',bytes(range(64)))]))
    t.hash_interruption(b'delayed',bytes(range(64)),delayed=True)
    t.mount(flash_fixture([])); t.query(3,b'absent'); t.query(4,b'absent'); t.query(2,b'absent',digest(b''))
    if full:
        # The second protected namespace, including a deleted last slot,
        # empty/adjacent ranges and nontransitive overlap classification.
        start = 0x250000
        secret = b'1234'
        flash=flash_fixture([row(0,b'alias',secret,start=start+1024),
            row(4,b'overlap',b'34xy',start=start+2),row(5,b'adjacent',b'xyzz',start=start+4),
            row(7,b'empty',b'',start=start+2),row(8,b'overlap-alt',b'34xy',start=start+2048),
            row(1019,b'@anana-capabilities-v1',secret,254,start=start)])
        t.mount(flash)
        for name,content in [(b'alias',secret),(b'overlap',b'34xy'),(b'adjacent',b'xyzz'),(b'empty',b''),(b'overlap-alt',b'34xy'),(b'@anana-capabilities-v1',secret)]:
            t.query(4,name); t.query(2,name,digest(content))
        # Every physical slot committed, repeated digest at one immutable address.
        flash=flash_fixture([row(i,b'repeat',old,253 if i<1019 else 255,start=0x220000) for i in range(1020)])
        t.mount(flash); t.query(3,b'repeat'); t.query(4,b'repeat',count=100); t.query(4,b'repeat',offset=1000); t.query(4,b'repeat',offset=1019); t.query(4,b'repeat',offset=1020); t.query(4,b'repeat',offset=1021); t.query(2,b'repeat',digest(old))
        t.mount(mutate(flash,1019,56,0))
    t.close()
    return dict(cycles=t.cycles,**t.counts,trace=trace_counts)
