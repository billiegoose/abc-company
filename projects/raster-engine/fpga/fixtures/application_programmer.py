"""Isolated HTTP integration fixture: replace device I/O, never lease admission.

Invoked only by the test's disposable host-Python launcher. The real backend,
asset CLI, broker transport, operation, Mailbox context, flash grant, MFS1,
compiler, asset validation and child-programmer orchestration remain in use.
"""
import json
import os
from pathlib import Path
import runpy
import sys

home = Path.home()
assert (home / 'mock-hardware-only').is_file()
script = Path(sys.argv[1]).resolve()
project = script.parents[1]
sys.path[:0] = [str(project), str(project.parents[1] / 'platform/fpgatool')]
import applepie
import host_environment as fpgatool
from programming import live_flash, mini_filesystem
from hardware.live_flash_protocol import BEGIN, RELEASE, RELOAD, READY, GRANTED, BUSY
from tests.python.test_program_assets import MemoryFlash

flash_path = home / 'mock-flash.bin'
status_path = home / 'mock-mailbox.json'
mode = (home / 'mock-mode').read_text().strip()
log = home / 'mock-hardware.log'


def observe(event):
    assert applepie.remaining(required=True) > 0
    with log.open('a') as stream:
        stream.write(event + '\n')


class Flash(MemoryFlash):
    def __init__(self, engine=None):
        super().__init__()
        if flash_path.exists():
            self.data[:] = flash_path.read_bytes()
        else:
            raise AssertionError('mock flash must be provisioned by the test')
        self.writes.clear()

    def read(self, address, length):
        if mode == 'read-failure' and flash_path.exists():
            raise fpgatool.FPGAToolError('mock read failure')
        return super().read(address, length)

    def program(self, address, data):
        observe('flash-program')
        super().program(address, data)
        flash_path.write_bytes(self.data)

    def clear_bits(self, address, data):
        observe('flash-clear')
        super().clear_bits(address, data)
        flash_path.write_bytes(self.data)


def get_status():
    return json.loads(status_path.read_text()) if status_path.exists() else (1 << 16) | READY


def put_status(status):
    status_path.write_text(json.dumps(status))


def open_mailbox(self):
    observe('mailbox-open')
    self.engine = object()


def close_mailbox(self):
    observe('mailbox-close')


def read(self):
    observe('mailbox-read')
    status = get_status()
    if self._flash_command in (RELEASE, RELOAD) and not status & (GRANTED | BUSY):
        self._flash_command = None
    return status


def send(self, command):
    observe({BEGIN: 'BEGIN', RELEASE: 'RELEASE', RELOAD: 'RELOAD'}[command])
    self._flash_command = command
    status = get_status()
    if command == BEGIN:
        put_status(status | GRANTED | BUSY)
    elif command == RELEASE:
        if mode == 'uncertain':
            raise fpgatool.FPGAToolError('mock release failure')
        put_status(status & ~(GRANTED | BUSY))
    elif command == RELOAD:
        if mode == 'uncertain':
            raise fpgatool.FPGAToolError('mock reload failure')
        put_status((((status >> 16) + 1) << 16) | READY)


fpgatool.board_config = lambda name: dict(programmer=dict(type='openfpgaloader', board='basys3', load_mode='sram'),
                                         flash=dict(filesystem_index_offset=0x240000, size_bytes=0x400000,
                                                    erase_block_bytes=0x10000, user_data_offset=0x220000))
live_flash.Mailbox._open = open_mailbox
live_flash.Mailbox._close = close_mailbox
live_flash.Mailbox.read = read
live_flash.Mailbox.send = send
mini_filesystem.JtagSpiFlash = Flash
# A new __main__ imports the patched hardware interfaces; no changes to publish().
sys.argv = sys.argv[1:]
runpy.run_path(str(script), run_name='__main__')
