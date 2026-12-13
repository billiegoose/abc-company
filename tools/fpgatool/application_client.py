"""Private, explicitly registered local application identities (host only)."""
from contextlib import contextmanager
import os
import re
import secrets
import stat
from uuid import uuid4

import applepie
from shell_client import process

NAME = re.compile(r'[a-z][a-z0-9-]{0,47}')
KEY = re.compile(r'[0-9a-f]{64}')


def credential_path(name):
    if not isinstance(name, str) or not NAME.fullmatch(name):
        raise applepie.LeaseError('invalid application name')
    # Keep mutable client files outside the broker's transaction namespace.
    root = applepie.app_directory() / 'fpga-applications'
    try:
        root.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        applepie.private(root.parent, 0o700, stat.S_ISDIR)
        root.mkdir(mode=0o700, exist_ok=True)
        applepie.private(root, 0o700, stat.S_ISDIR)
    except OSError:
        raise applepie.LeaseError('cannot access private application credential directory') from None
    return root / (name + '.key')


def read_key(path):
    try:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'r') as stream:
            applepie.private(stream.fileno(), 0o600, stat.S_ISREG)
            if os.fstat(stream.fileno()).st_nlink != 1:
                raise applepie.LeaseError('unsafe application credential')
            key = stream.read(65)
    except (OSError, UnicodeError):
        raise applepie.Denied('app_credential_unavailable') from None
    if not KEY.fullmatch(key):
        raise applepie.Denied('app_credential_invalid')
    return key


def administer(action, name=None):
    # Use the existing local operator boundary, not merely a missing agent ID.
    if applepie.agent_session() is not None or 'ANANA_LAB_APPLICATION' in os.environ:
        raise applepie.LeaseError('application administration requires an ordinary operator terminal')
    applepie.terminal_identity()
    admin = applepie.admin_key()
    if action == 'list-apps':
        result = applepie.request('', 'list_apps', admin_token=admin)
        for app in result['applications']:
            print(app['name'] + (': revoked' if app['revoked'] else ': registered'))
        return
    path = credential_path(name)
    word = 'REGISTER' if action == 'register-app' else 'REVOKE'
    try:
        confirmed = input(f'Type {word} APP to confirm {name}: ') == f'{word} APP'
    except EOFError:
        confirmed = False
    if not confirmed:
        raise applepie.LeaseError('application administration not confirmed')
    # Serialize local credential creation/revocation even across worktrees.
    from lab_broker.storage import file_fd, directory_sync
    import fcntl
    lock_fd = file_fd(path.parent / 'application-admin.lock')
    try:
        fcntl.flock(lock_fd, fcntl.LOCK_EX)
        if action == 'register-app':
            try:
                key_fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
            except FileExistsError:
                pass  # Retry with the identical key after an ambiguous registration reply.
            else:
                with os.fdopen(key_fd, 'w') as stream:
                    stream.write(secrets.token_hex(32))
                    stream.flush()
                    os.fsync(stream.fileno())
                directory_sync(path.parent)
            try:
                applepie.request('', 'register_app', app_name=name, app_key=read_key(path), admin_token=admin)
            except applepie.Denied as exc:
                if exc.code != 'app_key_revoked':
                    raise
                # A crash between remote revocation and local unlink can leave
                # a retired key. Never reenable it; the operator has confirmed
                # a new registration, so create a fresh key.
                path.unlink()
                directory_sync(path.parent)
                fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
                with os.fdopen(fd, 'w') as stream:
                    stream.write(secrets.token_hex(32))
                    stream.flush()
                    os.fsync(stream.fileno())
                directory_sync(path.parent)
                applepie.request('', 'register_app', app_name=name, app_key=read_key(path), admin_token=admin)
            print(f'{name}: registered')
        else:
            applepie.request('', 'revoke_app', app_name=name, admin_token=admin)
            path.unlink(missing_ok=True)
            directory_sync(path.parent)
            print(f'{name}: revoked; admitted work will drain')
    finally:
        os.close(lock_fd)


@contextmanager
def checkout(name):
    key = read_key(credential_path(name))
    try:
        current = process.inspect(os.getpid())
    except OSError:
        current = None
    if current is None:
        raise applepie.LeaseError('application process identity unavailable')
    session = f'app:{name}:{uuid4().hex}'
    context = applepie._SHELL_SESSION.set(session)
    state_context = applepie._APPLICATION_STATE.set(dict(session=session))
    try:
        # No automatic retries or queue jumping. A busy HTTP request cancels its
        # ticket and returns; an operator can submit a new request when ready.
        with applepie.credentials(session) as (state, save):
            status = applepie.request(session, 'status')['lease_status']
            state.update(checkout_epoch=applepie.token(status['checkout_epoch']), checkout_id=str(uuid4()), sequence=0)
            save()
            reply = applepie.request(session, 'checkout', thread_id=None, display_name=name,
                                     checkout_epoch=state['checkout_epoch'], checkout_id=state['checkout_id'],
                                     app_process=current.ref, app_key=key)
            if 'ticket' in reply:
                try:
                    applepie.request(session, 'cancel', ticket=applepie.token(reply['ticket']))
                except applepie.Denied as exc:
                    if exc.code != 'stale_ticket':
                        raise
                status = applepie.request(session, 'status')['lease_status']
                if status.get('recovery_required') or (status.get('operation_unresolved') and status.get('draining')):
                    raise applepie.Denied('operation_unresolved')
                raise applepie.Denied('app_queued')
            state['lease_token'] = applepie.token(reply.get('lease_token'))
            save()
        try:
            yield session
        finally:
            with applepie.credentials(session) as (state, save):
                try:
                    applepie.release_checkout(session, state, save, 'check-in')
                except applepie.Denied as exc:
                    if exc.code != 'stale_lease':
                        raise
    finally:
        applepie._APPLICATION_STATE.reset(state_context)
        applepie._SHELL_SESSION.reset(context)


def denial_message(error, name):
    """Operator-actionable messages without raw protocol or credential data."""
    return {
        'app_queued': 'FPGA is busy or queued behind another client; retry when the broker is free.',
        'unauthorized': 'Ask the operator to authorize lab checkout.',
        'app_unknown': f'Ask the operator to register {name}.',
        'app_credential_unavailable': f'{name} credential is missing or revoked; ask the operator to register it.',
        'app_revoked': f'{name} registration was revoked; ask the operator to register it again.',
        'app_credential_invalid': f'{name} credential was rejected; ask the operator to revoke and register it again.',
        'app_process_invalid': 'Application process identity is unavailable; restart the application.',
        'operation_unresolved': 'An FPGA operation is unresolved; inspect broker and hardware recovery state before retrying.',
        'operation_in_progress': 'An FPGA operation is already in progress; inspect broker status.',
        'lease_yielding': 'FPGA checkout is draining; retry only after it is released.',
    }.get(error.code, str(error))
