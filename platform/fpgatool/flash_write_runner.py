"""Exact-artifact flash persistence qualification, independent of transport.

The transport must use an independent SPI bridge. No retry of firmware save,
no restoration outside the authorized sector, and no success before full
array and register verification. All evidence stays in the attempt directory.
"""
import hashlib
import json
import os
from pathlib import Path

from applepie import set_flash_write_pending
from flash_qualification import (audit_scratch, verify_persistence, require,
    FLASH_SIZE, SCRATCH_START, SCRATCH_SIZE, FIXED_RECORD, FIXED_STIMULUS,
    machine_frame)

TARGETS = frozenset({'examples/flash-spi-write', 'examples/flash-qspi-write'})
BRIDGE_SHA256 = '7fa2a5bb9445990939fbf4d84421f5c30f9e6e8f79737206cde309bd3efa0040'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save_bytes(directory, name, data):
    path = Path(directory)/name
    with path.open('xb') as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    return {'path': name, 'size': len(data), 'sha256': digest(data)}


def canonical(data):
    return (json.dumps(data, sort_keys=True, separators=(',', ':'))+'\n').encode()


def plan(target, artifact, serial, port, first, repeat, registers, *, quad):
    require(target in TARGETS and quad == (target == 'examples/flash-qspi-write'), 'unreviewed write target')
    require(len(registers) == 2 and not registers[0] & 3, 'flash not idle or register evidence missing')
    require(len(artifact) == 64 and all(c in '0123456789abcdef' for c in artifact), 'invalid artifact digest')
    require(first[SCRATCH_START:SCRATCH_START+4] != FIXED_RECORD, 'scratch already contains the fixed test record; cannot distinguish a new save')
    return {'schema': 2, 'target': target, 'artifact_sha256': artifact,
            'serial': serial, 'uart_port': port, 'idcode': '0x0362d093', 'jedec': '010215',
            'backup': audit_scratch(first, repeat), 'registers': registers.hex(),
            'bridge_gzip_sha256': BRIDGE_SHA256,
            'expected_final_registers': bytes((registers[0], registers[1] | (2 if quad else 0))).hex(),
            'quad_enable_authorized': quad, 'stimulus_hex': FIXED_STIMULUS.hex(),
            'record_hex': FIXED_RECORD.hex(), 'operations': [
                {'kind': 'firmware-erase', 'start': SCRATCH_START, 'length': SCRATCH_SIZE},
                {'kind': 'firmware-program', 'start': SCRATCH_START, 'length': 4},
                {'kind': 'recovery-erase', 'start': SCRATCH_START, 'length': SCRATCH_SIZE},
                {'kind': 'recovery-program-original', 'start': SCRATCH_START, 'length': SCRATCH_SIZE}]}


def preflight(transport, directory, target, artifact, serial, port, *, quad):
    first, registers = transport.snapshot('backup')
    save_bytes(directory, 'backup.bin', first)
    repeat, registers_repeat = transport.snapshot('repeat')
    save_bytes(directory, 'repeat.bin', repeat)
    require(registers == registers_repeat, 'flash registers changed during preflight')
    result = plan(target, artifact, serial, port, first, repeat, registers, quad=quad)
    save_bytes(directory, 'plan.json', canonical(result))
    return result, first, repeat, registers


def execute(transport, directory, target, artifact, serial, port, *, quad, authorization, journal=False):
    """Authorization is the digest of the live, exact backup-bound plan.

    Transport contract: snapshot independently loads the reviewed bridge and
    returns a complete array and idle SR/CR; load configures the exact volatile
    artifact; trigger emits only FIXED_STIMULUS; query returns one complete UART
    frame; restore performs only the authorized final-sector operation and
    independently returns a complete array and idle registers.
    """
    from contextlib import nullcontext
    from programming.activity import activity, named_artifact
    def record(name, data):
        return activity('raw_flash', **named_artifact(name, data)) if journal else nullcontext(lambda *a, **kw: None)
    def restore(written):
        if written == before:
            return transport.restore(before, written)
        with record('qualification-scratch-restore', before[SCRATCH_START:]) as complete:
            restored, after = transport.restore(before, written)
            require(restored == before and after == expected_registers, 'restoration not independently verified')
            complete('independent_readback')
            return restored, after
    proposed, before, repeat, regs = preflight(transport, directory, target, artifact, serial, port, quad=quad)
    require(authorization == digest(canonical(proposed)), 'live flash or exact write authorization differs; no write firmware loaded')
    expected_registers = bytes((regs[0], regs[1] | (2 if quad else 0)))
    evidence = {'plan_sha256': authorization, 'registers_before': regs.hex()}
    # Mark pending BEFORE loading write-capable firmware, and keep the interlock
    # through every subsequent operation until independently verified recovery.
    set_flash_write_pending(True)
    try:
        evidence['load'] = transport.load('initial')
        initial = transport.query('initial')
        evidence['initial_uart'] = save_bytes(directory, 'initial.uart', initial)
        # A newly configured write demo must report the independently read
        # boot record (or the documented invalid-record default).
        original = before[SCRATCH_START:SCRATCH_START+4]
        valid = (original[0] == 0xa5 and original[3] == (original[0]^original[1]^original[2]^0x5a)
                 and all((n>>4)<=9 and (n&15)<=9 for n in original[1:3]))
        boot_record = original if valid else bytes.fromhex('a50000ff')
        boot_flags = (0x18 if quad else 0) | int(valid)
        require(initial == machine_frame(boot_record, boot_flags), 'initial boot diagnostic differs from independent scratch backup')
        expected = before[:SCRATCH_START]+FIXED_RECORD+b'\xff'*(SCRATCH_SIZE-4)
        flags = 0x19 if quad else 1
        with record('qualification-scratch-save', FIXED_RECORD) as complete:
            transport.trigger(FIXED_STIMULUS)
            saved = transport.query('save')
            evidence['saved_uart'] = save_bytes(directory, 'save.uart', saved)
            written, written_regs = transport.snapshot('written')
            evidence['written'] = save_bytes(directory, 'written.bin', written)
            evidence['registers_written'] = written_regs.hex()
            require(len(written) == FLASH_SIZE and written[:SCRATCH_START] == before[:SCRATCH_START], 'outside-scratch mutation; stop for supervised recovery')
            require(written_regs == expected_registers, 'unexpected register effects; stop for supervised recovery')
            if written == expected and saved == machine_frame(FIXED_RECORD, flags | 0x20 if quad else flags):
                complete('independent_readback')
            else:
                complete('unverified', outcome='uncertain')
        # If the save result is wrong, restore the independently audited scratch
        # sector, but never retry the firmware stimulus or claim a pass.
        if written != expected or saved != machine_frame(FIXED_RECORD, flags | 0x20 if quad else flags):
            restored, after = restore(written)
            evidence['restored'] = save_bytes(directory, 'restored.bin', restored)
            evidence['registers_after'] = after.hex()
            require(restored == before and after == expected_registers, 'failed save recovery could not be verified')
            set_flash_write_pending(False)
            require(False, 'save validation failed; original array restored')
        evidence['reload'] = transport.load('reload')
        boot = transport.query('reload')
        evidence['boot_uart'] = save_bytes(directory, 'reload.uart', boot)
        reloaded, reload_regs = transport.snapshot('reloaded')
        evidence['reloaded'] = save_bytes(directory, 'reloaded.bin', reloaded)
        evidence['registers_reloaded'] = reload_regs.hex()
        require(len(reloaded) == FLASH_SIZE and reloaded[:SCRATCH_START] == before[:SCRATCH_START], 'outside-scratch mutation after reload; stop for supervised recovery')
        require(reload_regs == expected_registers, 'unexpected register effects after reload')
        restored, after = restore(reloaded)
        evidence['restored'] = save_bytes(directory, 'restored.bin', restored)
        evidence['registers_after'] = after.hex()
        require(restored == before and after == expected_registers, 'restoration not independently verified')
        set_flash_write_pending(False)
        evidence.update(verify_persistence(before, repeat, written, reloaded, restored,
                        FIXED_RECORD, saved, boot, regs, after, quad=quad))
        evidence['assertion'] = 'flash-scratch-persistence'
        return evidence
    except BaseException as exc:
        # Pending remains set whenever the array is not independently restored.
        # Do not blindly erase after an ambiguous UART/transport interruption.
        # Preserve the failure without masking the original exception.
        try:
            save_bytes(directory, 'failure.json', canonical({**evidence, 'error': str(exc) or type(exc).__name__}))
        except Exception:
            pass
        raise
