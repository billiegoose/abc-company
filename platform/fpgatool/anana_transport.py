"""Bounded host ANJ1 client. The only physical lane is resident USER2."""
from contextlib import contextmanager
from pathlib import Path
import secrets
import struct
import sys
import time

from applepie import confirm_cleanup, operation, remaining, reserve_usb
from fpga_contracts.errors import FPGAToolError

# Host-only code, independent of Pypeline and the reference simulator.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'projects/anana-i'))
from anana_i.jtag import framing as w

REQUEST = struct.Struct('<BBBB8sIQB32s16sIH49x')
RESPONSE = struct.Struct('<BBBBQHI14s')
ABI_STATUS = ('OK', 'MALFORMED', 'UNSUPPORTED', 'DENIED', 'STALE', 'NO_ROUTE',
              'BUSY', 'EXHAUSTED', 'NOT_FOUND', 'RANGE', 'CORRUPT', 'HASH_CONFLICT',
              'INVALID_HEADER', 'CANCELLED', 'DEADLINE')
LINK_STATUS = ('OK', 'BUSY', 'STALE', 'MALFORMED', 'DENIED', 'NOT_READY', 'INTERNAL', 'NO_RESULT')
READ, OPEN_HASH, LIST, HISTORY, INSPECT_SELF, INSPECT_ALL = 1, 2, 3, 4, 16, 17
CHUNK = 8191


class ProtocolError(FPGAToolError):
    pass


def require(ok, message):
    if not ok:
        raise ProtocolError(message)


class Link:
    def __init__(self, scan, timeout):
        self.scan = scan
        self.deadline = time.monotonic() + timeout
        self.cookie = secrets.randbelow(2**31) + 1
        self.seen = set()
        self.domain = None
        self.high = 0
        self.pending = None
        self.cleaning = False

    def exchange(self, cell):
        remaining(self.deadline, cleanup=self.cleaning)
        raw = self.scan(cell)
        remaining(self.deadline, cleanup=self.cleaning)
        try:
            reply = w.decode(raw)
        except ValueError as exc:
            raise ProtocolError(f'incompatible or malformed ANJ1 reply: {exc}') from exc
        if reply:
            self.seen.add(reply.cookie)
        return reply

    def rpc(self, kind, seq=0, *, offset=0, request=b''):
        domain = 0 if kind == w.STATUS else self.domain
        # A command can be ignored at CAPTURE without credit. Retry the same
        # generation with a fresh cookie, never a new SUBMIT sequence.
        while True:
            while self.cookie in self.seen:
                self.cookie += 1
            require(self.cookie < 2**32, 'ANJ1 cookie space exhausted')
            cookie = self.cookie
            self.cookie += 1
            self.exchange(w.command(kind, cookie, seq, domain, offset, request))
            for _ in range(4):
                reply = self.exchange(w.POLL)
                if reply is None or reply.cookie != cookie:
                    continue
                require((reply.kind, reply.sequence, reply.offset) == (kind, seq, offset),
                        'ANJ1 reply does not match command')
                require(reply.domain != 0 and (self.domain is None or reply.domain == self.domain),
                        'ANJ1 domain changed or is invalid')
                return reply
            time.sleep(.005)

    @staticmethod
    def ok(reply):
        require(reply.status == w.OK, f'ANJ1 {LINK_STATUS[reply.status]}')
        return reply.data

    def status(self):
        reply = self.rpc(w.STATUS)
        high, state, flags, fault = struct.unpack('<QBBH', self.ok(reply))
        require(not state or high, 'invalid ANJ1 generation/state')
        return dict(domain=reply.domain, sequence=high, state=state,
                    mounted=bool(flags & 1), framing_fault=bool(flags & 2), first_fault=fault)

    def connect(self):
        # Drain old captures before choosing a cookie. A second fresh STATUS
        # also proves a previous session's reply was not our handshake.
        deadline = self.deadline
        self.deadline = min(deadline, time.monotonic() + 5)
        try:
            self.exchange(w.POLL)
            self.exchange(w.POLL)
            first = self.status()
            self.domain = first['domain']
            status = self.status()
            self.high = status['sequence']
            return status
        finally:
            self.deadline = deadline

    @staticmethod
    def healthy(status):
        require(not status['framing_fault'] and not status['first_fault'],
                f"ANJ1 fault 0x{status['first_fault']:04x} (framing={status['framing_fault']})")
        require(status['mounted'], 'ANANA filesystem is not mounted')

    def prepare(self, status):
        self.healthy(status)
        if status['state']:
            self.pending = self.high
            self.disconnect()

    def disconnect(self):
        """Resolve only our known generation; prove idle before releasing USB."""
        if self.pending is None:
            return
        seq = self.pending
        status = self.status()
        require(status['sequence'] <= seq, 'unexpected newer ANJ1 generation')
        if status['state']:
            require(status['sequence'] == seq, 'unexpected retained ANJ1 generation')
            reply = self.rpc(w.DISCONNECT, seq)
            require(reply.status in (w.OK, w.STALE), f'ANJ1 disconnect {LINK_STATUS[reply.status]}')
            while True:
                status = self.status()
                require(status['sequence'] == seq, 'ANJ1 generation changed during cleanup')
                if status['state'] == 0:
                    break
                time.sleep(.01)
        self.pending = None

    def cleanup(self):
        if self.pending is None:
            return
        # The operation budget reserves 15 seconds beyond its normal deadline.
        # Leave five seconds for USB closure and broker finish.
        self.cleaning = True
        self.deadline = time.monotonic() + 10
        self.disconnect()

    def request(self, opcode, *, name=None, digest=None, offset=0, length=0):
        require(opcode in (READ, OPEN_HASH, LIST, HISTORY, INSPECT_SELF, INSPECT_ALL),
                'unsupported host ANJ1 request')
        require(self.pending is None, 'previous ANJ1 result not released')
        require(self.high < 2**64-1, 'ANJ1 sequence space exhausted')
        seq = self.high + 1
        transaction = seq % 16
        selector = 0 if name is None else 2 if digest is not None else 1
        name = name or b''
        route = bytes((1, 5 if opcode in (INSPECT_SELF, INSPECT_ALL) else 2)).ljust(8, b'\0')
        raw = REQUEST.pack(2, transaction, opcode, selector, route, 1, self.domain,
                           len(name), name, digest or bytes(16), offset, length)
        self.pending = seq  # Set before issuing USB I/O, even if SUBMIT's reply is lost.
        reply = self.rpc(w.SUBMIT, seq, request=raw)
        if reply.status == w.STALE:
            status = self.status()
            require(status['sequence'] == seq and status['state'] != 0,
                    'ANJ1 stale submission cannot be reconciled')
        else:
            self.ok(reply)
        self.high = seq
        while True:
            reply = self.rpc(w.TERMINAL, seq)
            if reply.status != w.BUSY:
                break
            time.sleep(.01)
        version, txn, status, reserved, domain, count, epoch, tail = RESPONSE.unpack(self.ok(reply))
        require(version == 2 and txn == transaction and domain == self.domain and
                not reserved and not any(tail) and status < len(ABI_STATUS) and count <= CHUNK,
                'invalid ABI terminal response')
        result = bytearray()
        if status == 0:
            for pos in range(0, count, 128):
                page = self.ok(self.rpc(w.PAGE, seq, offset=pos))
                require(len(page) == min(128, count-pos), 'incorrect ANJ1 page length')
                result.extend(page)
        reply = self.rpc(w.RELEASE, seq)
        if reply.status == w.STALE:
            released = self.status()
            require(released['sequence'] == seq and not released['state'], 'ANJ1 release unconfirmed')
        else:
            self.ok(reply)
        self.pending = None
        require(status == 0, f'ABI {ABI_STATUS[status]}')
        return bytes(result), epoch


@contextmanager
def user2(serial):
    """Open/close the Digilent cable only inside an admitted operation."""
    remaining(required=True)
    try:
        from pyftdi.jtag import JtagEngine
        from pyftdi.bits import BitSequence
        from pyftdi.ftdi import Ftdi
        from pyftdi.usbtools import UsbTools
    except ImportError as exc:
        raise ProtocolError('ANANA JTAG requires PyFtdi; run ./setup fpga') from exc
    engine = JtagEngine(trst=False, frequency=3_000_000)
    closed = reserve_usb()
    try:
        try:
            UsbTools.flush_cache()
            url = 'ftdi://0x0403:0x6010' + (':' + serial if serial else '') + '/1'
            controller = engine._ctrl
            controller._ftdi.timeouts = (250, 250)
            engine.configure(url)
            remaining(required=True)
            controller._ftdi.set_latency_timer(1)
            controller.direction = 0xeb
            controller._ftdi.write_data(bytes((Ftdi.SET_BITS_LOW, 0xe8, 0xeb,
                                               Ftdi.SET_BITS_HIGH, 0x00, 0x60)))
            remaining(required=True)
            engine.reset()  # TAP only, not application reset.
            engine.write_ir(BitSequence(0x03, length=6))  # USER2 exclusively.
        except Exception as exc:
            raise ProtocolError(f'cannot connect to ANANA USER2: {exc}') from exc

        def scan(cell):
            remaining(required=True, cleanup=True)
            require(len(cell) == w.SIZE, 'invalid ANJ1 scan size')
            try:
                engine.change_state('shift_dr')
                result = engine.shift_and_update_register(BitSequence(int.from_bytes(cell, 'little'), length=w.SIZE*8))
                engine.go_idle()
                engine.sync()
                require(len(result) == w.SIZE*8, 'short ANJ1 scan')
                return int(result).to_bytes(w.SIZE, 'little')
            except Exception as exc:
                raise ProtocolError(f'ANANA USER2 scan failed: {exc}') from exc

        yield scan
    finally:
        with confirm_cleanup():
            engine.close(freeze=True)
            closed()


@contextmanager
def connection(serial, timeout):
    # One exclusive broker operation includes the whole command, reconnection,
    # result retirement, and physical handle closure; never use a flash mailbox.
    with operation(timeout + 15), user2(serial) as scan:
        link = Link(scan, timeout)
        try:
            status = link.connect()
            yield link, status
        finally:
            with confirm_cleanup():
                link.cleanup()
