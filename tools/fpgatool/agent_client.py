"""Cooperative T3 agent identity; checkout credentials remain in applepie."""
from dataclasses import dataclass
import hashlib
import json
import os
import re
import shutil
import unicodedata
from pathlib import Path
import subprocess
from urllib.parse import unquote, urlsplit


IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}')
THREAD_IDENTIFIER = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.:%-]{0,511}')
NATIVE_PREFIX = 't3-codex:'


class IdentityError(ValueError):
    pass


@dataclass(frozen=True)
class Agent:
    client_id: str
    thread_id: str | None = None
    display_name: str | None = None
    provider: str | None = None
    environment_id: str | None = None

    def checkout_fields(self, thread_id, display_name):
        if self.thread_id is not None:
            if thread_id is not None and thread_id != self.thread_id:
                raise IdentityError('explicit thread ID does not match the current T3 thread')
            return dict(thread_id=self.thread_id, display_name=display_name or self.display_name,
                        provider=self.provider, environment_id=self.environment_id)
        fields = dict(thread_id=thread_id, display_name=display_name)
        if self.provider and thread_id is not None:
            fields['provider'] = self.provider
        return fields


def t3_identity(thread_id, expected_provider="codex"):
    if not THREAD_IDENTIFIER.fullmatch(thread_id):
        raise IdentityError('invalid T3CODE_THREAD_ID')
    try:
        cli = os.environ.get('T3CODE_CLI_PATH') or shutil.which('t3') or str(Path.home() / '.t3/bin/t3')
        result = subprocess.run([cli, 'thread', 'show', '--json', '--messages', '0', thread_id],
                                capture_output=True, text=True, timeout=10, check=True)
        thread = json.loads(result.stdout)['thread']
        if thread['threadId'] != thread_id or thread['providerInstanceId'] != expected_provider:
            raise IdentityError('T3 thread identity or provider does not match the agent context')
        link = thread['link']
        if link.startswith('['):
            link = link.rsplit('](', 1)[1].removesuffix(')')
        url = urlsplit(link)
        segments = url.path.split('/')
        if (url.scheme != 'https' or url.netloc != 'app.t3.codes' or url.query or url.fragment or
                len(segments) != 4 or segments[:2] != ['', 'threads'] or
                unquote(segments[3]) != thread_id or not IDENTIFIER.fullmatch(unquote(segments[2]))):
            raise IdentityError('T3 returned an invalid thread link')
        environment_id = unquote(segments[2])
        title = thread['title']
        if not isinstance(title, str):
            raise ValueError
        title = ''.join(c for c in title if unicodedata.category(c) not in ('Cc', 'Cf', 'Cs')).strip()
        title = title.encode()[:128].decode(errors='ignore').strip() or ('T3 thread ' + thread_id[:100])
    except IdentityError:
        raise
    except (OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, subprocess.SubprocessError):
        raise IdentityError('cannot verify current T3 thread with t3 thread show') from None
    # Stable across commands, worktrees and T3 continuation. This is a public
    # routing label, not a credential; the random checkout ID and lease token
    # are saved by the existing private credential store.
    key = hashlib.sha256((environment_id + '\0' + thread_id).encode()).hexdigest()
    return Agent(NATIVE_PREFIX + key, thread_id, title, expected_provider, environment_id)


def resolve():
    """Return None only when no supported or recognizable agent context exists."""
    if 'PGC_SESSION_ID' in os.environ:
        session = os.environ['PGC_SESSION_ID']
        provider = 'pgc'
        if 'T3CODE_THREAD_ID' in os.environ:
            actual = t3_identity(os.environ['T3CODE_THREAD_ID'], 'acpRegistry_poor_girl_s_codex')
            if not IDENTIFIER.fullmatch(session) or session.startswith((NATIVE_PREFIX, 'shell:', 'shell-command:', 'app:')):
                raise IdentityError('invalid PGC routing session')
            return Agent(session, actual.thread_id, actual.display_name, provider, actual.environment_id)
    elif 'T3CODE_THREAD_ID' in os.environ:
        if 'ANANA_LAB_CLIENT_ID' in os.environ:
            raise IdentityError('T3 agent cannot select a generic lab client ID')
        return t3_identity(os.environ['T3CODE_THREAD_ID'])
    elif any(key in os.environ for key in ('CODEX_THREAD_ID', 'T3_ACP_MCP_ENDPOINT', 'T3_ACP_MCP_AUTHORIZATION', 'T3_ACP_MCP_NODE', 'T3_ACP_MCP_ENTRYPOINT')):
        raise IdentityError('missing T3 agent identity; no terminal authorization fallback')
    elif 'ANANA_LAB_CLIENT_ID' in os.environ:
        session = os.environ['ANANA_LAB_CLIENT_ID']
        provider = None
    else:
        return None
    if not IDENTIFIER.fullmatch(session) or session.startswith((NATIVE_PREFIX, 'shell:', 'shell-command:', 'app:')):
        raise IdentityError('invalid agent client ID or reserved client namespace')
    return Agent(session, provider=provider)
