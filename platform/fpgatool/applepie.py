"""Host-only lab broker client and APPLEPIE v3 camera adapter transport."""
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

import agent_client

IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}')


class LeaseError(RuntimeError):
    pass


class Unavailable(LeaseError):
    """The connection failed before any request bytes were sent."""


class Denied(LeaseError):
    def __init__(self, code):
        self.code = code
        super().__init__(f'APPLEPIE denied the request ({code})')


def app_directory():
    if sys.platform == 'darwin':
        return Path.home() / 'Library/Application Support/APPLEPIE'
    return Path.home() / '.local/state/anana-applepie'


def broker_directory():
    return Path.home() / '.local/state/anana-lab-broker'


_SHELL_SESSION = ContextVar('fpga_shell_session', default=None)
_IMPLICIT_SHELL = ContextVar('fpga_implicit_shell', default=False)
_APPLICATION_STATE = ContextVar('fpga_application_state', default=None)


def agent_identity():
    try:
        agent = agent_client.resolve()
        if agent is not None and 'ANANA_LAB_APPLICATION' in os.environ:
            raise LeaseError('conflicting application and agent identities; no fallback allowed')
        return agent
    except agent_client.IdentityError as exc:
        raise LeaseError(str(exc)) from None


def agent_session():
    agent = agent_identity()
    return agent.client_id if agent else None


def terminal_identity():
    from shell_client import terminal
    identity = terminal()
    if identity is None:
        raise LeaseError('no client identity: use an authorized foreground Bash/Zsh terminal or an explicit agent checkout')
    return identity


def session_id():
    agent = agent_session()
    if agent is not None:
        return agent
    if 'ANANA_LAB_APPLICATION' in os.environ:
        state = _APPLICATION_STATE.get()
        session = _SHELL_SESSION.get()
        if state is None or session != state['session'] or not session.startswith('app:' + os.environ['ANANA_LAB_APPLICATION'] + ':'):
            raise LeaseError('application identity requires its automatic operation checkout; no terminal fallback')
        return session
    if _SHELL_SESSION.get() is not None:
        if _SHELL_SESSION.get().startswith('app:'):
            raise LeaseError('application identity changed during checkout')
        return _SHELL_SESSION.get()
    from shell_client import identity
    return identity(terminal_identity()[0])[0]


@contextmanager
def operator_command():
    """Only maintained interactive CLI entrypoints can request one-off leases."""
    context = _IMPLICIT_SHELL.set(True)
    try:
        yield
    finally:
        _IMPLICIT_SHELL.reset(context)


def agent_checkout_fields(args, agent=None):
    try:
        agent = agent if agent is not None else agent_identity()
        if agent is None:
            raise LeaseError('no agent identity')
        return agent.checkout_fields(args.thread_id, args.display_name)
    except agent_client.IdentityError as exc:
        raise LeaseError(str(exc)) from None


def token(value):
    try:
        return str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise LeaseError('invalid APPLEPIE credential') from None


def request(session, command, *, timeout=5, **fields):
    camera = command == 'capture'
    if camera:
        path = app_directory() / 'capture.sock'
        payload_fields = dict(version=3, session=session, command=command, **fields)
    else:
        path = broker_directory() / 'broker.sock'
        if command == 'checkout':
            thread = fields.pop('thread_id')
            metadata = {key: fields.pop(key) for key in ('provider', 'environment_id') if key in fields}
            if thread is not None:
                fields['t3'] = dict(thread_id=thread, display_name=fields['display_name'], **metadata)
        if 'pid' in fields:
            fields['executor_pid'] = fields.pop('pid')
        payload_fields = dict(version=1, command=command, **fields)
        if command not in ('status', 'history', 'authorize_shell', 'register_app', 'list_apps', 'revoke_app'):
            payload_fields['client_id'] = session
    payload = json.dumps(payload_fields, ensure_ascii=False).encode() + b'\n'
    if len(payload) > (4096 if camera else 8192):
        raise LeaseError('APPLEPIE request exceeds the protocol limit')
    deadline = time.monotonic() + timeout
    try:
        private(path.parent, 0o700, stat.S_ISDIR)
        private(path, 0o600, stat.S_ISSOCK)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as wire:
            wire.settimeout(timeout)
            try:
                wire.connect(str(path))
            except OSError:
                raise Unavailable('APPLEPIE camera endpoint unavailable' if camera else 'lab broker unavailable') from None
            wire.settimeout(max(0.001, deadline - time.monotonic()))
            wire.sendall(payload)
            reply = bytearray()
            while b'\n' not in reply and len(reply) < (16384 if camera else 262144):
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
        if (not separator or _ or len(reply) > (16384 if camera else 262144) or
                not isinstance(response, dict) or type(response.get('version')) is not int or
                response.get('version') != (3 if camera else 1) or type(response.get('ok')) is not bool):
            raise ValueError
    except FileNotFoundError:
        raise Unavailable('APPLEPIE camera endpoint unavailable' if camera else 'lab broker unavailable') from None
    except (OSError, ValueError):
        raise LeaseError('APPLEPIE unavailable or returned an invalid reply') from None
    if not response['ok']:
        # Never echo untrusted response strings or credentials.
        code = response.get('code')
        known = ('unauthorized', 'stale_lease', 'stale_ticket', 'lease_yielding',
                 'operation_in_progress', 'operation_unresolved', 'operation_overdue',
                 'invalid_sequence', 'operation_already_completed', 'stale_checkout', 'stale_operation',
                 'invalid_budget', 'executor_exited', 'broker_unavailable', 'app_unavailable', 'stale_checkout_epoch', 'checkout_retired',
                 'camera_not_mapped', 'camera_not_allowed', 'camera_permission_denied',
                 'camera_disconnected', 'capture_busy', 'capture_failed', 'shell_not_authorized', 'unauthorized_admin',
                 'app_unknown', 'app_revoked', 'app_credential_invalid', 'app_process_invalid',
                 'app_already_registered', 'app_key_revoked', 'app_queued', 'activity_conflict', 'activity_unknown')
        raise Denied(code if code in known else 'request_rejected')
    if command == 'status':
        waiting = response.get('waiting')
        if not isinstance(waiting, list):
            raise LeaseError('invalid lab broker status reply')
        response = dict(lease_status=dict(response, waiting_count=len(waiting)))
    return response


def private(path, mode, kind):
    info = path.lstat() if isinstance(path, Path) else os.fstat(path)
    if not kind(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != mode:
        raise LeaseError('APPLEPIE credential storage has unsafe ownership or permissions')


@contextmanager
def credentials(session):
    application = _APPLICATION_STATE.get()
    if application is not None:
        if application['session'] != session:
            raise LeaseError('application checkout identity changed')
        yield application, lambda: None
        return
    root = app_directory() / 'fpga-sessions'
    key = hashlib.sha256(session.encode()).hexdigest()
    path = root / (key + '.json')
    try:
        root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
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
                        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
                        try:
                            os.fsync(fd)
                        finally:
                            os.close(fd)
                        original = state.copy()
                    finally:
                        temporary.unlink(missing_ok=True)

            yield state, save
    except (OSError, ValueError):
        raise LeaseError('cannot access private APPLEPIE session state') from None


def checkout(session, state, save, identity):
    status = request(session, 'status').get('lease_status')
    epoch = token(status.get('checkout_epoch') if isinstance(status, dict) else None)
    if state.get('checkout_epoch') != epoch:
        state.clear()
        state.update(session=session, checkout_epoch=epoch,
                     checkout_id=str(uuid4()), sequence=0, **identity)
    elif any(state.get(key) != value for key, value in identity.items()
             if key not in ('provider', 'environment_id') or key in state):
        raise LeaseError('check in or cancel before changing checkout identity')
    save()  # Preserve request identity even if the reply is lost.
    fields = {key: state[key] for key in ('checkout_epoch', 'checkout_id', *identity) if key in state}
    if 'ticket' in state:
        fields['ticket'] = token(state['ticket'])
    try:
        reply = request(session, 'checkout', **fields)
    except Denied as exc:
        if exc.code in ('stale_ticket', 'stale_lease', 'stale_checkout_epoch', 'checkout_retired', 'stale_checkout'):
            state.clear()
            state['session'] = session
            save()
        raise
    key = 'lease_token' if 'lease_token' in reply else 'ticket'
    state[key] = token(reply.get(key))
    if key == 'lease_token':
        state.pop('ticket', None)
    save()
    return key


def release_checkout(session, state, save, action):
    key = 'lease_token' if action == 'check-in' else 'ticket'
    if key not in state:
        raise LeaseError(f'no local APPLEPIE {action} credential for this session')
    stale = 'stale_lease' if key == 'lease_token' else 'stale_ticket'
    try:
        request(session, action.replace('-', '_'), **{key: token(state[key])})
    except Denied as exc:
        if exc.code == stale:
            state.clear()
            state['session'] = session
            save()
        raise
    state.clear()
    state['session'] = session
    save()


def admin_key():
    root = broker_directory()
    try:
        private(root, 0o700, stat.S_ISDIR)
        fd = os.open(root / 'admin.key', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'r') as stream:
            private(stream.fileno(), 0o600, stat.S_ISREG)
            if os.fstat(stream.fileno()).st_nlink != 1:
                raise LeaseError('unsafe operator administrative credential')
            key = stream.read(65)
    except OSError:
        raise LeaseError('cannot access operator administrative credential') from None
    if not re.fullmatch(r'[0-9a-f]{64}', key):
        raise LeaseError('invalid operator administrative credential')
    return key


def authorize_terminal(shell):
    # Deliberately separate from general lab authorization and checkout. No
    # agent identity, TTY, or process name alone grants operator access.
    print(f'Authorize hardware commands from this {shell.name} shell (PID {shell.pid})?')
    try:
        confirmed = input('Type AUTHORIZE SHELL to confirm: ') == 'AUTHORIZE SHELL'
    except EOFError:
        confirmed = False
    if not confirmed:
        raise LeaseError('terminal authorization not confirmed')
    request('', 'authorize_shell', shell=shell.ref, admin_token=admin_key())
    print('Terminal authorized')


def lease_command(args):
    if args.action == 'history':
        print(json.dumps(request(None, 'history'), indent=2))
        return
    if args.action in ('register-app', 'list-apps', 'revoke-app'):
        from application_client import administer
        return administer(args.action, getattr(args, 'name', None), applepie=sys.modules[__name__])
    if 'ANANA_LAB_APPLICATION' in os.environ:
        raise LeaseError('application checkouts are automatic; use an ordinary operator terminal to manage them')
    agent = agent_identity()
    explicit_shell = getattr(args, 'shell', False)
    if agent is not None and (explicit_shell or args.action == 'authorize-shell'):
        raise LeaseError('agent identity is set; refusing terminal authorization or checkout')
    identity = None
    if agent is None:
        from shell_client import identity as shell_identity
        shell, _ = terminal_identity()
        session, identity = shell_identity(shell)
        if args.action == 'authorize-shell':
            authorize_terminal(shell)
            return
    else:
        session = agent.client_id

    if args.action == 'status':
        status = request(session, 'status').get('lease_status')
        if not isinstance(status, dict):
            raise LeaseError('invalid APPLEPIE status reply')
        for key in ('authorized', 'waiting_count', 'operation_unresolved', 'operation_overdue'):
            value = status.get(key)
            if type(value) in (bool, int):
                print(f'{key}: {value}')
        if 'owner' in status:
            print('checked_out:', (status.get('owner') or {}).get('client_id') == session)
            print('queued:', any(w.get('client_id') == session for w in status.get('waiting', [])))
        if identity is not None:
            print('shell_authorized:', identity['shell'] in status.get('authorized_shells', []))
            print('shell_checked_out:', (status.get('owner') or {}).get('client_id') == session)
            print('shell_queued:', any(w.get('client_id') == session for w in status.get('waiting', [])))
        return
    with credentials(session) as (state, save):
        if args.action == 'checkout':
            if identity is not None:
                if not explicit_shell:
                    raise LeaseError('use fpga lease checkout --shell for terminal checkout')
            else:
                identity = agent_checkout_fields(args, agent)
                if args.display_name is None and state.get('thread_id') == identity['thread_id'] and 'display_name' in state:
                    identity['display_name'] = state['display_name']
                name, thread = identity['display_name'], identity['thread_id']
                if ((thread is not None and not agent_client.THREAD_IDENTIFIER.fullmatch(thread)) or not name or not name.strip() or
                        len(name.encode(errors='replace')) > 128 or
                        any(unicodedata.category(char) in ('Cc', 'Cf', 'Cs') for char in name)):
                    raise LeaseError('supply a valid T3 thread ID and display name')
            key = checkout(session, state, save, identity)
            print('Checked out' if key == 'lease_token' else 'Queued. Repeat checkout within 30 seconds.')
        else:
            release_checkout(session, state, save, args.action)
            print('Check-in requested' if args.action == 'check-in' else 'Checkout cancelled')


@contextmanager
def checkout_for_operation():
    agent = agent_session()
    application = os.environ.get('ANANA_LAB_APPLICATION')
    if application is not None and agent is not None:
        raise LeaseError('conflicting application and agent identities; no fallback allowed')
    if agent is not None or _SHELL_SESSION.get() is not None:
        yield session_id()
        return
    if application is not None:
        from application_client import checkout as app_checkout
        with app_checkout(application, applepie=sys.modules[__name__]) as session:
            yield session
        return
    from shell_client import identity
    shell, current = terminal_identity()
    session, _ = identity(shell)
    with credentials(session) as (state, _):
        explicit = 'checkout_id' in state or 'lease_token' in state or 'ticket' in state
    if explicit:
        yield session
        return
    if not _IMPLICIT_SHELL.get():
        raise LeaseError('check out a shell lease before hardware access')
    session, fields = identity(shell, current)
    context = _SHELL_SESSION.set(session)
    try:
        # The command has its own process-lifetime checkout, distinct from
        # the persistent shell identity and any agent. Renew its FIFO ticket.
        try:
            queued = False
            while True:
                with credentials(session) as (state, save):
                    if checkout(session, state, save, fields) == 'lease_token':
                        break
                if not queued:
                    print('Queued for FPGA access; Ctrl-C cancels.', file=sys.stderr)
                    queued = True
                time.sleep(1)
            yield session
        finally:
            with credentials(session) as (state, save):
                action = 'check-in' if 'lease_token' in state else 'cancel' if 'ticket' in state else None
                if action:
                    try:
                        release_checkout(session, state, save, action)
                    except Denied as exc:
                        if exc.code not in ('stale_lease', 'stale_ticket'):
                            raise
    finally:
        _SHELL_SESSION.reset(context)


def capture_command(camera):
    """Use only the camera adapter's admitted capture and validate its artifact."""
    if camera not in ('board', 'monitor'):
        raise LeaseError('unknown camera role')
    if 'ANANA_LAB_APPLICATION' in os.environ or _APPLICATION_STATE.get() is not None:
        raise LeaseError('registered applications cannot capture cameras; use an authorized agent or shell lease')
    session = session_id()
    with credentials(session) as (state, _):
        if 'lease_token' not in state:
            raise LeaseError('check out an APPLEPIE lease before camera access')
        reply = request(session, 'capture', timeout=22, lease_token=token(state['lease_token']), camera=camera)
    root = app_directory() / 'captures'
    try:
        private(root, 0o700, stat.S_ISDIR)
        path = Path(reply['filename'])
        if (reply.get('camera') != camera or path.parent != root or
                not re.fullmatch(camera + r'-[0-9a-fA-F-]{36}\.jpg', path.name)):
            raise ValueError
        fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(fd, 'rb') as stream:
            private(stream.fileno(), 0o600, stat.S_ISREG)
            info = os.fstat(stream.fileno())
            if info.st_nlink != 1 or not 4 <= info.st_size <= 16 * 1024 * 1024:
                raise ValueError
            data = stream.read(16 * 1024 * 1024 + 1)
        if (len(data) != info.st_size or reply.get('byte_count') != len(data) or
                not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9') or
                reply.get('sha256') != hashlib.sha256(data).hexdigest()):
            raise ValueError
    except (OSError, ValueError, TypeError, KeyError, LeaseError):
        raise LeaseError('APPLEPIE returned an invalid or unavailable JPEG artifact') from None
    # A path only, suitable for Codex view_image; no lease metadata or tokens.
    print(path)


_ACTIVE = ContextVar('fpga_operation', default=None)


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


STALE_GRACE_SECONDS = 20 * 60


def process_exited(pid):
    if type(pid) is not int or pid <= 1:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass
    return False


@contextmanager
def reservation_mutex(root):
    # Serialize compatibility-directory creation, expiry and release across worktrees.
    fd = os.open(root/'basys3.lock.guard', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def expire_board_lock(lock):
    if not lock.is_dir() or lock.is_symlink():
        return False
    owner = lock/'owner.txt'
    try:
        info = owner.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
            return False
        try:
            record = json.loads(owner.read_text())
        except (ValueError, UnicodeError):
            record = {}
        pid = record.get('pid') if isinstance(record, dict) else None
        if not process_exited(pid) and time.time() < info.st_mtime + STALE_GRACE_SECONDS:
            return False
        if set(lock.iterdir()) != {owner}:
            return False
        owner.unlink()
    except FileNotFoundError:
        if time.time() < lock.stat().st_mtime + STALE_GRACE_SECONDS:
            return False
    try:
        lock.rmdir()
    except OSError:
        return False
    return True


@contextmanager
def reserve_board(*, root=None, owner=None):
    if _RESERVED.get() is not None:
        raise LeaseError('a board reservation is already active')
    with checkout_for_operation() as session:
        context = _SHELL_SESSION.set(session) if agent_session() is None else None
        try:
            with _reserve_board(root=root, owner=owner) as reservation:
                yield reservation
        finally:
            if context is not None:
                _SHELL_SESSION.reset(context)


@contextmanager
def _reserve_board(*, root=None, owner=None):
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
    root.mkdir(parents=True, exist_ok=True)
    lock = root/'basys3.lock'
    with reservation_mutex(root):
        if lock.exists():
            expire_board_lock(lock)
        try:
            lock.mkdir()
        except FileExistsError:
            raise LeaseError(f'Basys 3 is reserved: {lock}') from None
        record = dict(workspace=str(Path(__file__).resolve().parents[2]), task='FPGA hardware operation',
                      acquired_at=datetime.now(timezone.utc).isoformat(), thread_id=thread_id,
                      release='on cleanup, process exit, or stale timeout')
        record.update(owner or {})
        # Application operations deliberately do not infer hardware quiescence
        # from executor death. Match the broker's budget-plus-grace recovery.
        application = session.startswith('app:')
        record.update(pid=None if application else os.getpid(), lease=str(uuid4()))
        if application:
            record.update(application=session.split(':')[1], executor_pid=os.getpid(),
                          release='on verified cleanup or budget plus stale grace')
        reservation = BoardReservation(session, lease, lock, lock.lstat().st_ino, json.dumps(record)+'\n')
        owner_file = lock/'owner.txt'
        with owner_file.open('x') as stream:
            stream.write(reservation.identity)
    context = _RESERVED.set(reservation)
    try:
        yield reservation
    finally:
        _RESERVED.reset(context)
        with reservation_mutex(root):
            if reservation.safe and reservation.owns_lock():
                owner_file.unlink()
                lock.rmdir()
        if not reservation.safe:
            print('FPGA operation unresolved; the reservation will expire automatically.', file=sys.stderr)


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
                                             'request_rejected', 'operation_overdue', 'broker_unavailable')
        raise
    reservation.safe = True
    return reply


@contextmanager
def operation(budget=180, *, root=None, owner=None):
    active = _ACTIVE.get()
    if active is not None:
        remaining()
        yield
        return
    reservation = _RESERVED.get()
    with (nullcontext(reservation) if reservation else reserve_board(root=root, owner=owner)) as reservation:
        reservation.check()
        # Preserve the operation budget before starting the stale timeout.
        with reservation_mutex(reservation.lock.parent):
            reservation.check()
            deadline = time.time() + budget
            os.utime(reservation.lock/'owner.txt', (deadline, deadline))
        session, lease = reservation.session, reservation.lease
        with credentials(session) as (state, save):
            if state.get('lease_token') != lease:
                raise LeaseError('APPLEPIE checkout changed during the board reservation')
            previous = state.get('sequence')
            if type(previous) is not int or not 0 <= previous < 2**63-1:
                raise LeaseError('invalid APPLEPIE operation sequence')
            state['sequence'] = sequence = previous + 1
            save()
        start = time.monotonic()
        reservation.safe = False
        try:
            reply = request(session, 'begin_operation', lease_token=lease,
                            sequence=sequence, budget_seconds=budget,
                            **({} if session.startswith('app:') else {'pid': os.getpid()}))
        except Unavailable:
            reservation.safe = True
            raise
        except Denied as exc:
            reservation.safe = exc.code not in ('operation_overdue', 'operation_in_progress',
                                                 'operation_unresolved', 'request_rejected')
            raise
        operation_token = token(reply.get('operation_token'))

        class Active:
            deadline = start + budget
            uncertain = False
            journal_failed = False
            flash_write_pending = False
            uart_handles = 0
            usb_handles = 0

        active = Active()
        active.activity_credentials = (session, lease, operation_token)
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
                if (active.uncertain or active.journal_failed or active.flash_write_pending or
                        active.uart_handles or active.usb_handles):
                    if not body_failed:
                        raise LeaseError('FPGA activity journal could not be confirmed' if active.journal_failed else
                                         'FPGA cleanup could not be confirmed')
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
