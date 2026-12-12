"""Bound the writes of a parity phase independently of storage polling."""
from contextlib import contextmanager, nullcontext
import json
import os
from pathlib import PurePosixPath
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


def monitor_bounded_command(argv, log, check, *, seconds, log_limit=CONSOLE_BYTES,
                            process_group=False, input_path=None, stderr_log=None, keep_group_on_success=False, pass_fds=()):
    """Cap each attached transcript; optionally preserve binary stdout separately."""
    with (input_path.open('rb') if input_path is not None else nullcontext(subprocess.DEVNULL)) as source, \
            log.open('xb') as stream, \
            (stderr_log.open('xb') if stderr_log is not None else nullcontext(None)) as errors, \
            subprocess.Popen(argv, stdin=source, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE if errors is not None else subprocess.STDOUT,
                             start_new_session=process_group, pass_fds=pass_fds) as process:
        deadline = time.monotonic() + seconds
        next_check = 0
        pipes = {process.stdout: (stream, log_limit)}
        if errors is not None:
            pipes[process.stderr] = (errors, CONSOLE_BYTES)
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
                    chunk = os.read(pipe.fileno(), min(65536, remaining+1))
                    if not chunk:
                        del pipes[pipe]
                        continue
                    if len(chunk) > remaining:
                        raise ValueError(f'FPGA console exceeded its byte limit; see {log}')
                    destination.write(chunk)
                    destination.flush()
                    pipes[pipe] = (destination, remaining-len(chunk))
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
    """One non-swappable guest tmpfs for the build tree and all tool scratch."""
    def __init__(self, host_dir, name):
        self.host_dir = host_dir
        self.root = '/var/tmp/'+name+'-scratch'
        self.work = self.root+'/work'
        self.temp = self.root+'/tmp'
        self.shm = self.root+'/shm'

    def mounts(self, container_dir):
        # The pinned compiler uses POSIX semaphores even with one sweep job.
        return ['-v', f'{self.work}:{container_dir}:rw', '-v', f'{self.temp}:/tmp:rw',
                '-v', f'{self.shm}:/dev/shm:rw']

    def sync(self, source, destination, log):
        # Keep host-owned transcripts and the live attempt manifest outside
        # the guest tool's write access.
        exclude = ['--exclude=/build-manifest.json']
        if log.parent == self.host_dir:
            exclude.append('--exclude=/'+log.name)
        machine('rsync', '-rt', '--checksum', '--omit-dir-times',
                *exclude, '--', source+'/', destination+'/', timeout=90)

    @contextmanager
    def session(self, log):
        machine('mkdir', '-m', '700', '--', self.root)
        try:
            machine('sh', '-ec',
                    'sudo -n mount -t tmpfs -o "$1,uid=$(id -u),gid=$(id -g),mode=0700" tmpfs "$2"',
                    'mount-scratch', f'size={SCRATCH_BYTES},nr_inodes={SCRATCH_INODES},noswap,nodev,nosuid',
                    self.root)
            machine('mkdir', '--', self.work, self.temp, self.shm)
            self.sync(str(self.host_dir), self.work, log)
            yield
        finally:
            machine('sh', '-ec',
                    'if mountpoint -q -- "$1"; then sudo -n umount -- "$1"; fi; rmdir -- "$1"',
                    'unmount-scratch', self.root)

    def collect(self, log):
        # Sparse logical files can be larger than the filesystem's allocated
        # size. Fail closed before copying any bytes to the host.
        result = machine('du', '--apparent-size', '--count-links', '-sB1', '--', self.work,
                         capture_output=True).stdout.split()
        if not result or not result[0].isdecimal() or int(result[0]) > SCRATCH_BYTES:
            raise ValueError('FPGA output exceeds the admitted collection size')
        self.sync(self.work, str(self.host_dir), log)


def run_bounded(argv, log, workspace, name, reservation, volumes, *, seconds):
    from vivado_backend import check_storage, remove_container

    def check():
        check_storage(reservation, PHASE_BYTES, workspace.host_dir, *volumes)

    check()
    check_guest_space()
    with workspace.session(log):
        try:
            result = monitor_bounded_command(argv, log, check, seconds=seconds)
            if result.returncode:
                remove_container(name)
        except BaseException:
            remove_container(name)
            raise
        check()
        workspace.collect(log)
        check_storage(reservation, 0, workspace.host_dir, *volumes)
        return result
