"""Pinned native and emitted-HDL channel regression (no optional skips)."""
import hashlib
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import unittest
import pypeline as p
from anana_i.channels import request_t, response_t, payload_t, event_t
from channel_vectors import leaves

HERE = Path(__file__).parent


class ChannelTests(unittest.TestCase):
    def test_types_match_independent_abi_field_order_and_widths(self):
        schema = json.loads((HERE.parent / 'abi/v2/abi.json').read_text())
        for name, kind in [('request', request_t), ('response', response_t),
                           ('payload', payload_t), ('event', event_t)]:
            with self.subTest(frame=name):
                actual = [(path[1:], width) for path, width in leaves(kind, '')]
                self.assertEqual(actual, [(field, size * 8) for field, size, _ in schema['frames'][name]])
                self.assertEqual(p.byte_length(kind), schema['frame_bytes'][name])

    def test_recorded_source_identities(self):
        root = HERE.resolve().parents[2]
        for filename in ('channel-validation.json', 'refined-channel-validation.json'):
            evidence = json.loads((HERE / filename).read_text())
            for name, digest in evidence['sources'].items():
                with self.subTest(record=filename, source=name):
                    self.assertEqual(hashlib.sha256((root / name).read_bytes()).hexdigest(), digest)

    def test_native_and_emitted_hdl_against_scoreboard(self):
        self.run_worker()

    def test_refined_native_and_emitted_hdl_against_scoreboard(self):
        self.run_worker(refined=True)

    def record(self):
        self.run_worker(record=True)

    def record_refined(self):
        self.run_worker(record=True, refined=True)

    def run_worker(self, record=False, refined=False):
        worker = 'refined_channel_regression.py' if refined else 'channel_regression.py'
        command = [sys.executable, str(HERE / worker)]
        if record:
            command.append('--record')
        # The compiler emits some unordered declaration sets. Use a fixed
        # hash seed for the refined elaboration record and every exact replay.
        env = dict(os.environ, PYTHONHASHSEED='119') if refined else None
        with subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, start_new_session=True, env=env) as process:
            try:
                transcript, _ = process.communicate(timeout=480)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
                process.communicate()
                self.fail('channel regression exceeded 480s watchdog')
        self.assertEqual(process.returncode, 0, transcript[-18000:])
        evidence = json.loads(transcript.splitlines()[-1])
        self.assertGreaterEqual(evidence['randomized_cycles'], 10000)
        self.assertEqual(evidence['native_sha256'], evidence['hdl_sha256'])
        if not record:
            filename = 'refined-channel-validation.json' if refined else 'channel-validation.json'
            saved = json.loads((HERE / filename).read_text())
            for key in ('seed', 'cycles', 'stimulus_sha256', 'native_sha256', 'hdl_sha256', 'compiler_sha256'):
                self.assertEqual(evidence[key], saved[key], key)
        print(f"{'Refined channels' if refined else 'Baseline channels'}: {evidence['cycles']} cycles, seed {evidence['seed']}; native/HDL/synthesis PASS")
