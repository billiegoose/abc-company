"""General live flash writes and optional device-owned reloads over JTAG.

The device arbitrates flash ownership and implements its own reload callback.
PyFtdi owns USB throughout programming; openFPGALoader uses a protected local
XVC relay. This module has no asset-format, flash-address or video knowledge.
"""
from contextlib import contextmanager
from threading import Lock
import time

from applepie import (confirm_cleanup, mark_uncertain, operation, remaining,
                      require_flash_idle, reserve_usb, set_flash_write_pending)
from programming.mini_filesystem import JtagSpiFlash

from fpga_contracts.errors import FPGAToolError
from programming.jtag_xvc import JtagRelay
from examples.hardware.live_flash_protocol import (
    MAGIC, BEGIN, RELOAD, RELEASE, READY, GRANTED, BUSY, ERROR, USER2, IR_BITS,
    DEFAULT_URL,
)


class Mailbox:
    def __init__(self, serial=None):
        self.serial = serial
        self._flash_command = None
        self._connection = None
        self._entry_lock = Lock()

    @contextmanager
    def _connected(self):
        with operation():
            self.engine = None
            opened = False
            closed = reserve_usb()
            try:
                self._open()
                opened = True
                yield self
            except BaseException as exc:
                if not opened and self.engine is None and not isinstance(exc, Exception):
                    mark_uncertain()
                raise
            finally:
                with confirm_cleanup():
                    if opened:
                        self._close()
                    elif self.engine is not None:
                        # Configuration may have opened USB before it failed.
                        self.engine.close(freeze=True)
                    # A closed USB handle does not prove the FPGA released flash.
                    if self._flash_command is not None:
                        mark_uncertain()
                    closed()

    def __enter__(self):
        if not self._entry_lock.acquire(blocking=False):
            raise FPGAToolError('live-flash mailbox is already open')
        try:
            self._connection = self._connected()
            return self._connection.__enter__()
        except BaseException:
            self._connection = None
            self._entry_lock.release()
            raise

    def __exit__(self, *args):
        try:
            return self._connection.__exit__(*args)
        finally:
            self._connection = None
            self._entry_lock.release()

    def _open(self):
        try:
            from pyftdi.jtag import JtagEngine
            from pyftdi.bits import BitSequence
            from pyftdi.ftdi import Ftdi
            from pyftdi.usbtools import UsbTools
        except ImportError as exc:
            raise FPGAToolError('live uploads require PyFtdi: '
                'uv pip install --python .venv/bin/python pyftdi==0.57.1') from exc
        self.bits = BitSequence
        self.engine = JtagEngine(trst=False, frequency=3_000_000)
        url = DEFAULT_URL
        if self.serial:
            url = f'ftdi://0x0403:0x6010:{self.serial}/1'
        try:
            # A programmer or cable reconnect can change the USB device's
            # address while a local server stays alive. Discard enumeration
            # descriptors before each new connection; this does not reset USB
            # or close any active interfaces.
            UsbTools.flush_cache()
            self.engine.configure(url)
            # Basys 3's Digilent cable also needs its JTAG buffer enable GPIOs.
            # Match openFPGALoader's digilent cable profile (low E8/EB, high 00/60).
            controller = self.engine._ctrl
            # Small JTAG reads otherwise wait for FTDI's default 16 ms USB
            # latency timer. Index scans perform hundreds of these transfers.
            controller._ftdi.timeouts = (250, 250)
            controller._ftdi.set_latency_timer(1)
            controller.direction = 0xeb
            controller._ftdi.write_data(bytes((Ftdi.SET_BITS_LOW, 0xe8, 0xeb,
                                               Ftdi.SET_BITS_HIGH, 0x00, 0x60)))
            self.engine.reset()  # TAP reset only; never JPROGRAM/FPGA reset.
            self.read()  # Refuse an absent/incompatible bridge before any write.
        except Exception as exc:
            raise FPGAToolError(f'cannot access resident live-flash bridge: {exc}') from exc

    def _close(self):
        # read/send already leave the TAP idle. PyFtdi 0.57.1 rejects the
        # empty TMS sequence produced by a second go_idle() in that state.
        try:
            self.engine.sync()
        finally:
            # Keep the Digilent buffer-control pins stable across the USB
            # handoff to openFPGALoader and later mailbox connections.
            self.engine.close(freeze=True)

    def read(self):
        remaining(cleanup=True)
        self.engine.write_ir(self.bits(USER2, length=IR_BITS))
        value = int(self.engine.read_dr(64))
        self.engine.go_idle()
        self.engine.sync()
        if value & 0xffffffff != MAGIC:
            raise FPGAToolError('running design has no compatible live-flash bridge '
                f'(USER2 signature 0x{value & 0xffffffff:08x}); '
                'load a design implementing the live-flash mailbox first')
        status = value >> 32
        if self._flash_command in (RELEASE, RELOAD) and not status & (GRANTED | BUSY):
            self._flash_command = None
        return status

    def send(self, command):
        if command in (RELOAD, RELEASE):
            require_flash_idle()
        remaining(cleanup=command == RELEASE)
        self._flash_command = command
        self.engine.write_ir(self.bits(USER2, length=IR_BITS))
        self.engine.write_dr(self.bits((MAGIC << 32) | command, length=64))
        self.engine.go_idle()
        self.engine.sync()

    def wait(self, predicate, message, *, fail_on_error=False, timeout=3):
        deadline = time.monotonic() + timeout
        while True:
            status = self.read()
            if fail_on_error and status & ERROR:
                raise FPGAToolError('device rejected the data or failed to reload')
            if predicate(status):
                return status
            if time.monotonic() >= deadline:
                raise FPGAToolError(message)
            time.sleep(0.01)


@contextmanager
def flash_grant(mailbox):
    """Keep cleanup available until release or activation is verified."""
    granted = False
    try:
        mailbox.send(BEGIN)
        mailbox.wait(lambda s: bool(s & GRANTED), 'FPGA did not grant flash access')
        granted = True
        yield
    except BaseException:
        try:
            # RELEASE cancels a pending grant and is ignored during an
            # already-started reload. In either case verify quiescence.
            with confirm_cleanup():
                if not granted or mailbox.read() & (GRANTED | BUSY):
                    release_flash(mailbox)
        except Exception:
            pass
        raise


def release_flash(mailbox):
    mailbox.send(RELEASE)
    mailbox.wait(lambda s: not s & (GRANTED | BUSY),
                 'device did not release flash ownership')


def program_live_data(binary, program, *, reload=False, reload_timeout=3,
                      serial=None, mailbox_factory=Mailbox, relay_factory=JtagRelay):
    """Run a verified programmer callback under exclusive flash ownership.

    The caller checks board flash ranges. The device's RELOAD hook knows its
    own addresses and formats; no address/length is sent by this mailbox ABI.
    """
    if not binary.is_file() or binary.stat().st_size == 0:
        raise FPGAToolError('live upload requires a nonempty binary file')
    with operation(), mailbox_factory(serial) as mailbox:
        status = mailbox.read()
        if status & GRANTED:
            raise FPGAToolError('flash is already granted to an uploader; '
                               'finish or abort that upload first')
        status = mailbox.wait(lambda s: not s & BUSY, 'device is busy')
        generation = status >> 16
        with flash_grant(mailbox):
            failure = None
            with relay_factory(mailbox.engine) as relay:
                set_flash_write_pending(True)
                try:
                    program(relay)
                except BaseException as exc:
                    failure = exc
            # The relay must be fully closed before sending USER1 status reads.
            if failure is not None:
                JtagSpiFlash(mailbox.engine).drain_interrupted_write(30)
                raise failure
            set_flash_write_pending(False)
            if reload:
                from programming.activity import activity, artifact
                with activity('runtime_activation', **artifact(binary)) as complete:
                    mailbox.send(RELOAD)
                    expected = (generation + 1) & 0xffff
                    mailbox.wait(lambda s: bool(s & READY) and not s & (BUSY | GRANTED)
                                 and s >> 16 == expected,
                                 'device did not acknowledge reload completion',
                                 fail_on_error=True, timeout=reload_timeout)
                    complete('generation_ack')
            else:
                release_flash(mailbox)
