"""Cached HDL compilation and live VGA playback; no Python gate simulation."""
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import queue
import re
import shutil
import socket
import subprocess
import threading
import time

from simulation.vga import Frame

def cache_key(rtl, driver, versions, monitor):
    """Bind immutable HDL and native inputs, independent of export location."""
    digest = hashlib.sha256()
    for data in ((rtl/'top.v').read_bytes(), (rtl/'inputs.json').read_bytes(),
                 driver.encode(), versions.encode(), monitor.read_bytes()):
        digest.update(len(data).to_bytes(8, 'big'))
        digest.update(data)
    return digest.hexdigest()[:24]


from simulation.driver import driver_source


@contextmanager
def operation(owner=None):
    """One admitted producer boundary for compile and every capture consumer."""
    import host_environment as tool
    if owner is None:
        owner = os.environ.get('FPGATOOL_CAPACITY_OWNER_SHA256')
    from nix_execution import active_admission, WRITE_MARGIN
    from build_guard import build_guard
    workspace = tool.ROOT.parent.parent
    with build_guard(workspace, owner):
        admission = active_admission(workspace)
        with admission.reservation.lock_scratch():
            admission.begin()
            admission.check(WRITE_MARGIN)
            yield admission
            admission.check()


def monitored_native(argv, log, admission, *, seconds=None):
    from bounded_podman import monitor_bounded_command
    from nix_execution import WRITE_MARGIN
    log.unlink(missing_ok=True)
    result=monitor_bounded_command(argv,log,lambda:admission.check(WRITE_MARGIN),seconds=seconds,process_group=True)
    result.check_returncode()


def build(source, *, admission, profile='default'):
    import host_environment as tool
    verilator = tool.require_tool('verilator')
    tool.require_tool('make')
    tool.require_tool('c++')
    # bash also handles older Verilator Perl launchers without a shebang.
    with open(verilator, 'rb') as launcher:
        compiler = ['bash', verilator] if launcher.read(2) == b': ' else [verilator]
    versions = tool.output(compiler + ['--version']) + tool.output(['c++', '--version'])
    from simulation.nix import elaborate
    rtl = elaborate(source, admission, profile=profile)
    driver_text = driver_source((rtl/'top.v').read_text())
    monitor = tool.ROOT/'simulation/vendor/vga-monitor-sim/vga_monitor.cpp'
    key = cache_key(rtl, driver_text, versions, monitor)
    out = tool.CACHE_DIR / 'hdl-sim' / key
    binary = out / 'obj' / 'Vtop'
    if binary.is_file() and (out / 'ready').is_file():
        print('Using cached hardware simulation.', flush=True)
        return binary
    admission.check()
    out.mkdir(parents=True, exist_ok=True)
    print('Compiling the design’s VHDL for simulation (first run or changed design)...', flush=True)
    try:
        shutil.copy2(rtl/'top.v', out/'top.v')
        shutil.copy2(rtl/'inputs.json', out/'inputs.json')
        driver = out / 'driver.cpp'
        driver.write_text(driver_text)
        print('Building the fast simulator...', flush=True)
        # Rebuild from scratch after failure, avoiding a stale generated makefile.
        shutil.rmtree(out / 'obj', ignore_errors=True)
        monitored_native(compiler + ['--cc', '--exe', '--top-module', 'top', '--Mdir',
                 str(out / 'obj'), '-Wno-fatal', '-O3', '-CFLAGS', '-O3 -std=c++14',
                 str(out / 'top.v'), str(driver),
                 str(monitor)],
                 out / 'verilator.log',admission)
        monitored_native(['make', '-C', str(out / 'obj'), '-f', 'Vtop.mk', '-j',
                  str(min(os.cpu_count() or 2, 4))], out / 'make.log',admission)
    except (subprocess.CalledProcessError, ValueError) as exc:
        detail = str(exc) if isinstance(exc, ValueError) else 'Hardware simulation compilation failed'
        raise tool.FPGAToolError(f'{detail}; see verilator.log and make.log in {out}. For native simulation use --sim-backend python') from exc
    admission.check()
    (out / 'ready').write_text(key + '\n')
    return binary


from simulation.receiver import read_stream, stop


def launch(binary, args, out, *, admission):
    import host_environment as tool
    from simulation.receiver import launch as receive
    from nix_execution import WRITE_MARGIN
    return receive(binary, args, out,
                   check=lambda: admission.check(WRITE_MARGIN) if admission is not None else None,
                   reserve_frame=lambda path, size: admission.reservation.check_scratch(path, size) if admission is not None else None,
                   ffplay=None if args.no_open else tool.require_tool('ffplay'), error=tool.FPGAToolError)


def simulate(args, source):
    import host_environment as tool
    if args.vga_mode:
        raise tool.FPGAToolError('--vga-mode is a Python backend option; the HDL monitor detects timing from sync signals')
    if not args.no_open:
        tool.require_tool('ffplay')
    try:
        with operation(getattr(args,'capacity_owner_sha256',None)) as admission:
            binary=build(source,admission=admission)
            launch(binary,args,tool.build_dir(args.board,source)/'sim',admission=admission)
    except (OSError,ValueError) as exc:
        raise tool.FPGAToolError(str(exc)) from exc
