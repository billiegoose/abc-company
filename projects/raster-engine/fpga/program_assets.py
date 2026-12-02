"""Host-only coordinated RDC2/RFV2 publication using the resident MFS1 proxy.

Run under fpgatool's host Python environment. Cross-layout changes must never
request a hot reload: publish both named files, RELEASE, then load a verified
runtime bitstream into volatile SRAM. No sector erase or configuration write.
"""
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fpga.workspace import resolve_tool_root
sys.path.insert(0, str(resolve_tool_root()))
from fpgatool import board_config, openfpgaloader_command, FPGAToolError
from programming.live_flash import Mailbox
from programming.mini_filesystem import MiniFileSystem, JtagSpiFlash, TYPE_NAMES, content_id
from examples.hardware.live_flash_protocol import BEGIN, RELEASE, RELOAD, READY, BUSY, GRANTED, ERROR
from fpga.font_v2 import FONT_FILENAME, FontImage
from fpga.demand_layout import font_layout_signature
from fpga.rounded_format import FILENAME, RDC2_MAGIC


@contextmanager
def board_lease():
    lock = Path.home()/'.yardmaster/resources/abc-company/basys3.lock'
    lock.parent.mkdir(parents=True, exist_ok=True)
    try:
        lock.mkdir()
    except FileExistsError:
        raise FPGAToolError(f'Basys 3 is reserved by another operator: {lock}') from None
    owner = lock/'owner.txt'
    try:
        owner.write_text(f'Raster editor upload PID {os.getpid()}\nWorkspace: {ROOT.parent.parent}\n'
                         f'Acquired UTC: {datetime.now(timezone.utc).isoformat()}\n'
                         'Scope: selected named scene/font assets; volatile load only if explicitly confirmed.\n'
                         'Release after host programming and acknowledgement.\n')
        yield
    finally:
        owner.unlink(missing_ok=True)
        lock.rmdir()


def latest(fs, name, kind):
    entries, _ = fs.read_index()
    entry = next((e for e in reversed(entries) if e.name == name.encode()), None)
    if entry is None or not entry.active or entry.object_type != TYPE_NAMES[kind]:
        raise FPGAToolError(f'Missing active {kind} file {name}; provision qualified runtime assets first')
    data = fs.flash.read(entry.address, entry.length)
    if content_id(data) != entry.content_id:
        raise FPGAToolError(f'Existing {name} failed content verification')
    return data


class PlanFlash:
    """Read-through overlay: validate allocation and journal capacity before writes."""
    def __init__(self, flash):
        self.flash = flash
        self.writes = []
        self.cache = {}

    def read(self, address, length):
        key = address, length
        if key not in self.cache:
            self.cache[key] = self.flash.read(address, length)
        result = bytearray(self.cache[key])
        for start, data, _ in self.writes:
            a, b = max(start, address), min(start+len(data), address+length)
            if a < b:
                result[a-address:b-address] = data[a-start:b-start]
        return bytes(result)

    def program(self, address, data):
        if self.read(address, len(data)) != b'\xff'*len(data):
            raise FPGAToolError('Planned flash program is not erased')
        self.writes.append((address, bytes(data), False))

    def clear_bits(self, address, data):
        if any(a & b != b for a, b in zip(self.read(address, len(data)), data)):
            raise FPGAToolError('Planned flash update would require an erase')
        self.writes.append((address, bytes(data), True))


def planned_pair(fs, scene, font):
    overlay = PlanFlash(fs.flash)
    planned = MiniFileSystem(overlay, start=fs.start, end=fs.end,
                             sector_size=fs.sector_size, legacy_start=fs.legacy_start)
    result = []
    for name, kind, data in ((FONT_FILENAME, 'font', font), (FILENAME, 'scene', scene)):
        entry, changed = planned.add(data, name, TYPE_NAMES[kind])
        if planned.flash.read(entry.address, entry.length) != data:
            raise FPGAToolError(f'Planned {name} blob does not match selected bytes')
        result.append((entry, changed))
    return overlay.writes, result


def verified_bitstream():
    path = os.environ.get('RASTER_RUNTIME_BITSTREAM')
    digest = os.environ.get('RASTER_RUNTIME_BITSTREAM_SHA256', '').lower()
    if not path or not re.fullmatch(r'[0-9a-f]{64}', digest):
        raise FPGAToolError('Configure RASTER_RUNTIME_BITSTREAM and its qualified RASTER_RUNTIME_BITSTREAM_SHA256 before switching fonts')
    path = Path(path).expanduser().resolve()
    if path.suffix != '.bit' or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raise FPGAToolError('Configured runtime bitstream failed SHA-256 verification')
    return path


def validate_pair(scene, font):
    layout = font_layout_signature(FontImage(font))
    if len(scene) < 36:
        raise ValueError('Truncated RDC2 scene')
    magic, dimensions, reserved, nodes, texts, points, checksum, length, signature = struct.unpack_from('<9I', scene)
    if (magic != RDC2_MAGIC or dimensions != 1920 | (1080 << 16) or reserved or
            length != len(scene) or signature != (layout if texts else 0) or
            checksum != (signature + nodes + texts + points + sum(scene[0x100:])) & 0xffffffff):
        raise ValueError('RDC2 scene does not match the selected RFV2 font')
    return layout


@contextmanager
def recovery_mailbox(mailbox_factory, *, pending, allow_cold, board, loader):
    """Restore the bridge only after explicit authorization of pending recovery.

    A failed SRAM load can leave USER2 absent. Recover the transport, not the
    transaction: the existing flash pair might be incomplete and boot with ERROR.
    The caller must still inspect, publish, read back and cold-activate the pair.
    Never catch failures from the body as reasons to reconfigure the device.
    """
    with ExitStack() as stack:
        try:
            mailbox = stack.enter_context(mailbox_factory())
            initial = mailbox.read()
        except FPGAToolError:
            if not (pending and allow_cold):
                raise
            stack.close()
            bitstream = verified_bitstream()
            command = openfpgaloader_command(board, bitstream, persistent=False)
            loader(command, capture_output=True, text=True, check=True)
            mailbox = stack.enter_context(mailbox_factory())
            initial = mailbox.read()
        yield mailbox, initial


def publish(scene, font, *, allow_cold=False, mailbox_factory=Mailbox, loader=subprocess.run,
            flash_factory=JtagSpiFlash, recovery=None):
    layout = validate_pair(scene, font)
    board = board_config('basys3')
    flash = board['flash']
    # The cooperative lease covers the entire inspection, publication and restart.
    # A prior interrupted cold publication may leave disk and active RAM different.
    pending = recovery is not None and recovery.exists()
    if pending and not allow_cold:
        return dict(ok=False, requiresColdRestart=True,
                    error='A previous cold publication requires recovery by an authorized cold restart')
    detected = loader(['openFPGALoader', '--board', 'basys3', '--detect'],
                      capture_output=True, text=True, check=True)
    if not re.search(r'\b(?:0x)?0?362d093\b', detected.stdout + detected.stderr, re.I):
        raise FPGAToolError('JTAG did not identify the expected XC7A35T device')
    with recovery_mailbox(mailbox_factory, pending=pending, allow_cold=allow_cold,
                          board=board, loader=loader) as (mailbox, initial):
        # A previous process can disappear after BEGIN, including while the
        # flash chip is completing its last page program. Observe a grant that
        # arrives while waiting as well as one already present on entry.
        if not initial & GRANTED:
            initial = mailbox.wait(lambda s: not s & BUSY or bool(s & GRANTED),
                                   'Device is busy')
        if initial & GRANTED:
            if not (pending and allow_cold):
                raise FPGAToolError('Flash already granted to another uploader')
            # The caller holds the exclusive host board lease. Only an explicit
            # pending recovery can reclaim abandoned device ownership. Verify
            # the runtime before changing that state, and wait for the actual
            # SPI chip (not just the mailbox) to finish any interrupted program.
            verified_bitstream()
            flash_factory(mailbox.engine)._wait_ready(3)
            mailbox.send(RELEASE)
            initial = mailbox.wait(lambda s: not s & (GRANTED | BUSY),
                                   'Stranded flash ownership did not release')
            # RELEASE deliberately does not activate the potentially mismatched
            # flash assets. The normal pending-recovery path below must inspect
            # both files, publish the complete pair and cold-start successfully.
        if (not initial & READY or initial & ERROR) and not allow_cold:
            raise FPGAToolError('Resident runtime is not ready; recover the board before uploading')
        mailbox.send(BEGIN)
        reload_requested = False
        try:
            mailbox.wait(lambda s: bool(s & GRANTED), 'FPGA did not grant flash access')
            fs = MiniFileSystem(flash_factory(mailbox.engine), start=flash['filesystem_index_offset'],
                                end=flash['size_bytes'], sector_size=flash['erase_block_bytes'],
                                legacy_start=flash['user_data_offset'])
            resident = latest(fs, FONT_FILENAME, 'font')
            resident_scene = latest(fs, FILENAME, 'scene')
            try:
                validate_pair(resident_scene, resident)
                resident_valid = True
            except ValueError:
                resident_valid = False
            # Use exact selected bytes, not merely a compatible glyph layout.
            cold = (not resident_valid or font_layout_signature(FontImage(resident)) != layout
                    or allow_cold or pending)
            if cold and not allow_cold:
                return dict(ok=False, requiresColdRestart=True,
                            error='Selected font layout differs from the resident font; a coordinated cold restart is required')
            bitstream = verified_bitstream() if cold else None
            command = openfpgaloader_command(board, bitstream, persistent=False) if cold else None
            writes, entries = planned_pair(fs, scene, font)
            if cold and recovery is not None:
                # Leave this marker on any interruption or unverified activation.
                # It is shared across all editor worktrees, not an in-memory flag.
                with recovery.open('w') as stream:
                    json.dump({'scene': hashlib.sha256(scene).hexdigest(),
                               'font': hashlib.sha256(font).hexdigest()}, stream)
                    stream.flush()
                    os.fsync(stream.fileno())
            for address, data, clear in writes:
                (fs.flash.clear_bits if clear else fs.flash.program)(address, data)
            for name, kind, expected in ((FONT_FILENAME, 'font', font), (FILENAME, 'scene', scene)):
                if latest(fs, name, kind) != expected:
                    raise FPGAToolError(f'Published {name} differs from selected bytes')
            if not cold:
                # Request validation even for an unchanged journal: the running
                # application, not the disk index, establishes activation.
                mailbox.send(RELOAD)
                reload_requested = True
                expected = ((initial >> 16) + 1) & 65535
                mailbox.wait(lambda s: bool(s & READY) and not s & (BUSY | GRANTED)
                             and s >> 16 == expected, 'Device did not acknowledge reload',
                             fail_on_error=True, timeout=15)
                return dict(ok=True, coldRestart=False)
        finally:
            # Never ask the old runtime to activate a cross-layout pair.
            # A failed RELOAD may already have released ownership.
            status = mailbox.read()
            if status & GRANTED or (not reload_requested and status & BUSY):
                mailbox.send(RELEASE)
                mailbox.wait(lambda s: not s & (GRANTED | BUSY), 'Flash ownership did not release')
    # The proxy connection must be closed before opening the native programmer.
    loader(command, capture_output=True, text=True, check=True)
    with mailbox_factory() as mailbox:
        mailbox.wait(lambda s: bool(s & READY) and not s & (GRANTED | BUSY) and s >> 16 == 1,
                     'Cold-started runtime did not become ready', fail_on_error=True, timeout=15)
    if recovery is not None:
        recovery.unlink(missing_ok=True)
    return dict(ok=True, coldRestart=True)


def main():
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('scene', type=Path)
    parser.add_argument('font', type=Path)
    parser.add_argument('--allow-cold-restart', action='store_true')
    args = parser.parse_args()
    try:
        scene, font = args.scene.read_bytes(), args.font.read_bytes()
        validate_pair(scene, font)
        with board_lease():
            result = publish(scene, font, allow_cold=args.allow_cold_restart,
                             recovery=Path.home()/'.yardmaster/resources/abc-company/raster-font-recovery.json')
    except Exception as exc:
        result = dict(ok=False, error=str(exc))
    print(json.dumps(result))


if __name__ == '__main__':
    main()
