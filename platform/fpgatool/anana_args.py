"""ANANA command grammar; help never imports hardware or project modules."""
import argparse
from pathlib import Path
import re


def name_arg(value):
    try:
        raw = value.encode('utf-8')
        if len(raw) <= 32 and b'\0' not in raw:
            return raw
    except UnicodeError:
        pass
    raise argparse.ArgumentTypeError('name must be strict UTF-8, at most 32 bytes, without NUL')


def hash_arg(value):
    if not re.fullmatch(r'[0-9a-fA-F]{32}', value) or value == '0'*32:
        raise argparse.ArgumentTypeError('hash must be a full nonzero 32-hex BLAKE2s-128 ID')
    return bytes.fromhex(value)


def timeout_arg(value):
    try:
        n = int(value)
        if 1 <= n <= 3585:
            return n
    except ValueError:
        pass
    raise argparse.ArgumentTypeError('timeout must be 1–3585 seconds')


def serial_arg(value):
    if not re.fullmatch(r'[A-Za-z0-9_-]+', value):
        raise argparse.ArgumentTypeError('invalid FTDI serial')
    return value


def configure(parser):
    parser.add_argument('--timeout', type=timeout_arg, default=1800, metavar='SECONDS',
                        help='whole-operation deadline excluding cleanup (default: 1800)')
    parser.add_argument('--ftdi-serial', type=serial_arg, metavar='SERIAL', help='select the Basys 3 USB adapter')
    actions = parser.add_subparsers(dest='anana_action', required=True)
    files = actions.add_parser('files', help='Query scoped immutable filesystem data.', allow_abbrev=False)
    verbs = files.add_subparsers(dest='files_action', required=True)
    listing = verbs.add_parser('list', help='List current records for own granted names.', allow_abbrev=False)
    listing.add_argument('--name', type=name_arg, help='query one exact name instead of own LIST/RECORD scopes')
    history = verbs.add_parser('history', help='List retained records for one exact name.', allow_abbrev=False)
    history.add_argument('name', type=name_arg)
    for p in (listing, history):
        p.add_argument('--json', action='store_true', required=True, help='emit deterministic JSON')
    read = verbs.add_parser('read', help='Read and verify an exact immutable snapshot.', allow_abbrev=False)
    read.add_argument('hash', type=hash_arg)
    read.add_argument('--name', type=name_arg, help='originating exact name (required unless one own snapshot scope matches)')
    read.add_argument('--output', type=Path, metavar='PATH', help='atomically replace PATH after digest verification; default: binary stdout')
    caps = actions.add_parser('capabilities', help='Inspect logical grants, not transferable tokens.', allow_abbrev=False)
    caps.add_argument('--json', action='store_true', required=True)
    caps.add_argument('--all', action='store_true', help='request explicitly authorized INSPECT_ALL instead of INSPECT_SELF')
    actions.add_parser('status', help='Report mount, domain, generation and first fault as JSON.', allow_abbrev=False)
