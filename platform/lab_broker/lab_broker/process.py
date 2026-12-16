"""Host process creation identity; never interpret an unknown query as death."""
from dataclasses import dataclass
import ctypes
import errno
import os
from pathlib import Path
import re
import sys


@dataclass(frozen=True)
class Process:
    pid: int
    birth: str
    parent: int
    uid: int
    name: str
    tty: bool

    @property
    def ref(self):
        return dict(pid=self.pid, birth=self.birth)

    @property
    def shell(self):
        return self.uid == os.getuid() and self.tty and self.name in ('bash', 'zsh')


class BSDInfo(ctypes.Structure):
    # Darwin PROC_PIDTBSDINFO (sys/proc_info.h), including microsecond start time.
    _fields_ = [('head', ctypes.c_uint32 * 12), ('comm', ctypes.c_char * 16),
                ('name', ctypes.c_char * 32), ('tail', ctypes.c_uint32 * 6),
                ('sec', ctypes.c_uint64), ('usec', ctypes.c_uint64)]


def inspect(pid):
    """Return None on definite exit, raise OSError on an indeterminate query."""
    if sys.platform == 'darwin':
        lib = ctypes.CDLL('/usr/lib/libproc.dylib', use_errno=True)
        query = lib.proc_pidinfo
        query.argtypes = [ctypes.c_int, ctypes.c_int, ctypes.c_uint64,
                          ctypes.c_void_p, ctypes.c_int]
        query.restype = ctypes.c_int
        info = BSDInfo()
        ctypes.set_errno(0)
        n = query(pid, 3, 0, ctypes.byref(info), ctypes.sizeof(info))
        if n != ctypes.sizeof(info):
            error = ctypes.get_errno()
            if n == 0 and error == errno.ESRCH:
                return None
            raise OSError(error or errno.EIO, 'process identity unavailable')
        flags, status, _, actual, parent, uid = info.head[:6]
        if actual != pid or not info.sec or info.usec >= 1000000:
            raise OSError('invalid process identity')
        if status == 5:  # SZOMB
            return None
        return Process(pid, f'darwin:{info.sec}:{info.usec}', parent, uid,
                       info.comm.decode(errors='replace'), bool(flags & 0x40))
    if sys.platform.startswith('linux'):
        root = Path('/proc') / str(pid)
        try:
            # One stat snapshot supplies parent, terminal and creation time.
            with (root / 'stat').open() as stream:
                uid = os.fstat(stream.fileno()).st_uid
                prefix, fields = stream.read().rsplit(')', 1)
            name = prefix.split('(', 1)[1]
            fields = fields.split()
            boot = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
            if fields[0] in ('Z', 'X'):
                return None
            return Process(pid, f'linux:{boot}:{fields[19]}', int(fields[1]), uid,
                           name, int(fields[4]) != 0)
        except (FileNotFoundError, ProcessLookupError):
            return None
        except (IndexError, ValueError) as exc:
            raise OSError('invalid process identity') from exc
    raise OSError('unsupported process identity platform')


def valid_ref(ref):
    return (isinstance(ref, dict) and set(ref) == {'pid', 'birth'} and
            type(ref['pid']) is int and 1 < ref['pid'] < 2**31 and
            isinstance(ref['birth'], str) and
            re.fullmatch(r'(?:darwin:[0-9]{1,20}:[0-9]{1,6}|linux:[0-9a-f-]{36}:[0-9]{1,20})', ref['birth']) is not None)


def client_id(ref, *, command=False):
    return f"{'shell-command' if command else 'shell'}:{ref['pid']}:{ref['birth']}"


def match(ref, *, shell=False, query=inspect):
    try:
        proc = query(ref['pid'])
    except OSError:
        return None
    return bool(proc and proc.ref == ref and proc.uid == os.getuid() and
                (not shell or proc.shell))
