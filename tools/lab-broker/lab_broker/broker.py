"""Serialized policy with injected clocks and atomic state/journal publication."""
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import hmac
import os
import re
import time
import unicodedata
from uuid import UUID, uuid4

from . import process


RESOURCE = 'basys3-and-cameras'
APP_ADMIN = {'register_app', 'list_apps', 'revoke_app'}
ADMIN = {'authorize', 'revoke', 'authorize_shell'} | APP_ADMIN
APP_NAME = re.compile(r'[a-z][a-z0-9-]{0,47}')
APP_CLIENT = re.compile(r'app:([a-z][a-z0-9-]{0,47}):([0-9a-f]{32})')
APP_KEY = re.compile(r'[0-9a-f]{64}')
ACTIVITY = {'begin_activity', 'end_activity'}
ACTIVITY_EVIDENCE = {
    'configuration_sram': ('SRAM', {'fpga_done'}),
    'configuration_flash': ('Flash', {'programmer_readback'}),
    'raw_flash': ('Flash', {'programmer_readback', 'independent_readback'}),
    'file_upload': ('Flash', {'content_commit', 'index_commit', 'already_current'}),
    'filesystem_format': ('Flash', {'index_readback'}),
    'runtime_activation': ('SRAM', {'generation_ack', 'boot_ready'}),
}
COMMANDS = ADMIN | ACTIVITY | {'status', 'history', 'history_page', 'checkout', 'refresh', 'cancel',
                    'check_in', 'begin_operation', 'begin_capture', 'finish_operation'}


class Denied(Exception):
    pass


def require(condition, code):
    if not condition:
        raise Denied(code)


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,128}', value)


def thread_identifier(value):
    return isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:%-]{0,511}', value)


def display(value):
    return (isinstance(value, str) and bool(value.strip()) and
            len(value.encode('utf-8', errors='replace')) <= 128 and
            not any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs') for c in value))


def activity_name(value, *, logical=False):
    # Logical MFS names are bounded labels, not source paths. Never accept
    # control characters or host path components in a source basename.
    return (isinstance(value, str) and len(value.encode('utf-8', errors='replace')) <= (32 if logical else 255)
            and (logical or bool(value)) and value not in ('.', '..') and '/' not in value and '\\' not in value
            and not any(unicodedata.category(c) in ('Cc', 'Cf', 'Cs') for c in value))


def uuid(value):
    try:
        return isinstance(value, str) and str(UUID(value)) == value
    except ValueError:
        return False


def process_exited(pid):
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        pass
    return False


class Broker:
    def __init__(self, store, *, now=time.monotonic, wall=time.time,
                 exited=process_exited, boot='unknown', inspect=process.inspect):
        self.store, self.now, self.wall, self.exited = store, now, wall, exited
        self.inspect = inspect
        self.poisoned = False
        self.events = []
        old = store.load()
        self.state = dict(epoch=str(uuid4()), authorized=False, owner=None,
                          waiters=[], operation=None, retired=[], receipts={},
                          idle_since=None, boot=boot, shell_grants=[],
                          applications=old.get('applications', {}) if old else {},
                          retired_app_keys=old.get('retired_app_keys', {}) if old else {})
        if old:
            self.state['operation'] = old['operation']
            if old['owner']:
                self.event('released', old['owner'], reason='broker_restart')
            op = self.state['operation']
            if op:
                # Monotonic values survive process restart on the same boot.
                # Across boots (or unknown clock origins), wait a full budget
                # plus grace instead of trusting a wall-clock discontinuity.
                if boot == 'unknown' or boot != old['boot']:
                    op['deadline'] = now() + op['budget']
                    op['pid'] = None
                self.close_activities(op, 'broker_restart')
                self.event('operation_interrupted', op['holder'], operation_id=op['id'])
        store.save(self.state, self.events)

    def event(self, event_kind, holder=None, **details):
        self.events.append(dict(event_id=str(uuid4()), event=event_kind, resource=RESOURCE,
                                timestamp=datetime.fromtimestamp(self.wall(), timezone.utc).isoformat(),
                                client=deepcopy(holder['client']) if holder else None, **details))

    def retire(self, holder):
        key = [holder['client']['client_id'], holder['checkout_id']]
        if key not in self.state['retired']:
            self.state['retired'].append(key)

    def release(self, reason):
        owner = self.state['owner']
        if owner:
            self.retire(owner)
            self.event('released', owner, reason=reason)
            self.state['owner'] = None

    def shell_live(self, ref):
        return process.match(ref, shell=True, query=self.inspect)

    def holder_live(self, holder):
        if 'app_process' in holder:
            return process.match(holder['app_process'], query=self.inspect)
        shell = holder.get('shell')
        if shell is None:
            return True
        live = self.shell_live(shell)
        command = holder.get('command_process')
        if command is not None:
            command_live = process.match(command, query=self.inspect)
            if command_live is False or live is False:
                return False
            if command_live is None:
                return None
        return live

    def require_shell(self, holder):
        if 'shell' in holder:
            require(holder['shell'] in self.state['shell_grants'] and
                    self.holder_live(holder) is True, 'shell_not_authorized')

    def reconcile(self):
        s, now = self.state, self.now()
        s['shell_grants'] = [ref for ref in s['shell_grants'] if self.shell_live(ref) is not False]
        owner = s['owner']
        if owner and (self.holder_live(owner) is False or
                      ('app_process' in owner and not s['operation'] and now >= owner['at'] + 30)):
            owner['releasing'] = True
        for waiter in s['waiters'][:]:
            if self.holder_live(waiter) is False:
                self.retire(waiter)
                self.event('ticket_expired', waiter, reason='app_process_exit' if 'app_process' in waiter else 'shell_or_command_exit')
                s['waiters'].remove(waiter)
        op = s['operation']
        exited = bool(op and self.exited(op['pid']))
        if op and (exited or now >= op['deadline'] + 1200):
            self.close_activities(op, 'operation_expired')
            self.event('operation_expired', op['holder'], operation_id=op['id'],
                       reason='executor_exit' if exited else 'deadline_plus_grace',
                       hardware_quiescence_verified=False)
            s['operation'] = None
            self.release('operation_expired')
        last_expiry = max((w['expires'] for w in s['waiters']), default=None)
        owner = s['owner']
        if owner and not s['operation']:
            end = owner['at'] + 600
            handoff = now >= end and last_expiry is not None and last_expiry > end
            if owner['releasing'] or handoff:
                self.release('check_in_or_revocation' if owner['releasing'] else 'contested_tenure')
        for waiter in s['waiters'][:]:
            if waiter['expires'] <= now:
                self.retire(waiter)
                self.event('ticket_expired', waiter)
                s['waiters'].remove(waiter)
        if not s['authorized'] or s['owner'] or s['operation'] or s['waiters']:
            s['idle_since'] = None
        else:
            if s['idle_since'] is None:
                s['idle_since'] = last_expiry if last_expiry is not None else now
            if now >= s['idle_since'] + 3600:
                s['authorized'] = False
                s['shell_grants'] = []
                s['idle_since'] = None
                self.event('authorization_expired')

    def handle(self, request):
        """Publish replies only after durable commit; rollback policy on failure."""
        if self.poisoned:
            raise RuntimeError('authority requires restart after storage failure')
        before = deepcopy(self.state)
        self.events = []
        try:
            self.store.validate_files()
            self.validate(request)
            self.reconcile()
            try:
                reply = self.dispatch(request)
            except Denied as error:
                reply = dict(ok=False, code=str(error))
            self.reconcile()
            if before != self.state or self.events:
                self.store.save(self.state, self.events)
            op = self.state['operation']
            if reply.get('ok') and (reply.get('operation_token') or request['command'] == 'begin_activity'):
                if op is None:
                    reply.update(ok=False, code='stale_operation')
                elif self.now() >= op['deadline']:
                    reply.update(ok=False, code='operation_overdue')
            return dict(version=1, **reply)
        except Denied as error:
            self.state = before
            return dict(version=1, ok=False, code=str(error))
        except Exception:
            self.state = before
            self.poisoned = True
            # A failed/ambiguous commit must never be followed by admission
            # against an assumed rollback. Restart reloads durable truth.
            raise

    def validate(self, r):
        require(isinstance(r, dict) and type(r.get('version')) is int and
                r['version'] == 1 and isinstance(r.get('command'), str) and
                r['command'] in COMMANDS, 'invalid_request')
        c = r['command']
        fields = {'version', 'command'}
        if c == 'history_page':
            fields |= {'after'}
            require(type(r.get('after')) is int and 0 <= r['after'] < 2**63, 'invalid_request')
        if c in ADMIN:
            fields |= {'admin_token'}
            require(isinstance(r.get('admin_token'), str) and
                    hmac.compare_digest(r['admin_token'].encode('utf-8', errors='replace'),
                                        self.store.admin.encode()), 'unauthorized_admin')
        if c in ACTIVITY | {'checkout', 'refresh', 'cancel', 'check_in', 'begin_operation', 'begin_capture', 'finish_operation'}:
            fields |= {'client_id'}
            require(identifier(r.get('client_id')), 'invalid_request')
        if c in {'register_app', 'revoke_app'}:
            fields |= {'app_name'}
            require(isinstance(r.get('app_name'), str) and APP_NAME.fullmatch(r['app_name']), 'invalid_request')
        if c == 'register_app':
            fields |= {'app_key'}
            require(isinstance(r.get('app_key'), str) and APP_KEY.fullmatch(r['app_key']), 'invalid_request')
        if c == 'authorize_shell':
            fields |= {'shell'}
            require(process.valid_ref(r.get('shell')), 'invalid_request')
        if c == 'checkout':
            fields |= {'shell', 'command_process'}
            if r['client_id'].startswith('app:'):
                fields |= {'app_key', 'app_process'}
                require(APP_CLIENT.fullmatch(r['client_id']) and process.valid_ref(r.get('app_process'))
                        and 't3' not in r and 'shell' not in r, 'invalid_request')
                require(isinstance(r.get('app_key'), str) and APP_KEY.fullmatch(r['app_key']), 'app_credential_invalid')
            shell_id = r['client_id'].startswith(('shell:', 'shell-command:'))
            require(shell_id == ('shell' in r), 'invalid_request')
            if shell_id:
                require(process.valid_ref(r['shell']) and 't3' not in r, 'invalid_request')
                command = r.get('command_process')
                require('command_process' not in r or process.valid_ref(command), 'invalid_request')
                require(r['client_id'] == process.client_id(command or r['shell'], command=command is not None), 'invalid_request')
            else:
                require('command_process' not in r, 'invalid_request')
            fields |= {'display_name', 't3', 'checkout_id', 'checkout_epoch', 'ticket'}
            require(display(r.get('display_name')) and uuid(r.get('checkout_id')) and
                    uuid(r.get('checkout_epoch')), 'invalid_request')
            if 't3' in r:
                meta = r['t3']
                require(isinstance(meta, dict) and {'thread_id', 'display_name'} <= set(meta) <= {'thread_id', 'display_name', 'provider', 'environment_id'} and
                        thread_identifier(meta['thread_id']) and display(meta['display_name']), 'invalid_request')
                require('provider' not in meta or meta['provider'] in ('codex', 'pgc'), 'invalid_request')
                require('environment_id' not in meta or identifier(meta['environment_id']), 'invalid_request')
                require(meta.get('provider') != 'codex' or 'environment_id' in meta, 'invalid_request')
            meta = r.get('t3', {})
            if r['client_id'].startswith('t3-codex:') or meta.get('provider') == 'codex':
                require(meta.get('provider') == 'codex', 'invalid_request')
                key = hashlib.sha256((meta['environment_id'] + '\0' + meta['thread_id']).encode()).hexdigest()
                require(r['client_id'] == 't3-codex:' + key, 'invalid_request')
        if c in {'refresh', 'cancel'}:
            fields |= {'ticket'}
            require(uuid(r.get('ticket')), 'invalid_request')
        if 'ticket' in r:
            require(uuid(r['ticket']), 'invalid_request')
        if c in ACTIVITY | {'check_in', 'begin_operation', 'begin_capture', 'finish_operation'}:
            fields |= {'lease_token'}
            require(uuid(r.get('lease_token')), 'invalid_request')
        if c == 'begin_operation':
            fields |= {'sequence', 'budget_seconds', 'executor_pid'}
            require(type(r.get('sequence')) is int and 0 < r['sequence'] < 2**63, 'invalid_sequence')
            require(type(r.get('budget_seconds')) is int and 1 <= r['budget_seconds'] <= 3600, 'invalid_budget')
            require(r.get('executor_pid') is None or
                    (type(r['executor_pid']) is int and 1 < r['executor_pid'] < 2**31), 'invalid_request')
        if c in ACTIVITY | {'finish_operation'}:
            fields |= {'operation_token'}
            require(uuid(r.get('operation_token')), 'invalid_request')
        if c in ACTIVITY:
            fields |= {'activity_id'}
            require(uuid(r.get('activity_id')), 'invalid_request')
        if c == 'begin_activity':
            fields |= {'kind', 'filename', 'source_basename', 'artifact_sha256'}
            require(isinstance(r.get('kind'), str) and r['kind'] in ACTIVITY_EVIDENCE, 'invalid_request')
            require(activity_name(r.get('filename'), logical=r['kind'] == 'file_upload'), 'invalid_request')
            require('source_basename' not in r or activity_name(r['source_basename']), 'invalid_request')
            require('artifact_sha256' not in r or isinstance(r['artifact_sha256'], str) and APP_KEY.fullmatch(r['artifact_sha256']), 'invalid_request')
        if c == 'end_activity':
            fields |= {'outcome', 'evidence'}
            require(r.get('outcome') in ('successful', 'failed', 'uncertain', 'no_op') and
                    isinstance(r.get('evidence'), str), 'invalid_request')
        require(set(r) <= fields, 'invalid_request')

    def dispatch(self, r):
        s, c, now = self.state, r['command'], self.now()
        if c == 'status':
            op, owner = s['operation'], s['owner']
            return dict(ok=True, authorized=s['authorized'], checkout_epoch=s['epoch'],
                        resource=RESOURCE, owner=owner['client'] if owner else None,
                        authorized_shells=s['shell_grants'],
                        waiting=[w['client'] for w in s['waiters']],
                        lease_age=max(0, now - owner['at']) if owner else None,
                        operation_unresolved=op is not None,
                        recovery_required=bool(op and (owner is None or now >= op['deadline'])),
                        operation_overdue=bool(op and now >= op['deadline']),
                        draining=bool(owner and (owner['releasing'] or
                                      (s['waiters'] and now >= owner['at'] + 600))),
                        idle_remaining=None if s['idle_since'] is None else
                        max(0, s['idle_since'] + 3600 - now))
        if c == 'history':
            return dict(ok=True, events=self.store.history())
        if c == 'history_page':
            return dict(ok=True, **self.store.history_page(r['after']))
        if c == 'list_apps':
            return dict(ok=True, applications=[dict(name=name, revoked=digest is None)
                        for name, digest in sorted(s['applications'].items())])
        if c == 'register_app':
            name = r['app_name']
            digest = hashlib.sha256(r['app_key'].encode()).hexdigest()
            require(digest not in s['retired_app_keys'].get(name, []), 'app_key_revoked')
            existing = s['applications'].get(name)
            require(existing is None or hmac.compare_digest(existing, digest), 'app_already_registered')
            if existing is None:
                s['applications'][name] = digest
                self.event('app_registered', application=name)
            return dict(ok=True)
        if c == 'revoke_app':
            name = r['app_name']
            require(name in s['applications'], 'app_unknown')
            if s['applications'][name] is not None:
                s['retired_app_keys'].setdefault(name, []).append(s['applications'][name])
                s['applications'][name] = None
                for waiter in s['waiters'][:]:
                    if waiter.get('application') == name:
                        self.retire(waiter)
                        s['waiters'].remove(waiter)
                        self.event('ticket_cancelled', waiter, reason='app_revoked')
                if s['owner'] and s['owner'].get('application') == name:
                    s['owner']['releasing'] = True
                self.event('app_revoked', application=name)
            return dict(ok=True)
        if c == 'authorize_shell':
            require(s['authorized'], 'unauthorized')
            ref = r['shell']
            require(self.shell_live(ref) is True, 'shell_not_authorized')
            if ref not in s['shell_grants']:
                s['shell_grants'].append(ref)
                self.event('shell_authorized', shell=ref)
            return dict(ok=True)
        if c in ADMIN:
            s['authorized'] = c == 'authorize'
            if c == 'revoke':
                s['shell_grants'] = []
                for waiter in s['waiters']:
                    self.retire(waiter)
                s['waiters'] = []
                if s['owner']:
                    s['owner']['releasing'] = True
            self.event(c)
            return dict(ok=True)
        if c == 'checkout':
            return self.checkout(r)
        if c in {'refresh', 'cancel'}:
            key = 'cancel:' + r['ticket']
            if c == 'cancel' and s['receipts'].get(key) == r['client_id']:
                return dict(ok=True)
            waiter = next((w for w in s['waiters'] if w['client']['client_id'] == r['client_id']
                           and w['token'] == r['ticket']), None)
            require(waiter is not None, 'stale_ticket')
            if c == 'refresh':
                self.require_shell(waiter)
                waiter['expires'] = now + 30
                return dict(ok=True, ticket=waiter['token'])
            s['waiters'].remove(waiter)
            self.retire(waiter)
            self.event('ticket_cancelled', waiter)
            s['receipts'][key] = r['client_id']
            return dict(ok=True)
        receipt = c + ':' + r['lease_token']
        if c == 'finish_operation':
            receipt += ':' + r['operation_token']
        if s['receipts'].get(receipt) == r['client_id']:
            return dict(ok=True)
        owner = s['owner']
        require(owner is not None and owner['client']['client_id'] == r['client_id'] and
                owner['token'] == r['lease_token'], 'stale_lease')
        if c == 'check_in':
            owner['releasing'] = True
            self.retire(owner)
            s['receipts'][receipt] = r['client_id']
            return dict(ok=True)
        if c in ACTIVITY:
            return self.activity(r, owner)
        if c == 'finish_operation':
            op = s['operation']
            require(op is not None and op['token'] == r['operation_token'], 'stale_operation')
            self.close_activities(op, 'operation_finished_without_outcome')
            self.event('operation_finished', owner, operation_id=op['id'])
            s['operation'] = None
            s['receipts'][receipt] = r['client_id']
            return dict(ok=True)
        if c == 'begin_capture':
            # Camera adapters do not consume the FPGA client's persisted sequence.
            return self.begin(r, owner, camera=True)
        return self.begin(r, owner)

    def activity(self, r, owner):
        op = self.state['operation']
        require(op is not None and op['token'] == r['operation_token'] and
                op['sequence'] is not None, 'stale_operation')
        activities = op.get('activities', {})
        key = r['activity_id']
        previous = activities.get(key)
        if r['command'] == 'begin_activity':
            details = {k: r[k] for k in ('kind', 'filename', 'source_basename', 'artifact_sha256') if k in r}
            require(self.now() < op['deadline'], 'operation_overdue')
            if previous is not None:
                require(previous['details'] == details and previous['terminal'] is None, 'activity_conflict')
                return dict(ok=True)
            op.setdefault('activities', {})[key] = dict(details=details, terminal=None)
            self.activity_event(op, key, details, 'attempted', 'client_intent')
        else:
            require(previous is not None, 'activity_unknown')
            outcome, evidence = r['outcome'], r['evidence']
            terminal = dict(outcome=outcome, evidence=evidence)
            if previous['terminal'] is not None:
                require(previous['terminal'] == terminal, 'activity_conflict')
                return dict(ok=True)
            kind = previous['details']['kind']
            allowed = ACTIVITY_EVIDENCE[kind][1]
            require((outcome == 'successful' and evidence in allowed - {'already_current'}) or
                    (outcome == 'no_op' and kind == 'file_upload' and evidence == 'already_current') or
                    (outcome == 'failed' and evidence == 'rejected_or_failed') or
                    (outcome == 'uncertain' and evidence in ('unverified', 'interrupted')), 'invalid_request')
            previous['terminal'] = terminal
            self.activity_event(op, key, previous['details'], outcome, evidence)
        return dict(ok=True)

    def activity_event(self, op, key, details, outcome, evidence):
        self.event('board_activity', op['holder'], operation_id=op['id'], activity_id=key,
                   board='basys3', destination=ACTIVITY_EVIDENCE[details['kind']][0],
                   outcome=outcome, evidence=evidence, **details)

    def close_activities(self, op, reason):
        for key, activity in op.get('activities', {}).items():
            if activity['terminal'] is None:
                activity['terminal'] = dict(outcome='uncertain', evidence=reason)
                self.activity_event(op, key, activity['details'], 'uncertain', reason)

    def checkout(self, r):
        s, now = self.state, self.now()
        require(r['checkout_epoch'] == s['epoch'], 'stale_checkout_epoch')
        application = None
        if r['client_id'].startswith('app:'):
            application = APP_CLIENT.fullmatch(r['client_id'])[1]
            require(application in s['applications'], 'app_unknown')
            digest = s['applications'][application]
            require(digest is not None, 'app_revoked')
            require(hmac.compare_digest(digest, hashlib.sha256(r['app_key'].encode()).hexdigest()),
                    'app_credential_invalid')
            require(process.match(r['app_process'], query=self.inspect) is True, 'app_process_invalid')
        require(s['authorized'], 'unauthorized')
        self.require_shell(r)
        if 'command_process' in r:
            try:
                command = self.inspect(r['command_process']['pid'])
            except OSError:
                command = None
            require(command and command.ref == r['command_process'] and
                    command.parent == r['shell']['pid'], 'shell_not_authorized')
        require(s['owner'] is not None or s['operation'] is None, 'operation_unresolved')
        require([r['client_id'], r['checkout_id']] not in s['retired'], 'checkout_retired')
        owner = s['owner']
        waiter = next((w for w in s['waiters'] if w['client']['client_id'] == r['client_id']), None)
        existing = owner if owner and owner['client']['client_id'] == r['client_id'] else waiter
        if existing:
            require(existing['checkout_id'] == r['checkout_id'] and
                    all(existing.get(k) == r.get(k) for k in ('shell', 'command_process', 'app_process')), 'stale_checkout')
            claimed = existing.get('claimed_ticket') if existing is owner else existing['token']
            require('ticket' not in r or r['ticket'] == claimed, 'stale_ticket')
            require(not existing.get('releasing'), 'lease_yielding')
            if existing is owner:
                return dict(ok=True, lease_token=owner['token'])
            waiter['expires'] = now + 30
        else:
            require('ticket' not in r, 'stale_ticket')
            client = dict(client_id=r['client_id'], display_name=r['display_name'])
            if application is not None:
                client['display_name'] = application
            if 't3' in r:
                client['t3'] = r['t3']
            waiter = dict(client=client, checkout_id=r['checkout_id'], token=str(uuid4()), expires=now + 30)
            waiter.update({k: r[k] for k in ('shell', 'command_process') if k in r})
            if application is not None:
                waiter.update(application=application, app_process=r['app_process'])
            s['waiters'].append(waiter)
            self.event('queued', waiter)
        if s['owner'] is None and s['waiters'][0] is waiter:
            require(s['operation'] is None, 'operation_unresolved')
            s['waiters'].pop(0)
            s['owner'] = dict(client=waiter['client'], checkout_id=waiter['checkout_id'],
                              token=str(uuid4()), claimed_ticket=waiter['token'],
                              at=now, releasing=False, sequence=0)
            s['owner'].update({k: waiter[k] for k in ('shell', 'command_process', 'application', 'app_process') if k in waiter})
            self.event('checked_out', s['owner'])
            return dict(ok=True, lease_token=s['owner']['token'])
        return dict(ok=True, ticket=waiter['token'])

    def begin(self, r, owner, camera=False):
        s, op = self.state, self.state['operation']
        if 'application' in owner:
            require(s['applications'].get(owner['application']) is not None and not owner['releasing'], 'app_revoked')
            require(self.holder_live(owner) is True, 'app_process_invalid')
            # An uncertain application transaction survives executor exit until the durable deadline/grace.
            require(not camera and r.get('executor_pid') is None and r['sequence'] == 1, 'invalid_request')
        if 'shell' in owner:
            self.require_shell(owner)
            require(not owner['releasing'], 'lease_yielding')
            if not camera and owner.get('command_process') is not None:
                require(r.get('executor_pid') == owner['command_process']['pid'], 'invalid_request')
        if not camera and op and op['sequence'] == r['sequence']:
            require(op['budget'] == r['budget_seconds'] and op['pid'] == r.get('executor_pid'), 'invalid_sequence')
            return dict(ok=self.now() < op['deadline'], operation_token=op['token'],
                        **({'code': 'operation_overdue'} if self.now() >= op['deadline'] else {}))
        if not camera:
            require(r['sequence'] > owner['sequence'], 'invalid_sequence')
        require(s['authorized'], 'unauthorized')
        self.require_shell(owner)
        require(not owner['releasing'] and not (s['waiters'] and self.now() >= owner['at'] + 600), 'lease_yielding')
        require(op is None, 'operation_in_progress')
        require(not self.exited(r.get('executor_pid')), 'executor_exited')
        # Camera admission is deliberately not retryable: a lost reply must
        # retain the interlock rather than start a second capture.
        sequence = None if camera else r['sequence']
        budget = 20 if camera else r['budget_seconds']
        # This state is the recovery interlock; commit it with admission's event.
        op = dict(id=str(uuid4()), token=str(uuid4()), holder=deepcopy(owner),
                  sequence=sequence, budget=budget,
                  deadline=self.now() + budget, pid=r.get('executor_pid'))
        if not camera:
            owner['sequence'] = sequence
        s['operation'] = op
        self.event('operation_admitted', owner, operation_id=op['id'],
                   budget_seconds=op['budget'], executor_pid=op['pid'],
                   operation_kind='camera' if camera else 'fpga')
        return dict(ok=True, operation_token=op['token'], **({'client': owner['client']} if camera else {}))
