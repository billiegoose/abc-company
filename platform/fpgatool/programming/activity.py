"""Typed, lease-bound hardware evidence; never derive intent from argv."""
from contextlib import contextmanager
import hashlib
from pathlib import Path
import re
import subprocess
import sys
from uuid import uuid4

import applepie


class Unverified(applepie.LeaseError):
    """The hardware action did not establish its promised evidence."""


def artifact(path):
    path = Path(path)
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return dict(filename=path.name, artifact_sha256=digest.hexdigest())


def named_artifact(name, data, source=None):
    result = dict(filename=name, artifact_sha256=hashlib.sha256(data).hexdigest())
    if source is not None:
        result['source_basename'] = Path(source).name
    return result


def report(active, command, **fields):
    session, lease, op = active.activity_credentials
    # A transport failure may be a lost reply. Retry the identical ID and payload,
    # never the hardware action. An explicit denial is not retryable.
    for attempt in range(2):
        try:
            return applepie.request(session, command, lease_token=lease, operation_token=op, **fields)
        except applepie.Denied:
            raise
        except applepie.LeaseError:
            if attempt:
                raise


@contextmanager
def activity(kind, **details):
    active = applepie._ACTIVE.get()
    if active is None:
        raise applepie.LeaseError('board activity requires an admitted FPGA operation')
    applepie.remaining(required=True)
    if active.journal_failed:
        raise applepie.LeaseError('previous board activity outcome not confirmed')
    key = str(uuid4())
    try:
        report(active, 'begin_activity', activity_id=key, kind=kind, **details)
    except applepie.Denied:
        raise
    except BaseException:
        active.journal_failed = True
        print('Board activity admission failed; hardware action not started.', file=sys.stderr)
        raise
    terminal = None
    body_failed = False

    def complete(evidence, *, outcome='successful'):
        nonlocal terminal
        if terminal is not None:
            raise RuntimeError('activity already completed')
        terminal = dict(outcome=outcome, evidence=evidence)

    try:
        yield complete
    except BaseException as exc:
        body_failed = True
        if terminal is None:
            # An error can follow a partial write. Failed means the action
            # failed, never that flash or SRAM remained unchanged.
            failed = isinstance(exc, subprocess.CalledProcessError) and exc.returncode > 0
            terminal = dict(outcome='failed' if failed else 'uncertain',
                            evidence='rejected_or_failed' if failed else
                            'interrupted' if not isinstance(exc, Exception) else 'unverified')
        raise
    finally:
        if terminal is None:
            terminal = dict(outcome='uncertain', evidence='unverified')
        try:
            report(active, 'end_activity', activity_id=key, **terminal)
        except BaseException:
            # Do not prevent physical cleanup, mask a prior hardware exception,
            # or finish the broker operation against an ambiguous journal.
            active.journal_failed = True
            print('Board activity outcome not confirmed; retaining recovery interlock.', file=sys.stderr)
            if not body_failed:
                raise applepie.LeaseError('board activity outcome not confirmed') from None


def clean_transcript(text):
    return re.sub(r'\x1b\[[0-?]*[ -/]*[@-~]', '', text)


def configuration_evidence(text, *, persistent):
    text = clean_transcript(text)
    if re.search(r'(?i)\b(error|fail|failed|failure)\b', text):
        return None
    if persistent:
        if re.search(r'Verifying write\b.*?Reading\s*:\s*\[[^\]]*\]\s*100(?:\.0+)?%', text, re.S | re.I):
            return 'programmer_readback'
    else:
        status = [line for line in text.splitlines() if re.search(r'(?i)\bisc_done\b', line)]
        if (len(status) == 1 and re.findall(r'(?i)\bisc_done\s+([01])\b', status[0]) == ['1'] and
                re.findall(r'(?i)\bdone\s+([01])\b', status[0]) == ['1'] and
                not re.search(r'(?im)\bdone\s+0\b', text)):
            return 'fpga_done'
    return None


def finish_configuration(complete, text, *, persistent=False):
    evidence = configuration_evidence(text, persistent=persistent)
    if evidence is None:
        complete('unverified', outcome='uncertain')
        raise Unverified('programmer did not establish configuration verification')
    complete(evidence)
