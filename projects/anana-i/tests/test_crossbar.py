"""Board-free native and pinned HDL fabric qualification."""
import unittest
import pypeline as p
from anana_i.crossbar import make_crossbar, attestation_t, service_response_t, service_payload_t
from anana_i.channels import request_t
from crossbar_config import TOPOLOGY


class CrossbarTests(unittest.TestCase):
    def test_reset(self):
        p.sim_reset()
        router, _ = make_crossbar(TOPOLOGY)
        args = [p.sim_zero(t) for t in (request_t[2], p.uint1_t[2], attestation_t[2], request_t[2], p.uint1_t[2], p.uint1_t[2], p.uint1_t[2], p.uint1_t[2], p.uint1_t[2], service_response_t[2], p.uint1_t[2], service_payload_t[2], p.uint1_t[2])]
        out = p.sim_call(router, *args, 123, 1)
        self.assertEqual(int(out.idle), 0)
        out = p.sim_call(router, *args, 123, 0)
        self.assertEqual(int(out.idle), 1)


    def record(self):
        self.run_worker(record=True)

    def test_native_and_emitted_hdl_against_scoreboard(self):
        self.run_worker()

    def run_worker(self, record=False):
        import json
        import os
        from pathlib import Path
        import signal
        import subprocess
        import sys
        here = Path(__file__).parent
        command = [sys.executable, str(here / 'crossbar_regression.py')]
        if record:
            command.append('--record')
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, start_new_session=True) as child:
            try:
                transcript, _ = child.communicate(timeout=480)
            except subprocess.TimeoutExpired:
                os.killpg(child.pid, signal.SIGKILL)
                child.communicate()
                self.fail('crossbar regression exceeded 480s process-group watchdog')
        self.assertEqual(child.returncode, 0, transcript[-22000:])
        evidence = json.loads(transcript.splitlines()[-1])
        self.assertGreaterEqual(evidence['randomized_cycles'], 5000)
        self.assertEqual(evidence['native_sha256'], evidence['hdl_sha256'])
        if not record:
            saved = json.loads((here / 'crossbar-validation.json').read_text())
            for key in ('seed', 'cycles', 'coverage', 'stimulus_sha256', 'native_sha256', 'hdl_sha256', 'compiler_sha256', 'rtl_sha256', 'synthesized_sha256'):
                self.assertEqual(evidence[key], saved[key], key)
        print(f"Crossbar: {evidence['cycles']} cycles; exact native/HDL/synthesis PASS")

    def test_recorded_source_identities(self):
        import hashlib
        import json
        from pathlib import Path
        here = Path(__file__).parent
        root = here.resolve().parents[2]
        evidence = json.loads((here / 'crossbar-validation.json').read_text())
        for name, digest in evidence['sources'].items():
            with self.subTest(source=name):
                self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), digest)

    def test_sparse_configuration_rejects_invalid_topologies(self):
        from dataclasses import replace
        from anana_i.topology import Route, Source, Port, address
        invalid = [replace(TOPOLOGY, routes=TOPOLOGY.routes+(TOPOLOGY.routes[0],)),
                   replace(TOPOLOGY, routes=TOPOLOGY.routes+(Route((255, 1)),)),
                   replace(TOPOLOGY, routes=TOPOLOGY.routes+(Route((255,), service=0),)),
                   replace(TOPOLOGY, routes=(replace(TOPOLOGY.routes[0], incarnation=0),)+TOPOLOGY.routes[1:]),
                   replace(TOPOLOGY, sources=TOPOLOGY.sources+(Source((4, 255), 7, 99, 1),)),
                   replace(TOPOLOGY, sources=(TOPOLOGY.sources[0], replace(TOPOLOGY.sources[1], application=10, incarnation=2), TOPOLOGY.sources[2])),
                   replace(TOPOLOGY, budgets=(0, 1)), replace(TOPOLOGY, budgets=(2**63, 1)),
                   replace(TOPOLOGY, ports=(Port((255,)),)),
                   replace(TOPOLOGY, routes=TOPOLOGY.routes+(Route((0,)),)),
                   replace(TOPOLOGY, ports=TOPOLOGY.ports*3),
                   replace(TOPOLOGY, routes=tuple(Route((i,)) for i in range(1,34)))]
        for topology in invalid:
            with self.subTest(topology=topology), self.assertRaises(ValueError):
                topology.validate()
        for path in ((), (0,), (256,), (1,0), (1,2,3,4,5)):
            with self.subTest(path=path), self.assertRaises(ValueError):
                address(path)

    def test_four_requester_fairness_and_shared_principal_bound(self):
        from dataclasses import replace
        from anana_i.topology import Topology, Port, Source, Route, address
        from crossbar_vectors import Harness, request, terminal, service_response_t
        paths = [(3,), (4,), (6,), (7,)]
        topology = Topology(tuple(Port(path) for path in paths),
            tuple(Source(path, 1, 10+i, 1) for i, path in enumerate(paths)),
            (Route((2,), 3, 0), Route((5,), 9, 1), *(Route(path) for path in paths)), (128,128)).validate()
        h = Harness(topology=topology)
        h.reset(101)
        admissions, tags = [], [0]*4
        for _ in range(128):
            x = h.inputs()
            x['requests'] = [request(tx=tags[i], domain=101) for i in range(4)]
            x['valid'] = [1]*4
            w = h.model.work[0]
            if w and w.sent and not w.finished:
                x['responses'][0], x['response_valid'][0] = terminal(w.dispatch), 1
            out = h.step(**x)
            for i, admitted in enumerate(out.request_ready):
                if admitted:
                    admissions.append(i)
                    tags[i] = (tags[i]+1)%16
            if len(admissions) == 8:
                break
        self.assertEqual(admissions, [0,1,2,3,0,1,2,3])
        same = replace(topology, sources=(topology.sources[0], replace(topology.sources[1], application=10), *topology.sources[2:]))
        h = Harness(topology=same)
        h.reset(101)
        x = h.inputs()
        x.update(requests=[request(domain=101), request(1, domain=101)._replace(destination=address((5,))), request(domain=101), request(domain=101)], valid=[1,1,0,0])
        self.assertEqual(h.step(**x).request_ready, [1,0,0,0])
        x['valid'][0] = 0
        for _ in range(8):
            self.assertFalse(h.step(**x).request_ready[1])
        h.finish(0)
        self.assertTrue(h.step(**x).request_ready[1])

    def test_maximum_stream_and_overflow(self):
        from dataclasses import replace
        from crossbar_vectors import Harness, request, byte
        h = Harness(topology=replace(TOPOLOGY, budgets=(20000,20000)))
        h.reset(101)
        h.submit(frame=request(domain=101))
        h.finish(0, [i & 255 for i in range(8191)])
        self.assertTrue(h.step().idle)
        h.submit(frame=request(domain=101))
        d = h.dispatch(0)
        x = h.inputs()
        x['payload_valid'][0] = 1
        for i in range(8192):
            x['payloads'][0] = byte(d, i & 255, 0)
            for _ in range(4):
                if h.step(**x).service_payload_ready[0]:
                    break
            else:
                self.fail('maximum stream byte watchdog')
        self.assertEqual(h.step().fault, 0x401)
        self.assertFalse(h.step().idle)

    def test_frozen_wire_vectors_reach_service_unmodified(self):
        import json
        from dataclasses import replace
        from pathlib import Path
        from anana_i.topology import Route
        from anana_i.channels import response_t
        from crossbar_vectors import Harness
        here = Path(__file__).parent
        schema = json.loads((here.parent / 'abi/v2/abi.json').read_text())
        vectors = json.loads((here.parent / 'abi/v2/vectors.json').read_text())
        def decode(vector):
            kind = request_t if vector['frame'] == 'request' else response_t
            raw, fields, cursor = bytes.fromhex(vector['hex']), {}, 0
            for name, size, _ in schema['frames'][vector['frame']]:
                fields[name] = int.from_bytes(raw[cursor:cursor+size], 'little')
                cursor += size
            self.assertEqual(cursor, len(raw))
            return kind(**fields)
        topology = replace(TOPOLOGY, routes=(Route((2,), 1, 0), Route((5,), 1, 1),
            *(r for r in TOPOLOGY.routes if r.path[0] not in (2,5))))
        h = Harness(topology=topology)
        h.reset(1)
        for vector in vectors:
            if vector['frame'] != 'request' or vector['name'] == 'control-64':
                continue
            frame = decode(vector)
            h.submit(frame=frame)
            lane = 0 if vector['name'] == 'read-x-four' else 1
            d = h.dispatch(lane)
            self.assertEqual(d.request, frame)
            h.finish(lane)
        # The exact frozen CANCEL frame is accepted independently of the slot.
        read = decode(next(v for v in vectors if v['name'] == 'read-x-four'))
        control = decode(next(v for v in vectors if v['name'] == 'control-64'))
        h.submit(frame=read)
        h.dispatch(0)
        h.step(controls=[control, p.sim_zero(request_t)], control_valid=[1,0])
        self.assertTrue(h.step().service_cancel[0])
        h.finish(0, status=13)
