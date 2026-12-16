"""Simulation frame transport and capture, independent of host admission and CLI."""
import json
import os
from pathlib import Path
import queue
import socket
import subprocess
import threading
import time

from simulation.vga import Frame

def read_stream(connection, frames, cancelled=None):
    """Read exact PPM frames without blocking the viewer/process supervisor."""
    def publish(item):
        while cancelled is None or not cancelled.is_set():
            try:
                frames.put(item, timeout=.1)
                return
            except queue.Full:
                pass
    try:
        with connection.makefile('rb') as stream:
            while True:
                magic = stream.readline()
                if not magic:
                    raise EOFError('VGA stream closed')
                if magic != b'P6\n':
                    raise ValueError('invalid VGA stream header')
                dimensions = stream.readline()
                width, height = map(int, dimensions.split())
                if not (0 < width <= 4096 and 0 < height <= 2160):
                    raise ValueError('invalid VGA stream dimensions')
                if stream.readline() != b'255\n':
                    raise ValueError('invalid VGA stream color depth')
                rgb = stream.read(width * height * 3)
                if len(rgb) != width * height * 3:
                    raise EOFError('incomplete VGA frame')
                publish((Frame(width, height, rgb), magic + dimensions + b'255\n' + rgb))
    except (OSError, EOFError, ValueError) as exc:
        publish(exc)


def stop(process):
    if process is not None and process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()


def launch(binary, args, out, *, check=lambda: None, reserve_frame=lambda path, size: None, ffplay=None, error=ValueError):
    def save(frame,path):
        path=Path(path).resolve()
        reserve_frame(path.parent, frame.width*frame.height*4+65536)
        check();frame.save(path);check()
    check()
    out.mkdir(parents=True, exist_ok=True)
    for path in [out / 'frame.png', out / 'capture.json', *out.glob('frame-[0-9][0-9][0-9][0-9].png')]:
        path.unlink(missing_ok=True)
    limit = args.frames or (1 if args.no_open else None)
    reserve = socket.socket()
    reserve.bind(('127.0.0.1', 0))
    port = reserve.getsockname()[1]
    reserve.close()
    env = dict(os.environ, VGA_MONITOR_STREAM=f'127.0.0.1:{port}', VGA_MONITOR_FORMAT='ppm')
    env.pop('VGA_MONITOR_FRAMES', None)
    if args.cycles:
        env['FPGATOOL_SIM_CYCLES'] = str(args.cycles)
    else:
        env.pop('FPGATOOL_SIM_CYCLES', None)
    if getattr(args, 'uart_file', None):
        uart_file = Path(args.uart_file).expanduser().resolve()
        if not uart_file.is_file():
            raise error(f'UART input file does not exist: {uart_file}')
        env['FPGATOOL_SIM_UART_FILE'] = str(uart_file)
        env['FPGATOOL_SIM_UART_BAUD'] = str(args.uart_baud)
    else:
        env.pop('FPGATOOL_SIM_UART_FILE', None)
        env.pop('FPGATOOL_SIM_UART_BAUD', None)
    simulator = viewer = connection = None
    last = None
    completed=False
    count = 0
    start = time.monotonic()
    frames = queue.Queue(maxsize=2)
    cancelled = threading.Event()
    print('Acquiring VGA sync...' if args.no_open else 'Opening VGA monitor. Close the window or press Ctrl+C to stop.', flush=True)
    try:
        with (out / 'receiver.log').open('w') as log, (out / 'viewer.log').open('w') as vlog:
            simulator = subprocess.Popen([str(binary)], env=env, stdout=log, stderr=log)
            deadline = time.monotonic() + 10
            while connection is None:
                check()
                try:
                    connection = socket.create_connection(('127.0.0.1', port), timeout=.2)
                    connection.settimeout(None)
                except OSError:
                    if simulator.poll() is not None or time.monotonic() > deadline:
                        raise error(f'simulator stopped or failed to start before a VGA frame; check --cycles and {out / "receiver.log"}')
                    time.sleep(.02)
            threading.Thread(target=read_stream, args=(connection, frames, cancelled), daemon=True).start()
            if ffplay:
                viewer = subprocess.Popen([ffplay, '-autoexit', '-loglevel', 'warning',
                    '-probesize', '32', '-analyzeduration', '0', '-window_title', f'fpgatool VGA — {Path(args.source).stem}',
                    '-f', 'image2pipe', '-vcodec', 'ppm', '-framerate', '60', '-i', 'pipe:0'],
                    stdin=subprocess.PIPE, stdout=vlog, stderr=vlog)
                os.set_blocking(viewer.stdin.fileno(),False)
            last_received = time.monotonic()
            while limit is None or count < limit:
                check()
                if time.monotonic()-start>1800:raise ValueError('simulation deadline exceeded')
                if viewer and viewer.poll() is not None:
                    if count == 0:
                        raise error(f'VGA viewer exited before displaying a frame; see {out / "viewer.log"}')
                    break
                try:
                    item = frames.get(timeout=.1)
                except queue.Empty:
                    if simulator.poll() is not None:
                        raise error(f'simulator stopped after {count} frames; check --cycles and {out / "receiver.log"}')
                    timeout = 90 if count == 0 else 20
                    if time.monotonic() - last_received > timeout:
                        raise error(f'no VGA frame for {timeout} seconds; check timing and {out / "receiver.log"}. Unsupported modes/clock primitives can use --sim-backend python')
                    continue
                if isinstance(item, Exception):
                    raise error(f'{item}; see {out / "receiver.log"}')
                last, ppm = item
                count += 1
                last_received = time.monotonic()
                if viewer:
                    try:
                        import select
                        remaining=memoryview(ppm)
                        while remaining:
                            check()
                            if viewer.poll() is not None:raise BrokenPipeError()
                            if time.monotonic()-start>1800:raise ValueError('simulation deadline exceeded')
                            if not select.select([], [viewer.stdin], [], .1)[1]:continue
                            try:n=os.write(viewer.stdin.fileno(),remaining[:65536])
                            except BlockingIOError:continue
                            remaining=remaining[n:]
                    except BrokenPipeError:
                        break
                if args.no_open:
                    save(last,out / f'frame-{count:04d}.png')
                if count == 1:
                    print(f'VGA locked: {last.width} × {last.height}', flush=True)
            completed=True
    finally:
        cancelled.set()
        stop(simulator)
        if viewer and viewer.poll() is None and limit is not None and count >= limit:
            try:
                viewer.stdin.close()
                viewer.wait(timeout=3)
            except (BrokenPipeError, subprocess.TimeoutExpired):
                pass
        stop(viewer)
        if viewer and viewer.stdin and not viewer.stdin.closed:
            try:
                viewer.stdin.close()
            except BrokenPipeError:
                pass
        if connection:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            connection.close()
        if completed and last:
            save(last,out / 'frame.png')
            if args.screenshot:
                save(last,Path(args.screenshot).expanduser().resolve())
            (out / 'capture.json').write_text(json.dumps(dict(
                backend='hdl', width=last.width, height=last.height, frames=count,
                elapsed_seconds=time.monotonic() - start), indent=2) + '\n')
            print(f'Captured {count} frame(s): {out / "frame.png"}', flush=True)
