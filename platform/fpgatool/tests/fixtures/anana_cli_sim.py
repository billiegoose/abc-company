"""Subprocess-only ANJ1 fixture: independent ABI oracle, simulated TAP and broker.

No production simulation flag, physical USB, real session or real lab socket.
"""
from contextlib import ExitStack
import hashlib
import json
import os
from pathlib import Path
import struct
import sys
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT/'platform/fpgatool'), str(ROOT/'projects/anana-i/tests')]
import fpgatool
import applepie
from test_interconnect_v2 import a, flash_fixture

CURRENT = bytes(range(256))*34 + b'\x00\xff\r\n'
OLD = b'old\x00\xff\n'
EMPTY = b''
CELL = struct.Struct('<4sBBHQQHHI')


def digest(data):
    return hashlib.blake2s(data, digest_size=16).digest()


class Device:
    def __init__(self, mode, trace):
        self.mode, self.trace = mode, trace
        self.high = 7 if mode == 'retained' else 0
        self.state = 3 if self.high else 0
        self.reply = bytes(160)
        self.delay = 0
        self.payload = b''
        self.terminal = None
        self.lost = set()
        self.broker = b = a.Broker()
        self.p = (3, 1)
        b.register(b.root, self.p)
        b.bind((2, b'f'), digest(OLD))
        b.install(b.root, a.Grant(self.p, (2, b'f', digest(OLD)), 3))
        rows = [(0,b'f',OLD,253,0x250000,None), (1,b'f',CURRENT,255,0x251000,None),
                (2,b'empty',EMPTY,255,0x254000,None), (3,b'alias',CURRENT,255,0x251000,None),
                (4,b'deleted',OLD,254,0x250000,None), (5,b'\xc3\xa9',b'utf8',255,0x254100,None)]
        rows += [(i+6,b'pages',OLD,255 if i == 101 else 253,0x250000,None) for i in range(102)]
        self.volume = a.Volume(flash_fixture(rows))
        self.volume.mount_bindings(b)
        for name in (b'f', b'empty', b'deleted', b'\xc3\xa9', b'pages'):
            b.install(b.root, a.Grant(self.p, (2,name,None), 28))
        for name, data in ((b'f', CURRENT), (b'empty', EMPTY)):
            rights = 2 if mode == 'no_read' and name == b'empty' else 3
            b.install(b.root, a.Grant(self.p, (2,name,digest(data)), rights))
        if mode == 'ambiguous':
            b.install(b.root, a.Grant(self.p, (2,b'alias',digest(CURRENT)), 3))
        if mode == 'all':
            b.install(b.root, a.Grant(self.p, (5,b'@inspection',None), 1))
        self.fabric = a.Fabric(b)
        self.fabric.ingresses = {(3,):(self.p,False,False)}

    def scan(self, raw):
        assert len(raw) == 160
        if self.mode == 'wrong_firmware':
            return b'RFL2' + bytes(156)
        previous = self.reply if not self.delay else bytes(160)
        self.delay = max(0, self.delay-1)
        if not any(raw):
            return previous
        magic, kind, status, reserved, seq, domain, offset, count, cookie = CELL.unpack_from(raw)
        assert magic == b'ANJ1' and not (status or reserved or count) and cookie
        self.trace.append(['command', kind, seq, offset])
        body, code = b'', 0
        if kind == 1:
            assert not (seq or domain or offset or any(raw[32:]))
            body = struct.pack('<QBBH', self.high, self.state, 0 if self.mode == 'unmounted' else 1, 0)
        elif domain != self.broker.domain:
            code = 2
        elif kind == 2:
            assert not offset
            if seq <= self.high:
                code = 2
            elif self.state:
                code = 1
            else:
                req = a.decode('request', raw[32:])
                assert req['domain'] == domain and a.path_of(req['destination']) in ((2,), (5,))
                self.trace.append(['request', req['opcode'], req['name'][:req['name_length']].decode(), req['offset'], req['length']])
                self.high, self.state = seq, 3
                try:
                    if self.mode == 'missing' and req['opcode'] == 2:
                        raise a.Fault('NOT_FOUND')
                    self.terminal, self.payload = a.dispatch(self.fabric, (3,), (3,), 1, raw[32:], self.volume)
                except a.Fault as exc:
                    self.payload = b''
                    self.terminal = a.encode('response', dict(a.blank('response'), version=2,
                        transaction=req['transaction'], status=a.ABI['status'][exc.name], domain=domain))
                if req['opcode'] == 1 and self.payload:
                    if self.mode == 'digest_mismatch':
                        self.payload = bytes([self.payload[0]^1]) + self.payload[1:]
                if self.mode == 'wrong_terminal':
                    self.terminal = self.terminal[:1] + bytes([(req['transaction']+1)%16]) + self.terminal[2:]
        elif seq != self.high or not self.state:
            code = 2
        elif kind == 4:
            assert not any(raw[32:])
            if self.mode in ('timeout', 'stuck_disconnect'):
                code = 1
            else:
                body = self.terminal
        elif kind == 5:
            assert self.terminal[2] == 0 and offset < len(self.payload)
            body = self.payload[offset:offset+128]
            if self.mode == 'short_page' and len(body) > 1:
                body = body[:-1]
            if self.mode == 'wrong_page_offset':
                offset += 1
        elif kind in (6, 7):
            if self.mode != 'stuck_disconnect':
                self.state = 0
        else:
            raise AssertionError('unexpected command')
        assert len(body) <= 128
        self.reply = CELL.pack(b'ANJ1', kind, code, 0, seq, self.broker.domain, offset, len(body), cookie) + body.ljust(128,b'\0')
        self.delay = 1
        if self.mode == 'lost' and kind in (2,6) and kind not in self.lost:
            self.lost.add(kind)
            self.reply = bytes(160)
        return previous


class Bits:
    def __init__(self, value, length):
        self.value, self.length = value, length
    def __int__(self): return self.value
    def __len__(self): return self.length


def main():
    mode, trace_path, *argv = sys.argv[1:]
    path = Path(trace_path)
    home = path.parent / 'home'
    app = home / 'APPLEPIE'
    app.mkdir(parents=True, mode=0o700)
    lock = home / '.yardmaster/resources/abc-company/basys3.lock'
    trace = []
    device = Device(mode, trace)
    lease, work = str(uuid4()), str(uuid4())

    def request(session, command, **fields):
        assert session == 'anana-cli-test'
        trace.append(['broker', command])
        assert fields.get('lease_token') == lease
        if command == 'begin_operation':
            assert lock.is_dir() and 16 <= fields['budget_seconds'] <= 3600
            if mode == 'lease_denied':
                raise applepie.Denied('unauthorized')
            return {'operation_token':work}
        assert command == 'finish_operation' and fields['operation_token'] == work
        assert trace[-2] == ['usb','close']
        return {}

    class Engine:
        def __init__(self, trst, frequency):
            assert (trst, frequency) == (False, 3_000_000)
            assert trace[-1] == ['broker','begin_operation'] and lock.is_dir()
            self._ctrl = SimpleNamespace(_ftdi=SimpleNamespace(set_latency_timer=lambda _: None, write_data=lambda _: None))
        def configure(self, url):
            assert url == 'ftdi://0x0403:0x6010/1'
            trace.append(['usb','open'])
        def reset(self): trace.append(['tap','reset'])
        def write_ir(self, bits):
            assert (int(bits), len(bits)) == (3, 6)
            trace.append(['tap','USER2'])
        def change_state(self, state): assert state == 'shift_dr'
        def shift_and_update_register(self, bits):
            assert len(bits) == 1280 and lock.is_dir()
            raw = device.scan(int(bits).to_bytes(160,'little'))
            return Bits(int.from_bytes(raw,'little'),1280)
        def go_idle(self): pass
        def sync(self): pass
        def close(self, freeze):
            assert freeze and lock.is_dir()
            trace.append(['usb','close'])
            if mode == 'close_failure':
                raise OSError('simulated USB close failure')

    modules = {'pyftdi.jtag': SimpleNamespace(JtagEngine=Engine), 'pyftdi.bits': SimpleNamespace(BitSequence=Bits),
               'pyftdi.ftdi':SimpleNamespace(Ftdi=SimpleNamespace(SET_BITS_LOW=0x80, SET_BITS_HIGH=0x82)),
               'pyftdi.usbtools':SimpleNamespace(UsbTools=SimpleNamespace(flush_cache=lambda: None))}
    with ExitStack() as stack:
        stack.enter_context(patch.dict(os.environ, {'PGC_SESSION_ID':'anana-cli-test'}, clear=True))
        stack.enter_context(patch('applepie.Path.home', return_value=home))
        stack.enter_context(patch('applepie.app_directory', return_value=app))
        stack.enter_context(patch('applepie.request', side_effect=request))
        stack.enter_context(patch.dict(sys.modules, modules))
        if mode != 'no_lease':
            with applepie.credentials('anana-cli-test') as (state, save):
                state.update(lease_token=lease, sequence=0)
                save()
        if mode == 'contended':
            lock.mkdir(parents=True)
            (lock/'owner.txt').write_text(json.dumps({'pid':os.getpid()}))
        sys.argv = ['fpga','anana',*argv]
        try:
            return fpgatool.main()
        finally:
            path.write_text(json.dumps(dict(trace=trace, state=device.state, lock=lock.exists())))


if __name__ == '__main__':
    sys.exit(main())
