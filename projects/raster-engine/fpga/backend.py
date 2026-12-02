"""Export and live-upload rounded scenes through the named-file service."""
from __future__ import annotations

import argparse
import json
import os
import signal
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from fpga.rounded_format import FILENAME, compile_rounded_scene
from fpga.workspace import fpgatool_command

OUTPUT = Path(__file__).resolve().parent/'build'
PRODUCTION_VERSION = 2


def run_programmer(command):
    # fpgatool starts openFPGALoader as a child. A timeout must stop both before
    # the API permits another upload to use the same cable/flash.
    child = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, start_new_session=True)
    try:
        stdout, stderr = child.communicate(timeout=180)
    except subprocess.TimeoutExpired:
        os.killpg(child.pid, signal.SIGTERM)
        try:
            child.communicate(timeout=3)
        except subprocess.TimeoutExpired:
            os.killpg(child.pid, signal.SIGKILL)
            child.communicate()
        raise
    return subprocess.CompletedProcess(command, child.returncode, stdout, stderr)


def export(scene, directory=OUTPUT, *, font=None, version=PRODUCTION_VERSION):
    image = compile_rounded_scene(scene, font, version=version)
    data = image.to_bytes()
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    fd, filename = tempfile.mkstemp(prefix='c-programs-', suffix='.bin', dir=directory)
    with os.fdopen(fd, 'wb') as stream:
        stream.write(data)
    return dict(path=filename, filename=Path(filename).name, bytes=len(data),
                engine='rounded', version=image.version, fileName=FILENAME,
                nodes=len(image.entrants)//2, textObjects=len(image.texts),
                codepoints=len(image.codepoints))


def program(scene, directory=OUTPUT, *, font=None, version=PRODUCTION_VERSION):
    result = export(scene, directory, font=font, version=version)
    command = [fpgatool_command(), 'program-file', result['path'], '--board', 'basys3',
               '--name', FILENAME, '--type', 'scene', '--reload-timeout', '15']
    try:
        completed = run_programmer(command)
    except FileNotFoundError:
        return dict(**result, ok=False, error='fpgatool is not available on the server PATH')
    except subprocess.TimeoutExpired:
        return dict(**result, ok=False, error='FPGA upload timed out after 180 seconds')
    log = (completed.stdout+'\n'+completed.stderr).strip()
    return dict(**result, ok=completed.returncode == 0, log=log[-12000:],
                error=None if completed.returncode == 0 else
                f'fpgatool {command[1]} exited with status {completed.returncode}')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=('export', 'program'))
    parser.add_argument('--scene', type=Path, help='Compiled scene JSON; stdin if omitted')
    parser.add_argument('--font', type=Path, help='Alternate RFV2 font for offline export only')
    # Former explicit rounded requests remain safe during a server upgrade.
    parser.add_argument('--engine', choices=('rounded',), default='rounded', help=argparse.SUPPRESS)
    parser.add_argument('--version', type=int, choices=(1, 2), default=PRODUCTION_VERSION,
                        help='Scene format version; must match the resident firmware (default: RDC2)')
    args = parser.parse_args()
    if args.font and args.action != 'export':
        parser.error('--font is offline export only; changing the resident font layout requires a coordinated cold start')
    try:
        from fpga.font_v2 import load_font
        font = load_font(args.font) if args.font else None
        scene = json.loads(args.scene.read_text()) if args.scene else json.load(sys.stdin)['scene']
        result = program(scene, version=args.version) if args.action == 'program' else dict(**export(scene, font=font, version=args.version), ok=True)
        print(json.dumps(result))
    except (ValueError, KeyError, TypeError, OSError) as error:
        print(json.dumps(dict(ok=False, error=str(error))))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
