"""Span ownership and text lifetimes in the native, font-independent Y engine."""
import random
import unittest

from tests.python.test_hardware import AVAILABLE, HardwareTests as _Base
from fpga.demand import Program
from fpga.demand_compile import compile_scene, reference_scene, unpack_text, pack_edge
from tests.python.test_demand_compile import scene

if AVAILABLE:
    import pypeline as p
    from fpga.endpoint_sort import pack_sort_key
    from fpga.demand_y import make_demand_y, y_upload_t, bank_edge_response_t
    from fpga.demand_x import x_command_t, SOLID, TEXT, END, TEXT_LEAD


class DemandYHardwareTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not AVAILABLE:
            raise unittest.SkipTest('requires pinned native runtime')

    def setUp(self):
        _Base.setUp(self)

    def check(self, spec, rows, stalls=False, banked=False):
        image = compile_scene(spec)
        reader = make_demand_y(image, banked=banked)
        upload = p.sim_zero(y_upload_t)
        model = Program(reference_scene(image))
        all_texts = sorted((n for events in model.events.values() for op, n in events
                            if op == 'ENTER' and n.text), key=lambda n: (n.layer, n.order))
        descriptors = {n.key: unpack_text(w) for n, w in zip(all_texts, image.texts)}
        rng = random.Random(85)
        measurements = {}
        for row in rows:
            model.advance(row)
            expected = []
            for ins in model.instructions():
                kw = dict(op=SOLID, length=ins.right-ins.left, layer=ins.layer,
                          background=0, text_start=0, text_end=0, text_width=0,
                          skip=0, row_y=0, paint_x=ins.left)
                if ins.op == 'TEXT':
                    n = ins.node
                    d = descriptors[n.key]
                    kw.update(op=TEXT, background=ins.background, text_start=d['first'],
                              text_end=d['end'], text_width=n.width, skip=ins.left-n.left,
                              row_y=n.row, issue_x=max(0, ins.left-TEXT_LEAD))
                expected.append(tuple(x_command_t(**kw)))
            expected.append(tuple(p.sim_zero(x_command_t)._replace(op=END)))
            keys = sorted(pack_sort_key(word,i) for i,word in enumerate(image.edges)
                          if ((word >> 25) & 2047) <= row < ((word >> 36) & 2047))
            response = p.sim_zero(bank_edge_response_t)
            addresses = []

            def tick(start, take):
                nonlocal response
                if not banked:
                    return p.sim_call(reader,row,len(image.edges),upload,start,0,take)
                result = p.sim_call(reader,row,len(keys),upload,start,0,take,7,11,response)
                response = p.sim_zero(bank_edge_response_t)
                if result.read:
                    address = int(result.address)
                    self.assertEqual(address,len(addresses))
                    self.assertLess(address,len(keys))
                    addresses.append(address)
                    response = bank_edge_response_t(valid=1,key=keys[address],row=row,frame=7,generation=11)
                return result.output

            tick(1,0)
            actual, held = [], None
            for cycle in range(10000):
                take = int(not stalls or rng.randrange(3) != 0)
                out = tick(0,take)
                packet = tuple(int(v) for v in out.command)
                self.assertFalse(out.error)
                if held is not None:
                    self.assertTrue(out.valid)
                    self.assertEqual(packet, held)
                held = packet if out.valid and not take else None
                if out.valid and take:
                    actual.append(packet)
                if out.done:
                    self.assertEqual(actual, expected, f'row {row}')
                    measurements[row] = cycle+1
                    if banked:
                        self.assertEqual(len(addresses),len(keys))
                        print(f'Banked compositor row={row} endpoints={len(keys)} clocks={cycle+1}',flush=True)
                    break
            else:
                self.fail('Y engine did not finish')
        return measurements

    def test_ownership_coalescing_and_end_text_lifetime(self):
        texts = [dict(x=10, y=2, w=80, h=4, layer=8, buffer_ptr='a'),
                 dict(x=0, y=0, w=100, h=80, layer=5, buffer_ptr='b')]
        shapes = [dict(x=0, y=0, w=1920, h=1080, layer=2),
                  dict(x=30, y=0, w=20, h=1080, layer=9),
                  dict(x=15, y=0, w=5, h=1080, layer=1)]
        self.check(scene(texts, shapes, {'a': 'A', 'b': 'BB'}), [0, 2, 3, 6, 80], stalls=True)

    def test_negative_origins_and_direct_text_row_indices(self):
        t = dict(x=-7, y=-3, w=100, h=108, layer=8, buffer_ptr='a')
        self.check(scene([t], buffers={'a': 'AV\nB'}), [0, 32, 36, 72, 105])

    def test_same_layer_rectangles_reference_counts_and_text_ties(self):
        rects = [dict(x=x, y=0, w=20, h=4, layer=3) for x in (0, 5, 10)]
        texts = [dict(x=x, y=0, w=15, h=4, layer=8, buffer_ptr=str(x)) for x in (0, 7)]
        self.check(scene(texts, rects, {'0': 'A', '7': 'B'}), [0, 3, 4])

    def test_empty_scene_emits_background_and_end(self):
        self.check(scene(), [0, 1079])

    def test_banked_source_text_occlusion_and_stalls(self):
        texts = [dict(x=-7,y=-3,w=100,h=72,layer=8,buffer_ptr='a'),
                 dict(x=15,y=2,w=60,h=4,layer=8,buffer_ptr='b')]
        shapes = [dict(x=0,y=0,w=1920,h=1080,layer=2),
                  dict(x=30,y=0,w=20,h=1080,layer=9),
                  dict(x=10,y=0,w=80,h=80,layer=2)]
        self.check(scene(texts,shapes,{'a':'AV\nB','b':'AB'}),[0,2,3,6,36,80,1079],stalls=True,banked=True)

    def test_banked_empty_row(self):
        self.check(scene(),[0,1079],banked=True)

    def test_independent_overlap_lanes_against_reference(self):
        from fpga.demand_y import streaming_overlap, uint25_t
        counts=[0]*64
        texts=set()
        rng=random.Random(691)
        def tick(layer=0,entering=0,is_text=0,source=0,start=0,apply=1):
            endpoint=uint25_t((layer<<11)|(entering<<17)|(is_text<<18)|(source<<19))
            actual=p.sim_call(streaming_overlap,start,apply,endpoint)
            self.assertEqual(int(actual.solids),1|sum(1<<i for i in range(1,64) if counts[i]))
            self.assertEqual(int(actual.texts),sum(1<<i for i in texts))
            error=False
            if start:
                counts[:]=[0]*64
                texts.clear()
            elif apply:
                if is_text:
                    error=bool(entering)==(source in texts)
                    if not error:
                        if entering:texts.add(source)
                        else:texts.remove(source)
                elif layer==0:
                    error=True
                elif entering:
                    error=counts[layer]==256
                    if not error:counts[layer]+=1
                else:
                    error=counts[layer]==0
                    if not error:counts[layer]-=1
            self.assertEqual(bool(actual.error),error)
        tick(start=1)
        for _ in range(257):tick(layer=63,entering=1)
        for _ in range(257):tick(layer=63,entering=0)
        for i in range(1,64):tick(layer=i,entering=1)
        for i in range(64):tick(is_text=1,source=i,entering=1)
        tick(start=1,layer=63,entering=1)
        for i in range(1,64):tick(layer=i,entering=0)
        for _ in range(1000):
            tick(layer=rng.randrange(64),entering=rng.randrange(2),
                 is_text=rng.randrange(2),source=rng.randrange(64),
                 start=int(rng.randrange(89)==0),apply=int(rng.randrange(5)!=0))
        tick(apply=0)

    def test_banked_full_capacity_and_same_layer_overlap(self):
        reader = make_demand_y(banked=True)
        upload = p.sim_zero(y_upload_t)
        # All 256 descriptors overlap on one layer, including identical
        # boundaries. Deliberately encode lifetimes that exclude this row:
        # the published bank is already filtered, so they are irrelevant.
        keys = sorted(pack_sort_key(pack_edge(x,3,start,0,0,0,1),2*i+side)
                      for i in range(256) for side,(x,start) in enumerate(((0,1),(20,0))))
        response = p.sim_zero(bank_edge_response_t)
        addresses = [];commands=[];read_cycles=[]
        p.sim_call(reader,4,512,upload,1,0,0,8,9,response)
        for cycle in range(10000):
            result = p.sim_call(reader,4,512,upload,0,0,1,8,9,response)
            response = p.sim_zero(bank_edge_response_t)
            if result.read:
                address = int(result.address)
                self.assertEqual(address,len(addresses))
                self.assertLess(address,512)
                addresses.append(address)
                read_cycles.append(cycle)
                response = bank_edge_response_t(valid=1,key=keys[address],row=4,frame=8,generation=9)
            out = result.output
            self.assertFalse(out.error,f'clock {cycle}')
            if out.valid:
                commands.append((int(out.command.op),int(out.command.length),int(out.command.layer)))
            if out.done:
                break
        else:
            self.fail('full-capacity bank did not drain')
        self.assertEqual(len(addresses),512)
        self.assertEqual(commands,[(int(SOLID),20,3),(int(SOLID),1900,0),(int(END),0,0)])
        self.assertLessEqual(cycle+1,560,'coincident endpoints must use the streaming path')
        longest = current = 0
        previous = -2
        for clock in read_cycles:
            current = current+1 if clock==previous+1 else 1
            longest = max(longest,current)
            previous = clock
        self.assertGreaterEqual(longest,240)
        print(f'Longest consecutive endpoint read stream: {longest} clocks',flush=True)
        print(f'Banked compositor full capacity: 512 endpoints, 256 overlapping solids, {cycle+1} clocks',flush=True)

    def test_banked_missing_and_stale_response_faults(self):
        reader = make_demand_y(banked=True)
        upload = p.sim_zero(y_upload_t)
        for wrong in ('missing','row','frame','generation'):
            response = p.sim_zero(bank_edge_response_t)
            p.sim_call(reader,4,2,upload,1,0,0,8,9,response)
            for cycle in range(1000):
                result = p.sim_call(reader,4,2,upload,0,0,1,8,9,response)
                response = p.sim_zero(bank_edge_response_t)
                if result.read:
                    response = bank_edge_response_t(valid=1,key=0,row=4,frame=8,generation=9)
                    if wrong == 'missing':
                        response = response._replace(valid=0)
                    else:
                        response = response._replace(**{wrong:int(getattr(response,wrong))+1})
                if result.output.error:
                    self.assertEqual(int(result.output.fault_kind),9,wrong)
                    break
            else:
                self.fail(f'{wrong} response was not rejected')
            p.sim_call(reader,4,2,upload,0,1,0,8,9,response)

    def test_banked_streaming_mixed_layers_and_coincident_boundaries(self):
        shapes = [dict(x=0,y=0,w=80,h=4,layer=1+i%63) for i in range(126)]
        shapes += [dict(x=80,y=1,w=40,h=2,layer=1+i%63) for i in range(63)]
        shapes += [dict(x=40,y=2,w=40,h=2,layer=63) for i in range(12)]
        self.check(scene(shapes=shapes),[0,1,2,3,4,1079],stalls=True,banked=True)

    def test_banked_cancel_discards_nonzero_overlap_counts(self):
        reader = make_demand_y(banked=True)
        upload = p.sim_zero(y_upload_t)
        keys = sorted(pack_sort_key(pack_edge(x,6,start,0,0,0,1),2*i+side)
                      for i in range(32) for side,(x,start) in enumerate(((0,1),(40,0))))
        response = p.sim_zero(bank_edge_response_t)
        p.sim_call(reader,0,len(keys),upload,1,0,0,1,1,response)
        issued = 0
        for cycle in range(40):
            result = p.sim_call(reader,0,len(keys),upload,0,0,1,1,1,response)
            response = p.sim_zero(bank_edge_response_t)
            self.assertFalse(result.output.error)
            if result.read:
                issued += 1
                response = bank_edge_response_t(valid=1,key=keys[int(result.address)],row=0,frame=1,generation=1)
        self.assertGreater(issued,8)
        self.assertLess(issued,len(keys))
        p.sim_call(reader,0,len(keys),upload,0,1,0,1,1,response)
        # Reuse the same layer in the next row. Retained physical counters
        # from the interrupted row must not prevent the last STOP clearing it.
        keys = [pack_sort_key(pack_edge(0,6,1,0,0,0,1),0),
                pack_sort_key(pack_edge(20,6,0,0,0,0,1),1)]
        response = p.sim_zero(bank_edge_response_t)
        p.sim_call(reader,1,2,upload,1,0,0,1,1,response)
        commands=[]
        for cycle in range(500):
            result = p.sim_call(reader,1,2,upload,0,0,1,1,1,response)
            response = p.sim_zero(bank_edge_response_t)
            if result.read:
                response = bank_edge_response_t(valid=1,key=keys[int(result.address)],row=1,frame=1,generation=1)
            out=result.output
            self.assertFalse(out.error)
            if out.valid:
                commands.append((int(out.command.op),int(out.command.length),int(out.command.layer)))
            if out.done:
                break
        else:
            self.fail('restarted row did not drain')
        self.assertEqual(commands,[(int(SOLID),20,6),(int(SOLID),1900,0),(int(END),0,0)])

    def test_banked_distinct_boundary_workload(self):
        # Nonoverlapping one-pixel solids deliberately defeat coalescing.
        # Unlike coincident groups, each distinct X boundary must resolve
        # a visible span. Measure this cost separately from read throughput.
        shapes=[dict(x=3*i+1,y=0,w=1,h=2,layer=1+i%63) for i in range(128)]
        measured = self.check(scene(shapes=shapes),[0,1,2],banked=True)
        self.assertLessEqual(measured[0],320)
        self.assertLessEqual(measured[1],320)

    def test_banked_pipelined_text_descriptor_order_and_backpressure(self):
        # Adjacent spans repeatedly change the selected text source and
        # background. Randomized TAKE must not lose an outstanding response.
        texts=[dict(x=30*i,y=0,w=48,h=32,layer=40+i%3,buffer_ptr=str(i))
               for i in range(30)]
        shapes=[dict(x=15*i,y=0,w=9,h=32,layer=1+i%20) for i in range(80)]
        buffers={str(i):'AVAB' for i in range(30)}
        self.check(scene(texts,shapes,buffers),[0,13,31,32],stalls=True,banked=True)

    def test_banked_distinct_boundaries_under_backpressure(self):
        shapes=[dict(x=3*i+1,y=0,w=1,h=2,layer=1+i%63) for i in range(128)]
        self.check(scene(shapes=shapes),[0,1,2],stalls=True,banked=True)

    def test_banked_full_capacity_streaming_bound(self):
        # Exercise the entire 512-record bank, without the legacy RD03
        # compiler's lower endpoint limit. Expected spans come from direct
        # per-pixel layer coverage, not the hardware overlap algorithm.
        rng = random.Random(187)
        fixtures = [
            [(3*i+1,3*i+2,1+i%63) for i in range(256)],
            [(0,20,1+i%63) for i in range(256)],
        ]
        for _ in range(4):
            intervals=[]
            for i in range(256):
                left=rng.randrange(1920)
                right=rng.randrange(left+1,1921)
                intervals.append((left,right,rng.randrange(1,64)))
            fixtures.append(intervals)
        reader=make_demand_y(banked=True)
        upload=p.sim_zero(y_upload_t)
        for row,intervals in enumerate(fixtures):
            keys=sorted(pack_sort_key(pack_edge(x,layer,start,0,0,0,8),2*i+side)
                        for i,(left,right,layer) in enumerate(intervals)
                        for side,(x,start) in enumerate(((left,1),(right,0))))
            reference=bytearray(1920)
            for left,right,layer in sorted(intervals,key=lambda v:v[2]):
                reference[left:right]=bytes([layer])*(right-left)
            expected=[]
            left=0
            for right in range(1,1921):
                if right==1920 or reference[right]!=reference[left]:
                    expected.append((int(SOLID),right-left,reference[left],left))
                    left=right
            expected.append((int(END),0,0,0))
            response=p.sim_zero(bank_edge_response_t)
            p.sim_call(reader,row,len(keys),upload,1,0,0,1,1,response)
            addresses=[];commands=[]
            for cycle in range(2000):
                result=p.sim_call(reader,row,len(keys),upload,0,0,1,1,1,response)
                response=p.sim_zero(bank_edge_response_t)
                if result.read:
                    address=int(result.address)
                    self.assertEqual(address,len(addresses))
                    self.assertLess(address,len(keys))
                    addresses.append(address)
                    response=bank_edge_response_t(valid=1,key=keys[address],row=row,frame=1,generation=1)
                out=result.output
                self.assertFalse(out.error,(row,cycle))
                if out.valid:
                    cmd=out.command
                    commands.append((int(cmd.op),int(cmd.length),int(cmd.layer),int(cmd.paint_x)))
                if out.done:
                    break
            else:
                self.fail('streaming bound fixture did not finish')
            self.assertEqual(len(addresses),512)
            self.assertEqual(commands,expected)
            self.assertLessEqual(cycle+1,len(keys)+24)
            print(f'Full capacity streaming bound fixture={row} endpoints={len(keys)} distinct_boundaries={len({x for a,b,_ in intervals for x in (a,b)})} commands={len(commands)} clocks={cycle+1}',flush=True)

    def test_banked_interrupted_take_progress_accounting(self):
        # Count receiver-ready clocks, not wall clocks. Long blocked bursts
        # deliberately fill the endpoint and resolver reservation queues.
        # This is a regression for the event-count proof, not the proof itself.
        rng=random.Random(382)
        intervals=[(3*i+1,3*i+2,1+i%63) for i in range(256)]
        keys=sorted(pack_sort_key(pack_edge(x,layer,start,0,0,0,8),2*i+side)
                    for i,(left,right,layer) in enumerate(intervals)
                    for side,(x,start) in enumerate(((left,1),(right,0))))
        expected=bytearray(1920)
        for left,right,layer in intervals:
            expected[left:right]=bytes([layer])*(right-left)
        reader=make_demand_y(banked=True)
        upload=p.sim_zero(y_upload_t)
        for row in range(4):
            response=p.sim_zero(bank_edge_response_t)
            p.sim_call(reader,row,len(keys),upload,1,0,0,1,1,response)
            pixels=bytearray();addresses=[];ready_clocks=0;held=None;ends=0
            for cycle in range(20000):
                if row==0:
                    take=int(cycle%2==0)
                elif row==1:
                    take=int(cycle%41>=32)
                elif row==2:
                    take=int(rng.randrange(8)==0)
                else:
                    take=int(cycle<120 or cycle>1500)
                ready_clocks+=take
                result=p.sim_call(reader,row,len(keys),upload,0,0,take,1,1,response)
                response=p.sim_zero(bank_edge_response_t)
                if result.read:
                    address=int(result.address)
                    self.assertEqual(address,len(addresses))
                    self.assertLess(address,512)
                    addresses.append(address)
                    response=bank_edge_response_t(valid=1,key=keys[address],row=row,frame=1,generation=1)
                out=result.output
                self.assertFalse(out.error,(row,cycle))
                cmd=out.command
                payload=tuple(int(getattr(cmd,k)) for k in ('op','length','layer','paint_x'))
                if held is not None:
                    self.assertTrue(out.valid)
                    self.assertEqual(payload,held)
                held=payload if out.valid and not take else None
                if out.valid and take:
                    if cmd.op==SOLID:
                        self.assertEqual(int(cmd.paint_x),len(pixels))
                        pixels.extend(bytes([int(cmd.layer)])*int(cmd.length))
                    else:
                        self.assertEqual(int(cmd.op),int(END))
                        ends+=1
                if out.done:
                    break
            else:
                self.fail('interrupted TAKE fixture timed out')
            self.assertEqual(len(addresses),512)
            self.assertEqual(pixels,expected)
            self.assertEqual(ends,1)
            self.assertLessEqual(ready_clocks,512+24)
            print(f'Interrupted TAKE mode={row} wall_clocks={cycle+1} ready_clocks={ready_clocks}',flush=True)
