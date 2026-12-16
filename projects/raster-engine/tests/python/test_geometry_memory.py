"""Logical and cycle parity for padded whole-word synchronous memories."""
import random
import unittest
from tests.python.test_hardware import AVAILABLE, HardwareTests as _Base

if AVAILABLE:
    import pypeline as p
    from fpga.geometry_memory import make_data_ram,padded_word
    from ram import make_ram


@unittest.skipUnless(AVAILABLE,'requires pinned native runtime')
class GeometryMemoryHardwareTests(unittest.TestCase):
    setUp = _Base.setUp

    def check_memory(self,width,depth,ports):
        rng=random.Random(width+depth)
        elem=p.make_uint_t(width)
        init={0:(1<<width)-1,depth-1:rng.getrandbits(width),7:rng.getrandbits(width)}
        actor,_=make_data_ram(elem,depth,ports=ports,init=init)
        reference,_=make_ram(elem,depth,ports=ports,read_latency=1,init=init)
        memory=[init.get(i,0) for i in range(depth)]
        pending=[dict(addr=0,valid=0,**({'wr_data':0,'wr_en':0} if kind!='r' else {}),
                      **({'rd_data':0} if kind!='w' else {})) for kind in ports]
        for cycle in range(200):
            address=0 if cycle<4 else depth-1 if cycle<8 else rng.randrange(depth)
            requests=[]
            for i,kind in enumerate(ports):
                a=address if i==0 or cycle%3==0 else rng.randrange(depth)
                q=dict(addr=a,valid=int(cycle<8 or rng.randrange(4)!=0))
                if kind!='r':
                    q.update(wr_data=rng.getrandbits(width),wr_en=int(cycle%2==1))
                requests.append(q)
            args=[getattr(actor,f'p{i}_in_t')(**q) for i,q in enumerate(requests)]
            actual=p.sim_call(actor,*args)
            for i,expected in enumerate(pending):
                result=getattr(actual,f'p{i}')
                self.assertEqual({k:int(getattr(result,k)) for k in expected},expected,(width,ports,cycle,i))
            pending=[dict(q,**({'rd_data':memory[q['addr']]} if kind!='w' else {})) for q,kind in zip(requests,ports)]
            for q,kind in zip(requests,ports):
                if kind!='r' and q['valid'] and q['wr_en']:
                    memory[q['addr']]=q['wr_data']
        self.assertEqual(actor.latency,reference.latency)
        self.assertEqual(padded_word((1<<width)-1,width).bit_count(),width)
        for i in range((width+7)//8):
            self.assertFalse(padded_word((1<<width)-1,width)&(1<<(9*i+8)))

    def test_descriptor_and_event_storage(self):
        self.check_memory(251,256,('w','r'))
        self.check_memory(20,512,('w','r'))

    def test_dual_read_endpoint_and_curve_storage(self):
        self.check_memory(56,512,('rw','r'))
        self.check_memory(11,2048,('rw','r'))

    def test_candidate_and_survivor_storage(self):
        self.check_memory(112,256,('w','r'))
        self.check_memory(56,512,('w','r'))

    def test_static_and_single_port_storage(self):
        self.check_memory(20,512,('r',))
        self.check_memory(20,512,('rw',))

    def test_curve_boot_writes_every_address_before_ready(self):
        from fpga.demand_curve_boot import make_curve_boot
        words = tuple((i ^ (i >> 3)) & 3 for i in range(1024))
        boot = make_curve_boot(words)
        writes = []
        for cycle in range(1032):
            status = p.sim_call(boot)
            self.assertFalse(status.error)
            self.assertFalse(status.edge_write or status.text_write or status.palette_write or status.codepoint_write)
            if status.curve_write:
                self.assertFalse(status.ready)
                writes.append((int(status.index),int(status.data)))
            if status.ready:
                self.assertEqual(writes,list(enumerate(words)))
                self.assertFalse(status.curve_write)
        self.assertTrue(status.ready)
        self.assertEqual(writes,list(enumerate(words)))

    def test_writable_two_bit_curve_bram(self):
        self.check_memory(2,1024,('rw','r'))

    def test_writable_four_bit_curve_bram(self):
        self.check_memory(4,4096,('rw','r'))

    def test_rdc2_curve_boot_writes_all_4096_words(self):
        from fpga.demand_curve_boot import make_curve_boot
        from fpga.demand_curve_layout import RDC2_CURVES
        words = tuple((i ^ (i >> 4)) % 9 for i in range(4095)) + (8,)
        boot = make_curve_boot(words, layout=RDC2_CURVES)
        writes = []
        for cycle in range(4104):
            status = p.sim_call(boot)
            self.assertFalse(status.error)
            self.assertFalse(status.edge_write or status.text_write or status.palette_write or status.codepoint_write)
            if status.curve_write:
                self.assertFalse(status.ready)
                writes.append((int(status.index),int(status.data)))
            if status.ready:
                self.assertEqual(writes,list(enumerate(words)))
                self.assertFalse(status.curve_write)
        self.assertTrue(status.ready)
        self.assertEqual(writes,list(enumerate(words)))


class CurveCheckHardwareTests(unittest.TestCase):
    def exercise(self, wrong=None, missing=None, wrong_address=None):
        from fpga.demand_curve_check import make_curve_check
        import pypeline as p
        p.sim_reset()
        words = tuple((i ^ (i >> 3)) & 3 for i in range(1024))
        check = make_curve_check(words)
        valid = addr = data = 0
        requests = []
        for cycle in range(1032):
            result = p.sim_call(check, int(cycle >= 4), valid, addr, data)
            valid = int(result.read)
            addr = int(result.address)
            data = words[addr]
            if valid:
                requests.append(addr)
                if addr == wrong:
                    data ^= 1
                if addr == missing:
                    valid = 0
                if addr == wrong_address:
                    addr ^= 1
            if result.ready or result.error:
                return result, requests
        self.fail('curve check did not retire')

    def test_all_addresses_verified(self):
        result, requests = self.exercise()
        self.assertTrue(result.ready)
        self.assertFalse(result.error)
        self.assertEqual(requests,list(range(1024)))

    def test_wrong_word_rejected(self):
        result, _ = self.exercise(wrong=517)
        self.assertTrue(result.error)
        self.assertFalse(result.ready)

    def test_missing_response_rejected(self):
        result, _ = self.exercise(missing=517)
        self.assertTrue(result.error)
        self.assertFalse(result.ready)

    def test_wrong_address_rejected(self):
        result, _ = self.exercise(wrong_address=517)
        self.assertTrue(result.error)
        self.assertFalse(result.ready)

    def exercise_rdc2(self, *, corrupt=None, missing=None, alias=None):
        from fpga.demand_curve_check import make_curve_check
        from fpga.demand_curve_layout import RDC2_CURVES
        import pypeline as p
        p.sim_reset()
        words = tuple((i ^ (i >> 4)) % 9 for i in range(4095)) + (8,)
        check = make_curve_check(words, layout=RDC2_CURVES)
        valid = addr = data = 0
        requests = []
        for cycle in range(4108):
            result = p.sim_call(check, int(cycle >= 4), valid, addr, data)
            valid = int(result.read)
            addr = int(result.address)
            data = words[addr]
            if valid:
                requests.append(addr)
                if addr == corrupt:
                    data ^= 8
                if addr == missing:
                    valid = 0
                if addr == alias:
                    addr ^= 2048
            if result.ready or result.error:
                self.assertFalse(result.ready and result.error)
                if result.ready:
                    self.assertEqual(requests,list(range(4096)))
                for _ in range(4):
                    terminal = p.sim_call(check,1,0,0,0)
                    self.assertEqual(int(terminal.ready),int(result.ready))
                    self.assertEqual(int(terminal.error),int(result.error))
                    self.assertFalse(terminal.read)
                return result
        self.fail('RDC2 curve verification did not retire')

    def test_rdc2_all_addresses_verified(self):
        self.assertTrue(self.exercise_rdc2().ready)

    def test_rdc2_high_data_bit_corruption_rejected(self):
        self.assertTrue(self.exercise_rdc2(corrupt=4095).error)

    def test_rdc2_final_response_missing_rejected(self):
        self.assertTrue(self.exercise_rdc2(missing=4095).error)

    def test_rdc2_high_address_alias_rejected(self):
        self.assertTrue(self.exercise_rdc2(alias=3073).error)

    def test_rdc2_rejects_invalid_reference(self):
        from fpga.demand_curve_boot import make_curve_boot
        from fpga.demand_curve_check import make_curve_check
        from fpga.demand_curve_layout import RDC2_CURVES
        for factory in (make_curve_boot, make_curve_check):
            for words in ((9,),(-1,),(0,)*4097):
                with self.assertRaises(ValueError):
                    factory(words,layout=RDC2_CURVES)


class DescriptorBootHardwareTests(unittest.TestCase):
    def test_all_72_bits_written_and_read_back(self):
        from fpga.demand_descriptor_boot import make_descriptor_boot
        import pypeline as p
        p.sim_reset()
        rng = random.Random(812)
        words = tuple(rng.getrandbits(72) for _ in range(51)) + (0,)*13
        boot = make_descriptor_boot(words)
        for cycle in range(140):
            out = p.sim_call(boot,0,0,0,0,0)
            self.assertFalse(out.error)
            self.assertFalse(out.response.valid)
            if out.ready:
                break
        else:
            self.fail('descriptor initialization did not retire')
        self.assertGreaterEqual(cycle,128)
        for address in range(65):
            out = p.sim_call(boot,0,0,0,address%64,int(address<64))
            self.assertTrue(out.ready)
            self.assertFalse(out.error)
            if address:
                self.assertTrue(out.response.valid)
                self.assertEqual(int(out.response.data),words[address-1])

    def test_external_write_is_a_terminal_error(self):
        from fpga.demand_descriptor_boot import make_descriptor_boot
        import pypeline as p
        p.sim_reset()
        boot = make_descriptor_boot((1,2,3))
        p.sim_call(boot,0,0,1,0,0)
        out = p.sim_call(boot,0,0,0,0,0)
        self.assertTrue(out.error)
        self.assertFalse(out.ready)


class DescriptorFlashHardwareTests(unittest.TestCase):
    def exercise(self, missing=None, wrong_address=None, wrong_data=None, loader_error=False):
        from fpga.demand_descriptor_boot import make_descriptor_flash_boot
        import pypeline as p
        p.sim_reset()
        rng = random.Random(183)
        words = tuple(rng.getrandbits(72) for _ in range(51)) + (0,)*13
        boot = make_descriptor_flash_boot(words)
        for i, word in enumerate(words):
            if i == missing:
                continue
            # Exercise the gaps between nine-byte decoded records.
            for _ in range(8):
                result = p.sim_call(boot,0,0,0,0,0,0,0)
                self.assertFalse(result.ready)
            address = i ^ 1 if i == wrong_address else i
            data = word ^ (1 << 71) if i == wrong_data else word
            result = p.sim_call(boot,address,data,1,0,0,0,0)
            self.assertFalse(result.ready)
        for _ in range(70):
            result = p.sim_call(boot,0,0,0,0,0,1,int(loader_error))
            if result.ready or result.error:
                return boot, words, result
        self.fail('descriptor readback did not retire')

    def test_ordered_external_population(self):
        import pypeline as p
        boot, words, result = self.exercise()
        self.assertTrue(result.ready)
        self.assertFalse(result.error)
        for address in range(65):
            result = p.sim_call(boot,0,0,0,address%64,int(address<64),1,0)
            if address:
                self.assertTrue(result.response.valid)
                self.assertEqual(int(result.response.data),words[address-1])
        p.sim_call(boot,0,0,1,0,0,1,0)
        result = p.sim_call(boot,0,0,0,0,0,1,0)
        self.assertTrue(result.error)
        self.assertFalse(result.ready)

    def test_missing_final_word_rejected(self):
        _, _, result = self.exercise(missing=63)
        self.assertTrue(result.error)
        self.assertFalse(result.ready)

    def test_misordered_word_rejected(self):
        _, _, result = self.exercise(wrong_address=34)
        self.assertTrue(result.error)
        self.assertFalse(result.ready)

    def test_corrupted_high_byte_rejected(self):
        _, _, result = self.exercise(wrong_data=42)
        self.assertTrue(result.error)
        self.assertFalse(result.ready)

    def test_loader_failure_prevents_admission(self):
        _, _, result = self.exercise(loader_error=True)
        self.assertTrue(result.error)
        self.assertFalse(result.ready)


    def test_full_decoder_index_cannot_alias_destination(self):
        from fpga.demand_descriptor_boot import make_descriptor_flash_adapter
        from fpga.demand_loader import demand_load_t
        import pypeline as p
        p.sim_reset()
        adapter = make_descriptor_flash_adapter((123,))
        idle = p.sim_zero(demand_load_t)
        p.sim_call(adapter,idle._replace(index=64,data=123,text_write=1),0,0,0)
        out = p.sim_call(adapter,idle,0,0,0)
        self.assertTrue(out.error)
        self.assertFalse(out.ready)

    def test_competing_renderer_write_rejected(self):
        from fpga.demand_descriptor_boot import make_descriptor_flash_adapter
        from fpga.demand_loader import demand_load_t
        import pypeline as p
        p.sim_reset()
        adapter = make_descriptor_flash_adapter((123,))
        idle = p.sim_zero(demand_load_t)
        p.sim_call(adapter,idle,1,0,0)
        out = p.sim_call(adapter,idle,0,0,0)
        self.assertTrue(out.error)
        self.assertFalse(out.ready)
