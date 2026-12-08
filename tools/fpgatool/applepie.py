"""Host-only APPLEPIE v3 client and cooperative FPGA admission."""
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
import fcntl
from functools import wraps
import hashlib
import json
import os
from os import close as _close_fd, open as _open_fd
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import sys
import tempfile
import time
import unicodedata
from uuid import UUID, uuid4

IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}')


class LeaseError(RuntimeError):
    pass


class Unavailable(LeaseError):
    """The connection failed before any request bytes were sent."""


class Denied(LeaseError):
    def __init__(self, code):
        self.code = code
        hint = "; run ./fpga lease inspect and request operator recovery" if code in ("operation_unresolved", "operation_overdue", "recovery_busy", "stale_recovery") else ""
        super().__init__(f'APPLEPIE denied the request ({code}){hint}')


def app_directory():
    return Path.home() / 'Library/Application Support/APPLEPIE'


def session_id():
    session = os.environ.get('PGC_SESSION_ID', '')
    if not IDENTIFIER.fullmatch(session):
        raise LeaseError('set PGC_SESSION_ID to the current PGC routing session')
    return session


def token(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise LeaseError('invalid APPLEPIE credential') from None


def request(session, command, *, timeout=5, **fields):
    payload = json.dumps(dict(version=3, session=session, command=command, **fields),
                         ensure_ascii=False).encode() + b'\n'
    if len(payload) > 4096:
        raise LeaseError('APPLEPIE request exceeds the protocol limit')
    deadline = time.monotonic() + timeout
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as wire:
            wire.settimeout(timeout)
            try:
                wire.connect(str(app_directory() / 'capture.sock'))
            except OSError:
                raise Unavailable('APPLEPIE unavailable') from None
            wire.settimeout(max(0.001, deadline - time.monotonic()))
            wire.sendall(payload)
            reply = bytearray()
            while b'\n' not in reply and len(reply) < 16384:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError
                wire.settimeout(remaining)
                chunk = wire.recv(4096)
                if not chunk:
                    break
                reply.extend(chunk)
        line, separator, _ = reply.partition(b'\n')
        response = json.loads(line) if separator else None
        if not isinstance(response, dict) or response.get('version') != 3 or type(response.get('ok')) is not bool:
            raise ValueError
    except (OSError, ValueError):
        raise LeaseError('APPLEPIE unavailable or returned an invalid reply') from None
    if not response['ok']:
        # Never echo untrusted response strings or credentials.
        code = response.get('code')
        known = ('unauthorized', 'stale_lease', 'stale_ticket', 'lease_yielding',
                 'operation_in_progress', 'operation_unresolved', 'operation_overdue',
                 'invalid_sequence', 'operation_already_completed', 'stale_checkout_epoch', 'checkout_retired',
                 'camera_not_mapped', 'camera_not_allowed', 'camera_permission_denied',
                 'camera_disconnected', 'capture_busy', 'capture_failed',
                   'recovery_busy', 'stale_recovery', 'no_incident', 'stale_operation', 'recovery_scope_denied')
        raise Denied(code if code in known else 'request_rejected')
    return response


def private(path, mode, kind):
    info = path.lstat() if isinstance(path, Path) else os.fstat(path)
    if not kind(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != mode:
        raise LeaseError('APPLEPIE credential storage has unsafe ownership or permissions')


@contextmanager
def credentials(session):
    root = app_directory() / 'fpga-sessions'
    key = hashlib.sha256(session.encode()).hexdigest()
    path = root / (key + '.json')
    try:
        private(root.parent, 0o700, stat.S_ISDIR)
        root.mkdir(mode=0o700, exist_ok=True)
        private(root, 0o700, stat.S_ISDIR)
        with os.fdopen(os.open(root / (key + '.lock'), os.O_CREAT | os.O_RDWR |
                               os.O_NOFOLLOW | os.O_NONBLOCK, 0o600), 'r+b') as lock:
            private(lock.fileno(), 0o600, stat.S_ISREG)
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except FileNotFoundError:
                state = dict(session=session)
            else:
                with os.fdopen(fd, 'rb') as stream:
                    private(stream.fileno(), 0o600, stat.S_ISREG)
                    state = json.loads(stream.read(8193))
                if not isinstance(state, dict) or state.get('session') != session:
                    raise LeaseError('APPLEPIE credentials belong to a different session')
            original = state.copy()

            def save():
                nonlocal original
                if state == original:
                    return
                with tempfile.NamedTemporaryFile(mode='w', dir=root, delete=False) as stream:
                    temporary = Path(stream.name)
                    try:
                        json.dump(state, stream)
                        stream.flush()
                        os.fsync(stream.fileno())
                        os.replace(temporary, path)
                        original = state.copy()
                    finally:
                        temporary.unlink(missing_ok=True)

            yield state, save
    except (OSError, ValueError):
        raise LeaseError('cannot access private APPLEPIE session state') from None


def lease_command(args):
    session = session_id()
    if args.action == 'status':
        status = request(session, 'status').get('lease_status')
        if not isinstance(status, dict):
            raise LeaseError('invalid APPLEPIE status reply')
        for key in ('authorized', 'waiting_count', 'operation_unresolved', 'operation_overdue'):
            value = status.get(key)
            if type(value) in (bool, int):
                print(f'{key}: {value}')
        return
    with credentials(session) as (state, save):
        if args.action == 'checkout':
            name = args.display_name
            if (not IDENTIFIER.fullmatch(args.thread_id) or not name.strip() or
                    len(name.encode(errors='replace')) > 128 or
                    any(unicodedata.category(char) in ('Cc', 'Cf', 'Cs') for char in name)):
                raise LeaseError('supply a valid T3 thread ID and display name')
            status = request(session, 'status').get('lease_status')
            epoch = token(status.get('checkout_epoch') if isinstance(status, dict) else None)
            identity = dict(thread_id=args.thread_id, display_name=args.display_name)
            if state.get('checkout_epoch') != epoch:
                state.clear()
                state.update(session=session, checkout_epoch=epoch,
                             checkout_id=str(uuid4()), sequence=0, **identity)
            elif any(state.get(key) != value for key, value in identity.items()):
                raise LeaseError('check in or cancel before changing T3 identity')
            save()  # Preserve the request identity even if the reply is lost.
            fields = {key: state[key] for key in ('checkout_epoch', 'checkout_id', *identity)}
            if 'ticket' in state:
                fields['ticket'] = token(state['ticket'])
            try:
                reply = request(session, 'checkout', **fields)
            except Denied as exc:
                if exc.code in ('stale_ticket', 'stale_lease', 'stale_checkout_epoch', 'checkout_retired'):
                    state.clear()
                    state['session'] = session
                    save()
                raise
            key = 'lease_token' if 'lease_token' in reply else 'ticket'
            state[key] = token(reply.get(key))
            if key == 'lease_token':
                state.pop('ticket', None)
            save()
            print('Checked out' if key == 'lease_token' else 'Queued. Repeat checkout within 30 seconds.')
        else:
            key = 'lease_token' if args.action == 'check-in' else 'ticket'
            if key not in state:
                raise LeaseError(f'no local APPLEPIE {args.action} credential for this session')
            stale = 'stale_lease' if key == 'lease_token' else 'stale_ticket'
            try:
                request(session, args.action.replace('-', '_'), **{key: token(state[key])})
            except Denied as exc:
                if exc.code == stale:
                    state.clear()
                    state['session'] = session
                    save()
                raise
            state.clear()
            state['session'] = session
            save()
            print('Check-in requested' if key == 'lease_token' else 'Checkout cancelled')


_ACTIVE = ContextVar('fpga_operation', default=None)
_RECOVERY_FENCE = ContextVar('fpga_recovery_fence', default=None)


def remaining(deadline=None, *, cleanup=False, required=False):
    active = _ACTIVE.get()
    if required and active is None:
        raise LeaseError('FPGA transport requires an admitted operation')
    if active is not None:
        if active.uncertain and not cleanup:
            raise LeaseError('FPGA cleanup could not be confirmed')
        limit = active.deadline if cleanup else active.deadline - 15
        deadline = limit if deadline is None else min(deadline, limit)
    if deadline is None:
        return None
    seconds = deadline - time.monotonic()
    if seconds <= 0:
        raise LeaseError('FPGA operation deadline exhausted')
    return seconds


def mark_uncertain():
    active = _ACTIVE.get()
    if active is not None:
        active.uncertain = True


def set_flash_write_pending(pending):
    active = _ACTIVE.get()
    if active is not None:
        active.flash_write_pending = pending


def require_flash_idle():
    active = _ACTIVE.get()
    if active is not None and active.flash_write_pending:
        raise LeaseError('QSPI flash idle state could not be confirmed')


@contextmanager
def confirm_cleanup():
    try:
        yield
    except BaseException:
        mark_uncertain()
        raise


@contextmanager
def close_hardware(handle):
    try:
        yield handle
    finally:
        with confirm_cleanup():
            handle.close()


def reserve_usb():
    """Count USB acquisition until the caller confirms that the handle closed."""
    remaining(required=True)
    active = _ACTIVE.get()
    active.usb_handles += 1

    def closed():
        active.usb_handles -= 1

    return closed


def open_uart(port):
    """Reserve UART ownership before entering the OS open call."""
    remaining(required=True)
    active = _ACTIVE.get()
    # Keep the reservation even if an interrupt arrives after open returns
    # and before the caller has installed its descriptor cleanup.
    active.uart_handles += 1
    try:
        return _open_fd(port, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
    except BaseException as exc:
        if isinstance(exc, OSError) and not isinstance(exc, InterruptedError):
            active.uart_handles -= 1  # A definite syscall failure returned no descriptor.
        else:
            mark_uncertain()
        raise


def close_uart(fd):
    with confirm_cleanup():
        _close_fd(fd)
        _ACTIVE.get().uart_handles -= 1


@contextmanager
def uart_descriptor(port):
    fd = open_uart(port)
    try:
        yield fd
    finally:
        close_uart(fd)


@dataclass
class BoardReservation:
    session: str
    lease: str = field(repr=False)
    lock: Path
    inode: int
    identity: str
    safe: bool = True
    fence_fd: int = -1
    scope: str = ""

    def owns_lock(self):
        owner_file = self.lock/'owner.txt'
        try:
            return (self.lock.lstat().st_ino == self.inode and
                    stat.S_ISREG(owner_file.lstat().st_mode) and
                    owner_file.read_text() == self.identity)
        except FileNotFoundError:
            return False

    def check(self):
        if not self.safe or not self.owns_lock():
            raise LeaseError('FPGA board reservation is unresolved or changed')
        if session_id() != self.session:
            raise LeaseError('APPLEPIE session changed during the board reservation')


_RESERVED = ContextVar('fpga_board_reservation', default=None)


@contextmanager
def controller_fence(root):
    """Persistent inode, held across the controller AND its programmer children.

    Never unlink this file. An old controller's death alone is not proof of
    device quiescence; the separate durable incident remains authoritative.
    """
    root.mkdir(parents=True, exist_ok=True)
    fd = os.open(root/'basys3-controller.lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC, 0o600)
    try:
        private(fd, 0o600, stat.S_ISREG)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise LeaseError('Basys 3 controller is reserved; verify drain before recovery') from None
        yield fd
    finally:
        os.close(fd)


def scope_record(owner=None):
    # Unclassified legacy callers are explicitly unknown, never implicitly
    # granted restoration authority. Reviewed workflows may provide scope.
    scope = dict(owner or {})
    scope.setdefault('task', 'unclassified FPGA operation')
    scope.setdefault('restoration', 'not recorded; no automatic restoration authorized')
    encoded = json.dumps(scope, ensure_ascii=True, sort_keys=True, separators=(',', ':'))
    if len(encoded.encode()) > 2600:
        raise LeaseError('operation scope exceeds durable broker limit')
    return encoded



@contextmanager
def reserve_board(*, root=None, owner=None):
    """Keep the compatibility lock across separate operations on one checkout."""
    if _RESERVED.get() is not None:
        raise LeaseError('a board reservation is already active')
    session = session_id()
    with credentials(session) as (state, _):
        if 'lease_token' not in state:
            raise LeaseError('check out an APPLEPIE lease before FPGA access')
        lease = token(state['lease_token'])
        thread_id = state.get('thread_id')
    root = root if root is not None else Path.home() / '.yardmaster/resources/abc-company'
    scope = scope_record(owner)
    with controller_fence(root) as fence_fd:
        lock = root/'basys3.lock'
        try:
            lock.mkdir()
        except FileExistsError:
            raise LeaseError(f'Basys 3 is reserved: {lock}; use ./fpga lease inspect for supported recovery') from None
        record = dict(workspace=str(Path(__file__).resolve().parents[2]), task='FPGA hardware operation',
                      acquired_at=datetime.now(timezone.utc).isoformat(), thread_id=thread_id,
                      release='after confirmed hardware cleanup and broker completion')
        record.update(owner or {})
        record.update(pid=os.getpid(), lease=str(uuid4()))
        reservation = BoardReservation(session, lease, lock, lock.lstat().st_ino, json.dumps(record)+'\n', fence_fd=fence_fd, scope=scope)
        owner_file = lock/'owner.txt'
        context = _RESERVED.set(reservation)
        try:
            with owner_file.open('x') as stream:
                stream.write(reservation.identity)
                stream.flush()
                os.fsync(stream.fileno())
            yield reservation
        finally:
            _RESERVED.reset(context)
            if reservation.safe:
                if reservation.owns_lock():
                    owner_file.unlink()
                    lock.rmdir()
            else:
                print('FPGA operation unresolved. Run ./fpga lease inspect; request restricted recovery.',
                      file=sys.stderr)


def capture_board(deadline):
    """Capture on the reservation's checkout after the programmer has drained."""
    reservation = _RESERVED.get()
    if reservation is None or _ACTIVE.get() is not None:
        raise LeaseError('Board capture requires a reservation between FPGA operations')
    reservation.check()
    # APPLEPIE's camera operation has its own hard 20-second budget.
    if deadline - time.monotonic() < 22:
        raise LeaseError('insufficient authorized time for Board capture')
    reservation.safe = False
    try:
        reply = request(reservation.session, 'capture', timeout=22,
                        lease_token=reservation.lease, camera='board')
    except Unavailable:
        reservation.safe = True
        raise
    except Denied as exc:
        reservation.safe = exc.code not in ('operation_unresolved', 'operation_in_progress',
                                             'request_rejected')
        raise
    reservation.safe = True
    return reply


@contextmanager
def operation(budget=180, *, root=None, owner=None):
    active = _ACTIVE.get()
    if active is not None:
        remaining()
        if owner is not None and scope_record(owner) != active.scope:
            raise LeaseError('nested operation scope differs from immutable outer admission')
        yield
        return
    reservation = _RESERVED.get()
    with (nullcontext(reservation) if reservation else reserve_board(root=root, owner=owner)) as reservation:
        reservation.check()
        session, lease = reservation.session, reservation.lease
        with credentials(session) as (state, save):
            if state.get('lease_token') != lease:
                raise LeaseError('APPLEPIE checkout changed during the board reservation')
            previous = state.get('sequence')
            if type(previous) is not int or not 0 <= previous < 2**63-1:
                raise LeaseError('invalid APPLEPIE operation sequence')
            state['sequence'] = sequence = previous + 1
            save()
        admitted_scope = scope_record(owner) if owner is not None else reservation.scope
        start = time.monotonic()
        reservation.safe = False
        try:
            reply = request(session, 'begin_operation', lease_token=lease,
                            sequence=sequence, budget_seconds=budget, scope=admitted_scope)
        except Unavailable:
            reservation.safe = True
            raise
        except Denied as exc:
            reservation.safe = exc.code not in ('operation_overdue', 'operation_unresolved', 'request_rejected')
            raise
        operation_token = token(reply.get('operation_token'))

        class Active:
            deadline = start + budget
            uncertain = False
            flash_write_pending = False
            uart_handles = 0
            usb_handles = 0

        active = Active()
        active.scope = admitted_scope
        context = _ACTIVE.set(active)
        try:
            body_failed = False
            try:
                remaining()
                yield
            except BaseException:
                body_failed = True
                raise
            finally:
                if time.monotonic() >= active.deadline:
                    active.uncertain = True
                if (active.uncertain or active.flash_write_pending or
                        active.uart_handles or active.usb_handles):
                    evidence = 'unconfirmed cleanup: deadline=%s, uncertainty=%s, pending_flash=%s, uart=%s, usb=%s' % (
                        time.monotonic() >= active.deadline, active.uncertain, active.flash_write_pending,
                        active.uart_handles, active.usb_handles)
                    try:
                        request(session, 'fail_operation', lease_token=lease, operation_token=operation_token, evidence=evidence)
                    except LeaseError:
                        pass  # The original durable admission remains quarantined.
                    if not body_failed:
                        raise LeaseError('FPGA cleanup could not be confirmed')
                else:
                    try:
                        request(session, 'finish_operation', lease_token=lease,
                                operation_token=operation_token)
                    except LeaseError:
                        if not body_failed:
                            raise
                    else:
                        reservation.safe = True
        finally:
            _ACTIVE.reset(context)


def guarded(budget=180):
    def decorate(function):
        @wraps(function)
        def call(*args, **kwargs):
            with operation(budget):
                return function(*args, **kwargs)
        return call
    return decorate


def run_hardware(argv, *, deadline=None, check=True, capture_output=False,
                 on_start=None, input_data=None, **kwargs):
    """Run a programmer in its own group, killing and reaping it on interruption."""
    with operation():
        remaining(deadline)
        if capture_output:
            kwargs.update(stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        if input_data is not None:
            kwargs['stdin'] = subprocess.PIPE
        launch_error = None
        # From launch through reaping, an interruption can leave the child or
        # its device work active. Popen may be interrupted before it returns a handle.
        with confirm_cleanup():
            try:
                reservation = _RESERVED.get()
                fence_fd = reservation.fence_fd if reservation is not None else _RECOVERY_FENCE.get()
                if fence_fd is not None and fence_fd >= 0:
                    kwargs['pass_fds'] = tuple(dict.fromkeys((*kwargs.get('pass_fds', ()), fence_fd)))
                child = subprocess.Popen(argv, start_new_session=True, **kwargs)
            except (FileNotFoundError, PermissionError) as exc:
                # POSIX Popen reports these after a failed exec has been reaped.
                launch_error = exc
            else:
                try:
                    if on_start is not None:
                        on_start(child)
                    stdout, stderr = child.communicate(
                        input=input_data, timeout=remaining(deadline),
                    )
                except BaseException:
                    try:
                        os.killpg(child.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    child.wait(timeout=5)
                    raise
                finally:
                    for stream in (child.stdin, child.stdout, child.stderr):
                        if stream is not None:
                            stream.close()
                try:
                    os.killpg(child.pid, 0)
                except ProcessLookupError:
                    pass
                else:
                    os.killpg(child.pid, signal.SIGKILL)
                    raise LeaseError('programmer exited with a child still running')
                result = subprocess.CompletedProcess(argv, child.returncode, stdout, stderr)
                if result.returncode < 0:
                    # A signal can terminate the host while a flash command is still active.
                    mark_uncertain()
        if launch_error is not None:
            raise launch_error
        if check:
            result.check_returncode()
        return result
