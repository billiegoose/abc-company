"""Host-only fail-closed acceptance and clock resolution regressions."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent.parent/'toolchains/fpgatool/toolchain/openxc7'))
import acceptance as a


class AcceptanceTests(unittest.TestCase):
    def setUp(self):
        self.name = 'generated.main.clk'
        self.event = 'posedge ' + self.name
        self.report = {
            'fmax': {self.name: {'achieved': 125.0, 'constraint': 100.0}},
            'critical_paths': [{'from': self.event, 'to': self.event, 'path': [
                {'type': 'clk-to-q', 'delay': 0.35}, {'type': 'setup', 'delay': 0.1}]}],
            'detailed_net_timings': [{'net': 'data', 'driver': 'packed_driver', 'port': 'O6', 'event': self.event, 'endpoints': [
                {'cell': 'packed_ff', 'port': 'D', 'event': self.event, 'delay': [1.0, 2.0]}]}],
            'utilization': {'SLICE_FFX': {'used': 12, 'available': 41600}},
        }
        self.log = ("Info: Routing complete.\n"
                    f"Info: Critical path report for clock '{self.name}' (posedge -> posedge):\n"
                    f"Info: Max frequency for clock '{self.name}': 125.00 MHz (PASS at 100.00 MHz)\n"
                    'Info: Program finished normally.\n')
        self.top = {'netnames': {'clk_100p0': {'bits': [2]}, 'intermediate': {'bits': [3]},
                                self.name: {'bits': [4]}, 'unrelated': {'bits': [5]}},
                    'cells': {'input': {'type': 'IBUF', 'connections': {'I': [2], 'O': [3]}},
                              'buffer': {'type': 'BUFG', 'connections': {'I': [3], 'O': [4]}},
                              'ff': {'type': 'FDRE', 'connections': {'C': [4]}}}}

        # Packed names and port names deliberately differ from mapped names.
        self.routed = {'modules': {'top': {
            'netnames': {'data': {'bits': [20]}, 'other_data': {'bits': [21]}},
            'cells': {
                'packed_driver': {'connections': {'O6': [20], 'O5': [21]},
                                  'port_directions': {'O6': 'output', 'O5': 'output'}},
                'packed_ff': {'connections': {'D': [20], 'CE': [21], 'Q': [22]},
                              'port_directions': {'D': 'input', 'CE': 'input', 'Q': 'output'}},
                'second_ff': {'connections': {'D': [20]}, 'port_directions': {'D': 'input'}},
            }}}}

    def check(self):
        a.check_setup(self.report, {'board': 100.0}, a.generic_clock_resolver(self.top))
        result = a.check_route(self.report, self.log, self.routed)
        result['sequential_clock_coverage'] = a.check_sequential_coverage(self.top, self.report, self.log)
        return result

    def test_pass_and_clock_alias(self):
        self.assertEqual(self.check()['hold'], 'passed-modeled-paths')
        self.assertEqual(a.clock_aliases(self.top, 'clk_100p0'), {'clk_100p0', 'intermediate', self.name})

    def test_router2_completion_and_existing_timing_gates(self):
        prefix = ('Info: Running router2...\n'
                  'Info:     iter=1 wires=1130 overused=8 overuse=8 archfail=NA\n'
                  'Info:     iter=3 wires=1138 overused=0 overuse=0 archfail=0\n'
                  'Info: Checksum: 0xbdc0b961\nInfo: Router2 time 1.89s\n')
        original = self.log.replace('Info: Routing complete.\n', prefix)
        for counts in ('', 'resources=7 overused=0 overuse=0 ', 'tmgfail=0 ',
                       'resources=7 overused=0 overuse=0 tmgfail=0 '):
            with self.subTest(counts=counts):
                self.log = original.replace('overuse=0 archfail=0', 'overuse=0 ' + counts + 'archfail=0')
                self.assertEqual(self.check()['hold'], 'passed-modeled-paths')
        self.log = original + 'Info: Hold/min time violation\n'
        with self.assertRaises(a.TimingError):
            self.check()
        self.log = original.replace('125.00 MHz', '124.00 MHz')
        with self.assertRaisesRegex(a.TimingError, 'report disagree'):
            self.check()

    def test_router2_incomplete_or_illegal_transcripts_fail(self):
        prefix = ('Info: Running router2...\n'
                  'Info:     iter=3 wires=1138 overused=0 overuse=0 archfail=0\n'
                  'Info: Checksum: 0xbdc0b961\nInfo: Router2 time 1.89s\n')
        original = self.log.replace('Info: Routing complete.\n', prefix)
        for old, new in [('Info: Running router2...\n', ''),
                         ('Info: Checksum: 0xbdc0b961\n', ''),
                         ('overused=0', 'overused=1'), ('overuse=0', 'overuse=1'),
                         ('archfail=0', 'archfail=NA'), ('archfail=0', 'tmgfail=1 archfail=0'),
                         ('archfail=0', 'resources=2 overused=1 overuse=1 archfail=0'),
                         ('archfail=0', 'unexpected=0 archfail=0'),
                         ('time 1.89s', 'time nans'),
                         ('Info: Program finished normally.\n', ''),
                         ('Info: Router2 time 1.89s\n', 'Info: Router2 time 1.89s\n' * 2)]:
            with self.subTest(old=old, new=new):
                self.log = original.replace(old, new)
                with self.assertRaises(a.TimingError):
                    self.check()
        self.log = 'Info: Routing complete.\n' + original
        with self.assertRaises(a.TimingError):
            self.check()

    def test_wrong_or_ambiguous_clock(self):
        clock = self.report['fmax'].pop(self.name)
        self.report['fmax']['unrelated'] = clock
        with self.assertRaisesRegex(a.TimingError, 'expected exactly one match'):
            self.check()
        self.report['fmax'][self.name] = clock
        self.report['fmax']['intermediate'] = clock
        with self.assertRaisesRegex(a.TimingError, 'expected exactly one match'):
            self.check()

    def test_setup_and_hold_failures(self):
        self.report['fmax'][self.name]['achieved'] = 99.0
        with self.assertRaisesRegex(a.TimingError, 'Failed setup'):
            self.check()
        self.report['fmax'][self.name]['achieved'] = 125.0
        self.log = self.log.replace('Info: Program finished', 'Info: 17 Hold/min time violations (showing 10 worst paths):\nInfo: Program finished')
        with self.assertRaisesRegex(a.TimingError, 'hold timing failed'):
            self.check()

    def test_incomplete_analysis_is_not_zero_hold(self):
        original = copy.deepcopy(self.report)
        for field in ('critical_paths', 'detailed_net_timings', 'fmax', 'utilization'):
            with self.subTest(field=field):
                self.report = copy.deepcopy(original)
                del self.report[field]
                with self.assertRaises(a.TimingError):
                    self.check()
        self.report = original
        self.log = self.log.replace('Info: Routing complete.\n', '')
        with self.assertRaisesRegex(a.TimingError, 'completed routing'):
            self.check()

    def test_report_log_mismatch_and_resources(self):
        self.report['fmax'][self.name]['achieved'] = 126.0
        with self.assertRaisesRegex(a.TimingError, 'report disagree'):
            self.check()
        self.report['fmax'][self.name]['achieved'] = 125.0
        self.report['utilization']['SLICE_FFX']['used'] = 50000
        with self.assertRaisesRegex(a.TimingError, 'resource capacity'):
            self.check()

    def test_clock_free_is_not_a_hold_pass(self):
        self.report.update(fmax={}, critical_paths=[], detailed_net_timings=[])
        self.log = 'Info: Routing complete.\nInfo: Program finished normally.\n'
        with self.assertRaisesRegex(a.TimingError, 'not analyzed'):
            a.check_route(self.report, self.log, self.routed)
        verdict = a.check_route(self.report, self.log, self.routed, clock_free=True)
        self.assertEqual(verdict['hold'], 'not-applicable')
        self.assertIsNone(verdict['hold_violations'])
        a.check_clock_free({'cells': {'lut': {'type': 'LUT2'}}})
        with self.assertRaisesRegex(a.TimingError, 'stateful'):
            a.check_clock_free({'cells': {'ff': {'type': 'FDRE'}}})

    def test_malformed_timing_records(self):
        original = copy.deepcopy(self.report)
        for malformed in ([float('nan'), 2.0], [3.0, 2.0], [True, 2.0], [1.0]):
            with self.subTest(malformed=malformed):
                self.report = copy.deepcopy(original)
                self.report['detailed_net_timings'][0]['endpoints'][0]['delay'] = malformed
                with self.assertRaisesRegex(a.TimingError, 'minimum/maximum endpoint delay'):
                    self.check()
        self.report = copy.deepcopy(original)
        self.report['critical_paths'][0]['path'][0]['delay'] = float('inf')
        with self.assertRaisesRegex(a.TimingError, 'critical path segment'):
            self.check()

    def test_actual_device_resource_capacity(self):
        top = {'cells': {str(i): {'type': 'RAMB36E1'} for i in range(50)}}
        self.assertEqual(a.check_basys3_resources(top)['bram18_equivalents']['used'], 100)
        top['extra'] = {'type': 'RAMB18E1'}
        top['cells']['extra'] = top.pop('extra')
        with self.assertRaisesRegex(a.TimingError, 'XC7A35T mapped resource capacity'):
            a.check_basys3_resources(top)

    def test_additional_uncovered_sequential_domain(self):
        for typ, port in [('FDRE', 'C'), ('RAM64X1S', 'WCLK'), ('SRLC32E', 'CLK'),
                          ('DSP48E1', 'CLK'), ('LDCE', 'G')]:
            with self.subTest(primitive=typ):
                self.top['cells']['hidden'] = {'type': typ, 'connections': {port: [5]}}
                with self.assertRaisesRegex(a.TimingError, 'Uncovered or ambiguous sequential clock domain'):
                    self.check()
        self.top['cells']['hidden'] = {'type': 'FDRE', 'connections': {'C': [4]}}
        self.assertEqual(self.check()['sequential_clock_coverage']['covered'], {self.name: 2})
        self.top['cells']['hidden']['connections']['C'] = ['0']
        self.assertEqual(self.check()['sequential_clock_coverage']['covered'], {self.name: 1})
        self.top['cells']['hidden']['connections']['C'] = ['x']
        with self.assertRaisesRegex(a.TimingError, 'Invalid sequential clock connection'):
            self.check()

    def test_unclassified_and_unconnected_clock_primitives_fail(self):
        self.top['cells']['unknown'] = {'type': 'unreviewed_primitive', 'connections': {}}
        with self.assertRaisesRegex(a.TimingError, 'Unclassified mapped primitives'):
            self.check()
        self.top['cells']['unknown'] = {'type': 'FDRE', 'connections': {}}
        with self.assertRaisesRegex(a.TimingError, 'Invalid sequential clock connection'):
            self.check()
        self.top['cells']['unknown'] = {'type': 'RAMB36E1', 'connections': {'CLKARDCLK': [4], 'CLKBWRCLK': [5]}}
        with self.assertRaisesRegex(a.TimingError, 'Uncovered or ambiguous sequential clock domain'):
            self.check()

    def test_empty_unrelated_and_asynchronous_detail_records_fail(self):
        original = copy.deepcopy(self.report['detailed_net_timings'])
        for launch, capture in [('async', 'async'), ('posedge unrelated', 'posedge unrelated'),
                                (self.event, 'async'), ('async', self.event)]:
            with self.subTest(launch=launch, capture=capture):
                self.report['detailed_net_timings'] = copy.deepcopy(original)
                row = self.report['detailed_net_timings'][0]
                row['event'] = launch
                row['endpoints'][0]['event'] = capture
                with self.assertRaisesRegex(a.TimingError, 'Missing detailed endpoint evidence'):
                    self.check()
        self.report['detailed_net_timings'] = copy.deepcopy(original)
        self.report['detailed_net_timings'][0]['endpoints'] = []
        with self.assertRaisesRegex(a.TimingError, 'Malformed detailed net timing'):
            self.check()

    def test_detail_evidence_must_cover_each_clock_cross_domain_is_allowed(self):
        other = 'second.clock'
        event = 'posedge ' + other
        self.report['fmax'][other] = {'achieved': 125.0, 'constraint': 100.0}
        path = copy.deepcopy(self.report['critical_paths'][0])
        path.update({'from': event, 'to': event})
        self.report['critical_paths'].append(path)
        self.log = self.log.replace('Info: Program finished normally.',
            f"Info: Critical path report for clock '{other}' (posedge -> posedge):\n"
            f"Info: Max frequency for clock '{other}': 125.00 MHz (PASS at 100.00 MHz)\n"
            'Info: Program finished normally.')
        self.top['netnames'][other] = {'bits': [5]}
        self.top['cells']['second_ff'] = {'type': 'FDRE', 'connections': {'C': [5]}}
        with self.assertRaisesRegex(a.TimingError, 'Missing detailed endpoint evidence for clock second.clock'):
            self.check()
        # The pinned writer can retain only a cross-domain arrival for a
        # net even if a separate same-domain critical path exists (UPDATE).
        self.report['detailed_net_timings'][0]['endpoints'][0].update(event=event, cell='second_ff')
        self.assertEqual(self.check()['hold'], 'passed-modeled-paths')

    def test_lut_ram_srl_and_mixed_capacity(self):
        def top(counts):
            return {'cells': {f'{t}_{i}': {'type': t} for t,n in counts.items() for i in range(n)}}
        for typ, cost in [('RAM64X1S', 1), ('RAM32M', 4), ('RAM64M', 4),
                          ('SRL16E', 1), ('SRLC32E', 1), ('RAM128X1S', 2),
                          ('RAM256X1S', 4)]:
            with self.subTest(primitive=typ):
                self.assertEqual(a.check_basys3_resources(top({typ: 6400//cost}))['slicem_luts']['used'], 6400)
                with self.assertRaisesRegex(a.TimingError, 'slicem_luts'):
                    a.check_basys3_resources(top({typ: 6400//cost+1}))
        mixed = {'LUT6': 14400, 'RAM32M': 1500, 'SRLC32E': 400}
        result = a.check_basys3_resources(top(mixed))
        self.assertEqual(result['luts']['used'], 20800)
        self.assertEqual(result['slicem_luts']['used'], 6400)
        mixed['LUT6'] += 1
        with self.assertRaisesRegex(a.TimingError, 'capacity exceeded: luts'):
            a.check_basys3_resources(top(mixed))
        with self.assertRaisesRegex(a.TimingError, 'Unclassified mapped primitives'):
            a.check_basys3_resources(top({'RAM_UNKNOWN': 1}))

    def test_raster_user1_exception_is_topology_and_evidence_limited(self):
        clock = 'scope.fpgatool_board_basys3_jtag_flash_spi_bridge_test.drck'
        def cell(typ, con, outputs=(), parameters=None):
            return {'type': typ, 'connections': con,
                    'port_directions': {p: 'output' if p in outputs else 'input' for p in con},
                    'parameters': parameters or {}}
        self.top['netnames'][clock] = {'bits': [9]}
        self.top['cells'].update({
            'bscan': cell('BSCANE2', {'DRCK': [8], 'TDI': [10]}, ('DRCK','TDI'), {'JTAG_CHAIN': '01'}),
            'bscan_buf': cell('BUFG', {'I': [8], 'O': [9]}, ('O',)),
            'capture': cell('FDCE', {'C': [9], 'D': [10], 'CE': [11], 'CLR': [12], 'Q': [13]}, ('Q',)),
            'capture_flag': cell('FDCE', {'C': [9], 'D': ['1'], 'CE': [11], 'CLR': [12], 'Q': [14]}, ('Q',)),
        })
        # Fill the two transparent buffers' explicit direction metadata.
        for name in ('input','buffer'):
            self.top['cells'][name]['port_directions'] = {'I': 'input', 'O': 'output'}
        event = 'posedge ' + clock
        self.report['critical_paths'] += [{'from': event, 'to': self.event}, {'from': self.event, 'to': event}]
        self.log += f"Info: Clock '{clock}' has no interior paths\n"
        def cover():
            return a.check_sequential_coverage(self.top, self.report, self.log, raster=True)
        self.assertEqual(cover()['exceptions'][0]['hold'], 'not-analyzed-interior')
        with self.assertRaisesRegex(a.TimingError, 'Uncovered or ambiguous'):
            a.check_sequential_coverage(self.top, self.report, self.log)
        original = copy.deepcopy(self.top)
        for mutation in ('third-register', 'wrong-chain', 'wrong-data', 'feedback'):
            with self.subTest(mutation=mutation):
                self.top = copy.deepcopy(original)
                cells = self.top['cells']
                if mutation == 'third-register':
                    cells['extra'] = cell('FDRE', {'C': [9]})
                elif mutation == 'wrong-chain':
                    cells['bscan']['parameters']['JTAG_CHAIN'] = '10'
                elif mutation == 'wrong-data':
                    cells['capture']['connections']['D'] = [15]
                else:
                    cells['feedback'] = cell('LUT1', {'I0': [13], 'O': [11]}, ('O',))
                with self.assertRaisesRegex(a.TimingError, 'Uncovered or ambiguous'):
                    cover()
        self.top = original
        self.log = self.log.replace('has no interior paths', 'no verdict')
        with self.assertRaisesRegex(a.TimingError, 'Uncovered or ambiguous'):
            cover()

    def test_routed_connectivity_rejects_invalid_references(self):
        original = copy.deepcopy(self.report)
        for field, value in [('net', 'nonexistent'), ('net', 'other_data'),
                             ('driver', 'nonexistent'), ('driver', 'packed_ff'),
                             ('port', 'nonexistent'), ('port', 'O5')]:
            with self.subTest(field=field, value=value):
                self.report = copy.deepcopy(original)
                self.report['detailed_net_timings'][0][field] = value
                with self.assertRaisesRegex(a.TimingError, 'routed (net|driver)'):
                    self.check()
        for field, value in [('cell', 'nonexistent'), ('cell', 'packed_driver'),
                             ('port', 'nonexistent'), ('port', 'CE'), ('port', 'Q')]:
            with self.subTest(field=field, value=value):
                self.report = copy.deepcopy(original)
                self.report['detailed_net_timings'][0]['endpoints'][0][field] = value
                with self.assertRaisesRegex(a.TimingError, 'routed endpoint'):
                    self.check()
        self.report = original
        self.assertEqual(self.check()['detailed_timing_connectivity'], {'nets': 1, 'endpoints': 1})
        # A physically connected port with the wrong direction is not evidence.
        top = self.routed['modules']['top']
        top['cells']['packed_ff']['port_directions']['D'] = 'output'
        with self.assertRaisesRegex(a.TimingError, 'wrong direction'):
            self.check()

    def test_clock_free_rejects_clocked_details_without_fmax(self):
        self.report.update(fmax={}, critical_paths=[])
        self.log = 'Info: Routing complete.\nInfo: Program finished normally.\n'
        row = self.report['detailed_net_timings'][0]
        for launch, capture in [(self.event, self.event), (self.event, 'async'), ('async', 'negedge missing_clock')]:
            with self.subTest(launch=launch, capture=capture):
                row['event'] = launch
                row['endpoints'][0]['event'] = capture
                with self.assertRaisesRegex(a.TimingError, 'Clock-free classification contradicts'):
                    a.check_route(self.report, self.log, self.routed, clock_free=True)
        row['event'] = row['endpoints'][0]['event'] = 'async'
        self.assertEqual(a.check_route(self.report, self.log, self.routed, clock_free=True)['hold'], 'not-applicable')

    def test_duplicate_and_device_identity(self):
        with self.assertRaisesRegex(a.TimingError, 'Duplicate JSON'):
            json.loads('{"fmax": {}, "fmax": {}}', object_pairs_hook=a.unique_object)
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp)/'bad.bit'
            p.write_bytes(b'xc7a35tcpg236-1\xaa\x99\x55\x66')
            with self.assertRaisesRegex(a.TimingError, 'device identity'):
                a.check_device(p, 'xc7a35tcpg236-1')
