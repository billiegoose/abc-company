"""Private namespace ownership and durable state/event transactions."""
import fcntl
import json
import os
from pathlib import Path
import secrets
import sqlite3
import stat


def private(path, mode, kind):
    info = os.fstat(path) if isinstance(path, int) else Path(path).lstat()
    if (not kind(info.st_mode) or info.st_uid != os.getuid() or
            stat.S_IMODE(info.st_mode) != mode or
            (kind is stat.S_ISREG and info.st_nlink != 1)):
        raise ValueError('unsafe namespace ownership, type, or permissions')


def file_fd(path):
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        private(fd, 0o600, stat.S_ISREG)
    except BaseException:
        os.close(fd)
        raise
    return fd


def directory_sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Store:
    """Hold the never-unlinked authority lock through socket teardown."""
    def __init__(self, root):
        self.root = Path(root).absolute()
        self.lock = None
        self.db = None
        # Resolve aliases, but reject a symlink at the actual namespace boundary.
        self.root.mkdir(mode=0o700, parents=True, exist_ok=True)
        private(self.root, 0o700, stat.S_ISDIR)
        self.root = self.root.resolve()
        try:
            self.lock = file_fd(self.root / 'authority.lock')
            fcntl.flock(self.lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            credential = self.root / 'admin.key'
            fd = file_fd(credential)
            with os.fdopen(fd, 'r+b') as stream:
                raw = stream.read(129)
                if not raw:
                    raw = secrets.token_hex(32).encode()
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                if len(raw) != 64 or any(c not in b'0123456789abcdef' for c in raw):
                    raise ValueError('invalid administrative credential')
                self.admin = raw.decode()
            database = self.root / 'journal.sqlite3'
            fd = file_fd(database)
            os.close(fd)
            self.validate_files()
            self.db = sqlite3.connect(database, isolation_level=None)
            self.db.execute('PRAGMA journal_mode=DELETE')
            self.db.execute('PRAGMA synchronous=EXTRA')
            self.db.execute('CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)')
            self.db.execute('CREATE TABLE IF NOT EXISTS events (ordinal INTEGER PRIMARY KEY, event_id TEXT UNIQUE NOT NULL, body TEXT NOT NULL)')
            directory_sync(self.root)
        except BaseException:
            self.close()
            raise

    def validate_files(self):
        private(self.root, 0o700, stat.S_ISDIR)
        for path in self.root.iterdir():
            if path.name == 'broker.sock':
                private(path, 0o600, stat.S_ISSOCK)
            else:
                private(path, 0o600, stat.S_ISREG)

    def load(self):
        row = self.db.execute('SELECT body FROM state WHERE id=1').fetchone()
        return json.loads(row[0]) if row else None

    def save(self, state, events):
        self.validate_files()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            self.db.execute('INSERT OR REPLACE INTO state VALUES (1, ?)', (json.dumps(state),))
            for event in events:
                self.db.execute('INSERT INTO events(event_id, body) VALUES (?, ?)',
                                (event['event_id'], json.dumps(event)))
            self.db.execute('COMMIT')
        except BaseException:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise

    def history(self, limit=100):
        return [json.loads(row[0]) for row in self.db.execute(
            'SELECT body FROM events ORDER BY ordinal DESC LIMIT ?', (limit,))]

    def history_page(self, after):
        # Ordinals, not wall time, are the durable traversal cursor. Keep the
        # wire response bounded even when every row has maximum-sized labels.
        rows = self.db.execute(
            'SELECT ordinal, body FROM events WHERE ordinal > ? ORDER BY ordinal LIMIT 50',
            (after,)).fetchall()
        return dict(events=[json.loads(body) for _, body in rows],
                    next_cursor=rows[-1][0] if rows else after,
                    has_more=len(rows) == 50)

    def close(self):
        if self.db is not None:
            self.db.close()
            self.db = None
        if self.lock is not None:
            os.close(self.lock)
            self.lock = None
