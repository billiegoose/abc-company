"""The shared programmer must not silently replace Asgard's pinned backend."""
import hashlib
import json
from pathlib import Path

from scripts.workspace import fpgatool_script, toolchain_root

REPO = Path(__file__).resolve().parents[1]
WORKSPACE = REPO.parent.parent


def test_workspace_keeps_the_exact_legacy_backend_and_patch_files():
    profile = toolchain_root(REPO)
    assert profile == WORKSPACE / 'toolchains/asgard'
    provenance = json.loads((profile / 'provenance.json').read_text())
    assert provenance['source_commit'] == 'ad377479db8a70b027fdb096bfb8f0df308524bc'
    for relative, expected in provenance['files_sha256'].items():
        assert hashlib.sha256((profile / relative).read_bytes()).hexdigest() == expected
    manifest = json.loads((REPO / 'tools/pipelinec/manifest.json').read_text())
    for patch in manifest['patches']:
        file = profile / 'toolchain/patches' / patch['file']
        assert hashlib.sha256(file.read_bytes()).hexdigest() == patch['sha256']


def test_host_programmer_is_shared_without_a_nested_first_party_checkout():
    assert fpgatool_script(REPO) == WORKSPACE / 'platform/fpgatool/fpgatool.py'
    assert not (REPO / 'tools/fpgatool/fpgatool.py').exists()
    assert not (REPO / '.gitmodules').exists()
