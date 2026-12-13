"""Monitor free space during container execution and scratch transfers."""
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import PurePosixPath
import re
import select
import signal
import shlex
import subprocess
import time

MIB = 1024**2
SCRATCH_BYTES = 768*MIB
SCRATCH_INODES = 4096
CONSOLE_BYTES = 16*MIB
GUEST_STATE_BYTES = 128*MIB
# Reserve a whole collection, including space for temporary replacements and
# per-file allocation and metadata on the host's shared filesystem.
COLLECTION_BYTES = SCRATCH_BYTES + SCRATCH_INODES*16*1024
PHASE_BYTES = COLLECTION_BYTES + CONSOLE_BYTES + GUEST_STATE_BYTES


def machine(*argv, capture_output=False, timeout=30):
    return subprocess.run(['podman', 'machine', 'ssh', shlex.join(argv)], check=True,
                          timeout=timeout, capture_output=capture_output, text=True)


def check_guest_space():
    store = json.loads(subprocess.check_output(
        ['podman', 'info', '--format', '{{json .Store}}'], text=True, timeout=15))
    for key in ('graphRoot', 'runRoot'):
        path = store.get(key)
        if not isinstance(path, str) or not PurePosixPath(path).is_absolute():
            raise ValueError(f'cannot establish the Podman guest {key}')
        rows = machine('df', '-B1', '--output=avail', '--', path, capture_output=True).stdout.splitlines()
        if len(rows) != 2 or not rows[1].strip().isdecimal():
            raise ValueError(f'cannot measure free space in Podman guest at {path}')
        if int(rows[1]) < GUEST_STATE_BYTES:
            raise ValueError(f'Podman guest {path} needs {GUEST_STATE_BYTES} free bytes')


def monitor_bounded_command(argv, log, check, *, seconds=None, log_limit=None,
                            process_group=False, input_path=None, stderr_log=None, keep_group_on_success=False, pass_fds=()):
    """Monitor actual capacity throughout execution; optionally verify a known stream bound."""
    with (input_path.open('rb') if input_path is not None else nullcontext(subprocess.DEVNULL)) as source, \
            log.open('xb') as stream, \
            (stderr_log.open('xb') if stderr_log is not None else nullcontext(None)) as errors, \
            subprocess.Popen(argv, stdin=source, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE if errors is not None else subprocess.STDOUT,
                             start_new_session=process_group, pass_fds=pass_fds) as process:
        deadline = float('inf') if seconds is None else time.monotonic() + seconds
        next_check = 0
        pipes = {process.stdout: (stream, log_limit)}
        if errors is not None:
            pipes[process.stderr] = (errors, None)
        completed = False
        try:
            while pipes:
                now = time.monotonic()
                if now >= deadline:
                    raise ValueError(f'FPGA command timed out; see {log}')
                if now >= next_check:
                    check()
                    next_check = now + 1
                ready, _, _ = select.select(list(pipes), [], [], max(0, min(next_check, deadline)-now))
                for pipe in ready:
                    destination, remaining = pipes[pipe]
                    chunk = os.read(pipe.fileno(), 65536 if remaining is None else min(65536, remaining+1))
                    if not chunk:
                        del pipes[pipe]
                        continue
                    if remaining is not None and len(chunk) > remaining:
                        raise ValueError(f'FPGA console exceeded its byte limit; see {log}')
                    destination.write(chunk)
                    destination.flush()
                    pipes[pipe] = (destination, None if remaining is None else remaining-len(chunk))
            while process.poll() is None:
                if time.monotonic() >= deadline:
                    raise ValueError(f'FPGA command timed out; see {log}')
                check()
                time.sleep(0.1)
            check()
            completed = True
            return subprocess.CompletedProcess(argv, process.returncode)
        finally:
            if process_group and (not completed or not keep_group_on_success):
                try: os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError: pass
            elif process.poll() is None:
                process.kill()
            process.wait()


class BoundedWorkspace:
    """Private disk-backed guest scratch, monitored throughout its lifetime."""
    def __init__(self, host_dir, name):
        if not re.fullmatch(r'[A-Za-z0-9_-]+', name):
            raise ValueError('unsafe guest scratch name')
        self.host_dir = host_dir
        self.root = '/var/tmp/'+name+'-scratch'
        self.work = self.root+'/work'
        self.temp = self.root+'/tmp'
        self.shm = self.root+'/shm'

    def mounts(self, container_dir):
        # The pinned compiler uses POSIX semaphores even with one sweep job.
        return ['-v', f'{self.work}:{container_dir}:rw', '-v', f'{self.temp}:/tmp:rw',
                '-v', f'{self.shm}:/dev/shm:rw']

    def sync(self, source, destination, log, check):
        exclude = ['--exclude=/build-manifest.json']
        if log.parent == self.host_dir:
            exclude.append('--exclude=/'+log.name)
        command = ['rsync', '-rt', '--checksum', '--omit-dir-times',
                   *exclude, '--', source+'/', destination+'/']
        label = 'collect' if source == self.work else 'stage'
        monitor_bounded_command(
            ['podman', 'machine', 'ssh', shlex.join(command)],
            log.with_name(log.name+'.'+label+'.log'), check,
            process_group=True).check_returncode()

    @contextmanager
    def session(self, log, check):
        machine('mkdir', '-m', '700', '--', self.root)
        try:
            machine('mkdir', '-m', '700', '--', self.work, self.temp, self.shm)
            self.sync(str(self.host_dir), self.work, log, check)
            yield
        finally:
            machine('rm', '-rf', '--', self.root, timeout=120)

    def collect(self, log, check):
        self.sync(self.work, str(self.host_dir), log, check)


def run_bounded(argv, log, workspace, name, reservation, volumes, *, seconds):
    from vivado_backend import check_storage, remove_container

    def check():
        check_storage(reservation, 0, workspace.host_dir, *volumes)
        rows = machine('df', '-B1', '--output=avail', '--', '/var/tmp', capture_output=True).stdout.splitlines()
        if len(rows) != 2 or not rows[1].strip().isdecimal() or int(rows[1]) < 2*1024**3:
            raise ValueError('guest scratch filesystem below shutdown safety threshold')

    check()
    check_guest_space()
    with workspace.session(log, check):
        try:
            result = monitor_bounded_command(argv, log, check, seconds=seconds)
            if result.returncode:
                remove_container(name)
        except BaseException:
            remove_container(name)
            raise
        check()
        workspace.collect(log, check)
        check_storage(reservation, 0, workspace.host_dir, *volumes)
        return result
