"""Coordinate live mailbox ownership with MFS1 publication."""
from pathlib import Path
from fpga_contracts.errors import FPGAToolError
from programming.mini_filesystem import Entry, MiniFileSystem, JtagSpiFlash, validate_name

def program_live_file(path: Path, *, board: dict, name: str, object_type: int,
                      format_filesystem: bool = False, serial: str | None = None,
                      reload_timeout: int = 3) -> tuple[Entry, bool]:
    """Upload through the resident proxy, then request cache invalidation."""
    from programming.live_flash import Mailbox, flash_grant, release_flash
    from hardware.live_flash_protocol import GRANTED, BUSY, READY, RELOAD

    data = path.read_bytes()
    validate_name(name)
    size = int(board['flash']['size_bytes'])
    legacy_start = int(board['flash']['user_data_offset'])
    start = int(board['flash'].get('filesystem_index_offset', legacy_start))
    sector = int(board['flash']['erase_block_bytes'])
    if len(data) > size - start - sector:
        raise FPGAToolError('file exceeds filesystem data capacity')
    with Mailbox(serial) as mailbox:
        status = mailbox.read()
        if status & GRANTED:
            raise FPGAToolError('flash is already granted to another uploader')
        status = mailbox.wait(lambda s: not s & BUSY, 'device is busy')
        generation = status >> 16
        with flash_grant(mailbox):
            fs = MiniFileSystem(JtagSpiFlash(mailbox.engine), start=start, end=size,
                                sector_size=sector, legacy_start=legacy_start, journal=True)
            if format_filesystem:
                fs.format()
            entry, changed = fs.add(data, name, object_type, source=path)
            if changed or format_filesystem:
                from programming.activity import activity, named_artifact
                with activity('runtime_activation', **named_artifact('MFS1-reload', data)) as complete:
                    mailbox.send(RELOAD)
                    expected = (generation + 1) & 65535
                    mailbox.wait(lambda s: bool(s & READY) and not s & (BUSY | GRANTED)
                                 and s >> 16 == expected,
                                 'device did not acknowledge filesystem reload',
                                 fail_on_error=True, timeout=reload_timeout)
                    complete('generation_ack')
            else:
                release_flash(mailbox)
        return entry, changed
