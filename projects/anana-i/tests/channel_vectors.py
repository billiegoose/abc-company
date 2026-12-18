"""Independent queue/packet scoreboard and reproducible adversarial stimulus."""
from collections import Counter, deque
from functools import lru_cache
import random
import re
import pypeline as p
from anana_i.channels import (request_t, response_t, payload_t, event_t,
                              framed_stream_t, make_elastic_buffer, make_framed_stream)

p.make_uint_t = lru_cache(None)(p.make_uint_t)
p.make_int_t = lru_cache(None)(p.make_int_t)
SEED = 119
RANDOM_CYCLES = 10000
TYPES = [request_t, response_t, payload_t, event_t, request_t]


def leaves(kind, prefix):
    if hasattr(kind, '_fields'):
        return [leaf for field in kind._fields
                for leaf in leaves(kind.__annotations__[field], prefix + '.' + field)]
    return [(prefix, int(re.fullmatch(r'uint(\d+)_t', p.ctype_name(kind))[1]))]


INPUTS = [(name, kind) for name, kind in zip(('request', 'response', 'payload', 'event'), TYPES)]
INPUTS += [('control_request', request_t)]
INPUTS += [(name, p.make_uint_t(width)) for name, width in
           [('valids', 5), ('readies', 5), ('cancel', 1), ('fenced_reset', 1),
            ('start_valid', 1), ('transaction', 8), ('length', 13),
            ('byte_valid', 1), ('byte_data', 8), ('done_ready', 1)]]
OUTPUTS = list(zip(('rq', 'rs', 'pb', 'ev', 'ct'), TYPES))
OUTPUTS += [(name, p.uint5_t) for name in ('input_ready', 'output_valid', 'idle')]
OUTPUTS += [('framed', framed_stream_t)]


def values(value, kind):
    if hasattr(kind, '_fields'):
        return [v for field in kind._fields
                for v in values(getattr(value, field), kind.__annotations__[field])]
    return [int(value)]


def hex_row(mapping, ports):
    packed = bits = 0
    for name, kind in ports:
        for value, (_, width) in zip(values(mapping[name], kind), leaves(kind, name)):
            packed = (packed << width) | value
            bits += width
    return f'{packed:0{(bits+3)//4}X} \n'


def random_record(kind, rng):
    return kind(**{path[1:]: rng.getrandbits(width) for path, width in leaves(kind, '')})


class Packet:
    """High-level committed result model; completion follows delivery, not enqueue."""
    def __init__(self):
        self.tag = 0
        self.length = None
        self.accepted = self.delivered = 0
        self.done = False
        self.queue = deque()

    def signals(self, cancel, reset):
        output = self.queue[0] if self.queue and not reset else p.sim_zero(payload_t)
        return framed_stream_t(
            start_ready=int(self.length is None and not self.done and not cancel and not reset),
            byte_ready=int(self.length is not None and self.accepted < self.length and len(self.queue) < 2 and not reset),
            valid=int(bool(self.queue) and not reset), payload=output,
            done_valid=int(self.done and not reset), transaction=self.tag)

    def advance(self, inputs, out, coverage):
        if inputs['fenced_reset']:
            self.__init__()
            return
        if out.done_valid and inputs['done_ready']:
            assert self.delivered == self.length
            coverage['completed'] += 1
            coverage[f'length_{self.length}'] += 1
            self.done = False
            self.length = None
        if out.valid and inputs['readies'] & 1:
            beat = self.queue.popleft()
            assert int(beat.transaction) == self.tag
            assert int(beat.data) == ((self.tag * 17 + self.delivered) & 255)
            self.delivered += 1
            assert int(beat.last) == int(self.delivered == self.length)
            if beat.last:
                self.done = True
        if out.byte_ready and inputs['byte_valid']:
            self.accepted += 1
            self.queue.append(payload_t(transaction=self.tag, data=inputs['byte_data'],
                                         last=int(self.accepted == self.length)))
        if out.start_ready and inputs['start_valid']:
            self.tag = inputs['transaction']
            self.length = inputs['length']
            self.accepted = self.delivered = 0
            self.done = self.length == 0



def native_buffers(functions, data, valid, ready, cancel, reset):
    # Native instance identity follows hardware call sites, just like elaboration.
    return (functions[0](data[0], valid & 1, ready & 1, cancel, reset),
            functions[1](data[1], (valid >> 1) & 1, (ready >> 1) & 1, 0, reset),
            functions[2](data[2], (valid >> 2) & 1, (ready >> 2) & 1, 0, reset),
            functions[3](data[3], (valid >> 3) & 1, (ready >> 3) & 1, 0, reset),
            functions[4](data[4], (valid >> 4) & 1, (ready >> 4) & 1, 0, reset))


def generate(folder):
    p.sim_reset()
    buffers = [make_elastic_buffer(kind) for kind in TYPES]
    stream = make_framed_stream()
    queues = [deque() for _ in TYPES]
    pending = [None] * 5
    rngs = [random.Random(SEED + 997 * lane) for lane in range(7)]
    packet = Packet()
    byte_pending = None
    descriptor = (1, 0)
    lengths = iter([1, 2, 17, 8191])
    next_tag = 2
    coverage = Counter()
    # A maximum-length committed result drains without stalls at the end if
    # resets interrupted it earlier. Fixed watchdog, never an unbounded drain.
    total = RANDOM_CYCLES + 70 + 8300
    with (folder / 'vectors.txt').open('w') as vectors, (folder / 'native.txt').open('w') as trace:
        for cycle in range(total):
            tail = cycle >= RANDOM_CYCLES + 70
            reset = int(cycle == 0 or (70 <= cycle < RANDOM_CYCLES + 70 and cycle % 503 == 0)
                        or cycle == RANDOM_CYCLES + 70)
            cancel = int(4 <= cycle < 68 or (70 <= cycle < RANDOM_CYCLES + 70 and cycle % 61 < 8))
            valid = ready = 0
            for lane, (rng, kind) in enumerate(zip(rngs, TYPES)):
                if pending[lane] is None and not tail and (cycle < 70 or rng.random() < .65):
                    pending[lane] = random_record(kind, rng)
                valid |= int(pending[lane] is not None) << lane
                accepting = tail or (cycle >= 70 and rng.random() < .55) or (lane == 4 and 4 <= cycle < 70)
                ready |= int(accepting) << lane
            if tail:
                ready = 31
            inputs = dict(zip(('request', 'response', 'payload', 'event'),
                              [pending[i] if pending[i] is not None else p.sim_zero(TYPES[i]) for i in range(4)]))
            inputs['control_request'] = pending[4] if pending[4] is not None else p.sim_zero(request_t)
            if reset:
                descriptor = (next_tag & 15, 8191 if tail else 0)
                byte_pending = None
            if descriptor is None and packet.length is None and not packet.done and not tail:
                descriptor = (next_tag & 15, next(lengths, rngs[5].choice([0, 1, 2, 7, 31])))
                next_tag += 1
            if not reset and byte_pending is None and packet.length is not None and packet.accepted < packet.length:
                if tail or rngs[6].random() < .7:
                    byte_pending = (packet.tag * 17 + packet.accepted) & 255
            inputs.update(valids=valid, readies=ready, cancel=cancel, fenced_reset=reset,
                          start_valid=int(descriptor is not None),
                          transaction=descriptor[0] if descriptor else 0,
                          length=descriptor[1] if descriptor else 0,
                          byte_valid=int(byte_pending is not None), byte_data=byte_pending or 0,
                          done_ready=int(tail or rngs[6].random() < .5))
            incoming_data = [pending[i] if pending[i] is not None else p.sim_zero(kind)
                             for i, kind in enumerate(TYPES)]
            results = p.sim_call(native_buffers, buffers, incoming_data, valid, ready, cancel, reset)
            expected = {}
            for lane, (kind, q) in enumerate(zip(TYPES, queues)):
                blocked = cancel if lane == 0 else 0
                ir = int(len(q) < 2 and not blocked and not reset)
                ov = int(bool(q) and not reset)
                data = q[0] if ov else p.sim_zero(kind)
                incoming = pending[lane] if pending[lane] is not None else p.sim_zero(kind)
                result = results[lane]
                assert tuple(result) == (ir, ov, data, int(not q and not reset)), (cycle, lane, result, list(q))
                expected[('rq', 'rs', 'pb', 'ev', 'ct')[lane]] = data
                for name, bit in [('input_ready', ir), ('output_valid', ov), ('idle', int(not q and not reset))]:
                    expected[name] = expected.get(name, 0) | (bit << lane)
                coverage[f'lane{lane}_stall'] += int(ov and not (ready >> lane) & 1)
                coverage[f'lane{lane}_full'] += int(len(q) == 2)
                coverage['cancel_stalled'] += int(lane == 0 and cancel and ov and not ready & 1)
                if reset:
                    coverage['reset_occupied'] += int(bool(q))
                    q.clear()
                    pending[lane] = None
                else:
                    if ov and (ready >> lane) & 1:
                        q.popleft()
                        coverage[f'lane{lane}_pop'] += 1
                    if ir and (valid >> lane) & 1:
                        q.append(incoming)
                        pending[lane] = None
                        coverage[f'lane{lane}_push'] += 1
                        coverage['control_during_cancel'] += int(lane == 4 and cancel)
                    coverage[f'lane{lane}_simultaneous'] += int(ir and ov and (valid >> lane) & (ready >> lane) & 1)
            expected['framed'] = packet.signals(cancel, reset)
            observed = p.sim_call(stream, *(inputs[name] for name in
                ('start_valid', 'transaction', 'length', 'byte_valid', 'byte_data')),
                ready & 1, inputs['done_ready'], cancel, reset)
            assert observed == expected['framed'], (cycle, observed, expected['framed'])
            coverage['framer_stall'] += int(observed.valid and not ready & 1)
            coverage['final_stall'] += int(observed.valid and observed.payload.last and not ready & 1)
            coverage['reset_payload'] += int(reset and bool(packet.queue))
            coverage['done_stall'] += int(observed.done_valid and not inputs['done_ready'])
            coverage['postcommit_cancel'] += int(cancel and packet.length is not None)
            if observed.start_ready and inputs['start_valid']:
                descriptor = None
            if observed.byte_ready and inputs['byte_valid']:
                byte_pending = None
            packet.advance(inputs, expected['framed'], coverage)
            vectors.write(hex_row(inputs, INPUTS) + hex_row(expected, OUTPUTS))
            trace.write(hex_row(expected, OUTPUTS))
    assert all(not q for q in queues), 'queue drain watchdog'
    assert packet.length is None and not packet.queue and descriptor is None, 'packet drain watchdog'
    for lane in range(5):
        for condition in ('stall', 'full', 'pop', 'push', 'simultaneous'):
            assert coverage[f'lane{lane}_{condition}'] > 0, (lane, condition)
    for condition in ('cancel_stalled', 'reset_occupied', 'framer_stall', 'done_stall',
                      'postcommit_cancel', 'control_during_cancel', 'final_stall', 'reset_payload', 'length_0', 'length_1', 'length_2', 'length_8191'):
        assert coverage[condition] > 0, condition
    return dict(seed=SEED, randomized_cycles=RANDOM_CYCLES, cycles=total, coverage=dict(coverage))
