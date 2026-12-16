"""Use fpgatool's HDL compiler/monitor with a longer capture deadline.

Its CLI allows 90 seconds for VGA acquisition. The larger scene compositor
can take longer to simulate the several frames needed for auto-detection.
This changes only the host wait; the DUT and VGA monitor remain unchanged.
"""
import os
from pathlib import Path
import queue
import resource
import socket
import subprocess
import sys
import threading
import time


def capture(tool_root, source, screenshot, timeout=600):
    # macOS fixes Python's stack reservation at exec time. Verilator needs
    # more than the default 8 MiB for this netlist; launch the compiler runner
    # through a shell with the larger limit already set before Python starts.
    soft, hard = resource.getrlimit(resource.RLIMIT_STACK)
    if sys.platform == 'darwin' and soft != resource.RLIM_INFINITY and soft < 32*1024*1024:
        kilobytes = 65532 if hard == resource.RLIM_INFINITY else min(65532, hard//1024)
        if kilobytes < 32768:
            raise ValueError('HDL compilation requires a stack hard limit of at least 32 MiB')
        code = ('import sys; from pathlib import Path; sys.path.insert(0, sys.argv[1]); '
                'from compiler.hdl_capture import capture; '
                'capture(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]), int(sys.argv[5]))')
        subprocess.run(['/bin/bash', '-c', 'ulimit -s '+str(kilobytes)+' && exec "$@"',
            'scene-hdl', sys.executable, '-c', code, str(Path(__file__).resolve().parents[1]),
            str(tool_root), str(source), str(screenshot), str(timeout)], check=True)
        return
    sys.path.insert(0, str(tool_root))
    from simulation.compiled import operation
    with operation() as admission:
        return _capture(tool_root, source, screenshot, timeout, admission)


def _capture(tool_root, source, screenshot, timeout, admission):
    from simulation.compiled import build, read_stream, stop
    binary = build(source, admission=admission, profile='simulation')
    with socket.socket() as reserve:
        reserve.bind(('127.0.0.1', 0))
        port = reserve.getsockname()[1]
    env = dict(os.environ, VGA_MONITOR_STREAM=f'127.0.0.1:{port}', VGA_MONITOR_FORMAT='ppm')
    env.pop('FPGATOOL_SIM_CYCLES', None)
    env.pop('VGA_MONITOR_FRAMES', None)
    frames, cancelled = queue.Queue(maxsize=2), threading.Event()
    connection = process = None
    screenshot = Path(screenshot)
    started = time.monotonic()
    try:
        with screenshot.with_suffix('.receiver.log').open('w') as log:
            process = subprocess.Popen([str(binary)], env=env, stdout=log, stderr=log)
            while connection is None:
                admission.check()
                try:
                    connection = socket.create_connection(('127.0.0.1', port), timeout=.2)
                    connection.settimeout(None)
                except OSError:
                    if process.poll() is not None or time.monotonic()-started > 10:
                        raise ValueError('HDL monitor failed to start; see '+str(log.name))
                    time.sleep(.02)
            threading.Thread(target=read_stream, args=(connection, frames, cancelled), daemon=True).start()
            print('Acquiring VGA from compiled scene hardware…', flush=True)
            next_progress = started+30
            while time.monotonic()-started < timeout:
                admission.check()
                try:
                    item = frames.get(timeout=.2)
                except queue.Empty:
                    if process.poll() is not None:
                        raise ValueError('HDL simulator exited before capture; see '+str(log.name))
                    if time.monotonic() >= next_progress:
                        print(f'HDL acquisition: {int(time.monotonic()-started)} seconds elapsed', flush=True)
                        next_progress += 30
                    continue
                if isinstance(item, Exception):
                    raise ValueError(str(item)) from item
                frame, _ = item
                admission.reservation.check_scratch(screenshot.parent, frame.width*frame.height*4+65536)
                frame.save(screenshot)
                admission.check()
                print(f'Captured {frame.width} × {frame.height}: {screenshot}', flush=True)
                return
            raise ValueError(f'No HDL VGA frame within {timeout} seconds; see {log.name}')
    finally:
        cancelled.set()
        stop(process)
        if connection:
            connection.close()
