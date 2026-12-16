"""Independent, pinned SOJ v2 bridge for the Basys 3 qualification cycle."""
from contextlib import contextmanager
import gzip
import hashlib
from pathlib import Path
import time
import sys

from applepie import confirm_cleanup, reserve_usb, remaining, run_hardware, set_flash_write_pending
from flash_qualification import FLASH_SIZE, SCRATCH_START, require, FIXED_RECORD, machine_frame
from flash_write_runner import save_bytes, FIXED_STIMULUS, BRIDGE_SHA256

BRIDGE = Path('/usr/local/share/openFPGALoader/spiOverJtag_xc7a35tcpg236.bit.gz')
JEDEC = bytes.fromhex('010215')


def reverse_byte(value):
    return int(f'{value:08b}'[::-1], 2)


def wire_packet(command, payload, read):
    # openFPGALoader v1.1.1 Xilinx::spi_put_v2, one-device chain.
    length = 1 + len(payload)
    require(1 <= length <= 245, 'SPI bridge transfer exceeds reviewed bound')
    short = length <= 32
    header = bytes((((length & 31) << 3) | (2 if short else 0) | 1,))
    if not short:
        header += bytes((length >> 5,))
    packet = header + bytes(reverse_byte(n) for n in bytes((command,))+payload)
    bits = [bool(n & (1 << i)) for n in packet for i in range(8)]
    return bits + [False]*(8 if read else 1), len(header)+1


def decode_wire(bits, offset, count):
    require(len(bits) >= (offset+count)*8+1, 'truncated SOJ response')
    return bytes(sum(int(bits[(offset+i)*8+1+j]) << (7-j) for j in range(8)) for i in range(count))


class Bridge:
    def __init__(self, engine, bits, deadline, log):
        self.engine, self.bits, self.deadline, self.log = engine, bits, deadline, log

    def check(self):
        remaining(self.deadline, required=True)

    def exchange(self, command, payload=b'', *, read=True):
        self.check()
        packet, offset = wire_packet(command, payload, read)
        self.engine.write_ir(self.bits(0x02, length=6))
        self.engine.change_state('shift_dr')
        result = self.engine.shift_and_update_register(self.bits(packet))
        self.engine.reset()
        self.engine.sync()
        return decode_wire(list(result), offset, len(payload)) if read else b''

    def registers(self):
        return self.exchange(0x05, b'\0') + self.exchange(0x35, b'\0')

    def idle(self, timeout=30):
        end = time.monotonic()+timeout
        while True:
            regs = self.registers()
            if not regs[0] & 1:
                require(not regs[0] & 2, 'unexpected flash write-enable latch')
                return regs
            require(time.monotonic() < end, 'flash idle not confirmed')
            time.sleep(.02)

    def identify(self):
        require(self.exchange(0x9f, bytes(3)) == JEDEC, 'unexpected JEDEC identity')
        regs = self.idle()
        self.log.write(f'JEDEC {JEDEC.hex()} SR/CR {regs.hex()}\n'); self.log.flush()
        return regs

    def read_array(self):
        result = bytearray()
        for address in range(0, FLASH_SIZE, 240):
            size = min(240, FLASH_SIZE-address)
            data = self.exchange(0x03, address.to_bytes(3,'big')+bytes(size))
            result.extend(data[3:])
        require(len(result) == FLASH_SIZE, 'incomplete independent array dump')
        return bytes(result)

    def set_quad_enabled(self, enabled):
        """Provision S25FL032P CR[1], preserving every other SR/CR bit.

        The caller must have explicit register-write authorization. Retain the
        broker's pending-write interlock if completion or readback is uncertain.
        No memory-array program or erase command is issued.
        """
        require(type(enabled) is bool, 'quad enable must be a boolean')
        before = self.identify()
        expected = bytes((before[0], (before[1] & ~2) | (2 if enabled else 0)))
        if expected == before:
            return before
        set_flash_write_pending(True)
        self.exchange(0x06, read=False)
        require(self.registers() == bytes((before[0] | 2, before[1])),
                'flash WEL not established or other registers changed')
        self.log.write(f'WRR SR/CR {before.hex()} -> {expected.hex()}\n')
        self.log.flush()
        self.exchange(0x01, expected, read=False)
        after = self.idle()
        require(after == expected, 'quad provisioning register readback differs')
        set_flash_write_pending(False)
        return after

    def mutate(self, command, address, payload=b''):
        require(command in (0xd8, 0x02) and SCRATCH_START <= address < FLASH_SIZE, 'out-of-scope recovery command')
        if command == 0xd8:
            require(address == SCRATCH_START and not payload, 'out-of-scope sector erase')
        else:
            require(0 < len(payload) <= 240 and address+len(payload) <= FLASH_SIZE and address//256 == (address+len(payload)-1)//256, 'out-of-scope page program')
        self.idle()
        self.exchange(0x06, read=False)
        require(self.registers()[0] & 3 == 2, 'flash WEL not established')
        self.log.write(f'command {command:02x} address {address:06x} length {len(payload)} sha256 {hashlib.sha256(payload).hexdigest()}\n'); self.log.flush()
        self.exchange(command, address.to_bytes(3,'big')+payload, read=False)
        self.idle()


@contextmanager
def connect(serial, deadline, log):
    from pyftdi.jtag import JtagEngine
    from pyftdi.bits import BitSequence
    from pyftdi.ftdi import Ftdi
    from pyftdi.usbtools import UsbTools
    closed = reserve_usb()
    engine = None
    try:
        engine = JtagEngine(trst=False, frequency=3_000_000)
        UsbTools.flush_cache()
        engine.configure(f'ftdi://0x0403:0x6010:{serial}/1')
        controller = engine._ctrl
        controller._ftdi.timeouts = (250,250)
        controller._ftdi.set_latency_timer(1)
        controller.direction = 0xeb
        controller._ftdi.write_data(bytes((Ftdi.SET_BITS_LOW,0xe8,0xeb,Ftdi.SET_BITS_HIGH,0,0x60)))
        engine.reset()
        # Pinned USER4 version response is ASCII 02.00 after the initial byte.
        engine.write_ir(BitSequence(0x23,length=6))
        engine.change_state('shift_dr')
        bits = [True]+[False]*47
        response = list(engine.shift_and_update_register(BitSequence(bits)))
        version = bytes(sum(int(response[i*8+j]) << j for j in range(8)) for i in range(1,6))
        log.write(f'SOJ version {version.hex()}\n'); log.flush()
        require(version == b'02.00', 'unexpected independent bridge version')
        engine.reset(); engine.sync()
        yield Bridge(engine, BitSequence, deadline, log)
    finally:
        with confirm_cleanup():
            if engine is not None:
                engine.close(freeze=True)
            closed()


class Transport:
    def __init__(self, tool, recipe, bit, directory, serial, port, deadline, *, artifact_sha256):
        self.tool, self.recipe, self.bit = tool, recipe, bit
        self.directory, self.serial, self.port, self.deadline = Path(directory), serial, port, deadline
        compressed = BRIDGE.read_bytes()
        require(hashlib.sha256(compressed).hexdigest() == BRIDGE_SHA256, 'independent bridge identity differs')
        self.bridge = self.directory/'reviewed-soj-v2.bit'
        self.bridge_sha256 = save_bytes(self.directory, self.bridge.name, gzip.decompress(compressed))['sha256']
        self.artifact_sha256 = artifact_sha256
        require(hashlib.sha256(self.bit.read_bytes()).hexdigest() == artifact_sha256, 'exact firmware artifact changed')
        self.triggered = False
        self.firmware_idle = False
        self.bridge_active = False
        self.last_array = None
        self.last_registers = None

    def configure(self, bit, name):
        from qualification_physical import load
        expected = self.bridge_sha256 if bit == self.bridge else self.artifact_sha256
        require(bit in (self.bridge, self.bit) and hashlib.sha256(bit.read_bytes()).hexdigest() == expected, 'configuration artifact identity changed')
        subdir = self.directory/name
        subdir.mkdir()
        return load(self.tool, self.recipe, bit, subdir, self.serial, self.deadline)

    def snapshot(self, name):
        require(self.bridge_active or name == 'backup' or self.firmware_idle, 'firmware idle not established; refuse reconfiguration')
        self.configure(self.bridge, name+'-bridge')
        with (self.directory/(name+'-spi.log')).open('x') as log, connect(self.serial,self.deadline,log) as bridge:
            before = bridge.identify()
            data = bridge.read_array()
            after = bridge.idle()
            require(before == after, 'registers changed during independent read')
            log.write(f'array sha256 {hashlib.sha256(data).hexdigest()} SR/CR {after.hex()}\n')
        self.bridge_active = True
        self.last_array, self.last_registers = data, after
        return data, after

    def load(self, name):
        self.bridge_active = False
        self.firmware_idle = False
        return self.configure(self.bit, name+'-firmware')

    def validate_uart(self):
        from serial.tools.list_ports import comports
        require(len([p for p in comports() if p.device==self.port and p.serial_number==self.serial and p.vid==0x0403 and p.pid==0x6010])==1,'UART does not match authorized FTDI serial')
        remaining(self.deadline, required=True)

    def trigger(self, stimulus):
        from qualification_physical import _qualification_uart
        require(not self.triggered and stimulus == FIXED_STIMULUS, 'firmware save may be triggered only once')
        self.validate_uart()
        require(self.firmware_idle, 'idle boot diagnostic required before save')
        self.triggered = True
        self.firmware_idle = False
        with _qualification_uart(self.port,timeout=.2,write_timeout=.2) as uart:
            # Use the established bounded transmit worker: drain before close
            # and allow the final byte to leave the FTDI UART. Never retry an
            # ambiguous worker failure or send another copy of the stimulus.
            from scripts.send_uart import _TRANSMIT_WORKER
            fd = uart.fileno()
            with confirm_cleanup():
                run_hardware([sys.executable, '-I', '-c', _TRANSMIT_WORKER,
                    str(Path(__file__).parent/'scripts/send_uart.py'), str(fd), '2'],
                    input_data=stimulus, pass_fds=(fd,),
                    deadline=min(self.deadline,time.monotonic()+5))
            save_bytes(self.directory, 'stimulus.sent', stimulus)

    def query(self, name):
        from qualification_physical import _qualification_uart
        self.validate_uart()
        # Query is read-only. Firmware only responds once its flash controller
        # is idle. Missing/malformed response is NOT permission to reconfigure.
        end = min(self.deadline,time.monotonic()+45)
        with _qualification_uart(self.port,timeout=.3,write_timeout=.2) as uart:
            while time.monotonic() < end:
                remaining(self.deadline,required=True)
                uart.reset_input_buffer()
                require(uart.write(b'R')==1,'incomplete diagnostic request')
                frame = uart.read(11)
                if len(frame)==10 and frame[:1]==b'F' and frame[-1:]==b'\n':
                    if name == 'save':
                        quad = self.recipe.id == 'examples/flash-qspi-write'
                        expected = machine_frame(FIXED_RECORD, 0x39 if quad else 1)
                        if frame != expected and not frame[1] & 2:
                            # A stale pre-save idle diagnostic is not proof of
                            # completion. Only repeat the harmless R query.
                            time.sleep(.2)
                            continue
                    self.firmware_idle = True
                    save_bytes(self.directory,name+'-diagnostic.uart',frame)
                    return frame
                require(not frame,'malformed or trailing diagnostic bytes; idle not established')
                time.sleep(.2)
        require(False,'idle UART diagnostic timed out; retain exclusive board ownership')

    def restore(self, before, current):
        require(self.bridge_active and current == self.last_array and len(current)==len(before)==FLASH_SIZE and current[:SCRATCH_START]==before[:SCRATCH_START], 'recovery requires an independent unchanged outside-scratch dump')
        with (self.directory/'recovery-spi.log').open('x') as log, connect(self.serial,self.deadline,log) as bridge:
            require(bridge.identify()==self.last_registers,'registers changed before recovery')
            if current != before:
                bridge.mutate(0xd8,SCRATCH_START)
                for page in range(SCRATCH_START,FLASH_SIZE,256):
                    for start,end in ((page,page+240),(page+240,page+256)):
                        data=before[start:end]
                        if data != b'\xff'*len(data):
                            bridge.mutate(0x02,start,data)
        return self.snapshot('restored')
