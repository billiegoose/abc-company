"""Explicit terminal authorization; no environment-based human fallback."""
import os
from pathlib import Path
import sys

# This is host-only code, shared with the broker's process identity verifier.
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'platform/lab_broker'))
from lab_broker import process


def terminal():
    """Only direct, foreground terminal commands of a live Bash/Zsh qualify."""
    try:
        if not all(os.isatty(fd) for fd in (0, 1, 2)):
            return None
        if os.tcgetpgrp(0) != os.getpgrp():
            return None
        current = process.inspect(os.getpid())
        shell = process.inspect(current.parent) if current else None
        if shell and shell.shell and current.uid == os.getuid():
            return shell, current
    except OSError:
        pass
    return None


def identity(shell, current=None):
    fields = dict(shell=shell.ref, thread_id=None, display_name=f'Terminal {shell.name} ({shell.pid})')
    if current is not None:
        fields['command_process'] = current.ref
    return process.client_id((current or shell).ref, command=current is not None), fields
