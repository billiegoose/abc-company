#!/usr/bin/env python3
"""Send text or a file at 115200 8-N-1 using one configured serial connection."""
import argparse
import math
import os
from pathlib import Path
import subprocess
import sys
import termios
import time


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from applepie import LeaseError, confirm_cleanup, operation, run_hardware


_TRANSMIT_WORKER = """
import runpy
import sys

transmit = runpy.run_path(sys.argv[1])['_transmit']
transmit(int(sys.argv[2]), sys.stdin.buffer.read(), float(sys.argv[3]))
"""


def _transmit(fd, payload, delay_ms):
    # The parent opened and configured this descriptor under admission. Run
    # blocking writes and POSIX drain in a child that can be stopped at cutoff.
    os.set_blocking(fd, True)
    if delay_ms:
        for byte in payload:
            if os.write(fd, bytes([byte])) != 1:
                raise OSError('Serial write made no progress')
            termios.tcdrain(fd)
            time.sleep(delay_ms / 1000)
    else:
        pending = memoryview(payload)
        while pending:
            count = os.write(fd, pending)
            if count == 0:
                raise OSError('Serial write made no progress')
            pending = pending[count:]
    termios.tcdrain(fd)


def send(port, payload, delay_ms=0):
    if not math.isfinite(delay_ms) or delay_ms < 0:
        raise ValueError('delay must be finite and nonnegative')
    with operation():
        fd = os.open(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        try:
            attrs = termios.tcgetattr(fd)
            attrs[0] = 0  # No input transformations or software flow control.
            attrs[1] = 0  # Preserve LF; no terminal output transformations.
            flow = getattr(termios, 'CRTSCTS', 0)
            attrs[2] = ((attrs[2] & ~(termios.CSIZE | termios.PARENB | termios.CSTOPB | flow))
                        | termios.CS8 | termios.CREAD | termios.CLOCAL)
            attrs[3] = 0  # No echo or canonical terminal processing.
            attrs[4] = attrs[5] = termios.B115200
            attrs[6][termios.VMIN] = 0
            attrs[6][termios.VTIME] = 0
            termios.tcsetattr(fd, termios.TCSANOW, attrs)
            with confirm_cleanup():
                run_hardware(
                    [sys.executable, '-I', '-c', _TRANSMIT_WORKER,
                     str(Path(__file__).resolve()), str(fd), str(delay_ms)],
                    input_data=payload, pass_fds=(fd,),
                )
        finally:
            with confirm_cleanup():
                os.close(fd)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument('--text', help='UTF-8 text to send verbatim')
    source.add_argument('--file', type=Path, help='Send the exact bytes of this file')
    parser.add_argument('--newline', action='store_true', help='Append LF')
    parser.add_argument('--delay-ms', type=float, default=0,
                        help='Optional pause after each byte to diagnose continuous-stream issues')
    args = parser.parse_args()
    if not math.isfinite(args.delay_ms) or args.delay_ms < 0:
        parser.error('--delay-ms must be finite and nonnegative')
    try:
        payload = args.file.read_bytes() if args.file else args.text.encode('utf-8')
        if args.newline:
            payload += b'\n'
        send(args.port, payload, args.delay_ms)
    except (LeaseError, OSError, subprocess.SubprocessError, termios.error, UnicodeError) as exc:
        parser.exit(1, f'UART send failed: {exc}\n')
    print(f'Sent {len(payload)} bytes at 115200 8-N-1 to {args.port}')


if __name__ == '__main__':
    main()
