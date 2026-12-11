"""Opportunistic, byte-preserving compression of a completed build."""

import os
from pathlib import Path
import plistlib
import re
import shutil
import stat
import subprocess
import sys
import tempfile

from storage_policy import build_reservation

# Yosys and nextpnr emit their creator before the module dictionary. The
# raster mapping transforms preserve this header. Timing reports also end
# in .json, so use the header to distinguish netlists from those reports.
JSON_NETLIST = re.compile(rb'\s*\{\s*"creator"\s*:\s*"(Yosys |Next Generation Place and Route )')
COMPRESSED = 0x20  # UF_COMPRESSED from Darwin sys/stat.h


def apfs(path):
    lines = subprocess.check_output(['/bin/df', '-P', path]).splitlines()
    device, *_ = os.fsdecode(lines[-1]).split()
    if not device.startswith('/dev/disk'):
        return False
    info = subprocess.check_output(['/usr/sbin/diskutil', 'info', '-plist', device])
    return plistlib.loads(info).get('FilesystemType') == 'apfs'


def allocated(info):
    return info.st_blocks * 512


def metadata(path, info):
    # Darwin hides decmpfs attributes by default. Provenance, creation and
    # change times describe the replacement inode. Skip the ACL display header.
    attrs = subprocess.check_output(['/usr/bin/xattr', path]).splitlines()
    xattrs = {
        name: subprocess.check_output(['/usr/bin/xattr', '-px', name, path])
        for name in attrs if name != b'com.apple.provenance'
    }
    acl = subprocess.check_output(['/bin/ls', '-led', path]).splitlines()[1:]
    return (info.st_mode, info.st_uid, info.st_gid, info.st_mtime_ns,
            info.st_flags & ~COMPRESSED, acl, xattrs)


def capture_reservation(workspace, owner_sha256=None):
    from build_guard import current_guard
    if current_guard() is not None:
        return current_guard()
    if sys.platform == 'darwin':
        try:
            return build_reservation(workspace, owner_sha256)
        except (OSError, ValueError):
            # Report the missing reservation only if compression would run.
            pass
    return None


def compress_one(path, applesauce, reservation, lock_fd):
    original = path.lstat()
    if (not stat.S_ISREG(original.st_mode) or original.st_nlink != 1
            or original.st_flags & COMPRESSED or not original.st_size):
        return
    if path.suffix == '.json':
        with path.open('rb') as stream:
            if JSON_NETLIST.match(stream.read(256)) is None:
                return
    # The staged copy and Apple's compressed encoding can coexist. Round up
    # and allow for filesystem metadata. Copies are processed sequentially.
    required = 2 * max(original.st_size, allocated(original)) + 1024**2
    reservation.check_scratch(path.parent, required)
    expected = metadata(path, original)
    if b'com.apple.ResourceFork' in expected[-1]:
        raise ValueError('existing resource fork')
    with tempfile.TemporaryDirectory(dir=path.parent, prefix='.compress-') as temporary:
        copy = Path(temporary)/path.name
        # Writers retain the scratch lock if the parent is killed mid-copy.
        subprocess.run(['/bin/cp', '-p', path, copy], check=True, pass_fds=(lock_fd,))
        subprocess.run([applesauce, 'compress', '--verify', copy], check=True,
                       stdout=subprocess.PIPE, pass_fds=(lock_fd,))
        compressed = copy.lstat()
        if not compressed.st_flags & COMPRESSED or allocated(compressed) >= allocated(original):
            raise ValueError('applesauce did not reduce allocated storage')
        if metadata(copy, compressed) != expected:
            raise ValueError('compressed copy failed metadata verification')
        comparison = subprocess.run(['/usr/bin/cmp', '-s', path, copy])
        if comparison.returncode != 0:
            raise ValueError('compressed copy failed byte verification')
        os.utime(copy, ns=(original.st_atime_ns, original.st_mtime_ns))
        with copy.open('rb') as stream:
            os.fsync(stream.fileno())
        current = path.lstat()
        if (current.st_dev, current.st_ino, current.st_ctime_ns) != (
                original.st_dev, original.st_ino, original.st_ctime_ns):
            raise ValueError('original changed during compression')
        reservation.check_scratch(path.parent, 0)
        os.replace(copy, path)
    print(f'Compressed {path.name}: {allocated(original)} → {allocated(compressed)} allocated bytes', flush=True)


def compress_attempt(directory, reservation):
    if sys.platform != 'darwin':
        return
    generated = directory/'pipelinec'
    if not generated.is_dir() or generated.resolve() != generated.absolute() or not apfs(generated):
        return
    applesauce = shutil.which('applesauce')
    if applesauce is None:
        raise ValueError('install applesauce with brew install Dr-Emann/homebrew-tap/applesauce')
    if reservation is None:
        raise ValueError('no measurable admitted scratch space in this build capacity lease')
    with reservation.lock_scratch() as lock_fd:
        for root, dirs, names in os.walk(generated, followlinks=False):
            dirs[:] = sorted(name for name in dirs if name != 'cache' and not name.startswith('.compress-'))
            for name in sorted(names):
                path = Path(root)/name
                if path.suffix not in ('.json', '.il', '.rtlil'):
                    continue
                try:
                    compress_one(path, applesauce, reservation, lock_fd)
                except (OSError, ValueError, subprocess.SubprocessError) as exc:
                    print(f'fpgatool: could not compress {path}: {exc}', file=sys.stderr)


def compress_retained_netlists(directory, reservation):
    try:
        compress_attempt(directory, reservation)
    except (OSError, ValueError, IndexError, subprocess.SubprocessError) as exc:
        print(f'fpgatool: skipping netlist compression: {exc}', file=sys.stderr)
